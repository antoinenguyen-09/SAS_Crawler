/* App shell: hash router, role menus, notification polling, search topbar */
const App = {
  user: null,
  views: {},       // route -> {roles: [...], render(root, params)}
  current: "",

  register(name, def) { App.views[name] = def; },

  ROLES_ALL: ["admin", "manager", "analyst", "auditor", "guest"],
  STAFF: ["admin", "manager", "analyst"],

  menus: {
    admin: [
      ["dashboard", "Dashboard"], ["projects", "Projects"], ["tasks", "Tasks"],
      ["wizard", "New Request"], ["approvals", "Approvals"], ["reports", "Reports"],
      ["billing", "Billing"], ["analytics", "Analytics"], ["team", "Team"],
      ["files", "Files"], ["notifications", "Notifications"], ["admin", "Admin Console"],
      ["profile", "Profile"]
    ],
    manager: [
      ["dashboard", "Dashboard"], ["projects", "Projects"], ["tasks", "Tasks"],
      ["wizard", "New Request"], ["approvals", "Approvals"], ["reports", "Reports"],
      ["billing", "Billing"], ["analytics", "Analytics"], ["team", "Team"],
      ["files", "Files"], ["notifications", "Notifications"], ["profile", "Profile"]
    ],
    analyst: [
      ["dashboard", "Dashboard"], ["projects", "Projects"], ["tasks", "Tasks"],
      ["wizard", "New Request"], ["reports", "Reports"],
      ["files", "Files"], ["notifications", "Notifications"], ["profile", "Profile"]
    ],
    auditor: [
      ["dashboard", "Dashboard"], ["projects", "Projects"], ["tasks", "Tasks"],
      ["analytics", "Analytics"], ["reports", "Reports"], ["audit", "Audit Trail"],
      ["notifications", "Notifications"], ["profile", "Profile"]
    ],
    guest: [
      ["home", "Announcements"], ["public-stats", "Public Stats"], ["pricing", "Pricing"],
      ["changelog", "Changelog"], ["contact", "Contact"], ["profile", "Profile"]
    ]
  },

  async boot() {
    if (API.token) {
      try { App.user = await API.get("/api/auth/me"); } catch (e) { API.clear(); }
    }
    App.bindTopbar();
    window.addEventListener("hashchange", () => App.route());
    if (App.user) App.showShell();
    App.route();
    if (App.user) App.startPolling();
  },

  login(user) {
    App.user = user;
    App.showShell();
    App.startPolling();
    location.hash = "#/" + (user.role === "guest" ? "home" : "dashboard");
    App.route();
  },

  async logout() {
    try { if (API.token) await API.post("/api/auth/logout", { session_id: API.sessionId }); } catch (e) {}
    API.clear();
    App.user = null;
    App.stopPolling();
    location.hash = "#/login";
    App.route();
  },

  showShell() {
    document.getElementById("sidebar").classList.remove("hidden");
    document.getElementById("main").classList.remove("hidden");
    document.getElementById("menu-role").textContent =
      "role: " + App.user.role + " · " + App.user.name;
    App.renderMenu("");
    App.renderUserMenu();
  },

  renderMenu(active) {
    const items = App.menus[App.user ? App.user.role : "guest"] || [];
    document.getElementById("menu").innerHTML = items.map(([route, label]) => {
      return '<a href="#/' + route + '" class="' + (route === active ? "active" : "") + '" data-route="' + route + '">' +
        UI.esc(label) + (route === "approvals" ? ' <span id="approval-badge-holder"></span>' : "") + "</a>";
    }).join("");
    App.refreshApprovalBadge();
  },

  renderUserMenu() {
    const u = App.user;
    const el = document.getElementById("user-menu");
    el.innerHTML = '<div class="avatar">' + UI.esc((u.name || "?")[0].toUpperCase()) + "</div>" +
      '<div><div>' + UI.esc(u.name) + '</div><div class="muted small">' + UI.esc(u.role) + "</div></div>";
    el.onclick = () => { location.hash = "#/profile"; };
    el.title = "Mở trang Profile";
  },

  async refreshApprovalBadge() {
    const holder = document.getElementById("approval-badge-holder");
    if (!holder || !App.user) return;
    if (App.user.role !== "manager" && App.user.role !== "admin") return;
    try {
      const d = await API.get("/api/approvals/pending-count");
      holder.innerHTML = d.pending > 0 ? UI.badge(d.pending, "red") : "";
    } catch (e) { /* role changed etc */ }
  },

  pollTimer: null,
  startPolling() {
    App.stopPolling();
    App.pollTimer = setInterval(async () => {
      if (!App.user) return;
      try {
        const d = await API.get("/api/notifications/unread-count");
        const badge = document.getElementById("bell-badge");
        badge.textContent = d.unread;
        badge.classList.toggle("hidden", d.unread === 0);
      } catch (e) {}
    }, 20000);
    App.refreshApprovalBadge();
  },
  stopPolling() { if (App.pollTimer) clearInterval(App.pollTimer); App.pollTimer = null; },

  bindTopbar() {
    const input = document.getElementById("global-search");
    const box = document.getElementById("search-suggest");
    let timer = null;
    input.addEventListener("input", () => {
      clearTimeout(timer);
      const q = input.value.trim();
      if (!q || !App.user) { box.classList.add("hidden"); return; }
      timer = setTimeout(async () => {
        try {
          const d = await API.get("/api/search/suggest?q=" + encodeURIComponent(q));
          box.innerHTML = d.suggestions.length
            ? d.suggestions.map(s => "<div>" + UI.esc(s) + "</div>").join("")
            : '<div class="muted">Không có gợi ý</div>';
          box.classList.remove("hidden");
          box.querySelectorAll("div").forEach((el, i) => {
            el.onclick = () => { box.classList.add("hidden"); location.hash = "#/search?q=" + encodeURIComponent(d.suggestions[i]); };
          });
        } catch (e) { box.classList.add("hidden"); }
      }, 300);
    });
    input.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && input.value.trim()) {
        box.classList.add("hidden");
        location.hash = "#/search?q=" + encodeURIComponent(input.value.trim());
      }
    });
    document.addEventListener("click", (ev) => {
      if (!ev.target.closest(".searchbox")) box.classList.add("hidden");
    });
    document.getElementById("bell").onclick = () => { location.hash = "#/notifications"; };
  },

  route() {
    const hash = location.hash.slice(2) || "";
    const [routePart, queryStr] = hash.split("?");
    const segs = routePart.split("/").filter(Boolean);
    const route = segs[0] || "";
    const params = segs.slice(1);
    new URLSearchParams(queryStr || "").forEach((v, k) => { params[k] = v; });

    if (!App.user) {
      // auth pages work without login
      if (route === "login" || route === "register" || route === "forgot") {
        App.current = route;
        document.getElementById("view").className = "auth-wrap";
        App.views[route].render(document.getElementById("view"), params);
      } else {
        location.hash = "#/login";
      }
      return;
    }
    if (route === "login" || route === "register" || route === "forgot") {
      // already authenticated - leave the auth pages
      location.hash = "#/" + (App.user.role === "guest" ? "home" : "dashboard");
      return;
    }
    const def = App.views[route || (App.user.role === "guest" ? "home" : "dashboard")];
    const view = document.getElementById("view");
    if (!def) {
      view.innerHTML = '<div class="card"><h2 class="mt0">404</h2><p class="muted">Không tìm thấy trang #/' +
        UI.esc(route) + "</p></div>";
      return;
    }
    if (def.roles && !def.roles.includes(App.user.role)) {
      view.innerHTML = '<div class="card"><h2 class="mt0">403 Forbidden</h2><p class="muted">Role "' +
        UI.esc(App.user.role) + '" không có quyền truy cập trang này.</p></div>';
      return;
    }
    App.current = route;
    document.getElementById("view").className = "";
    App.renderMenu(route);
    view.innerHTML = "";
    Promise.resolve(def.render(view, params)).catch(e => {
      view.innerHTML = '<div class="card"><p class="badge red">Lỗi</p><pre class="code">' +
        UI.esc(e.message) + "</pre></div>";
    });
  },

  setViewTitle(view, title, sub) {
    view.innerHTML = '<h1 class="page-title">' + UI.esc(title) + "</h1>" +
      '<p class="page-sub">' + UI.esc(sub || "") + "</p>";
  }
};
window.addEventListener("DOMContentLoaded", () => App.boot());
