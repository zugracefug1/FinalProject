"""해당 날짜 자재 사용량을 재고에서 차감한다(db.apply_stock). 사람 승인(/자재반영) 후에만 --yes 로 실행.

사용: .venv/Scripts/python.exe tools/자재반영.py YYYY-MM-DD          (미리보기만, 재고 변경 없음)
      .venv/Scripts/python.exe tools/자재반영.py YYYY-MM-DD --yes    (실제 차감)
결과(--yes 성공 시): output/일일/YYYY-MM-DD/자재반영.md
이미 반영된 날짜면 오류 문장을 출력하고 종료코드 1.
"""
import sys

import 공통 as C
from 공통 import db


def main():
    C.setup_io()
    p = C.base_parser("자재 재고 반영 (사람 승인 후 --yes)")
    p.add_argument("date", help="작업일 YYYY-MM-DD")
    p.add_argument("--yes", action="store_true", help="실제로 재고를 차감한다 (사용자 승인 후에만)")
    args = p.parse_args()
    d = C.parse_date(args.date, "작업일").isoformat()

    with C.open_db(args.db) as con:
        done = db.rows(con, "SELECT applied_at FROM stock_applied WHERE work_date=?", (d,))
        if done:
            print(f"{d} 자재는 이미 재고에 반영되었습니다. (반영 시각 {done[0]['applied_at']})")
            sys.exit(1)
        used = db.material_usage(con, d, d)
        if not used:
            print(f"[자재반영] {d} 자재 사용 내역이 없어 반영할 내용이 없습니다. 재고는 바뀌지 않았습니다.")
            return
        print(f"[자재반영] {d} 반영 대상 {len(used)}종")
        for u in used:
            after = u["stock"] - u["used"]
            mark = " ⚠ 음수" if after < 0 else (" ⚠ 안전재고 미만" if after < u["safety_stock"] else "")
            print(f"  - {u['code']} {u['name']}: {C.num(u['stock'])} − {C.num(u['used'])} = {C.num(after)}"
                  f"{u['unit'] or ''} (안전재고 {C.num(u['safety_stock'])}){mark}")
        if not args.yes:
            print("미리보기입니다. 재고는 바뀌지 않았습니다. 사용자 승인 후 --yes 를 붙여 실행하세요.")
            return
        try:
            applied = db.apply_stock(con, d)
        except ValueError as e:
            print(str(e))
            sys.exit(1)
        after = {m["code"]: m for m in db.list_materials(con)}
        at = db.rows(con, "SELECT applied_at FROM stock_applied WHERE work_date=?", (d,))[0]["applied_at"]

    L = C.header(f"자재 재고 반영 기록 — {d}", 작업일=d, 반영시각=at)
    L += C.table(["자재코드", "자재명", "단위", "반영 전", "사용량", "반영 후", "안전재고", "판정"],
                 [[u["code"], u["name"], u["unit"], C.num(u["stock"]), C.num(u["used"]),
                   C.num(after[u["code"]]["stock"]), C.num(u["safety_stock"]),
                   "음수 재고" if after[u["code"]]["stock"] < 0 else
                   ("안전재고 미만" if after[u["code"]]["stock"] < u["safety_stock"] else "정상")] for u in applied])
    path = C.write_md(C.out_root(args) / "일일" / d / "자재반영.md", "\n".join(L))
    low = sum(1 for u in applied if after[u["code"]]["stock"] < u["safety_stock"])
    print(f"[자재반영] {d} 자재 {len(applied)}종 재고 차감 완료 · 안전재고 미만 {low}종 → {C.show(path)}")


if __name__ == "__main__":
    main()
