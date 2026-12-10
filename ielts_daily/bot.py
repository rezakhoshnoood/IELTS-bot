import logging
from datetime import datetime

from .admin import Admin
from .config import TEHRAN
from .content import ContentUnavailable, get_lesson, vocabulary_text
from .delivery import send_lesson

LOG = logging.getLogger(__name__)

COMMANDS = [
    ("start", "Start and show learning menu"), ("sample", "Today's full IELTS lesson"),
    ("vocab", "Ten vocabulary phrases"), ("grammar", "Grammar mini-lesson"),
    ("quiz", "Interactive grammar quiz"), ("writing", "Get feedback on your writing"),
    ("speaking", "Practise a speaking answer in text"), ("chat", "Chat with your English tutor"),
    ("reset", "Delete chat history and reset practice"), ("status", "Check configured features"),
    ("help", "Help and menu"), ("about", "About this bot"),
    ("admin", "Private task and API control panel"), ("tasks", "Manage scheduled activities"),
    ("newtask", "Create a scheduled activity"), ("cancel", "Cancel admin operation"),
]


def keyboard():
    return {"inline_keyboard": [
        [{"text": "📚 درس امروز", "callback_data": "sample"},
         {"text": "📖 واژگان", "callback_data": "vocab"}],
        [{"text": "🧩 گرامر", "callback_data": "grammar"},
         {"text": "🎯 آزمون کوتاه", "callback_data": "quiz"}],
        [{"text": "✍️ بررسی رایتینگ", "callback_data": "writing"},
         {"text": "🗣 تمرین اسپیکینگ", "callback_data": "speaking"}],
        [{"text": "💬 چت آموزشی", "callback_data": "chat"},
         {"text": "🧹 پاک‌کردن حافظه", "callback_data": "reset"}],
        [{"text": "⚙️ مدیریت تسک و API", "callback_data": "adm:home"}],
        [{"text": "❓ راهنما", "callback_data": "help"},
         {"text": "ℹ️ درباره", "callback_data": "about"}],
    ]}


QUIZZES = [
    ("Choose the correct sentence:", ["She has lived here since 2020.", "She lives here since 2020."], 0,
     "با since و عملی که از گذشته تا حال ادامه دارد، معمولاً present perfect می‌آید: has lived."),
    ("If I ___ more time, I would practise every day.", ["have", "had", "will have"], 1,
     "شرطی نوع دوم: If + past simple, would + base verb. پاسخ: had."),
    ("The figure rose from 10% to 15%. The increase was:", ["5 percentage points", "5 percent"], 0,
     "اختلاف دو درصد ۵ واحد درصد است؛ افزایش نسبی در این مثال ۵۰ درصد است."),
]

HELP = """رضا، از دکمه‌های زیر یا منوی ☰ استفاده کن.
/sample یا /today: یک روز Task 2 و روز بعد Task 1؛ سؤال و سمپل در یک پیام، تحلیل جدا
نمودار فقط در روز Task 1 ارسال می‌شود؛ محتوا و تحلیل انگلیسی‌اند.
/vocab: ده عبارت با معنی انگلیسی
/grammar: درس کوتاه گرامر با توضیح فارسی
/quiz: سؤال چندگزینه‌ای با تصحیح فوری
/writing: متن انگلیسی و صورت سؤال را بفرست تا بازخورد بگیری
/speaking: پاسخ تایپ‌شده برای تمرین اسپیکینگ (نه ارزیابی تلفظ)
/chat: سؤال یادگیری زبان را آزادانه بنویس؛ توضیح فارسی و مثال انگلیسی می‌گیری
/reset: حذف حافظهٔ چت و شروع مجدد
/status: وضعیت تنظیم امکانات
/admin: پنل خصوصی ساخت تسک، پرامپت، زمان‌بندی و API
/tasks: فهرست تسک‌ها؛ /newtask: ساخت تسک؛ /cancel: لغو عملیات مدیریت

چت آزاد، تصحیح و تولید درس تازه به COARENA_API_KEY معتبر و اعتبار حساب نیاز دارند.
بدون آن، ۴۸ روز درس با موضوع متفاوت، واژگان، گرامر و آزمون کار می‌کنند.
پس از پایان بانک، برای موضوع تازه کلید AI یا گسترش بانک لازم است؛ درس قدیمی تکرار نمی‌شود.
۱۲ پیام آخر چت حداکثر ۳۰ روز روی سرور نگه داشته و برای پاسخ به سرویس AI فرستاده می‌شوند.
اطلاعات حساس نفرست. تاریخچه با /reset پاک می‌شود؛ نسخه‌های پشتیبان سرور را هم خودت مدیریت کن.
ارسال روزانه برای ساعت ۹ تهران تنظیم شده؛ اجرای GitHub ممکن است تأخیر داشته باشد."""

GRAMMAR = """🧩 Present perfect vs past simple
وقتی زمان تمام‌شده مشخص است از past simple استفاده کن:
I studied English yesterday.
وقتی تجربه یا ارتباط با زمان حال مهم است از present perfect استفاده کن:
I have studied English for three years.
با since نقطهٔ شروع و با for مدت را می‌گوییم:
since 2023 / for three years
اشتباه رایج: I have studied yesterday. ✗
درست: I studied yesterday. ✓
تمرین: دو جمله دربارهٔ یادگیری زبان خودت بنویس. برای تصحیح شخصی، چت AI باید فعال باشد."""


class Bot:
    def __init__(self, settings, api, store, tutor=None, clock=None):
        self.settings, self.api, self.store, self.tutor = settings, api, store, tutor
        self.clock = clock or (lambda: datetime.now(TEHRAN))
        self.admin = Admin(self)

    def configure(self):
        self.api.call("setMyCommands", {"commands": [{"command": c, "description": d} for c, d in COMMANDS]})
        self.api.call("setMyDescription", {"description": "Daily IELTS Writing samples at 09:00 Tehran time. "
                      "Alternating Task 2 and Task 1, separate model and analysis, quizzes and an optional AI tutor."})
        self.api.call("setMyShortDescription", {
            "short_description": "Daily IELTS Writing practice, vocabulary, quizzes and an optional AI tutor."})
        self.api.call("setChatMenuButton", {"menu_button": {"type": "commands"}})

    def lesson(self):
        return get_lesson(self.clock().date(), self.settings.data_dir / "lessons", self.tutor)

    def say(self, text, menu=False):
        self.api.send_text(self.settings.chat_id, text, keyboard() if menu else None)

    def handle(self, update):
        callback = update.get("callback_query")
        message = callback.get("message", {}) if callback else update.get("message", {})
        user = callback.get("from", {}) if callback else message.get("from", {})
        authorized = (message.get("chat", {}).get("type") == "private" and
                      message.get("chat", {}).get("id") == self.settings.chat_id and
                      user.get("id") == self.settings.chat_id)
        if callback:
            self.api.call("answerCallbackQuery", {"callback_query_id": callback["id"],
                                                  "text": "" if authorized else "Private bot"})
        if not authorized:
            return
        if self.admin.handle(update, message, callback):
            return
        if callback:
            action = callback.get("data", "")
            if action.startswith("quiz:"):
                self.answer_quiz(action)
            else:
                self.action(action)
            return
        text = message.get("text", "").strip()
        if not text:
            self.say("فعلاً فقط متن پشتیبانی می‌شود؛ لطفاً سؤال یا پاسخ انگلیسی را تایپ کن.", menu=True)
        elif text.startswith("/"):
            command = text.split()[0][1:].split("@")[0].lower()
            self.action(command)
        else:
            self.converse(text)

    def action(self, action):
        if action in {"start", "help", "menu"}:
            self.say(("سلام رضا! به مربی تمرین انگلیسی خوش آمدی.\n\n" if action == "start" else "") + HELP,
                     menu=True)
        elif action in {"sample", "today"}:
            self.say("در حال آماده‌سازی درس امروز…")
            try:
                lesson = self.lesson()
            except ContentUnavailable:
                self.say("موضوع تازه فعلاً آماده نشد؛ برای جلوگیری از تکرار، درس قبلی ارسال نمی‌شود. "
                         "کلید AI، اتصال و ظرفیت بانک موضوع را بررسی کن.", menu=True)
                return
            send_lesson(self.api, self.settings.chat_id, lesson, self.settings.data_dir / "charts")
            self.say("برای تمرین بعدی انتخاب کن:", menu=True)
        elif action == "vocab":
            try:
                lesson = self.lesson()
            except ContentUnavailable:
                self.say("درس با موضوع تازه فعلاً آماده نشد؛ تنظیمات AI و بانک موضوع را بررسی کن.", menu=True)
                return
            self.say(vocabulary_text(lesson), menu=True)
        elif action == "grammar":
            self.say(GRAMMAR, menu=True)
        elif action == "quiz":
            self.ask_quiz()
        elif action in {"chat", "writing", "speaking"}:
            self.store.set("mode", action)
            prompts = {"chat": "سؤال زبانت را بنویس؛ با مثال انگلیسی و توضیح فارسی کمک می‌کنم.",
                       "writing": "صورت سؤال و متن انگلیسی خودت را بفرست؛ ساختار، گرامر و واژگان را بررسی می‌کنم.",
                       "speaking": "پرسش: Describe a skill you would like to learn.\n"
                                   "پاسخت را به انگلیسی تایپ کن؛ روی روانی متن، واژگان و گرامر کار می‌کنیم، نه تلفظ."}
            suffix = "" if self.tutor else "\n⚠️ برای بازخورد شخصی ابتدا کلید Coarena را از /admin تنظیم و تست کن."
            self.say(prompts[action] + suffix, menu=True)
        elif action == "reset":
            self.store.clear(self.settings.chat_id)
            self.store.set("mode", "chat")
            self.store.set("quiz", None)
            self.say("حافظهٔ چت و وضعیت تمرین پاک شد.", menu=True)
        elif action == "status":
            self.say("✅ پاسخ‌گوی ربات در حال اجراست.\n"
                     f"کلید Coarena: {'تنظیم شده (اعتبار اتصال هنوز تأیید نشده)' if self.tutor else 'تنظیم نشده'}\n"
                     f"مدل مجاز: {self.settings.model}\n"
                     f"روش ارسال روزانهٔ قدیمی: {self.settings.delivery_mode}\n"
                     f"تسک‌های سفارشی فعال: {sum(t['enabled'] for t in self.admin.tasks.all())}\n"
                     "مدیریت زمان‌بندی و API: /admin. این پیام موفقیت ارسال زمان‌بندی‌شده را تضمین نمی‌کند.", menu=True)
        elif action == "about":
            self.say("مربی خصوصی تمرین IELTS برای رضا؛ نمودارهای آموزشی با دادهٔ ساختگی و مدل‌های پیشرفته. "
                     "نمره‌ها رسمی یا تضمینی نیستند. محتوای روزانه انگلیسی و توضیح چت به‌طور پیش‌فرض فارسی است.",
                     menu=True)
        else:
            self.say("این دستور شناخته نشد؛ از منو انتخاب کن یا سؤال زبانت را بنویس.", menu=True)

    def ask_quiz(self):
        index = self.store.get("quiz_next", 0) % len(QUIZZES)
        question, options, _, _ = QUIZZES[index]
        # Message id is unavailable before send; nonce invalidates buttons from previous quizzes.
        nonce = self.store.get("quiz_nonce", 0) + 1
        self.store.set("quiz_nonce", nonce)
        self.store.set("quiz", {"index": index, "nonce": nonce})
        self.api.send_text(self.settings.chat_id, question, {"inline_keyboard": [
            [{"text": option, "callback_data": f"quiz:{nonce}:{n}"}] for n, option in enumerate(options)
        ]})

    def answer_quiz(self, action):
        try:
            _, nonce, choice = action.split(":")
            nonce, choice = int(nonce), int(choice)
        except (ValueError, TypeError):
            self.say("این پاسخ معتبر نیست. /quiz")
            return
        active = self.store.get("quiz")
        if not active or active["nonce"] != nonce:
            self.say("این آزمون قبلاً پاسخ داده شده یا قدیمی است. /quiz")
            return
        index = active["index"]
        _, options, correct, explanation = QUIZZES[index]
        if choice not in range(len(options)):
            self.say("گزینهٔ معتبر انتخاب کن. /quiz")
            return
        self.store.set("quiz", None)
        self.store.set("quiz_next", (index + 1) % len(QUIZZES))
        self.say(("✅ درست!\n" if choice == correct else "هنوز نه؛ پاسخ درست: " + options[correct] + "\n") +
                 explanation, menu=True)

    def converse(self, text):
        if len(text) > 10000:
            self.say("لطفاً متن را در کمتر از ۱۰٬۰۰۰ کاراکتر بفرست.")
            return
        if not self.tutor:
            self.say("چت هوشمند هنوز فعال نیست؛ API را از /admin یا COARENA_API_KEY سرور تنظیم کن. "
                     "سؤالت برای پاسخ‌گویی بعدی ذخیره نشد. فعلاً از گرامر، آزمون و درس آماده استفاده کن.", menu=True)
            return
        from .ai import AIError
        mode = self.store.get("mode", "chat")
        instruction = {"chat": "", "writing": "[Please review this IELTS writing and explain in Persian.]\n",
                       "speaking": "[Review this typed speaking practice; do not assess pronunciation.]\n"}[mode]
        self.store.prune()
        self.api.call("sendChatAction", {"chat_id": self.settings.chat_id, "action": "typing"})
        try:
            answer = self.tutor.reply(self.store.history(self.settings.chat_id), instruction + text)
        except AIError:
            self.say("سرویس هوشمند فعلاً پاسخ نداد. کلید، اعتبار حساب و اتصال سرور را بررسی کن و دوباره بفرست. "
                     "درس‌های آماده و آزمون همچنان قابل استفاده‌اند.", menu=True)
            return
        self.say(answer, menu=True)
        self.store.remember(self.settings.chat_id, "user", instruction + text)
        self.store.remember(self.settings.chat_id, "assistant", answer)
