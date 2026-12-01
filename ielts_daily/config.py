import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

TEHRAN = ZoneInfo("Asia/Tehran")


@dataclass(frozen=True)
class Settings:
    token: str
    chat_id: int
    data_dir: Path
    api_key: str = ""
    model: str = "gpt-4o-mini"
    delivery_mode: str = "actions"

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
        return cls(token, int(chat), Path(os.getenv("DATA_DIR", "data")),
                   os.getenv("OPENAI_API_KEY", "").strip(),
                   os.getenv("OPENAI_MODEL", "gpt-4o-mini"), mode)
