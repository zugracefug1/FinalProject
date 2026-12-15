"""tools 공통 모듈 — DB 연결·인자·출력·분석 함수.

규칙: 읽기는 db.py 함수 또는 db.rows(con, "SELECT ...") 만, 쓰기는 db.py 함수만 쓴다.
이 모듈은 DB에 쓰지 않는다.
"""
import argparse
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
import db  # noqa: E402

OUTPUT_DIR = ROOT / "output"
ABNORMAL = ("주의", "이상")


# ---------- 입출력 ----------
def setup_io():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass


def base_parser(desc):
    p = argparse.ArgumentParser(description=desc)
    p.add_argument("--db", help="DB 파일 경로 (기본: data/worklog.db, 시험용)")
    p.add_argument("--out", help="결과 폴더 (기본: output/, 시험용)")
    return p


def fail(msg, code=1):
    print(msg)
    sys.exit(code)


def parse_date(s, label="날짜"):
    try:
        return datetime.strptime(s or "", "%Y-%m-%d").date()
    except ValueError:
        fail(f"{label} 형식은 YYYY-MM-DD 입니다: {s}", 2)


def open_db(path=None):
    p = Path(path) if path else db.DB_PATH
    if not p.is_file():
        fail(f"DB 파일이 없습니다: {p}\n먼저 `.venv/Scripts/python.exe app/db.py` 로 DB를 준비해 주세요.")
    return db.connect(p)


def out_root(args):
    return Path(args.out) if getattr(args, "out", None) else OUTPUT_DIR


def write_md(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")
    return path


def show(path):
    p = Path(path).resolve()
    try:
        return p.relative_to(ROOT).as_posix()
    except ValueError:
        return str(p)


def header(title, **meta):
    lines = [f"# {title}", ""]
    for k, v in meta.items():
        lines.append(f"- {k}: {v}")
    lines.append(f"- 작성: {db.now()} (도구 자동 생성, 숫자는 DB 기준)")
    lines.append("")
    return lines


# ---------- 포맷 ----------
def blank(s):
    return not str(s or "").strip()


def cell(s):
    t = str(s if s is not None else "").replace("|", "/").replace("\r", " ").replace("\n", " ").strip()
    return t or "-"


def num(x):
    x = float(x or 0)
    return str(int(x)) if x == int(x) else f"{x:.2f}".rstrip("0").rstrip(".")


def fmt_min(m):
    m = int(m or 0)
    h, mm = divmod(m, 60)
    return f"{m}분 ({h}시간 {mm}분)" if h else f"{m}분"


def eq_label(code, name):
    return f"{code} {name}" if name else f"{code} (설비 기준정보 없음)"


def table(head, body):
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for r in body:
        out.append("| " + " | ".join(cell(c) for c in r) + " |")
    return out


def monday_of(d):
    return d - timedelta(days=d.weekday())


# ---------- 일지 분석 ----------
def analyze_day(con, d):
    """하루 일지 요약 + 지적사항(사실만). d: 'YYYY-MM-DD'"""
    logs = db.worklogs_by_date(con, d)
    shift_cnt = Counter(w["shift"] for w in logs)
    type_cnt = Counter(w["work_type"] for w in logs)
    eqs = []
    for w in logs:
        if w["equipment_code"] not in eqs:
            eqs.append(w["equipment_code"])
    abnormal = [(w, i) for w in logs for i in w["inspections"] if i["result"] in ABNORMAL]
    findings = []  # (분류, 문장)

    def lab(w):
        return f"#{w['id']} {eq_label(w['equipment_code'], w.get('equipment_name'))} 「{w['title']}」"

    for w in logs:
        if w["equipment_code"] == db.UNKNOWN_EQ:
            findings.append(("설비 미지정", f"{lab(w)} — 글에서 설비를 찾지 못해 '설비 미지정'으로 저장되었습니다. 설비 확인 필요."))
        if w["work_type"] == "고장수리" and blank(w["action"]):
            findings.append(("조치 미기재", f"{lab(w)} — 고장수리 일지인데 조치 내용이 비어 있습니다. 확인 필요."))
        if not int(w["duration_min"] or 0):
            findings.append(("소요시간 0", f"{lab(w)} — 소요시간이 0분으로 입력되어 있습니다. 확인 필요."))
        if w["status"] in ("진행중", "보류"):
            findings.append((f"상태 {w['status']}", f"{lab(w)} — 상태가 '{w['status']}'입니다. 후속 작업 확인 필요."))
    by_eq = defaultdict(list)
    for w in logs:
        by_eq[w["equipment_code"]].append(w)
    for code, ws in by_eq.items():
        if code == db.UNKNOWN_EQ:
            continue
        if len(ws) >= 2:
            ids = ", ".join(f"#{w['id']}({w['shift']} {w['work_type']})" for w in ws)
            findings.append(("같은 설비 중복 작업",
                             f"{eq_label(code, ws[0].get('equipment_name'))} — 같은 날 일지 {len(ws)}건: {ids}. "
                             "중복 입력인지 연속 작업인지 확인 필요."))
    if not logs:
        findings.append(("일지 0건", "해당 날짜 일지가 0건입니다. 미입력인지 휴무인지 확인 필요."))
    else:
        for s in db.SHIFTS:
            if shift_cnt[s] == 0:
                findings.append(("근무조 일지 0건", f"{s} 근무조 일지가 0건입니다. 미입력인지 확인 필요."))
    return {
        "date": d, "logs": logs, "count": len(logs), "eqs": eqs,
        "shift_cnt": shift_cnt, "type_cnt": type_cnt,
        "total_min": sum(int(w["duration_min"] or 0) for w in logs),
        "abnormal": abnormal, "findings": findings,
    }


# ---------- 자재 ----------
def material_check(con, start, end):
    """기간 자재 사용·재고 점검(읽기 전용). 예상재고 = 현재고 - 미반영 날짜 사용량."""
    usage = db.material_usage(con, start, end)
    applied = {r["work_date"]: r["applied_at"] for r in db.rows(
        con, "SELECT work_date, applied_at FROM stock_applied WHERE work_date BETWEEN ? AND ?", (start, end))}
    per_date = db.rows(con, """SELECT w.work_date, wm.material_code, SUM(wm.qty) AS used
        FROM worklog_materials wm JOIN worklogs w ON w.id=wm.worklog_id
        WHERE w.work_date BETWEEN ? AND ? GROUP BY w.work_date, wm.material_code""", (start, end))
    dates = sorted({r["work_date"] for r in per_date})
    pending = defaultdict(float)
    for r in per_date:
        if r["work_date"] not in applied:
            pending[r["material_code"]] += r["used"]
    # 반영 이후 입력된 일지의 사용량도 재고에 빠지지 않았으므로 미반영으로 본다
    for r in db.rows(con, """SELECT wm.material_code, SUM(wm.qty) AS used
            FROM worklog_materials wm JOIN worklogs w ON w.id=wm.worklog_id
            JOIN stock_applied s ON s.work_date=w.work_date
            WHERE w.work_date BETWEEN ? AND ? AND w.created_at > s.applied_at
            GROUP BY wm.material_code""", (start, end)):
        pending[r["material_code"]] += r["used"]
    items, warnings = [], []
    for u in usage:
        pend = pending.get(u["code"], 0.0)
        exp = u["stock"] - pend
        flags = []
        if exp < 0:
            flags.append("음수 재고 예상")
        elif exp < u["safety_stock"]:
            flags.append("안전재고 미만 예상")
        it = dict(u, pending=pend, expected=exp, flags=flags)
        items.append(it)
        for f in flags:
            warnings.append(f"{u['code']} {u['name']} — {f}: 현재고 {num(u['stock'])}{u['unit'] or ''}, "
                            f"미반영 사용 {num(pend)}, 차감 후 {num(exp)} (안전재고 {num(u['safety_stock'])}).")
    jobs = db.rows(con, """SELECT w.work_date, w.id, w.equipment_code, e.name AS equipment_name, w.title,
        wm.material_code, m.name AS material_name, m.unit, wm.qty
        FROM worklog_materials wm JOIN worklogs w ON w.id=wm.worklog_id
        JOIN materials m ON m.code=wm.material_code LEFT JOIN equipment e ON e.code=w.equipment_code
        WHERE w.work_date BETWEEN ? AND ? ORDER BY wm.material_code, w.work_date, w.id""", (start, end))
    late = db.rows(con, """SELECT w.work_date, w.id, w.title, w.created_at, s.applied_at
        FROM worklogs w JOIN stock_applied s ON s.work_date=w.work_date
        WHERE w.work_date BETWEEN ? AND ? AND w.created_at > s.applied_at
        AND EXISTS(SELECT 1 FROM worklog_materials wm WHERE wm.worklog_id=w.id)
        ORDER BY w.work_date, w.id""", (start, end))
    used_codes = {u["code"] for u in usage}
    already_low = [m for m in db.list_materials(con)
                   if m["code"] not in used_codes and m["stock"] < m["safety_stock"]]
    return {"start": start, "end": end, "items": items, "warnings": warnings,
            "dates": dates, "applied": applied,
            "unapplied": [d for d in dates if d not in applied],
            "jobs": jobs, "late": late, "already_low": already_low}


def pending_stock_dates(con):
    """자재 사용이 있는데 재고 반영 안 된 날짜(전체)."""
    return [r["work_date"] for r in db.rows(con, """SELECT DISTINCT w.work_date FROM worklogs w
        JOIN worklog_materials wm ON wm.worklog_id=w.id
        WHERE w.work_date NOT IN (SELECT work_date FROM stock_applied) ORDER BY w.work_date""")]


# ---------- 설비 이력 ----------
_JOSA = sorted(["으로", "에서", "에게", "까지", "부터", "이", "가", "을", "를", "은", "는",
                "에", "의", "로", "과", "와", "도", "만"], key=len, reverse=True)
_STOP = {"발생", "교체", "점검", "확인", "작업", "조치", "수리", "현상", "원인", "추정", "미상",
         "불량", "없음", "이상", "의한", "인한", "인해", "때문", "있음", "정도", "부분", "실시"}


def keywords(text):
    out = set()
    for t in re.findall(r"[0-9A-Za-z가-힣]+", str(text or "")):
        for j in _JOSA:
            if t.endswith(j) and len(t) - len(j) >= 2:
                t = t[: -len(j)]
                break
        if len(t) >= 2 and not t.isdigit() and t not in _STOP:
            out.add(t.lower() if t.isascii() else t)
    return out


def repeat_failures(con, start, end, min_count=2):
    """기간 내 같은 설비 고장수리 min_count회 이상 + 공통 원인 키워드(원인 비면 작업명)."""
    fl = db.rows(con, """SELECT w.id, w.work_date, w.shift, w.equipment_code, e.name AS equipment_name,
        e.line, w.title, w.cause, w.action, w.status FROM worklogs w
        LEFT JOIN equipment e ON e.code=w.equipment_code
        WHERE w.work_type='고장수리' AND w.work_date BETWEEN ? AND ?
        ORDER BY w.equipment_code, w.work_date, w.id""", (start, end))
    groups = defaultdict(list)
    for r in fl:
        groups[r["equipment_code"]].append(r)
    out = []
    for code, ws in groups.items():
        if len(ws) < min_count:
            continue
        kc = Counter()
        for w in ws:
            kc.update(keywords(w["cause"] if not blank(w["cause"]) else w["title"]))
        out.append({"code": code, "name": ws[0]["equipment_name"], "line": ws[0]["line"],
                    "count": len(ws), "logs": ws,
                    "keywords": [k for k, c in kc.most_common() if c >= 2]})
    out.sort(key=lambda r: (-r["count"], r["code"]))
    return out


def equipment_profile(con, code, start, end):
    eq = db.get_equipment(con, code)
    logs = [w for w in db.equipment_history(con, code, limit=1000000) if start <= w["work_date"] <= end]
    logs.sort(key=lambda w: (w["work_date"], w["id"]))
    fails = [w for w in logs if w["work_type"] == "고장수리"]
    last_fail_all = db.rows(con, "SELECT MAX(work_date) AS d FROM worklogs WHERE equipment_code=? AND work_type='고장수리'",
                            (code,))[0]["d"]
    insp = [(w, i) for w in logs for i in w["inspections"]]
    item_cnt = defaultdict(Counter)
    for w, i in insp:
        item_cnt[i["item"]][i["result"]] += 1
    mats = {}
    for w in logs:
        for m in w["materials"]:
            k = m["material_code"]
            if k not in mats:
                mats[k] = {"code": k, "name": m["name"], "unit": m["unit"], "qty": 0.0, "jobs": 0}
            mats[k]["qty"] += m["qty"]
            mats[k]["jobs"] += 1
    rep = [r for r in repeat_failures(con, start, end) if r["code"] == code]
    return {"eq": eq, "code": code, "start": start, "end": end, "logs": logs,
            "type_cnt": Counter(w["work_type"] for w in logs),
            "total_min": sum(int(w["duration_min"] or 0) for w in logs),
            "fails": fails, "last_fail_all": last_fail_all,
            "abnormal": [(w, i) for w, i in insp if i["result"] in ABNORMAL],
            "item_cnt": item_cnt, "materials": sorted(mats.values(), key=lambda m: m["code"]),
            "manuals": db.list_manuals(con, equipment_code=code), "repeat": rep[0] if rep else None}


def equipment_summary(con, start, end):
    eqs = db.rows(con, """SELECT e.code, e.name, e.line, COUNT(w.id) AS jobs,
        COALESCE(SUM(w.work_type='고장수리'), 0) AS fails,
        MAX(CASE WHEN w.work_type='고장수리' THEN w.work_date END) AS last_fail,
        COALESCE(SUM(w.duration_min), 0) AS total_min
        FROM equipment e LEFT JOIN worklogs w ON w.equipment_code=e.code AND w.work_date BETWEEN ? AND ?
        GROUP BY e.code ORDER BY e.line, e.code""", (start, end))
    ins = {r["equipment_code"]: r for r in db.rows(con, """SELECT i.equipment_code,
        SUM(i.result='주의') AS warn, SUM(i.result='이상') AS bad
        FROM inspections i JOIN worklogs w ON w.id=i.worklog_id
        WHERE w.work_date BETWEEN ? AND ? GROUP BY i.equipment_code""", (start, end))}
    man = {r["equipment_code"]: r["n"] for r in db.rows(
        con, "SELECT equipment_code, COUNT(*) AS n FROM manuals GROUP BY equipment_code")}
    for e in eqs:
        e["warn"] = (ins.get(e["code"]) or {}).get("warn") or 0
        e["bad"] = (ins.get(e["code"]) or {}).get("bad") or 0
        e["manuals"] = man.get(e["code"], 0)
    return eqs


# ---------- 매뉴얼 ----------
def set_manual_dir(path):
    if path:
        db.MANUAL_DIR = Path(path)


def unregistered(con):
    if not db.MANUAL_DIR.is_dir():
        return []
    return db.unregistered_manual_files(con)


def _norm(s):
    return re.sub(r"[^0-9A-Za-z가-힣]", "", str(s or "")).upper()


def suggest_manual(con, filename):
    stem = Path(filename).stem
    ext = Path(filename).suffix.lower()
    ns = _norm(stem)
    cands = []
    for e in db.list_equipment(con):
        nc = _norm(e["code"])
        if nc and nc in ns:
            cands.append((len(nc) + 100, e["code"], "파일명에 설비코드 포함"))
        elif _norm(e["name"]) and len(_norm(e["name"])) >= 2 and _norm(e["name"]) in ns:
            cands.append((len(_norm(e["name"])), e["code"], f"파일명에 설비명 '{e['name']}' 포함"))
    cands.sort(reverse=True)
    low = stem.lower()
    if ext in (".dwg", ".dxf") or any(k in low for k in ("도면", "drawing", "dwg")):
        dtype = "도면"
    elif any(k in low for k in ("절차", "procedure", "sop", "기준서")):
        dtype = "절차서"
    elif any(k in low for k in ("매뉴얼", "manual", "취급설명", "사용설명", "설명서", "지침")):
        dtype = "매뉴얼"
    else:
        dtype = "기타"
    m = re.search(r"(?i)(?:^|[_\-\s(])((?:v|ver\.?|rev\.?|r)\s*\d+(?:\.\d+)*)", stem)
    version = m.group(1).replace(" ", "") if m else None
    title = stem
    if version:
        title = title.replace(m.group(1), "")
    title = re.sub(r"[_]+", " ", title).strip(" -_()") or stem
    return {"filename": filename, "candidates": [(c, why) for _, c, why in cands],
            "doc_type": dtype, "version": version, "title": title}


def manual_check(con):
    mans = db.list_manuals(con)
    missing = [m for m in mans if not (db.MANUAL_DIR / m["filename"]).is_file()]
    has = {m["equipment_code"] for m in mans if m["equipment_code"]}
    no_manual = [e for e in db.list_equipment(con) if e["code"] not in has and e["code"] != db.UNKNOWN_EQ]
    bad_eq = [m for m in mans if m["equipment_code"] and not m.get("equipment_name")]
    return {"manuals": mans, "missing": missing, "no_manual": no_manual,
            "bad_eq": bad_eq, "unregistered": unregistered(con)}
