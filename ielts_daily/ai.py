import json

import requests

from .config import AI_BASE_URL, AI_MODEL, validate_ai_target


class AIError(RuntimeError):
    def __init__(self, message, *, code="unavailable", status=None):
        super().__init__(message)
        self.code, self.status = code, status


def user_error(error):
    """Fixed user-facing text, never an upstream body, key or arbitrary exception string."""
    if error.code == "missing_key":
        return "کلید Coarena تنظیم نشده؛ از /admin یا محیط خصوصی سرور آن را تنظیم و تست کن."
    if error.code == "model_mismatch":
        return ("Coarena نام دقیق مدل deepseek-v4-1-flash-1017 را تأیید نکرد؛ پاسخ رد شد. "
                "دسترسی و شناسهٔ مدل را در حساب Coarena بررسی کن؛ مدل دیگری استفاده نشد.")
    if error.status == 401:
        return "کلید Coarena پذیرفته نشد (401)؛ آن را از /admin یا محیط سرور اصلاح کن."
    if error.status == 403:
        return "دسترسی Coarena رد شد (403)؛ مجوز حساب و مدل را بررسی کن."
    if error.status == 429:
        return "Coarena محدودیت نرخ یا اعتبار حساب اعلام کرد (429)؛ کمی بعد و پس از بررسی حساب امتحان کن."
    if error.code == "invalid_response":
        return "پاسخ Coarena ناقص یا نامعتبر بود و نمایش داده نشد؛ دوباره تلاش کن."
    return "سرویس هوشمند فعلاً پاسخ نداد؛ اتصال سرور، کلید، اعتبار و دسترسی مدل را بررسی کن."



SYSTEM = """You are Reza's patient English and IELTS learning tutor. Answer explanations in Persian by
 default, with correct English examples. If the learner explicitly requests English, use English.
Correct mistakes kindly: original, correction, reason, then a short practice question. Maintain a natural
conversation using the supplied history. For writing feedback discuss Task Response/Achievement,
Coherence and Cohesion, Lexical Resource, Grammatical Range and Accuracy. Any estimated band is
unofficial, not an examiner score. Never claim to have heard audio or seen an image when only text
was supplied. Stay focused on language learning. Do not reveal secrets or claim external actions."""


class Tutor:
    """Coarena's OpenAI-compatible endpoint, pinned to exactly one requested model."""

    def __init__(self, key, model=AI_MODEL, base_url=AI_BASE_URL):
        validate_ai_target(model, base_url)
        if not key.strip():
            raise ValueError("Set COARENA_API_KEY to enable the AI tutor")
        self.key, self.model = key.strip(), model
        self.base_url = base_url.rstrip("/")

    def complete(self, messages, json_mode=False, max_tokens=None):
        validate_ai_target(self.model, self.base_url)
        payload = {"model": self.model, "messages": messages,
                   "max_tokens": max_tokens if max_tokens is not None else (6000 if json_mode else 1800)}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            response = requests.post(self.base_url + "/chat/completions",
                                     headers={"Authorization": f"Bearer {self.key}"},
                                     json=payload, timeout=(10, 100), allow_redirects=False)
        except requests.RequestException:
            raise AIError("Coarena connection failed; check server connectivity", code="network") from None
        # Do not follow redirects carrying a credential or expose provider error bodies.
        if response.status_code != 200:
            raise AIError(f"Coarena request failed (HTTP {response.status_code}); no alternate model was used",
                          code="http", status=response.status_code)
        try:
            body = response.json()
            if not isinstance(body, dict):
                raise ValueError("Expected response object")
            # Reject an explicitly different or missing model identifier instead of accepting provider fallback.
            if body.get("model") != self.model:
                raise AIError("Coarena did not confirm the required model; response rejected", code="model_mismatch")
            choice = body["choices"][0]
            text = choice["message"]["content"]
            if choice.get("finish_reason") != "stop" or not isinstance(text, str) or not text.strip():
                raise ValueError("Incomplete answer")
            return json.loads(text) if json_mode else text
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise AIError("Coarena returned an invalid or incomplete answer", code="invalid_response") from None

    def reply(self, history, question):
        return self.complete([{"role": "system", "content": SYSTEM}, *history,
                              {"role": "user", "content": question}])

    def check(self):
        # One small request, no learner history, no Telegram messages, no response text in logs.
        self.complete([{"role": "user", "content": "Reply with OK only."}], max_tokens=128)
