/* Public (guest) pages: announcements, stats, pricing, changelog, contact */
App.register("home", {
  roles: null,
  async render(view) {
    App.setViewTitle(view, "Announcements", "Nội dung public - không cần đăng nhập (role guest)");
    try {
      const d = await API.get("/api/public/announcements");
      view.innerHTML += d.items.map(a =>
        '<div class="card" data-aid="' + a.id + '"><h3 class="mt0">' + UI.esc(a.title) + "</h3>" +
        '<p>' + UI.esc(a.body) + "</p>" +
        '<button class="small" data-detail="' + a.id + '">Xem chi tiết</button>' +
        '<div class="detail-box muted small" style="margin-top:8px"></div></div>').join("");
      view.querySelectorAll("[data-detail]").forEach(b => {
        b.onclick = async () => {
          const card = view.querySelector('[data-aid="' + b.dataset.detail + '"]');
          const box = card.querySelector(".detail-box");
          if (box.textContent) { box.textContent = ""; return; }
          try {
            const ann = await API.get("/api/public/announcements/" + b.dataset.detail);
            box.textContent = ann.title + " — xuất bản " + ann.published;
          } catch (e) { UI.err(e); }
        };
      });
    } catch (e) { UI.err(e); }
  }
});

App.register("public-stats", {
  async render(view) {
    App.setViewTitle(view, "Public Stats", "GET /api/public/stats — endpoint công khai");
    const d = await API.get("/api/public/stats");
    view.innerHTML += '<div class="grid c4">' +
      [["projects", d.projects], ["active_projects", d.active_projects], ["tasks", d.tasks],
       ["users", d.users], ["uptime_days", d.uptime_days], ["version", d.version]]
        .map(s => '<div class="card stat"><div class="num">' + UI.esc(s[1]) + "</div><div class='lbl'>" + s[0] + "</div></div>").join("") +
      "</div>";
  }
});

App.register("pricing", {
  async render(view) {
    App.setViewTitle(view, "Pricing", "GET /api/public/pricing");
    const d = await API.get("/api/public/pricing");
    view.innerHTML += '<div class="grid c4">' + d.plans.map(p =>
      '<div class="card"><h3 class="mt0">' + UI.esc(p.name) + '</h3><div class="stat"><div class="num">' +
      (p.price === 0 ? "Free" : UI.fmtMoney(p.price) + "/mo") + "</div></div>" +
      '<p class="muted small">projects: ' + p.limits.projects + " · users: " + p.limits.users + "</p></div>").join("") + "</div>";
  }
});

App.register("changelog", {
  async render(view) {
    App.setViewTitle(view, "Changelog", "GET /api/public/changelog — click version để xem chi tiết");
    const d = await API.get("/api/public/changelog");
    view.innerHTML += d.items.map(c =>
      '<div class="card"><h3 class="mt0">v' + UI.esc(c.version) + ' <span class="muted small">' + UI.esc(c.date) + "</span></h3>" +
      '<ul><li>' + c.changes.map(UI.esc).join("</li><li>") + "</li></ul>" +
      '<button class="small" data-v="' + c.version + '">GET chi tiết /api/public/changelog/' + c.version + "</button>" +
      '<div class="detail-box muted small" style="margin-top:6px"></div></div>').join("");
    view.querySelectorAll("[data-v]").forEach(b => {
      b.onclick = async () => {
        const box = b.parentElement.querySelector(".detail-box");
        try {
          const det = await API.get("/api/public/changelog/" + b.dataset.v);
          box.textContent = "version " + det.version + " — " + det.date + " (" + det.changes.length + " changes)";
        } catch (e) { box.textContent = e.message; }
      };
    });
  }
});

App.register("contact", {
  async render(view) {
    App.setViewTitle(view, "Contact", "POST /api/public/contact — form công khai");
    view.innerHTML +=
      '<div class="card" style="max-width:520px"><label>Email</label><input id="c-email" type="email">' +
      "<label>Nội dung</label><textarea id=\"c-msg\"></textarea>" +
      '<div class="actions"><button class="primary" id="c-go">Gửi</button></div><div id="c-res" class="muted"></div></div>';
    view.querySelector("#c-go").onclick = async () => {
      try {
        const d = await API.post("/api/public/contact", {
          email: view.querySelector("#c-email").value,
          message: view.querySelector("#c-msg").value
        });
        view.querySelector("#c-res").innerHTML = "Đã gửi — ticket: <b>" + UI.esc(d.ticket) + "</b>";
      } catch (e) { UI.err(e); }
    };
  }
});
