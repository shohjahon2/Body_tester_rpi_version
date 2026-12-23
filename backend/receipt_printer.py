"""Chek printeri HS-QR24, J16 (UART4, /dev/ttyAMA4, 9600 8N1, ESC/POS).

Logo sekin chiqadi, shuning uchun u OLDINDAN chop etiladi: chek kesilgandan
keyin darhol keyingi chekning logosi bosiladi. Bemor kelganda faqat matn
chiqadi — chek tepasida logo allaqachon turibdi.

Logo oldindan bosilganmi — LOGO_FLAG faylida saqlanadi (backend qayta
ishga tushsa ham logo ikki marta bosilmasin). Qog'oz almashtirilganda
/print-logo bilan qo'lda bosiladi.

QR kod faqat RECEIPT_QR_TEXT muhit o'zgaruvchisi berilganda chiqadi.
"""

import os
import threading
import time
from datetime import datetime

import serial

import health_advice
import receipt_logo

PORT = os.getenv("RECEIPT_PRINTER_PORT", "/dev/ttyAMA4")
BAUD = 9600
LOGO_FLAG = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".receipt_logo_ready")

# Qizdirish (ESC 7 n1 n2 n3): nuqtalar soni, qizdirish vaqti, oraliq.
# Logo uchun vaqt kattaroq — to'qroq chiqadi; matn uchun odatiy qiymat.
HEAT_LOGO = (7, int(os.getenv("RECEIPT_LOGO_HEAT", "200")), 40)
HEAT_TEXT = (7, 120, 40)

ESC_INIT = b"\x1b@"
ALIGN_LEFT = b"\x1ba\x00"
ALIGN_CENTER = b"\x1ba\x01"
BOLD_ON = b"\x1bE\x01"
BOLD_OFF = b"\x1bE\x00"
DOUBLE_ON = b"\x1d!\x11"
DOUBLE_OFF = b"\x1d!\x00"
CUT = b"\x1dV\x00"
LINE = b"-" * 32 + b"\n"

# (kalit, nomi, birligi) — chekdagi tartib
FIELDS = [
    ("temperature", "Harorat", "C"),
    ("weight", "Vazn", "kg"),
    ("height", "Bo'y", "sm"),
    ("oxygen", "SpO2", "%"),
    ("blood_pressure", "Qon bosimi", "mmHg"),
    ("pulse", "Puls", "/min"),
]

_lock = threading.Lock()
_last = {"key": None, "at": 0.0}
DUPLICATE_WINDOW = 20  # s — sahifa ikki marta ochilsa (StrictMode, yangilash) qayta chiqmasin


def _heat(n1, n2, n3):
    return b"\x1b7" + bytes([n1, n2, n3])


PAPER_DOTS = 384  # 58 mm qog'oz


def _centered_logo():
    """Rasmdagi bo'sh chetlarni kesib, logoni PAPER_DOTS kenglikda o'rtaga qo'yadi.

    Asl rasmda chap yarmi bo'sh — to'g'ridan-to'g'ri bosilsa logo o'ngga
    surilib chiqadi; printerning ESC a (tekislash) buyrug'iga ham suyanmaymiz.
    """
    w, h = receipt_logo.WIDTH, receipt_logo.HEIGHT
    src_bpr = (w + 7) // 8
    data = receipt_logo.DATA

    def on(x, y):
        return data[y * src_bpr + x // 8] & (0x80 >> (x % 8))

    cols = [x for x in range(w) if any(on(x, y) for y in range(h))]
    left, right = cols[0], cols[-1]
    pad = (PAPER_DOTS - (right - left + 1)) // 2

    out_bpr = PAPER_DOTS // 8
    out = bytearray(out_bpr * h)
    for y in range(h):
        for x in range(left, right + 1):
            if on(x, y):
                nx = pad + x - left
                out[y * out_bpr + nx // 8] |= 0x80 >> (nx % 8)
    return out_bpr, h, bytes(out)


_LOGO_BPR, _LOGO_H, _LOGO_DATA = _centered_logo()


def logo_bytes():
    raster = (b"\x1dv0\x00"
              + bytes([_LOGO_BPR % 256, _LOGO_BPR // 256, _LOGO_H % 256, _LOGO_H // 256])
              + _LOGO_DATA)
    return ESC_INIT + _heat(*HEAT_LOGO) + ALIGN_LEFT + raster + b"\n" + _heat(*HEAT_TEXT)


def _qr(text):
    data = text.encode("utf-8")
    n = len(data) + 3
    return (
        b"\x1d(k\x03\x001C\x06"                          # modul o'lchami 6
        + b"\x1d(k\x03\x001E\x31"                        # xato tuzatish M
        + b"\x1d(k" + bytes([n & 0xFF, n >> 8]) + b"1P0" + data
        + b"\x1d(k\x03\x001Q0"                           # chop etish
    )


def result_lines(values):
    """Faqat qiymati borlar: [('Harorat', '36.6 C'), ...]."""
    out = []
    for key, label, unit in FIELDS:
        v = values.get(key)
        if v in (None, "", "0", 0, "--"):
            continue
        out.append((label, f"{v} {unit}"))
    return out


def advice_values(values):
    """Chek so'rovidagi maydonlarni health_advice.assess() formatiga o'tkazadi."""
    sys_bp = dia_bp = None
    bp = str(values.get("blood_pressure") or "")
    if "/" in bp:
        sys_bp, _, dia_bp = bp.partition("/")
    return {"weight": values.get("weight"), "height": values.get("height"),
            "temperature": values.get("temperature"), "oxygen": values.get("oxygen"),
            "systolic": sys_bp, "diastolic": dia_bp, "pulse": values.get("pulse")}


def _ascii(text):
    return text.encode("ascii", "replace")


LINE_SPACING = b"\x1b3\x2a"   # ESC 3 n: qator oralig'i 42 nuqta (standart ~30) — o'qishga oson
LINE_SPACING_DEFAULT = b"\x1b2"
GAP = b"\x1bJ\x18"            # bo'limlar orasida qo'shimcha 24 nuqta bo'sh joy


def _lines(text):
    return b"".join(_ascii(l) + b"\n" for l in health_advice.wrap(text))


def advice_block(values):
    """Qisqa tavsiyalar: har ko'rsatkich — qalin sarlavha, har gap yangi qatordan."""
    result = health_advice.assess(advice_values(values), birth_date=values.get("birth_date"))
    if not result["items"]:
        return b""
    out = [ALIGN_CENTER, BOLD_ON, b"TAVSIYALAR\n", BOLD_OFF, ALIGN_LEFT, GAP]
    for item in result["items"]:
        head = (f"BMI {item['value']}: {item['cat']}" if item["key"] == "bmi"
                else f"{item['name']}: {item['cat']}")
        out += [BOLD_ON, _lines(head), BOLD_OFF]
        out += [_lines(sentence) for sentence in item["short"]]
        out.append(GAP)
    out += [BOLD_ON, _lines(health_advice.OVERALL_SHORT[result["level"]]), BOLD_OFF,
            _lines(health_advice.DISCLAIMER_SHORT),
            ALIGN_CENTER, LINE]
    return b"".join(out)


_CYR = dict(zip("абвгдезийклмнопрстуфхцыэюяёжчшщъьўқғҳ",
                ["a", "b", "v", "g", "d", "e", "z", "i", "y", "k", "l", "m", "n", "o", "p",
                 "r", "s", "t", "u", "f", "x", "ts", "i", "e", "yu", "ya", "yo", "j", "ch",
                 "sh", "sh", "'", "", "o'", "q", "g'", "h"]))


def _latin(text):
    """Printer faqat ASCII chiqaradi: o'zbek apostroflari va kirill harflari lotinga."""
    out = []
    for ch in text:
        if ch in "\u02bb\u02bc\u2018\u2019`":
            out.append("'")
        elif ch.lower() in _CYR:
            lat = _CYR[ch.lower()]
            out.append(lat.capitalize() if ch.isupper() else lat)
        else:
            out.append(ch)
    return "".join(out)


def greeting(name):
    """'Asadbek Urunov' -> "Asadbek, sizning ko'rsatkichlaringiz:" (ism ixtiyoriy)."""
    first = _latin(str(name or "")).strip().split()
    first = first[0][:20].capitalize() if first else ""
    if first.lower() in ("", "mehmon", "guest", "n/a"):
        return "Sizning ko'rsatkichlaringiz:"
    return f"{first}, sizning ko'rsatkichlaringiz:"


def build_body(values, now=None):
    """Logosiz chek: sarlavha, sana, natijalar, (QR), kesish."""
    now = now or datetime.now()
    lines = result_lines(values)
    if not lines:
        raise ValueError("chekka yoziladigan o'lchov yo'q")

    body = b"".join(
        f"{label}:".encode("ascii", "replace").ljust(14) + val.encode("ascii", "replace") + b"\n"
        for label, val in lines
    )
    qr_text = os.getenv("RECEIPT_QR_TEXT")

    return (
        ESC_INIT + _heat(*HEAT_TEXT) + LINE_SPACING
        + ALIGN_CENTER + BOLD_ON + DOUBLE_ON + b"BODY TESTER\n" + DOUBLE_OFF + BOLD_OFF
        + now.strftime("%d.%m.%Y  %H:%M").encode() + b"\n"
        + LINE
        + ALIGN_LEFT + BOLD_ON + _lines(greeting(values.get("name"))) + BOLD_OFF + GAP
        + body
        + ALIGN_CENTER + LINE
        + advice_block(values)
        + (_qr(qr_text) + b"\n" if qr_text else b"")
        + b"Salomat bo'ling!\n"
        + LINE_SPACING_DEFAULT + b"\n\n\n\n"
        + CUT
    )


def logo_ready():
    return os.path.exists(LOGO_FLAG)


def _set_logo_ready(ready):
    if ready:
        with open(LOGO_FLAG, "w") as f:
            f.write(datetime.now().isoformat())
    elif os.path.exists(LOGO_FLAG):
        os.remove(LOGO_FLAG)


def _write(ser, data):
    ser.write(data)
    ser.flush()


def print_logo():
    """Keyingi chek uchun logoni hozir bosadi (masalan qog'oz almashtirilganda)."""
    with _lock, serial.Serial(PORT, BAUD, timeout=1, write_timeout=30) as ser:
        _write(ser, logo_bytes())
        _set_logo_ready(True)


def print_receipt(values):
    """Qaytaradi: 'printed' yoki 'duplicate'. Xatoda istisno ko'taradi."""
    body = build_body(values)
    key = tuple(result_lines(values))
    with _lock:
        if key == _last["key"] and time.monotonic() - _last["at"] < DUPLICATE_WINDOW:
            return "duplicate"
        with serial.Serial(PORT, BAUD, timeout=1, write_timeout=30) as ser:
            if not logo_ready():
                _write(ser, logo_bytes())   # oldindan bosilmagan — hozir bosamiz
            _set_logo_ready(False)
            _write(ser, body)               # matn + kesish
            _last.update(key=key, at=time.monotonic())
            _write(ser, logo_bytes())       # keyingi chekning logosi
            _set_logo_ready(True)
    return "printed"
