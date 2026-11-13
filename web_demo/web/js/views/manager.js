/* Manager/staff views: wizard (4 steps), submissions, approvals, reports,
   billing (2-step pay), analytics, team */
App.register("wizard", {
  roles: ["analyst", "manager", "admin"],
  async render(view) {
    App.setViewTitle(view, "New Request (Wizard)", "Luồng 4 bước — API bước sau cần ID/token từ bước trước");
    const types = (await API.get("/api/workflows/types")).items;
    const state = { step: 1, request: null, upload: null };

    view.innerHTML +=
      '<div class="steps" id="w-steps"></div><div class="card" id="w-body" style="max-width:640px"></div>' +
      '<div class="card" id="w-log"><b class="small muted">API call log (luồng ràng buộc dữ liệu):</b><pre class="code" id="w-logtxt"></pre></div>';
    const stepsEl = view.querySelector("#w-steps");
    const body = view.querySelector("#w-body");
    const logEl = view.querySelector("#w-logtxt");
    const log = (msg) => { logEl.textContent += "→ " + msg + "\n"; };

    function renderSteps() {
      stepsEl.innerHTML = [1, 2, 3, 4].map(i =>
        '<div class="step ' + (i < state.step ? "done" : i === state.step ? "current" : "") + '">Bước ' + i + "</div>").join("");
    }

    function step1() {
      renderSteps();
      body.innerHTML = "<h3 class='mt0'>Bước 1 — Chọn loại &amp; tạo request</h3>" +
        "<label>Loại yêu cầu (GET /api/workflows/types)</label><select id='w-type'>" +
        types.map(t => '<option value="' + t.id + '">' + UI.esc(t.name) + "</option>").join("") + "</select>" +
        "<label>Tiêu đề</label><input id='w-title' value='Đề nghị test crawler'>" +
        "<label>Số tiền (payload)</label><input id='w-amount' type='number' value='250'>" +
        "<div class='actions'><button class='primary' id='w-create'>POST /api/workflows/requests</button></div>";
      body.querySelector("#w-create").onclick = async () => {
        try {
          const req = await API.post("/api/workflows/requests", {
            type: body.querySelector("#w-type").value,
            title: body.querySelector("#w-title").value,
            payload: { amount: Number(body.querySelector("#w-amount").value || 0) }
          });
          state.request = req;
          log("POST /api/workflows/requests → request_id=" + req.id + " (status=draft)");
          UI.ok("Đã tạo request " + req.id);
          step2();
        } catch (e) { UI.err(e); }
      };
    }

    function step2() {
      renderSteps();
      body.innerHTML = "<h3 class='mt0'>Bước 2 — Upload file đính kèm</h3>" +
        "<p class='muted small'>Request " + UI.esc(state.request.id) + " đang ở trạng thái <b>draft</b>. Cần upload_token từ API upload.</p>" +
        '<div class="inline-fields"><div><input type="file" id="w-file"></div>' +
        '<div style="flex:0"><button class="primary" id="w-up">POST /api/files/upload</button></div></div>';
      body.querySelector("#w-up").onclick = async () => {
        const inp = body.querySelector("#w-file");
        if (!inp.files.length) { UI.err("Chọn file trước"); return; }
        try {
          const up = await API.upload(inp.files[0]);
          state.upload = up;
          log("POST /api/files/upload → file_id=" + up.id + ", upload_token=" + up.upload_token.slice(0, 10) + "…");
          step3();
        } catch (e) { UI.err(e); }
      };
    }

    function step3() {
      renderSteps();
      body.innerHTML = "<h3 class='mt0'>Bước 3 — Gắn file vào request</h3>" +
        "<p class='muted small'>Gọi với file_id + upload_token lấy ở bước 2.</p>" +
        "<div class='actions'><button class='primary' id='w-attach'>POST /api/workflows/requests/" +
        UI.esc(state.request.id) + "/attachments</button></div>";
      body.querySelector("#w-attach").onclick = async () => {
        try {
          const d = await API.post("/api/workflows/requests/" + state.request.id + "/attachments", {
            file_id: state.upload.id, upload_token: state.upload.upload_token
          });
          log("POST .../attachments → attached=" + d.attachments);
          step4();
        } catch (e) { UI.err(e); }
      };
    }

    function step4() {
      renderSteps();
      body.innerHTML = "<h3 class='mt0'>Bước 4 — Submit &amp; theo dõi</h3>" +
        "<div class='actions'><button class='primary' id='w-submit'>POST .../submit</button></div><div id='w-track'></div>";
      body.querySelector("#w-submit").onclick = async () => {
        try {
          const d = await API.post("/api/workflows/requests/" + state.request.id + "/submit");
          log("POST .../submit → approval_id=" + d.approval_id);
          UI.ok("Đã submit — manager/admin sẽ thấy trong Approvals");
          pollStatus();
        } catch (e) { UI.err(e); }
      };
      async function pollStatus() {
        const track = body.querySelector("#w-track");
        for (let i = 0; i < 3; i++) {
          const st = await API.get("/api/workflows/requests/" + state.request.id + "/status");
          log("GET .../status → " + st.status + " (steps done: " + st.steps.filter(s => s.done).length + "/4)");
          track.innerHTML = "<p>Status: " + UI.statusBadge(st.status) + "</p>";
          if (st.status !== "draft") break;
          await new Promise(r => setTimeout(r, 700));
        }
        track.innerHTML += "<p><a class='btn' href='#/submissions'>Xem My submissions</a> " +
          "<a class='btn' href='#/approvals'>Mở Approvals</a></p>";
      }
    }
    step1();
  }
});

App.register("submissions", {
  roles: ["analyst", "manager", "admin"],
  async render(view) {
    App.setViewTitle(view, "My submissions", "GET /api/workflows/my-submissions — cancel chỉ áp dụng cho draft");
    const d = await API.get("/api/workflows/my-submissions?limit=30");
    view.innerHTML += '<div class="card"><table><thead><tr><th>ID</th><th>Loại</th><th>Tiêu đề</th><th>Trạng thái</th><th>File</th><th></th></tr></thead><tbody>' +
      (d.items.map(r => '<tr><td class="muted small">' + UI.esc(r.id) + "</td><td>" + UI.badge(r.type, "purple") + "</td><td>" +
        UI.esc(r.title) + "</td><td>" + UI.statusBadge(r.status) + "</td><td>" + r.attachments.length + "</td><td>" +
        (r.status === "draft" ? '<button class="small danger" data-cancel="' + r.id + '">Cancel</button>' : "") +
        "</td></tr>").join("") || '<tr><td class="muted">Chưa có submission nào — vào New Request để tạo</td></tr>') +
      "</tbody></table></div>";
    view.querySelectorAll("[data-cancel]").forEach(b => {
      b.onclick = async () => {
        try { await API.del("/api/workflows/requests/" + b.dataset.cancel); UI.ok("Đã cancel"); App.route(); }
        catch (e) { UI.err(e); }
      };
    });
  }
});

// ------------------------------------------------------------- approvals
App.register("approvals", {
  roles: ["manager", "admin"],
  async render(view, params) {
    const status = params.status || "pending";
    App.setViewTitle(view, "Approvals", "Duyệt yêu cầu — approve/reject/delegate/comment");
    const d = await API.get("/api/approvals?status=" + status + "&limit=30");
    view.innerHTML +=
      '<div class="actions">' + ["pending", "approved", "rejected", "all"].map(s =>
        '<a class="btn ' + (s === status ? "primary" : "") + '" href="#/approvals?status=' + s + '">' + s + "</a>").join("") + "</div>" +
      '<div class="card"><table><thead><tr><th>ID</th><th>Yêu cầu</th><th>Người gửi</th><th>Trạng thái</th><th>Quyết định</th></tr></thead><tbody>' +
      (d.items.map(a => '<tr class="clickable" data-a="' + a.id + '"><td class="muted small">' + UI.esc(a.id) + "</td><td><b>" +
        UI.esc(a.title) + "</b> " + UI.badge(a.type, "purple") + "</td><td>" + UI.esc(a.requester) + "</td><td>" +
        UI.statusBadge(a.status) + "</td><td class='small muted'>" + (a.decision ? UI.esc(a.decision.by) : "—") + "</td></tr>").join("") ||
        '<tr><td class="muted">Không có approval nào</td></tr>') + "</tbody></table></div>";
    view.querySelectorAll("[data-a]").forEach(tr => {
      tr.onclick = async () => {
        const a = await API.get("/api/approvals/" + tr.dataset.a);
        const body = UI.modal("Approval " + a.id,
          "<p><b>" + UI.esc(a.title) + "</b> " + UI.statusBadge(a.status) + "</p>" +
          "<p class='small muted'>request: " + UI.esc(a.request_id) + " · từ " + UI.esc(a.requester) + " · " + UI.esc(a.created_at) + "</p>" +
          "<label>Ghi chú</label><input id='ap-note'>" +
          "<div class='actions'><button class='primary' data-act='approve'>✅ Approve</button>" +
          "<button data-act='reject'>❌ Reject</button>" +
          "<button data-act='delegate'>👥 Delegate</button>" +
          "<button data-act='comment'>💬 Comment</button></div><div id='ap-res'></div>");
        body.querySelectorAll("[data-act]").forEach(b => {
          b.onclick = async () => {
            const act = b.dataset.act;
            const note = body.querySelector("#ap-note").value;
            try {
              if (act === "approve") await API.post("/api/approvals/" + a.id + "/approve", { note });
              else if (act === "reject") await API.post("/api/approvals/" + a.id + "/reject", { note });
              else if (act === "delegate") {
                const team = await API.get("/api/team");
                const to = prompt("Delegate tới (user id manager):", team.items.find(u => u.role === "manager").id);
                if (!to) return;
                await API.post("/api/approvals/" + a.id + "/delegate", { delegate_to: to });
              } else if (act === "comment") await API.post("/api/approvals/" + a.id + "/comment", { text: note });
              UI.ok("Đã " + act); UI.closeModal(); App.route();
            } catch (e) { UI.err(e); }
          };
        });
      };
    });
  }
});

// --------------------------------------------------------------- reports
App.register("reports", {
  async render(view) {
    const isMgr = ["manager", "admin"].includes(App.user.role);
    const canGen = ["analyst", "manager", "admin"].includes(App.user.role);
    App.setViewTitle(view, "Reports", "Async flow: generate → poll status → download bằng links động");
    const [tpls, list, scheds] = await Promise.all([
      API.get("/api/reports/templates"),
      API.get("/api/reports?limit=20"),
      isMgr ? API.get("/api/reports/schedules") : Promise.resolve(null)
    ]);
    view.innerHTML +=
      (canGen ? '<div class="card"><div class="inline-fields">' +
        '<div><label>Template</label><select id="rp-tpl">' + tpls.items.map(t =>
          '<option value="' + t.id + '">' + UI.esc(t.name) + "</option>").join("") + "</select></div>" +
        '<div><label>Định dạng</label><select id="rp-fmt"><option>pdf</option><option>csv</option><option>xlsx</option></select></div>' +
        '<div style="flex:0"><label>&nbsp;</label><button class="primary" id="rp-go">Generate</button></div>' +
        (isMgr ? '<div style="flex:0"><label>&nbsp;</label><button id="rp-sched">+ Schedule</button></div>' : "") +
        "</div></div>" : "") +
      '<div class="card"><table><thead><tr><th>ID</th><th>Template</th><th>Trạng thái</th><th>Tiến độ</th><th>Thao tác</th></tr></thead><tbody id="rp-rows">' +
      list.items.map(r => '<tr data-r="' + r.id + '"><td class="muted small">' + UI.esc(r.id) + "</td><td>" +
        UI.esc(r.template_name) + " (" + r.format + ")</td><td>" + UI.statusBadge(r.status) +
        '</td><td><div class="progressbar" style="width:110px"><div style="width:' + r.progress + '%"></div></div></td>' +
        '<td class="actions"><button class="small" data-poll="' + r.id + '">Poll status</button>' +
        '<button class="small danger" data-rm="' + r.id + '">Delete</button></td></tr>').join("") +
      "</tbody></table></div>" +
      (scheds ? '<div class="card"><h3 class="mt0">Schedules</h3><p class="muted small">' +
        (scheds.items.length ? JSON.stringify(scheds.items) : "Chưa có lịch nào (tạo bằng POST /api/reports/schedules)") + "</p></div>" : "");

    if (canGen) view.querySelector("#rp-go").onclick = async () => {
      try {
        const d = await API.post("/api/reports/generate", {
          template_id: view.querySelector("#rp-tpl").value,
          format: view.querySelector("#rp-fmt").value
        });
        UI.ok("Đã tạo report " + d.id + " — đang poll status...");
        poll(d.id, true);
      } catch (e) { UI.err(e); }
    };
    if (isMgr) view.querySelector("#rp-sched").onclick = async () => {
      const tpls2 = (await API.get("/api/reports/templates")).items;
      const mbody = UI.modal("New schedule",
        "<label>Template</label><select id='sc-tpl'>" + tpls2.map(t => '<option value="' + t.id + '">' + UI.esc(t.name) + "</option>").join("") + "</select>" +
        "<label>Chu kỳ</label><select id='sc-cron'><option>daily</option><option>weekly</option><option>monthly</option></select>" +
        "<div class='actions'><button class='primary' id='sc-go'>Tạo</button></div>");
      mbody.querySelector("#sc-go").onclick = async () => {
        try {
          const d = await API.post("/api/reports/schedules", {
            template_id: mbody.querySelector("#sc-tpl").value, cron: mbody.querySelector("#sc-cron").value
          });
          UI.ok("Đã tạo schedule " + d.id); UI.closeModal(); App.route();
        } catch (e) { UI.err(e); }
      };
    };

    async function poll(rid, rerender) {
      const d = await API.get("/api/reports/" + rid + "/status");
      if (d.status === "ready" && d.links && d.links.download) {
        UI.ok("Report sẵn sàng — mở download (link động từ response)");
        const dl = await API.get(d.links.download);
        UI.modal("Report " + rid + " — " + dl.name, "<pre class='code'>" + UI.esc(dl.content) + "</pre>");
        if (rerender) App.route();
        return;
      }
      if (rerender) view.querySelectorAll(".progressbar>div").forEach(x => { });
      setTimeout(() => poll(rid, rerender), 1200);
    }
    view.querySelectorAll("[data-poll]").forEach(b => {
      b.onclick = () => poll(b.dataset.poll);
    });
    view.querySelectorAll("[data-rm]").forEach(b => {
      b.onclick = async () => {
        try { await API.del("/api/reports/" + b.dataset.rm); UI.ok("Đã xóa"); App.route(); } catch (e) { UI.err(e); }
      };
    });
  }
});

// --------------------------------------------------------------- billing
App.register("billing", {
  roles: ["manager", "admin"],
  async render(view) {
    App.setViewTitle(view, "Billing", "Invoices + pay 2 bước (pay-intent → pay với pay_token)");
    const [sum, invoices, methods, sub] = await Promise.all([
      API.get("/api/billing/summary"),
      API.get("/api/billing/invoices?limit=12"),
      API.get("/api/billing/payment-methods"),
      API.get("/api/billing/subscription")
    ]);
    view.innerHTML +=
      '<div class="grid c4">' + statCard(UI.fmtMoney(sum.paid_total), "paid") +
      statCard(UI.fmtMoney(sum.due_total), "due") + statCard(UI.fmtMoney(sum.overdue_total), "overdue") +
      statCard(sum.invoice_count, "invoices") + "</div>" +
      '<div class="card"><h3 class="mt0">Subscription</h3><p>' + UI.badge(sub.plan, "purple") +
      " · seats " + sub.seats_used + "/" + sub.seats + " · renew " + UI.esc(sub.renews) +
      ' <button class="small" id="bl-plan">Đổi plan (PUT)</button></p></div>' +
      '<div class="card"><h3 class="mt0">Invoices</h3><table><thead><tr><th>Số</th><th>Số tiền</th><th>Hạn</th><th>Trạng thái</th><th></th></tr></thead><tbody>' +
      invoices.items.map(i => '<tr data-inv="' + i.id + '"><td><b>' + UI.esc(i.number) + "</b></td><td>" +
        UI.fmtMoney(i.amount) + "</td><td>" + UI.esc(i.due) + "</td><td>" + UI.statusBadge(i.status) + "</td><td>" +
        (i.status !== "paid" ? '<button class="small primary" data-pay="' + i.id + '">Pay (2 bước)</button>' : "") +
        "</td></tr>").join("") + "</tbody></table></div>" +
      '<div class="card"><h3 class="mt0">Payment methods</h3><div class="actions">' +
      methods.items.map(m => "<span class='badge blue'>" + UI.esc(m.brand + " ••••" + m.last4) +
        ' <a style="cursor:pointer" data-pmrm="' + m.id + '">✕</a></span>').join("") +
      '<button class="small" id="bl-addpm">+ Thêm thẻ</button></div></div>';

    view.querySelectorAll("[data-inv]").forEach(tr => {
      tr.onclick = async (ev) => {
        if (ev.target.dataset.pay) return;
        const inv = await API.get("/api/billing/invoices/" + tr.dataset.inv);
        UI.modal("Invoice " + inv.number, "<pre class='code'>" + UI.esc(JSON.stringify(inv, null, 2)) + "</pre>");
      };
    });
    view.querySelectorAll("[data-pay]").forEach(btn => {
      btn.onclick = async (ev) => {
        ev.stopPropagation();
        const iid = btn.dataset.pay;
        try {
          const intent = await API.post("/api/billing/invoices/" + iid + "/pay-intent");
          UI.ok("Bước 1 OK — pay_token: " + intent.pay_token.slice(0, 10) + "…");
          const methods2 = (await API.get("/api/billing/payment-methods")).items;
          const mbody = UI.modal("Xác nhận thanh toán " + iid,
            "<p class='muted small'>Bước 2 cần pay_token từ pay-intent (" + intent.amount + " " + intent.currency + ")</p>" +
            "<label>Thẻ</label><select id='py-method'>" + methods2.map(m =>
              '<option value="' + m.id + '">' + UI.esc(m.brand + " ••••" + m.last4) + "</option>").join("") + "</select>" +
            "<div class='actions'><button class='primary' id='py-go'>POST .../pay</button></div>");
          mbody.querySelector("#py-go").onclick = async () => {
            try {
              await API.post("/api/billing/invoices/" + iid + "/pay", {
                pay_token: intent.pay_token, method_id: mbody.querySelector("#py-method").value
              });
              UI.ok("Đã thanh toán " + iid); UI.closeModal(); App.route();
            } catch (e) { UI.err(e); }
          };
        } catch (e) { UI.err(e); }
      };
    });
    view.querySelector("#bl-plan").onclick = () => {
      const mbody = UI.modal("Đổi subscription plan",
        "<select id='sb-plan'><option>Starter</option><option selected>Team</option><option>Enterprise</option></select>" +
        "<div class='actions'><button class='primary' id='sb-go'>PUT /api/billing/subscription</button></div>");
      mbody.querySelector("#sb-go").onclick = async () => {
        try { await API.put("/api/billing/subscription", { plan: mbody.querySelector("#sb-plan").value }); UI.ok("Đã đổi plan"); UI.closeModal(); }
        catch (e) { UI.err(e); }
      };
    };
    view.querySelector("#bl-addpm").onclick = () => {
      const mbody = UI.modal("Thêm payment method",
        "<label>Brand</label><select id='pm-brand'><option>Visa</option><option>MasterCard</option><option>Amex</option></select>" +
        "<label>Last 4 số</label><input id='pm-last4' maxlength='4' value='4321'>" +
        "<div class='actions'><button class='primary' id='pm-go'>Thêm</button></div>");
      mbody.querySelector("#pm-go").onclick = async () => {
        try {
          await API.post("/api/billing/payment-methods", {
            brand: mbody.querySelector("#pm-brand").value, last4: mbody.querySelector("#pm-last4").value
          });
          UI.ok("Đã thêm thẻ"); UI.closeModal(); App.route();
        } catch (e) { UI.err(e); }
      };
    };
    view.querySelectorAll("[data-pmrm]").forEach(a => {
      a.onclick = async () => {
        try { await API.del("/api/billing/payment-methods/" + a.dataset.pmrm); UI.ok("Đã xóa thẻ"); App.route(); }
        catch (e) { UI.err(e); }
      };
    });
  }
});

// -------------------------------------------------------------- analytics
App.register("analytics", {
  roles: ["manager", "admin", "auditor"],
  async render(view) {
    App.setViewTitle(view, "Analytics", "Overview + velocity + report usage + export");
    const ov = await API.get("/api/analytics/overview");
    view.innerHTML +=
      '<div class="grid c4">' + statCard(ov.completion_rate + "%", "completion") +
      statCard(ov.projects_active, "active projects") + statCard(ov.tasks_open, "open tasks") +
      statCard(ov.approvals_pending, "pending approvals") + "</div>" +
      '<div class="card"><div class="inline-fields"><div><label>Project velocity</label><select id="an-prj"></select></div>' +
      '<div style="flex:0"><label>&nbsp;</label><button class="primary" id="an-vel">Xem velocity</button></div>' +
      '<div style="flex:0"><label>&nbsp;</label><button id="an-export">Export analytics</button></div></div>' +
      '<div id="an-body" style="margin-top:12px"></div></div>';

    const projs = await API.get("/api/projects?limit=50");
    view.querySelector("#an-prj").innerHTML = projs.items.map(p =>
      '<option value="' + p.id + '">' + UI.esc(p.name) + "</option>").join("");
    view.querySelector("#an-vel").onclick = async () => {
      const d = await API.get("/api/analytics/projects/" + view.querySelector("#an-prj").value + "/velocity");
      view.querySelector("#an-body").innerHTML = "<b>Velocity (" + d.trend + ")</b>" + UI.barChart(d.weeks, d.points_per_week);
    };
    API.get("/api/analytics/reports/usage").then(d => {
      view.querySelector("#an-body").innerHTML += "<p class='small muted'>Report usage: " +
        d.reports_generated + " reports · template phổ biến: " + UI.esc(d.most_used_template) +
        " · avg " + d.avg_generation_seconds + "s</p>";
    });
    view.querySelector("#an-export").onclick = async () => {
      const d = await API.get("/api/analytics/export");
      // follow the dynamic download link returned by the export response
      const dl = await API.get(d.links.download);
      UI.modal("Analytics export", "<pre class='code'>" + UI.esc(JSON.stringify(dl, null, 2)) + "</pre>");
    };
  }
});

// ------------------------------------------------------------------- team
App.register("team", {
  roles: ["manager", "admin"],
  async render(view) {
    App.setViewTitle(view, "Team", "GET /api/team — danh sách analyst/manager đang hoạt động");
    const d = await API.get("/api/team");
    view.innerHTML += '<div class="card"><table><thead><tr><th>Tên</th><th>Email</th><th>Role</th><th>Phòng</th></tr></thead><tbody>' +
      d.items.map(u => "<tr><td><b>" + UI.esc(u.name) + "</b></td><td>" + UI.esc(u.email) + "</td><td>" +
        UI.roleBadge(u.role) + "</td><td>" + UI.esc(u.department) + "</td></tr>").join("") +
      "</tbody></table></div>";
  }
});
