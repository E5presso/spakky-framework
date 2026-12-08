import { Catalog, CatalogKind, CatalogPackage, InfoPackage, InfoProject, Route } from "../cliModel";

/** Invented data in the shapes `spakky ... --json` prints, for the tests of the view models. */
export function plugin(name: string, category: string, extra: Partial<CatalogPackage> = {}): CatalogPackage {
  return {
    name,
    package: `spakky-${name}`,
    description: `${name} support`,
    category,
    core: [],
    dependencies: [],
    env: [],
    ...extra,
  };
}

export function kind(name: string, category: string, requires: string[] = []): CatalogKind {
  return { name, aliases: [], description: `A ${name}`, category, icon: "symbol-class", directory: category, suffix: "", requires };
}

export const CATALOG: Catalog = {
  templates: [
    { name: "web", description: "HTTP API", title: "HTTP API with FastAPI", example: "Starts with one controller.", icon: "globe", plugins: ["fastapi"], run: { kind: "asgi", target: "{package}.main:api" } },
    { name: "minimal", description: "Container only", icon: "symbol-class", plugins: [], run: { kind: "module", target: "{package}.main" } },
    { name: "odd", description: "Unknown kind", icon: "question", plugins: [], run: { kind: "wsgi", target: "{package}.main" } },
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
    { kind: "asgi", description: "ASGI", summary: "Served by uvicorn", command: ["uvicorn", "{target}"], port: 8000 },
    { kind: "module", description: "Module", command: ["python", "-m", "{target}"] },
  ],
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
