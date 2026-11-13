/* Login / register / forgot (with reset-token form) + 2FA challenge */
App.register("login", {
  render(view) {
    document.getElementById("sidebar").classList.add("hidden");
    document.getElementById("main").classList.remove("hidden");
    view.className = "auth-wrap";
    view.innerHTML =
      '<div class="auth-card"><h1>SAS Crawler Demo</h1>' +
      '<p class="muted">Web demo 150+ APIs / 5 roles để test API crawler.</p>' +
      '<label>Email</label><input id="f-email" type="email" value="admin@demo.local">' +
      '<label>Mật khẩu</label><input id="f-pass" type="password" value="">' +
      '<div class="actions"><button class="primary" id="f-go">Đăng nhập</button>' +
      '<a href="#/forgot" class="btn">Quên mật khẩu?</a>' +
      '<a href="#/register" class="btn">Đăng ký</a></div>' +
      '<div id="f-2fa" class="hidden"><label>Mã OTP (demo: 123456)</label>' +
      '<div class="inline-fields"><div><input id="f-otp" maxlength="6"></div>' +
      '<button class="primary" id="f-verify">Xác nhận</button></div></div>' +
      '<div class="demo-accounts">' +
      [["admin@demo.local", "admin123", "admin"], ["manager@demo.local", "manager123", "manager"],
       ["analyst@demo.local", "analyst123", "analyst (2FA)"], ["auditor@demo.local", "auditor123", "auditor"],
       ["guest@demo.local", "guest123", "guest"]].map(a =>
        '<button data-e="' + a[0] + '" data-p="' + a[1] + '">' + a[2] + "</button>").join("") +
      "</div></div>";

    view.querySelectorAll(".demo-accounts button").forEach(b => {
      b.onclick = () => {
        view.querySelector("#f-email").value = b.dataset.e;
        view.querySelector("#f-pass").value = b.dataset.p;
      };
    });
    const doLogin = async () => {
      try {
        const d = await API.post("/api/auth/login", {
          email: view.querySelector("#f-email").value,
          password: view.querySelector("#f-pass").value
        });
        if (d.requires_2fa) {
          view.querySelector("#f-2fa").classList.remove("hidden");
          view.querySelector("#f-otp").dataset.challenge = d.challenge_id;
          UI.ok("Yêu cầu OTP - dùng mã demo " + (d.hint || ""));
          return;
        }
        API.setAuth(d);
        const me = await API.get("/api/auth/me");
        App.login(me);
      } catch (e) { UI.err(e); }
    };
    view.querySelector("#f-go").onclick = doLogin;
    view.querySelector("#f-verify").onclick = async () => {
      try {
        const d = await API.post("/api/auth/verify-2fa", {
          challenge_id: view.querySelector("#f-otp").dataset.challenge,
          code: view.querySelector("#f-otp").value.trim()
        });
        API.setAuth(d);
        const me = await API.get("/api/auth/me");
        App.login(me);
      } catch (e) { UI.err(e); }
    };
    view.querySelector("#f-pass").addEventListener("keydown", ev => { if (ev.key === "Enter") doLogin(); });
  }
});

App.register("register", {
  render(view) {
    document.getElementById("sidebar").classList.add("hidden");
    document.getElementById("main").classList.remove("hidden");
    view.className = "auth-wrap";
    view.innerHTML =
      '<div class="auth-card"><h1>Đăng ký tài khoản</h1>' +
      '<p class="muted">Tài khoản mới có role <b>guest</b> (chỉ xem nội dung public).</p>' +
      '<label>Email</label><input id="r-email" type="email">' +
      '<label>Mật khẩu (tối thiểu 6 ký tự)</label><input id="r-pass" type="password">' +
      '<div class="actions"><button class="primary" id="r-go">Tạo tài khoản</button>' +
      '<a href="#/login" class="btn">Đã có tài khoản</a></div><div id="r-msg" class="muted small"></div></div>';
    view.querySelector("#r-go").onclick = async () => {
      try {
        const d = await API.post("/api/auth/register", {
          email: view.querySelector("#r-email").value,
          password: view.querySelector("#r-pass").value
        });
        API.setAuth(d);
        const me = await API.get("/api/auth/me");
        App.login(me);
      } catch (e) {
        view.querySelector("#r-msg").textContent = e.message;
        UI.err(e);
      }
    };
  }
});

App.register("forgot", {
  render(view) {
    document.getElementById("sidebar").classList.add("hidden");
    document.getElementById("main").classList.remove("hidden");
    view.className = "auth-wrap";
    view.innerHTML =
      '<div class="auth-card"><h1>Quên mật khẩu</h1>' +
      '<label>Email</label><input id="fg-email" type="email" value="admin@demo.local">' +
      '<div class="actions"><button class="primary" id="fg-go">Gửi yêu cầu</button>' +
      '<a href="#/login" class="btn">Về đăng nhập</a></div>' +
      '<div id="fg-result" class="hidden"><p class="muted small">Demo: server trả về reset_token trực tiếp.</p>' +
      '<pre class="code" id="fg-token"></pre>' +
      '<label>Mật khẩu mới</label><input id="fg-new" type="password">' +
      '<div class="actions"><button class="primary" id="fg-reset">Đặt lại mật khẩu</button></div></div></div>';
    view.querySelector("#fg-go").onclick = async () => {
      try {
        const d = await API.post("/api/auth/forgot-password", { email: view.querySelector("#fg-email").value });
        view.querySelector("#fg-result").classList.remove("hidden");
        view.querySelector("#fg-token").textContent = JSON.stringify(d, null, 2);
        view.querySelector("#fg-result").dataset.token = d.reset_token || "";
      } catch (e) { UI.err(e); }
    };
    view.querySelector("#fg-reset").onclick = async () => {
      try {
        await API.post("/api/auth/reset-password", {
          reset_token: view.querySelector("#fg-result").dataset.token,
          new_password: view.querySelector("#fg-new").value
        });
        UI.ok("Đã đổi mật khẩu - hãy đăng nhập lại");
        location.hash = "#/login";
      } catch (e) { UI.err(e); }
    };
  }
});
