"""Owner-defined text activities. Persistent drafts and fail-closed scheduled delivery."""
import json
import re
import sqlite3
import unicodedata
import uuid
from datetime import date, datetime, timedelta
from html import escape

from .ai import AIError
from .config import TEHRAN
from .formatting import check_message
from .telegram import TelegramError

DAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')


def schedule_value(text):
    """Deliberately small, predictable grammar; never execute user-supplied cron/code."""
    bits = text.lower().split()
    if len(bits) != 2 or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', bits[0]):
        raise ValueError('زمان معتبر: 09:00 daily یا 18:30 mon,wed,fri (به وقت تهران)')
    days = list(DAYS) if bits[1] == 'daily' else bits[1].split(',')
    if not days or any(day not in DAYS for day in days) or len(set(days)) != len(days):
        raise ValueError('روزها: mon,tue,wed,thu,fri,sat,sun یا daily')
    return bits[0] + ' ' + ('daily' if len(days) == 7 else ','.join(d for d in DAYS if d in days))


def validate_field(field, value):
    if field == 'schedule':
        return schedule_value(value)
    if field == 'count':
        if str(value) not in {'1', '2', '3', '4', '5'}:
            raise ValueError('تعداد پیام باید از 1 تا 5 باشد.')
        return int(value)
    limits = {'name': (1, 60), 'prompt': (20, 3500)}
    if field not in limits:
        raise ValueError('فیلد نامعتبر')
    value = value.strip()
    low, high = limits[field]
    if not low <= len(value) <= high or '\x00' in value:
        raise ValueError(f'طول متن باید بین {low} و {high} کاراکتر باشد.')
    return value


def normalized(text):
    return ' '.join(re.sub(r'[^\w]+', ' ', unicodedata.normalize('NFKC', text).casefold()).split())


def render_draft(raw, task, day, recent):
    if not isinstance(raw, dict) or not isinstance(raw.get('topic'), str):
        raise ValueError('پاسخ مدل باید موضوع داشته باشد.')
    topic = raw['topic'].strip()
    if not 3 <= len(topic) <= 160 or not normalized(topic):
        raise ValueError('موضوع نامعتبر است.')
    if any(normalized(topic) == normalized(t) for t in recent):
        raise ValueError('موضوع تکراری رد شد؛ پرامپت را دقیق‌تر کن.')
    messages = raw.get('messages')
    if not isinstance(messages, list) or len(messages) != task['count']:
        raise ValueError('تعداد پیام تولیدی با تنظیم تسک برابر نیست.')
    rendered = []
    for message in messages:
        if not isinstance(message, dict):
            raise ValueError('ساختار پیام نامعتبر است.')
        title, sections = message.get('title'), message.get('sections')
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 160:
            raise ValueError('عنوان پیام نامعتبر است.')
        if not isinstance(sections, list) or not 1 <= len(sections) <= 8:
            raise ValueError('بخش‌های پیام نامعتبر است.')
        html = f'<b>{escape(title)}</b>\n{day}'
        for section in sections:
            if not isinstance(section, dict):
                raise ValueError('ساختار بخش نامعتبر است.')
            heading, text = section.get('heading'), section.get('text')
            if (not isinstance(heading, str) or not 1 <= len(heading.strip()) <= 160 or
                    not isinstance(text, str) or not 1 <= len(text.strip()) <= 10000):
                raise ValueError('متن بخش نامعتبر است.')
            html += f'\n\n<b>{escape(heading)}</b>\n{escape(text)}'
        check_message(html)
        rendered.append(html)
    return topic, rendered


class Tasks:
    def __init__(self, store):
        self.db = store.db
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS activities (
            id INTEGER PRIMARY KEY AUTOINCREMENT, spec TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 0, revision INTEGER NOT NULL DEFAULT 1,
            created TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS activity_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL, run_key TEXT NOT NULL,
            revision INTEGER NOT NULL, created TEXT NOT NULL, status TEXT NOT NULL,
            topic TEXT, messages TEXT, receipts TEXT NOT NULL DEFAULT '[]',
            UNIQUE(task_id, run_key));
        ''')
        self.db.commit()

    def prune(self, now):
        # Retain topics/receipts for 90 days, but complete generated text only 24 hours.
        with self.db:
            self.db.execute('DELETE FROM activity_runs WHERE created < ?',
                            ((now - timedelta(days=90)).isoformat(),))
            self.db.execute('UPDATE activity_runs SET messages=NULL WHERE created < ?',
                            ((now - timedelta(days=1)).isoformat(),))

    def all(self):
        return [self._task(row) for row in self.db.execute('SELECT * FROM activities ORDER BY id')]

    @staticmethod
    def _task(row):
        return dict(json.loads(row[1]), id=row[0], enabled=bool(row[2]), revision=row[3], created=row[4])

    def get(self, task_id):
        row = self.db.execute('SELECT * FROM activities WHERE id=?', (task_id,)).fetchone()
        if not row:
            raise ValueError('این تسک حذف شده یا وجود ندارد. /admin')
        return self._task(row)

    def create(self, spec, now):
        now = now.astimezone(TEHRAN)
        spec = {field: validate_field(field, spec[field]) for field in ('name', 'prompt', 'schedule', 'count')}
        if len(self.all()) >= 30:
            raise ValueError('حداکثر ۳۰ تسک؛ ابتدا یکی را حذف کن.')
        with self.db:
            cur = self.db.execute('INSERT INTO activities(spec,created) VALUES (?,?)',
                                  (json.dumps(spec), now.isoformat()))
        return cur.lastrowid

    def edit(self, task_id, field, value):
        task = self.get(task_id)
        if field == 'enabled':
            with self.db:
                self.db.execute('UPDATE activities SET enabled=?, revision=revision+1 WHERE id=?',
                                (int(bool(value)), task_id))
            return
        spec = {k: task[k] for k in ('name', 'prompt', 'schedule', 'count')}
        spec[field] = validate_field(field, value)
        with self.db:
            self.db.execute('UPDATE activities SET spec=?, revision=revision+1 WHERE id=?',
                            (json.dumps(spec), task_id))

    def delete(self, task_id):
        with self.db:
            self.db.execute('DELETE FROM activities WHERE id=?', (task_id,))

    def recent(self, task_id):
        return [r[0] for r in self.db.execute(
            "SELECT topic FROM activity_runs WHERE task_id=? AND status='sent' ORDER BY id DESC LIMIT 90",
            (task_id,))]

    def last_summary(self, task_id):
        row = self.db.execute('SELECT status,created,receipts FROM activity_runs '
                              'WHERE task_id=? ORDER BY id DESC LIMIT 1', (task_id,)).fetchone()
        if not row:
            return 'none'
        return f'{row[0]} · {row[1]}\nرسیدهای ثبت‌شده: {len(json.loads(row[2]))}'

    def latest(self, task_id):
        row = self.db.execute('SELECT status FROM activity_runs WHERE task_id=? ORDER BY id DESC LIMIT 1',
                              (task_id,)).fetchone()
        return row[0] if row else 'none'

    def run(self, run_id):
        row = self.db.execute('SELECT task_id,revision,created,status,topic,messages,receipts '
                              'FROM activity_runs WHERE id=?', (run_id,)).fetchone()
        if not row:
            raise ValueError('پیش‌نویس موجود نیست؛ پیش‌نمایش تازه بساز.')
        return dict(zip(('task_id', 'revision', 'created', 'status', 'topic', 'messages', 'receipts'), row))

    def generate(self, task_id, tutor, now, scheduled=False):
        now = now.astimezone(TEHRAN)
        task = self.get(task_id)
        if not tutor:
            raise ValueError('ابتدا API را در پنل تنظیم و تست کن.')
        key = 'schedule:' + now.date().isoformat() if scheduled else 'preview:' + uuid.uuid4().hex
        try:
            with self.db:
                cur = self.db.execute('INSERT INTO activity_runs '
                                      '(task_id,run_key,revision,created,status) VALUES (?,?,?,?,?)',
                                      (task_id, key, task['revision'], now.isoformat(), 'generating'))
                run_id = cur.lastrowid
        except sqlite3.IntegrityError:
            return None  # Another process already claimed this day's scheduled run.
        try:
            recent = self.recent(task_id)
            day = now.date().isoformat()
            task_number = 2 if (now.date() - date(2026, 12, 1)).days % 2 == 0 else 1
            prompt = task['prompt'].replace('{{date}}', day).replace('{{task}}', str(task_number))
            system = ('Create original educational Telegram content. Return ONLY JSON: '
                      '{"topic":"specific new topic", "messages":[{"title":"title",'
                      '"sections":[{"heading":"heading","text":"plain text"}]}]}. '
                      f'Return exactly {task["count"]} messages, each under 3500 UTF-16 units including '
                      'title/headings/date. Each message needs 1–8 sections. Plain text only, no HTML. '
                      'Keep question and model answer in one message, analysis separate when requested. '
                      'No images/audio/files or claims of external actions. No official score guarantees. '
                      'Do not repeat or paraphrase recent topics. Use English educational content and '
                      'Persian explanations unless the brief requests otherwise.')
            raw = tutor.complete([{'role': 'system', 'content': system}, {'role': 'user', 'content':
                f'Tehran date: {day}\nRecent topics: {json.dumps(recent, ensure_ascii=False)}\nBrief:\n{prompt}'}],
                json_mode=True)
            topic, messages = render_draft(raw, task, day, recent)
            with self.db:
                self.db.execute("UPDATE activity_runs SET status='ready',topic=?,messages=? WHERE id=?",
                                (topic, json.dumps(messages), run_id))
            return run_id
        except (AIError, ValueError, OSError):
            with self.db:
                self.db.execute("UPDATE activity_runs SET status='failed' WHERE id=?", (run_id,))
            raise

    def send(self, run_id, api, chat_id, now):
        now = now.astimezone(TEHRAN)
        run = self.run(run_id)
        task = self.get(run['task_id'])
        created = datetime.fromisoformat(run['created'])
        if (run['revision'] != task['revision'] or now - created > timedelta(minutes=30)
                or now.date() != created.date()):
            raise ValueError('پیش‌نویس قدیمی یا تنظیمات تغییر کرده؛ پیش‌نمایش تازه بساز.')
        # Compare-and-swap prevents repeat approval and concurrent send of the same draft.
        with self.db:
            claimed = self.db.execute("UPDATE activity_runs SET status='sending' WHERE id=? AND status='ready'",
                                      (run_id,)).rowcount
        if not claimed:
            raise ValueError('این پیش‌نویس قبلاً پردازش شده؛ ارسال مجدد خودکار انجام نمی‌شود.')
        receipts = []
        try:
            for html in json.loads(run['messages']):
                receipt = api.send_html(chat_id, html)
                if (not isinstance(receipt, dict) or type(receipt.get('message_id')) is not int
                        or receipt.get('chat', {}).get('id') != chat_id):
                    raise TelegramError('Unexpected activity delivery receipt')
                receipts.append(receipt['message_id'])
                with self.db:
                    self.db.execute('UPDATE activity_runs SET receipts=? WHERE id=?',
                                    (json.dumps(receipts), run_id))
            with self.db:
                self.db.execute("UPDATE activity_runs SET status='sent' WHERE id=?", (run_id,))
        except (TelegramError, OSError, ValueError):
            with self.db:
                self.db.execute("UPDATE activity_runs SET status='uncertain' WHERE id=?", (run_id,))
            raise

    def tick(self, tutor, api, chat_id, now):
        """Same-day catch-up only. Failed/ambiguous runs never retry silently."""
        now = now.astimezone(TEHRAN)
        self.prune(now)
        if not tutor:
            return 0
        count = 0
        for task in self.all():
            at, days = task['schedule'].split()
            allowed = DAYS if days == 'daily' else days.split(',')
            # A task created after today's slot starts tomorrow, not unexpectedly immediately.
            slot = now.replace(hour=int(at[:2]), minute=int(at[3:]), second=0, microsecond=0)
            if (not task['enabled'] or DAYS[now.weekday()] not in allowed or now < slot
                    or datetime.fromisoformat(task['created']) > slot):
                continue
            try:
                run_id = self.generate(task['id'], tutor, now, scheduled=True)
                if run_id is not None:
                    self.send(run_id, api, chat_id, now)
                    count += 1
            except (AIError, TelegramError, ValueError, OSError):
                # No exception bodies, prompts, credentials or generated text in logs/alerts.
                try:
                    api.send_text(chat_id, f'⚠️ تسک #{task["id"]} کامل نشد؛ /admin را بررسی کن. '
                                  'تلاش خودکار دوباره انجام نمی‌شود؛ ممکن است بخشی ارسال شده باشد.')
                except TelegramError:
                    pass
        return count
