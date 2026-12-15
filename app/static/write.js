/* 자유글 일지쓰기 — 글 → AI 추론 → 확인·수정 → 모두 저장 (외부 라이브러리 없음) */
(function () {
  "use strict";
  var REF = JSON.parse(document.getElementById("w-ref").textContent);
  var WORKER_KEY = "wl_worker";
  var NONE = "글에 없음";
  var $ = function (id) { return document.getElementById(id); };
  var jobsBox = $("w-jobs"), msg = $("w-msg"), text = $("w-text"), worker = $("w-worker");
  var MAT = {};
  REF.materials.forEach(function (m) { MAT[m.code] = m; });

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function postJSON(url, body) {
    return fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then(function (r) { return r.json().catch(function () { return { ok: false, error: "서버 응답을 읽을 수 없습니다 (HTTP " + r.status + ")." }; }); })
      .catch(function () { return { ok: false, error: "서버에 연결할 수 없습니다." }; });
  }
  function show(kind, html) { msg.hidden = false; msg.className = "ai-msg " + (kind || ""); msg.innerHTML = html; }

  try { worker.value = localStorage.getItem(WORKER_KEY) || ""; } catch (e) { /* 무시 */ }
  text.addEventListener("input", function () { $("w-count").textContent = text.value.length + " / " + text.maxLength; });

  /* ---------- 카드 만들기 ---------- */
  function opts(list, sel, blankLabel) {
    var h = blankLabel !== undefined ? '<option value="">' + esc(blankLabel) + "</option>" : "";
    list.forEach(function (v) { h += '<option value="' + esc(v) + '"' + (v === sel ? " selected" : "") + ">" + esc(v) + "</option>"; });
    return h;
  }
  function eqOpts(sel) {
    var h = '<option value="">설비 미지정 (글에 없음)</option>';
    REF.equipment.forEach(function (g) {
      if (g[0] === "미지정") return;
      h += '<optgroup label="' + esc(g[0]) + '">';
      g[1].forEach(function (e) {
        h += '<option value="' + esc(e.code) + '"' + (e.code === sel ? " selected" : "") + ">" + esc(e.name) + " (" + esc(e.code) + ")</option>";
      });
      h += "</optgroup>";
    });
    return h;
  }
  function matOpts(sel) {
    var h = "";
    REF.materials.forEach(function (m) {
      h += '<option value="' + esc(m.code) + '"' + (m.code === sel ? " selected" : "") + ">" + esc(m.name) + (m.spec ? " (" + esc(m.spec) + ")" : "") + "</option>";
    });
    return h;
  }
  function matRow(m) {
    m = m || {};
    var unit = MAT[m.material_code] ? MAT[m.material_code].unit || "" : "";
    return '<div class="row-item mat-row"><select class="j-mat" aria-label="자재">' + matOpts(m.material_code) + "</select>" +
      '<div class="qty-wrap"><input class="j-qty" inputmode="decimal" aria-label="수량" placeholder="수량(글에 없음)" value="' + esc(m.qty) + '"><span class="unit">' + esc(unit) + "</span></div>" +
      '<button type="button" class="btn-del" data-del>삭제</button></div>';
  }
  function inspRow(i) {
    i = i || {};
    return '<div class="row-item insp-row"><input class="j-item" aria-label="점검 항목" placeholder="점검 항목" value="' + esc(i.item) + '">' +
      '<select class="j-res" aria-label="결과">' + opts(REF.results, i.result || "정상") + "</select>" +
      '<input class="j-val" aria-label="측정값" placeholder="측정값" value="' + esc(i.value) + '">' +
      '<input class="j-note" aria-label="비고" placeholder="비고" value="' + esc(i.note) + '">' +
      '<button type="button" class="btn-del" data-del>삭제</button></div>';
  }
  function field(label, cls, val, multiline) {
    var empty = val === "" || val == null || val === 0;
    var input = multiline
      ? '<textarea class="' + cls + '" rows="2" placeholder="' + NONE + '">' + esc(val) + "</textarea>"
      : '<input class="' + cls + '"' + (cls === "j-dur" ? ' inputmode="numeric"' : "") + ' placeholder="' + NONE + '" value="' + esc(val) + '">';
    return '<label class="' + (empty ? "is-empty" : "") + '">' + esc(label) + input + "</label>";
  }

  function card(j, n) {
    var el = document.createElement("section");
    el.className = "card job";
    el.innerHTML =
      '<div class="card-head"><h2>작업 ' + n + '</h2><button type="button" class="btn btn-ghost" data-remove>이 작업 빼기</button></div>' +
      (j.source_text ? '<blockquote class="src">“' + esc(j.source_text) + '”</blockquote>' : "") +
      (j.missing && j.missing.length ? '<p class="missing">글에 없음: ' + j.missing.map(esc).join(", ") + "</p>" : "") +
      (j.notes ? '<p class="ai-notes"><b>AI 참고:</b> ' + esc(j.notes) + "</p>" : "") +
      (j.unlisted_materials && j.unlisted_materials.length ? '<p class="ai-notes"><b>자재목록에 없는 자재:</b> ' + j.unlisted_materials.map(esc).join(", ") + " — 기준정보 등록이 필요합니다.</p>" : "") +
      '<div class="grid2">' +
        '<label class="' + (j.equipment_code ? "" : "is-empty") + '">설비<select class="j-eq">' + eqOpts(j.equipment_code) + "</select></label>" +
        "<label>작업유형<select class=\"j-type\">" + opts(REF.work_types, j.work_type || "기타") + "</select></label>" +
      "</div>" +
      field("작업명", "j-title", j.title) +
      field("작업내용", "j-content", j.content, true) +
      '<div class="grid2">' + field("원인", "j-cause", j.cause, true) + field("조치", "j-action", j.action, true) + "</div>" +
      '<div class="grid2">' +
        field("소요시간(분)", "j-dur", j.duration_min || "") +
        "<label>상태<select class=\"j-status\">" + opts(REF.statuses, j.status || "완료") + "</select></label>" +
      "</div>" +
      '<div class="job-sub"><div class="card-head"><span class="sub-lbl">사용 자재</span><button type="button" class="btn-mini" data-add="mat">+ 자재</button></div>' +
        '<div class="rows j-mats">' + (j.materials || []).map(matRow).join("") + "</div>" +
        ((j.materials || []).length ? "" : '<p class="empty-hint">' + NONE + "</p>") + "</div>" +
      '<div class="job-sub"><div class="card-head"><span class="sub-lbl">점검</span><button type="button" class="btn-mini" data-add="insp">+ 점검</button></div>' +
        '<div class="rows j-insps">' + (j.inspections || []).map(inspRow).join("") + "</div>" +
        ((j.inspections || []).length ? "" : '<p class="empty-hint">' + NONE + "</p>") + "</div>";
    return el;
  }

  function renumber() {
    var cards = jobsBox.querySelectorAll(".job");
    cards.forEach(function (c, i) { c.querySelector("h2").textContent = "작업 " + (i + 1); });
    $("w-savebar").hidden = !cards.length;
  }

  jobsBox.addEventListener("click", function (ev) {
    var t = ev.target, c = t.closest(".job");
    if (t.hasAttribute("data-remove")) { c.remove(); renumber(); }
    else if (t.hasAttribute("data-del")) { t.closest(".row-item").remove(); }
    else if (t.getAttribute("data-add") === "mat") { c.querySelector(".j-mats").insertAdjacentHTML("beforeend", matRow()); hideHint(c, ".j-mats"); }
    else if (t.getAttribute("data-add") === "insp") { c.querySelector(".j-insps").insertAdjacentHTML("beforeend", inspRow()); hideHint(c, ".j-insps"); }
  });
  jobsBox.addEventListener("change", function (ev) {
    if (ev.target.classList.contains("j-mat")) {
      var m = MAT[ev.target.value];
      ev.target.closest(".row-item").querySelector(".unit").textContent = m ? m.unit || "" : "";
    }
  });
  jobsBox.addEventListener("input", function (ev) {
    var l = ev.target.closest("label");
    if (l) l.classList.toggle("is-empty", !ev.target.value.trim());
  });
  function hideHint(c, sel) { var p = c.querySelector(sel).nextElementSibling; if (p) p.remove(); }

  /* ---------- AI 정리 ---------- */
  $("w-run").addEventListener("click", function () {
    var b = this, t = text.value.trim();
    if (!t) { show("err", "오늘 한 일을 적어 주세요."); return; }
    b.disabled = true; b.textContent = "정리 중...";
    show("", "AI가 글을 읽고 작업별로 나누고 있습니다...");
    postJSON(REF.extract_url, { text: t }).then(function (res) {
      b.disabled = false; b.textContent = "🤖 AI로 정리하기";
      if (!res.ok) {
        show("err", esc(res.error || "오류가 발생했습니다.") + (res.need_key ? ' <a href="' + esc(REF.settings_url) + '">AI 설정</a>' : ""));
        return;
      }
      jobsBox.innerHTML = "";
      res.jobs.forEach(function (j, i) { jobsBox.appendChild(card(j, i + 1)); });
      renumber();
      show("ok", "<b>작업 " + res.jobs.length + "건으로 정리했습니다.</b> 빈칸은 글에 없던 내용입니다. 확인·수정 후 [모두 저장]을 눌러 주세요.");
      jobsBox.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });

  /* ---------- 저장 ---------- */
  function collect(c) {
    var v = function (s) { var e = c.querySelector(s); return e ? e.value.trim() : ""; };
    return {
      equipment_code: v(".j-eq"), work_type: v(".j-type"), title: v(".j-title"), content: v(".j-content"),
      cause: v(".j-cause"), action: v(".j-action"), duration_min: v(".j-dur") || 0, status: v(".j-status"),
      materials: Array.prototype.map.call(c.querySelectorAll(".mat-row"), function (r) {
        return { material_code: r.querySelector(".j-mat").value, qty: r.querySelector(".j-qty").value.trim() };
      }),
      inspections: Array.prototype.filter.call(c.querySelectorAll(".insp-row"), function (r) {
        return r.querySelector(".j-item").value.trim();
      }).map(function (r) {
        return { item: r.querySelector(".j-item").value.trim(), result: r.querySelector(".j-res").value,
                 value: r.querySelector(".j-val").value.trim(), note: r.querySelector(".j-note").value.trim() };
      })
    };
  }

  $("w-save").addEventListener("click", function () {
    var b = this;
    if (!worker.value.trim()) { show("err", "작업자 이름을 적어 주세요."); worker.focus(); return; }
    var jobs = Array.prototype.map.call(jobsBox.querySelectorAll(".job"), collect);
    var noQty = jobs.some(function (j) { return j.materials.some(function (m) { return !m.qty; }); });
    if (noQty) { show("err", "자재 수량이 글에 없어 비어 있습니다. 수량을 적거나 그 자재 행을 삭제해 주세요."); return; }
    b.disabled = true; b.textContent = "저장 중...";
    postJSON(REF.save_url, {
      work_date: $("w-date").value, shift: $("w-shift").value, worker: worker.value.trim(),
      raw_memo: text.value.trim(), jobs: jobs
    }).then(function (res) {
      b.disabled = false; b.textContent = "모두 저장";
      if (!res.ok) { show("err", "<b>저장하지 못했습니다.</b><br>" + (res.errors || [res.error]).map(esc).join("<br>")); return; }
      try { localStorage.setItem(WORKER_KEY, worker.value.trim()); } catch (e) { /* 무시 */ }
      location.href = res.url;
    });
  });
})();
