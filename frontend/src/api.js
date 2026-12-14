// The only file that calls fetch(). Everything else uses api.get(), api.post() and so on.

// The access token lives in memory only, the refresh token in localStorage so that a page reload keeps the login (A27).
const REFRESH_KEY = "refresh_token";
let accessToken = null;
let runningRefresh = null;
let onSessionExpired = () => {};

export class ApiError extends Error {
  constructor(status, code, message, details = {}) {
    super(message);
    this.status = status; // 0 means that no answer arrived at all.
    this.code = code;
    this.details = details;
  }
}

export const api = {
  get: (path) => requestJson(path),
  post: (path, body, headers) => requestJson(path, { method: "POST", body, headers }),
  patch: (path, body) => requestJson(path, { method: "PATCH", body }),
  delete: (path) => requestJson(path, { method: "DELETE" }),
  // A plain <a href> could not send the access token, so the file is fetched here.
  getFile: async (path) => (await request(path)).blob(),
};

// --- Login state ---

export async function login(email, password) {
  const tokens = await api.post("/api/auth/login/", { email, password });
  accessToken = tokens.access;
  localStorage.setItem(REFRESH_KEY, tokens.refresh);
}

export async function logout() {
  const refresh = localStorage.getItem(REFRESH_KEY);
  forgetTokens();
  if (refresh) await api.post("/api/auth/logout/", { refresh });
}

/** After a page reload only the refresh token is left. Returns whether the user is still logged in. */
export function restoreSession() {
  return refreshAccessToken();
}

/** The callback runs when the refresh token is no longer accepted. */
export function setSessionExpiredHandler(handler) {
  onSessionExpired = handler;
}

function forgetTokens() {
  accessToken = null;
  localStorage.removeItem(REFRESH_KEY);
}

// --- Requests ---

async function requestJson(path, options) {
  const response = await request(path, options);
  return response.status === 204 ? null : response.json();
}

async function request(path, options) {
  const sentToken = accessToken !== null;
  let response = await send(path, options);
  // Once only: if the new token is refused as well, the 401 is the final answer.
  if (response.status === 401 && sentToken && (await refreshAccessToken())) {
    response = await send(path, options);
  }
  if (!response.ok) throw await toApiError(response);
  return response;
}

async function send(path, { method = "GET", body, headers = {} } = {}) {
  const allHeaders = { ...headers };
  // A form with a file is sent as it is. The browser then sets the Content-Type itself, as only it knows the boundary.
  const isForm = body instanceof FormData;
  if (body !== undefined && !isForm) allHeaders["Content-Type"] = "application/json";
  if (accessToken) allHeaders.Authorization = `Bearer ${accessToken}`;
  try {
    return await fetch(path, { method, headers: allHeaders, body: isForm ? body : JSON.stringify(body) });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "The server could not be reached. Check your connection and try again.");
  }
}

/** Several requests can get a 401 at the same moment. They all wait for the same refresh. */
function refreshAccessToken() {
  runningRefresh ??= fetchAccessToken().finally(() => {
    runningRefresh = null;
  });
  return runningRefresh;
}

async function fetchAccessToken() {
  const refresh = localStorage.getItem(REFRESH_KEY);
  if (!refresh) return false;
  accessToken = null;
  const response = await send("/api/auth/token/refresh/", { method: "POST", body: { refresh } });
  if (response.ok) {
    accessToken = (await response.json()).access;
    return true;
  }
  // Only a 401 means that the login is over. After a server error the refresh token may still be good.
  if (response.status !== 401) throw await toApiError(response);
  forgetTokens();
  onSessionExpired();
  return false;
}

// --- Errors: {"error": {"code", "message", "details"}} ---

async function toApiError(response) {
  const body = await response.json().catch(() => null); // A proxy may answer with HTML.
  if (!body?.error) {
    return new ApiError(response.status, "UNKNOWN", `Something went wrong (${response.status}). Please try again.`);
  }
  const { code, message, details } = body.error;
  return new ApiError(response.status, code, message, details);
}

/** One line per problem, ready to show: ["The submitted data is not valid.", "Postal code: This field is required."] */
export function errorLines(error) {
  const lines = [error.message];
  for (const [field, value] of Object.entries(error.details ?? {})) {
    if (!Array.isArray(value)) continue; // For example {"order_status": "SHIPPED"}: meant for code, not for people.
    for (const problem of value) {
      if (typeof problem === "string") lines.push(field === "non_field_errors" ? problem : `${label(field)}: ${problem}`);
      else if (problem.name) lines.push(itemLine(problem));
    }
  }
  return lines;
}

/** Checkout lists every item that cannot be bought (A11). */
function itemLine({ name, reason, requested, available }) {
  if (reason === "PRODUCT_UNAVAILABLE") return `${name} is no longer sold.`;
  return `${name}: you asked for ${requested}, but only ${available} are available.`;
}

function label(field) {
  const words = field.replaceAll("_", " ");
  return words[0].toUpperCase() + words.slice(1);
}
