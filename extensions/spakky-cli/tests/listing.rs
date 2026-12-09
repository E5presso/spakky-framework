//! The plugin list: published online, cached, and compiled in.
//!
//! Nothing here leaves the machine: the online list is a local file, or a
//! server the test starts on the loopback interface.

mod support;

use std::fs;
use std::io::{Read, Write};
use std::net::TcpListener;
use std::path::Path;
use std::sync::Arc;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::{Duration, SystemTime};

use serde_json::{Value, json};
use spakky_cli::catalog::{Catalog, Publisher, Source};
use spakky_cli::listing::{CACHE_LIFETIME, ListSource, Listing, RETRY_AFTER, Reach};
use support::{Scratch, json as stdout_json, stderr, stdout, strings};

/// An invented community plugin as the online list holds it.
fn acme() -> Value {
    json!({
        "name": "acme",
        "package": "spakky-acme",
        "publisher": "community",
        "category": "data",
        "description": {"en": "Acme storage"},
        "core": ["spakky-data"],
        "dependencies": ["acme-driver[fast]"],
        "version": "1.2.0",
        "serial": 7,
        "env": [{"name": "ACME__URL", "example": "acme://localhost", "required": true, "set": false}],
    })
}

fn list(packages: &[Value]) -> String {
    json!({"schema": 1, "packages": packages}).to_string()
}

fn file_url(path: &Path) -> String {
    format!("file://{}", path.display())
}

/// A server on the loopback interface that answers every request with `body`
/// and counts the requests. It ends with the test process.
fn serve(body: String) -> (String, Arc<AtomicUsize>) {
    let listener = TcpListener::bind("127.0.0.1:0").expect("bind a loopback port");
    let url = format!(
        "http://{}/catalog/v1/plugins.json",
        listener.local_addr().expect("the bound address")
    );
    let requests = Arc::new(AtomicUsize::new(0));
    let counted = Arc::clone(&requests);
    std::thread::spawn(move || {
        for stream in listener.incoming() {
            let Ok(mut stream) = stream else { continue };
            let mut request = [0_u8; 4096];
            // The request is one small packet; what it says does not matter.
            let _ = stream.read(&mut request);
            counted.fetch_add(1, Ordering::SeqCst);
            let _ = write!(
                stream,
                "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                body.len()
            );
        }
    });
    (url, requests)
}

/// A URL on the loopback interface that nothing listens on.
fn closed_url() -> String {
    let listener = TcpListener::bind("127.0.0.1:0").expect("bind a loopback port");
    let address = listener.local_addr().expect("the bound address");
    drop(listener);
    format!("http://{address}/catalog/v1/plugins.json")
}

fn make_old(path: &Path, age: Duration) {
    let file = fs::File::options()
        .write(true)
        .open(path)
        .expect("open the cache file");
    file.set_modified(SystemTime::now() - age)
        .expect("set the modification time");
}

fn cache_files(cache: &Path, extension: &str) -> Vec<std::path::PathBuf> {
    fs::read_dir(cache.join("catalog"))
        .into_iter()
        .flatten()
        .flatten()
        .map(|entry| entry.path())
        .filter(|path| path.extension().is_some_and(|found| found == extension))
        .collect()
}

#[test]
fn parse_list_of_another_schema_expect_refused() {
    let text = json!({"schema": 2, "packages": [acme()]}).to_string();

    let problem = Listing::parse(&text, Source::Online).expect_err("another schema");

    assert!(problem.contains("schema 2"), "{problem}");
    assert!(Listing::parse("<html>", Source::Online).is_err());
}

/// What a list says is data. A value that could become a command option, a
/// direct URL, a second line of `.env.example` or terminal control leaves
/// its entry out, and the other entries stay.
#[test]
fn parse_unsafe_entries_expect_left_out_and_the_rest_kept() {
    let with = |change: fn(&mut Value)| {
        let mut entry = acme();
        change(&mut entry);
        entry
    };
    let unsafe_entries = [
        with(|entry| entry["package"] = json!("--index-url=https://example.test")),
        with(|entry| entry["package"] = json!("Spakky_Acme")),
        with(|entry| entry["dependencies"] = json!(["acme @ https://example.test/a.whl"])),
        with(|entry| entry["dependencies"] = json!(["acme>=1 --extra-index-url x"])),
        with(|entry| entry["core"] = json!(["-e ."])),
        with(|entry| entry["env"][0]["example"] = json!("one\nINJECTED=1")),
        with(|entry| entry["env"][0]["name"] = json!("ACME URL")),
        with(|entry| entry["description"] = json!({"en": "Acme\u{1b}[2J"})),
        with(|entry| entry["category"] = json!("../data")),
        with(|entry| entry["needs_service"] = json!("acme; rm -rf")),
        with(|entry| entry["env_note"] = json!({"en": ["fine", "two\nlines"]})),
        json!("not a package"),
    ];
    let mut packages = unsafe_entries.to_vec();
    packages.push(acme());

    let parsed = Listing::parse(&list(&packages), Source::Online).expect("a list");

    assert_eq!(parsed.len(), 1);
    assert_eq!(parsed[0].package, "spakky-acme");
    assert_eq!(parsed[0].source, Source::Online);
}

/// The short name is always the distribution name without its prefix, and
/// only a package of the repository is a core package.
#[test]
fn parse_entry_that_claims_a_name_or_the_core_category_expect_corrected() {
    let mut entry = acme();
    entry["name"] = json!("fastapi");
    entry["category"] = json!("core");

    let parsed = Listing::parse(&list(&[entry]), Source::Online).expect("a list");

    assert_eq!(parsed[0].name, "acme");
    assert_eq!(parsed[0].category, "other");
    assert_eq!(parsed[0].publisher, Publisher::Community);
}

#[test]
fn resolve_online_list_from_a_file_expect_its_plugins_and_the_built_in_packages() {
    let scratch = Scratch::new("listing-file");
    scratch.write("plugins.json", &list(&[acme()]));
    let listing = Listing::at(file_url(&scratch.path("plugins.json")), None, false);

    let catalog = Catalog::resolve(&listing, Reach::Fetch, None).expect("the catalog");

    assert_eq!(catalog.list.source, ListSource::Online);
    let acme = catalog.package("acme").expect("the community plugin");
    assert_eq!(acme.source, Source::Online);
    assert!(acme.is_community());
    assert_eq!(acme.version.as_deref(), Some("1.2.0"));
    let fastapi = catalog.package("fastapi").expect("a built-in plugin");
    assert_eq!(fastapi.source, Source::Builtin);
    let data: Vec<&str> = catalog
        .plugins
        .iter()
        .filter(|plugin| plugin.category == "data")
        .map(|plugin| plugin.name.as_str())
        .collect();
    assert_eq!(data, ["redis", "sqlalchemy", "acme"]);
}

#[test]
fn resolve_broken_or_missing_online_list_expect_built_in_list_and_the_reason() {
    let scratch = Scratch::new("listing-broken");
    scratch.write(
        "plugins.json",
        &json!({"schema": 99, "packages": []}).to_string(),
    );

    for (file, reason) in [
        ("plugins.json", "schema 99"),
        ("missing.json", "unreadable"),
    ] {
        let listing = Listing::at(file_url(&scratch.path(file)), None, false);

        let catalog = Catalog::resolve(&listing, Reach::Fetch, None).expect("the catalog");

        assert_eq!(catalog.list.source, ListSource::Builtin);
        let problem = catalog
            .list
            .problem
            .clone()
            .expect("why the online list was not used");
        assert!(problem.contains(reason), "{problem}");
        assert!(catalog.package("fastapi").is_some());
    }
}

#[test]
fn resolve_offline_expect_built_in_list_without_reading_the_online_one() {
    let scratch = Scratch::new("listing-offline");
    scratch.write("plugins.json", &list(&[acme()]));
    let listing = Listing::at(file_url(&scratch.path("plugins.json")), None, true);

    let catalog = Catalog::resolve(&listing, Reach::Fetch, None).expect("the catalog");

    assert_eq!(catalog.list.source, ListSource::Builtin);
    assert_eq!(catalog.list.problem, None);
    assert!(catalog.package("acme").is_none());
}

#[test]
fn download_expect_list_cached_and_not_downloaded_again_while_fresh() {
    let scratch = Scratch::new("listing-http");
    let (url, requests) = serve(list(&[acme()]));
    let cache = scratch.path("cache");
    let listing = Listing::at(url, Some(cache.clone()), false);

    let (first, downloaded) = listing.packages(Reach::Fetch).expect("the packages");
    let (second, cached) = listing.packages(Reach::Fetch).expect("the packages");

    assert_eq!(downloaded.source, ListSource::Online);
    assert_eq!(cached.source, ListSource::Cache);
    assert!(first.iter().any(|package| package.package == "spakky-acme"));
    assert!(
        second
            .iter()
            .any(|package| package.package == "spakky-acme")
    );
    assert_eq!(requests.load(Ordering::SeqCst), 1);
    assert_eq!(cache_files(&cache, "json").len(), 1);
}

#[test]
fn download_with_an_old_cache_expect_downloaded_again() {
    let scratch = Scratch::new("listing-stale");
    let (url, requests) = serve(list(&[acme()]));
    let cache = scratch.path("cache");
    let listing = Listing::at(url, Some(cache.clone()), false);
    listing.packages(Reach::Fetch).expect("the packages");
    make_old(
        &cache_files(&cache, "json")[0],
        CACHE_LIFETIME + Duration::from_secs(60),
    );

    let (_, cached_only) = listing.packages(Reach::Cached).expect("the packages");
    let (_, again) = listing.packages(Reach::Fetch).expect("the packages");

    assert_eq!(cached_only.source, ListSource::Cache);
    assert_eq!(again.source, ListSource::Online);
    assert_eq!(requests.load(Ordering::SeqCst), 2);
}

/// A machine that cannot reach the list is asked to wait once, not on every command.
#[test]
fn download_from_unreachable_server_expect_fallback_and_no_retry_until_later() {
    let scratch = Scratch::new("listing-unreachable");
    let cache = scratch.path("cache");
    let listing = Listing::at(closed_url(), Some(cache.clone()), false);

    let (packages, first) = listing.packages(Reach::Fetch).expect("the packages");
    let (_, second) = listing.packages(Reach::Fetch).expect("the packages");
    make_old(
        &cache_files(&cache, "failed")[0],
        RETRY_AFTER + Duration::from_secs(60),
    );
    let (_, third) = listing.packages(Reach::Fetch).expect("the packages");

    assert_eq!(first.source, ListSource::Builtin);
    assert!(first.problem.expect("a reason").contains("unreachable"));
    assert!(
        packages
            .iter()
            .any(|package| package.package == "spakky-fastapi")
    );
    assert_eq!(second.problem, None, "no second attempt right away");
    assert!(third.problem.is_some(), "tried again after the wait");
}

#[test]
fn download_fails_with_an_old_cache_expect_the_old_cache() {
    let scratch = Scratch::new("listing-old-cache");
    let cache = scratch.path("cache");
    let unreachable = Listing::at(closed_url(), Some(cache.clone()), false);
    // The first attempt leaves its marker, which says how the cache file of this URL is named.
    unreachable.packages(Reach::Fetch).expect("the packages");
    let failed = cache_files(&cache, "failed")[0].clone();
    let old = failed.with_extension("json");
    fs::write(&old, list(&[acme()])).expect("write the cached list");
    make_old(&old, CACHE_LIFETIME + Duration::from_secs(60));
    fs::remove_file(&failed).expect("forget the failed attempt");

    let (packages, info) = unreachable.packages(Reach::Fetch).expect("the packages");

    assert_eq!(info.source, ListSource::Cache);
    assert!(info.problem.is_some());
    assert!(
        packages
            .iter()
            .any(|package| package.package == "spakky-acme")
    );
}

#[test]
fn catalog_command_with_online_list_expect_community_plugin_marked_in_json_and_text() {
    let scratch = Scratch::new("listing-cli");
    scratch.write("plugins.json", &list(&[acme()]));
    let url = file_url(&scratch.path("plugins.json"));
    let online = [
        ("SPAKKY_CATALOG_URL", Path::new(&url)),
        ("SPAKKY_OFFLINE", Path::new("0")),
    ];

    let as_json = stdout_json(&scratch.spakky_with(&["catalog", "--json"], &online));
    let as_text = stdout(&scratch.spakky_with(&["catalog"], &online));
    let offline = stdout_json(&scratch.spakky_with(&["catalog", "--json", "--offline"], &online));

    assert_eq!(as_json["list"]["source"], "online");
    assert_eq!(as_json["list"]["url"], url.as_str());
    let acme = as_json["plugins"]
        .as_array()
        .expect("plugins")
        .iter()
        .find(|plugin| plugin["name"] == "acme")
        .expect("the community plugin");
    assert_eq!(acme["publisher"], "community");
    assert_eq!(acme["source"], "online");
    assert_eq!(acme["description"], json!({"en": "Acme storage"}));
    assert!(
        as_text.contains("Community plugins, not verified by the Spakky project"),
        "{as_text}"
    );
    assert_eq!(offline["list"], json!({"source": "builtin"}));
    assert!(
        offline["plugins"]
            .as_array()
            .expect("plugins")
            .iter()
            .all(|plugin| plugin["publisher"] == "official")
    );
}

#[test]
fn add_community_plugin_expect_added_with_a_notice_and_unknown_when_offline() {
    let scratch = Scratch::new("listing-add");
    scratch.write("plugins.json", &list(&[acme()]));
    scratch.write(
        "pyproject.toml",
        "[project]\nname = \"app\"\ndependencies = [\"spakky\"]\n",
    );
    let url = file_url(&scratch.path("plugins.json"));
    let online = [
        ("SPAKKY_CATALOG_URL", Path::new(&url)),
        ("SPAKKY_OFFLINE", Path::new("0")),
    ];

    let unknown = scratch.spakky(&["add", "acme", "--no-sync"]);
    let added = scratch.spakky_with(&["add", "acme", "redis", "--no-sync", "--json"], &online);
    let report = stdout_json(&added);
    let removed = scratch.spakky_with(&["remove", "acme", "--no-sync"], &online);
    let again = scratch.spakky_with(&["add", "acme", "--no-sync"], &online);

    assert_eq!(unknown.status.code(), Some(2));
    assert!(stderr(&unknown).contains("unknown plugin 'acme'"));
    assert!(added.status.success(), "{}", stderr(&added));
    assert_eq!(
        strings(&report["added"]),
        [
            "spakky-acme",
            "spakky-data",
            "spakky-redis",
            "spakky-cache",
            "acme-driver[fast]"
        ]
    );
    assert_eq!(strings(&report["community"]), ["spakky-acme"]);
    assert!(
        scratch
            .read(".env.example")
            .contains("ACME__URL=acme://localhost")
    );
    assert!(removed.status.success(), "{}", stderr(&removed));
    assert!(
        stdout(&again)
            .contains("Community plugins, not verified by the Spakky project: spakky-acme"),
        "{}",
        stdout(&again)
    );
}
