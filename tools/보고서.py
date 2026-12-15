"""일일/주간 보고서. 일지정리·자재점검·설비이력(반복 고장) 분석을 종합한다. 숫자는 DB에서만.

사용: .venv/Scripts/python.exe tools/보고서.py daily YYYY-MM-DD
      .venv/Scripts/python.exe tools/보고서.py weekly YYYY-MM-DD   (그 날짜가 속한 주 월~일)
      (공통: [--db 경로] [--out 폴더] [--repeat-days 90])
결과: output/일일/YYYY-MM-DD/일일보고.md, output/주간/<월요일>_주간보고.md
"""
from collections import Counter
from datetime import date, timedelta

import 공통 as C
from 공통 import db


def lab(w):
    return C.eq_label(w["equipment_code"], w.get("equipment_name"))


def sec_work(logs):
    L = ["## 2. 주요 작업", ""]
    key = [w for w in logs if w["work_type"] in ("고장수리", "개선작업") or w["status"] != "완료"]
    if key:
        L += ["고장수리·개선작업 및 미완료(진행중·보류) 작업:", ""]
        L += C.table(["작업일", "#", "설비", "근무조", "작업유형", "작업명", "조치", "소요", "상태"],
                     [[w["work_date"], w["id"], lab(w), w["shift"], w["work_type"], w["title"], w["action"],
                       f"{int(w['duration_min'] or 0)}분", w["status"]] for w in key])
    else:
        L.append("고장수리·개선작업·미완료 작업이 없습니다.")
    rest = Counter(w["work_type"] for w in logs if w not in key)
    if rest:
        L += ["", "그 밖의 작업: " + ", ".join(f"{t} {rest[t]}건" for t in db.WORK_TYPES if rest[t])]
    L.append("")
    return L


def sec_fail(logs):
    fails = [w for w in logs if w["work_type"] == "고장수리"]
    L = ["## 3. 고장 현황", "", f"- 고장수리: {len(fails)}건"]
    if fails:
        c = Counter(lab(w) for w in fails)
        L.append("- 설비별: " + ", ".join(f"{k} {v}건" for k, v in c.most_common()))
        L.append("")
        L += C.table(["작업일", "#", "설비", "작업명", "원인", "조치", "상태"],
                     [[w["work_date"], w["id"], lab(w), w["title"], w["cause"], w["action"], w["status"]]
                      for w in fails])
    L.append("")
    return L


def sec_mat(mc):
    L = ["## 4. 자재 사용", ""]
    if mc["items"]:
        L += C.table(["자재", "사용량", "사용 작업 수", "현재고", "차감 후 예상재고", "안전재고", "판정"],
                     [[f"{i['code']} {i['name']}", f"{C.num(i['used'])}{i['unit'] or ''}", i["jobs"],
                       C.num(i["stock"]), C.num(i["expected"]), C.num(i["safety_stock"]),
                       ", ".join(i["flags"]) or "정상"] for i in mc["items"]])
        L += ["", "- 재고 반영: " + ", ".join(
            f"{d} {'반영됨' if d in mc['applied'] else '미반영'}" for d in mc["dates"])]
    else:
        L.append("자재 사용 내역이 없습니다.")
    L.append("")
    return L


def sec_insp(abn):
    L = ["## 5. 점검 이상", ""]
    if abn:
        L += C.table(["작업일", "#", "설비", "점검항목", "결과", "측정값", "비고"],
                     [[w["work_date"], w["id"], lab(w), i["item"], i["result"], i["value"], i["note"]] for w, i in abn])
    else:
        L.append("주의·이상 판정이 없습니다.")
    L.append("")
    return L


def sec_repeat(reps, window):
    L = ["## 6. 반복 고장", "", f"최근 {window} 기간 같은 설비 고장수리 2회 이상 중, 이번 기간에 고장수리가 있었던 설비:", ""]
    if reps:
        L += C.table(["설비", "고장수리 횟수", "작업일", "공통 원인 키워드"],
                     [[C.eq_label(r["code"], r["name"]), r["count"], ", ".join(w["work_date"] for w in r["logs"]),
                       ", ".join(r["keywords"]) or "-"] for r in reps])
    else:
        L.append("해당 없음.")
    L.append("")
    return L


def sec_next(findings, mc, abn, reps):
    L = ["## 7. 다음 확인 사항", ""]
    items = []
    zero = [d for d, kind, _ in findings if kind == "일지 0건"]
    for d, kind, text in findings:
        if kind != "일지 0건":
            items.append(f"[{kind}] {d} {text}")
    if zero:
        items.append(f"[일지 0건] {', '.join(zero)} 일지가 0건입니다. 미입력인지 휴무인지 확인 필요.")
    for d in mc["unapplied"]:
        items.append(f"[자재 미반영] {d} 자재 사용 내역이 재고에 반영되지 않았습니다. `/자재반영 {d}` 승인 여부 확인 필요.")
    for w in mc["warnings"]:
        items.append(f"[재고] {w} 보충 여부 확인 필요.")
    for x in mc["late"]:
        items.append(f"[재고] #{x['id']} ({x['work_date']}) 재고 반영 이후 입력된 자재 사용 일지입니다. 확인 필요.")
    for w, i in abn:
        if i["result"] == "이상":
            items.append(f"[점검 이상] {w['work_date']} {lab(w)} '{i['item']}' 이상 판정 — 후속 조치 확인 필요.")
    for r in reps:
        items.append(f"[반복 고장] {C.eq_label(r['code'], r['name'])} 고장수리 {r['count']}회 — 근본 원인 확인 필요.")
    L += [f"{k}. {t}" for k, t in enumerate(items, 1)] or ["확인할 사항이 없습니다."]
    return L, len(items)


def build(con, start, end, title, meta, repeat_days):
    days = []
    d = start
    while d <= end:
        days.append(C.analyze_day(con, d.isoformat()))
        d += timedelta(days=1)
    logs = [w for a in days for w in a["logs"]]
    abn = [(w, i) for a in days for (w, i) in a["abnormal"]]
    today = date.today().isoformat()  # 아직 오지 않은 날짜의 '일지 0건'은 지적하지 않는다
    findings = [(a["date"], k, t) for a in days for k, t in a["findings"]
                if not (k == "일지 0건" and a["date"] > today)]
    s, e = start.isoformat(), end.isoformat()
    mc = C.material_check(con, s, e)
    rs = (end - timedelta(days=repeat_days - 1)).isoformat()
    fail_eqs = {w["equipment_code"] for w in logs if w["work_type"] == "고장수리"}
    reps = [r for r in C.repeat_failures(con, rs, e) if r["code"] in fail_eqs]

    L = C.header(title, **meta)
    sc = Counter(w["shift"] for w in logs)
    tc = Counter(w["work_type"] for w in logs)
    L += ["## 1. 개요", "",
          f"- 일지: {len(logs)}건, 작업 설비 {len({w['equipment_code'] for w in logs})}대",
          "- 근무조별: " + ", ".join(f"{x} {sc[x]}건" for x in db.SHIFTS),
          "- 작업유형별: " + ", ".join(f"{x} {tc[x]}건" for x in db.WORK_TYPES),
          f"- 총 소요시간: {C.fmt_min(sum(int(w['duration_min'] or 0) for w in logs))}",
          f"- 미완료: 진행중 {sum(w['status'] == '진행중' for w in logs)}건, 보류 {sum(w['status'] == '보류' for w in logs)}건",
          f"- 점검 주의 {sum(i['result'] == '주의' for _, i in abn)}건, 이상 {sum(i['result'] == '이상' for _, i in abn)}건", ""]
    if len(days) > 1:
        L += ["일별 일지 건수:", ""]
        L += C.table(["작업일", "건수", "고장수리", "소요(분)", "지적"],
                     [[a["date"], a["count"], a["type_cnt"]["고장수리"], a["total_min"], len(a["findings"])]
                      for a in days])
        L.append("")
    L += sec_work(logs) + sec_fail(logs) + sec_mat(mc) + sec_insp(abn)
    L += sec_repeat(reps, f"{repeat_days}일({rs} ~ {e})")
    nx, n_next = sec_next(findings, mc, abn, reps)
    L += nx
    stat = {"logs": len(logs), "fails": tc["고장수리"], "abn": len(abn), "reps": len(reps), "next": n_next}
    return "\n".join(L), stat


def main():
    C.setup_io()
    p = C.base_parser("일일/주간 보고서")
    p.add_argument("kind", choices=["daily", "weekly"])
    p.add_argument("date", help="YYYY-MM-DD (weekly는 그 주 월~일)")
    p.add_argument("--repeat-days", type=int, default=90, help="반복 고장 판단 기간(일), 기본 90")
    args = p.parse_args()
    d = C.parse_date(args.date)
    out = C.out_root(args)
    with C.open_db(args.db) as con:
        if args.kind == "daily":
            text, st = build(con, d, d, f"보수반 일일 보고 — {d}", {"작업일": d.isoformat()}, args.repeat_days)
            path = out / "일일" / d.isoformat() / "일일보고.md"
        else:
            mon = C.monday_of(d)
            sun = mon + timedelta(days=6)
            text, st = build(con, mon, sun, f"보수반 주간 보고 — {mon} ~ {sun}",
                             {"기간": f"{mon} (월) ~ {sun} (일)"}, args.repeat_days)
            path = out / "주간" / f"{mon}_주간보고.md"
    C.write_md(path, text)
    label = "일일보고" if args.kind == "daily" else "주간보고"
    print(f"[{label}] 일지 {st['logs']}건 · 고장수리 {st['fails']}건 · 점검 주의·이상 {st['abn']}건 · "
          f"반복 고장 {st['reps']}대 · 확인 사항 {st['next']}건 → {C.show(path)}")


if __name__ == "__main__":
    main()
