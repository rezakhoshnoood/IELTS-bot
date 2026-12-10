"""Encrypted owner override; never store a plaintext API key in SQLite or chat history."""
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from .ai import Tutor


class Credentials:
    def __init__(self, settings, store):
        self.settings, self.store = settings, store
        self.path = Path(settings.data_dir) / 'admin-vault.key'

    def _fernet(self, create=False):
        try:
            if not self.path.exists():
                if not create or self.store.get('coarena_key_encrypted'):
                    raise ValueError('کلید رمزگشایی سرور موجود نیست؛ backup را بازیابی کن.')
                fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                with os.fdopen(fd, 'wb') as handle:
                    handle.write(Fernet.generate_key())
                    handle.flush()
                    os.fsync(handle.fileno())
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, 'rb') as handle:
                os.fchmod(handle.fileno(), 0o600)
                key = handle.read()
            return Fernet(key)
        except (OSError, ValueError):
            raise ValueError('خواندن خزانهٔ خصوصی ممکن نشد؛ مجوزها و backup سرور را بررسی کن.') from None

    def save(self, key):
        if not 12 <= len(key) <= 512 or not key.isascii() or any(c.isspace() for c in key):
            raise ValueError('قالب کلید نامعتبر است؛ فقط کلید را بدون Bearer بفرست.')
        token = self._fernet(create=True).encrypt(key.encode()).decode()
        self.store.set('coarena_key_encrypted', token)

    def tutor(self):
        token = self.store.get('coarena_key_encrypted')
        if token:
            try:
                key = self._fernet().decrypt(token.encode()).decode()
            except (InvalidToken, UnicodeError, AttributeError):
                raise ValueError('خزانه قابل رمزگشایی نیست؛ کلید backup یا API را بازیابی کن.') from None
        else:
            key = self.settings.api_key
        return Tutor(key, self.settings.model, self.settings.base_url) if key else None

    def remove(self):
        self.store.set('coarena_key_encrypted', None)

    def source(self):
        if self.store.get('coarena_key_encrypted'):
            return 'خزانهٔ رمزگذاری‌شدهٔ ربات (اعتبار: تست کن)'
        return 'محیط سرور' if self.settings.api_key else 'تنظیم نشده'
