"""
Qurilma seriyasi va secret'ini admin paneldan almashtirish.

Qiymatlar backend/.env da saqlanadi (gitignore'da, 0600). Yozish atomik:
vaqtinchalik fayl + os.replace, eski fayl .env.bak ga ko'chiriladi.
Secret hech qachon javobda yoki logda to'liq ko'rsatilmaydi.
"""
import os
import re
from urllib.parse import urlsplit

ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")

SERIAL_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
SECRET_RE = re.compile(r"^[A-Za-z0-9._~+/=-]{8,256}$")


def mask_secret(secret):
    if not secret:
        return None
    return secret[:4] + "…" + secret[-4:] if len(secret) > 10 else "…"


def normalize_url(url):
    """Server manzili (Base URL) ni tekshiradi. Qaytaradi: (url, xato).
    Endpointlar o'zgarmaydi — ularning yo'li (/clinic/...) shu manzilga
    qo'shiladi, shuning uchun manzil odatda .../api bilan tugaydi."""
    url = (url or "").strip().rstrip("/")
    try:
        parts = urlsplit(url)
    except ValueError:
        parts = None
    if (parts is None or parts.scheme not in ("https", "http") or not parts.hostname
            or parts.query or parts.fragment or re.search(r"\s", url) or len(url) > 200):
        return None, "Manzil noto'g'ri: masalan https://server.uz/api"
    return url, None


def validate(serial, secret):
    """Xato matnini yoki None qaytaradi."""
    if not SERIAL_RE.match(serial or ""):
        return "Seriya noto'g'ri: faqat harf, raqam, '-', '_', '.' (1–64 belgi)"
    if not SECRET_RE.match(secret or ""):
        return "Secret noto'g'ri: bo'sh joysiz, kamida 8 belgi"
    return None


def read_env(path=ENV_PATH):
    values = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s and not s.startswith("#") and "=" in s:
                    k, _, v = s.partition("=")
                    values[k.strip()] = v.strip()
    except FileNotFoundError:
        pass
    return values


def write_env(updates, path=ENV_PATH):
    """`updates` dagi kalitlarni almashtiradi (yo'q bo'lsa oxiriga qo'shadi),
    qolgan qatorlar va izohlar o'zgarmaydi."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        lines = []
    left = dict(updates)
    out = []
    for line in lines:
        s = line.strip()
        key = s.partition("=")[0].strip() if "=" in s and not s.startswith("#") else None
        if key in left:
            out.append(f"{key}={left.pop(key)}")
        else:
            out.append(line)
    out.extend(f"{k}={v}" for k, v in left.items())

    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    os.chmod(tmp, 0o600)
    if os.path.exists(path):
        bak = path + ".bak"
        with open(path, "rb") as src, open(bak, "wb") as dst:
            dst.write(src.read())
        os.chmod(bak, 0o600)
    os.replace(tmp, path)
