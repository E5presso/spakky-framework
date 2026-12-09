import { Catalog, CatalogKind, CatalogPackage, InfoPackage, InfoProject, Route } from "../cliModel";

/** Invented data in the shapes `spakky ... --json` prints, for the tests of the view models. */
export function plugin(name: string, category: string, extra: Partial<CatalogPackage> = {}): CatalogPackage {
  return {
    name,
    package: `spakky-${name}`,
    description: { en: `${name} support`, ko: `${name} 지원` },
    category,
    core: [],
    dependencies: [],
    env: [],
    ...extra,
  };
}

export function kind(name: string, category: string, requires: string[] = []): CatalogKind {
  return { name, aliases: [], description: { en: `A ${name}` }, category, icon: "symbol-class", directory: category, suffix: "", requires };
}

export const CATALOG: Catalog = {
  templates: [
    { name: "web", description: { en: "HTTP API" }, title: { en: "HTTP API with FastAPI", ko: "FastAPI로 만드는 HTTP API" }, example: { en: "Starts with one controller." }, icon: "globe", plugins: ["fastapi"], run: { kind: "asgi", target: "{package}.main:api" } },
    { name: "minimal", description: { en: "Container only" }, icon: "symbol-class", plugins: [], run: { kind: "module", target: "{package}.main" } },
    { name: "odd", description: { en: "Unknown kind" }, icon: "question", plugins: [], run: { kind: "wsgi", target: "{package}.main" } },
  ],
  core: [plugin("domain", "core"), plugin("data", "core")],
  plugins: [
    plugin("fastapi", "web"),
    plugin("sqlalchemy", "data", { core: ["spakky-data"] }),
    plugin("redis", "data", { needs_service: "redis" }),
    plugin("grpc", "web"),
  ],
  generate: [
    kind("usecase", "application"),
    kind("entity", "domain", ["spakky-domain"]),
    kind("controller", "interfaces", ["spakky-fastapi"]),
    kind("configuration", "infrastructure", ["pydantic-settings"]),
    kind("plugin", "plugin"),
    kind("saga", "orchestration"),
  ],
  run: [
    { kind: "asgi", description: { en: "ASGI" }, summary: { en: "Served by uvicorn", ko: "uvicorn으로 실행" }, command: ["uvicorn", "{target}"], port: 8000 },
    { kind: "module", description: { en: "Module" }, command: ["python", "-m", "{target}"] },
  ],
  categories: [
    { name: "web", title: { en: "Web", ko: "웹" }, icon: "globe" },
    { name: "data", title: { en: "Data", ko: "데이터" }, icon: "database" },
    { name: "core", title: { en: "Core", ko: "코어" }, icon: "package" },
  ],
  list: { source: "online", url: "https://example.test/plugins.json" },
};

export function installed(name: string, role: string, version: string | null, requirement: string | null = name): InfoPackage {
  return { name, version, requirement, role, short_name: null, category: null };
}

export function project(packages: InfoPackage[], from = "uv.lock"): InfoProject {
  return {
    name: "shop",
    version: "0.1.0",
    directory: "/work/shop",
    package: "shop",
    run: { kind: "asgi", target: "shop.main:api" },
    python: { pinned: "3.12", requires: ">=3.12" },
    packages_from: from,
    packages,
    plugins: packages.filter((item) => item.role === "plugin").map((item) => item.name),
  };
}

export function route(extra: Partial<Route>): Route {
  return {
    kind: "http",
    method: "GET",
    path: "/",
    resolved: true,
    detail: null,
    controller: "ShopController",
    handler: "index",
    file: "src/shop/main.py",
    line: 1,
    provided_by: null,
    ...extra,
  };
}
