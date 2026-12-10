# دسترسی از GitHub Codespaces

## مسیر پیشنهادی جدید: بدون Docker

خروجی `bash: docker: command not found` یعنی Docker در container فعلی نصب نیست. برای این حالت دیگر نیازی به تکرار دستور Docker نیست. **[راهنمای کامل اجرای مستقیم n8n](NATIVE.md)** را دنبال کن.

1. PR اصلاح را در main ادغام کن و کد Codespace را به‌روز کن؛ تغییرات محلی یا `.env` را حذف نکن.
2. اگر Codespace جدید می‌سازی: **Code → Codespaces → Create codespace on main**. تنظیم جدید Python و Node 22 را آماده می‌کند، نه Docker.
3. در ترمینال:

```bash
node --version
npm --version
python3 workspace/native.py doctor
python3 workspace/native.py install
python3 workspace/native.py start
```

4. نصب اولیه زمان می‌برد. بعد از start، ترمینال را باز نگه دار. در تب **Ports** لینک پورت **5678** را با Visibility=**Private** باز کن.
5. حساب مالک n8n را با ایمیل و رمز قوی انتخابی خودت بساز. رمز پیش‌فرض نداریم. توکن ربات برای بازشدن پنل لازم نیست.

اگر Node/npm موجود نیست، در Command Palette با Ctrl+Shift+P یا Cmd+Shift+P، **Codespaces: Rebuild Container** را بزن تا تنظیم جدید اعمال شود. قبل از rebuild از داده‌ها پشتیبان بگیر. اگر recovery mode باز شد، **View Creation Log** را بررسی کن؛ این مشکل با تکرار start حل نمی‌شود.

لینک واقعی پس از ساخت محیط و forward شدن پورت ایجاد می‌شود و معمولاً به شکل `https://CODESPACE-NAME-5678.app.github.dev` است. ساخت Codespace نیازمند مجوز و سهمیه/پرداخت حساب توست؛ مخزن نمی‌تواند محدودیت حساب را دور بزند.

## اتصال ربات

مراحل دقیق در [NATIVE.md](NATIVE.md#۵-اتصال-اختیاری-ربات--فقط-بعد-از-بازشدن-پنل) است. خلاصه:

- کلیدها را در فایل خصوصی `workspace/.env` یا **Codespaces secrets** قرار بده، نه در chat، issue یا export.
- Secrets مربوط به Actions خودکار به Codespaces منتقل نمی‌شوند.
- در ترمینال دوم، وابستگی‌های Python و bridge را اجرا کن؛ پورت خصوصی 8080 را forward نکن.
- workflowهای تبدیل‌شده در `data/n8n-native/workflows/` را import کن و Credential بخش Header Auth را تنظیم کن.
- اول تست AI و تلگرام را دستی اجرا کن. listener گفتگو خودکار روشن نمی‌شود.

## اگر عمداً مسیر Docker را می‌خواهی

Docker همچنان روی VPS یا محیطی که واقعاً Docker دارد پشتیبانی می‌شود: [راهنمای Docker](README.md). helper قدیمی را فقط وقتی به‌کار ببر که این دستورها کار می‌کنند:

```bash
docker --version
docker compose version
docker info
python3 workspace/codespaces.py doctor
python3 workspace/codespaces.py start
```

Docker و native دیتابیس/volume متفاوت دارند؛ حساب‌ها و گردش‌کارهای قبلی خودکار منتقل نمی‌شوند. بین روش‌ها بدون backup سوییچ نکن.

## زمان‌بندی و ماندگاری

Codespaces با بی‌کاری stop می‌شود؛ هاست شبانه‌روزی نیست. **ارسال روزانه Actions را خاموش نکن** و زمان‌بندی n8n موقت را فعال نکن، مگر آگاهانه زمان‌بند اصلی را منتقل کرده باشی. ارسال دستی از Codespace می‌تواند همان درس فرستاده‌شده در Actions را تکرار کند، چون checkpointها جدا هستند.

پوشهٔ `data/n8n-native/` و کلیدهای رمزگذاری را خصوصی و با backup امن نگه دار. حذف Codespace یا rebuild ممکن است داده‌ها را از بین ببرد. اجرای پنل به معنی تأیید دسترسی واقعی کلید Coarena، اجرای listener یا سلامت زمان‌بند نیست.
