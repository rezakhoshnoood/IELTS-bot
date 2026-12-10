# رفع خطای `docker: command not found` — اجرای n8n بدون Docker

اگر `docker --version` و `docker compose version` هر دو می‌گویند `command not found`، Docker در محیط فعلی وجود ندارد. نسخهٔ قبلی راه‌اندازی به آن وابسته بود. **مسیر زیر اصلاً Docker نمی‌خواهد** و PostgreSQL هم نصب نمی‌کند؛ دیتابیس داخلی SQLite و دادهٔ خصوصی در `data/n8n-native/` استفاده می‌شود.

> این حالت از دیتابیس Docker قبلی مستقل است. اگر قبلاً حساب/گردش‌کار داخل Docker داشته‌ای، خودکار به این SQLite منتقل نمی‌شود. دادهٔ قبلی را حذف نکن. برای استفاده شخصی/آزمایش در Codespaces است، نه جایگزین هاست دائمی یا HA.

## ۱. نسخهٔ اصلاح‌شده را دریافت کن

پس از ادغام PR اصلاح، در Codespace روی شاخهٔ main، اگر هیچ تغییر محلی commitنشده نداری:

```bash
git status --short
git pull --ff-only origin main
```

اگر git خطای تغییرات محلی داد، از `reset --hard` استفاده نکن؛ ابتدا وضعیت را بررسی کن. فایل `workspace/native.py` باید وجود داشته باشد.

## ۲. Node.js را بررسی کن

```bash
node --version
npm --version
```

n8n انتخاب‌شده Node.js نسخهٔ 20.19 تا 24.x می‌خواهد؛ **نسخه 22 پیشنهاد می‌شود**. اگر Node 22 از قبل داری، نیازی به rebuild نیست. اگر `nvm` نصب است:

```bash
nvm install 22
nvm use 22
```

اگر Node/npm یا nvm وجود ندارد، با Ctrl+Shift+P (مک Cmd+Shift+P) **Codespaces: Rebuild Container** را اجرا کن. devcontainer جدید فقط Python و Node 22 لازم دارد و دیگر نصب Docker feature را شرط شروع نمی‌کند. از داده‌های Docker قبلی پیش از rebuild پشتیبان بگیر.

## ۳. نصب اولیه n8n

از ریشهٔ مخزن:

```bash
python3 workspace/native.py doctor
python3 workspace/native.py install
```

دانلود بسته‌ها ممکن است چند دقیقه طول بکشد. ترمینال را نبند؛ باید نصب تمام شود و پیام موفقیت بدهد. این نصب global نیست، sudo نمی‌خواهد و زیر `data/n8n-native/npm` قرار می‌گیرد. دانلود و نصب به اینترنت، فضای دیسک کافی و گاهی ابزار build سیستم نیاز دارد. اگر npm خطا داد، مرحلهٔ start را اجرا نکن. هشدار npm لزوماً خطای نصب نیست؛ خروجی نهایی را بررسی کن.

## ۴. اجرای پنل

```bash
python3 workspace/native.py start
```

**این ترمینال را باز و در حال اجرا نگه دار.** با Ctrl+C پنل متوقف می‌شود. start نه ربات و نه زمان‌بند روزانه را خودکار فعال می‌کند.

در تب **Ports**، پورت **5678** را باز کن؛ اگر نیست **Forward a Port → 5678**. Visibility باید **Private** باشد. لینک HTTPS همان تب را باز کن، نه `localhost` روی کامپیوتر خودت. اولین بار ایمیل و رمز قویِ دلخواه مدیر را بساز؛ رمز پیش‌فرض نداریم. اطلاعات حساب و داده‌ها در SQLite خصوصی ذخیره می‌شوند.

## ۵. اتصال اختیاری ربات — فقط بعد از بازشدن پنل

یک ترمینال دوم باز کن. فایل `workspace/.env` را فقط داخل Codespace با توکن فعلی ربات، `CHAT_ID` و `COARENA_API_KEY` پر کن. کلیدهای تصادفی دیتابیس/رمزگذاری قبلی را تغییر نده؛ کلیدها را در این چت یا Git وارد نکن.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python workspace/native.py bridge
```

ترمینال دوم هم باید باز بماند. API خصوصی فقط روی `127.0.0.1:8080` گوش می‌کند؛ **پورت 8080 را forward نکن**. کلیدهای AI/تلگرام به محیط n8n داده نمی‌شوند؛ فقط bridge آن‌ها را دریافت می‌کند. nodeها با Header Auth به این API وصل می‌شوند.

در حالت بدون Docker، فایل‌های workflow مخصوص این حالت پس از start در **`data/n8n-native/workflows/`** ساخته می‌شوند. **همین فایل‌ها را import کن، نه فایل‌های Docker در workspace/workflows**؛ آدرس API آن‌ها به `127.0.0.1` تبدیل شده است. فایل‌ها کلید ندارند و غیرفعال‌اند.

در n8n، Credential نوع **Header Auth** بساز:
- Name: `Authorization`
- Value: `Bearer ` و سپس مقدار خصوصی `workspace/secrets/bridge_token`، فقط در فرم Credential.

Credential را در nodeهای HTTP انتخاب کن، سپس workflow تست AI و تست تلگرام را دستی اجرا کن. برای نقش‌های دیگر به راهنمای workspace مراجعه کن. این روش listener گفتگو را خودکار روشن نمی‌کند؛ فقط bridge مدیریت و محیط وب را اجرا می‌کند.

## محدودیت‌ها

- Codespaces با توقف/بی‌کاری خاموش می‌شود؛ برای اجراهای شبانه‌روزی قابل اتکا نیست. **ارسال روزانه GitHub Actions را خاموش نکن** و schedule داخل این پنل موقت را فعال نکن.
- Docker و native دادهٔ متفاوت دارند؛ بین این‌ها سوییچ بی‌برنامه نکن. اجرای send از Codespace می‌تواند درس قبلاًارسال‌شده در Actions را تکرار کند.
- از `data/n8n-native/` و کلیدهای خصوصی `workspace/.env` پشتیبان امن بگیر؛ حذف Codespace می‌تواند داده‌ها را از بین ببرد. دیتابیس را قبل از backup صحیح متوقف کن یا از روش backup سازگار با SQLite استفاده کن.
- پورت 5678 را عمومی نکن. استفاده از دامنهٔ عمومی/production نیاز به بررسی HTTPS، امنیت و نسخهٔ به‌روز n8n دارد. نسخهٔ فعلی پروژه ثابت است؛ نصب بدون هشدار امنیتی را تضمین نمی‌کنیم.
- اگر خطا داری، فقط خروجی doctor و انتهای خطای نصب/اجرا را بدون secret بفرست؛ `.env` و token را چاپ نکن.
