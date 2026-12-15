"""보수반 작업일지 웹앱 (Flask).

실행:  .venv/Scripts/python.exe app/app.py   (기본 http://127.0.0.1:5000)
환경변수: WORKLOG_HOST (기본 127.0.0.1 — 사내망 공개는 사용자 승인 후), WORKLOG_PORT (기본 5000)

DB 쓰기는 반드시 db.py 함수로만 한다. 이 파일 안의 SQL 은 화면용 읽기(SELECT) 보조 쿼리뿐이다.
AI 기능은 ai.py 를 그대로 사용한다(결과는 제안일 뿐, 저장은 사람이 폼에서 확인 후).
"""
import os
import sys
import threading
from datetime import date, datetime, timedelta
from itertools import groupby
from pathlib import Path

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template, request,
                   send_from_directory, url_for)
from werkzeug.exceptions import NotFound

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai  # noqa: E402
import db  # noqa: E402

app = Flask(__name__)
app.secret_key = os.environ.get("WORKLOG_SECRET") or os.urandom(24)
app.json.ensure_ascii = False
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

TYPE_CLASS = {"정기점검": "t-insp", "고장수리": "t-fail", "예방정비": "t-prev",
              "개선작업": "t-impr", "기타": "t-etc"}
RESULT_CLASS = {"정상": "r-ok", "주의": "r-warn", "이상": "r-bad"}
STATUS_CLASS = {"완료": "s-done", "진행중": "s-prog", "보류": "s-hold"}
# 브라우저에서 바로 볼 수 있는 형식 (그 밖의 형식은 [보기] 대신 다운로드)
INLINE_TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
                ".bmp": "image/bmp", ".svg": "image/svg+xml", ".txt": "text/plain",
                ".md": "text/plain", ".csv": "text/plain"}
TEXT_EXT = {".txt", ".md", ".csv"}
# svg·텍스트 도면은 스크립트 실행을 막는 CSP 를 붙여 보여 준다
SAFE_VIEW_CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox"
FORM_FIELDS = ["work_date", "shift", "worker", "equipment_code", "work_type", "title",
               "content", "cause", "action", "duration_min", "status"]
MEMO_MAX = getattr(ai, "MAX_MEMO", 3000)

# ---------- DB 연결 ----------
_ready = False
_ready_lock = threading.Lock()


def ensure_db():
    """첫 요청 때 한 번 테이블 생성 + 기준정보 적재 (db.DB_PATH 를 그 시점에 읽는다)."""
    global _ready
    if not _ready:
        with _ready_lock:
            if not _ready:
                db.init_db()
                _ready = True


def get_con():
    if "con" not in g:
        ensure_db()
        g.con = db.connect()
    return g.con


@app.teardown_appcontext
def _close_con(exc):
    con = g.pop("con", None)
    if con is not None:
        con.close()


# ---------- 공통 도우미 ----------
def today_str():
    return date.today().isoformat()


def parse_date(s):
    try:
        return datetime.strptime(s or "", "%Y-%m-%d").date()
    except ValueError:
        return None


def fmt_minutes(m):
    m = int(m or 0)
    if m < 60:
        return f"{m}분"
    h, r = divmod(m, 60)
    return f"{h}시간 {r}분" if r else f"{h}시간"


def fmt_qty(q):
    if q is None:
        return ""
    q = float(q)
    return str(int(q)) if q.is_integer() else f"{q:g}"


def viewable(filename):
    return Path(filename or "").suffix.lower() in INLINE_TYPES


BIG_FILE = 1024 * 1024  # 자료실 '큰 파일' 경고 기준 (블루투스 접속은 느림)


def manual_size(filename):
    """자료실 화면 표시용 파일 크기(바이트). 파일이 없거나 허용되지 않는 경로면 None."""
    name = filename or ""
    if Path(name).name != name or name in ("", ".", ".."):
        return None
    try:
        return (db.MANUAL_DIR / name).stat().st_size
    except OSError:
        return None


def fmt_filesize(n):
    if n is None:
        return ""
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def group_by_line(items):
    out = []
    for line, grp in groupby(items, key=lambda e: e.get("line") or "기타"):
        out.append((line, list(grp)))
    return out


def default_shift():
    h = datetime.now().hour
    return "주간" if 7 <= h < 19 else "야간"


@app.context_processor
def _globals():
    return {"TYPE_CLASS": TYPE_CLASS, "RESULT_CLASS": RESULT_CLASS, "STATUS_CLASS": STATUS_CLASS,
            "viewable": viewable, "today": today_str()}


app.jinja_env.filters["minutes"] = fmt_minutes
app.jinja_env.filters["qty"] = fmt_qty
app.jinja_env.filters["filesize"] = fmt_filesize
app.jinja_env.globals.update(manual_size=manual_size, BIG_FILE=BIG_FILE)


# ---------- 화면용 읽기 보조 쿼리 (SELECT 전용) ----------
def equipment_overview(con):
    return db.rows(con, """SELECT e.code, e.name, e.line, e.location, e.category,
        COUNT(w.id) AS jobs, MAX(w.work_date) AS last_date,
        SUM(CASE WHEN w.work_type='고장수리' THEN 1 ELSE 0 END) AS failures
        FROM equipment e LEFT JOIN worklogs w ON w.equipment_code=e.code
        GROUP BY e.code ORDER BY e.line, e.code""")


def equipment_stats(con, code):
    r = db.rows(con, """SELECT COUNT(*) AS jobs,
        COALESCE(SUM(CASE WHEN work_type='고장수리' THEN 1 ELSE 0 END),0) AS failures,
        COALESCE(SUM(duration_min),0) AS minutes, MIN(work_date) AS first_date,
        MAX(work_date) AS last_date FROM worklogs WHERE equipment_code=?""", (code,))
    return r[0]


def equipment_issue_inspections(con, code, limit=100):
    return db.rows(con, """SELECT i.item, i.result, i.value, i.note, w.id AS worklog_id,
        w.work_date, w.title FROM inspections i JOIN worklogs w ON w.id=i.worklog_id
        WHERE i.equipment_code=? AND i.result IN ('주의','이상')
        ORDER BY w.work_date DESC, i.id DESC LIMIT ?""", (code, limit))


def stock_applied_at(con, work_date):
    r = con.execute("SELECT applied_at FROM stock_applied WHERE work_date=?", (work_date,)).fetchone()
    return r[0] if r else None


# ---------- 일지 입력 ----------
def parse_form(f):
    d = {k: (f.get(k) or "").strip() for k in FORM_FIELDS}
    mats = []
    for code, qty in zip(f.getlist("mat_code"), f.getlist("mat_qty")):
        code, qty = code.strip(), qty.strip()
        if code or qty:
            mats.append({"material_code": code, "qty": qty})
    insps = []
    for item, res, val, note in zip(f.getlist("insp_item"), f.getlist("insp_result"),
                                    f.getlist("insp_value"), f.getlist("insp_note")):
        item, val, note = item.strip(), val.strip(), note.strip()
        if item or val or note:
            insps.append({"item": item, "result": res.strip(), "value": val, "note": note})
    d["materials"], d["inspections"] = mats, insps
    return d


def check_form(con, d):
    """화면 전용 검사 + db.validate_worklog 검사 결과를 합친다."""
    err = []
    dur = d.get("duration_min", "")
    if dur == "":
        d["duration_min"] = 0
    else:
        try:
            d["duration_min"] = int(dur)
            if d["duration_min"] < 0:
                raise ValueError
        except ValueError:
            err.append("소요시간은 0 이상의 정수(분)로 입력해 주세요.")
            d["duration_min"] = dur
    if any(not m["material_code"] for m in d["materials"]):
        err.append("사용 자재 행에서 자재를 선택해 주세요. (필요 없는 행은 삭제)")
    check = dict(d, materials=[m for m in d["materials"] if m["material_code"]],
                 duration_min=0 if err else d["duration_min"])
    err += db.validate_worklog(con, check)
    return err


def form_context(con, form, errors=None):
    equipment = db.list_equipment(con)
    return dict(form=form, errors=errors or [], eq_groups=group_by_line(equipment),
                materials=db.list_materials(con), shifts=db.SHIFTS, work_types=db.WORK_TYPES,
                statuses=db.STATUSES, results=db.RESULTS, has_equipment=bool(equipment),
                ai_ready=ai.is_ready(), memo_max=MEMO_MAX)


@app.route("/")
def index():
    """기본 화면: 오늘 한 일을 자유롭게 적으면 AI가 작업별로 추론(글에 없는 내용은 빈칸)."""
    con = get_con()
    equipment = db.list_equipment(con)
    return render_template("write.html", today=today_str(), shift=default_shift(), shifts=db.SHIFTS,
                           eq_groups=group_by_line(equipment), materials=db.list_materials(con),
                           work_types=db.WORK_TYPES, statuses=db.STATUSES, results=db.RESULTS,
                           unknown_eq=db.UNKNOWN_EQ, ai_ready=ai.is_ready(), memo_max=MEMO_MAX)


@app.route("/form", methods=["GET", "POST"])
def form_entry():
    """보조 화면: 양식으로 직접 입력 (AI를 쓸 수 없을 때)."""
    con = get_con()
    if request.method == "POST":
        d = parse_form(request.form)
        errors = check_form(con, d)
        if not errors:
            try:
                wid = db.add_worklog(con, d)
            except ValueError as e:
                errors = str(e).splitlines()
            else:
                flash(f"작업일지 #{wid} 「{d['title']}」 저장되었습니다.", "ok")
                return redirect(url_for("logs", date=d["work_date"], _anchor=f"log-{wid}"))
        return render_template("index.html", **form_context(con, d, errors)), 400
    form = {"work_date": today_str(), "shift": default_shift(), "status": "완료",
            "materials": [], "inspections": []}
    return render_template("index.html", **form_context(con, form))


# ---------- 날짜별 일지 ----------
def day_summary(logs):
    insps = [i for w in logs for i in w["inspections"]]
    return {"count": len(logs),
            "equipment": len({w["equipment_code"] for w in logs}),
            "minutes": sum(int(w["duration_min"] or 0) for w in logs),
            "bad": sum(1 for i in insps if i["result"] == "이상"),
            "warn": sum(1 for i in insps if i["result"] == "주의"),
            "failures": sum(1 for w in logs if w["work_type"] == "고장수리")}


@app.route("/logs")
def logs():
    con = get_con()
    raw = request.args.get("date") or today_str()
    day = parse_date(raw)
    if not day:
        flash("날짜 형식은 YYYY-MM-DD 입니다. 오늘 날짜로 표시합니다.", "warn")
        day = date.today()
    ds = day.isoformat()
    items = db.worklogs_by_date(con, ds)
    groups = []
    for code, grp in groupby(items, key=lambda w: w["equipment_code"]):
        grp = list(grp)
        groups.append({"code": code, "name": grp[0].get("equipment_name") or "(미등록 설비)",
                       "line": grp[0].get("line") or "", "logs": grp,
                       "minutes": sum(int(w["duration_min"] or 0) for w in grp)})
    applied = stock_applied_at(con, ds)
    usage = []
    for u in db.material_usage(con, ds, ds):
        stock = float(u["stock"] or 0)
        expected = stock if applied else stock - float(u["used"] or 0)
        u["expected"] = expected
        u["low"] = expected < float(u["safety_stock"] or 0)
        usage.append(u)
    return render_template("logs.html", day=ds, logs=items, groups=groups, summary=day_summary(items),
                           usage=usage, applied=applied, ai_ready=ai.is_ready(),
                           prev_day=(day - timedelta(days=1)).isoformat(),
                           next_day=(day + timedelta(days=1)).isoformat(),
                           weekday="월화수목금토일"[day.weekday()])


@app.route("/log/<int:wid>")
def log_detail(wid):
    w = db.get_worklog(get_con(), wid)
    if not w:
        abort(404, description=f"작업일지 #{wid} 를 찾을 수 없습니다.")
    return render_template("log_detail.html", w=w)


# ---------- 설비 ----------
@app.route("/equipment")
def equipment_list():
    eqs = equipment_overview(get_con())
    return render_template("equipment_list.html", groups=group_by_line(eqs), total=len(eqs))


@app.route("/equipment/<code>")
def equipment_detail(code):
    con = get_con()
    eq = db.get_equipment(con, code)
    if not eq:
        abort(404, description=f"설비코드 {code} 를 찾을 수 없습니다.")
    return render_template("equipment_detail.html", eq=eq, history=db.equipment_history(con, code),
                           stats=equipment_stats(con, code),
                           issues=equipment_issue_inspections(con, code),
                           manuals=db.list_manuals(con, equipment_code=code))


# ---------- 도면·매뉴얼 자료실 ----------
@app.route("/manuals")
def manuals():
    con = get_con()
    q = (request.args.get("q") or "").strip()
    eq = (request.args.get("equipment") or "").strip()
    dt = (request.args.get("doc_type") or "").strip()
    items = db.list_manuals(con, q=q or None, equipment_code=eq or None, doc_type=dt or None)
    for m in items:
        m["exists"] = (db.MANUAL_DIR / m["filename"]).is_file()
    return render_template("manuals.html", items=items, q=q, eq=eq, dt=dt,
                           eq_groups=group_by_line(db.list_equipment(con)), doc_types=db.DOC_TYPES)


def _manual_file(mid):
    m = db.get_manual(get_con(), mid)
    if not m:
        abort(404, description=f"자료 #{mid} 가 등록되어 있지 않습니다.")
    name = m["filename"]
    # DB 에 등록된 '파일명'만 허용 (하위 경로·상위 경로 금지)
    if Path(name).name != name or name in ("", ".", ".."):
        abort(404, description="허용되지 않는 파일 경로입니다.")
    if not (db.MANUAL_DIR / name).is_file():
        abort(404, description=f"manuals/ 폴더에 파일이 없습니다: {name}")
    return m, name


def _text_mimetype(path):
    """텍스트 자료는 UTF-8 이 아니면 CP949 로 표시."""
    try:
        path.read_bytes().decode("utf-8")
        return "text/plain; charset=utf-8"
    except UnicodeDecodeError:
        return "text/plain; charset=cp949"


@app.route("/manuals/view/<int:mid>")
def manual_view(mid):
    m, name = _manual_file(mid)
    ext = Path(name).suffix.lower()
    if ext not in INLINE_TYPES:
        return redirect(url_for("manual_download", mid=mid))
    mt = _text_mimetype(db.MANUAL_DIR / name) if ext in TEXT_EXT else INLINE_TYPES[ext]
    resp = send_from_directory(db.MANUAL_DIR, name, mimetype=mt, as_attachment=False)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    if ext == ".svg" or ext in TEXT_EXT:
        resp.headers["Content-Security-Policy"] = SAFE_VIEW_CSP
    return resp


@app.route("/manuals/download/<int:mid>")
def manual_download(mid):
    m, name = _manual_file(mid)
    return send_from_directory(db.MANUAL_DIR, name, as_attachment=True, download_name=name)


# ---------- AI 설정 ----------
@app.route("/settings", methods=["GET", "POST"])
def settings():
    test_result = None
    if request.method == "POST":
        action = request.form.get("action", "save")
        if action == "clear":
            ai.clear_api_key()
            flash("저장된 API 키를 삭제했습니다.", "ok")
            return redirect(url_for("settings"))
        f = request.form
        try:
            # 빈칸은 '변경 없음' (키는 기존 키 유지, 모델·URL 은 기존/기본값 유지)
            ai.save_config(provider=f.get("provider", "gemini"), api_key=f.get("api_key", ""),
                           model=(f.get("model") or "").strip() or None,
                           ollama_url=(f.get("ollama_url") or "").strip() or None,
                           ollama_model=(f.get("ollama_model") or "").strip() or None)
        except ai.AIError as e:
            flash(str(e), "err")
            return redirect(url_for("settings"))
        if action == "test":
            try:
                test_result = {"ok": True, "msg": ai.test_connection()[:300]}
            except ai.AIError as e:
                test_result = {"ok": False, "msg": str(e)}
        else:
            flash("AI 설정을 저장했습니다.", "ok")
            return redirect(url_for("settings"))
    return render_template("settings.html", cfg=ai.public_config(), test_result=test_result,
                           providers=getattr(ai, "PROVIDERS", {"gemini": "Google Gemini", "ollama": "로컬 AI (Ollama)"}),
                           defaults=ai.DEFAULT_CONFIG)


# ---------- JSON API ----------
def _ai_fail(msg, status):
    return jsonify(ok=False, error=msg, need_key=not ai.is_ready()), status


@app.route("/api/ai/parse", methods=["POST"])
def api_ai_parse():
    body = request.get_json(silent=True) or {}
    memo = str(body.get("memo") or "").strip()
    if not memo:
        return _ai_fail("정리할 메모를 입력해 주세요.", 400)
    if len(memo) > MEMO_MAX:
        return _ai_fail(f"메모는 {MEMO_MAX}자 이내로 입력해 주세요.", 400)
    con = get_con()
    try:
        data = ai.parse_worklog(memo, db.list_equipment(con), db.list_materials(con),
                                db.WORK_TYPES, db.SHIFTS)
    except ai.AIError as e:
        return _ai_fail(str(e), 502)
    return jsonify(ok=True, data=data)


@app.route("/api/ai/extract", methods=["POST"])
def api_ai_extract():
    """자유글 → 작업 목록 제안 (저장 안 함)."""
    body = request.get_json(silent=True) or {}
    text = str(body.get("text") or "").strip()
    if not text:
        return _ai_fail("오늘 한 일을 적어 주세요.", 400)
    if len(text) > MEMO_MAX:
        return _ai_fail(f"글은 {MEMO_MAX}자 이내로 적어 주세요.", 400)
    con = get_con()
    try:
        jobs = ai.extract_jobs(text, db.list_equipment(con), db.list_materials(con))
    except ai.AIError as e:
        return _ai_fail(str(e), 502)
    return jsonify(ok=True, jobs=jobs)


@app.route("/api/worklogs/save", methods=["POST"])
def api_worklogs_save():
    """확인한 작업들을 한 번에 저장. 하나라도 틀리면 아무것도 저장하지 않는다.
    빈 항목은 빈칸 그대로 저장하고, 설비를 모르면 '설비 미지정', 작업명이 없으면 내용 앞부분을 쓴다."""
    body = request.get_json(silent=True) or {}
    head = {k: str(body.get(k) or "").strip() for k in ("work_date", "shift", "worker")}
    raw = str(body.get("raw_memo") or "").strip()[:MEMO_MAX]
    jobs = body.get("jobs") or []
    if not isinstance(jobs, list) or not jobs:
        return jsonify(ok=False, errors=["저장할 작업이 없습니다."]), 400
    con = get_con()
    items, errors = [], []
    for n, j in enumerate(jobs, 1):
        if not isinstance(j, dict):
            continue
        d = dict(head, raw_memo=raw)
        for k in ("equipment_code", "work_type", "title", "content", "cause", "action", "status"):
            d[k] = str(j.get(k) or "").strip()
        d["equipment_code"] = d["equipment_code"] or db.UNKNOWN_EQ
        d["work_type"] = d["work_type"] or "기타"
        d["status"] = d["status"] or "완료"
        d["title"] = d["title"] or (d["content"][:20] if d["content"] else "")
        try:
            d["duration_min"] = max(0, int(j.get("duration_min") or 0))
        except (TypeError, ValueError):
            d["duration_min"] = 0
        d["materials"] = [{"material_code": str(m.get("material_code") or ""), "qty": m.get("qty")}
                          for m in j.get("materials") or [] if isinstance(m, dict) and m.get("material_code")]
        d["inspections"] = [{"item": str(i.get("item") or ""), "result": str(i.get("result") or ""),
                             "value": str(i.get("value") or ""), "note": str(i.get("note") or "")}
                            for i in j.get("inspections") or [] if isinstance(i, dict) and str(i.get("item") or "").strip()]
        errs = db.validate_worklog(con, d)
        errors += [f"작업 {n}: {e}" for e in errs]
        items.append(d)
    if errors:
        return jsonify(ok=False, errors=errors), 400
    ids = [db.add_worklog(con, d) for d in items]
    return jsonify(ok=True, ids=ids, url=url_for("logs", date=head["work_date"]))


@app.route("/api/ai/summary", methods=["POST"])
def api_ai_summary():
    body = request.get_json(silent=True) or {}
    day = parse_date(str(body.get("date") or ""))
    if not day:
        return _ai_fail("날짜 형식은 YYYY-MM-DD 입니다.", 400)
    ds = day.isoformat()
    logs_ = db.worklogs_by_date(get_con(), ds)
    try:
        md = ai.summarize_day(ds, logs_)
    except ai.AIError as e:
        return _ai_fail(str(e), 502)
    return jsonify(ok=True, date=ds, count=len(logs_), markdown=md)


@app.route("/api/worklogs")
def api_worklogs():
    raw = request.args.get("date") or today_str()
    day = parse_date(raw)
    if not day:
        return jsonify(ok=False, error="날짜 형식은 YYYY-MM-DD 입니다."), 400
    items = db.worklogs_by_date(get_con(), day.isoformat())
    return jsonify(ok=True, date=day.isoformat(), count=len(items), worklogs=items)


@app.route("/health")
def health():
    try:
        get_con().execute("SELECT 1").fetchone()
        ok = True
    except Exception:  # noqa: BLE001
        ok = False
    return jsonify(status="ok" if ok else "db_error", db=ok, time=db.now()), (200 if ok else 500)


# ---------- 오류 화면 ----------
@app.errorhandler(404)
def not_found(e):
    msg = getattr(e, "description", None)
    if not msg or msg == NotFound.description:
        msg = "요청한 페이지를 찾을 수 없습니다."
    if request.path.startswith("/api/"):
        return jsonify(ok=False, error=msg), 404
    return render_template("error.html", code=404, msg=msg), 404


@app.errorhandler(413)
def too_large(e):
    return render_template("error.html", code=413, msg="입력 내용이 너무 큽니다."), 413


@app.route("/connect")
def connect_info():
    """휴대폰 블루투스 접속 안내."""
    return render_template("connect.html", bind=app.config.get("BIND", {"mode": "pc", "urls": []}))


def choose_bind(argv):
    """접속 범위 결정. 회사 규칙: PC 자신(127.0.0.1) 또는 블루투스 PAN 주소만 허용.
    0.0.0.0·유선/무선 LAN 주소로는 열지 않는다."""
    port = int(os.environ.get("WORKLOG_PORT", "5000"))
    want = "bluetooth" if ("--bluetooth" in argv or os.environ.get("WORKLOG_HOST") == "bluetooth") else "pc"
    if os.environ.get("WORKLOG_HOST") not in (None, "", "127.0.0.1", "localhost", "bluetooth"):
        sys.exit("[중단] WORKLOG_HOST 는 127.0.0.1 또는 bluetooth 만 허용됩니다(회사 규칙: 블루투스 전용).")
    if want == "pc":
        return {"mode": "pc", "hosts": ["127.0.0.1"], "port": port, "urls": [f"http://127.0.0.1:{port}"]}
    import netinfo
    bt = netinfo.bluetooth_ipv4()
    if not bt:
        sys.exit("[중단] 블루투스 PAN 주소를 찾지 못했습니다.\n"
                 " - 블루투스 어댑터가 장착되어 있는지\n"
                 " - 휴대폰과 페어링 후 PAN(블루투스 테더링/개인 영역 네트워크)이 연결되었는지 확인해 주십시오.\n"
                 "다른 네트워크(유선·무선 LAN)로는 대신 열지 않습니다.")
    ips = [b["ip"] for b in bt]
    return {"mode": "bluetooth", "hosts": ["127.0.0.1"] + ips, "port": port,
            "urls": [f"http://{ip}:{port}" for ip in ips], "adapters": bt}


def serve(bind):
    """여러 주소(127.0.0.1 + 블루투스 IP)에 각각 바인딩해서 실행."""
    from werkzeug.serving import make_server
    servers = [make_server(h, bind["port"], app, threaded=True) for h in bind["hosts"]]
    for s in servers[1:]:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        servers[0].serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    ensure_db()
    bind = choose_bind(sys.argv[1:])
    app.config["BIND"] = bind
    print(f"보수반 작업일지 웹앱 (DB: {db.DB_PATH})")
    print(f"  PC 에서:     http://127.0.0.1:{bind['port']}")
    if bind["mode"] == "bluetooth":
        for u in bind["urls"]:
            print(f"  휴대폰(블루투스)에서: {u}")
        print("  ※ 블루투스 PAN 주소에만 열려 있습니다. 유선·무선 LAN 으로는 접속되지 않습니다.")
    serve(bind)
