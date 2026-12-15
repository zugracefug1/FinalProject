"""manuals/ 샘플 문서(전기 설비)를 DB(manuals 테이블)에 초기 등록한다. (교육용 가상 자료)

사용법:
    .venv/Scripts/python.exe tools/매뉴얼_초기등록.py [--db 경로]

- db.init_db 로 테이블·기준정보를 준비한 뒤 db.register_manual 로 등록한다.
- 같은 파일명은 정보만 갱신되므로 여러 번 실행해도 중복되지 않는다.
- CR1-INV-04_도면_제어결선도_v2.svg 는 "미등록 파일" 점검 시연용으로 일부러 등록하지 않는다.
- tools/샘플생성.py --reset-all 이 register_all() 을 불러 쓴다.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
import db  # noqa: E402

try:
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass

# (파일명, 제목, 문서유형, 설비코드(None=공통), 버전)
SAMPLES = [
    ("CR1-TR-01_매뉴얼_주변압기점검.pdf", "냉연1라인 주변압기 점검 매뉴얼", "매뉴얼", "CR1-TR-01", "Rev.2"),
    ("CR1-TR-01_도면_단선결선도.svg", "냉연1라인 주변압기 단선결선도", "도면", "CR1-TR-01", "2"),
    ("CR1-MCC-03_도면_MCC반배치도.svg", "보조기기 MCC반 배치도", "도면", "CR1-MCC-03", "A"),
    ("CR1-MCC-03_절차서_전자접촉기교체.md", "MCC 전자접촉기 점검·교체 절차서", "절차서", "CR1-MCC-03", "1"),
    ("CR1-INV-04_매뉴얼_인버터드라이브정비.pdf", "#1스탠드 압연 인버터 드라이브 정비 매뉴얼", "매뉴얼", "CR1-INV-04", "Rev.C"),
    ("CR1-INV-04_도면_제어결선도.svg", "압연 인버터 제어결선도", "도면", "CR1-INV-04", "1"),
    ("CR2-UPS-02_절차서_UPS배터리점검.md", "제어전원 UPS 배터리 점검 절차서", "절차서", "CR2-UPS-02", "3"),
    ("CR2-PLC-03_도면_제어반배치도.svg", "라인 제어반(PLC) 배치도", "도면", "CR2-PLC-03", "1"),
    ("SUB-GEN-01_매뉴얼_비상발전기운전.pdf", "비상발전기 운전 매뉴얼", "매뉴얼", "SUB-GEN-01", "Rev.1"),
    ("SUB-GND-04_절차서_접지저항측정.txt", "공장 접지저항 측정 절차서", "절차서", "SUB-GND-04", "1"),
    ("COMMON_절차서_정전작업LOTO.md", "정전작업 LOTO 공통 절차서", "절차서", None, "2"),
    ("COMMON_절차서_절연저항측정.md", "절연저항 측정 공통 절차서", "절차서", None, "1"),
    ("COMMON_매뉴얼_열화상점검기준.pdf", "열화상 점검 판정 기준 (공통)", "매뉴얼", None, "Rev.1"),
]
DEMO_UNREGISTERED = "CR1-INV-04_도면_제어결선도_v2.svg"


def register_all(db_path=None):
    """SAMPLES 를 등록하고 (성공 건수, 실패 목록, DB 등록 총계, 미등록 파일 목록)을 돌려준다."""
    db.init_db(db_path)
    ok, fail = 0, []
    with db.connect(db_path) as con:
        for filename, title, doc_type, eq, ver in SAMPLES:
            try:
                db.register_manual(con, filename, title, doc_type, eq, ver)
                ok += 1
            except ValueError as e:
                fail.append(f"{filename}: {e}")
        total = len(db.list_manuals(con))
        unreg = db.unregistered_manual_files(con)
    return ok, fail, total, unreg


def print_result(ok, fail, total, unreg):
    print(f"매뉴얼 등록(신규·갱신): {ok}건 / 대상 {len(SAMPLES)}건")
    for f in fail:
        print("  [실패]", f)
    print(f"DB 등록 매뉴얼 총계: {total}건")
    print(f"미등록 파일(시연용 제외 포함): {len(unreg)}건")
    for u in unreg:
        mark = " (시연용 일부러 제외)" if u == DEMO_UNREGISTERED else ""
        print("  -", u + mark)


def main():
    ap = argparse.ArgumentParser(description="manuals/ 샘플 문서 초기 등록")
    ap.add_argument("--db", help="DB 파일 경로 (기본: data/worklog.db)")
    args = ap.parse_args()
    ok, fail, total, unreg = register_all(args.db)
    print_result(ok, fail, total, unreg)
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
