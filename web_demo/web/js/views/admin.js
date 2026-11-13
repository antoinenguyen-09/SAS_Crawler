/* Admin console (admin) + audit trail (admin/auditor) */
App.register("admin", {
  roles: ["admin"],
  async render(view, params) {
    App.setViewTitle(view, "Admin Console", "Users · Settings · Flags · Audit · Sessions · System · Jobs");
    const TABS = ["users", "roles", "settings", "flags", "audit", "sessions", "system", "jobs"];
    let active = params.tab || "users";
    if (params.user) active = "users";
    view.innerHTML += '<div class="tabs">' + TABS.map(t =>
      '<button data-tab="' + t + '"' + (t === active ? ' class="active"' : "") + ">" + t + "</button>").join("") +
      '</div><div id="ad-body"></div>';
    const body = view.querySelector("#ad-body");

    async function tab(name) {
      view.querySelectorAll(".tabs button").forEach(b => b.classList.toggle("active", b.dataset.tab === name));
      if (name === "users") return tabUsers();
      if (name === "roles") return tabRoles();
      if (name === "settings") return tabSettings();
      if (name === "flags") return tabFlags();
      if (name === "audit") return tabAudit(body, () => tab("audit"));
      if (name === "sessions") return tabSessions();
      if (name === "system") return tabSystem();
      if (name === "jobs") return tabJobs();
    }

    async function tabUsers() {
      body.innerHTML = '<div class="inline-fields">' +
        '<div><input id="u-q" placeholder="Tìm theo tên/email"></div>' +
        '<div><select id="u-role"><option value="">all roles</option><option>admin</option><option>manager</option><option>analyst</option><option>auditor</option><option>guest</option></select></div>' +
        '<div><select id="u-status"><option value="">all status</option><option>active</option><option>disabled</option></select></div>' +
        '<div style="flex:0"><button class="primary" id="u-go">Lọc</button></div>' +
        '<div style="flex:0"><button id="u-new">+ User</button></div>' +
        '<div style="flex:0"><button id="u-export">Export CSV</button></div>' +
        '<div style="flex:0"><button id="u-bulk" disabled>Bulk</button></div></div>' +
        '<p class="muted small" id="u-meta"></p><div id="u-table"></div>';

      async function load(q) {
        const d = await API.get(q);
        body.querySelector("#u-meta").textContent = "Tổng " + d.total + " · trang " + d.page + "/" + d.pages;
        body.querySelector("#u-table").innerHTML = "<table><thead><tr><th></th><th>ID</th><th>Tên</th><th>Email</th><th>Role</th><th>Trạng thái</th><th>2FA</th><th>Thao tác</th></tr></thead><tbody>" +
          d.items.map(u => '<tr data-uid="' + u.id + '"><td><input type="checkbox" class="u-check" value="' + u.id + '"></td>' +
            '<td class="muted small">' + UI.esc(u.id) + "</td><td><b>" + UI.esc(u.name) + "</b></td><td>" + UI.esc(u.email) +
            "</td><td>" + UI.roleBadge(u.role) + "</td><td>" + UI.statusBadge(u.status) + "</td><td>" +
            (u.twofa ? "✅" : "—") + "</td><td class='actions'>" +
            '<button class="small" data-st="' + u.id + '">' + (u.status === "active" ? "Disable" : "Enable") + "</button>" +
            '<button class="small" data-rp="' + u.id + '">Reset pwd</button>' +
            '<button class="small danger" data-del="' + u.id + '">Xóa</button></td></tr>').join("") + "</tbody></table>";

        body.querySelectorAll("[data-uid]").forEach(tr => {
          tr.onclick = async (ev) => {
            if (ev.target.tagName === "INPUT" || ev.target.tagName === "BUTTON") return;
            const u = await API.get("/api/users/" + tr.dataset.uid);
            const acts = await API.get("/api/users/" + tr.dataset.uid + "/activity");
            const mbody = UI.modal("User " + u.name,
              "<pre class='code'>" + UI.esc(JSON.stringify(u, null, 2)) + "</pre>" +
              "<label>Đổi role</label><select id='ur-role'>" +
              ["admin", "manager", "analyst", "auditor", "guest"].map(r =>
                '<option ' + (r === u.role ? "selected" : "") + ">" + r + "</option>").join("") + "</select>" +
              "<div class='actions'><button class='primary' id='ur-go'>PUT role</button></div>" +
              "<h4>Activity</h4><div class='small'>" +
              (acts.items.map(a => "<p>🕘 " + UI.esc(a.ts) + " — " + UI.esc(a.action) + " " + UI.esc(a.target) + "</p>").join("") || '<p class="muted">Trống</p>') + "</div>");
            mbody.querySelector("#ur-go").onclick = async () => {
              try {
                await API.put("/api/users/" + u.id, { role: mbody.querySelector("#ur-role").value });
                UI.ok("Đã đổi role"); UI.closeModal(); tab("users");
              } catch (e) { UI.err(e); }
            };
          };
        });
        body.querySelectorAll("[data-st]").forEach(b => {
          b.onclick = async () => {
            const u = (await API.get("/api/users/" + b.dataset.st));
            try {
              await API.patch("/api/users/" + b.dataset.st + "/status",
                { status: u.status === "active" ? "disabled" : "active" });
              UI.ok("Đã đổi status"); load(lastQuery());
            } catch (e) { UI.err(e); }
          };
        });
        body.querySelectorAll("[data-rp]").forEach(b => {
          b.onclick = async () => {
            try {
              const d = await API.post("/api/users/" + b.dataset.rp + "/reset-password");
              UI.ok("Temp password: " + d.temp_password);
            } catch (e) { UI.err(e); }
          };
        });
        body.querySelectorAll("[data-del]").forEach(b => {
          b.onclick = async () => {
            if (!confirm("Xóa user " + b.dataset.del + "?")) return;
            try { await API.del("/api/users/" + b.dataset.del); UI.ok("Đã xóa"); load(lastQuery()); }
            catch (e) { UI.err(e); }
          };
        });
        body.querySelectorAll(".u-check").forEach(cb => {
          cb.onclick = () => {
            body.querySelector("#u-bulk").disabled =
              body.querySelectorAll(".u-check:checked").length === 0;
          };
        });
      }
      function lastQuery() {
        return "/api/users?limit=10&q=" + encodeURIComponent(body.querySelector("#u-q").value) +
          "&role=" + body.querySelector("#u-role").value + "&status=" + body.querySelector("#u-status").value;
      }
      body.querySelector("#u-go").onclick = () => load(lastQuery());
      load(lastQuery());

      body.querySelector("#u-new").onclick = () => {
        const mbody = UI.modal("Tạo user",
          "<label>Email</label><input id='nu-email'>" +
          "<label>Tên</label><input id='nu-name'>" +
          "<label>Role</label><select id='nu-role'><option>analyst</option><option>manager</option><option>auditor</option><option>guest</option><option>admin</option></select>" +
          "<label>Mật khẩu</label><input id='nu-pass' value='changeme123'>" +
          "<div class='actions'><button class='primary' id='nu-go'>Tạo</button></div>");
        mbody.querySelector("#nu-go").onclick = async () => {
          try {
            await API.post("/api/users", {
              email: mbody.querySelector("#nu-email").value,
              name: mbody.querySelector("#nu-name").value,
              role: mbody.querySelector("#nu-role").value,
              password: mbody.querySelector("#nu-pass").value
            });
            UI.ok("Đã tạo user"); UI.closeModal(); tab("users");
          } catch (e) { UI.err(e); }
        };
      };
      body.querySelector("#u-export").onclick = async () => {
        const d = await API.get("/api/users/export");
        UI.modal("Export users (" + d.rows + " rows)", "<pre class='code'>" + UI.esc(d.content) + "</pre>");
      };
      body.querySelector("#u-bulk").onclick = () => {
        const ids = Array.from(body.querySelectorAll(".u-check:checked")).map(cb => cb.value);
        const mbody = UI.modal("Bulk (" + ids.length + " users)",
          "<select id='ba-act'><option value='activate'>activate</option><option value='deactivate'>deactivate</option><option value='delete'>delete</option></select>" +
          "<div class='actions'><button class='danger' id='ba-go'>Thực hiện</button></div>");
        mbody.querySelector("#ba-go").onclick = async () => {
          try {
            const d = await API.post("/api/users/bulk-action", { ids, action: mbody.querySelector("#ba-act").value });
            UI.ok("Đã xử lý " + d.affected.length + " users"); UI.closeModal(); tab("users");
          } catch (e) { UI.err(e); }
        };
      };
      if (params.user) {
        // deep link from search results: open the user dialog
        API.get("/api/users/" + params.user).then(u => {
          const mbody = UI.modal("User " + u.name, "<pre class='code'>" + UI.esc(JSON.stringify(u, null, 2)) + "</pre>");
        });
      }
    }

    async function tabRoles() {
      const d = await API.get("/api/users/roles");
      body.innerHTML = "<table><thead><tr><th>Role</th><th>Mô tả</th><th>Số user</th></tr></thead><tbody>" +
        d.items.map(r => "<tr><td>" + UI.roleBadge(r.role) + "</td><td>" + UI.esc(r.description) +
          "</td><td>" + r.users + "</td></tr>").join("") + "</tbody></table>";
    }

    async function tabSettings() {
      const d = await API.get("/api/admin/settings");
      body.innerHTML = Object.entries(d.settings).map(([k, v]) =>
        "<label>" + UI.esc(k) + "</label><input data-set='" + UI.esc(k) + "' value='" + UI.esc(v) + "'>").join("") +
        '<div class="actions"><button class="primary" id="st-save">PUT /api/admin/settings</button></div>';
      body.querySelector("#st-save").onclick = async () => {
        const payload = {};
        body.querySelectorAll("[data-set]").forEach(inp => {
          const v = inp.value;
          payload[inp.dataset.set] = v === "true" ? true : v === "false" ? false :
            isNaN(Number(v)) ? v : Number(v);
        });
        try {
          await API.put("/api/admin/settings", payload);
          UI.ok("Đã lưu settings");
        } catch (e) { UI.err(e); }
      };
    }

    async function tabFlags() {
      const d = await API.get("/api/admin/feature-flags");
      body.innerHTML = Object.entries(d.flags).map(([k, v]) =>
        '<div class="actions" style="justify-content:space-between;border-bottom:1px solid var(--line);padding:6px 0">' +
        "<span><b>" + UI.esc(k) + "</b> " + (v ? UI.badge("on", "green") : UI.badge("off", "red")) + "</span>" +
        '<button class="small" data-flag="' + UI.esc(k) + '" data-val="' + v + '">Toggle (PUT)</button></div>').join("");
      body.querySelectorAll("[data-flag]").forEach(b => {
        b.onclick = async () => {
          try {
            const r = await API.put("/api/admin/feature-flags/" + b.dataset.flag, { enabled: !JSON.parse(b.dataset.val) });
            UI.ok(b.dataset.flag + ": " + r.previous + " → " + r.enabled);
            tab("flags");
          } catch (e) { UI.err(e); }
        };
      });
    }

    async function tabSessions() {
      const d = await API.get("/api/admin/sessions");
      body.innerHTML = "<table><thead><tr><th>User</th><th>Device</th><th>IP</th><th>Tạo lúc</th><th></th></tr></thead><tbody>" +
        (d.items.map(s => "<tr><td>" + UI.esc(s.user) + "</td><td>" + UI.esc(s.device) + "</td><td>" + UI.esc(s.ip) +
          "</td><td class='muted small'>" + UI.esc(s.created_at) + "</td><td>" +
          '<button class="small danger" data-kill="' + s.id + '">Kill</button></td></tr>').join("") ||
          '<tr><td class="muted">Không có session nào</td></tr>') + "</tbody></table>";
      body.querySelectorAll("[data-kill]").forEach(b => {
        b.onclick = async () => {
          try { await API.del("/api/admin/sessions/" + b.dataset.kill); UI.ok("Đã kill session"); tab("sessions"); }
          catch (e) { UI.err(e); }
        };
      });
    }

    async function tabSystem() {
      const h = await API.get("/api/admin/system/health");
      body.innerHTML = '<div class="grid c4">' + statCard(h.status, "status") +
        statCard(h.cpu_percent + "%", "cpu") + statCard(h.memory_mb + " MB", "memory") +
        statCard(Math.round(h.uptime_seconds / 3600) + "h", "uptime") + "</div>" +
        '<div class="card"><b>Components</b><p>' + Object.entries(h.components).map(([k, v]) =>
          k + ": " + UI.badge(v, "green")).join(" ") + "</p></div>" +
        '<div class="card"><h3 class="mt0">Danger zone</h3><div class="actions">' +
        '<button class="danger" id="sy-maint">Toggle maintenance mode</button>' +
        '<button class="danger" id="sy-cache">Clear cache</button></div></div>';
      body.querySelector("#sy-maint").onclick = async () => {
        if (!confirm("Đổi maintenance mode?")) return;
        const cur = await API.get("/api/public/health");  // ops endpoint (undocumented in UI flow)
        const r = await API.post("/api/admin/system/maintenance", { enable: !cur.maintenance });
        UI.ok("maintenance_mode = " + r.maintenance_mode);
      };
      body.querySelector("#sy-cache").onclick = async () => {
        if (!confirm("Clear cache?")) return;
        const r = await API.post("/api/admin/cache/clear");
        UI.ok("Đã clear " + r.cleared_keys + " keys");
      };
    }

    async function tabJobs() {
      const d = await API.get("/api/admin/jobs");
      body.innerHTML = "<table><thead><tr><th>Job</th><th>Trạng thái</th><th>Tiến độ</th><th></th></tr></thead><tbody>" +
        d.items.map(j => "<tr><td><b>" + UI.esc(j.name) + "</b></td><td>" + UI.statusBadge(j.status) +
          '</td><td><div class="progressbar" style="width:110px"><div style="width:' + j.progress + '%"></div></div></td><td>' +
          (j.status === "failed" ? '<button class="small" data-retry="' + j.id + '">Retry</button>' : "") +
          "</td></tr>").join("") + "</tbody></table>";
      body.querySelectorAll("[data-retry]").forEach(b => {
        b.onclick = async () => {
          try { await API.post("/api/admin/jobs/" + b.dataset.retry + "/retry"); UI.ok("Đã re-queue"); tab("jobs"); }
          catch (e) { UI.err(e); }
        };
      });
    }

    view.querySelectorAll(".tabs button").forEach(b => {
      b.onclick = () => { active = b.dataset.tab; tab(active); };
    });
    tab(active);
  }
});

// Audit trail — dùng chung bởi admin (console) và auditor (menu riêng)
App.register("audit", {
  roles: ["admin", "auditor"],
  async render(view, params) {
    App.setViewTitle(view, "Audit Trail", "GET /api/admin/audit-logs — chỉ đọc (admin + auditor)");
    const body = document.createElement("div");
    view.appendChild(body);
    await renderAuditInto(body, () => App.route());
  }
});

async function renderAuditInto(container, refresh) {
  container.innerHTML = '<div class="inline-fields">' +
    '<div><input id="au-q" placeholder="Lọc theo action/actor/target"></div>' +
    '<div style="flex:0"><button class="primary" id="au-go">Lọc</button></div>' +
    '<div style="flex:0"><button id="au-export">Export CSV</button></div></div>' +
    '<div id="au-table" style="margin-top:10px"></div>';

  async function load(q) {
    const d = await API.get(q);
    const tbl = container.querySelector("#au-table");
    tbl.innerHTML = "<table><thead><tr><th>Thời gian</th><th>Actor</th><th>Action</th><th>Target</th><th>Chi tiết</th></tr></thead><tbody>" +
      d.items.map(l => "<tr><td class='muted small'>" + UI.esc(l.ts) + "</td><td>" + UI.esc(l.actor) + "</td><td>" +
        UI.badge(l.action, "blue") + "</td><td class='small'>" + UI.esc(l.target) + "</td><td class='muted small'>" +
        UI.esc(l.detail) + "</td></tr>").join("") + "</tbody></table>" +
      '<div class="actions">' +
      (d.cursor_next ? '<button id="au-more">Load more (cursor_next)</button>' : '<span class="muted small">Hết dữ liệu</span>') +
      "<span class='muted small'>trang " + d.page + "/" + d.pages + " · tổng " + d.total + "</span></div>";
    const more = tbl.querySelector("#au-more");
    if (more) more.onclick = () => { more.closest(".actions").remove(); load(d.cursor_next); };
  }
  container.querySelector("#au-go").onclick = () =>
    load("/api/admin/audit-logs?limit=15&q=" + encodeURIComponent(container.querySelector("#au-q").value));
  container.querySelector("#au-export").onclick = async () => {
    const d = await API.get("/api/admin/audit-logs/export");
    UI.modal("Audit export (" + d.rows + " rows)", "<pre class='code'>" + UI.esc(d.content.slice(0, 3000)) + "</pre>");
  };
  await load("/api/admin/audit-logs?limit=15");
}
