"""AI 연동 모듈 — 오늘은 Google Gemini(시험용), 나중에는 로컬 AI(Ollama)로 교체.

보안 원칙
- API 키는 data/ai_config.json(git 제외)에만 저장하고, 화면에는 가려서 보여 준다.
- 로그·오류 문구에 키를 쓰지 않는다(mask_secret).
- Google 요청은 store=false.
- AI 결과는 '제안'일 뿐이다. DB 저장은 사람이 폼을 확인하고 [저장]을 누를 때만 한다.

공개 함수 (app.py 가 쓰는 것)
- DEFAULT_CONFIG, public_config(), is_ready(), save_config(...), clear_api_key()
- test_connection() -> str / AIError
- parse_worklog(memo, equipment, materials, work_types, shifts) -> dict (일지 폼 채우기 제안)
- summarize_day(work_date, worklogs) -> str (마크다운 요약)
"""
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SETTINGS_PATH = ROOT / "data" / "ai_config.json"

PROVIDERS = {"gemini": "Google Gemini", "ollama": "로컬 AI(Ollama)"}
DEFAULT_LOCAL_URL = "http://127.0.0.1:11434"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
API_REVISION = "2026-05-20"
TIMEOUT = 40
MAX_MEMO = 3000


class AIError(Exception):
    """화면에 그대로 보여 줄 수 있는(키가 가려진) 한국어 오류."""


# ---------------- 설정 (data/ai_config.json) ----------------
DEFAULT_CONFIG = {
    "provider": "gemini",                 # gemini(오늘 시험) | ollama(로컬 AI 도입 후)
    "model": "gemini-3.5-flash-lite",
    "ollama_url": DEFAULT_LOCAL_URL,
    "ollama_model": "qwen3:8b",
}


def _read():
    try:
        return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(d):
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    cfg.update({k: v for k, v in _read().items() if v})
    if cfg["provider"] not in ("gemini", "ollama"):
        cfg["provider"] = "gemini"
    return cfg


def _key():
    return (_read().get("api_key") or os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or "").strip()


def mask(key):
    if not key:
        return ""
    return key[:4] + "•" * 8 + key[-4:] if len(key) > 10 else "•" * len(key)


def mask_secret(text, key=None):
    key = key or _key()
    if key and text:
        text = text.replace(key, mask(key))
    return re.sub(r"AIza[0-9A-Za-z_\-]{20,}", "AIza••••", text or "")


def public_config():
    """화면용 설정(키는 가림)."""
    cfg = load_config()
    cfg.pop("api_key", None)
    key = _key()
    cfg.update(has_key=bool(key), api_key_masked=mask(key), key_from_env=bool(key) and not _read().get("api_key"))
    return cfg


def is_ready():
    cfg = load_config()
    return True if cfg["provider"] == "ollama" else bool(_key())


def save_config(provider="gemini", api_key="", model=None, ollama_url=None, ollama_model=None):
    if provider not in ("gemini", "ollama"):
        raise AIError("AI 제공자 값이 올바르지 않습니다.")
    d = _read()
    d["provider"] = provider
    if model:
        d["model"] = model.strip()
    if ollama_url:
        d["ollama_url"] = ollama_url.strip()
    if ollama_model:
        d["ollama_model"] = ollama_model.strip()
    k = (api_key or "").strip()
    if k:  # 빈칸이면 기존 키 유지
        d["api_key"] = k
    _write(d)


def clear_api_key():
    d = _read()
    d.pop("api_key", None)
    _write(d)


# ---------------- 저수준 호출 ----------------
def _post(url, payload, headers):
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json", **headers}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return 200, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8"))
        except ValueError:
            body = None
        return e.code, body
    except TimeoutError:
        raise AIError(f"응답이 {TIMEOUT}초 안에 오지 않았습니다. 다시 시도해 주세요.") from None
    except urllib.error.URLError:
        raise AIError("AI 서버에 연결하지 못했습니다. 인터넷(또는 로컬 AI 실행 상태)을 확인해 주세요.") from None


def _google_error(status, body):
    if isinstance(body, list) and body:
        body = body[0]
    low = json.dumps(body, ensure_ascii=False).lower() if body else ""
    if status == 401 or (status == 400 and ("api key" in low or "api_key" in low)):
        return "API 키가 올바르지 않습니다. Google AI Studio에서 키를 다시 확인해 주세요. (401)"
    if status == 403:
        return "이 키로는 사용 권한이 없습니다. 키의 프로젝트에서 Gemini API 사용 설정을 확인해 주세요. (403)"
    if status == 404:
        return "모델을 찾을 수 없습니다. AI 설정에서 모델 이름을 확인해 주세요. (404)"
    if status == 429:
        return "사용량 한도에 걸렸습니다. 잠시 후(또는 내일) 다시 시도해 주세요. (429)"
    if status == 400:
        return "요청 형식을 Google이 받아들이지 않았습니다. 모델 이름이나 입력 길이를 확인해 주세요. (400)"
    if status >= 500:
        return f"Google 서버 오류입니다. 잠시 후 다시 시도해 주세요. ({status})"
    return f"Google API 오류가 발생했습니다. ({status})"


def _google(prompt, system, schema=None, max_tokens=2048):
    key = _key()
    if not key:
        raise AIError("Google API 키가 없습니다. [AI 설정]에서 키를 입력해 주세요.")
    s = load_config()
    payload = {"model": s["model"], "input": prompt, "system_instruction": system, "store": False,
               "generation_config": {"max_output_tokens": max_tokens}}
    if schema:
        payload["response_format"] = {"type": "text", "mime_type": "application/json", "schema": schema}
    status, body = _post(GEMINI_URL, payload, {"x-goog-api-key": key, "Api-Revision": API_REVISION})
    if status != 200:
        raise AIError(mask_secret(_google_error(status, body), key))
    if not isinstance(body, dict):
        raise AIError("AI 응답을 읽지 못했습니다.")
    if body.get("status") == "incomplete":
        raise AIError("결과가 길어서 중간에 잘렸습니다. 입력을 줄여 다시 시도해 주세요.")
    texts = [p.get("text", "") for st in body.get("steps") or [] if isinstance(st, dict)
             and st.get("type") == "model_output" for p in st.get("content") or []
             if isinstance(p, dict) and p.get("type") == "text"]
    if not texts and isinstance(body.get("output_text"), str):
        texts = [body["output_text"]]
    text = "".join(texts).strip()
    if not text:
        raise AIError("AI 응답이 비어 있습니다. 다시 시도해 주세요.")
    return text


def _local(prompt, system, schema=None, max_tokens=2048):
    """Ollama /api/chat (로컬 AI 도입 시 사용). 인터넷 불필요."""
    s = load_config()
    payload = {"model": s["ollama_model"], "stream": False, "options": {"num_predict": max_tokens},
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
    if schema:
        payload["format"] = schema
    status, body = _post(s["ollama_url"].rstrip("/") + "/api/chat", payload, {})
    if status != 200 or not isinstance(body, dict):
        raise AIError(f"로컬 AI 호출에 실패했습니다. 모델 '{s['ollama_model']}' 설치 여부를 확인해 주세요. ({status})")
    text = ((body.get("message") or {}).get("content") or "").strip()
    if not text:
        raise AIError("로컬 AI 응답이 비어 있습니다.")
    return text


def ask(prompt, system, schema=None, max_tokens=2048):
    provider = load_config()["provider"]
    return (_local if provider == "ollama" else _google)(prompt, system, schema, max_tokens)


def _json(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(text)
    except ValueError:
        raise AIError("AI 응답을 정해진 형식으로 읽지 못했습니다. 다시 시도해 주세요.") from None


# ---------------- 기능 ----------------
def test_connection():
    s = load_config()
    text = ask("연결 시험입니다. '정상'이라고 한 단어로만 답하세요.", "짧게 답하는 도우미입니다.", max_tokens=64)
    model = s["ollama_model"] if s["provider"] == "ollama" else s["model"]
    return f"연결 성공 ({PROVIDERS[s['provider']]}, 모델 {model}) — {text[:40]}"


MEMO_SYSTEM = """당신은 제철소 전기 보수반 작업일지 정리 도우미입니다.
근무자가 대충 적은 메모를 작업일지 항목으로 나눕니다.
규칙:
- 메모에 없는 사실(수치, 부품, 원인)을 지어내지 않습니다. 모르면 빈 문자열로 둡니다.
- equipment_code 와 material_code 는 반드시 주어진 목록의 코드 중에서만 고릅니다. 확실하지 않으면 빈 문자열.
- work_type 은 정기점검|고장수리|예방정비|개선작업|기타 중 하나, status 는 완료|진행중|보류 중 하나.
- inspection result 는 정상|주의|이상 중 하나.
- 문장은 정중한 보고서체(~함, ~교체)로 짧게 씁니다."""

MEMO_SCHEMA = {
    "type": "object",
    "properties": {
        "equipment_code": {"type": "string"},
        "shift": {"type": "string", "description": "주간|야간|상주, 모르면 빈 문자열"},
        "work_type": {"type": "string"},
        "title": {"type": "string", "description": "작업명 (20자 이내)"},
        "content": {"type": "string"},
        "cause": {"type": "string"},
        "action": {"type": "string"},
        "duration_min": {"type": "integer"},
        "status": {"type": "string"},
        "materials": {"type": "array", "items": {"type": "object", "properties": {
            "material_code": {"type": "string"}, "qty": {"type": "number"}}}},
        "inspections": {"type": "array", "items": {"type": "object", "properties": {
            "item": {"type": "string"}, "result": {"type": "string"},
            "value": {"type": "string"}, "note": {"type": "string"}}}},
        "notes": {"type": "string", "description": "확인이 필요한 점(목록에 없는 설비·자재 등)"},
    },
    "required": ["equipment_code", "work_type", "title", "content", "cause", "action", "status"],
}


def parse_memo(memo, equipment, materials):
    """메모 → 일지 폼 제안. 목록에 없는 코드는 비우고 notes 에 남긴다."""
    memo = (memo or "").strip()
    if not memo:
        raise AIError("정리할 메모를 입력해 주세요.")
    if len(memo) > MAX_MEMO:
        raise AIError(f"메모는 {MAX_MEMO}자 이내로 입력해 주세요.")
    eq_txt = "\n".join(f"{e['code']} | {e['name']} | {e.get('line') or ''}" for e in equipment)
    mt_txt = "\n".join(f"{m['code']} | {m['name']} {m.get('spec') or ''} | {m.get('unit') or ''}" for m in materials)
    prompt = f"<설비목록>\n{eq_txt}\n</설비목록>\n<자재목록>\n{mt_txt}\n</자재목록>\n<메모>\n{memo}\n</메모>"
    d = _json(ask(prompt, MEMO_SYSTEM, MEMO_SCHEMA))
    if not isinstance(d, dict):
        raise AIError("AI 응답 형식이 올바르지 않습니다.")
    notes = [str(d.get("notes") or "").strip()] if d.get("notes") else []
    eq_codes = {e["code"] for e in equipment}
    mt_codes = {m["code"] for m in materials}
    if d.get("equipment_code") and d["equipment_code"] not in eq_codes:
        notes.append(f"AI가 고른 설비코드 '{d['equipment_code']}'는 목록에 없어 비웠습니다.")
        d["equipment_code"] = ""
    if d.get("work_type") not in ("정기점검", "고장수리", "예방정비", "개선작업", "기타"):
        d["work_type"] = ""
    if d.get("shift") not in ("주간", "야간", "상주"):
        d["shift"] = ""
    if d.get("status") not in ("완료", "진행중", "보류"):
        d["status"] = "완료"
    mats = []
    for m in d.get("materials") or []:
        if isinstance(m, dict) and m.get("material_code") in mt_codes:
            try:
                q = float(m.get("qty") or 0)
            except (TypeError, ValueError):
                q = 0
            if q > 0:
                mats.append({"material_code": m["material_code"], "qty": q})
        elif isinstance(m, dict) and m.get("material_code"):
            notes.append(f"자재 '{m['material_code']}'는 목록에 없어 뺐습니다.")
    d["materials"] = mats
    d["inspections"] = [i for i in d.get("inspections") or [] if isinstance(i, dict) and i.get("item")
                        and i.get("result") in ("정상", "주의", "이상")]
    try:
        d["duration_min"] = max(0, int(d.get("duration_min") or 0))
    except (TypeError, ValueError):
        d["duration_min"] = 0
    d["notes"] = " / ".join(n for n in notes if n)
    return d


SUMMARY_SYSTEM = """당신은 제철소 전기 보수반 일일 작업 보고서 작성 도우미입니다.
주어진 작업일지 데이터만 근거로 짧은 보고서를 마크다운으로 씁니다.
- 데이터에 없는 숫자·설비·사람을 만들지 않습니다.
- 구성: ## 한 줄 요약 / ## 주요 작업(설비별) / ## 고장·이상 사항 / ## 자재 사용 / ## 다음 근무조 확인 사항
- 판단이 필요한 내용은 '확인 필요'로 표시합니다. 정중한 보고서체로 씁니다."""


def summarize_day(work_date, worklogs):
    if not worklogs:
        raise AIError(f"{work_date} 일지가 없어 요약할 내용이 없습니다.")
    slim = [{k: w.get(k) for k in ("shift", "worker", "equipment_code", "equipment_name", "work_type",
                                   "title", "content", "cause", "action", "duration_min", "status")}
            | {"materials": [{"name": m["name"], "qty": m["qty"], "unit": m["unit"]} for m in w.get("materials", [])],
               "inspections": w.get("inspections", [])} for w in worklogs]
    prompt = f"작업일: {work_date}\n<작업일지>\n{json.dumps(slim, ensure_ascii=False)}\n</작업일지>"
    return ask(prompt, SUMMARY_SYSTEM, max_tokens=3000)


def parse_worklog(memo, equipment, materials, work_types=None, shifts=None):
    """app.py 호환 이름. 메모 → 일지 폼 제안(dict)."""
    return parse_memo(memo, equipment, materials)


# ---------------- 자유글 → 작업 여러 건 추론 ----------------
FREE_SYSTEM = """당신은 제철소 전기 보수반 작업일지 정리 도우미입니다.
근무자가 그날 한 일을 형식 없이 자유롭게 적은 글을 읽고, 작업 단위로 나누어 항목을 추론합니다.

가장 중요한 규칙: **글에 없는 내용은 없는 것으로 둡니다.**
- 글에 적히지 않은 원인·조치·수치·부품·시간·점검 결과를 추측해서 채우지 않습니다. 해당 칸은 빈 문자열("") 또는 빈 배열([])입니다.
- duration_min 은 글에 시간이 적힌 경우에만 분으로 바꿉니다(예: "1시간 반" → 90). 없으면 0.
- equipment_code 는 주어진 설비목록에서 글의 설비 이름·별칭과 분명히 맞는 것만 고릅니다. 애매하면 "".
- materials 는 글에 사용·교체·보충했다고 적힌 자재만, 자재목록의 코드로 고릅니다. 수량이 없으면 qty 0.
  목록에 없는 자재는 넣지 말고 unlisted_materials 에 글에 적힌 그대로 적습니다.
- inspections 는 점검·측정 내용이 글에 있을 때만 만듭니다. result 는 글의 표현으로 판단(정상/주의/이상), 판단 근거가 없으면 "정상"이 아니라 그 점검을 notes 에 적습니다.
- work_type: 고장 대응→고장수리, 정기/일상 점검→정기점검, 예방 차원 교체·급유→예방정비, 개선→개선작업, 그 밖→기타.
- status: "다음에", "부품 대기", "미완료" 등이 있으면 진행중/보류, 그 외 끝난 작업은 완료.
- title 은 글의 내용을 20자 이내로 요약(새 사실 추가 금지).
- source_text 에는 그 작업의 근거가 된 원문 문장을 그대로 옮깁니다.
- 한 글에 여러 작업이 있으면 jobs 를 여러 개로 나눕니다. 작업이 아닌 잡담은 무시합니다.
- 문장은 정중한 보고서체(~함)로 짧게 씁니다."""

FREE_SCHEMA = {
    "type": "object",
    "properties": {
        "jobs": {"type": "array", "items": {"type": "object", "properties": {
            "source_text": {"type": "string"},
            "equipment_code": {"type": "string"},
            "equipment_mention": {"type": "string", "description": "글에 적힌 설비 표현 그대로"},
            "work_type": {"type": "string"},
            "title": {"type": "string"},
            "content": {"type": "string"},
            "cause": {"type": "string"},
            "action": {"type": "string"},
            "duration_min": {"type": "integer"},
            "status": {"type": "string"},
            "materials": {"type": "array", "items": {"type": "object", "properties": {
                "material_code": {"type": "string"}, "qty": {"type": "number"}}}},
            "unlisted_materials": {"type": "array", "items": {"type": "string"}},
            "inspections": {"type": "array", "items": {"type": "object", "properties": {
                "item": {"type": "string"}, "result": {"type": "string"},
                "value": {"type": "string"}, "note": {"type": "string"}}}},
            "notes": {"type": "string"},
        }, "required": ["source_text", "equipment_code", "work_type", "title", "content",
                        "cause", "action", "duration_min", "status", "materials", "inspections"]}},
    },
    "required": ["jobs"],
}

WORK_TYPE_SET = ("정기점검", "고장수리", "예방정비", "개선작업", "기타")


def _s(v):
    return str(v).strip() if v is not None else ""


def clean_jobs(raw, equipment, materials):
    """AI 결과를 검증·정리. 목록에 없는 코드는 비우고 '확인 필요'는 missing/notes 로 남긴다."""
    eq_codes = {e["code"] for e in equipment}
    mt_codes = {m["code"] for m in materials}
    jobs = []
    for j in (raw.get("jobs") if isinstance(raw, dict) else None) or []:
        if not isinstance(j, dict):
            continue
        notes = [_s(j.get("notes"))] if _s(j.get("notes")) else []
        eq = _s(j.get("equipment_code"))
        if eq and eq not in eq_codes:
            notes.append(f"AI가 고른 설비코드 '{eq}'는 목록에 없어 비웠습니다.")
            eq = ""
        if not eq and _s(j.get("equipment_mention")):
            notes.append(f"글의 설비 표현 '{_s(j['equipment_mention'])}'을(를) 목록에서 찾지 못했습니다.")
        mats, unlisted = [], [_s(u) for u in j.get("unlisted_materials") or [] if _s(u)]
        for m in j.get("materials") or []:
            if not isinstance(m, dict):
                continue
            code = _s(m.get("material_code"))
            try:
                qty = float(m.get("qty") or 0)
            except (TypeError, ValueError):
                qty = 0
            if code in mt_codes:
                mats.append({"material_code": code, "qty": qty if qty > 0 else ""})
            elif code:
                unlisted.append(code)
        insps = [{"item": _s(i.get("item")), "result": _s(i.get("result")),
                  "value": _s(i.get("value")), "note": _s(i.get("note"))}
                 for i in j.get("inspections") or [] if isinstance(i, dict) and _s(i.get("item"))
                 and _s(i.get("result")) in ("정상", "주의", "이상")]
        try:
            dur = max(0, int(j.get("duration_min") or 0))
        except (TypeError, ValueError):
            dur = 0
        wt = _s(j.get("work_type"))
        st = _s(j.get("status"))
        job = {
            "source_text": _s(j.get("source_text")),
            "equipment_code": eq,
            "work_type": wt if wt in WORK_TYPE_SET else "기타",
            "title": _s(j.get("title"))[:40],
            "content": _s(j.get("content")),
            "cause": _s(j.get("cause")),
            "action": _s(j.get("action")),
            "duration_min": dur,
            "status": st if st in ("완료", "진행중", "보류") else "완료",
            "materials": mats,
            "unlisted_materials": unlisted,
            "inspections": insps,
            "notes": " / ".join(notes),
        }
        # 글에 없던 항목(빈칸) 목록 — 화면에 '글에 없음'으로 보여 준다
        labels = {"equipment_code": "설비", "cause": "원인", "action": "조치",
                  "duration_min": "소요시간", "materials": "사용 자재", "inspections": "점검"}
        job["missing"] = [lbl for k, lbl in labels.items() if not job[k]]
        if not job["title"] and not job["content"]:
            continue
        jobs.append(job)
    return jobs


def extract_jobs(text, equipment, materials):
    """자유글 → 작업 목록 제안. 저장은 하지 않는다."""
    text = (text or "").strip()
    if not text:
        raise AIError("오늘 한 일을 적어 주세요.")
    if len(text) > MAX_MEMO:
        raise AIError(f"글은 {MAX_MEMO}자 이내로 적어 주세요. 길면 나눠서 정리해 주세요.")
    eq_txt = "\n".join(f"{e['code']} | {e['name']} | {e.get('line') or ''} | {e.get('location') or ''}"
                       for e in equipment if e["code"] != "ETC-000")
    mt_txt = "\n".join(f"{m['code']} | {m['name']} {m.get('spec') or ''} | {m.get('unit') or ''}" for m in materials)
    prompt = (f"<설비목록>\n{eq_txt}\n</설비목록>\n<자재목록>\n{mt_txt}\n</자재목록>\n"
              f"<근무자가 쓴 글>\n{text}\n</근무자가 쓴 글>")
    jobs = clean_jobs(_json(ask(prompt, FREE_SYSTEM, FREE_SCHEMA, max_tokens=4096)), equipment, materials)
    if not jobs:
        raise AIError("글에서 작업 내용을 찾지 못했습니다. 무슨 설비에 무엇을 했는지 한두 문장 더 적어 주세요.")
    return jobs
