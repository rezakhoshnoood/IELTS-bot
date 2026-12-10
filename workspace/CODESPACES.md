# دسترسی به محیط از خود GitHub — بدون نصب Docker روی کامپیوتر

> **اگر Docker پیدا نمی‌شود، از [مسیر جدید بدون Docker](NATIVE.md) استفاده کن.** در تنظیم جدید Codespaces ابتدا `python3 workspace/native.py install` و سپس `python3 workspace/native.py start` اجرا می‌شود؛ راه‌اندازی خودکار Docker در راهنمای قدیمی، مربوط به مسیر اختیاری Docker است.


این مخزن اکنون Dev Container مخصوص **GitHub Codespaces** دارد. این روش n8n را داخل Codespace خودت اجرا می‌کند؛ GitHub Pages یا یک سایت استاتیک نیست. ایجاد محیط نیاز به فعال‌بودن Codespaces و سهمیه/پرداخت حساب GitHub دارد.

## ورود در چند قدم

1. ابتدا PR مربوط به این تنظیمات را در `main` ادغام کن؛ یا هنگام ساخت Codespace همین شاخهٔ `arena/6aab7ba1-ielts-bot` را انتخاب کن.
2. مخزن را باز کن: <https://github.com/rezakhoshnoood/IELTS-bot>.
3. **Code → Codespaces → Create codespace on main** را بزن. تنظیم devcontainer این مخزن باید انتخاب شده باشد. برای شاخهٔ دیگر از منوی **New with options** استفاده کن.
4. چند دقیقه صبر کن تا Docker، PostgreSQL و n8n آماده شوند. این مرحله نیاز به دانلود image از registryهای Microsoft/GitHub/Docker/n8n دارد.
5. در پایین محیط، تب **Ports** را باز کن. روی لینک پورت **5678** با برچسب **IELTS • n8n workspace** بزن. اگر دیده نشد، **Forward a Port → 5678** را اضافه کن.
6. **Port Visibility را Private نگه دار.** لینک تقریباً چنین شکلی دارد، نه یک آدرس ازپیش‌ساخته‌شده:
   `https://CODESPACE-NAME-5678.app.github.dev`
7. با حساب GitHub خودت مجاز به بازکردن لینک هستی؛ در اولین صفحهٔ n8n **ایمیل و رمز دلخواه مدیر** را بساز. این رمز جدا از ورود GitHub است. هیچ رمز پیش‌فرضی نداریم.

**برای بازکردن پنل و ساخت حساب، کلید تلگرام و AI لازم نیست.** راه‌اندازی خودکار فقط n8n و PostgreSQL را بالا می‌آورد؛ ربات یا زمان‌بندی دیگری را فعال نمی‌کند و ارسال روزانهٔ فعلی GitHub را تغییر نمی‌دهد.

اگر Codespace قدیمی داری، فایل‌های جدید را دریافت و از Command Palette گزینهٔ **Codespaces: Rebuild Container** را بزن. قبل از rebuild/delete از داده‌ها و کلید رمزگذاری backup بگیر؛ Docker volumeهای داخل Docker-in-Docker را در rebuild ماندگار فرض نکن. محیط جدید با دادهٔ تازه ممکن است دوباره صفحهٔ ساخت حساب نشان دهد.

## اتصال ربات به همین محیط

دو روش امن برای کلیدها داری:

- **Codespaces secrets** (متفاوت از Actions secrets): در تنظیمات حساب GitHub به **Settings → Codespaces → Secrets** برو، کلیدهای `BOT_TOKEN`، `CHAT_ID` و `COARENA_API_KEY` را بساز و دسترسی این مخزن را بده. سپس Codespace را restart کن. helper کلیدها را به فایل خصوصی محیط منتقل می‌کند.
- یا فایل `workspace/.env` را فقط داخل Codespace ویرایش کن؛ آن را commit نکن. مقادیر تصادفی PostgreSQL و encryption key را تغییر نده.

سپس در ترمینال Codespace:

```bash
python3 workspace/codespaces.py connect
```

در n8n طبق [راهنمای کامل workspace](README.md#۳-اتصال-credential-و-واردکردن-گردشکارها)، یک Credential از نوع Header Auth با Name=`Authorization` و Value=`Bearer ` + token خصوصی `workspace/secrets/bridge_token` بساز. فایل‌های `workspace/workflows/*.json` را Import و Credential را به HTTP nodeها وصل کن. کلید را در خود node یا export وارد نکن.

ابتدا workflow تست AI و تست تلگرام را دستی اجرا کن. preview خروجی درس را نشان می‌دهد و send آن را ارسال می‌کند؛ preview خودش پیام نمی‌فرستد. مدل همچنان فقط `deepseek-v4-1-flash-1017` است.

## رفع خطای FileNotFoundError در شروع

در نسخهٔ قبلی، نبودن دستور Docker پشت پیام کلی `Workspace could not complete this action (FileNotFoundError)` پنهان می‌شد. این خطا به‌تنهایی ثابت نمی‌کند فایل خاصی حذف شده است؛ علت می‌تواند نبودن executable یا فایل لازم باشد.

1. در ترمینال Codespace اجرا کن: `command -v docker`. اگر هیچ خروجی نداشت، Docker در container فعلی نصب نیست؛ احتمالاً محیط قدیمی یا recovery container باز شده است.
2. قبل از rebuild از داده‌های موجود backup بگیر. `workspace/.env`، کلید رمزگذاری و داده‌های Docker را حذف نکن. اگر هنوز پنل هرگز اجرا نشده، احتمال وجود دیتابیس کمتر است، ولی با فرض نبودن داده چیزی را پاک نکن.
3. با `Ctrl+Shift+P` (در Mac: `Cmd+Shift+P`) گزینهٔ **Codespaces: Rebuild Container** را اجرا کن و تنظیم **IELTS Automation Workspace** همین مخزن را انتخاب کن. راه‌اندازی پس از rebuild ممکن است چند دقیقه طول بکشد.
4. اگر محیط در recovery mode ماند، **View Creation Log** را باز کن؛ خطای دانلود image یا نصب Docker feature باید همان‌جا برطرف شود. اجرای دوبارهٔ start، Docker مفقود را نصب نمی‌کند.
5. بررسی کن: `docker --version`، سپس `docker compose version` و `docker info`. خطای permission/engine با نبودن Docker متفاوت است.
6. پس از دریافت نسخهٔ جدید کد، دستور `python3 workspace/codespaces.py doctor` تشخیص امن و تفکیک‌شده ارائه می‌دهد؛ سپس `python3 workspace/codespaces.py start` را اجرا کن.

اگر Docker موجود است و همچنان خطا داری، فقط خروجی دستورهای نسخه و پیام doctor را بفرست؛ `cat workspace/.env` یا خروجی کامل `docker inspect` و متغیرهای محیطی را منتشر نکن. این راهنما برای نصب Docker با curl یا حذف داده‌ها توصیه‌ای نمی‌دهد.

## دستورهای مدیریت

```bash
python3 workspace/codespaces.py start    # اجرای مجدد پنل؛ رمزها را بازنویسی نمی‌کند
python3 workspace/codespaces.py connect  # اجرای پل خصوصی ربات پس از تنظیم کلیدها
python3 workspace/codespaces.py status
python3 workspace/codespaces.py doctor   # عیب‌یابی بدون ساخت تنظیمات یا چاپ کلیدها
python3 workspace/codespaces.py stop
```

اگر پورت باز نشد، startup log را بررسی کن؛ برای مشاهدهٔ محدود log برنامه:

```bash
docker compose --env-file workspace/.env -f workspace/compose.yaml -f workspace/compose.codespaces.yaml logs --tail=60 n8n postgres
```

کل logها را بدون بررسی اطلاعات خصوصی در issue یا چت منتشر نکن. اگر workflow بعد از اتصال API پاسخ نمی‌دهد، از `connect` و مراحل Credential شروع کن؛ سبز بودن پنل به معنی معتبر بودن کلید AI نیست.

## محدودیت مهم برای ارسال روزانه

**Codespaces هاست شبانه‌روزی نیست.** بعد از بی‌کاری stop می‌شود، هزینه/سهمیه دارد و ممکن است حذف شود. با توقف Codespace نه n8n و نه listener کار نمی‌کنند. برای کار با پنل نیازی به روشن نگه‌داشتن کامپیوتر نداری، اما خود Codespace باید روشن باشد.

تا وقتی سرور دائمی جایگزین نداری، workflow روزانهٔ n8n را **غیرفعال** نگه دار و **GitHub Actions فعلی را خاموش نکن**. اجرای دستی send از این Codespace و Actions دفتر checkpoint جدا دارند و ممکن است همان روز دوباره پیام بفرستند. ورود به پنل به معنی فعال‌شدن listener تلگرام نیست؛ listener را فقط طبق راهنمای workspace و پس از توقف نسخه‌های قبلی، جداگانه اجرا کن.

تنظیمات URL پروکسی HTTPS و secure cookie در `compose.codespaces.yaml` آماده شده است. خود رابط n8n روی HTTP داخلی کار می‌کند و لینک مرورگر HTTPS خصوصی GitHub است. endpoint داخلی bot-api هرگز به Ports اضافه نشود.

## چه چیزی تست شده است؟

تولید تنظیمات Codespaces، محافظت از secrets، دستورهای startup و Compose در CI اعتبارسنجی می‌شوند. ایجاد Codespace واقعی، ورود GitHub، دانلود تصاویر و ساخت حساب روی حساب تو هنوز تست end-to-end نشده‌اند. اگر ساخت محیط با محدودیت billing/سهمیه متوقف شد، باید از تنظیمات حساب GitHub آن را حل کنی؛ کد مخزن نمی‌تواند این محدودیت را دور بزند.
