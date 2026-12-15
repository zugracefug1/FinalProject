"""manuals/ 폴더 파일과 DB 매뉴얼 목록을 맞춘다.

사용: .venv/Scripts/python.exe tools/매뉴얼등록.py --scan
        → DB 미등록 파일 목록 + 파일명으로 추정한 설비코드·문서유형 '제안' (등록하지 않음)
          결과: output/매뉴얼/미등록제안.md
      .venv/Scripts/python.exe tools/매뉴얼등록.py --add 파일명 --title 제목 --type 문서유형 [--eq 설비코드] [--ver 버전]
        → db.register_manual 로 등록 (사용자 확인 후에만)
      .venv/Scripts/python.exe tools/매뉴얼등록.py --check
        → DB에 있는데 파일이 없는 항목, 매뉴얼이 하나도 없는 설비  결과: output/매뉴얼/누락점검.md
      (공통: [--db 경로] [--out 폴더] [--manuals 폴더(시험용)])
"""
import sys

import 공통 as C
from 공통 import db


def q(s):
    return '"' + str(s).replace('"', "'") + '"'


def scan(con, args):
    files = C.unregistered(con)
    L = C.header("매뉴얼 미등록 파일 — 등록 제안", 폴더=C.show(db.MANUAL_DIR), 미등록=f"{len(files)}건")
    L += ["> 아래는 파일명으로 추정한 **제안**입니다. 아직 등록되지 않았습니다. 사용자 확인 후 `--add` 로 등록합니다.", ""]
    if not db.MANUAL_DIR.is_dir():
        L.append(f"manuals 폴더가 없습니다: {db.MANUAL_DIR}")
    elif not files:
        L.append("미등록 파일이 없습니다.")
    else:
        sug = [C.suggest_manual(con, f) for f in files]
        L += C.table(["#", "파일명", "제안 제목", "제안 문서유형", "제안 설비코드", "근거", "제안 버전"],
                     [[k, s["filename"], s["title"], s["doc_type"],
                       " / ".join(c for c, _ in s["candidates"]) or "추정 불가(공용 문서일 수 있음)",
                       " / ".join(w for _, w in s["candidates"]) or "-", s["version"]]
                      for k, s in enumerate(sug, 1)])
        L += ["", "설비코드 후보가 여러 개이거나 '추정 불가'인 항목은 사용자가 정해 주세요.", "",
              "### 등록 명령 예시 (확인 후 실행)", "", "```"]
        for s in sug:
            cmd = (f".venv/Scripts/python.exe tools/매뉴얼등록.py --add {q(s['filename'])} --title {q(s['title'])} "
                   f"--type {s['doc_type']}")
            if len(s["candidates"]) == 1:
                cmd += f" --eq {s['candidates'][0][0]}"
            if s["version"]:
                cmd += f" --ver {q(s['version'])}"
            L.append(cmd)
        L.append("```")
    path = C.write_md(C.out_root(args) / "매뉴얼" / "미등록제안.md", "\n".join(L))
    print(f"[매뉴얼등록] 미등록 파일 {len(files)}건 (제안만, 등록 안 함) → {C.show(path)}")


def check(con, args):
    r = C.manual_check(con)
    L = C.header("매뉴얼 누락 점검", 폴더=C.show(db.MANUAL_DIR), DB등록=f"{len(r['manuals'])}건")
    L += ["## 1. DB에 등록돼 있으나 파일이 없는 항목", ""]
    if r["missing"]:
        L += C.table(["id", "설비", "문서유형", "제목", "파일명"],
                     [[m["id"], m["equipment_code"], m["doc_type"], m["title"], m["filename"]] for m in r["missing"]])
    else:
        L.append("없음.")
    L += ["", "## 2. 연결된 매뉴얼·도면이 하나도 없는 설비", ""]
    if r["no_manual"]:
        L += C.table(["설비코드", "설비명", "라인"], [[e["code"], e["name"], e["line"]] for e in r["no_manual"]])
    else:
        L.append("없음.")
    if r["bad_eq"]:
        L += ["", "## 3. 설비 기준정보에 없는 설비코드로 연결된 문서", ""]
        L += C.table(["id", "설비코드", "제목", "파일명"],
                     [[m["id"], m["equipment_code"], m["title"], m["filename"]] for m in r["bad_eq"]])
    L += ["", f"참고: manuals/ 폴더의 DB 미등록 파일 {len(r['unregistered'])}건 (`--scan` 으로 제안 확인)."]
    path = C.write_md(C.out_root(args) / "매뉴얼" / "누락점검.md", "\n".join(L))
    print(f"[매뉴얼등록] 파일 없는 등록 {len(r['missing'])}건 · 매뉴얼 없는 설비 {len(r['no_manual'])}대 · "
          f"미등록 파일 {len(r['unregistered'])}건 → {C.show(path)}")


def add(con, args):
    if not args.title or not args.type:
        C.fail("--add 에는 --title 과 --type 이 필요합니다.", 2)
    try:
        db.register_manual(con, args.add, args.title, args.type, args.eq, args.ver)
    except ValueError as e:
        print(str(e))
        sys.exit(1)
    print(f"[매뉴얼등록] 등록 완료: {args.add} · {args.type} · 설비 {args.eq or '(공용)'} · 버전 {args.ver or '-'}")


def main():
    C.setup_io()
    p = C.base_parser("매뉴얼 파일 등록·점검")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--scan", action="store_true", help="미등록 파일 + 등록 제안")
    g.add_argument("--add", metavar="파일명", help="manuals/ 안의 파일을 DB에 등록")
    g.add_argument("--check", action="store_true", help="파일 누락·매뉴얼 없는 설비 점검")
    p.add_argument("--title")
    p.add_argument("--type", help="매뉴얼|도면|절차서|기타")
    p.add_argument("--eq", help="설비코드 (없으면 공용 문서)")
    p.add_argument("--ver", help="버전")
    p.add_argument("--manuals", help="manuals 폴더 경로 (시험용)")
    args = p.parse_args()
    C.set_manual_dir(args.manuals)
    with C.open_db(args.db) as con:
        if args.scan:
            scan(con, args)
        elif args.check:
            check(con, args)
        else:
            add(con, args)


if __name__ == "__main__":
    main()
