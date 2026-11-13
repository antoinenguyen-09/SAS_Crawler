/* Core app views: dashboard, projects, tasks, files, notifications, search, profile */
const TASK_ACTIONS = {  // mirror of server TRANSITIONS map
  draft: [["start", "▶ Start"]],
  in_progress: [["submit", "📤 Submit for review"], ["block", "⛔ Block"]],
  blocked: [["unblock", "▶ Unblock"]],
  review: [["approve", "✅ Approve"], ["reject", "↩ Reject"]],
  done: []
};

function statCard(num, lbl) {
  return '<div class="card stat"><div class="num">' + UI.esc(num) + "</div><div class='lbl'>" + UI.esc(lbl) + "</div></div>";
}

App.register("dashboard", {
  async render(view) {
    App.setViewTitle(view, "Dashboard", "GET /api/dashboard/* — 5 endpoints được gọi ở trang này");
    const s = await API.get("/api/dashboard/summary");
    const grid =
      statCard(s.projects.total, "projects") +
      statCard(s.projects.active, "active projects") +
      statCard(s.tasks.total, "tasks") +
      statCard(s.tasks.my_open, "my open tasks") +
      statCard(s.notifications_unread, "unread notifs");
    let html = '<div class="grid c4">' + grid + "</div>";

    const [trend, workload, mine, acts] = await Promise.all([
      API.get("/api/dashboard/charts/tasks-trend"),
      API.get("/api/dashboard/charts/workload"),
      API.get("/api/dashboard/my-tasks"),
      API.get("/api/dashboard/recent-activity")
    ]);
    html += '<div class="grid c2"><div class="card"><h3 class="mt0">Tasks trend</h3>' +
      UI.barChart(trend.labels, trend.series[0].data) + "</div>" +
      '<div class="card"><h3 class="mt0">Workload</h3>' +
      UI.barChart(workload.labels.slice(0, 8), workload.series[0].data.slice(0, 8)) + "</div></div>";

    html += '<div class="grid c2"><div class="card"><h3 class="mt0">My tasks</h3><table><tbody>' +
      mine.items.slice(0, 6).map(t =>
        '<tr class="clickable" data-t="' + t.id + '"><td>' + UI.esc(t.title) + "</td><td>" +
        UI.statusBadge(t.status) + "</td></tr>").join("") +
      "</tbody></table></div>" +
      '<div class="card"><h3 class="mt0">Recent activity</h3>' +
      (acts.items.slice(0, 8).map(a => "<p class='small'>🕘 " + UI.esc(a.actor) + " " + UI.esc(a.verb) +
        " <b>" + UI.esc(a.target) + "</b></p>").join("") || '<p class="muted">Chưa có hoạt động</p>') +
      "</div></div>";
    view.innerHTML += html;
    view.querySelectorAll("[data-t]").forEach(tr => {
      tr.onclick = () => { location.hash = "#/task/" + tr.dataset.t; };
    });
  }
});

// ------------------------------------------------------------- projects
App.register("projects", {
  roles: App.ROLES_ALL,
  async render(view) {
    const isMgr = ["manager", "admin"].includes(App.user.role);
    App.setViewTitle(view, "Projects", "Danh sách tải theo cursor pagination (links.next từ server)");
    view.innerHTML +=
      '<div class="actions">' + (isMgr ? '<button class="primary" id="p-new">+ New project</button>' : "") +
      '<a class="btn" href="#/projects-archived">Archived</a></div><div class="card" id="p-list"></div>';
    const listEl = view.querySelector("#p-list");

    const renderRows = (container, data) => {
      container.insertAdjacentHTML("beforeend",
        "<table><thead><tr><th>ID</th><th>Name</th><th>Status</th><th>Progress</th><th>Members</th></tr></thead><tbody>" +
        data.items.map(p =>
          '<tr class="clickable" data-p="' + p.id + '"><td class="muted small">' + UI.esc(p.id) + "</td><td><b>" +
          UI.esc(p.name) + "</b><div class='muted small'>" + UI.esc(p.description || "") + "</div></td><td>" +
          UI.statusBadge(p.status) + '</td><td><div class="progressbar" style="width:120px"><div style="width:' +
          p.progress + '%"></div></div></td><td>' + p.members.length + "</td></tr>").join("") +
        "</tbody></table>" + (data.links && data.links.next ? '<div class="actions"><button id="p-more">Load more</button></div>' : ""));
      container.querySelectorAll("[data-p]").forEach(tr => {
        tr.onclick = () => { location.hash = "#/project/" + tr.dataset.p; };
      });
      const more = container.querySelector("#p-more");
      if (more) more.onclick = () => { more.closest(".actions").remove(); loadPage(data.links.next); };
    };

    async function loadPage(url) {
      const d = await API.get(url);
      renderRows(listEl, d);
    }
    await loadPage("/api/projects?limit=5");

    const newBtn = view.querySelector("#p-new");
    if (newBtn) newBtn.onclick = () => {
      const body = UI.modal("New project",
        "<label>Tên</label><input id='np-name'>" +
        "<label>Mô tả</label><textarea id='np-desc'></textarea>" +
        "<label>Budget (USD)</label><input id='np-budget' type='number' value='50000'>" +
        "<div class='actions'><button class='primary' id='np-go'>Tạo</button></div>");
      body.querySelector("#np-go").onclick = async () => {
        try {
          const p = await API.post("/api/projects", {
            name: body.querySelector("#np-name").value,
            description: body.querySelector("#np-desc").value,
            budget: Number(body.querySelector("#np-budget").value || 0)
          });
          UI.ok("Đã tạo " + p.id);
          UI.closeModal();
          App.route();
        } catch (e) { UI.err(e); }
      };
    };
  }
});

App.register("projects-archived", {
  roles: App.ROLES_ALL,
  async render(view) {
    App.setViewTitle(view, "Archived projects", "GET /api/projects/archived");
    const d = await API.get("/api/projects/archived");
    view.innerHTML += '<div class="card"><table><tbody>' +
      (d.items.map(p => '<tr class="clickable" data-p="' + p.id + '"><td><b>' + UI.esc(p.name) + "</b></td><td>" +
        UI.statusBadge(p.status) + "</td></tr>").join("") || '<tr><td class="muted">Trống</td></tr>') +
      "</tbody></table></div>";
    view.querySelectorAll("[data-p]").forEach(tr => { tr.onclick = () => { location.hash = "#/project/" + tr.dataset.p; }; });
  }
});

App.register("project", {
  roles: App.ROLES_ALL,
  async render(view, params) {
    const pid = params[0];
    const isMgr = ["manager", "admin"].includes(App.user.role);
    const p = await API.get("/api/projects/" + pid);
    view.innerHTML = '<h1 class="page-title">' + UI.esc(p.name) + " " + UI.statusBadge(p.status) + "</h1>" +
      '<p class="page-sub">' + UI.esc(p.description || "") + " · " + UI.esc(p.id) + "</p>" +
      '<div class="tabs"><button class="active" data-tab="overview">Overview</button>' +
      '<button data-tab="members">Members</button><button data-tab="tasks">Tasks</button>' +
      '<button data-tab="stats">Stats</button></div><div id="tab-body"></div>' +
      '<div class="actions">' + (isMgr ? '<button id="pj-edit">Edit</button><button id="pj-archive">Archive</button>' +
      '<button id="pj-clone">Clone</button>' : "") +
      (App.user.role === "admin" ? '<button class="danger" id="pj-del">Delete</button>' : "") + "</div>";

    const body = view.querySelector("#tab-body");

    async function tab(name) {
      if (name === "overview") {
        body.innerHTML = '<div class="card"><div class="grid c4">' +
          statCard(p.progress + "%", "progress") + statCard(p.members.length, "members") +
          statCard(UI.fmtMoney(p.budget), "budget") + statCard(UI.esc(p.deadline), "deadline") +
          "</div></div>";
      } else if (name === "members") {
        const d = await API.get("/api/projects/" + pid + "/members");
        body.innerHTML = "<div class='card'><table><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Project role</th><th></th></tr></thead><tbody>" +
          d.items.map(m => "<tr><td>" + UI.esc(m.name) + "</td><td>" + UI.esc(m.email) + "</td><td>" +
            UI.roleBadge(m.role) + "</td><td>" + UI.badge(m.project_role) + "</td><td>" +
            (isMgr && m.project_role !== "owner" ? '<button class="small danger" data-rm="' + m.id + '">Remove</button>' : "") +
            "</td></tr>").join("") + "</tbody></table>" +
          (isMgr ? '<div class="actions"><select id="mb-add" style="max-width:240px"></select><button id="mb-go" class="primary small">Add member</button></div>' : "") +
          "</div>";
        const sel = body.querySelector("#mb-add");
        if (sel) {
          const users = App.user.role === "admin" ? (await API.get("/api/users?limit=50")).items
            : (await API.get("/api/team")).items;
          sel.innerHTML = users.map(u => '<option value="' + u.id + '">' + UI.esc(u.name) + " (" + u.email + ")</option>").join("");
          body.querySelector("#mb-go").onclick = async () => {
            try {
              await API.post("/api/projects/" + pid + "/members", { user_id: sel.value });
              UI.ok("Đã thêm thành viên"); tab("members");
            } catch (e) { UI.err(e); }
          };
        }
        body.querySelectorAll("[data-rm]").forEach(b => {
          b.onclick = async () => {
            try { await API.del("/api/projects/" + pid + "/members/" + b.dataset.rm); UI.ok("Đã remove"); tab("members"); }
            catch (e) { UI.err(e); }
          };
        });
      } else if (name === "tasks") {
        const d = await API.get("/api/projects/" + pid + "/tasks?limit=20");
        body.innerHTML = "<div class='card'><table><thead><tr><th>Task</th><th>Status</th><th>Priority</th><th>Assignee</th></tr></thead><tbody>" +
          d.items.map(t => '<tr class="clickable" data-t="' + t.id + '"><td>' + UI.esc(t.title) + "</td><td>" +
            UI.statusBadge(t.status) + "</td><td>" + UI.badge(t.priority, t.priority === "critical" ? "red" : "") +
            "</td><td class='muted small'>" + UI.esc((App._users || {})[t.assignee] || t.assignee) + "</td></tr>").join("") +
          "</tbody></table></div>";
        body.querySelectorAll("[data-t]").forEach(tr => { tr.onclick = () => { location.hash = "#/task/" + tr.dataset.t; }; });
      } else if (name === "stats") {
        const d = await API.get("/api/projects/" + pid + "/stats");
        body.innerHTML = "<div class='card'><div class='grid c4'>" +
          statCard(d.tasks_total, "tasks total") + statCard(d.members, "members") +
          statCard(d.progress + "%", "progress") +
          statCard(Object.entries(d.by_status).map(([k, v]) => k + ":" + v).join(" "), "by status") +
          "</div></div>";
      }
    }
    view.querySelectorAll(".tabs button").forEach(b => {
      b.onclick = () => {
        view.querySelectorAll(".tabs button").forEach(x => x.classList.remove("active"));
        b.classList.add("active");
        tab(b.dataset.tab);
      };
    });
    tab("overview");

    if (isMgr) {
      view.querySelector("#pj-edit").onclick = () => {
        const mbody = UI.modal("Edit project",
          "<label>Tên</label><input id='ep-name' value='" + UI.esc(p.name) + "'>" +
          "<label>Mô tả</label><textarea id='ep-desc'>" + UI.esc(p.description || "") + "</textarea>" +
          "<div class='actions'><button class='primary' id='ep-go'>Lưu</button></div>");
        mbody.querySelector("#ep-go").onclick = async () => {
          try {
            await API.put("/api/projects/" + pid, { name: mbody.querySelector("#ep-name").value, description: mbody.querySelector("#ep-desc").value });
            UI.ok("Đã lưu"); UI.closeModal(); App.route();
          } catch (e) { UI.err(e); }
        };
      };
      view.querySelector("#pj-archive").onclick = async () => {
        try { await API.post("/api/projects/" + pid + "/archive"); UI.ok("Đã archive"); App.route(); }
        catch (e) { UI.err(e); }
      };
      view.querySelector("#pj-clone").onclick = async () => {
        try { const c = await API.post("/api/projects/" + pid + "/clone"); UI.ok("Đã clone → " + c.id); location.hash = "#/project/" + c.id; }
        catch (e) { UI.err(e); }
      };
    }
    const delBtn = view.querySelector("#pj-del");
    if (delBtn) delBtn.onclick = async () => {
      if (!confirm("Xóa project này?")) return;
      try { await API.del("/api/projects/" + pid); UI.ok("Đã xóa"); location.hash = "#/projects"; }
      catch (e) { UI.err(e); }
    };
  }
});

// ---------------------------------------------------------------- tasks
App.register("tasks", {
  roles: App.ROLES_ALL.filter(r => r !== "guest"),
  async render(view) {
    const isMgr = ["manager", "admin"].includes(App.user.role);
    const canCreate = ["analyst", "manager", "admin"].includes(App.user.role);
    App.setViewTitle(view, "Tasks", "Filters + bulk update (manager/admin). Click task để vào state machine.");
    view.innerHTML +=
      '<div class="card"><div class="inline-fields">' +
      '<div><label>Trạng thái</label><select id="t-status"><option value="">all</option>' +
      ["draft", "in_progress", "review", "blocked", "done"].map(s => "<option>" + s + "</option>").join("") + "</select></div>" +
      '<div><label>Ưu tiên</label><select id="t-prio"><option value="">all</option>' +
      ["low", "medium", "high", "critical"].map(s => "<option>" + s + "</option>").join("") + "</select></div>" +
      '<div><label>Assignee</label><select id="t-assign"><option value="me">me</option><option value="all">all</option></select></div>' +
      '<div style="flex:0"><label>&nbsp;</label><button class="primary" id="t-filter">Lọc</button></div>' +
      (canCreate ? '<div style="flex:0"><label>&nbsp;</label><button id="t-new">+ New task</button></div>' : "") +
      (isMgr ? '<div style="flex:0"><label>&nbsp;</label><button id="t-bulk" disabled>Bulk update</button></div>' : "") +
      "</div></div><div class='card' id='t-list'></div>";

    async function load() {
      const st = view.querySelector("#t-status").value;
      const pr = view.querySelector("#t-prio").value;
      const asg = view.querySelector("#t-assign").value;
      const d = await API.get("/api/tasks?status=" + st + "&priority=" + pr + "&assignee=" + asg + "&limit=30");
      const list = view.querySelector("#t-list");
      list.innerHTML = "<table><thead><tr><th></th><th>Task</th><th>Project</th><th>Status</th><th>Priority</th><th>Watchers</th></tr></thead><tbody>" +
        d.items.map(t => '<tr class="clickable" data-t="' + t.id + '"><td>' +
          (isMgr ? '<input type="checkbox" class="bulk-check" value="' + t.id + '">' : "") + "</td><td><b>" + UI.esc(t.title) + "</b></td>" +
          "<td class='muted small'>" + UI.esc(t.project_id) + "</td><td>" + UI.statusBadge(t.status) + "</td><td>" +
          UI.badge(t.priority, t.priority === "critical" ? "red" : "") + "</td><td>" + t.watchers.length + "</td></tr>").join("") +
        "</tbody></table>" + (d.total > d.items.length ? '<p class="muted small">… và ' + (d.total - d.items.length) + " task nữa (tăng limit)</p>" : "");
      list.querySelectorAll("[data-t]").forEach(tr => {
        tr.onclick = (ev) => { if (ev.target.classList.contains("bulk-check")) return; location.hash = "#/task/" + tr.dataset.t; };
      });
      list.querySelectorAll(".bulk-check").forEach(cb => {
        cb.onclick = () => {
          const n = list.querySelectorAll(".bulk-check:checked").length;
          const bb = view.querySelector("#t-bulk");
          if (bb) bb.disabled = n === 0;
        };
      });
    }
    view.querySelector("#t-filter").onclick = load;
    load();

    const newBtn = view.querySelector("#t-new");
    if (newBtn) newBtn.onclick = async () => {
      const projects = await API.get("/api/projects?limit=50");
      const mbody = UI.modal("New task",
        "<label>Project</label><select id='nt-prj'>" + projects.items.map(p => '<option value="' + p.id + '">' + UI.esc(p.name) + "</option>").join("") + "</select>" +
        "<label>Tiêu đề</label><input id='nt-title'>" +
        "<label>Ưu tiên</label><select id='nt-prio'><option>medium</option><option>low</option><option>high</option><option>critical</option></select>" +
        "<div class='actions'><button class='primary' id='nt-go'>Tạo</button></div>");
      mbody.querySelector("#nt-go").onclick = async () => {
        try {
          const t = await API.post("/api/tasks", {
            project_id: mbody.querySelector("#nt-prj").value,
            title: mbody.querySelector("#nt-title").value,
            priority: mbody.querySelector("#nt-prio").value
          });
          UI.ok("Đã tạo " + t.id); UI.closeModal(); location.hash = "#/task/" + t.id;
        } catch (e) { UI.err(e); }
      };
    };
    const bulkBtn = view.querySelector("#t-bulk");
    if (bulkBtn) bulkBtn.onclick = () => {
      const ids = Array.from(view.querySelectorAll(".bulk-check:checked")).map(cb => cb.value);
      const mbody = UI.modal("Bulk update (" + ids.length + " tasks)",
        "<label>Hành động</label><select id='bu-act'><option value='set_priority'>set_priority</option>" +
        "<option value='reassign'>reassign</option><option value='delete'>delete</option></select>" +
        "<label>Giá trị (priority / user id)</label><input id='bu-val'>" +
        "<div class='actions'><button class='danger' id='bu-go'>Thực hiện</button></div>");
      mbody.querySelector("#bu-go").onclick = async () => {
        try {
          const d = await API.post("/api/tasks/bulk-update", {
            ids: ids, action: mbody.querySelector("#bu-act").value, value: mbody.querySelector("#bu-val").value
          });
          UI.ok("Đã xử lý " + d.affected.length + " task"); UI.closeModal(); load();
        } catch (e) { UI.err(e); }
      };
    };
  }
});

App.register("task", {
  roles: App.ROLES_ALL.filter(r => r !== "guest"),
  async render(view, params) {
    const tid = params[0];
    const isMgr = ["manager", "admin"].includes(App.user.role);
    const canEdit = ["analyst", "manager", "admin"].includes(App.user.role);
    const t = await API.get("/api/tasks/" + tid);
    view.innerHTML = '<h1 class="page-title">' + UI.esc(t.title) + " " + UI.statusBadge(t.status) + " " +
      UI.badge(t.priority, t.priority === "critical" ? "red" : "") + "</h1>" +
      '<p class="page-sub">' + UI.esc(t.description || "") + " · " + UI.esc(t.id) + " · project " + UI.esc(t.project_id) + "</p>" +
      '<div class="actions"><span id="t-actions"></span></div>' +
      '<div class="grid c2"><div class="card"><h3 class="mt0">Comments</h3><div id="t-comments"></div>' +
      '<textarea id="t-newc" placeholder="Viết bình luận..."></textarea>' +
      '<div class="actions"><button class="primary small" id="t-sendc">Gửi</button></div></div>' +
      '<div><div class="card"><h3 class="mt0">History</h3><div id="t-history" class="small"></div></div>' +
      '<div class="card"><h3 class="mt0">Time entries</h3><div id="t-time"></div>' +
      '<div class="inline-fields"><div><input id="t-mins" type="number" placeholder="phút"></div>' +
      '<div><input id="t-note" placeholder="ghi chú"></div><div style="flex:0"><button class="small primary" id="t-logtime">Log</button></div></div></div></div></div>';

    // state machine buttons - only valid actions for current status
    const actionsEl = view.querySelector("#t-actions");
    (TASK_ACTIONS[t.status] || []).forEach(([action, label]) => {
      const b = document.createElement("button");
      b.className = "primary";
      b.textContent = label;
      b.onclick = async () => {
        try { await API.post("/api/tasks/" + tid + "/transition", { action }); UI.ok(action + " → ok"); App.route(); }
        catch (e) { UI.err(e); }
      };
      actionsEl.appendChild(b);
    });
    const watchBtn = document.createElement("button");
    const watching = t.watchers.includes(App.user.id);
    watchBtn.textContent = watching ? "👁 Unwatch" : "👁 Watch";
    watchBtn.onclick = async () => {
      try {
        if (watching) await API.del("/api/tasks/" + tid + "/watch");
        else await API.post("/api/tasks/" + tid + "/watch");
        App.route();
      } catch (e) { UI.err(e); }
    };
    actionsEl.appendChild(watchBtn);
    if (canEdit) {
      const editBtn = document.createElement("button");
      editBtn.textContent = "✏️ Edit";
      editBtn.onclick = () => {
        const mbody = UI.modal("Edit task",
          "<label>Tiêu đề</label><input id='et-title' value='" + UI.esc(t.title) + "'>" +
          "<label>Mô tả</label><textarea id='et-desc'>" + UI.esc(t.description || "") + "</textarea>" +
          "<div class='actions'><button class='primary' id='et-go'>Lưu</button></div>");
        mbody.querySelector("#et-go").onclick = async () => {
          try {
            await API.put("/api/tasks/" + tid, {
              title: mbody.querySelector("#et-title").value,
              description: mbody.querySelector("#et-desc").value
            });
            UI.ok("Đã lưu"); UI.closeModal(); App.route();
          } catch (e) { UI.err(e); }
        };
      };
      actionsEl.appendChild(editBtn);
    }
    if (isMgr) {
      const assignBtn = document.createElement("button");
      assignBtn.textContent = "👤 Assign";
      assignBtn.onclick = async () => {
        const users = await API.get("/api/team");
        const mbody = UI.modal("Assign task",
          "<select id='at-user'>" + users.items.map(u => '<option value="' + u.id + '">' + UI.esc(u.name) + "</option>").join("") + "</select>" +
          "<div class='actions'><button class='primary' id='at-go'>Assign</button></div>");
        mbody.querySelector("#at-go").onclick = async () => {
          try { await API.post("/api/tasks/" + tid + "/assign", { assignee: mbody.querySelector("#at-user").value }); UI.ok("Đã assign"); UI.closeModal(); App.route(); }
          catch (e) { UI.err(e); }
        };
      };
      actionsEl.appendChild(assignBtn);
      const delBtn = document.createElement("button");
      delBtn.className = "danger";
      delBtn.textContent = "🗑 Delete";
      delBtn.onclick = async () => {
        if (!confirm("Xóa task?")) return;
        try { await API.del("/api/tasks/" + tid); UI.ok("Đã xóa"); location.hash = "#/tasks"; } catch (e) { UI.err(e); }
      };
      actionsEl.appendChild(delBtn);
    }

    // comments
    const commentsEl = view.querySelector("#t-comments");
    const loadComments = async () => {
      const d = await API.get("/api/tasks/" + tid + "/comments");
      commentsEl.innerHTML = d.items.map(c =>
        "<p class='small'><b>" + UI.esc(c.author) + "</b> <span class='muted'>" + UI.esc(c.ts) + "</span><br>" +
        UI.esc(c.text) + "</p>").join("") || '<p class="muted small">Chưa có bình luận</p>';
    };
    await loadComments();
    view.querySelector("#t-sendc").onclick = async () => {
      try {
        await API.post("/api/tasks/" + tid + "/comments", { text: view.querySelector("#t-newc").value });
        view.querySelector("#t-newc").value = "";
        await loadComments();
      } catch (e) { UI.err(e); }
    };

    // history + time entries
    API.get("/api/tasks/" + tid + "/history").then(d => {
      view.querySelector("#t-history").innerHTML = d.items.map(h =>
        "<p>🕘 " + UI.esc(h.ts) + " — <b>" + UI.esc(h.actor) + "</b>: " + UI.esc(h.event) + "</p>").join("");
    });
    const timeEl = view.querySelector("#t-time");
    const loadTime = async () => {
      const d = await API.get("/api/tasks/" + tid + "/time-entries");
      timeEl.innerHTML = "<p class='small muted'>Tổng: " + d.total_minutes + " phút</p>" +
        d.items.map(e => "<p class='small'>⏱ " + e.minutes + "′ — " + UI.esc(e.user) + " <span class='muted'>" + UI.esc(e.note) + "</span></p>").join("");
    };
    await loadTime();
    view.querySelector("#t-logtime").onclick = async () => {
      try {
        await API.post("/api/tasks/" + tid + "/time-entries", {
          minutes: Number(view.querySelector("#t-mins").value || 0),
          note: view.querySelector("#t-note").value
        });
        await loadTime();
      } catch (e) { UI.err(e); }
    };
  }
});

// ----------------------------------------------------------------- files
App.register("files", {
  roles: App.ROLES_ALL.filter(r => r !== "guest"),
  async render(view) {
    App.setViewTitle(view, "Files", "Upload multipart, share token, quota");
    const [quota, list] = await Promise.all([API.get("/api/files/quota"), API.get("/api/files?limit=20")]);
    view.innerHTML +=
      '<div class="grid c4">' + statCard(UI.fmtBytes(quota.used_bytes), "used") +
      statCard(quota.percent + "%", "quota") + "</div>" +
      '<div class="card"><div class="inline-fields"><div><input type="file" id="f-file"></div>' +
      '<div style="flex:0"><button class="primary" id="f-upload">Upload (multipart)</button></div></div></div>' +
      '<div class="card"><table><thead><tr><th>Tên</th><th>Kích thước</th><th>Chủ sở hữu</th><th>Thao tác</th></tr></thead><tbody>' +
      list.items.map(f => '<tr data-f="' + f.id + '"><td><b>' + UI.esc(f.name) + "</b></td><td>" + UI.fmtBytes(f.size) +
        "</td><td>" + UI.esc(f.owner_name) + "</td><td class='actions'>" +
        '<button class="small" data-dl="' + f.id + '">Download</button>' +
        '<button class="small" data-share="' + f.id + '">Share</button>' +
        '<button class="small danger" data-rm="' + f.id + '">Delete</button></td></tr>').join("") +
      "</tbody></table></div>";

    view.querySelector("#f-upload").onclick = async () => {
      const inp = view.querySelector("#f-file");
      if (!inp.files.length) { UI.err("Chọn file trước"); return; }
      try {
        const d = await API.upload(inp.files[0]);
        UI.ok("Upload xong: " + d.id + " (upload_token: " + d.upload_token.slice(0, 8) + "…)");
        App.route();
      } catch (e) { UI.err(e); }
    };
    view.querySelectorAll("[data-dl]").forEach(b => {
      b.onclick = async () => {
        try { const d = await API.get("/api/files/" + b.dataset.dl + "/download"); UI.modal("Download " + d.name, "<pre class='code'>" + UI.esc(d.content_preview) + "</pre>"); }
        catch (e) { UI.err(e); }
      };
    });
    view.querySelectorAll("[data-share]").forEach(b => {
      b.onclick = async () => {
        try {
          const d = await API.post("/api/files/" + b.dataset.share + "/share");
          const mbody = UI.modal("Share file",
            "<p>Share URL: <code>" + UI.esc(d.share_url) + "</code></p>" +
            "<p class='muted small'>Token hết hạn sau " + d.expires_in + "s. Endpoint GET " + d.share_url + " là public (không cần token).</p>" +
            "<div class='actions'><button class='primary' id='sh-go'>Mở link public</button></div>");
          mbody.querySelector("#sh-go").onclick = async () => {
            const shared = await API.get(d.share_url);  // public - no auth header needed
            UI.modal("Nội dung shared", "<pre class='code'>" + UI.esc(JSON.stringify(shared, null, 2)) + "</pre>");
          };
        } catch (e) { UI.err(e); }
      };
    });
    view.querySelectorAll("[data-rm]").forEach(b => {
      b.onclick = async () => {
        try { await API.del("/api/files/" + b.dataset.rm); UI.ok("Đã xóa"); App.route(); } catch (e) { UI.err(e); }
      };
    });
  }
});

// --------------------------------------------------------- notifications
App.register("notifications", {
  roles: App.ROLES_ALL.filter(r => r !== "guest"),
  async render(view) {
    App.setViewTitle(view, "Notifications", "Poll unread-count mỗi 20s + long-poll stream endpoint");
    const d = await API.get("/api/notifications?limit=30");
    view.innerHTML +=
      '<div class="actions"><button class="primary" id="n-readall">Đọc tất cả</button>' +
      '<button id="n-stream">👂 Long-poll stream (10s)</button></div>' +
      '<div class="card"><table><tbody>' +
      d.items.map(n => '<tr data-n="' + n.id + '"><td style="width:30px">' + (n.read ? "✅" : "🔵") + "</td><td><b>" +
        UI.esc(n.title) + "</b><div class='muted small'>" + UI.esc(n.body) + " · " + UI.esc(n.ts) + "</div></td>" +
        "<td class='actions'>" + (n.read ? "" : '<button class="small" data-read="' + n.id + '">Đọc</button>') +
        '<button class="small danger" data-rm="' + n.id + '">Xóa</button></td></tr>').join("") +
      "</tbody></table></div>";
    view.querySelectorAll("[data-read]").forEach(b => {
      b.onclick = async () => { await API.post("/api/notifications/" + b.dataset.read + "/read"); App.route(); };
    });
    view.querySelectorAll("[data-rm]").forEach(b => {
      b.onclick = async () => { await API.del("/api/notifications/" + b.dataset.rm); App.route(); };
    });
    view.querySelector("#n-readall").onclick = async () => { await API.post("/api/notifications/read-all"); App.route(); };
    view.querySelector("#n-stream").onclick = async () => {
      UI.ok("Đang long-poll /api/notifications/stream ...");
      const d2 = await API.get("/api/notifications/stream?wait=10");
      UI.ok("Stream trả về " + d2.events.length + " sự kiện mới (retry_after " + d2.retry_after + "s)");
    };
  }
});

// ---------------------------------------------------------------- search
App.register("search", {
  async render(view, params) {
    const q = params.q || "";
    App.setViewTitle(view, 'Kết quả tìm kiếm: "' + q + '"', "Chuỗi: /api/search → facets → detail_url động từ response");
    const [res, facets, recent] = await Promise.all([
      API.get("/api/search?q=" + encodeURIComponent(q)),
      API.get("/api/search/facets?q=" + encodeURIComponent(q)),
      API.get("/api/search/recent")
    ]);
    view.innerHTML +=
      '<div class="grid c2"><div class="card"><b>Facets</b><p class="small">' +
      Object.entries(facets.facets).map(([k, v]) => UI.badge(k + ": " + v, "blue")).join(" ") + "</p>" +
      "<b>Recent searches</b><div class='small'>" +
      (recent.items.map(r => "<span class='badge'>" + UI.esc(r.q) + "</span> ").join("") || '<span class="muted">Trống</span>') +
      "</div></div></div>" +
      '<div class="card"><table><tbody>' +
      (res.items.map(r => '<tr class="clickable" data-url="' + UI.esc(r.detail_url) + '" data-type="' + r.type +
        '" data-id="' + r.id + '"><td>' + UI.badge(r.type, r.type === "task" ? "blue" : r.type === "user" ? "purple" : "amber") +
        "</td><td><b>" + UI.esc(r.title) + "</b><div class='muted small'>" + UI.esc(r.snippet) + "</div></td>" +
        "<td class='muted small'>" + UI.esc(r.detail_url) + "</td></tr>").join("") || '<tr><td class="muted">Không có kết quả</td></tr>') +
      "</tbody></table></div>";
    view.querySelectorAll("[data-url]").forEach(tr => {
      tr.onclick = async () => {
        // follow the dynamic detail_url returned by the search API
        const detail = await API.get(tr.dataset.url);
        if (tr.dataset.type === "task") location.hash = "#/task/" + tr.dataset.id;
        else if (tr.dataset.type === "project") location.hash = "#/project/" + tr.dataset.id;
        else if (tr.dataset.type === "user") location.hash = "#/admin?user=" + tr.dataset.id;
        else UI.modal("Chi tiết", "<pre class='code'>" + UI.esc(JSON.stringify(detail, null, 2)) + "</pre>");
      };
    });
  }
});

// --------------------------------------------------------------- profile
App.register("profile", {
  roles: App.ROLES_ALL,
  async render(view) {
    App.setViewTitle(view, "Profile", "Tài khoản, mật khẩu, phiên đăng nhập, 2FA");
    const me = await API.get("/api/auth/profile");
    view.innerHTML +=
      '<div class="grid c2"><div class="card"><h3 class="mt0">Thông tin</h3>' +
      "<label>Tên</label><input id='pf-name' value='" + UI.esc(me.name) + "'>" +
      "<label>Điện thoại</label><input id='pf-phone' value='" + UI.esc(me.phone || "") + "'>" +
      "<label>Phòng ban</label><input id='pf-dept' value='" + UI.esc(me.department || "") + "'>" +
      "<p class='muted small'>Email: " + UI.esc(me.email) + " · Role: " + UI.roleBadge(me.role) + "</p>" +
      '<div class="actions"><button class="primary" id="pf-save">Lưu</button>' +
      '<button id="pf-passwd">Đổi mật khẩu</button>' +
      '<button id="pf-2fa">2FA: ' + (me.twofa ? "BẬT" : "TẮT") + '</button>' +
      '<button class="danger" id="pf-revoke-current">Revoke phiên hiện tại</button></div></div>' +
      '<div class="card"><h3 class="mt0">Phiên đăng nhập</h3><div id="pf-sessions"></div></div></div>';

    view.querySelector("#pf-save").onclick = async () => {
      try {
        await API.put("/api/profile", {
          name: view.querySelector("#pf-name").value,
          phone: view.querySelector("#pf-phone").value,
          department: view.querySelector("#pf-dept").value
        });
        UI.ok("Đã lưu profile");
      } catch (e) { UI.err(e); }
    };
    view.querySelector("#pf-passwd").onclick = () => {
      const mbody = UI.modal("Đổi mật khẩu",
        "<label>Mật khẩu hiện tại</label><input id='cp-old' type='password'>" +
        "<label>Mật khẩu mới</label><input id='cp-new' type='password'>" +
        "<div class='actions'><button class='primary' id='cp-go'>Đổi</button></div>");
      mbody.querySelector("#cp-go").onclick = async () => {
        try {
          await API.post("/api/profile/change-password", {
            current_password: mbody.querySelector("#cp-old").value,
            new_password: mbody.querySelector("#cp-new").value
          });
          UI.ok("Đã đổi mật khẩu"); UI.closeModal();
        } catch (e) { UI.err(e); }
      };
    };
    view.querySelector("#pf-2fa").onclick = async () => {
      try {
        if (me.twofa) { await API.post("/api/profile/2fa/disable"); UI.ok("Đã tắt 2FA"); }
        else { const d = await API.post("/api/profile/2fa/enable"); UI.ok("Đã bật 2FA (demo OTP: " + d.demo_code + ")"); }
        App.route();
      } catch (e) { UI.err(e); }
    };
    view.querySelector("#pf-revoke-current").onclick = async () => {
      try {
        await API.del("/api/auth/sessions/" + (API.sessionId || "unknown"));
        UI.ok("Đã revoke phiên hiện tại — đăng nhập lại");
        App.logout();
      } catch (e) { UI.err(e); }
    };

    const sessEl = view.querySelector("#pf-sessions");
    const loadSessions = async () => {
      const d = await API.get("/api/auth/profile/sessions");
      sessEl.innerHTML = "<table><tbody>" + d.items.map(s =>
        '<tr><td>' + UI.esc(s.device) + " · " + UI.esc(s.ip) + "</td><td class='muted small'>" + UI.esc(s.created_at) +
        "</td><td>" + (s.id === d.current ? UI.badge("current", "green") : "") + "</td>" +
        '<td><button class="small danger" data-sid="' + s.id + '">Revoke</button></td></tr>').join("") +
        "</tbody></table>";
      sessEl.querySelectorAll("[data-sid]").forEach(b => {
        b.onclick = async () => {
          await API.del("/api/profile/sessions/" + b.dataset.sid);
          UI.ok("Đã revoke phiên");
          loadSessions();
        };
      });
    };
    await loadSessions();
  }
});
