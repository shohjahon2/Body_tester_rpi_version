"""
Admin kirishi — lokal (internetsiz) parol tekshiruvi.

Parol ochiq matnda saqlanmaydi: backend/admin_pin.json da PBKDF2-SHA256
hash + tuz (salt). Fayl gitignore'da. Fayl bo'lmasa DEFAULT_PIN bilan
yaratiladi — birinchi kirishdan keyin admin paneldan o'zgartiring.

Himoya:
  * 5 marta noto'g'ri -> 5 daqiqa bloklanadi
  * muvaffaqiyatli kirish -> tasodifiy token, 10 daqiqa (faqat xotirada;
    backend qayta yonsa — qaytadan kirish kerak)

Parolni terminaldan o'rnatish:
  ../venv/bin/python admin_auth.py set-pin
"""
import hashlib
import hmac
import json
import os
import secrets
import threading
import time

# Boshlang'ich parol backend/.env dagi ADMIN_DEFAULT_PIN dan olinadi (gitga tushmaydi).
DEFAULT_PIN = os.getenv("ADMIN_DEFAULT_PIN", "").strip() or "bodytester"
PIN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "admin_pin.json")
ITERATIONS = 200_000
MIN_LEN = 4
MAX_FAILS = 5
LOCK_SECONDS = 5 * 60
TOKEN_TTL = 10 * 60


def _hash(pin, salt, iterations=ITERATIONS):
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, iterations).hex()


class AdminAuth:
    def __init__(self, path=PIN_FILE):
        self.path = path
        self._lock = threading.Lock()
        self._fails = 0
        self._locked_until = 0.0
        self._tokens = {}
        if not os.path.exists(self.path):
            self._write(DEFAULT_PIN)

    def _write(self, pin):
        salt = secrets.token_bytes(16)
        data = {"salt": salt.hex(), "iterations": ITERATIONS, "hash": _hash(pin, salt)}
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def _check(self, pin):
        with open(self.path, encoding="utf-8") as f:
            data = json.load(f)
        got = _hash(pin or "", bytes.fromhex(data["salt"]), data.get("iterations", ITERATIONS))
        return hmac.compare_digest(got, data["hash"])

    def login(self, pin):
        """Qaytaradi: (token yoki None, xato matni yoki None)."""
        with self._lock:
            now = time.time()
            if now < self._locked_until:
                return None, "Bloklangan. %d soniyadan keyin urinib ko'ring" % (self._locked_until - now)
            if not self._check(pin):
                self._fails += 1
                if self._fails >= MAX_FAILS:
                    self._fails = 0
                    self._locked_until = now + LOCK_SECONDS
                    return None, "Ko'p noto'g'ri urinish — 5 daqiqaga bloklandi"
                return None, "Parol noto'g'ri (%d/%d)" % (self._fails, MAX_FAILS)
            self._fails = 0
            self._tokens = {t: exp for t, exp in self._tokens.items() if exp > now}
            token = secrets.token_urlsafe(24)
            self._tokens[token] = now + TOKEN_TTL
            return token, None

    def valid(self, token):
        with self._lock:
            exp = self._tokens.get(token or "")
            if not exp or exp < time.time():
                self._tokens.pop(token or "", None)
                return False
            self._tokens[token] = time.time() + TOKEN_TTL   # faol foydalanishda uzayadi
            return True

    def logout(self, token):
        with self._lock:
            self._tokens.pop(token or "", None)

    def change(self, old_pin, new_pin):
        """Qaytaradi: xato matni yoki None. Eski parol ham qayta so'raladi."""
        new_pin = (new_pin or "").strip()
        if len(new_pin) < MIN_LEN:
            return "Yangi parol kamida %d belgi bo'lsin" % MIN_LEN
        with self._lock:
            if not self._check(old_pin):
                return "Eski parol noto'g'ri"
            self._write(new_pin)
            self._tokens.clear()          # boshqa sessiyalar chiqib ketadi
        return None


if __name__ == "__main__":
    import getpass
    import sys
    if sys.argv[1:] == ["set-pin"]:
        p1 = getpass.getpass("Yangi parol: ")
        p2 = getpass.getpass("Yana bir marta: ")
        if p1 != p2 or len(p1) < MIN_LEN:
            sys.exit("Mos kelmadi yoki juda qisqa")
        AdminAuth()._write(p1)
        print("Saqlandi. Backend'ni qayta ishga tushirish shart emas.")
    else:
        print(__doc__)
