/* 보수반 작업일지 — 화면 동작 (외부 라이브러리 없음) */
(function () {
  "use strict";
  var WORKER_KEY = "wl_worker";
  var RESULTS = ["정상", "주의", "이상"];

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function postJSON(url, body) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then(function (r) {
      return r.json().catch(function () { return { ok: false, error: "서버 응답을 읽을 수 없습니다 (HTTP " + r.status + ")." }; });
    }).catch(function () { return { ok: false, error: "서버에 연결할 수 없습니다." }; });
  }

  function errorHtml(res, settingsUrl) {
    var h = esc(res.error || "알 수 없는 오류입니다.");
    if (res.need_key) h += ' <a href="' + esc(settingsUrl) + '">AI 설정에서 키를 입력해 주세요</a>';
    return h;
  }

  /* ---------- 일지 입력 폼 ---------- */
  function updateUnit(row) {
    var sel = $(".mat-code", row), unit = $(".unit", row);
    if (!sel || !unit) return;
    var opt = sel.options[sel.selectedIndex];
    unit.textContent = opt ? (opt.getAttribute("data-unit") || "") : "";
  }

  function refreshEmpty() {
    $all("[data-empty-for]").forEach(function (p) {
      var box = document.getElementById(p.getAttribute("data-empty-for"));
      p.hidden = !!(box && box.children.length);
    });
  }

  function addRow(kind) {
    var tpl = document.getElementById("tpl-" + kind);
    var box = document.getElementById(kind + "-rows");
    if (!tpl || !box) return null;
    var row = tpl.content.firstElementChild.cloneNode(true);
    box.appendChild(row);
    refreshEmpty();
    return row;
  }

  function setVal(form, name, v) {
    if (v === undefined || v === null || String(v).trim() === "") return false;
    var el = form.elements[name];
    if (!el) return false;
    if (el.length !== undefined && el.tagName !== "SELECT") {          // 라디오 묶음
      var hit = false;
      Array.prototype.forEach.call(el, function (r) { if (r.value === String(v)) { r.checked = true; hit = true; } });
      if (hit) mark(el[0].closest(".field"));
      return hit;
    }
    el.value = String(v);
    if (el.tagName === "SELECT" && el.value !== String(v)) return false;
    mark(el);
    return true;
  }

  function mark(el) {
    if (!el) return;
    el.classList.remove("ai-filled");
    void el.offsetWidth;
    el.classList.add("ai-filled");
  }

  function fillForm(form, d) {
    ["equipment_code", "work_type", "shift", "title", "content", "cause", "action", "status"].forEach(function (k) {
      setVal(form, k, d[k]);
    });
    var dur = parseInt(d.duration_min, 10);
    if (dur > 0) setVal(form, "duration_min", dur);

    var mats = d.materials || [];
    if (mats.length) {
      $all("#mat-rows .mat-row").forEach(function (r) { if (!$(".mat-code", r).value) r.remove(); });
      mats.forEach(function (m) {
        var row = addRow("mat");
        $(".mat-code", row).value = m.material_code || "";
        $(".mat-qty", row).value = (m.qty == null ? "" : m.qty);
        updateUnit(row);
        mark(row);
      });
    }
    var insps = d.inspections || [];
    if (insps.length) {
      $all("#insp-rows .insp-row").forEach(function (r) { if (!r.querySelector("[name=insp_item]").value.trim()) r.remove(); });
      insps.forEach(function (i) {
        var row = addRow("insp");
        row.querySelector("[name=insp_item]").value = i.item || "";
        if (RESULTS.indexOf(i.result) >= 0) row.querySelector("[name=insp_result]").value = i.result;
        row.querySelector("[name=insp_value]").value = i.value || "";
        row.querySelector("[name=insp_note]").value = i.note || "";
        colorResult(row.querySelector("[name=insp_result]"));
        mark(row);
      });
    }
    refreshEmpty();
  }

  function colorResult(sel) {
    if (!sel) return;
    sel.classList.remove("r-ok", "r-warn", "r-bad");
    sel.classList.add({ "정상": "r-ok", "주의": "r-warn", "이상": "r-bad" }[sel.value] || "r-ok");
  }

  function initForm(opt) {
    var form = document.getElementById("wl-form");
    if (!form) return;

    // 작업자 이름 기억
    var worker = document.getElementById("worker");
    try {
      if (worker && !worker.value) worker.value = localStorage.getItem(WORKER_KEY) || "";
    } catch (e) { /* 저장소 사용 불가 */ }

    form.addEventListener("click", function (ev) {
      var t = ev.target;
      if (t.hasAttribute("data-add")) { addRow(t.getAttribute("data-add")); }
      else if (t.hasAttribute("data-del")) { t.closest(".row-item").remove(); refreshEmpty(); }
      else if (t.hasAttribute("data-min")) { form.elements.duration_min.value = t.getAttribute("data-min"); }
    });
    form.addEventListener("change", function (ev) {
      if (ev.target.classList.contains("mat-code")) updateUnit(ev.target.closest(".row-item"));
      if (ev.target.classList.contains("insp-result")) colorResult(ev.target);
    });
    form.addEventListener("submit", function () {
      try { if (worker && worker.value.trim()) localStorage.setItem(WORKER_KEY, worker.value.trim()); } catch (e) { /* 무시 */ }
      var b = document.getElementById("save-btn");
      if (b) { b.disabled = true; b.textContent = "저장 중..."; }
    });
    $all(".mat-row", form).forEach(updateUnit);
    $all(".insp-result", form).forEach(colorResult);
    refreshEmpty();

    // AI 메모 정리
    var btn = document.getElementById("ai-parse-btn");
    var memo = document.getElementById("ai-memo");
    var msg = document.getElementById("ai-msg");
    if (!btn) return;
    btn.addEventListener("click", function () {
      var text = memo.value.trim();
      msg.hidden = false;
      if (!text) { msg.className = "ai-msg err"; msg.textContent = "정리할 메모를 입력해 주세요."; return; }
      btn.disabled = true; btn.textContent = "정리 중...";
      msg.className = "ai-msg"; msg.textContent = "AI가 메모를 정리하고 있습니다...";
      postJSON(opt.parseUrl, { memo: text }).then(function (res) {
        btn.disabled = false; btn.textContent = "AI 정리";
        if (!res.ok) { msg.className = "ai-msg err"; msg.innerHTML = errorHtml(res, opt.settingsUrl); return; }
        var d = res.data || {};
        fillForm(form, d);
        var h = "<b>양식을 채웠습니다.</b> 내용을 확인·수정한 뒤 [저장]을 눌러 주세요.";
        if (!d.equipment_code) h += "<br>설비를 찾지 못했습니다. 직접 선택해 주세요.";
        msg.className = "ai-msg ok";
        msg.innerHTML = h;
        if (d.notes && String(d.notes).trim()) {
          msg.innerHTML += '<div class="ai-notes"><b>AI 참고:</b> ' + esc(d.notes) + "</div>";
        }
      });
    });
  }

  /* ---------- 간단 마크다운 표시 (제목·목록·굵게) ---------- */
  function inline(s) {
    return esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>");
  }
  function renderMarkdown(md) {
    var out = [], list = null;
    function close() { if (list) { out.push("</" + list + ">"); list = null; } }
    String(md || "").split(/\r?\n/).forEach(function (line) {
      var m;
      if (!line.trim()) { close(); return; }
      if ((m = line.match(/^\s*(#{1,6})\s+(.*)$/))) {
        close();
        var lv = Math.min(6, m[1].length + 2);
        out.push("<h" + lv + ">" + inline(m[2]) + "</h" + lv + ">");
      } else if ((m = line.match(/^\s*[-*+]\s+(.*)$/))) {
        if (list !== "ul") { close(); out.push("<ul>"); list = "ul"; }
        out.push("<li>" + inline(m[1]) + "</li>");
      } else if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) {
        if (list !== "ol") { close(); out.push("<ol>"); list = "ol"; }
        out.push("<li>" + inline(m[1]) + "</li>");
      } else if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) {
        close(); out.push("<hr>");
      } else {
        close(); out.push("<p>" + inline(line) + "</p>");
      }
    });
    close();
    return out.join("");
  }

  function initSummary(url, settingsUrl) {
    var btn = document.getElementById("ai-sum-btn");
    var out = document.getElementById("ai-sum-out");
    if (!btn || !out) return;
    btn.addEventListener("click", function () {
      btn.disabled = true; btn.textContent = "요약 중...";
      out.hidden = false; out.className = "md"; out.textContent = "AI가 요약을 작성하고 있습니다...";
      postJSON(url, { date: btn.getAttribute("data-date") }).then(function (res) {
        btn.disabled = false; btn.textContent = "AI 일일 요약";
        if (!res.ok) { out.className = "md err"; out.innerHTML = errorHtml(res, settingsUrl); return; }
        out.innerHTML = renderMarkdown(res.markdown) +
          '<p class="hint">AI 요약은 참고용입니다. 숫자·사실은 원 일지와 대조해 주십시오.</p>';
      });
    });
  }

  /* ---------- 목록 검색 필터 ---------- */
  function initFilter(id) {
    var input = document.getElementById(id);
    if (!input) return;
    input.addEventListener("input", function () {
      var q = input.value.trim().toLowerCase();
      $all("[data-line]").forEach(function (sec) {
        var shown = 0;
        $all("[data-search]", sec).forEach(function (li) {
          var hit = !q || li.getAttribute("data-search").toLowerCase().indexOf(q) >= 0;
          li.hidden = !hit; if (hit) shown++;
        });
        sec.hidden = shown === 0;
      });
    });
  }

  window.WL = { initForm: initForm, initSummary: initSummary, initFilter: initFilter, renderMarkdown: renderMarkdown };
})();
