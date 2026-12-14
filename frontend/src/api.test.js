// Run with `npm test`. Uses Node's own test runner, so there is no extra library.
import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";

const stored = new Map();
Object.defineProperty(globalThis, "localStorage", {
  value: {
    getItem: (key) => stored.get(key) ?? null,
    setItem: (key, value) => stored.set(key, value),
    removeItem: (key) => stored.delete(key),
  },
});
const { ApiError, api, errorLines, login, logout, restoreSession, setSessionExpiredHandler } = await import("./api.js");

let calls; // Every request that was sent: "GET /api/cart/ token-1"
let expired;

/** answer(path, token) gives [status, body]. */
function serverAnswers(answer) {
  globalThis.fetch = async (path, { method, headers }) => {
    const token = headers.Authorization?.replace("Bearer ", "") ?? "-";
    calls.push(`${method} ${path} ${token}`);
    const [status, body] = answer(path, token);
    return new Response(status === 204 ? null : JSON.stringify(body), { status });
  };
}

const error = (code, message = code, details = {}) => ({ error: { code, message, details } });

beforeEach(async () => {
  calls = [];
  expired = 0;
  setSessionExpiredHandler(() => (expired += 1));
  serverAnswers(() => [200, { access: "old", refresh: "refresh-1" }]);
  await login("asha@example.com", "pw");
  calls = [];
});

test("an expired access token is refreshed and the request repeated", async () => {
  serverAnswers((path, token) => {
    if (path.includes("refresh")) return [200, { access: "new" }];
    return token === "new" ? [200, { items: [] }] : [401, error("TOKEN_NOT_VALID")];
  });

  assert.deepEqual(await api.get("/api/cart/"), { items: [] });
  assert.deepEqual(calls, ["GET /api/cart/ old", "POST /api/auth/token/refresh/ -", "GET /api/cart/ new"]);
});

test("simultaneous 401s share one refresh", async () => {
  serverAnswers((path, token) => {
    if (path.includes("refresh")) return [200, { access: "new" }];
    return token === "new" ? [200, {}] : [401, error("TOKEN_NOT_VALID")];
  });

  await Promise.all([api.get("/a"), api.get("/b"), api.get("/c")]);
  assert.equal(calls.filter((call) => call.includes("refresh")).length, 1);
});

test("a second 401 is final, so there is no endless loop", async () => {
  serverAnswers((path) => (path.includes("refresh") ? [200, { access: "new" }] : [401, error("NOT_AUTHENTICATED")]));

  await assert.rejects(api.get("/api/cart/"), { status: 401 });
  assert.equal(calls.length, 3);
});

test("a refused refresh token ends the session", async () => {
  serverAnswers(() => [401, error("TOKEN_NOT_VALID")]);

  await assert.rejects(api.get("/api/cart/"), { status: 401 });
  assert.equal(expired, 1);
  assert.equal(stored.size, 0);
  assert.equal(await restoreSession(), false);
});

test("a server error during the refresh does not log the user out", async () => {
  serverAnswers((path) => (path.includes("refresh") ? [503, error("DATABASE_UNAVAILABLE")] : [401, error("X")]));

  await assert.rejects(api.get("/api/cart/"), { code: "DATABASE_UNAVAILABLE" });
  assert.equal(expired, 0);
  assert.equal(stored.get("refresh_token"), "refresh-1");
});

test("a wrong password is not answered with a refresh", async () => {
  serverAnswers(() => [204]);
  await logout();
  calls = [];
  serverAnswers(() => [401, error("INVALID_CREDENTIALS")]);

  await assert.rejects(login("asha@example.com", "wrong"), { code: "INVALID_CREDENTIALS" });
  assert.equal(calls.length, 1);
});

test("the Idempotency-Key is kept when the request is repeated", async () => {
  const keys = [];
  globalThis.fetch = async (path, { headers }) => {
    if (path.includes("refresh")) return Response.json({ access: "new" });
    keys.push(headers["Idempotency-Key"]);
    return Response.json({}, { status: keys.length === 1 ? 401 : 201 });
  };

  await api.post("/api/checkout/", {}, { "Idempotency-Key": "key-1" });
  assert.deepEqual(keys, ["key-1", "key-1"]);
});

test("a file upload is sent as a form, not as JSON", async () => {
  let sent;
  globalThis.fetch = async (path, options) => {
    sent = options;
    return Response.json({}, { status: 201 });
  };
  const form = new FormData();

  await api.post("/api/admin/products/1/images/", form);
  assert.equal(sent.body, form);
  assert.equal(sent.headers["Content-Type"], undefined);
});

test("no connection and non-JSON answers give readable errors", async () => {
  globalThis.fetch = async () => {
    throw new TypeError("Failed to fetch");
  };
  await assert.rejects(api.get("/api/cart/"), { status: 0, code: "NETWORK_ERROR" });

  globalThis.fetch = async () => new Response("<h1>Bad gateway</h1>", { status: 502 });
  await assert.rejects(api.get("/api/cart/"), { message: "Something went wrong (502). Please try again." });
});

test("errorLines turns our error details into text", () => {
  const invalid = new ApiError(400, "VALIDATION_ERROR", "Not valid.", {
    postal_code: ["This field is required."],
    non_field_errors: ["Something else."],
  });
  assert.deepEqual(errorLines(invalid), ["Not valid.", "Postal code: This field is required.", "Something else."]);

  const stock = new ApiError(409, "ITEMS_UNAVAILABLE", "Some items are gone.", {
    items: [
      { name: "Lamp", reason: "INSUFFICIENT_STOCK", requested: 3, available: 1 },
      { name: "Bulb", reason: "PRODUCT_UNAVAILABLE" },
    ],
  });
  assert.deepEqual(errorLines(stock).slice(1), [
    "Lamp: you asked for 3, but only 1 are available.",
    "Bulb is no longer sold.",
  ]);

  const transition = new ApiError(409, "INVALID_TRANSITION", "Not possible.", { from_status: "SHIPPED" });
  assert.deepEqual(errorLines(transition), ["Not possible."]);
});
