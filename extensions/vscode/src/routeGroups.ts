import { Route } from "./cliModel";

/** One kind of entry point the Endpoints view lists together. */
export interface RouteKind {
  kind: string;
  label: string;
  icon: string;
}

/** The order the kinds are listed in: from what the outside calls down to what runs on a timer. */
export const ROUTE_KINDS: readonly RouteKind[] = [
  { kind: "http", label: "HTTP", icon: "globe" },
  { kind: "websocket", label: "WebSocket", icon: "broadcast" },
  { kind: "grpc", label: "gRPC", icon: "plug" },
  { kind: "cli", label: "CLI", icon: "terminal" },
  { kind: "event", label: "Events", icon: "symbol-event" },
  { kind: "task", label: "Tasks", icon: "checklist" },
  { kind: "schedule", label: "Schedules", icon: "watch" },
];

const OTHER: RouteKind = { kind: "other", label: "Other", icon: "symbol-misc" };

/** The routes one plugin registers, which no file of the project declares. */
export interface ProvidedRoutes {
  by: string;
  routes: Route[];
}

export interface RouteGroup {
  kind: RouteKind;
  /** The routes the project's own code declares. */
  routes: Route[];
  /** The routes plugins register, by plugin. */
  provided: ProvidedRoutes[];
}

/** Whether a plugin registers the route, not a file of the project. */
export function isProvided(route: Route): boolean {
  return route.file === null;
}

function byPlugin(routes: readonly Route[]): ProvidedRoutes[] {
  const groups: ProvidedRoutes[] = [];
  for (const route of routes) {
    const by = route.provided_by ?? "";
    let group = groups.find((candidate) => candidate.by === by);
    if (!group) {
      group = { by, routes: [] };
      groups.push(group);
    }
    group.routes.push(route);
  }
  return groups.sort((left, right) => left.by.localeCompare(right.by));
}

/** `GreetingController.greet`, or the plugin that registers the route. */
export function handlerOf(route: Route): string {
  if (route.controller && route.handler) {
    return `${route.controller}.${route.handler}`;
  }
  return route.provided_by ?? route.handler ?? route.controller ?? "";
}

/** What a route is called in its row: the path, or the handler for a kind without paths. */
export function titleOf(route: Route): string {
  return route.path ?? handlerOf(route);
}

/** Whether a route has the words of `filter` in its method, path, handler or detail. */
export function matches(route: Route, filter: string): boolean {
  const words = filter.toLowerCase().split(/\s+/).filter(Boolean);
  const text = [route.kind, route.method, route.path, handlerOf(route), route.detail, route.file]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();
  return words.every((word) => text.includes(word));
}

/**
 * Sorts the routes into kinds, each by path then method. The routes a plugin registers are
 * kept apart from the project's own, by plugin. Only the routes that match `filter` are kept.
 */
export function groupRoutes(routes: readonly Route[], filter = ""): RouteGroup[] {
  const known = new Set(ROUTE_KINDS.map((kind) => kind.kind));
  const kept = routes.filter((route) => matches(route, filter));
  return [...ROUTE_KINDS, OTHER]
    .map((kind) => {
      const sorted = kept
        .filter((route) => (kind === OTHER ? !known.has(route.kind) : route.kind === kind.kind))
        .sort(
          (left, right) =>
            titleOf(left).localeCompare(titleOf(right)) || (left.method ?? "").localeCompare(right.method ?? ""),
        );
      return {
        kind,
        routes: sorted.filter((route) => !isProvided(route)),
        provided: byPlugin(sorted.filter(isProvided)),
      };
    })
    .filter((group) => group.routes.length > 0 || group.provided.length > 0);
}

const HTTP = "http";
const BROWSER_METHOD = "GET";

/** Whether a browser can show the route: a GET whose path is known and has no parameter to fill in. */
export function opensInBrowser(route: Route): boolean {
  return route.kind === HTTP && route.method === BROWSER_METHOD && route.resolved && !!route.path && !route.path.includes("{");
}

/** Whether a request to the route can be written out: an HTTP route with a method and a known path. */
export function hasRequest(route: Route): boolean {
  return route.kind === HTTP && route.resolved && !!route.path && !!route.method;
}

/** The URL of a route on an application that listens at `base` (`http://127.0.0.1:8000`). */
export function urlOf(base: string, route: Route): string {
  return base.replace(/\/+$/, "") + (route.path ?? "");
}

function quoted(word: string): string {
  return `'${word.replace(/'/g, `'\\''`)}'`;
}

/** A `curl` command line for a route; path parameters stay as `{name}` for the reader to fill in. */
export function curlOf(base: string, route: Route): string {
  const method = route.method ?? BROWSER_METHOD;
  const request = method === BROWSER_METHOD ? "" : `-X ${method} `;
  return `curl -i ${request}${quoted(urlOf(base, route))}`;
}
