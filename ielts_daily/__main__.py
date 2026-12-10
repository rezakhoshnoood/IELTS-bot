import argparse
import logging
import os
import signal
import threading
import time
from datetime import date, datetime
from pathlib import Path

from .ai import AIError, Tutor
from .bot import Bot
from .charts import make_chart, make_profile
from .config import TEHRAN, AISettings, Settings
from .content import get_lesson, render_lesson
from .credentials import Credentials
from .delivery import send_lesson
from .formatting import render_messages
from .scheduler import tick
from .storage import Store
from .telegram import Telegram, TelegramError

LOG = logging.getLogger(__name__)


def listen(settings, api, store, tutor, remove_webhook=False):
    if remove_webhook:
        api.call("deleteWebhook", {"drop_pending_updates": False})
    if api.call("getWebhookInfo").get("url"):
        raise ValueError("Webhook is active. Stop its service, then use listen --remove-webhook")
    bot = Bot(settings, api, store, tutor)
    bot.configure()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    next_schedule = 0.0
    next_activities = 0.0
    LOG.info("Listener started; daily delivery mode=%s", settings.delivery_mode)
    while not stop.is_set():
        if time.monotonic() >= next_schedule:
            try:
                tick(settings, api, store, bot.tutor)
            except (TelegramError, OSError, ValueError):
                LOG.warning("Scheduled delivery failed; retrying in five minutes (check connectivity/config)")
            next_schedule = time.monotonic() + 300
        if time.monotonic() >= next_activities:
            try:
                bot.admin.tasks.tick(bot.tutor, api, settings.chat_id, bot.clock())
            except (TelegramError, AIError, OSError, ValueError):
                LOG.warning("Activity scheduling failed; inspect the private admin panel")
            next_activities = time.monotonic() + 30
        try:
            updates = api.call("getUpdates", {"offset": store.get("offset", 0), "timeout": 25,
                                               "allowed_updates": ["message", "callback_query"]})
            for update in updates:
                try:
                    bot.handle(update)
                except (TelegramError, OSError, ValueError):
                    # No raw exception logging: request URLs and user content may contain secrets.
                    LOG.warning("Update could not be processed; user can resend their request")
                store.set("offset", update["update_id"] + 1)
        except TelegramError:
            LOG.warning("Polling failed; check token, connectivity or duplicate listeners (409)")
            stop.wait(10)


def main(argv=None):
    parser = argparse.ArgumentParser(description="IELTS daily Telegram tutor")
    sub = parser.add_subparsers(dest="command", required=True)
    preview = sub.add_parser("preview", help="Generate sample/chart/logo offline, without credentials")
    preview.add_argument("--date", type=date.fromisoformat, default=datetime.now(TEHRAN).date())
    preview.add_argument("--output", type=Path, default=Path("artifacts"))
    send = sub.add_parser("send", help="Send today's lesson; resume from successful parts")
    send.add_argument("--force", action="store_true", help="Intentionally replay all parts")
    listener = sub.add_parser("listen", help="Always-on bot; optional built-in scheduler")
    listener.add_argument("--remove-webhook", action="store_true")
    sub.add_parser("configure", help="Set bot commands, descriptions and menu")
    sub.add_parser("check", help="Check bot identity and webhook status without reading updates")
    sub.add_parser("check-ai", help="Test Coarena and the pinned model, without Telegram or chat history")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if args.command == "preview":
        lesson = get_lesson(args.date, args.output / "lessons")
        if lesson["task"] == 1:
            make_chart(lesson["chart"], args.output / "task1_chart.png")
        make_profile(args.output / "bot_profile.png")
        (args.output / f"sample_{args.date}.md").write_text(render_lesson(lesson), encoding="utf-8")
        messages = render_messages(lesson)
        html = ('<!doctype html><html lang="en"><meta charset="utf-8"><title>IELTS Telegram preview</title>'
                '<style>body{font:16px/1.6 system-ui;background:#e6eef3;margin:32px auto;max-width:820px}'
                'section{white-space:pre-wrap;background:white;padding:28px;border-radius:16px;margin:24px}'
                'i{color:#536471}</style>' + ''.join(f'<section>{m}</section>' for m in messages) + '</html>')
        (args.output / f"telegram_{args.date}.html").write_text(html, encoding="utf-8")
        LOG.info("Offline preview created in %s", args.output)
        return
    if args.command == "check-ai":
        ai = AISettings.load()
        Tutor(ai.api_key, ai.model, ai.base_url).check()
        LOG.info("Coarena connection succeeded; provider confirmed model %s", ai.model)
        return
    settings = Settings.load()
    api, store = Telegram(settings.token), Store(settings.data_dir)
    tutor = Credentials(settings, store).tutor()
    if args.command == "listen":
        listen(settings, api, store, tutor, args.remove_webhook)
    elif args.command == "configure":
        Bot(settings, api, store, tutor).configure()
        LOG.info("Commands and menu configured successfully")
    elif args.command == "check":
        identity = api.call("getMe")
        webhook = api.call("getWebhookInfo")
        LOG.info("Bot @%s reachable; webhook active=%s", identity.get("username"), bool(webhook.get("url")))
    elif args.command == "send":
        lesson = get_lesson(datetime.now(TEHRAN).date(), settings.data_dir / "lessons", tutor)
        result = send_lesson(api, settings.chat_id, lesson, settings.data_dir / "charts",
                             None if args.force else store)
        LOG.info("Daily delivery %s Task %s: %s parts sent, %s already checkpointed, %s total",
                 lesson["date"], lesson["task"], result["sent"], result["skipped"], result["total"])
        summary_path = os.getenv("GITHUB_STEP_SUMMARY")
        if summary_path:
            with open(summary_path, "a", encoding="utf-8") as summary:
                summary.write(f"## Daily Telegram delivery\n\n"
                              f"- Lesson date (Tehran): {lesson['date']}\n"
                              f"- Task: {lesson['task']}\n"
                              f"- Parts accepted by Telegram this run: {result['sent']}\n"
                              f"- Parts skipped (previous successful checkpoints): {result['skipped']}\n"
                              f"- Expected total parts: {result['total']}\n"
                              f"- Forced replay: {'yes' if args.force else 'no'}\n\n"
                              "A successful API response is not confirmation the user read the message. "
                              "Checkpoints rely on cache persistence, not Telegram delivery receipts.\n")


if __name__ == "__main__":
    try:
        main()
    except (AIError, TelegramError, ValueError, OSError) as error:
        # Only our sanitized API/config errors are safe to display; OS errors may reveal paths only.
        LOG.error("%s", error)
        raise SystemExit(1) from None
