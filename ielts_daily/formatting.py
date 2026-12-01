"""Telegram HTML rendering. Only trusted tags are introduced; every content field is escaped."""
from html import escape
from html.parser import HTMLParser

MAX_MESSAGE_UNITS = 3900


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def plain_text(html):
    parser = _Text()
    parser.feed(html)
    parser.close()
    return "".join(parser.parts)


def check_message(html):
    if len(plain_text(html).encode("utf-16-le")) // 2 > MAX_MESSAGE_UNITS:
        raise ValueError("Lesson message exceeds Telegram limit; refusing to split question from answer")


def render_messages(lesson):
    e = escape
    task = lesson["task"]
    sample = (f"<b>✍️ IELTS Writing · Task {task}</b>\n{e(lesson['date'])}\n\n"
              f"<b>Question</b>\n{e(lesson['prompt'])}\n\n"
              f"<b>Model answer · {len(lesson['answer'].split())} words</b>\n{e(lesson['answer'])}\n\n"
              "<i>Advanced practice model · not an official band score.</i>")
    sections = "\n\n".join(f"<b>{e(s['title'])}</b>\n{e(s['body'])}" for s in lesson["analysis"])
    vocab = "\n".join(f"• <b>{e(v['phrase'])}</b> — {e(v['meaning'])}" for v in lesson["vocabulary"])
    analysis = (f"<b>🔎 Task {task} · Analysis</b>\n{e(lesson['date'])} · {e(lesson['topic'])}\n\n"
                f"{sections}\n\n<b>Vocabulary · 10 phrases</b>\n{vocab}\n\n"
                f"<i>{e(lesson['source'])}</i>")
    for message in (sample, analysis):
        check_message(message)
    return sample, analysis
