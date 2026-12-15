"""시스템 진행 현황 한 화면 요약. DB는 읽기만 한다.

사용: .venv/Scripts/python.exe tools/현황.py [--db 경로] [--out 폴더] [--manuals 폴더(시험용)]
결과: 콘솔 출력 + output/현황.md
"""
from datetime import datetime

import 공통 as C
from 공통 import db


def main():
    C.setup_io()
    p = C.base_parser("진행 현황 요약")
    p.add_argument("--manuals", help="manuals 폴더 경로 (시험용)")
    args = p.parse_args()
    C.set_manual_dir(args.manuals)
    out = C.out_root(args)
    with C.open_db(args.db) as con:
        cnt = {t: db.rows(con, f"SELECT COUNT(*) AS n FROM {t}")[0]["n"]
               for t in ("equipment", "materials", "worklogs", "inspections", "manuals", "stock_applied")}
        rng = db.rows(con, "SELECT MIN(work_date) AS a, MAX(work_date) AS b FROM worklogs")[0]
        last = rng["b"]
        last_n = db.rows(con, "SELECT COUNT(*) AS n FROM worklogs WHERE work_date=?", (last,))[0]["n"] if last else 0
        open_ = db.rows(con, "SELECT status, COUNT(*) AS n FROM worklogs WHERE status IN ('진행중','보류') GROUP BY status")
        pend = C.pending_stock_dates(con)
        late = db.rows(con, """SELECT DISTINCT w.work_date FROM worklogs w
            JOIN stock_applied s ON s.work_date=w.work_date JOIN worklog_materials wm ON wm.worklog_id=w.id
            WHERE w.created_at > s.applied_at ORDER BY w.work_date""")
        low = [m for m in db.list_materials(con) if m["stock"] < m["safety_stock"]]
        unreg = C.unregistered(con)
        mc = C.manual_check(con)
    files = sorted((f for f in out.rglob("*.md") if f.name != "현황.md"), key=lambda f: f.stat().st_mtime,
                   reverse=True)[:8] if out.is_dir() else []
    L = C.header("보수반 작업일지 시스템 현황", DB=C.show(args.db or db.DB_PATH))
    L += ["## DB", "",
          f"- 설비 {cnt['equipment']}대 · 자재 {cnt['materials']}종 · 일지 {cnt['worklogs']}건 · "
          f"점검항목 {cnt['inspections']}건 · 매뉴얼 {cnt['manuals']}건",
          f"- 일지 기간: {rng['a'] or '-'} ~ {rng['b'] or '-'} (최근 일지일 {last or '-'}, {last_n}건)",
          "- 미완료 일지: " + (", ".join(f"{r['status']} {r['n']}건" for r in open_) or "없음"), "",
          "## 확인 필요", "",
          f"- 재고 미반영 날짜: {len(pend)}일" + (" (" + ", ".join(pend) + ")" if pend else ""),
          f"- 재고 반영 후 자재 사용 일지가 추가된 날짜: {len(late)}일"
          + (" (" + ", ".join(r["work_date"] for r in late) + ")" if late else ""),
          f"- 현재고가 안전재고 미만인 자재: {len(low)}종" + (" (" + ", ".join(f"{m['code']} {m['name']}" for m in low) + ")" if low else ""),
          f"- manuals/ 미등록 파일: {len(unreg)}건",
          f"- 파일 없는 매뉴얼 등록: {len(mc['missing'])}건 · 매뉴얼 없는 설비: {len(mc['no_manual'])}대", "",
          "## output 최근 파일", ""]
    L += [f"- {C.show(f)} ({datetime.fromtimestamp(f.stat().st_mtime):%Y-%m-%d %H:%M})" for f in files] or ["- 없음"]
    text = "\n".join(L)
    path = C.write_md(out / "현황.md", text)
    print(text)
    print(f"\n[현황] 일지 {cnt['worklogs']}건 · 최근 {last or '-'} · 재고 미반영 {len(pend)}일 · "
          f"미등록 매뉴얼 {len(unreg)}건 → {C.show(path)}")


if __name__ == "__main__":
    main()
