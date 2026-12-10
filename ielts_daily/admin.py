"""Private Telegram control panel. Called only AFTER Bot's owner/private-chat authorization."""
import json
from datetime import datetime, timedelta

from .ai import AIError
from .credentials import Credentials
from .task_manager import Tasks, schedule_value, validate_field
from .telegram import TelegramError

SESSION_TTL = timedelta(minutes=15)
FIELDS = ('name', 'prompt', 'schedule', 'count')
ASK = {
    'name': 'نام تسک را بفرست (حداکثر ۶۰ کاراکتر).',
    'prompt': 'پرامپت تولید محتوا را بفرست (۲۰ تا ۳۵۰۰ کاراکتر).\n'
              'متغیرها: {{date}} و {{task}}. خروجی فقط متن است.\n'
              'مثال: پیام اول پنج عبارت انگلیسی با معنی فارسی و مثال؛ پیام دوم تمرین و پاسخ‌نامه.',
    'schedule': 'ساعت و روزها را با اعداد انگلیسی به وقت تهران بفرست:\n'
                '09:00 daily\nیا\n18:30 mon,wed,fri\n'
                'روزها: mon دوشنبه، tue سه‌شنبه، wed چهارشنبه، thu پنج‌شنبه، '
                'fri جمعه، sat شنبه، sun یکشنبه',
    'count': 'تعداد پیام هر اجرا را از 1 تا 5 بفرست. سؤال و نمونه را در یک پیام درخواست کن.',
}


def buttons(rows):
    return {'inline_keyboard': [[{'text': text, 'callback_data': data} for text, data in row] for row in rows]}


class Admin:
    def __init__(self, bot):
        self.bot = bot
        self.tasks = Tasks(bot.store)
        self.credentials = Credentials(bot.settings, bot.store)
        if bot.store.get('coarena_key_encrypted'):
            bot.tutor = self.credentials.tutor()

    def say(self, text, rows=None):
        self.bot.api.send_text(self.bot.settings.chat_id, text, buttons(rows) if rows else None)

    def session(self, **data):
        self.bot.store.set('admin_session', dict(data, at=self.bot.clock().isoformat()))

    def cancel(self):
        self.bot.store.set('admin_session', None)

    def home(self):
        self.say('⚙️ پنل مدیر خصوصی\nتسک تازه ابتدا متوقف است؛ پس از پیش‌نمایش فعالش کن.\n'
                 'زمان‌ها Asia/Tehran؛ مقصد فقط همین چت مدیر است.\n'
                 'برای پاسخ‌گویی و زمان‌بندی، listener باید روی سرور همیشه روشن باشد.', [
                     [('➕ ساخت تسک', 'adm:new'), ('📋 تسک‌ها', 'adm:list')],
                     [('🔑 تنظیمات API', 'adm:api'), ('درس روزانهٔ قدیمی', 'adm:legacy')],
                     [('🔙 منوی یادگیری', 'help')]])

    def api_menu(self):
        self.say(f'🔑 Coarena: {self.credentials.source()}\n'
                 f'مدل: {self.bot.settings.model}\nآدرس و مدل طبق محدودیت قبلی ثابت‌اند.\n'
                 'توکن ربات و شناسهٔ مدیر فقط روی سرور تعیین می‌شوند، نه از چت.', [
                     [('تنظیم / تعویض کلید', 'adm:keywarn'), ('تست اتصال (هزینه API)', 'adm:test')],
                     [('حذف کلید پنل', 'adm:removewarn')], [('بازگشت', 'adm:home')]])

    def legacy(self):
        mode = self.bot.settings.delivery_mode
        enabled = self.bot.store.get('server_daily_enabled', True)
        at = self.bot.store.get('server_daily_time', '09:00')
        self.say(f'درس تخصصی قدیمی: mode={mode}\nساعت محلی سرور: {at} Tehran\n'
                 f'فعال در listener: {enabled}\n'
                 'این گزینه فقط ارسال درس قبلی توسط همین listener در حالت server را کنترل می‌کند. '
                 'زمان‌بند خارجی یا نصب قدیمی مستقل است و از اینجا متوقف نمی‌شود. '
                 'برای جلوگیری از دوباره‌فرستی، زمان‌بند قدیمی را در محل اجرای آن غیرفعال کن.', [
                     [('توقف روزانهٔ سرور', 'adm:legacyoff'), ('فعال‌سازی روزانهٔ سرور', 'adm:legacyon')],
                     [('تغییر ساعت روزانهٔ سرور', 'adm:legacytime')], [('بازگشت', 'adm:home')]])

    def listing(self):
        tasks = self.tasks.all()
        self.say('📋 تسک‌ها — برای مدیریت انتخاب کن.' if tasks else 'هنوز تسکی نساخته‌ای.',
                 [[(f'#{t["id"]} {"🟢" if t["enabled"] else "⏸"} {t["name"]}', f'adm:task:{t["id"]}')]
                  for t in tasks] + [[('➕ ساخت تسک', 'adm:new'), ('بازگشت', 'adm:home')]])

    def detail(self, task_id):
        t = self.tasks.get(task_id)
        self.say(f'#{t["id"]} · {t["name"]}\n'
                 f'وضعیت: {"فعال" if t["enabled"] else "متوقف"}\n'
                 f'زمان تهران: {t["schedule"]}\nتعداد پیام: {t["count"]}\n'
                 f'آخرین اجرا: {self.tasks.last_summary(task_id)}\n\nپرامپت:\n{t["prompt"]}', [
                     [('👁 پیش‌نمایش تازه (هزینه API)', f'adm:preview:{task_id}')],
                     [('⏸ توقف' if t['enabled'] else '🟢 فعال‌سازی زمان‌بندی',
                       f'adm:{"off" if t["enabled"] else "on"}:{task_id}')],
                     [('ویرایش پرامپت', f'adm:edit:{task_id}:prompt'),
                      ('ویرایش زمان', f'adm:edit:{task_id}:schedule')],
                     [('ویرایش نام', f'adm:edit:{task_id}:name'),
                      ('تعداد پیام', f'adm:edit:{task_id}:count')],
                     [('🗑 حذف تسک', f'adm:delete:{task_id}'), ('فهرست', 'adm:list')]])

    def _delete_secret_message(self, message):
        if message.get('message_id') is None:
            return False
        try:
            self.bot.api.call('deleteMessage', {'chat_id': self.bot.settings.chat_id,
                                                'message_id': message['message_id']})
            return True
        except TelegramError:
            return False

    def handle(self, update, message, callback):
        text = message.get('text', '').strip() if not callback else ''
        command = text.split()[0].split('@')[0].lower() if text.startswith('/') else ''
        session = self.bot.store.get('admin_session')
        # If a process died after accepting a secret but before advancing polling's offset,
        # consume redelivery before normal tutoring can see the key.
        sensitive = self.bot.store.get('admin_sensitive_update')
        if update.get('update_id') is not None and update['update_id'] == sensitive:
            self._delete_secret_message(message)
            return True
        if command == '/cancel':
            self.cancel()
            self.say('عملیات مدیریت لغو شد. /admin')
            return True
        if command in {'/admin', '/tasks', '/newtask'}:
            self.cancel()
            self.route({'/admin': 'home', '/tasks': 'list', '/newtask': 'new'}[command])
            return True
        if callback and callback.get('data', '').startswith('adm:'):
            self.cancel()
            try:
                self.route(callback['data'][4:])
            except (AIError, TelegramError, ValueError, OSError):
                self.say('⚠️ عملیات کامل نشد. ممکن است پیش‌نمایش قدیمی، خروجی مدل نامعتبر، '
                         'یا اتصال API/تلگرام ناموفق باشد. کلید و اعتبار را تست کن.\n'
                         'اگر ارسال شروع شده بود، قبل از تلاش تازه چت را بررسی کن؛ '
                         'برای جلوگیری از تکرار، retry خودکار نداریم. /admin')
            return True
        if callback or command:
            if session:
                self.cancel()
            return False
        if not session:
            return False
        expired = self.bot.clock() - datetime.fromisoformat(session['at']) > SESSION_TTL
        if session['stage'] == 'key':
            # Persist metadata only, BEFORE any deletion/save/response can fail.
            self.bot.store.set('admin_sensitive_update', update.get('update_id'))
            deleted = self._delete_secret_message(message)
            self.cancel()
            delete_warning = '' if deleted else '\n⚠️ حذف پیام ممکن نشد؛ پیام کلید را خودت حذف کن.'
            if expired or message.get('forward_origin') or message.get('via_bot') or not text:
                self.say('ورود کلید منقضی یا پیام نامعتبر بود؛ ذخیره نشد. از /admin دوباره شروع کن.'
                         + delete_warning)
                return True
            try:
                self.credentials.save(text)
                self.bot.tutor = self.credentials.tutor()
            except (ValueError, OSError):
                self.say('کلید ذخیره نشد؛ قالب کلید یا دسترسی خزانه را بررسی کن. /admin' + delete_warning)
                return True
            self.say('✅ کلید به‌صورت رمزگذاری‌شده ذخیره شد؛ هنوز اعتبارسنجی نشده.\n'
                     + ('پیام کلید حذف شد، اما حذف از تمام نسخه‌ها تضمین نیست.' if deleted else
                        '⚠️ حذف پیام ممکن نشد؛ خودت همین حالا پیام کلید را حذف کن.') +
                     '\nاگر قبلاً منتشر شده، در پنل سرویس تعویضش کن.',
                     [[('تست اتصال (هزینه API)', 'adm:test'), ('پنل', 'adm:home')]])
            return True
        if expired:
            self.cancel()
            self.say('زمان عملیات تمام شد؛ متن به AI فرستاده نشد. /admin')
            return True
        try:
            if session['stage'] == 'legacytime':
                at = schedule_value(text + ' daily').split()[0]
                self.bot.store.set('server_daily_time', at)
                self.cancel()
                self.legacy()
                return True
            field = session['field']
            value = validate_field(field, text)
            if session['stage'] == 'edit':
                self.tasks.edit(session['task_id'], field, value)
                self.cancel()
                self.detail(session['task_id'])
            else:
                spec = session.get('spec', {})
                spec[field] = value
                index = FIELDS.index(field)
                if index == len(FIELDS) - 1:
                    task_id = self.tasks.create(spec, self.bot.clock())
                    self.cancel()
                    self.say('✅ تسک ذخیره شد و فعلاً متوقف است. پیش‌نمایش بگیر و سپس فعال کن.')
                    self.detail(task_id)
                else:
                    next_field = FIELDS[index + 1]
                    self.session(stage='new', field=next_field, spec=spec)
                    self.say(ASK[next_field] + '\n/cancel برای لغو')
        except ValueError as error:
            # All field errors are local fixed text, never provider bodies or input echo.
            self.say(str(error) + '\nدوباره بفرست یا /cancel')
        return True

    def route(self, action):
        parts = action.split(':')
        name = parts[0]
        if name == 'home':
            self.home()
        elif name == 'api':
            self.api_menu()
        elif name == 'keywarn':
            self.say('⚠️ چت ربات Telegram رمزنگاری سرتاسری ندارد. کلید از زیرساخت تلگرام عبور می‌کند.\n'
                     'روش امن‌تر: تنظیم COARENA_API_KEY روی سرور. اگر ادامه بدهی، پیام ورودی '
                     'حذفِ best-effort می‌شود و کلید روی سرور با Fernet رمزگذاری می‌شود. '
                     'کلید رمزگشایی روی همان سرور است؛ این محافظت در برابر نفوذ کامل سرور نیست.\n'
                     'کلید را فقط بعد از انتخاب دکمهٔ زیر بفرست، نه در پرامپت یا چت آموزشی.', [
                         [('می‌پذیرم؛ ورود کلید در چت', 'adm:key')], [('انصراف', 'adm:home')]])
        elif name == 'key':
            self.session(stage='key')
            self.say('فقط کلید Coarena را بدون Bearer در پیام متنی بعدی بفرست. ۱۵ دقیقه فرصت داری.\n'
                     '/cancel برای لغو؛ کلید را در چت دیگری نفرست.')
        elif name == 'test':
            if not self.bot.tutor:
                self.say('کلیدی تنظیم نشده است. /admin')
            else:
                self.bot.tutor.check()
                self.say('✅ اتصال موفق؛ سرویس نام مدل مجاز را تأیید کرد. این تست هزینهٔ API دارد.')
        elif name == 'removewarn':
            self.say('کلید ذخیره‌شدهٔ پنل حذف می‌شود؛ اگر کلید محیط سرور موجود باشد، دوباره همان استفاده '
                     'می‌شود. این کار کلید را در Coarena باطل نمی‌کند.',
                     [[('تأیید حذف کلید پنل', 'adm:remove'), ('انصراف', 'adm:api')]])
        elif name == 'remove':
            self.credentials.remove()
            self.bot.tutor = self.credentials.tutor()
            self.api_menu()
        elif name == 'legacy':
            self.legacy()
        elif name in {'legacyon', 'legacyoff'}:
            self.bot.store.set('server_daily_enabled', name == 'legacyon')
            self.legacy()
        elif name == 'legacytime':
            self.session(stage='legacytime')
            self.say('ساعت روزانهٔ سرور را به وقت تهران بفرست، مثلاً 09:00. /cancel')
        elif name == 'list':
            self.listing()
        elif name == 'new':
            self.session(stage='new', field='name', spec={})
            self.say(ASK['name'] + '\n/cancel برای لغو')
        elif name in {'task', 'on', 'off', 'edit', 'delete', 'drop', 'preview', 'send'}:
            if len(parts) < 2 or not parts[1].isdigit():
                raise ValueError('Invalid task action')
            number = int(parts[1])
            if name == 'send':
                self.tasks.send(number, self.bot.api, self.bot.settings.chat_id, self.bot.clock())
                self.say('✅ همان پیش‌نویس تأییدشده توسط تلگرام پذیرفته شد؛ این رسید خوانده‌شدن نیست.')
                return
            task = self.tasks.get(number)
            if name == 'task':
                self.detail(number)
            elif name in {'on', 'off'}:
                if name == 'on' and not self.bot.tutor:
                    raise ValueError('API required')
                self.tasks.edit(number, 'enabled', name == 'on')
                self.detail(number)
            elif name == 'edit':
                if len(parts) != 3 or parts[2] not in FIELDS:
                    raise ValueError('Invalid field')
                self.session(stage='edit', field=parts[2], task_id=number)
                self.say(ASK[parts[2]] + '\n/cancel برای لغو')
            elif name == 'delete':
                self.say('تسک و زمان‌بندی آن حذف شود؟ سوابق اجرا تا پایان retention باقی می‌مانند.', [
                    [('تأیید حذف', f'adm:drop:{number}:{task["revision"]}'), ('انصراف', f'adm:task:{number}')]])
            elif name == 'drop':
                if len(parts) != 3 or str(task['revision']) != parts[2]:
                    raise ValueError('Stale confirmation')
                self.tasks.delete(number)
                self.listing()
            elif name == 'preview':
                run_id = self.tasks.generate(number, self.bot.tutor, self.bot.clock())
                run = self.tasks.run(run_id)
                self.say('👁 پیش‌نمایش — این پیام‌ها خودِ خروجی تسک‌اند ولی هنوز انتشار تأیید نشده.\n'
                         'تأیید، همین متن ذخیره‌شده را می‌فرستد؛ مدل دوباره فراخوانی نمی‌شود.')
                for html in json.loads(run['messages']):
                    self.bot.api.send_html(self.bot.settings.chat_id, html)
                self.say('این پیش‌نویس تا ۳۰ دقیقه و تا قبل از تغییر تسک قابل ارسال است. '
                         'ارسال دستی، سهم ارسال زمان‌بندی‌شدهٔ امروز را مصرف نمی‌کند.', [
                             [('✅ تأیید و ارسال همین متن', f'adm:send:{run_id}')],
                             [('بازگشت بدون ارسال', f'adm:task:{number}')]])
        else:
            self.home()
