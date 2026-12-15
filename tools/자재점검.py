"""자재 사용 내역 집계와 재고·안전재고 점검. 재고는 바꾸지 않는다(읽기 전용).

사용: .venv/Scripts/python.exe tools/자재점검.py YYYY-MM-DD [--end YYYY-MM-DD] [--db 경로] [--out 폴더]
결과: output/일일/<날짜>/자재점검.md  (기간이면 output/일일/<시작일>/자재점검_<시작일>_<종료일>.md)
"""
import 공통 as C


def render(r):
    s, e = r["start"], r["end"]
    period = s if s == e else f"{s} ~ {e}"
    L = C.header(f"자재 사용·재고 점검 — {period}", 기간=period)
    L += ["> 이 문서는 점검 결과입니다. 재고는 바뀌지 않았습니다. 차감은 `/자재반영 날짜` 승인 후에만 합니다.", ""]

    L += ["## 1. 경고", ""]
    if r["warnings"] or r["late"]:
        for w in r["warnings"]:
            L.append(f"- ⚠ {w}")
        for x in r["late"]:
            L.append(f"- ⚠ #{x['id']} 「{x['title']}」({x['work_date']}) — 재고 반영({x['applied_at']}) 이후 "
                     f"입력된 자재 사용 일지입니다({x['created_at']}). 이 사용량은 재고에 반영되지 않았습니다. 확인 필요.")
    else:
        L.append("안전재고 미만·음수 재고가 예상되는 자재가 없습니다.")
    L.append("")

    L += ["## 2. 자재별 사용량과 예상재고", ""]
    if r["items"]:
        L += ["예상재고 = 현재고 − 아직 재고에 반영되지 않은 날짜의 사용량", ""]
        L += C.table(["자재코드", "자재명", "규격", "단위", "사용량", "사용 작업 수", "현재고", "미반영 사용량",
                      "차감 후 예상재고", "안전재고", "판정"],
                     [[i["code"], i["name"], i["spec"], i["unit"], C.num(i["used"]), i["jobs"], C.num(i["stock"]),
                       C.num(i["pending"]), C.num(i["expected"]), C.num(i["safety_stock"]),
                       ", ".join(i["flags"]) or "정상"] for i in r["items"]])
    else:
        L.append("기간 내 자재 사용 내역이 없습니다.")
    L.append("")

    L += ["## 3. 날짜별 재고 반영 여부", ""]
    if r["dates"]:
        L += C.table(["작업일", "재고 반영"],
                     [[d, f"반영됨 ({r['applied'][d]})" if d in r["applied"] else "미반영"] for d in r["dates"]])
    else:
        L.append("자재 사용이 있는 날짜가 없습니다.")
    L.append("")

    L += ["## 4. 자재 사용 작업 목록", ""]
    if r["jobs"]:
        L += C.table(["자재", "작업일", "#", "설비", "작업명", "수량"],
                     [[f"{j['material_code']} {j['material_name']}", j["work_date"], j["id"],
                       C.eq_label(j["equipment_code"], j["equipment_name"]), j["title"],
                       f"{C.num(j['qty'])}{j['unit'] or ''}"] for j in r["jobs"]])
    else:
        L.append("없음.")
    L.append("")

    if r["already_low"]:
        L += ["## 5. 참고 — 기간 내 사용은 없으나 현재고가 안전재고 미만인 자재", ""]
        L += C.table(["자재코드", "자재명", "현재고", "안전재고"],
                     [[m["code"], m["name"], C.num(m["stock"]), C.num(m["safety_stock"])] for m in r["already_low"]])
    return "\n".join(L)


def main():
    C.setup_io()
    p = C.base_parser("자재 사용·재고 점검 (읽기 전용)")
    p.add_argument("date", help="작업일(시작일) YYYY-MM-DD")
    p.add_argument("--end", help="종료일 YYYY-MM-DD (기간 점검)")
    args = p.parse_args()
    s = C.parse_date(args.date, "작업일")
    e = C.parse_date(args.end, "종료일") if args.end else s
    if e < s:
        C.fail("종료일이 시작일보다 빠릅니다.", 2)
    s, e = s.isoformat(), e.isoformat()
    with C.open_db(args.db) as con:
        r = C.material_check(con, s, e)
    name = "자재점검.md" if s == e else f"자재점검_{s}_{e}.md"
    path = C.write_md(C.out_root(args) / "일일" / s / name, render(r))
    period = s if s == e else f"{s}~{e}"
    print(f"[자재점검] {period} 자재 {len(r['items'])}종 사용 · 경고 {len(r['warnings']) + len(r['late'])}건 · "
          f"미반영 날짜 {len(r['unapplied'])}일 → {C.show(path)}")


if __name__ == "__main__":
    main()
