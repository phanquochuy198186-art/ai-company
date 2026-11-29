import os
import json
import time
import requests

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"].strip()
MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash-lite").strip()

def ask_gemini(system_prompt: str, user_prompt: str, expect_json: bool = False, retries: int = 2):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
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

    last_err = None
    for attempt in range(retries + 1):
        try:
            res = requests.post(url, headers=headers, json=payload, timeout=90)
            if not res.ok:
                raise RuntimeError(f"HTTP {res.status_code}: {res.text[:250]}")
            text = res.json()["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text) if expect_json else text
        except Exception as e:
            last_err = e
            if attempt < retries:
                time.sleep(3)
    raise RuntimeError(f"Gemini API lỗi sau {retries + 1} lần thử: {last_err}")
