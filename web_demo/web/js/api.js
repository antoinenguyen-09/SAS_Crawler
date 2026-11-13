/* API client: token handling, auto-refresh on 401, JSON helpers */
const API = {
  token: localStorage.getItem("token") || null,
  refreshTok: localStorage.getItem("refresh_token") || null,
  sessionId: localStorage.getItem("session_id") || null,

  setAuth(data) {
    API.token = data.access_token;
    API.refreshTok = data.refresh_token || API.refreshTok;
    API.sessionId = data.session_id || API.sessionId;
    localStorage.setItem("token", API.token);
    if (data.refresh_token) localStorage.setItem("refresh_token", API.refreshTok);
    if (data.session_id) localStorage.setItem("session_id", API.sessionId);
  },
  clear() {
    API.token = API.refreshTok = API.sessionId = null;
    ["token", "refresh_token", "session_id"].forEach(k => localStorage.removeItem(k));
  },

  async raw(path, opts = {}) {
    const headers = Object.assign({}, opts.headers || {});
    if (API.token) headers["Authorization"] = "Bearer " + API.token;
    const res = await fetch(path, Object.assign({}, opts, { headers }));
    return res;
  },

  async request(path, opts = {}) {
    let res = await API.raw(path, opts);
    if (res.status === 401 && API.refreshTok && !path.includes("/auth/")) {
      // transparent refresh then retry once
      const rres = await fetch("/api/auth/refresh", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: API.refreshTok })
      });
      if (rres.ok) {
        const data = await rres.json();
        API.token = data.access_token;
        localStorage.setItem("token", API.token);
        res = await API.raw(path, opts);
      }
    }
    if (res.status === 204) return null;
    let body = null;
    try { body = await res.json(); } catch (e) { /* non-json */ }
    if (!res.ok) {
      const err = new Error((body && body.detail) || ("HTTP " + res.status));
      err.status = res.status;
      throw err;
    }
    return body;
  },
  get(p) { return API.request(p); },
  post(p, b) { return API.request(p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b || {}) }); },
  put(p, b) { return API.request(p, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b || {}) }); },
  patch(p, b) { return API.request(p, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b || {}) }); },
  del(p, b) { return API.request(p, { method: "DELETE", headers: { "Content-Type": "application/json" }, body: b ? JSON.stringify(b) : undefined }); },

  async upload(file) {
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch("/api/files/upload", {
      method: "POST",
      headers: API.token ? { "Authorization": "Bearer " + API.token } : {},
      body: fd
    });
    if (!res.ok) throw new Error("Upload failed: HTTP " + res.status);
    return res.json();
  }
};
