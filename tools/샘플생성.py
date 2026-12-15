"""시연용 가상 작업일지 생성기 — 냉연공장 전기 보수반 (교육용 가상 자료).

사용법:
    .venv/Scripts/python.exe tools/샘플생성.py [--db 경로] [--start YYYY-MM-DD] [--days 14] [--reset | --reset-all]

- 기본: 2026-12-01 부터 14일, 하루 4~8건. random.seed 고정이라 몇 번을 만들어도 같은 결과.
- 일지는 db.add_worklog 로만 넣는다.
- 이미 일지가 있으면 중복 생성을 막기 위해 멈춘다. 다시 만들려면 --reset 또는 --reset-all.
- --reset: worklogs·worklog_materials·inspections·stock_applied 만 비우고 다시 생성한다
  (시연 데이터 전용 예외. 설비·자재·매뉴얼 기준정보와 자재 재고값은 건드리지 않는다).
- --reset-all: db.reset_demo_data() 로 설비·자재·매뉴얼·일지를 전부 지우고 data/seed/*.csv 를
  다시 적재한 뒤, 매뉴얼 초기등록(tools/매뉴얼_초기등록.py)과 일지 생성까지 한 번에 한다.
  자재 재고도 seed 값으로 돌아간다. 시연·시험 DB 전용.
- 시연 포인트(정답지)는 SCRIPTED 목록에 고정되어 있고, 실행 끝에 실제 DB 기준으로 다시 출력한다.
"""
import argparse
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "tools"))
import db  # noqa: E402

try:
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass

SEED = 20261201
WORKERS = {
    "주간": ["김도현", "이수빈", "박정우"],
    "야간": ["최예린", "정민혁"],
    "상주": ["한지윤", "오세훈"],
}
SHIFT_ORDER = {"주간": 0, "상주": 1, "야간": 2}

# ---------------------------------------------------------------------------
# 1) 시연 포인트 — 의도적으로 넣는 사건 (day = 시작일로부터 며칠째, 0부터)
#    여기에 쓰는 자재(FUSE-160A, FAN-120, MC-40A, BRUSH-CB, IO-DI32)는
#    무작위 일지에서는 쓰지 않아 정답지가 흔들리지 않게 한다.
# ---------------------------------------------------------------------------
SCRIPTED = [
    # --- 반복 고장 ①: CR1-INV-04 OC 트립 3회 (공통 원인 키워드 '냉각팬') ---
    dict(day=1, shift="야간", worker="정민혁", equipment_code="CR1-INV-04", work_type="고장수리",
         title="#1스탠드 인버터 과전류(OC) 트립 복구",
         content="01:15 압연 중 인버터 OC 트립 발생, 라인 정지 25분. 고장이력에 방열판 온도 상승 기록. "
                 "냉각팬 3대 중 #2 팬 회전 저하 확인.",
         cause="냉각팬 회전 저하로 방열판 온도 상승, 과전류 트립 추정",
         action="흡기필터 청소 후 트립 리셋, 재기동. 냉각팬 교체는 자재 확인 후 진행하도록 주간 근무조에 인계.",
         duration_min=90, status="완료", materials=[],
         inspections=[("방열판 온도", "이상", "88 ℃", "트립 직후"),
                      ("냉각팬 회전", "주의", "3대 중 1대 저하", "팬 #2"),
                      ("출력 전류", "정상", "정격 대비 82 %", "재기동 후")]),
    dict(day=5, shift="주간", worker="박정우", equipment_code="CR1-INV-04", work_type="고장수리",
         title="#1스탠드 인버터 OC 트립 재발 — 보호퓨즈 용단",
         content="10:40 OC 트립 재발, 라인 정지 70분. 인버터 입력측 반도체 보호퓨즈 2개 용단 확인. "
                 "냉각팬 #2 정지 상태.",
         cause="냉각팬 회전 저하로 IGBT 과열, 반도체 보호퓨즈 용단",
         action="LOTO 후 반도체 보호퓨즈(160A) 2개 교체, 냉각팬 #2 1대 교체. IGBT 모듈 게이트 저항 측정 정상. "
                "재기동 후 2시간 감시 이상 없음.",
         duration_min=180, status="완료",
         materials=[("FUSE-160A", 2), ("FAN-120", 1)],
         inspections=[("방열판 온도", "주의", "72 ℃", "트립 직후"),
                      ("냉각팬 회전", "이상", "팬 #2 정지", "조치 전"),
                      ("절연저항", "정상", "120 MΩ", "출력 케이블, DC 1000V")]),
    dict(day=10, shift="야간", worker="최예린", equipment_code="CR1-INV-04", work_type="고장수리",
         title="#1스탠드 인버터 OC 트립 3회차",
         content="03:20 OC 트립 3회차 발생, 라인 정지 40분. 냉각팬 #1·#3 회전 저하 확인, 방열판 온도 91 ℃ 기록.",
         cause="냉각팬 2대 베어링 마모, 방열판 과열",
         action="냉각팬 2대 교체, 리셋 후 재기동. 팬 회전 감시 경보 추가와 IGBT 모듈 열화 점검을 "
                "주간 근무조에 요청.",
         duration_min=150, status="진행중",
         materials=[("FAN-120", 2)],
         inspections=[("방열판 온도", "이상", "91 ℃", "트립 직후"),
                      ("냉각팬 회전", "이상", "3대 중 2대 저하", "팬 #1·#3"),
                      ("방열판 온도", "정상", "48 ℃", "팬 교체 1시간 후")]),
    # --- 반복 고장 ②: CR1-MCC-03 전자접촉기 접점 마모 2회 ---
    dict(day=3, shift="주간", worker="이수빈", equipment_code="CR1-MCC-03", work_type="고장수리",
         title="#3 배기팬 기동반 전자접촉기 교체",
         content="#3 배기팬 기동 불량 통보. 버킷 점검 결과 전자접촉기 L2상 접점 마모·용착 흔적, 단자 변색.",
         cause="전자접촉기 주접점 마모(빈번한 기동·정지)",
         action="LOTO 후 전자접촉기 1개 교체, 변색 단자 압착단자 2개로 재처리. 기동 시험 3회 정상.",
         duration_min=100, status="완료",
         materials=[("MC-40A", 1), ("LUG-38", 2)],
         inspections=[("접속부 온도", "이상", "95 ℃", "교체 전 L2상 단자"),
                      ("상전류", "정상", "R 31 / S 32 / T 31 A", "교체 후")]),
    dict(day=9, shift="주간", worker="박정우", equipment_code="CR1-MCC-03", work_type="고장수리",
         title="#5 배기팬 기동반 전자접촉기 접점 마모 재발",
         content="열화상 점검 중 #5 배기팬 기동반 전자접촉기 한 상 온도 상승 확인. 개방 점검 결과 접점 마모.",
         cause="전자접촉기 주접점 마모, 기동 빈도 과다(시간당 20회 이상)",
         action="전자접촉기 1개 교체. 기동 빈도 저감(타이머 설정) 개선 검토를 운전부서에 요청.",
         duration_min=90, status="완료",
         materials=[("MC-40A", 1)],
         inspections=[("접속부 온도", "주의", "68 ℃", "교체 전"),
                      ("상전류 불평형", "정상", "1.2 %", "교체 후")]),
    # --- 반복 고장 ③: CR2-MTR-06 카본브러시 마모 2회 ---
    dict(day=2, shift="상주", worker="한지윤", equipment_code="CR2-MTR-06", work_type="고장수리",
         title="텐션릴 직류전동기 정류 불꽃 증가",
         content="운전 중 정류자 불꽃 증가 확인. 브러시 잔여 길이 마모 한계 근접.",
         cause="카본브러시 마모 및 정류자 표면 오염",
         action="카본브러시 6개 교체, 정류자 표면 청소, 브러시 압력 조정.",
         duration_min=120, status="완료",
         materials=[("BRUSH-CB", 6)],
         inspections=[("정류 불꽃", "주의", "불꽃 등급 2", "조치 전"),
                      ("정류 불꽃", "정상", "불꽃 등급 1", "조치 후"),
                      ("진동", "정상", "1.9 mm/s", "")]),
    dict(day=11, shift="주간", worker="김도현", equipment_code="CR2-MTR-06", work_type="고장수리",
         title="텐션릴 직류전동기 카본브러시 이상 마모 재발",
         content="교체 9일 만에 브러시 잔여 길이 한계 도달. 정류자 표면 줄무늬 확인.",
         cause="카본브러시 이상 마모, 정류자 편마모 추정",
         action="카본브러시 6개 교체. 정류자 연마는 정기수리 때 실시하도록 요청.",
         duration_min=110, status="완료",
         materials=[("BRUSH-CB", 6)],
         inspections=[("정류 불꽃", "주의", "불꽃 등급 2", "조치 전"),
                      ("절연저항", "정상", "35 MΩ", "전기자 회로, DC 500V")]),
    # --- 조치 누락 고장수리 2건 ---
    dict(day=4, shift="야간", worker="최예린", equipment_code="SUB-LTG-03", work_type="고장수리",
         title="조명분전반 LP-2 분기차단기 트립",
         content="22:30 공장동 2구역 조명 일부 소등 통보. LP-2 분기차단기 #7 트립 상태 확인.",
         cause="", action="",  # 시연: 원인·조치가 비어 있는 고장수리
         duration_min=30, status="완료", materials=[], inspections=[]),
    dict(day=9, shift="상주", worker="오세훈", equipment_code="CR2-ACB-01", work_type="고장수리",
         title="저압 배전반 ACB 이상음 발생",
         content="순회 중 ACB-23 인근에서 윙 하는 이상음 청취. 운전 중이라 개방 점검 못 함.",
         cause=None, action=None,  # 시연: 원인·조치가 비어 있는 고장수리
         duration_min=20, status="완료", materials=[],
         inspections=[("소음", "주의", "윙 이상음", "ACB-23 전면")]),
    # --- 절연저항 저하 (이상) → 건조 후 회복 ---
    dict(day=6, shift="주간", worker="이수빈", equipment_code="CR1-MTR-05", work_type="정기점검",
         title="주전동기 절연저항 정기 측정",
         content="압연 정지 시간에 주전동기 고정자 권선 절연저항 측정(DC 1000V 메거). "
                 "1분값 3.2 MΩ 으로 관리기준 5 MΩ 미달.",
         cause="동절기 결로에 의한 권선 흡습 추정",
         action="스페이스히터 회로 MCCB 트립 상태 확인 후 재투입. 건조 후 재측정 예정.",
         duration_min=70, status="완료", materials=[],
         inspections=[("절연저항", "이상", "3.2 MΩ", "고정자, DC 1000V 1분값"),
                      ("성극지수(PI)", "주의", "1.4", "기준 2.0 이상"),
                      ("진동", "정상", "1.7 mm/s", "")]),
    dict(day=7, shift="상주", worker="오세훈", equipment_code="CR1-MTR-05", work_type="예방정비",
         title="주전동기 건조 후 절연저항 재측정",
         content="스페이스히터로 16시간 건조 후 고정자 권선 절연저항 재측정.",
         cause=None, action="재측정 62 MΩ 회복, PI 2.6. 운전부서에 운전 복귀 통보.",
         duration_min=60, status="완료", materials=[],
         inspections=[("절연저항", "정상", "62 MΩ", "DC 1000V 1분값"),
                      ("성극지수(PI)", "정상", "2.6", "")]),
    # --- 퓨즈 용단 / PLC 카드 / 차단기 트립 ---
    dict(day=3, shift="야간", worker="정민혁", equipment_code="CR2-RCT-04", work_type="고장수리",
         title="정류기반 제어전원 퓨즈 용단 교체",
         content="정류기반 제어전원 이상 경보. 제어전원 퓨즈 10A 2개 용단 확인.",
         cause="제어전원 회로 보조릴레이 코일 단락",
         action="불량 보조릴레이 1개와 제어전원 퓨즈 10A 2개 교체 후 정상 투입 확인.",
         duration_min=80, status="완료",
         materials=[("RLY-24V", 1), ("FUSE-10A", 2)],
         inspections=[("제어전원 전압", "정상", "24.0 V", "조치 후")]),
    dict(day=7, shift="주간", worker="김도현", equipment_code="CR2-PLC-03", work_type="고장수리",
         title="라인 제어반 PLC 입력카드 불량 교체",
         content="출측 장력 제어 중 입력 신호 간헐 끊김으로 운전실 경보 반복. "
                 "진단 결과 슬롯4 DI 카드 채널 12~15 불량 표시.",
         cause="PLC 입력카드(DI 32점) 내부 회로 불량",
         action="전원 차단 후 DI 카드 1개 교체, 프로그램 상태 확인 및 I/O 신호 점검 정상.",
         duration_min=120, status="완료",
         materials=[("IO-DI32", 1)],
         inspections=[("전원 전압", "정상", "24.1 V", "DC24V 제어전원"),
                      ("I/O 신호", "정상", "채널 12~15 정상 입력", "교체 후")]),
    dict(day=12, shift="야간", worker="정민혁", equipment_code="CR1-VCB-02", work_type="고장수리",
         title="고압차단반 VCB-12 트립 원인 조사",
         content="02:05 VCB-12(배기팬 피더) 지락 과전류 계전기 동작으로 트립. 배기팬 전동기 단자함 점검.",
         cause="배기팬 전동기 단자함 내 케이블 피복 손상에 의한 지락",
         action="손상 케이블 단말 재처리(수축튜브·절연테이프), 절연저항 회복 확인 후 재투입.",
         duration_min=160, status="완료",
         materials=[("TUBE-HS", 2), ("TAPE-INS", 1)],
         inspections=[("절연저항", "이상", "0.8 MΩ", "조치 전, 케이블 R상"),
                      ("절연저항", "정상", "850 MΩ", "조치 후, DC 1000V")]),
    # --- 보류 / 진행중 ---
    dict(day=8, shift="주간", worker="박정우", equipment_code="CR2-CBL-05", work_type="고장수리",
         title="6.6kV 피더 케이블 단말 과열",
         content="열화상 점검 중 피더 F-21 케이블 단말 S상 접속부 78 ℃ 확인(타상 37 ℃).",
         cause="단말 압착부 접촉저항 증가 추정",
         action="부하 감소 운전 요청, 근무조별 열화상 감시. 단말 재처리는 정전이 필요하여 "
                "12월 정기수리일 반영 요청.",
         duration_min=60, status="보류", materials=[],
         inspections=[("접속부 온도", "이상", "78 ℃", "S상 단말"),
                      ("상간 온도차", "이상", "41 ℃", "기준 10 ℃ 이하"),
                      ("상전류", "정상", "R 182 / S 185 / T 180 A", "")]),
    dict(day=11, shift="상주", worker="한지윤", equipment_code="SUB-GND-04", work_type="정기점검",
         title="공장 접지저항 정기 측정",
         content="접지 측정함 E-1~E-4 접지저항 측정(전위강하법). E-3 측정값 기준 초과.",
         cause="E-3 접지선 접속부 부식",
         action="E-3 접속부 청소·증체결 후 재측정 16.9 Ω 으로 여전히 기준 초과. 보조 접지봉 추가 시공 검토 요청.",
         duration_min=150, status="완료", materials=[],
         inspections=[("접지저항", "정상", "4.2 Ω", "E-1"),
                      ("접지저항", "정상", "5.1 Ω", "E-2"),
                      ("접지저항", "이상", "18.4 Ω", "E-3, 기준 10 Ω 이하"),
                      ("접지저항", "정상", "6.3 Ω", "E-4")]),
    dict(day=12, shift="주간", worker="김도현", equipment_code="SUB-GEN-01", work_type="정기점검",
         title="비상발전기 월간 무부하 시운전",
         content="월간 시운전 중 1차 시동 실패, 2차 시동 성공. 시동 배터리 전압 23.1 V(기준 24.0 V 이상).",
         cause="시동용 배터리 노후(교체 후 4년 경과) 추정",
         action="충전기 출력 정상 확인. 시동 배터리 교체 청구, 교체 전까지 매일 전압 확인.",
         duration_min=60, status="진행중", materials=[],
         inspections=[("시동 배터리 전압", "주의", "23.1 V", "24V계"),
                      ("출력 전압", "정상", "381 V", "무부하"),
                      ("주파수", "정상", "60.0 Hz", "")]),
    dict(day=13, shift="상주", worker="오세훈", equipment_code="CR2-UPS-02", work_type="정기점검",
         title="제어전원 UPS 배터리 전압 점검",
         content="UPS 배터리 32개 개별 전압 측정. #11, #27 배터리 전압 저하.",
         cause="배터리 열화 추정(설치 5년차)",
         action="해당 2개 교체 예정(재고 확인 후). 나머지 30개 정상.",
         duration_min=70, status="진행중", materials=[],
         inspections=[("배터리 전압", "이상", "11.2 V", "#11, 기준 13.2 V 이상"),
                      ("배터리 전압", "이상", "11.4 V", "#27"),
                      ("배터리 전압", "정상", "13.5 V", "나머지 30개 평균"),
                      ("출력 전압", "정상", "220 V", "")]),
]

# 시연 사건 이후에는 무작위 '정상' 일지를 넣지 않는 설비 (정답지와 모순 방지): 설비 → day
NO_FILLER_FROM = {"SUB-GEN-01": 12, "CR2-UPS-02": 13}

# ---------------------------------------------------------------------------
# 2) 일상 작업 템플릿 (무작위로 채우는 일지). 점검 결과는 모두 '정상' 범위.
#    (항목, 최소, 최대, 단위, 소수자리) / 값 없는 항목은 (항목, None, 문구)
# ---------------------------------------------------------------------------
KIND = {
    "CR1-TR-01": "TR", "CR1-VCB-02": "VCB", "CR1-MCC-03": "MCC", "CR1-INV-04": "INV",
    "CR1-MTR-05": "MTR", "CR2-ACB-01": "ACB", "CR2-UPS-02": "UPS", "CR2-PLC-03": "PLC",
    "CR2-RCT-04": "RCT", "CR2-CBL-05": "CBL", "CR2-MTR-06": "DCM", "SUB-GEN-01": "GEN",
    "SUB-RLY-02": "RLY", "SUB-LTG-03": "LTG", "SUB-GND-04": "GND",
}

T = {
    "TR": [
        ("정기점검", "주변압기 순회점검", "유온·권선온도·유면·실리카겔·이음 점검.",
         [("유온", 45, 62, "℃", 0), ("권선온도", 55, 72, "℃", 0), ("유면", None, "MIN~MAX 사이"),
          ("소음", None, "이상음 없음")], [], (30, 50)),
        ("정기점검", "주변압기 부싱단자 열화상 점검", "1·2차 부싱 단자 열화상 촬영, 상간 온도 비교.",
         [("접속부 온도", 30, 46, "℃", 0), ("상간 온도차", 0.5, 2.5, "℃", 1)], [], (30, 40)),
        ("예방정비", "주변압기 절연유 보충", "유면 하한 근접으로 절연유 보충, 실리카겔 상태 확인.",
         [("유면", None, "보충 후 정상")], [("OIL-INS", 10, 20)], (40, 60)),
    ],
    "VCB": [
        ("정기점검", "고압차단반 열화상 점검", "VCB 반 후면 접속부·모선 열화상 점검.",
         [("접속부 온도", 28, 42, "℃", 0), ("상간 온도차", 0.3, 2.0, "℃", 1)], [], (30, 50)),
        ("예방정비", "예비 VCB 조작기구 청소 및 개폐 시험", "예비 VCB 인출 후 조작기구 청소·주유, 수동·전기 개폐 시험.",
         [("절연저항", 2000, 5000, "MΩ", 0), ("개폐 동작", None, "정상")], [], (60, 90)),
    ],
    "MCC": [
        ("정기점검", "MCC반 열화상 점검", "MCC-11 버킷 접속부 열화상 점검.",
         [("접속부 온도", 30, 48, "℃", 0)], [], (30, 50)),
        ("정기점검", "배기팬 전동기 상전류 측정", "배기팬 기동반 상전류 측정, 불평형률 계산.",
         [("상전류 불평형", 0.6, 3.4, "%", 1)], [], (30, 40)),
        ("예방정비", "MCC 버킷 단자 증체결", "분진 청소 후 버킷 단자 증체결, 변색 단자 재처리.",
         [("접속부 온도", 28, 40, "℃", 0)], [("LUG-38", 2, 4), ("TAPE-INS", 1, 1)], (60, 90)),
        ("개선작업", "MCC반 케이블 정리 및 상 표시 보강", "배선 식별 개선을 위해 케이블 정리, 상 표시 튜브 부착.",
         [], [("TUBE-HS", 2, 3), ("CBL-TIE", 1, 1)], (60, 90)),
    ],
    "INV": [
        ("정기점검", "인버터 드라이브 정기점검", "방열판 온도·DC링크 전압·고장이력 점검.",
         [("방열판 온도", 42, 58, "℃", 0), ("DC링크 전압", 1052, 1088, "V", 0),
          ("고장이력", None, "신규 고장 없음")], [], (30, 50)),
        ("예방정비", "인버터반 흡기필터 청소", "흡기필터 분진 청소, 반내 분진 제거.",
         [("방열판 온도", 40, 55, "℃", 0)], [], (40, 60)),
    ],
    "MTR": [
        ("정기점검", "주전동기 정기점검", "베어링 온도·진동·상전류·단자함 상태 점검.",
         [("베어링 온도", 50, 68, "℃", 0), ("진동", 1.0, 2.6, "mm/s", 1), ("상전류 불평형", 0.5, 2.8, "%", 1),
          ("소음", None, "이상음 없음")], [], (40, 60)),
        ("예방정비", "주전동기 단자함 청소 및 증체결", "단자함 분진 청소, 케이블 정리 및 단자 증체결.",
         [("접속부 온도", 30, 45, "℃", 0)], [("CBL-TIE", 1, 1), ("TAPE-INS", 1, 1)], (60, 90)),
    ],
    "ACB": [
        ("정기점검", "저압 배전반 열화상 점검", "ACB 및 분기 MCCB 접속부 열화상 점검.",
         [("접속부 온도", 30, 45, "℃", 0)], [], (30, 50)),
        ("정기점검", "저압 배전반 전압·전류 점검", "모선 전압·부하 전류 확인.",
         [("전압", 436, 446, "V", 0), ("상전류 불평형", 0.8, 3.0, "%", 1)], [], (20, 40)),
    ],
    "UPS": [
        ("정기점검", "UPS 배터리 전압 점검", "배터리 32개 개별 전압·외관 점검.",
         [("배터리 전압", 13.3, 13.7, "V", 1), ("출력 전압", 218, 222, "V", 0)], [], (40, 60)),
        ("정기점검", "UPS 운전상태 점검", "운전 모드·경보 이력·실온 점검.",
         [("출력 전압", 218, 222, "V", 0), ("실온", 21, 26, "℃", 0)], [], (20, 30)),
    ],
    "PLC": [
        ("정기점검", "라인 제어반 점검", "DC24V 전원 전압·반내 온도·환기팬 동작 점검.",
         [("전원 전압", 23.8, 24.3, "V", 1), ("반내 온도", 26, 34, "℃", 0)], [], (30, 40)),
        ("예방정비", "제어반 필터 청소 및 보조릴레이 교체", "환기 필터 청소, 접점 열화 보조릴레이 예방 교체.",
         [("전원 전압", 23.8, 24.3, "V", 1)], [("RLY-24V", 1, 2)], (40, 60)),
    ],
    "RCT": [
        ("정기점검", "정류기반 점검", "출력 전압·방열판 온도·퓨즈 표시 점검.",
         [("출력 전압", 435, 445, "V", 0), ("방열판 온도", 38, 55, "℃", 0)], [], (30, 40)),
        ("예방정비", "정류기반 분기 퓨즈 예방 교체", "변색된 분기 퓨즈 예방 교체.",
         [("접속부 온도", 30, 42, "℃", 0)], [("FUSE-32A", 3, 3)], (40, 60)),
    ],
    "CBL": [
        ("정기점검", "전력케이블 트렌치 구간 점검", "피더 F-21 트렌치 구간 케이블 외피·지지대·배수 상태 점검.",
         [("외피 상태", None, "손상 없음"), ("트렌치 배수", None, "정상")], [], (30, 50)),
        ("개선작업", "케이블 트렌치 덮개 보수 및 케이블 고정", "트렌치 덮개 파손부 보수, 케이블 고정 보강.",
         [], [("CBL-TIE", 1, 2)], (60, 90)),
    ],
    "DCM": [
        ("정기점검", "텐션릴 직류전동기 정류자·브러시 점검", "정류자 표면·브러시 잔여 길이·불꽃 상태 점검.",
         [("정류 불꽃", None, "불꽃 등급 1 이하"), ("진동", 1.0, 2.3, "mm/s", 1)], [], (30, 50)),
        ("예방정비", "직류전동기 브러시 분진 청소", "브러시 홀더·정류자 주변 카본 분진 흡입 청소.",
         [("절연저항", 20, 60, "MΩ", 0)], [], (40, 60)),
    ],
    "GEN": [
        ("정기점검", "비상발전기 주간 무부하 시운전", "무부하 시운전 10분, 전압·주파수·시동 배터리 전압 확인.",
         [("출력 전압", 376, 386, "V", 0), ("주파수", 59.9, 60.1, "Hz", 1), ("시동 배터리 전압", 25.0, 26.2, "V", 1)],
         [], (30, 40)),
    ],
    "RLY": [
        ("정기점검", "보호계전반 표시·경보 점검", "계전기 동작표시·자기진단·경보 램프 점검.",
         [("자기진단", None, "이상 없음"), ("제어전원 전압", 108, 112, "V", 0)], [], (20, 30)),
        ("예방정비", "보호계전기 동작특성 시험", "과전류 계전기(51) 동작시간 특성 시험.",
         [("동작시간 오차", 0.5, 2.5, "%", 1)], [], (60, 90)),
    ],
    "LTG": [
        ("정기점검", "조명분전반 순회점검", "LP-1~LP-4 분기차단기 상태·누전 표시 점검.",
         [("누설전류", 1.0, 8.0, "mA", 1)], [], (20, 30)),
        ("예방정비", "공장 조명 램프 교체", "소등된 직관형 LED 램프 교체.",
         [("점등 상태", None, "전체 점등")], [("LED-40W", 2, 6)], (30, 60)),
        ("예방정비", "고천장 LED 등기구 교체", "코일야드 고천장 등기구 불점등분 교체(고소작업차 사용).",
         [("점등 상태", None, "전체 점등")], [("LED-100W", 1, 2)], (60, 90)),
    ],
}
WEIGHT = {"TR": 2, "VCB": 2, "MCC": 2, "INV": 1, "MTR": 2, "ACB": 2, "UPS": 1, "PLC": 2,
          "RCT": 2, "CBL": 1, "DCM": 1, "GEN": 1, "RLY": 2, "LTG": 2, "GND": 0}


def _val(lo, hi, unit, nd, rnd):
    v = rnd.uniform(lo, hi)
    s = f"{v:.{nd}f}" if nd else f"{round(v)}"
    return f"{s} {unit}"


def make_filler(rnd, work_date, eq_code, shift):
    wt, title, content, ins_spec, mat_spec, dur = rnd.choice(T[KIND[eq_code]])
    inspections, readings = [], []
    for spec in ins_spec:
        if spec[1] is None:
            inspections.append(dict(item=spec[0], result="정상", value=spec[2], note=""))
        else:
            item, lo, hi, unit, nd = spec
            v = _val(lo, hi, unit, nd, rnd)
            inspections.append(dict(item=item, result="정상", value=v, note=""))
            readings.append(f"{item} {v}")
    materials = []
    for code, lo, hi in mat_spec:
        q = lo if lo == hi else rnd.randint(lo, hi)
        materials.append(dict(material_code=code, qty=q))
    if readings:
        content = content + " 측정값: " + ", ".join(readings) + "."
    if wt == "정기점검":
        action = "점검 결과 이상 없음. 기준 범위 내 확인."
    elif wt == "개선작업":
        action = "작업 완료, 운전부서 확인."
    else:
        action = "작업 완료 후 동작 확인 이상 없음."
    return dict(work_date=work_date, shift=shift, worker=rnd.choice(WORKERS[shift]),
                equipment_code=eq_code, work_type=wt, title=title, content=content,
                cause=("작업 환경·식별성 개선 요청" if wt == "개선작업" else None),
                action=action, duration_min=rnd.randrange(dur[0], dur[1] + 1, 10), status="완료",
                materials=materials, inspections=inspections)


def created_at(rnd, work_date, shift):
    d = datetime.strptime(work_date, "%Y-%m-%d")
    if shift == "야간":
        t = d + timedelta(days=1, hours=6, minutes=rnd.randint(20, 55))
    elif shift == "상주":
        t = d + timedelta(hours=17, minutes=rnd.randint(30, 59))
    else:
        t = d + timedelta(hours=17, minutes=rnd.randint(5, 40))
    return t.strftime("%Y-%m-%d %H:%M:%S")


def scripted_to_dict(s, work_date):
    return dict(work_date=work_date, shift=s["shift"], worker=s["worker"],
                equipment_code=s["equipment_code"], work_type=s["work_type"], title=s["title"],
                content=s["content"], cause=s["cause"], action=s["action"],
                duration_min=s["duration_min"], status=s["status"],
                materials=[dict(material_code=c, qty=q) for c, q in s["materials"]],
                inspections=[dict(item=i, result=r, value=v, note=n) for i, r, v, n in s["inspections"]])


def build(start, days):
    rnd = random.Random(SEED)
    pool = [code for code, k in KIND.items() for _ in range(WEIGHT[k]) if k in T]
    out = []
    for i in range(days):
        wd = (start + timedelta(days=i)).isoformat()
        today = [scripted_to_dict(s, wd) for s in SCRIPTED if s["day"] == i]
        target = rnd.randint(4, 8)
        used_eq = {d["equipment_code"] for d in today}
        used_eq |= {eq for eq, d0 in NO_FILLER_FROM.items() if i >= d0}
        while len(today) < target:
            eq = rnd.choice(pool)
            if eq in used_eq:
                continue
            used_eq.add(eq)
            shift = rnd.choices(["주간", "야간", "상주"], weights=[5, 3, 2])[0]
            today.append(make_filler(rnd, wd, eq, shift))
        today.sort(key=lambda d: SHIFT_ORDER[d["shift"]])
        for d in today:
            d["created_at"] = created_at(rnd, wd, d["shift"])
        out.extend(today)
    return out


def reset(db_path):
    with db.connect(db_path) as con:
        n = con.execute("SELECT COUNT(*) FROM worklogs").fetchone()[0]
        applied = con.execute("SELECT COUNT(*) FROM stock_applied").fetchone()[0]
        for t in ("worklog_materials", "inspections", "worklogs", "stock_applied"):
            con.execute(f"DELETE FROM {t}")
        con.execute("DELETE FROM sqlite_sequence WHERE name IN ('worklogs','worklog_materials','inspections')")
        con.commit()
    print(f"[--reset] 기존 일지 {n}건과 관련 자재·점검 기록, 재고반영 기록 {applied}건을 비웠습니다.")
    if applied:
        print("  주의: 이미 /자재반영 으로 차감된 재고(materials.stock)는 되돌리지 않았습니다. "
              "재고까지 seed 값으로 돌리려면 --reset-all 을 쓰십시오.")


def reset_all(db_path):
    """설비·자재·매뉴얼·일지 전부 초기화(db.reset_demo_data) 후 seed 재적재 + 매뉴얼 초기등록."""
    import 매뉴얼_초기등록 as mi  # tools/매뉴얼_초기등록.py
    db.reset_demo_data(db_path)
    print("[--reset-all] 설비·자재·매뉴얼·일지·재고반영 기록을 모두 비우고 data/seed/*.csv 를 다시 적재했습니다.")
    ok, fail, total, unreg = mi.register_all(db_path)
    mi.print_result(ok, fail, total, unreg)
    return not fail


def report(db_path, start, end):
    with db.connect(db_path) as con:
        logs = db.worklogs_between(con, start, end)
        usage = db.material_usage(con, start, end)
        n_eq = len(db.list_equipment(con))
        n_mt = len(db.list_materials(con))
        n_mn = len(db.list_manuals(con))
        unreg = db.unregistered_manual_files(con)
        has_manual = {m["equipment_code"] for m in db.list_manuals(con) if m["equipment_code"]}
        no_manual = [e["code"] for e in db.list_equipment(con)
                     if e["code"] not in has_manual and e["code"] != db.UNKNOWN_EQ]
    print(f"\n=== 생성 결과 ({start} ~ {end}) ===")
    print(f"설비 {n_eq}개(ETC-000 설비 미지정 포함), 자재 {n_mt}종, 매뉴얼 등록 {n_mn}건(미등록 파일 {len(unreg)}건)")
    print(f"일지 {len(logs)}건, 자재 사용 {sum(len(w['materials']) for w in logs)}행, "
          f"점검 항목 {sum(len(w['inspections']) for w in logs)}행")
    per_day = {}
    for w in logs:
        per_day[w["work_date"]] = per_day.get(w["work_date"], 0) + 1
    print("일자별:", ", ".join(f"{d[5:]}:{n}" for d, n in per_day.items()))

    print("\n--- 시연 포인트 (정답지) ---")
    fails = {}
    for w in logs:
        if w["work_type"] == "고장수리":
            fails.setdefault(w["equipment_code"], []).append(w["work_date"])
    print("[반복 고장] 고장수리 2회 이상 설비")
    for eq, ds in fails.items():
        if len(ds) >= 2:
            print(f"  {eq}: {len(ds)}회 ({', '.join(ds)})")
    print("[조치 누락] 고장수리인데 조치(action)가 비어 있음")
    for w in logs:
        if w["work_type"] == "고장수리" and not (w["action"] or "").strip():
            print(f"  {w['work_date']} {w['shift']} {w['equipment_code']} #{w['id']} {w['title']}")
    print("[미완료] 진행중/보류")
    for w in logs:
        if w["status"] != "완료":
            print(f"  {w['work_date']} {w['equipment_code']} #{w['id']} [{w['status']}] {w['title']}")
    print("[점검 이상/주의]")
    for w in logs:
        for i in w["inspections"]:
            if i["result"] != "정상":
                print(f"  {w['work_date']} {w['equipment_code']} {i['item']} [{i['result']}] {i['value']}"
                      + (f" ({i['note']})" if i["note"] else ""))
    print("[안전재고 미달 예상] 현재고 - 기간 사용량 < 안전재고")
    for u in usage:
        remain = u["stock"] - u["used"]
        if remain < u["safety_stock"]:
            print(f"  {u['code']} {u['name']}: 현재고 {u['stock']:g} - 사용 {u['used']:g} = {remain:g} "
                  f"< 안전재고 {u['safety_stock']:g} {u['unit']}")
    print(f"[매뉴얼 없는 설비] {len(no_manual)}개: {', '.join(no_manual)}")
    if unreg:
        print(f"[미등록 매뉴얼 파일] {', '.join(unreg)}")


def main():
    ap = argparse.ArgumentParser(description="시연용 가상 작업일지 생성 (전기 보수반)")
    ap.add_argument("--db", help="DB 파일 경로 (기본: data/worklog.db)")
    ap.add_argument("--start", default="2026-12-01", help="시작일 YYYY-MM-DD (기본 2026-12-01)")
    ap.add_argument("--days", type=int, default=14, help="생성 일수 (기본 14)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--reset", action="store_true", help="기존 일지·자재사용·점검·재고반영 기록을 비우고 다시 생성")
    g.add_argument("--reset-all", action="store_true",
                   help="설비·자재·매뉴얼까지 전부 지우고 seed 재적재 + 매뉴얼 초기등록 + 일지 생성 (시연 DB 전용)")
    args = ap.parse_args()

    try:
        start = date.fromisoformat(args.start)
    except ValueError:
        print("시작일 형식은 YYYY-MM-DD 입니다.")
        return 2
    if args.days < 1:
        print("--days 는 1 이상이어야 합니다.")
        return 2

    if args.reset_all:
        if not reset_all(args.db):
            print("매뉴얼 초기등록 중 실패가 있어 멈춥니다. manuals/ 폴더를 확인하십시오.")
            return 1
    db.init_db(args.db)
    with db.connect(args.db) as con:
        n_eq = len(db.list_equipment(con))
        n_mt = len(db.list_materials(con))
        existing = con.execute("SELECT COUNT(*) FROM worklogs").fetchone()[0]
    if n_eq <= 1 or n_mt == 0:
        print("설비·자재 기준정보가 비어 있습니다. data/seed/*.csv 를 확인하십시오.")
        return 1
    if existing and not args.reset:
        print(f"이미 작업일지 {existing}건이 있어 중복 생성을 막기 위해 멈춥니다.")
        print("일지만 다시 만들려면 --reset, 기준정보·매뉴얼까지 처음부터 만들려면 --reset-all 을 붙이십시오.")
        print("  예) .venv\\Scripts\\python.exe tools\\샘플생성.py --reset-all")
        return 1
    if args.reset:
        reset(args.db)

    logs = build(start, args.days)
    with db.connect(args.db) as con:
        for d in logs:
            db.add_worklog(con, d)
    end = (start + timedelta(days=args.days - 1)).isoformat()
    print(f"가상 작업일지 {len(logs)}건 생성 완료 (설비 {n_eq}개, 자재 {n_mt}종 기준).")
    skipped = [s for s in SCRIPTED if s["day"] >= args.days]
    if skipped:
        print(f"  참고: --days {args.days} 로 시연 사건 {len(skipped)}건은 기간 밖이라 넣지 않았습니다.")
    report(args.db, start.isoformat(), end)
    return 0


if __name__ == "__main__":
    sys.exit(main())
