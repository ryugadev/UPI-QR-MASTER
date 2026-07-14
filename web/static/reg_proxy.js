// reg_proxy.js — Modal cấu hình proxy pool RIÊNG cho tab Reg (2026-07).
//
// Tách biệt hoàn toàn khỏi Settings → Proxies (pool chung Session/Link/UPI).
// Nguồn dữ liệu: /api/reg/proxy/pool (GET/POST) + /api/reg/proxy/test-all.
// KHÔNG dùng localStorage cho config (theo project rules) — chỉ Settings Store.
(function () {
  "use strict";

  function api(path, opts) {
    opts = opts || {};
    var token =
      (window.GptUi && window.GptUi.getAuthToken && window.GptUi.getAuthToken()) || "";
    var headers = Object.assign(
      { "Content-Type": "application/json" },
      token ? { "X-API-Token": token } : {},
      opts.headers || {}
    );
    return fetch(path, Object.assign({}, opts, { headers: headers })).then(function (r) {
      if (!r.ok) {
        return r.text().then(function (t) {
          throw new Error("HTTP " + r.status + ": " + t);
        });
      }
      return r.json();
    });
  }

  var $ = function (id) { return document.getElementById(id); };

  function escHtml(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  var state = {
    rows: [],
    mode: "round_robin",
    lastResults: null,
    loaded: false,
    busy: false,
  };
  var _rowSeq = 0;

  var dom = {};

  function cacheDom() {
    dom.btnOpen = $("btn-reg-proxy-config");
    dom.summaryBadge = $("reg-proxy-summary-badge");
    dom.modal = $("reg-proxy-modal");
    dom.modalClose = $("reg-proxy-modal-close");
    dom.rowsHost = $("reg-proxy-rows");
    dom.modeSelect = $("reg-proxy-mode");
    dom.summary = $("reg-proxy-summary");
    dom.btnAdd = $("reg-proxy-add");
    dom.btnPaste = $("reg-proxy-paste");
    dom.btnTestAll = $("reg-proxy-test-all");
    dom.btnSave = $("reg-proxy-save");
    dom.btnCancel = $("reg-proxy-cancel");
    dom.statusLine = $("reg-proxy-status");
    // Paste sub-modal
    dom.pasteModal = $("reg-proxy-paste-modal");
    dom.pasteTextarea = $("reg-proxy-paste-textarea");
    dom.pasteClose = $("reg-proxy-paste-close");
    dom.pasteCancel = $("reg-proxy-paste-cancel");
    dom.pasteApply = $("reg-proxy-paste-apply");
  }

  function makeRow(value) {
    return { id: "rp-" + _rowSeq++, value: value || "" };
  }

  function renderRows() {
    if (state.rows.length === 0) {
      dom.rowsHost.innerHTML =
        '<div class="proxy-pool-empty muted">No proxies yet. Click "Add proxy" or "Bulk paste".</div>';
      updateSummary();
      return;
    }
    var html = state.rows
      .map(function (row, idx) {
        var res = state.lastResults ? state.lastResults[row.value.trim()] : null;
        var dotCls = "proxy-dot";
        var statusTxt = "";
        if (res) {
          if (res.ok) {
            dotCls = "proxy-dot proxy-dot-ok";
            statusTxt = res.public_ip ? "IP " + escHtml(res.public_ip) : "live";
          } else {
            dotCls = "proxy-dot proxy-dot-fail";
            statusTxt = "dead";
          }
        }
        return (
          '<div class="proxy-pool-row" data-row-id="' + row.id + '">' +
            '<span class="proxy-pool-index">' + (idx + 1) + "</span>" +
            '<span class="' + dotCls + '" title="' + escHtml(statusTxt || "not tested") + '"></span>' +
            '<input type="text" class="proxy-pool-input" data-row-id="' + row.id + '"' +
              ' value="' + escHtml(row.value) + '"' +
              ' placeholder="host:port:user:pass" spellcheck="false" autocomplete="off" />' +
            '<span class="proxy-pool-row-status">' + escHtml(statusTxt) + "</span>" +
            '<button class="icon-btn icon-danger reg-proxy-remove" data-row-id="' + row.id +
              '" type="button" title="Remove" aria-label="Remove proxy">' +
              (window.GptUi ? window.GptUi.icon("remove") : "×") +
            "</button>" +
          "</div>"
        );
      })
      .join("");
    dom.rowsHost.innerHTML = html;
    updateSummary();
  }

  function updateSummary() {
    var total = state.rows.filter(function (r) { return r.value.trim(); }).length;
    var live = 0;
    var dead = 0;
    if (state.lastResults) {
      state.rows.forEach(function (r) {
        var res = state.lastResults[r.value.trim()];
        if (res) { res.ok ? live++ : dead++; }
      });
    }
    var txt = total + " proxy";
    if (state.lastResults) txt += " · " + live + " live · " + dead + " dead";
    dom.summary.textContent = txt;
    dom.summary.className = "badge " + (dead > 0 ? "badge-warn" : (live > 0 ? "badge-success" : "badge-muted"));
    if (dom.summaryBadge) dom.summaryBadge.textContent = "Proxy: " + total;
  }

  function syncRowsFromDom() {
    var inputs = dom.rowsHost.querySelectorAll(".proxy-pool-input");
    Array.prototype.forEach.call(inputs, function (inp) {
      var row = state.rows.find(function (r) { return r.id === inp.dataset.rowId; });
      if (row) row.value = inp.value;
    });
  }

  function collectProxies() {
    syncRowsFromDom();
    var seen = {};
    var out = [];
    state.rows.forEach(function (r) {
      var v = r.value.trim();
      if (v && !seen[v]) { seen[v] = 1; out.push(v); }
    });
    return out;
  }

  function setStatus(text, kind) {
    dom.statusLine.textContent = text || "";
    dom.statusLine.className = "proxy-pool-status muted" + (kind ? " proxy-pool-status-" + kind : "");
  }

  // ── Load (lazy — only fetched the first time the modal is opened) ────
  function load() {
    return api("/api/reg/proxy/pool")
      .then(function (data) {
        state.mode = data.rotation_mode || "round_robin";
        dom.modeSelect.value = state.mode;
        var proxies = data.proxies || [];
        state.rows = proxies.map(function (p) { return makeRow(p); });
        if (state.rows.length === 0) state.rows.push(makeRow(""));
        state.loaded = true;
        renderRows();
        var rt = data.runtime || {};
        if (rt.total) {
          setStatus("Saved " + rt.total + " proxies · " + (rt.live || 0) + " live.", null);
        }
        if (dom.summaryBadge) dom.summaryBadge.textContent = "Proxy: " + (rt.total || 0);
      })
      .catch(function (err) {
        setStatus("Load failed: " + err.message, "fail");
      });
  }

  // Refresh the badge independently (without opening the modal) — called when the Reg tab is active.
  function refreshBadgeOnly() {
    return api("/api/reg/proxy/pool")
      .then(function (data) {
        var rt = data.runtime || {};
        if (dom.summaryBadge) dom.summaryBadge.textContent = "Proxy: " + (rt.total || 0);
      })
      .catch(function () { /* silent — must not block the Reg UI */ });
  }

  function save() {
    if (state.busy) return;
    var proxies = collectProxies();
    state.busy = true;
    dom.btnSave.disabled = true;
    setStatus("Saving…", null);
    api("/api/reg/proxy/pool", {
      method: "POST",
      body: JSON.stringify({ proxies: proxies, rotation_mode: dom.modeSelect.value }),
    })
      .then(function (data) {
        state.mode = data.rotation_mode;
        state.rows = (data.proxies || []).map(function (p) { return makeRow(p); });
        if (state.rows.length === 0) state.rows.push(makeRow(""));
        state.lastResults = null;
        renderRows();
        var extra = data.settings_persist_error ? " (warning: " + data.settings_persist_error + ")" : "";
        setStatus("Saved " + proxies.length + " proxies." + extra, data.settings_persist_error ? "fail" : "ok");
      })
      .catch(function (err) {
        setStatus("Save failed: " + err.message, "fail");
      })
      .finally(function () {
        state.busy = false;
        dom.btnSave.disabled = false;
      });
  }

  function testAll() {
    if (state.busy) return;
    var proxies = collectProxies();
    if (proxies.length === 0) {
      setStatus("No proxies to test.", "fail");
      return;
    }
    state.busy = true;
    dom.btnTestAll.disabled = true;
    setStatus("Testing " + proxies.length + " proxies…", null);
    api("/api/reg/proxy/test-all", {
      method: "POST",
      body: JSON.stringify({ proxies: proxies }),
    })
      .then(function (data) {
        var map = {};
        (data.results || []).forEach(function (item) { map[item.proxy] = item; });
        state.lastResults = map;
        renderRows();
        setStatus(
          "Test finished: " + (data.live || 0) + " live / " + (data.dead || 0) + " dead / " + (data.total || 0) + " total.",
          (data.dead || 0) > 0 ? "fail" : "ok"
        );
      })
      .catch(function (err) {
        setStatus("Test failed: " + err.message, "fail");
      })
      .finally(function () {
        state.busy = false;
        dom.btnTestAll.disabled = false;
      });
  }

  // ── Modal open/close ──────────────────────────────────────────────────
  function openModal() {
    dom.modal.style.display = "flex";
    if (!state.loaded) load();
  }
  function closeModal() {
    dom.modal.style.display = "none";
  }

  // ── Paste sub-modal ───────────────────────────────────────────────────
  function openPaste() {
    dom.pasteTextarea.value = "";
    dom.pasteModal.style.display = "flex";
    dom.pasteTextarea.focus();
  }
  function closePaste() {
    dom.pasteModal.style.display = "none";
  }
  function applyPaste() {
    var lines = dom.pasteTextarea.value.split("\n");
    syncRowsFromDom();
    var existing = {};
    state.rows.forEach(function (r) {
      var v = r.value.trim();
      if (v) existing[v] = 1;
    });
    state.rows = state.rows.filter(function (r) { return r.value.trim(); });
    var added = 0;
    lines.forEach(function (line) {
      var v = line.trim();
      if (v && !existing[v]) {
        existing[v] = 1;
        state.rows.push(makeRow(v));
        added++;
      }
    });
    if (state.rows.length === 0) state.rows.push(makeRow(""));
    state.lastResults = null;
    renderRows();
    closePaste();
    setStatus("Added " + added + " proxies. Remember to click Save.", null);
  }

  function bindEvents() {
    dom.btnOpen.addEventListener("click", openModal);
    dom.modalClose.addEventListener("click", closeModal);
    dom.btnCancel.addEventListener("click", closeModal);
    dom.modal.addEventListener("click", function (e) {
      if (e.target === dom.modal) closeModal();
    });

    dom.btnAdd.addEventListener("click", function () {
      syncRowsFromDom();
      state.rows.push(makeRow(""));
      renderRows();
      var inputs = dom.rowsHost.querySelectorAll(".proxy-pool-input");
      if (inputs.length) inputs[inputs.length - 1].focus();
    });

    dom.btnPaste.addEventListener("click", openPaste);
    dom.btnTestAll.addEventListener("click", testAll);
    dom.btnSave.addEventListener("click", save);

    dom.modeSelect.addEventListener("change", function () {
      state.mode = dom.modeSelect.value;
    });

    dom.rowsHost.addEventListener("click", function (e) {
      var btn = e.target.closest(".reg-proxy-remove");
      if (!btn) return;
      syncRowsFromDom();
      state.rows = state.rows.filter(function (r) { return r.id !== btn.dataset.rowId; });
      if (state.rows.length === 0) state.rows.push(makeRow(""));
      renderRows();
    });

    dom.rowsHost.addEventListener("input", function (e) {
      var inp = e.target.closest(".proxy-pool-input");
      if (!inp) return;
      var row = state.rows.find(function (r) { return r.id === inp.dataset.rowId; });
      if (row) row.value = inp.value;
    });

    dom.pasteClose.addEventListener("click", closePaste);
    dom.pasteCancel.addEventListener("click", closePaste);
    dom.pasteApply.addEventListener("click", applyPaste);
    dom.pasteModal.addEventListener("click", function (e) {
      if (e.target === dom.pasteModal) closePaste();
    });
  }

  function init() {
    cacheDom();
    if (!dom.btnOpen || !dom.modal) return; // Reg tab does not exist (hide-reg mode)
    bindEvents();

    // Refresh badge khi mở tab Reg (không cần mở modal).
    document.addEventListener("gpt:tab", function (e) {
      if (e.detail && e.detail.tab === "reg") {
        refreshBadgeOnly();
      }
    });

    if (document.getElementById("tab-reg") &&
        document.getElementById("tab-reg").classList.contains("active")) {
      refreshBadgeOnly();
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
