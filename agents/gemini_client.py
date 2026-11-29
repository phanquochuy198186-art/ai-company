import os
import re
import json
import time
import requests

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"].strip()
MANUAL_MODEL = os.environ.get("GEMINI_MODEL", "").strip()
_CANDIDATE_MODELS = None
_ACTIVE_MODEL = None

SKIP_KEYWORDS = (
    "embedding", "tts", "image", "imagen", "audio", "veo",
    "aqa", "robotics", "computer-use", "deep-research", "live", "gemma"
)

def _model_priority(model_id: str):
    low = model_id.lower()
    if low == "gemini-flash-latest":
        return (1, 99, 0, 1)
    is_flash = 1 if "flash" in low else 0
    m = re.search(r"gemini-(\d+)(?:\.(\d+))?", low)
    major = int(m.group(1)) if m else 0
    minor = int(m.group(2)) if (m and m.group(2)) else 0
    not_exp = 0 if "exp" in low else 1
    return (is_flash, major, minor, not_exp)

def _load_candidates():
    global _CANDIDATE_MODELS
    if _CANDIDATE_MODELS is not None:
        return list(_CANDIDATE_MODELS)

    candidates = []
    if MANUAL_MODEL:
        candidates.append(MANUAL_MODEL)

    try:
        res = requests.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            headers={"x-goog-api-key": GEMINI_API_KEY},
            timeout=30
        )
        if res.ok:
            found = []
            for item in res.json().get("models", []):
                methods = item.get("supportedGenerationMethods", [])
                name = item.get("name", "").replace("models/", "")
                low = name.lower()
                if "generateContent" in methods and "gemini" in low:
                    if not any(k in low for k in SKIP_KEYWORDS):
                        found.append(name)
            found.sort(key=_model_priority, reverse=True)
            for m in found:
                if m not in candidates:
                    candidates.append(m)
    except Exception:
        pass

    for fallback in ("gemini-flash-latest", "gemini-2.5-flash", "gemini-2.0-flash"):
        if fallback not in candidates:
            candidates.append(fallback)

    _CANDIDATE_MODELS = candidates
    return list(_CANDIDATE_MODELS)

def ask_gemini(system_prompt: str, user_prompt: str, expect_json: bool = False, retries: int = 1):
    global _ACTIVE_MODEL
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": GEMINI_API_KEY
    }
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"parts": [{"text": user_prompt}]}],
        "generationConfig": {"temperature": 0.4}
    }
    if expect_json:
        payload["generationConfig"]["responseMimeType"] = "application/json"

    candidates = _load_candidates()
    if _ACTIVE_MODEL and _ACTIVE_MODEL in candidates:
        candidates.remove(_ACTIVE_MODEL)
        candidates.insert(0, _ACTIVE_MODEL)

    last_err = None
    for model in candidates[:10]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        for attempt in range(retries + 1):
            try:
                res = requests.post(url, headers=headers, json=payload, timeout=90)
                if res.status_code in (400, 403, 404, 429):
                    last_err = f"{model} -> HTTP {res.status_code}: {res.text[:180]}"
                    break
                if not res.ok:
                    raise RuntimeError(f"{model} -> HTTP {res.status_code}: {res.text[:180]}")

                parts = res.json()["candidates"][0]["content"]["parts"]
                text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
                if not text:
                    text = "".join(p.get("text", "") for p in parts)

                _ACTIVE_MODEL = model
                if expect_json:
                    clean = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
                    return json.loads(clean)
                return text
            except Exception as e:
                last_err = str(e)
                if attempt < retries:
                    time.sleep(2)

    _ACTIVE_MODEL = None
    raise RuntimeError(f"Không có model Gemini nào khả dụng. Lỗi cuối: {last_err}")
