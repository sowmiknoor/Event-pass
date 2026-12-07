// Thin fetch wrapper: adds the JWT, parses JSON, throws on HTTP errors.
// Empty responses (e.g. 204 No Content from "remove"/"cancel" actions) return null.
const BASE = import.meta.env.VITE_API_URL || "";

export async function api(path, { method = "GET", body, headers = {} } = {}) {
  const token = localStorage.getItem("eventpass_token");
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: {
      ...(body !== undefined && { "Content-Type": "application/json" }),
      ...(token && { Authorization: `Bearer ${token}` }),
      ...headers,
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const text = res.status === 204 ? "" : await res.text();
  let data = null;
  if (text) {
    const isJson = res.headers.get("content-type")?.includes("json");
    try {
      data = isJson ? JSON.parse(text) : text;
    } catch {
      data = text;
    }
  }
  if (!res.ok) {
    const detail = data && typeof data === "object" ? data.detail : data;
    throw new Error(Array.isArray(detail) ? detail.map((d) => d.msg.replace(/^Value error, /, "")).join(", ")
      : detail || `${res.status} ${res.statusText}`);
  }
  return data;
}
