import logging
from datetime import datetime

from .config import TEHRAN
from .content import get_lesson
from .delivery import send_lesson

LOG = logging.getLogger(__name__)


def due(now):
    local = now.astimezone(TEHRAN)
    return local.hour >= 9


def tick(settings, api, store, tutor=None, now=None):
    now = (now or datetime.now(TEHRAN)).astimezone(TEHRAN)
    if settings.delivery_mode != "server" or not due(now):
        return False
    day = now.date().isoformat()
    if store.get("last_daily") == day:
        return False
    lesson = get_lesson(now.date(), settings.data_dir / "lessons", tutor)
    send_lesson(api, settings.chat_id, lesson, settings.data_dir / "charts", store)
    store.set("last_daily", day)
    LOG.info("Daily delivery complete for %s", day)
    return True
