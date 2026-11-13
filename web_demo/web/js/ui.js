/* UI helpers: esc, toast, modal, tables, badges, bar charts */
const UI = {
  esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  },

  toast(msg, kind) {
    const t = document.createElement("div");
    t.className = "toast " + (kind || "");
    t.textContent = msg;
    document.getElementById("toasts").appendChild(t);
    setTimeout(() => t.remove(), 3500);
  },
  ok(msg) { UI.toast(msg, "ok"); },
  err(e) { UI.toast(e && e.message ? e.message : String(e), "err"); },

  modal(title, bodyHtml) {
    const root = document.getElementById("modal-root");
    root.innerHTML = '<div class="modal-mask"><div class="modal"><h3>' +
      UI.esc(title) + '</h3><div class="modal-body">' + bodyHtml +
      '</div><div class="right actions" style="margin-top:14px"><button data-close>Đóng</button></div></div></div>';
    root.querySelector("[data-close]").onclick = () => { root.innerHTML = ""; };
    root.querySelector(".modal-mask").addEventListener("click", (ev) => {
      if (ev.target.classList.contains("modal-mask")) root.innerHTML = "";
    });
    return root.querySelector(".modal-body");
  },
  closeModal() { document.getElementById("modal-root").innerHTML = ""; },

  badge(text, color) {
    return '<span class="badge ' + (color || "") + '">' + UI.esc(text) + "</span>";
  },
  statusBadge(s) {
    const map = {
      active: "green", done: "green", approved: "green", paid: "green", ready: "green", ok: "green",
      draft: "", pending: "amber", due: "amber", queued: "amber", running: "amber", review: "amber",
      failed: "red", rejected: "red", overdue: "red", blocked: "red", disabled: "red", archived: "",
      in_progress: "blue", submitted: "blue"
    };
    return UI.badge(s, map[s] || "blue");
  },
  roleBadge(role) {
    const map = { admin: "red", manager: "purple", analyst: "blue", auditor: "amber", guest: "" };
    return UI.badge(role, map[role] || "");
  },

  fmtBytes(n) {
    if (n == null) return "";
    if (n < 1024) return n + " B";
    if (n < 1048576) return (n / 1024).toFixed(1) + " KB";
    return (n / 1048576).toFixed(1) + " MB";
  },
  fmtMoney(n) { return "$" + Number(n || 0).toLocaleString(); },

  barChart(labels, data) {
    const max = Math.max.apply(null, data.concat([1]));
    const bars = data.map(v =>
      '<div class="bar" style="height:' + Math.round(v / max * 100) + '%"><span class="tip">' + v + "</span></div>").join("");
    const labs = labels.map(l => "<span>" + UI.esc(l) + "</span>").join("");
    return '<div class="barchart">' + bars + '</div><div class="chart-labels">' + labs + "</div>";
  },

  pager(meta, onLoadMore) {
    if (!meta.links || !meta.links.next) return "";
    return '<div class="actions"><button id="load-more">Load more (cursor)</button></div>';
  }
};
