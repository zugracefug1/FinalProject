"""그날 작업일지를 설비별·작업유형별로 정리하고 지적사항(사실만)을 뽑는다. DB는 읽기만 한다.

사용: .venv/Scripts/python.exe tools/일지정리.py YYYY-MM-DD [--db 경로] [--out 폴더]
결과: output/일일/YYYY-MM-DD/일지정리.md
"""
from collections import defaultdict

import 공통 as C
from 공통 import db


def render(a):
    d = a["date"]
    L = C.header(f"작업일지 정리 — {d}", 작업일=d)
    L += ["## 1. 요약", ""]
    L += [f"- 일지 건수: {a['count']}건",
          f"- 작업 설비 수: {len(a['eqs'])}대",
          "- 근무조별: " + ", ".join(f"{s} {a['shift_cnt'][s]}건" for s in db.SHIFTS),
          "- 작업유형별: " + ", ".join(f"{t} {a['type_cnt'][t]}건" for t in db.WORK_TYPES),
          f"- 총 소요시간: {C.fmt_min(a['total_min'])}",
          f"- 점검 주의·이상: {len(a['abnormal'])}건",
          f"- 지적사항: {len(a['findings'])}건", ""]

    L += ["## 2. 설비별 정리", ""]
    if not a["logs"]:
        L += ["해당 날짜 일지가 없습니다.", ""]
    by_line = defaultdict(lambda: defaultdict(list))
    for w in a["logs"]:
        by_line[w.get("line") or "(라인 미지정)"][w["equipment_code"]].append(w)
    for line, eqs in by_line.items():
        L += [f"### {line}", ""]
        for code, ws in eqs.items():
            L += [f"#### {C.eq_label(code, ws[0].get('equipment_name'))} — {len(ws)}건", ""]
            L += C.table(["#", "근무조", "작업자", "작업유형", "작업명", "원인", "조치", "소요", "상태", "사용 자재"],
                         [[w["id"], w["shift"], w["worker"], w["work_type"], w["title"], w["cause"], w["action"],
                           f"{int(w['duration_min'] or 0)}분", w["status"],
                           ", ".join(f"{m['name']} {C.num(m['qty'])}{m['unit'] or ''}" for m in w["materials"])]
                          for w in ws])
            L.append("")

    L += ["## 3. 작업유형별 정리", ""]
    for t in db.WORK_TYPES:
        ws = [w for w in a["logs"] if w["work_type"] == t]
        if not ws:
            continue
        L += [f"### {t} — {len(ws)}건", ""]
        L += C.table(["#", "설비", "근무조", "작업자", "작업명", "상태"],
                     [[w["id"], C.eq_label(w["equipment_code"], w.get("equipment_name")), w["shift"],
                       w["worker"], w["title"], w["status"]] for w in ws])
        L.append("")

    L += ["## 4. 점검 주의·이상", ""]
    if a["abnormal"]:
        L += C.table(["#", "설비", "점검항목", "결과", "측정값", "비고", "작업자"],
                     [[w["id"], C.eq_label(w["equipment_code"], w.get("equipment_name")), i["item"], i["result"],
                       i["value"], i["note"], w["worker"]] for w, i in a["abnormal"]])
    else:
        L.append("주의·이상 판정된 점검 항목이 없습니다.")
    L.append("")

    L += ["## 5. 지적사항 (사실 기준, 판단은 담당자 확인)", ""]
    if a["findings"]:
        for k, (kind, text) in enumerate(a["findings"], 1):
            L.append(f"{k}. [{kind}] {text}")
    else:
        L.append("지적사항이 없습니다.")
    return "\n".join(L)


def main():
    C.setup_io()
    p = C.base_parser("하루 작업일지 정리")
    p.add_argument("date", help="작업일 YYYY-MM-DD")
    args = p.parse_args()
    d = C.parse_date(args.date, "작업일").isoformat()
    with C.open_db(args.db) as con:
        a = C.analyze_day(con, d)
    path = C.write_md(C.out_root(args) / "일일" / d / "일지정리.md", render(a))
    print(f"[일지정리] {d} 일지 {a['count']}건 · 설비 {len(a['eqs'])}대 · 점검 주의·이상 {len(a['abnormal'])}건 · "
          f"지적 {len(a['findings'])}건 → {C.show(path)}")


if __name__ == "__main__":
    main()
