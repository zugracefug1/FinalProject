# 보수반 작업일지 자동정리 시스템 (FinalProject)

전기 보수반 근무자가 작업 종료 후 작업일지를 입력하면, 설비별·작업내용별로 정리하고
사용 자재 내역과 설비 점검 이력을 자동으로 정리·관리하는 **로컬 프로그램**.
장기 목표: 사내 로컬 서버 + DB 운영, 현장 단말(모바일)에서 **블루투스로** 접속해 일지 입력 및
도면·매뉴얼 다운로드.

## 폴더 구조 (공통 계약 — 바꾸려면 먼저 사용자에게 묻는다)
```
FinalProject/
├─ CLAUDE.md            이 문서
├─ 계획서.md            단계별 계획 (Phase 0~5)
├─ status.html          진행 현황판 (브라우저로 연다)
├─ 실행.bat             웹앱 실행 — PC 전용 (CP949 저장 + chcp 949)
├─ 실행_블루투스.bat    웹앱 실행 — 블루투스로 휴대폰 접속
├─ requirements.txt     .venv 패키지 목록
├─ .venv/               프로젝트 전용 파이썬 (항상 .venv/Scripts/python.exe 사용)
├─ app/
│  ├─ db.py             DB 스키마·연결·공통 함수 (유일한 DB 접근 통로)
│  ├─ netinfo.py        블루투스 PAN 주소 탐지 (블루투스 전용 접속)
│  ├─ ai.py             AI 연동 (오늘: Google Gemini 키 / 나중: 로컬 AI Ollama) — 공급자 교체형
│  ├─ app.py            Flask 웹앱 (일지 입력·조회·설비이력·매뉴얼·AI 설정)
│  ├─ templates/        Jinja2 HTML
│  └─ static/           CSS/JS
├─ data/
│  ├─ worklog.db        SQLite DB (git 제외)
│  └─ seed/             equipment.csv, materials.csv (기준정보)
├─ manuals/             도면·매뉴얼 원본 파일 (다운로드 대상)
├─ tools/               에이전트가 실행하는 파이썬 도구
├─ output/              도구가 만드는 결과물 (일일/주간 정리 md)
├─ docs/                설명 자료
└─ .claude/agents, .claude/skills
```

## DB 스키마 (app/db.py 가 정의)
- equipment(code PK, name, line, location, category)
- materials(code PK, name, spec, unit, stock, safety_stock)
- worklogs(id, work_date YYYY-MM-DD, shift[주간|야간|상주], worker, equipment_code,
  work_type[정기점검|고장수리|예방정비|개선작업|기타], title, content, cause, action,
  duration_min, status[완료|진행중|보류], created_at)
- worklog_materials(id, worklog_id, material_code, qty)
- inspections(id, worklog_id, equipment_code, item, result[정상|주의|이상], value, note)
- manuals(id, equipment_code NULL 허용, title, doc_type[매뉴얼|도면|절차서|기타],
  filename, version, uploaded_at)

## 규칙
1. DB는 **app/db.py 함수로만** 읽고 쓴다. 에이전트가 SQL로 직접 쓰기(INSERT/UPDATE/DELETE) 금지.
2. 일지 원문(worklogs)은 에이전트가 고치지 않는다. 정리 결과는 `output/` 에 새 파일로 만든다.
3. 자재 재고(materials.stock) 차감은 사람이 `/자재반영` 으로 승인한 뒤에만 한다.
4. 도구 결과에 없는 숫자·설비코드·사람 이름을 만들어 내지 않는다.
5. **회사 규칙: 현장 단말 접속은 블루투스만 허용.** 웹앱은 127.0.0.1(PC) 또는 블루투스 PAN 어댑터 주소에만 연다(`실행_블루투스.bat` = `app.py --bluetooth`, app/netinfo.py). 0.0.0.0·유선/무선 LAN 바인딩은 금지.
6. 파이썬은 항상 `.venv/Scripts/python.exe`. bat 파일은 CP949로 저장하고 `chcp 949` 사용.
7. AI 결과는 **제안**이다. 일지 저장·재고 반영은 사람이 확인 후 한다. API 키는 data/ai_config.json 에만 두고 출력·커밋하지 않는다.
8. 산출물 문체는 정중한 문서체. 날짜는 YYYY-MM-DD.

## 에이전트 / 스킬
| 에이전트 | 역할 | 스킬 |
|---|---|---|
| log-organizer | 그날 일지를 설비별·작업유형별로 정리, 누락·이상 지적 | /일지정리 |
| material-checker | 자재 사용 내역 집계, 재고·안전재고 점검 | /자재점검, /자재반영 |
| equipment-historian | 설비별 점검·고장 이력 누적, 반복 고장 탐지 | /설비이력 |
| manual-librarian | manuals/ 파일 등록·설비 연결·누락 점검 | /매뉴얼등록 |
| report-writer | 일일/주간 보고서 작성 (위 결과 종합) | /일일보고, /주간보고 |
| (메인) | 진행 현황 요약 | /현황 |

## 시연·테스트 데이터
- 전기 설비(수변전·배전·구동·제어·전원·조명·접지)로만 구성한다. 기계 설비 내용은 넣지 않는다.
- 재생성: `.venv/Scripts/python.exe tools/샘플생성.py --reset-all` (시연 DB 전용). 정답지는 폴더 밖 `Desktop/FinalProject_정답지`.
