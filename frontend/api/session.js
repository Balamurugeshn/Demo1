// Same-origin endpoint in Vercel and Vite. Only the short-lived access token reaches JS.
export async function session(req, res, base) {
  res.setHeader("Cache-Control", "private, no-store");
  const send = (status, data) => {
    res.statusCode = status;
    res.setHeader("Content-Type", "application/json");
    res.end(JSON.stringify(data));
  };
  const origin = req.headers.origin;
  if (req.method !== "POST" || req.headers["x-eden-session"] !== "1" ||
      (origin && origin !== "https://" + req.headers.host && origin !== "http://" + req.headers.host)) {
    return send(403, { detail: "Invalid session request." });
  }
  const action = new URL(req.url, "http://localhost").searchParams.get("action");
  const secure = process.env.VERCEL || req.headers["x-forwarded-proto"] === "https" || req.socket?.encrypted;
  const setCookie = (token, duration) => res.setHeader("Set-Cookie",
    "eden_session=" + token + "; Path=/api/session; HttpOnly; SameSite=Strict" +
    (secure ? "; Secure" : "") + (duration == null ? "" : "; Max-Age=" + duration));
  if (action === "logout") {
    setCookie("", 0);
    return send(200, {});
  }
  if (!["login","register","google","refresh"].includes(action)) return send(404, {});
  const refresh = action === "refresh";
  const saved = req.headers.cookie?.match(/(?:^|;\s*)eden_session=([\w.-]+)/)?.[1];
  if (refresh && !saved) return send(401, {});
  try {
    let body = req.body;
    if (body === undefined) {
      let raw = "";
      for await (const chunk of req) {
        raw += chunk;
        if (raw.length > 20000) return send(413, {});
      }
      body = JSON.parse(raw || "{}");
    }
    if (typeof body === "string") body = JSON.parse(body);
    const response = await fetch(base.replace(/\/$/, "") + "/api/auth/" + action, {
      method: "POST", redirect: "error",
      headers: {"Content-Type":"application/json", "X-Eden-Refresh":"1",
        ...(refresh ? {Authorization:"Bearer " + saved} : {})},
      body: refresh ? undefined : JSON.stringify(body),
    });
    const data = await response.json();
    if (!response.ok) {
      return send(response.status, {detail: typeof data.detail === "string" ? data.detail : "Please check your sign-in details."});
    }
    if (!refresh) {
      if (!data.refresh_token) return send(503, {detail:"Session service is updating. Please retry shortly."});
      setCookie(data.refresh_token, req.headers["x-eden-remember"] === "1" ? 604800 : null);
    }
    return send(200, {access_token:data.access_token, user:data.user});
  } catch {
    return send(503, {detail:"Eden couldn't reach the sign-in service. Please try again."});
  }
}

export default function handler(req, res) {
  return session(req, res, process.env.VITE_API_BASE_URL);
}
