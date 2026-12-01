import os
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo

TEHRAN = ZoneInfo("Asia/Tehran")
AI_BASE_URL = "https://coarena.ai/api/v1"
AI_MODEL = "deepseek-v4-1-flash-1017"


def validate_ai_target(model, base_url):
    if model != AI_MODEL:
        raise ValueError("Only deepseek-v4-1-flash-1017 is permitted; no alternate model is configured")
    if base_url.rstrip("/") != AI_BASE_URL:
        raise ValueError("Only the configured HTTPS Coarena API endpoint is permitted")


@dataclass(frozen=True)
class AISettings:
    api_key: str = field(default="", repr=False)
    model: str = AI_MODEL
    base_url: str = AI_BASE_URL

    @classmethod
    def load(cls):
        model = os.getenv("COARENA_MODEL", "").strip() or AI_MODEL
        base_url = (os.getenv("COARENA_BASE_URL", "").strip() or AI_BASE_URL).rstrip("/")
        validate_ai_target(model, base_url)
        # Do not send an old provider's OPENAI_API_KEY to this new provider.
        return cls(os.getenv("COARENA_API_KEY", "").strip(), model, base_url)


@dataclass(frozen=True)
class Settings:
    token: str = field(repr=False)
    chat_id: int
    data_dir: Path
    api_key: str = field(default="", repr=False)
    model: str = AI_MODEL
    delivery_mode: str = "actions"
    base_url: str = AI_BASE_URL

    @classmethod
    def load(cls):
        token = os.getenv("BOT_TOKEN", "").strip()
        chat = os.getenv("CHAT_ID", "").strip()
        if not token or not chat:
            raise ValueError("Set BOT_TOKEN and CHAT_ID in the environment; see README_SETUP.md")
        if not chat.isdigit():
            raise ValueError("CHAT_ID must be the positive numeric ID of your private Telegram chat")
        mode = os.getenv("DAILY_DELIVERY_MODE", "actions")
        if mode not in {"actions", "server"}:
            raise ValueError("DAILY_DELIVERY_MODE must be actions or server")
        ai = AISettings.load()
        return cls(token=token, chat_id=int(chat), data_dir=Path(os.getenv("DATA_DIR", "data")),
                   api_key=ai.api_key, model=ai.model, delivery_mode=mode, base_url=ai.base_url)
