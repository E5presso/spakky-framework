import * as assert from "node:assert";
import { test } from "node:test";
import { curlOf, groupRoutes, handlerOf, hasRequest, opensInBrowser, titleOf, urlOf } from "../routeGroups";
import { route } from "./fixtures";

const ROUTES = [
  route({ kind: "task", method: null, path: null, controller: "MailTasks", handler: "send" }),
  route({ path: "/orders", method: "POST", handler: "place" }),
  route({ path: "/orders", method: "GET", handler: "list" }),
  route({ path: "/health", controller: null, handler: null, file: null, line: null, provided_by: "spakky-actuator" }),
  route({ path: "/items/{item_id}", method: "DELETE", handler: "remove" }),
  route({ kind: "event", method: null, path: null, controller: "BillingHandler", handler: "on_order_placed", detail: "OrderPlaced" }),
  route({ kind: "webhook", method: null, path: "/hook" }),
];

test("routes are grouped by kind in a fixed order, an unknown kind last", () => {
  const groups = groupRoutes(ROUTES);

  assert.deepStrictEqual(
    groups.map((group) => [group.kind.label, group.routes.length]),
    [
      ["HTTP", 3],
      ["Events", 1],
      ["Tasks", 1],
      ["Other", 1],
    ],
  );
});

test("within a kind routes are sorted by path then method, those of a plugin apart by plugin", () => {
  const more = [
    ...ROUTES,
    route({ path: "/info", controller: null, handler: null, file: null, line: null, provided_by: "spakky-actuator" }),
    route({ path: "/docs", controller: null, handler: null, file: null, line: null, provided_by: "spakky-fastapi" }),
  ];
  const [http] = groupRoutes(more);

  assert.deepStrictEqual(
    http.routes.map((item) => `${item.method} ${item.path}`),
    ["DELETE /items/{item_id}", "GET /orders", "POST /orders"],
  );
  assert.deepStrictEqual(
    http.provided.map((group) => [group.by, group.routes.map((item) => item.path)]),
    [
      ["spakky-actuator", ["/health", "/info"]],
      ["spakky-fastapi", ["/docs"]],
    ],
  );
});

test("a kind whose only routes come from a plugin is still listed", () => {
  const groups = groupRoutes([route({ path: "/health", file: null, line: null, provided_by: "spakky-actuator" })]);

  assert.deepStrictEqual(groups.map((group) => [group.kind.label, group.routes.length, group.provided.length]), [["HTTP", 0, 1]]);
});

test("the filter keeps the routes that have every word, in any of their fields", () => {
  const titles = (filter: string) =>
    groupRoutes(ROUTES, filter).flatMap((group) =>
      [...group.routes, ...group.provided.flatMap((provided) => provided.routes)].map(titleOf),
    );

  assert.deepStrictEqual(titles("orders"), ["/orders", "/orders"]);
  assert.deepStrictEqual(titles("POST orders"), ["/orders"]);
  assert.deepStrictEqual(titles("orderplaced"), ["BillingHandler.on_order_placed"]);
  assert.deepStrictEqual(titles("actuator"), ["/health"]);
  assert.deepStrictEqual(titles("nothing-has-this"), []);
  assert.strictEqual(titles("  ").length, ROUTES.length);
});

test("a route is named by its path, or by its handler when it has none", () => {
  assert.strictEqual(titleOf(ROUTES[1]), "/orders");
  assert.strictEqual(titleOf(ROUTES[0]), "MailTasks.send");
  assert.strictEqual(handlerOf(ROUTES[3]), "spakky-actuator");
});

test("only a GET with a literal path and no parameter opens in a browser", () => {
  assert.ok(opensInBrowser(route({ path: "/orders" })));
  assert.ok(!opensInBrowser(route({ path: "/orders/{id}" })));
  assert.ok(!opensInBrowser(route({ path: "/orders", method: "POST" })));
  assert.ok(!opensInBrowser(route({ path: "<dynamic>", resolved: false })));
  assert.ok(!opensInBrowser(route({ kind: "websocket", path: "/ws" })));
});

test("a request can be written for an HTTP route with a method and a literal path", () => {
  assert.ok(hasRequest(route({ path: "/orders/{id}", method: "DELETE" })));
  assert.ok(!hasRequest(route({ path: "<dynamic>", resolved: false })));
  assert.ok(!hasRequest(route({ kind: "event", method: null, path: null })));
});

test("the URL joins the address and the path with one slash", () => {
  assert.strictEqual(urlOf("http://127.0.0.1:8000", route({ path: "/orders" })), "http://127.0.0.1:8000/orders");
  assert.strictEqual(urlOf("http://127.0.0.1:8000/", route({ path: "/orders" })), "http://127.0.0.1:8000/orders");
});

test("the curl command names the method unless it is GET and quotes the URL", () => {
  assert.strictEqual(curlOf("http://127.0.0.1:8000", route({ path: "/orders" })), "curl -i 'http://127.0.0.1:8000/orders'");
  assert.strictEqual(
    curlOf("http://127.0.0.1:8000", route({ path: "/items/{item_id}", method: "DELETE" })),
    "curl -i -X DELETE 'http://127.0.0.1:8000/items/{item_id}'",
  );
  assert.strictEqual(
    curlOf("http://127.0.0.1:8000", route({ path: "/it's" })),
    "curl -i 'http://127.0.0.1:8000/it'\\''s'",
  );
});
