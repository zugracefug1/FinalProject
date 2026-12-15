"""설비별 작업·고장·점검 이력과 반복 고장 탐지. DB는 읽기만 한다.

사용: .venv/Scripts/python.exe tools/설비이력.py 설비코드 [--days 90] [--end YYYY-MM-DD]
      .venv/Scripts/python.exe tools/설비이력.py --all [--days 90] [--end YYYY-MM-DD]
      (공통: [--db 경로] [--out 폴더], --end 기본값은 오늘)
결과: output/설비이력/<설비코드>.md  또는  output/설비이력/전체요약.md
"""
import re
from datetime import date, timedelta

import 공통 as C
from 공통 import db


def render_one(pf):
    eq, code = pf["eq"], pf["code"]
    L = C.header(f"설비 이력 — {C.eq_label(code, eq['name'])}", 기간=f"{pf['start']} ~ {pf['end']}",
                 라인=eq.get("line") or "-", 위치=eq.get("location") or "-", 분류=eq.get("category") or "-")
    fails = pf["fails"]
    L += ["## 1. 요약", ""]
    L += [f"- 작업 횟수: {len(pf['logs'])}건 ("
          + ", ".join(f"{t} {pf['type_cnt'][t]}" for t in db.WORK_TYPES) + ")",
          f"- 총 소요시간: {C.fmt_min(pf['total_min'])}",
          f"- 고장수리: {len(fails)}회, 기간 내 최근 {fails[-1]['work_date'] if fails else '-'}"
          f" (전체 기간 최근 {pf['last_fail_all'] or '-'})",
          f"- 점검 주의·이상: {len(pf['abnormal'])}건",
          f"- 연결 매뉴얼: {len(pf['manuals'])}건", ""]

    L += ["## 2. 반복 고장", ""]
    rp = pf["repeat"]
    if rp:
        L.append(f"⚠ 기간 내 고장수리 {rp['count']}회 — 반복 고장 확인 필요.")
        L.append("- 공통 원인 키워드: " + (", ".join(rp["keywords"]) if rp["keywords"] else "없음(원인 문구가 서로 다름)"))
        L.append("")
    else:
        L += ["기간 내 고장수리 2회 이상 해당 없음.", ""]
    if fails:
        L += C.table(["작업일", "#", "근무조", "작업명", "원인", "조치", "상태"],
                     [[w["work_date"], w["id"], w["shift"], w["title"], w["cause"], w["action"], w["status"]]
                      for w in fails])
        L.append("")

    L += ["## 3. 점검 주의·이상 추이", ""]
    if pf["abnormal"]:
        L += C.table(["작업일", "#", "점검항목", "결과", "측정값", "비고"],
                     [[w["work_date"], w["id"], i["item"], i["result"], i["value"], i["note"]]
                      for w, i in pf["abnormal"]])
    else:
        L.append("주의·이상 판정이 없습니다.")
    L.append("")
    if pf["item_cnt"]:
        L += ["점검 항목별 판정 횟수:", ""]
        L += C.table(["점검항목", "정상", "주의", "이상"],
                     [[k, c["정상"], c["주의"], c["이상"]] for k, c in sorted(pf["item_cnt"].items())])
        L.append("")

    L += ["## 4. 누적 사용 자재", ""]
    if pf["materials"]:
        L += C.table(["자재코드", "자재명", "누적 사용량", "사용 작업 수"],
                     [[m["code"], m["name"], f"{C.num(m['qty'])}{m['unit'] or ''}", m["jobs"]] for m in pf["materials"]])
    else:
        L.append("기간 내 자재 사용이 없습니다.")
    L.append("")

    L += ["## 5. 연결된 매뉴얼·도면", ""]
    if pf["manuals"]:
        L += C.table(["문서유형", "제목", "파일명", "버전"],
                     [[m["doc_type"], m["title"], m["filename"], m["version"]] for m in pf["manuals"]])
    else:
        L.append("연결된 문서가 없습니다. 확인 필요.")
    L.append("")

    L += ["## 6. 작업 목록", ""]
    if pf["logs"]:
        L += C.table(["작업일", "#", "근무조", "작업자", "작업유형", "작업명", "소요", "상태"],
                     [[w["work_date"], w["id"], w["shift"], w["worker"], w["work_type"], w["title"],
                       f"{int(w['duration_min'] or 0)}분", w["status"]] for w in pf["logs"]])
    else:
        L.append("기간 내 작업이 없습니다.")
    return "\n".join(L)


def render_all(eqs, reps, start, end):
    L = C.header("설비 이력 전체 요약", 기간=f"{start} ~ {end}", 설비수=f"{len(eqs)}대")
    L += ["## 1. 반복 고장 (기간 내 같은 설비 고장수리 2회 이상)", ""]
    if reps:
        L += C.table(["설비", "라인", "고장수리 횟수", "작업일", "공통 원인 키워드"],
                     [[C.eq_label(r["code"], r["name"]), r["line"], r["count"],
                       ", ".join(w["work_date"] for w in r["logs"]), ", ".join(r["keywords"]) or "-"] for r in reps])
    else:
        L.append("해당 없음.")
    L.append("")
    L += ["## 2. 설비별 요약", ""]
    L += C.table(["설비코드", "설비명", "라인", "작업 수", "고장수리", "최근 고장일", "점검 주의", "점검 이상",
                  "소요시간(분)", "매뉴얼 수"],
                 [[e["code"], e["name"], e["line"], e["jobs"], e["fails"], e["last_fail"], e["warn"], e["bad"],
                   e["total_min"], e["manuals"]] for e in eqs])
    L.append("")
    idle = [e for e in eqs if not e["jobs"]]
    nom = [e for e in eqs if not e["manuals"] and e["code"] != db.UNKNOWN_EQ]
    L += ["## 3. 참고", "",
          f"- 기간 내 작업 기록이 없는 설비: {len(idle)}대"
          + (" (" + ", ".join(e["code"] for e in idle) + ")" if idle else ""),
          f"- 연결 매뉴얼이 없는 설비: {len(nom)}대" + (" (" + ", ".join(e["code"] for e in nom) + ")" if nom else "")]
    return "\n".join(L)


def main():
    C.setup_io()
    p = C.base_parser("설비 이력·반복 고장")
    p.add_argument("code", nargs="?", help="설비코드")
    p.add_argument("--all", action="store_true", help="전체 설비 요약")
    p.add_argument("--days", type=int, default=90, help="조회 기간(일), 기본 90")
    p.add_argument("--end", help="기준일 YYYY-MM-DD (기본 오늘)")
    args = p.parse_args()
    if bool(args.code) == bool(args.all):
        C.fail("설비코드 하나 또는 --all 중 하나를 지정해 주세요.", 2)
    if args.days < 1:
        C.fail("--days 는 1 이상이어야 합니다.", 2)
    end = C.parse_date(args.end, "기준일") if args.end else date.today()
    start = (end - timedelta(days=args.days - 1)).isoformat()
    end = end.isoformat()
    out = C.out_root(args) / "설비이력"
    with C.open_db(args.db) as con:
        if args.all:
            eqs = C.equipment_summary(con, start, end)
            reps = C.repeat_failures(con, start, end)
            path = C.write_md(out / "전체요약.md", render_all(eqs, reps, start, end))
            print(f"[설비이력] {start}~{end} 설비 {len(eqs)}대 · 작업 {sum(e['jobs'] for e in eqs)}건 · "
                  f"반복 고장 {len(reps)}대 → {C.show(path)}")
            return
        if not db.get_equipment(con, args.code):
            C.fail(f"등록되지 않은 설비코드입니다: {args.code}")
        pf = C.equipment_profile(con, args.code, start, end)
    safe = re.sub(r'[\\/:*?"<>|]', "_", args.code)
    path = C.write_md(out / f"{safe}.md", render_one(pf))
    print(f"[설비이력] {args.code} {start}~{end} 작업 {len(pf['logs'])}건 · 고장수리 {len(pf['fails'])}회 · "
          f"점검 주의·이상 {len(pf['abnormal'])}건 · 반복 고장 {'예' if pf['repeat'] else '아니오'} → {C.show(path)}")


if __name__ == "__main__":
    main()
