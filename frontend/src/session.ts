import type { AuthSession } from "./Auth";

export async function sessionRequest(action: string, body: object = {}, remember = false): Promise<AuthSession | null> {
  const response = await fetch("/api/session?action=" + action, {
    method: "POST", credentials: "same-origin", cache: "no-store",
    headers: {"Content-Type":"application/json","X-Eden-Session":"1","X-Eden-Remember":remember ? "1" : "0"},
    body: JSON.stringify(body),
  });
  if (action === "refresh" && response.status === 401) return null;
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) throw new Error(data?.detail || "Couldn't connect to Eden. Please try again.");
  if (action === "logout") return null;
  if (!data.access_token || !data.user?.id) throw new Error("Unable to restore your session.");
  return data;
}

let active: AuthSession | null = null;
let renewing: Promise<AuthSession | null> | null = null;
export function setActive(value: AuthSession | null) {
  active = value;
  renewing = null;
}

export async function authenticatedFetch(url: string, options: RequestInit) {
  const original = active;
  const response = await fetch(url, options);
  if (response.status !== 401 || !original || options.signal?.aborted) return response;
  if (active === original) {
    renewing ??= sessionRequest("refresh").then(next => {
      if (active !== original) return null;
      setActive(next?.user.id === original.user.id ? next : null);
      window.dispatchEvent(new CustomEvent("eden-session", {detail:active}));
      return active;
    }).catch(() => {
      if (active === original) renewing = null;
      return null;
    });
    await renewing;
  }
  if (!active || active.user.id !== original.user.id || active === original) return response;
  const headers = new Headers(options.headers);
  headers.set("Authorization", "Bearer " + active.access_token);
  return fetch(url, {...options, headers});
}
