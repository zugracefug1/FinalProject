"""보수반 작업일지 DB 모듈 — DB 접근은 반드시 이 모듈의 함수로만 한다."""
import csv
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "worklog.db"
SEED_DIR = ROOT / "data" / "seed"
MANUAL_DIR = ROOT / "manuals"

SHIFTS = ["주간", "야간", "상주"]
WORK_TYPES = ["정기점검", "고장수리", "예방정비", "개선작업", "기타"]
STATUSES = ["완료", "진행중", "보류"]
RESULTS = ["정상", "주의", "이상"]
DOC_TYPES = ["매뉴얼", "도면", "절차서", "기타"]
UNKNOWN_EQ = "ETC-000"  # 자유글에서 설비를 찾지 못했을 때 쓰는 '설비 미지정'

SCHEMA = """
CREATE TABLE IF NOT EXISTS equipment(
    code TEXT PRIMARY KEY, name TEXT NOT NULL, line TEXT, location TEXT, category TEXT);
CREATE TABLE IF NOT EXISTS materials(
    code TEXT PRIMARY KEY, name TEXT NOT NULL, spec TEXT, unit TEXT,
    stock REAL DEFAULT 0, safety_stock REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS worklogs(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    work_date TEXT NOT NULL, shift TEXT NOT NULL, worker TEXT NOT NULL,
    equipment_code TEXT NOT NULL REFERENCES equipment(code),
    work_type TEXT NOT NULL, title TEXT NOT NULL, content TEXT,
    cause TEXT, action TEXT, duration_min INTEGER DEFAULT 0,
    status TEXT NOT NULL DEFAULT '완료', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS worklog_materials(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    worklog_id INTEGER NOT NULL REFERENCES worklogs(id) ON DELETE CASCADE,
    material_code TEXT NOT NULL REFERENCES materials(code), qty REAL NOT NULL);
CREATE TABLE IF NOT EXISTS inspections(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    worklog_id INTEGER NOT NULL REFERENCES worklogs(id) ON DELETE CASCADE,
    equipment_code TEXT NOT NULL, item TEXT NOT NULL,
    result TEXT NOT NULL, value TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS manuals(
    id INTEGER PRIMARY KEY AUTOINCREMENT, equipment_code TEXT,
    title TEXT NOT NULL, doc_type TEXT NOT NULL, filename TEXT NOT NULL UNIQUE,
    version TEXT, uploaded_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stock_applied(
    work_date TEXT PRIMARY KEY, applied_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_wl_date ON worklogs(work_date);
CREATE INDEX IF NOT EXISTS ix_wl_eq ON worklogs(equipment_code);
"""


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def connect(db_path=None):
    con = sqlite3.connect(db_path or DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init_db(db_path=None, seed=True):
    """테이블 생성 + 기준정보(seed CSV) 적재. 여러 번 실행해도 안전."""
    Path(db_path or DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    with connect(db_path) as con:
        con.executescript(SCHEMA)
        # 마이그레이션: 자유글 원문 칸(raw_memo) — 기존 DB에도 안전하게 추가
        cols = {r[1] for r in con.execute("PRAGMA table_info(worklogs)")}
        if "raw_memo" not in cols:
            con.execute("ALTER TABLE worklogs ADD COLUMN raw_memo TEXT")
        # 글에서 설비를 찾지 못한 일지를 받기 위한 자리(설비 미지정)
        con.execute("INSERT OR IGNORE INTO equipment VALUES(?,?,?,?,?)",
                    (UNKNOWN_EQ, "설비 미지정", "미지정", "", "미지정"))
        if seed:
            _load_seed(con)


def _load_seed(con):
    eq = SEED_DIR / "equipment.csv"
    if eq.exists():
        with open(eq, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                con.execute("INSERT OR IGNORE INTO equipment VALUES(?,?,?,?,?)",
                            (r["code"], r["name"], r.get("line"), r.get("location"), r.get("category")))
    mt = SEED_DIR / "materials.csv"
    if mt.exists():
        with open(mt, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                con.execute("INSERT OR IGNORE INTO materials VALUES(?,?,?,?,?,?)",
                            (r["code"], r["name"], r.get("spec"), r.get("unit"),
                             float(r.get("stock") or 0), float(r.get("safety_stock") or 0)))


def rows(con, sql, params=()):
    return [dict(r) for r in con.execute(sql, params).fetchall()]


# ---------- 기준정보 ----------
def list_equipment(con):
    return rows(con, "SELECT * FROM equipment ORDER BY line, code")


def get_equipment(con, code):
    r = con.execute("SELECT * FROM equipment WHERE code=?", (code,)).fetchone()
    return dict(r) if r else None


def list_materials(con):
    return rows(con, "SELECT * FROM materials ORDER BY code")


# ---------- 일지 ----------
def validate_worklog(con, d):
    """입력 검증. 오류 문장 리스트를 돌려준다(빈 리스트면 통과)."""
    err = []
    for k, label in [("work_date", "작업일"), ("shift", "근무조"), ("worker", "작업자"),
                     ("equipment_code", "설비"), ("work_type", "작업유형"), ("title", "작업명")]:
        if not str(d.get(k) or "").strip():
            err.append(f"{label}은(는) 필수입니다.")
    if d.get("shift") and d["shift"] not in SHIFTS:
        err.append("근무조 값이 올바르지 않습니다.")
    if d.get("work_type") and d["work_type"] not in WORK_TYPES:
        err.append("작업유형 값이 올바르지 않습니다.")
    if d.get("status") and d["status"] not in STATUSES:
        err.append("상태 값이 올바르지 않습니다.")
    if d.get("equipment_code") and not get_equipment(con, d["equipment_code"]):
        err.append(f"등록되지 않은 설비코드입니다: {d['equipment_code']}")
    try:
        datetime.strptime(d.get("work_date") or "", "%Y-%m-%d")
    except ValueError:
        err.append("작업일 형식은 YYYY-MM-DD 입니다.")
    mcodes = {m["code"] for m in list_materials(con)}
    for m in d.get("materials", []):
        if m.get("material_code") not in mcodes:
            err.append(f"등록되지 않은 자재코드입니다: {m.get('material_code')}")
        try:
            if float(m.get("qty")) <= 0:
                err.append("자재 수량은 0보다 커야 합니다.")
        except (TypeError, ValueError):
            err.append("자재 수량은 숫자여야 합니다.")
    for i in d.get("inspections", []):
        if not str(i.get("item") or "").strip():
            err.append("점검 항목명이 비어 있습니다.")
        if i.get("result") not in RESULTS:
            err.append("점검 결과는 정상/주의/이상 중 하나입니다.")
    return err


def add_worklog(con, d):
    """d: work_date, shift, worker, equipment_code, work_type, title, content, cause,
    action, duration_min, status, materials=[{material_code, qty}],
    inspections=[{item, result, value, note}]. 검증 실패 시 ValueError."""
    err = validate_worklog(con, d)
    if err:
        raise ValueError("\n".join(err))
    cur = con.execute(
        """INSERT INTO worklogs(work_date, shift, worker, equipment_code, work_type, title,
           content, cause, action, duration_min, status, created_at, raw_memo)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (d["work_date"], d["shift"], d["worker"].strip(), d["equipment_code"], d["work_type"],
         d["title"].strip(), d.get("content"), d.get("cause"), d.get("action"),
         int(d.get("duration_min") or 0), d.get("status") or "완료", d.get("created_at") or now(),
         d.get("raw_memo")))
    wid = cur.lastrowid
    for m in d.get("materials", []):
        con.execute("INSERT INTO worklog_materials(worklog_id, material_code, qty) VALUES(?,?,?)",
                    (wid, m["material_code"], float(m["qty"])))
    for i in d.get("inspections", []):
        con.execute("""INSERT INTO inspections(worklog_id, equipment_code, item, result, value, note)
                       VALUES(?,?,?,?,?,?)""",
                    (wid, d["equipment_code"], i["item"].strip(), i["result"], i.get("value"), i.get("note")))
    con.commit()
    return wid


def _attach(con, logs):
    for w in logs:
        w["materials"] = rows(con, """SELECT wm.material_code, m.name, m.unit, wm.qty
            FROM worklog_materials wm JOIN materials m ON m.code=wm.material_code
            WHERE wm.worklog_id=?""", (w["id"],))
        w["inspections"] = rows(con, "SELECT item, result, value, note FROM inspections WHERE worklog_id=?",
                                (w["id"],))
    return logs


_WL_SELECT = """SELECT w.*, e.name AS equipment_name, e.line FROM worklogs w
                LEFT JOIN equipment e ON e.code=w.equipment_code"""


def get_worklog(con, wid):
    r = rows(con, _WL_SELECT + " WHERE w.id=?", (wid,))
    return _attach(con, r)[0] if r else None


def worklogs_by_date(con, work_date):
    return _attach(con, rows(con, _WL_SELECT + " WHERE w.work_date=? ORDER BY e.line, w.equipment_code, w.id",
                             (work_date,)))


def worklogs_between(con, start, end):
    return _attach(con, rows(con, _WL_SELECT + " WHERE w.work_date BETWEEN ? AND ? ORDER BY w.work_date, w.id",
                             (start, end)))


def equipment_history(con, code, limit=200):
    return _attach(con, rows(con, _WL_SELECT + " WHERE w.equipment_code=? ORDER BY w.work_date DESC, w.id DESC LIMIT ?",
                             (code, limit)))


def material_usage(con, start, end):
    """기간 자재 사용 합계 + 현재고/안전재고."""
    return rows(con, """SELECT m.code, m.name, m.spec, m.unit, m.stock, m.safety_stock,
                        SUM(wm.qty) AS used, COUNT(DISTINCT w.id) AS jobs
                        FROM worklog_materials wm JOIN worklogs w ON w.id=wm.worklog_id
                        JOIN materials m ON m.code=wm.material_code
                        WHERE w.work_date BETWEEN ? AND ? GROUP BY m.code ORDER BY m.code""",
                (start, end))


def apply_stock(con, work_date):
    """해당 날짜 자재 사용량을 재고에서 차감. 사람 승인(/자재반영) 후에만 호출. 중복 반영 방지."""
    if con.execute("SELECT 1 FROM stock_applied WHERE work_date=?", (work_date,)).fetchone():
        raise ValueError(f"{work_date} 자재는 이미 재고에 반영되었습니다.")
    used = material_usage(con, work_date, work_date)
    for u in used:
        con.execute("UPDATE materials SET stock = stock - ? WHERE code=?", (u["used"], u["code"]))
    con.execute("INSERT INTO stock_applied VALUES(?,?)", (work_date, now()))
    con.commit()
    return used


# ---------- 매뉴얼 ----------
def list_manuals(con, q=None, equipment_code=None, doc_type=None):
    sql = """SELECT mn.*, e.name AS equipment_name FROM manuals mn
             LEFT JOIN equipment e ON e.code=mn.equipment_code WHERE 1=1"""
    p = []
    if q:
        sql += " AND (mn.title LIKE ? OR mn.filename LIKE ? OR e.name LIKE ?)"
        p += [f"%{q}%"] * 3
    if equipment_code:
        sql += " AND mn.equipment_code=?"
        p.append(equipment_code)
    if doc_type:
        sql += " AND mn.doc_type=?"
        p.append(doc_type)
    return rows(con, sql + " ORDER BY mn.equipment_code, mn.doc_type, mn.title", p)


def get_manual(con, mid):
    r = con.execute("SELECT * FROM manuals WHERE id=?", (mid,)).fetchone()
    return dict(r) if r else None


def register_manual(con, filename, title, doc_type, equipment_code=None, version=None):
    """manuals/ 안에 이미 있는 파일을 DB에 등록(같은 파일명이면 정보 갱신)."""
    if not (MANUAL_DIR / filename).is_file():
        raise ValueError(f"manuals/ 폴더에 파일이 없습니다: {filename}")
    if doc_type not in DOC_TYPES:
        raise ValueError("문서유형은 매뉴얼/도면/절차서/기타 중 하나입니다.")
    if equipment_code and not get_equipment(con, equipment_code):
        raise ValueError(f"등록되지 않은 설비코드입니다: {equipment_code}")
    con.execute("""INSERT INTO manuals(equipment_code, title, doc_type, filename, version, uploaded_at)
                   VALUES(?,?,?,?,?,?) ON CONFLICT(filename) DO UPDATE SET
                   equipment_code=excluded.equipment_code, title=excluded.title,
                   doc_type=excluded.doc_type, version=excluded.version""",
                (equipment_code or None, title, doc_type, filename, version, now()))
    con.commit()


def unregistered_manual_files(con):
    known = {r["filename"] for r in rows(con, "SELECT filename FROM manuals")}
    return sorted(p.name for p in MANUAL_DIR.iterdir() if p.is_file() and p.name not in known
                  and not p.name.startswith("."))


def reset_demo_data(db_path=None):
    """시연 데이터 전체 초기화: 모든 테이블 내용을 지우고 seed CSV로 기준정보를 다시 적재한다.
    시연·시험 DB 전용(tools/샘플생성.py --reset-all). 실제 운영 DB에는 쓰지 않는다."""
    with connect(db_path) as con:
        con.executescript(SCHEMA)
        for t in ("worklog_materials", "inspections", "worklogs", "stock_applied", "manuals",
                  "materials", "equipment"):
            con.execute(f"DELETE FROM {t}")
        con.execute("DELETE FROM sqlite_sequence")
    init_db(db_path)


if __name__ == "__main__":
    init_db()
    print("DB 준비 완료:", DB_PATH)
