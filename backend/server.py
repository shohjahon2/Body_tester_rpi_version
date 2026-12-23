import base64
import serial
import time
import os
import logging
import statistics
import uvicorn
import numpy as np
import requests
import threading
from typing import Optional
from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from smbus2 import SMBus
from collections import deque
from hx711_weight_sensor import HX711
from bill_acceptor import BillAcceptor

import bodytester_api as bt
import face_cache
import face_recognition
import photo_upload
import admin_auth
import device_config
import subprocess
import receipt_printer
import health_advice


def _load_dotenv():
    """.env faylini (bo'lsa) os.environ ga yuklaydi. Maxfiy kalitlar
    kodga yozilmasligi uchun — yangi pip bog'liqlik qo'shmaslik uchun
    o'zimiz o'qiymiz."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                os.environ.setdefault(key.strip(), value.strip())
    except FileNotFoundError:
        pass


_load_dotenv()

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bodytester.server")

# --- PINLAR (CM5IO plata, plata/CM5_GPIO.kicad_sch) ---
# Bo'y      J10  UART2  GPIO4 TX / GPIO5 RX   -> /dev/ttyAMA2  (dtoverlay=uart2)
# Bosim     J13  UART3  GPIO8 TX / GPIO9 RX   -> /dev/ttyAMA3  (dtoverlay=uart3)
# Printer   J16  UART4  GPIO12 TX / GPIO13 RX -> /dev/ttyAMA4  (dtoverlay=uart4)
# Vazn      J19  HX711  CLK GPIO3, DAT GPIO2  -> /dev/gpiochip0  (2026-11-17 qayta ulangan, U6 chetlab)
# Harorat   J6   I2C3   SDA GPIO6, SCL GPIO7  -> /dev/i2c-3    (dtoverlay=i2c3-pi5)
# SpO2      J8   I2C1   SDA GPIO10, SCL GPIO11 -> /dev/i2c-1   (dtoverlay=i2c1-pi5,pins_10_11)
# NV10      J18  PC817 orqali GPIO15 (ichki pull-up)            -> bill_acceptor.py
# To'liq sxema: PLATA.md
# DIQQAT: dtparam=i2c_arm=on YOQILMASIN — u I2C1 ni GPIO2/3 ga qo'yadi, u yerda HX711.
HEIGHT_PORT = "/dev/ttyAMA2"
BP_PORT = "/dev/ttyAMA3"
HX711_CHIP = "/dev/gpiochip0"
HX711_DAT = 2
HX711_CLK = 3
I2C_TEMP_BUS = 3
I2C_OX_BUS = 1

# --- НАСТРОЙКИ ---
MAX_DISTANCE = 2063  # mm, datchik balandligi; 2026-12-16 kalibrovka: 187 sm odam -> 193 mm (eski 2000)
ADDR_OX = 0x57
FINGER_THRESHOLD = 5000
S, E = b'\x02', b'\x03'
CMDS = {
    'send': S + b'22;;DA' + E + S + b'01;;D7' + E,
    'stat': S + b'18;;DF' + E
}

# Глобальные переменные
bp_cache = {"systolic": "0", "diastolic": "0", "pulse": "0"}
raw_accumulator = ""
spo2_history = deque(maxlen=10)
last_valid_spo2 = "--"

# --- ИНИЦИАЛИЗАЦИЯ ОБОРУДОВАНИЯ ---
# Har bir qurilma alohida: bittasi ochilmasa, qolganlari ishlayveradi.
ser_height = ser_bp = hx = None
try:
    ser_height = serial.Serial(HEIGHT_PORT, 9600, timeout=1)   # Рост (J10)
    print("✅ Bo'y o'lchagich porti ochildi")
except Exception as e:
    print(f"❌ Bo'y o'lchagich ({HEIGHT_PORT}): {e}")
try:
    ser_bp = serial.Serial(BP_PORT, 4800, timeout=0.1)          # Давление (J13)
    print("✅ Tonometr porti ochildi")
except Exception as e:
    print(f"❌ Tonometr ({BP_PORT}): {e}")
ZERO_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hx711_zero.txt")
hx = None
try:
    hx = HX711(dat_pin=HX711_DAT, clk_pin=HX711_CLK, chip_path=HX711_CHIP, factor=17140.0)  # Весы (J19); 2026-12-15 kalibrovka: aniq 5 kg yuk, raw 98797 -> 184500; eski 14930
    hx.tare()
    # Saqlangan nol (bo'sh tarozi). Ishga tushishda tarozida kimdir tursa,
    # yangi tare noto'g'ri bo'ladi (2026-12-15: -85 kg holati) — bunday
    # holda saqlangan nol ishlatiladi. Yangi tare saqlangan noldan
    # ZERO_MAX_DRIFT_KG gacha farq qilsa — bo'sh deb hisoblanib, saqlanadi.
    ZERO_MAX_DRIFT_KG = 1.5
    try:
        saved_zero = int(open(ZERO_FILE).read().strip())
    except (OSError, ValueError):
        saved_zero = None
    drift_kg = None if saved_zero is None else (hx.offset - saved_zero) / hx.factor
    if drift_kg is not None and abs(drift_kg) > ZERO_MAX_DRIFT_KG:
        print(f"⚠️ Tarozi ishga tushishda bo'sh emas ({drift_kg:+.1f} kg) — saqlangan nol ishlatildi")
        hx.offset = saved_zero
    else:
        with open(ZERO_FILE, "w") as f:
            f.write(str(hx.offset))
    print("✅ Tarozi tayyor")
except Exception as e:
    print(f"❌ Tarozi (HX711): {e}")

# Kupyura qabul qiluvchi (J18, GPIO15)
try:
    bills = BillAcceptor()
except Exception as e:
    bills = None
    print(f"❌ NV10 (GPIO15): {e}")

# I2C: harorat (J6) va kislorod (J8) alohida shinalarda
try:
    bus_temp = SMBus(I2C_TEMP_BUS)
except Exception as e:
    print(f"❌ I2C-{I2C_TEMP_BUS} (harorat): {e}")
try:
    bus_ox = SMBus(I2C_OX_BUS)
except Exception as e:
    print(f"❌ I2C-{I2C_OX_BUS} (SpO2): {e}")

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================
# BODYTESTER — backend'ga yuborish
# ============================================================
# Sozlama muhit o'zgaruvchilaridan (secret kodda YO'Q):
#   BODYTESTER_SERIAL, BODYTESTER_SECRET, BODYTESTER_API_URL
#   BODYTESTER_QUEUE_PATH — yuborilmagan o'lchovlar fayli
#
# Sozlanmagan bo'lsa sensorlar odatdagidek ishlayveradi, faqat /submit
# 503 qaytaradi.

session = bt.SessionCache()
api_client, api_config_error = bt.client_from_env()

QUEUE_PATH = os.getenv(
    "BODYTESTER_QUEUE_PATH",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "pending_measurements.json"),
)
measurement_queue = bt.MeasurementQueue(api_client, QUEUE_PATH) if api_client else None

# Bemor rasmi navbati ("bemor rasmini yuborish" hujjati) — diskda.
PHOTO_QUEUE_DIR = os.getenv(
    "BODYTESTER_PHOTO_QUEUE_DIR",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "photo_queue"),
)
photo_queue = photo_upload.PhotoQueue(api_client, PHOTO_QUEUE_DIR) if api_client else None
frames = photo_upload.FrameStore()

# --- Yuz keshi (Kiosk API qo'llanmasi, 5-bo'lim) ---
# Kesh mavjud bo'lmagan client bilan ham ishlaydi (bo'sh qoladi, find_match
# doim None qaytaradi) — shuning uchun sozlanmagan holatda ham xavfsiz.
FACE_CACHE_PATH = os.getenv(
    "BODYTESTER_FACE_CACHE_PATH",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "face_cache.sqlite3"),
)
cache = face_cache.FaceCache(FACE_CACHE_PATH)

if api_client:
    api_client.on_token_401 = cache.clear
    api_client.on_new_token = lambda: face_cache.sync(api_client, cache, bt.MODEL_VERSION)
    api_client.on_patient_not_found = lambda pid: (
        cache.remove(pid),
        face_cache.sync(api_client, cache, bt.MODEL_VERSION),
    )
    face_cache.start_sync_worker(api_client, cache, bt.MODEL_VERSION)

if api_config_error:
    print(f"⚠️ Backend'ga yuborish o'chiq: {api_config_error}")
else:
    print(f"✅ Backend: {api_client.base_url} (qurilma {api_client.serial_number})")


# --- ЛОГИКА ДАВЛЕНИЯ (ФОНОВЫЙ ПОТОК) ---
#
# UN300C kadrlari STX(0x02) ... ETX(0x03) orasida keladi (haqiqiy yozuvdan):
#   "143C0S3"                                  — manjetadagi joriy bosim
#   "999"                                      — o'lchov tugadi -> 18;;DF so'raladi
#   "S1;A0;C00;M03;P116083096;R072;T    ;;01"  — natija
#      P: SYS(3) DIA(3) MAP(3), R: puls, M: holat kodi (00/03 = norma)
# Natija kadri 2 bo'lakda keladi, shuning uchun ETX gacha buferda yig'iladi.

BP_OK_CODES = {"00", "03"}


def parse_bp_result(text):
    """'S...;M03;P116083096;R072;...' -> (sys, dia, pulse, code) yoki None."""
    fields = {}
    for part in text.split(";"):
        if part:
            fields.setdefault(part[0], part[1:])
    p, r = fields.get("P", ""), fields.get("R", "").strip()
    if len(p) < 6 or not p[:6].isdigit() or not r.isdigit():
        return None
    return int(p[0:3]), int(p[3:6]), int(r), fields.get("M", "")[:2]


def handle_bp_frame(text):
    global bp_cache
    if text.startswith("999"):
        ser_bp.write(CMDS['stat'])
        return
    if not (text.startswith("S") and ";P" in text):
        return  # manjeta bosimi va boshqa kadrlar
    parsed = parse_bp_result(text)
    if parsed is None:
        print(f"⚠️ Tonometr natijasini o'qib bo'lmadi: {text!r}")
        bp_cache = {**bp_cache, "error": "parse"}   # frontend qayta urinadi
        return
    sys_val, dia, pulse, code = parsed
    if code not in BP_OK_CODES:
        print(f"⚠️ Tonometr xato kodi M{code}: {text!r}")
        bp_cache = {**bp_cache, "error": f"M{code}"}  # masalan M06 — manjeta taqilmagan
        return
    bp_cache = {"systolic": str(sys_val), "diastolic": str(dia), "pulse": str(pulse)}
    print(f"✅ ДАННЫЕ ПОЛУЧЕНЫ: {bp_cache}")

    # BODYTESTER: joriy bemor sessiyasiga
    session.put("systolic_bp", bp_cache["systolic"])
    session.put("diastolic_bp", bp_cache["diastolic"])
    session.put("heart_rate", bp_cache["pulse"])


def bp_background_listener():
    print("👂 Слушатель тонометра запущен...")
    buf = bytearray()
    while True:
        try:
            chunk = ser_bp.read(ser_bp.in_waiting or 1)
            if not chunk:
                continue
            buf += chunk
            while b"\x03" in buf:
                end = buf.index(b"\x03")
                frame = bytes(buf[:end])
                del buf[:end + 1]
                start = frame.rfind(b"\x02")
                if start == -1:
                    continue  # boshi yo'qolgan kadr
                handle_bp_frame(frame[start + 1:].decode("ascii", "ignore").strip())
            if len(buf) > 512:
                del buf[:-64]  # ETX kelmasa bufer cheksiz o'smasin
        except Exception as e:
            print(f"BP Thread Error: {e}")
            time.sleep(1)

@app.on_event("startup")
async def startup_event():
    print("🚀 Запуск фоновых потоков...")
    # Запуск потока давления
    if ser_bp is not None:
        threading.Thread(target=bp_background_listener, daemon=True).start()
    # BODYTESTER: yuborilmagan o'lchovlarni internet qaytganda yuborish
    if measurement_queue is not None:
        measurement_queue.start_worker(interval=30)
    if photo_queue is not None:
        photo_queue.start_worker()
    # Yuz tanish modelini oldindan yuklash — birinchi bemor kutmasin
    if api_client is not None:
        threading.Thread(target=face_recognition.warm_up, daemon=True).start()

# --- ЭНДПОИНТЫ ---

# --- Bo'y (J10) va vazn (J19) ---
# Datchiklar fonda so'ralmaydi — faqat o'lchov sahifasi so'raganda o'qiladi.
HW_SAMPLES = 10
HW_INTERVAL = 0.3  # s, o'lchovlar orasida
HW_MAX_SECONDS = 10  # javob bermayotgan datchik sahifani kuttirib qo'ymasin
HEIGHT_REQ = bytes([0x55, 0xAA, 0x01, 0x01, (0x55 + 0xAA + 0x01 + 0x01) & 0xFF])


def read_distance_mm():
    """Ultratovush datchigidan bitta masofa (mm). Javob yo'q, checksum xato
    yoki 0 (aks-sado ushlanmadi) bo'lsa — None."""
    ser_height.reset_input_buffer()
    ser_height.write(HEIGHT_REQ)
    ser_height.flush()
    time.sleep(0.1)
    d = ser_height.read(ser_height.in_waiting or 7)
    j = d.find(b"\x55\xaa")
    if j < 0 or len(d) < j + 7 or (sum(d[j:j + 6]) & 0xFF) != d[j + 6]:
        return None
    mm = (d[j + 4] << 8) | d[j + 5]
    return mm or None


def height_from_mm(mm):
    """Masofadan bo'y (sm): datchik MAX_DISTANCE mm balandlikda, pastga qaragan."""
    h = (MAX_DISTANCE - mm) / 10
    return h if h >= 10 else None  # datchik odamni emas, polni/shiftni ko'ryapti


def read_weight_kg():
    """HX711 dan bitta vazn (kg). HX711 javob bermasa — None."""
    raw = hx.read_raw(timeout_s=0.15)  # HX711 ~10 marta/s o'lchaydi
    if raw is None:
        return None
    return (raw - hx.offset) / hx.factor


@app.get("/weight")
def get_weight():
    """Bitta joriy qiymat (diagnostika). Sessiyaga yozilmaydi."""
    try:
        w = read_weight_kg()
        return {"weight": round(w, 2) if w is not None else 0.0}
    except Exception:
        return {"weight": 0.0}


@app.get("/height")
def get_height_api():
    """Bitta joriy qiymat (diagnostika). Sessiyaga yozilmaydi."""
    try:
        mm = read_distance_mm()
        h = height_from_mm(mm) if mm else None
        return {"height": round(h, 1) if h is not None else 0}
    except Exception:
        return {"height": 0}


@app.get("/weight-height/measure")
def measure_weight_height():
    """Vazn va bo'yni 10 martadan o'lchab, o'rtachasini qaytaradi va sessiyaga yozadi.

    Yaroqsiz o'qishlar tashlab yuboriladi; 30 urinish yoki HW_MAX_SECONDS ichida
    10 ta yaroqli qiymat yig'ilmagan ko'rsatkich null qaytadi. Ikkalasi ham bo'lmasa — 503.
    """
    heights, weights = [], []
    deadline = time.monotonic() + HW_MAX_SECONDS
    for _ in range(HW_SAMPLES * 3):
        if time.monotonic() > deadline:
            break
        if len(heights) >= HW_SAMPLES and len(weights) >= HW_SAMPLES:
            break
        if ser_height is not None and len(heights) < HW_SAMPLES:
            try:
                mm = read_distance_mm()
                h = height_from_mm(mm) if mm else None
                if h is not None:
                    heights.append(h)
            except Exception as e:
                log.warning("Bo'y o'qilmadi: %s", e)
        if hx is not None and len(weights) < HW_SAMPLES:
            try:
                w = read_weight_kg()
                if w is not None:
                    weights.append(w)
            except Exception as e:
                log.warning("Vazn o'qilmadi: %s", e)
        time.sleep(HW_INTERVAL)

    height = round(statistics.mean(heights), 1) if len(heights) >= HW_SAMPLES else None
    weight = round(statistics.mean(weights), 1) if len(weights) >= HW_SAMPLES else None
    if weight is not None and weight < 0.5:
        weight = None  # tarozida hech kim yo'q

    # BODYTESTER: yaroqliligi yuborishda tekshiriladi
    if height is not None:
        session.put("height_cm", height)
    if weight is not None:
        session.put("weight_kg", weight)

    body = {"height": height, "weight": weight,
            "height_samples": len(heights), "weight_samples": len(weights)}
    if height is None and weight is None:
        return JSONResponse(status_code=503, content={**body, "detail": "Bo'y va vazn o'lchanmadi"})
    return body



def _read_mlx(reg):
    data = bus_temp.read_word_data(0x5a, reg)
    if data & 0x8000:  # MLX90614 xato bayrog'i
        raise IOError(f"MLX90614 xato bayrog'i (reg 0x{reg:02x})")
    return (data * 0.02) - 273.15


def read_object_temp():
    """MLX90614 obyekt harorati (°C). I2C xatosida istisno ko'taradi."""
    return _read_mlx(0x07)


def read_ambient_temp():
    """MLX90614 datchikning o'z (xona) harorati (°C)."""
    return _read_mlx(0x06)


@app.get("/temperature")
def get_temperature():
    """Bitta joriy qiymat (diagnostika uchun). Sessiyaga yozilmaydi —
    bemor uchun o'lchov /temperature/measure orqali olinadi."""
    try:
        return {"temperature": round(read_object_temp(), 2),
                "ambient": round(read_ambient_temp(), 2)}
    except Exception:
        return {"temperature": 0}


# MLX90614 peshona TERISI haroratini o'lchaydi (odatda 33-35 °C), tana
# (ichki) harorati emas. Ilgari xom qiymat to'g'ridan-to'g'ri ko'rsatilardi
# va peshona yaqinligi tekshirilmasdi — odam hali yaqinlashmasdan xona
# yoki shift harorati (17-30 °C) "tana harorati" bo'lib chiqardi.
#
# Endi: 1) faqat peshona aniqlangan (obyekt >= TEMP_SKIN_MIN) o'qishlar
# olinadi; 2) eng issiq (eng yaqin) o'qishlar o'rtachasi olinadi;
# 3) teri -> tana tuzatmasi: tana = teri + K*(teri - xona) + OFFSET.
# K va OFFSET haqiqiy termometr bilan solishtirib .env da sozlanadi.
TEMP_SAMPLES = 10
TEMP_INTERVAL = 0.2        # s, o'lchovlar orasida
TEMP_WAIT_SECONDS = 8.0    # peshona yaqinlashishini kutish
TEMP_SKIN_MIN = float(os.getenv("BODYTESTER_TEMP_SKIN_MIN", "30.0"))
TEMP_K = float(os.getenv("BODYTESTER_TEMP_K", "0.2"))
TEMP_OFFSET = float(os.getenv("BODYTESTER_TEMP_OFFSET", "0.0"))
TEMP_BODY_RANGE = (34.0, 42.5)  # bundan tashqari — o'lchov noto'g'ri


def skin_to_body(skin, ambient):
    return skin + TEMP_K * max(0.0, skin - ambient) + TEMP_OFFSET


@app.get("/temperature/measure")
def measure_temperature():
    """Peshona yaqinlashishini kutib, TEMP_SAMPLES ta o'qish oladi va
    tana haroratini hisoblab sessiyaga yozadi.

    Peshona TEMP_WAIT_SECONDS ichida aniqlanmasa yoki natija
    TEMP_BODY_RANGE dan tashqarida bo'lsa — 503 (frontend qayta urinadi).
    """
    skins, ambients, raw = [], [], []
    deadline = time.monotonic() + TEMP_WAIT_SECONDS + TEMP_SAMPLES * TEMP_INTERVAL
    while len(skins) < TEMP_SAMPLES and time.monotonic() < deadline:
        try:
            t = read_object_temp()
            raw.append(round(t, 2))
            if TEMP_SKIN_MIN <= t < 43:
                skins.append(t)
                ambients.append(read_ambient_temp())
        except Exception as e:
            log.warning("Harorat o'qilmadi: %s", e)
        time.sleep(TEMP_INTERVAL)

    if len(skins) < TEMP_SAMPLES:
        log.info("Harorat: peshona aniqlanmadi (xom: %s)", raw[-10:])
        return JSONResponse(status_code=503, content={
            "detail": "Peshona datchikka yaqin emas", "samples": len(skins)})

    top = sorted(skins)[len(skins) // 2:]          # eng issiq yarmi
    skin = statistics.mean(top)
    ambient = statistics.median(ambients)
    temp = round(skin_to_body(skin, ambient), 1)
    log.info("Harorat: teri %.2f, xona %.2f -> tana %.1f", skin, ambient, temp)
    if not TEMP_BODY_RANGE[0] <= temp <= TEMP_BODY_RANGE[1]:
        return JSONResponse(status_code=503, content={
            "detail": "Harorat noto'g'ri o'lchandi", "temperature": temp})

    # BODYTESTER: yaroqliligi yuborishda tekshiriladi (20..45 °C)
    session.put("temperature_c", temp)
    return {"temperature": temp, "skin": round(skin, 2), "ambient": round(ambient, 2),
            "samples": [round(x, 2) for x in skins]}

@app.get("/start-bp")
def start_bp():
    if ser_bp is None:
        return JSONResponse(status_code=503, content={"detail": "Tonometr porti ochilmagan"})
    global bp_cache, raw_accumulator
    bp_cache = {"systolic": "0", "diastolic": "0", "pulse": "0"}
    raw_accumulator = ""
    # BODYTESTER: yangi o'lchov boshlandi — eskisi yuborilmasin
    session.put("systolic_bp", None)
    session.put("diastolic_bp", None)
    session.put("heart_rate", None)
    ser_bp.reset_input_buffer()
    ser_bp.write(CMDS['send'])
    return {"status": "started"}

@app.get("/blood-pressure")
def get_bp():
    print(bp_cache)
    return bp_cache

@app.post("/oxygen/reset")
def reset_oxygen():
    global last_valid_spo2
    spo2_history.clear()
    last_valid_spo2 = "--"
    # BODYTESTER: yangi o'lchov boshlandi — eskisi yuborilmasin
    session.put("spO2", None)
    return {"status": "reset"}

# --- ИНИЦИАЛИЗАЦИЯ КИСЛОРОДА ---
def init_oxygen():
    try:
        # Сброс (Reset)
        bus_ox.write_byte_data(ADDR_OX, 0x06, 0x40)
        time.sleep(0.1)

        # Очистка FIFO (Важно!)
        bus_ox.write_byte_data(ADDR_OX, 0x02, 0x00)
        bus_ox.write_byte_data(ADDR_OX, 0x03, 0x00)
        bus_ox.write_byte_data(ADDR_OX, 0x04, 0x00)

        # Настройки режима
        bus_ox.write_byte_data(ADDR_OX, 0x06, 0x03)  # SpO2 mode
        bus_ox.write_byte_data(ADDR_OX, 0x07, 0x27)  # SpO2 Config
        bus_ox.write_byte_data(ADDR_OX, 0x09, 0x7F)  # Ток светодиодов
        print("✅ Датчик кислорода настроен")
    except Exception as e:
        print(f"❌ Ошибка настройки SpO2: {e}")

init_oxygen()

# --- ОБНОВЛЕННЫЙ ЭНДПОИНТ ---
@app.get("/oxygen")
def get_oxygen():
    global last_valid_spo2
    try:
        # 1. Если мы уже собрали 10 измерений, просто отдаем результат
        if len(spo2_history) >= 10:
            session.put("spO2", last_valid_spo2)   # BODYTESTER
            return {
                "status": "completed",
                "progress": 10,
                "oxygen": last_valid_spo2
            }

        # 2. Проверка наличия пальца (чтение текущего состояния)
        data = bus_ox.read_i2c_block_data(ADDR_OX, 0x05, 4)
        ir = (data[0] << 8) | data[1]

        if ir < FINGER_THRESHOLD:
            spo2_history.clear() # Сбрасываем прогресс, если палец убрали
            last_valid_spo2 = "--"
            return {"status": "waiting", "progress": 0, "oxygen": "--"}

        # 3. Чтение пачки данных (одна итерация измерения)
        ir_buf, red_buf = [], []
        for _ in range(50):
            d = bus_ox.read_i2c_block_data(ADDR_OX, 0x05, 4)
            ir_buf.append((d[0] << 8) | d[1])
            red_buf.append((d[2] << 8) | d[3])
            time.sleep(0.01)

        ir_np = np.array(ir_buf)
        red_np = np.array(red_buf)

        ir_dc, red_dc = np.mean(ir_np), np.mean(red_np)
        ir_ac, red_ac = np.std(ir_np), np.std(red_np)

        # 4. Расчет одного замера
        if ir_dc > 0 and ir_ac > 5:
            R = (red_ac / red_dc) / (ir_ac / ir_dc)
            spo2_val = 110 - 25 * R
            final_val = max(90, min(100, spo2_val))

            # Добавляем в историю
            spo2_history.append(final_val)

            # Обновляем текущее среднее
            current_avg = sum(spo2_history) / len(spo2_history)
            last_valid_spo2 = str(round(current_avg, 1))

        # 5. Возвращаем текущий статус
        progress = len(spo2_history)
        if progress >= 10:
            session.put("spO2", last_valid_spo2)   # BODYTESTER
            return {"status": "completed", "progress": 10, "oxygen": last_valid_spo2}
        else:
            return {"status": "measuring", "progress": progress, "oxygen": "--"}

    except Exception as e:
        print(f"Oxygen Error: {e}")
        init_oxygen() # Перезагрузка датчика при сбое I2C
        return {"status": "error", "oxygen": "--"}


# ============================================================
# BODYTESTER — sessiya va yuborish endpointlari
# ============================================================

class SubmitRequest(BaseModel):
    patient_id: int
    recommendation: Optional[str] = None
    birth_date: Optional[str] = None      # "YYYY-MM-DD" — tavsiyada yosh hisobga olinadi


class SavePhotoRequest(BaseModel):
    photo: str            # data:image/png;base64,... ko'rinishidagi rasm
    name: Optional[str] = None


PHOTOS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "photos")


def _persist_photo(photo_data_url, name):
    """Base64 rasmni backend/photos/ ga yozadi. Qaytaradi: fayl nomi."""
    header, _, b64data = photo_data_url.partition(",")
    raw = base64.b64decode(b64data or header)
    ext = "jpg" if "jpeg" in header or "jpg" in header else "png"

    os.makedirs(PHOTOS_DIR, exist_ok=True)
    safe_name = "".join(c for c in (name or "guest") if c.isalnum() or c in "-_") or "guest"
    filename = f"{int(time.time())}_{safe_name}.{ext}"
    with open(os.path.join(PHOTOS_DIR, filename), "wb") as f:
        f.write(raw)
    return filename


@app.post("/save-photo")
def save_photo(req: SavePhotoRequest):
    """Rasmni diskka saqlaydi (umumiy yordamchi vosita, yozuv uchun)."""
    try:
        filename = _persist_photo(req.photo, req.name)
    except (ValueError, TypeError) as e:
        return JSONResponse(status_code=400, content={"detail": f"Rasmni o'qib bo'lmadi: {e}"})
    return {"status": "saved", "filename": filename}


# ------------------------------------------------------------ yuz tanish
# Kiosk API qo'llanmasi, 2- va 3-bo'lim: rasmdan ArcFace vektor hisoblanadi,
# so'ng identify/enroll bilan bemor patient_id'i olinadi.

class FaceIdentifyRequest(BaseModel):
    photo: str
    name: Optional[str] = None


class FaceEnrollRequest(BaseModel):
    embedding: list
    frame_id: Optional[str] = None   # /face/identify bergan kadr — rasm uchun
    quality_score: Optional[float] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    gender: Optional[str] = None
    birth_date: Optional[str] = None  # kalendardan ISO 8601, masalan "1992-05-17"
    phone_number: Optional[str] = None


@app.post("/face/identify")
def face_identify(req: FaceIdentifyRequest):
    """
    Kiosk API qo'llanmasi, 3-bo'lim: avval lokal keshdan qidiriladi
    (serverga so'rovsiz), faqat topilmasa yoki noaniq bo'lsa server
    chaqiriladi. Kamera doimiy skanerlaydi — bo'sh kadr ("no_face")
    diskka yozilmaydi, aks holda fotolar papkasi to'lib ketadi.
    """
    if api_client is None:
        return {"status": "not_configured"}

    try:
        result = face_recognition.embed_photo(req.photo)
    except Exception as e:
        log.exception("Yuz embeddingini hisoblashda xato")
        return {"status": "error", "detail": str(e)}

    if result is None:
        return {"status": "no_face"}
    embedding, quality_score = result

    try:
        _persist_photo(req.photo, req.name)
    except (ValueError, TypeError) as e:
        log.warning("Rasmni saqlab bo'lmadi: %s", e)

    # Shu kadrning o'zi bemor rasmi bo'ladi (hujjat, 3-bo'lim, 2-qadam).
    # Darhol yuborilmaydi — bemor tasdiqlaganda (/face/photo) yoki
    # enroll'dan keyin, frame_id orqali.
    try:
        jpeg = photo_upload.prepare_jpeg(photo_upload.data_url_to_bytes(req.photo))
    except Exception as e:
        log.warning("Kadrni JPEG qilib bo'lmadi: %s", e)
        jpeg = None

    def keep_frame(patient_id, has_photo):
        if jpeg is None or photo_queue is None:
            return None
        return frames.put(jpeg, patient_id=patient_id, has_photo=has_photo,
                          embedding=embedding)

    local = cache.find_match(embedding)
    if local is not None:
        patient_id, similarity, name = local
        resp = {"status": "found", "patient_id": patient_id,
                "similarity": similarity, "source": "cache",
                "embedding": embedding, "quality_score": quality_score}
        if name:
            resp["name"] = name
        has_photo = photo_queue.known_has_photo(patient_id) if photo_queue else None
        resp["frame_id"] = keep_frame(patient_id, has_photo)
        return resp

    try:
        identify_result = api_client.identify(embedding)
    except (bt.ApiError, requests.RequestException) as e:
        return {"status": "error", "detail": str(e)}

    # Embedding/quality_score har doim qo'shiladi (status qandayligidan
    # qat'i nazar) — "found" bo'lsa ham UI "bu men emasman" deb rad
    # etganda, xuddi shu vektor bilan yangi bemor sifatida ro'yxatdan
    # o'tkazish (/face/enroll) uchun kerak. Haqiqiy dublikatni backend
    # o'zi enroll paytida tekshiradi (possible_duplicate_of, hujjat 7-b.).
    identify_result["embedding"] = embedding
    identify_result["quality_score"] = quality_score

    if identify_result.get("status") == "found":
        # Server ism qaytaradi (kesh esa hech qachon) — shu bilan birga
        # keshni ham "davolaymiz": keyingi safar shu bemor to'g'ridan-to'g'ri
        # (ismi bilan) keshdan topiladi, serverga qayta so'rov ketmaydi.
        full_name = " ".join(
            x for x in [identify_result.get("first_name"), identify_result.get("last_name")] if x
        ).strip()
        if full_name:
            identify_result["name"] = full_name
        cache.upsert(identify_result["patient_id"], embedding, name=full_name or None)
        has_photo = identify_result.get("has_photo")
        if photo_queue is not None:
            photo_queue.remember(identify_result["patient_id"], has_photo)
        identify_result["frame_id"] = keep_frame(identify_result["patient_id"], has_photo)
    elif identify_result.get("status") == "not_found":
        # Yangi bemor: enroll'dan keyin shu kadr yuboriladi.
        identify_result["frame_id"] = keep_frame(None, None)
    # ambiguous: rasm YUBORILMAYDI (hujjat, 3-bo'lim)
    return identify_result


class FacePhotoRequest(BaseModel):
    frame_id: Optional[str] = None
    patient_id: int


def _queue_photo(patient_id, frame, has_photo):
    """
    Asosiy qoida: rasm faqat has_photo aniq false bo'lsa yuboriladi.
    has_photo kelmasa (backend PR #5 yo'q) — yuborilmaydi.
    """
    if has_photo is False:
        photo_queue.enqueue(patient_id, frame["jpeg"])
        return "queued"
    return "has_photo" if has_photo else "skipped"


def _check_then_queue(patient_id, frame):
    """
    Keshdan tanilgan bemor: rasmi bor-yo'qligi noma'lum. Bir marta
    serverdan so'raymiz (identify javobida has_photo bor), javobni
    eslab qolamiz — keyingi tashriflarda qayta so'ralmaydi.
    """
    try:
        result = api_client.identify(frame["embedding"])
    except Exception as e:
        log.warning("has_photo ni bilib bo'lmadi (patient_id=%s): %s", patient_id, e)
        return
    if result.get("status") != "found" or result.get("patient_id") != patient_id:
        log.info("has_photo tekshiruvi: server boshqa natija berdi (%s) — rasm yuborilmaydi",
                 result.get("status"))
        return
    has_photo = result.get("has_photo")
    photo_queue.remember(patient_id, has_photo)
    log.info("Rasm: patient_id=%s — %s", patient_id, _queue_photo(patient_id, frame, has_photo))


@app.post("/face/photo")
def face_photo(req: FacePhotoRequest):
    """
    Bemor "Ha, bu men" deganda chaqiriladi. Yuborish fonda — javob
    darhol qaytadi, bemor kutmaydi.
    """
    if photo_queue is None:
        return {"status": "not_configured"}
    frame = frames.pop(req.frame_id)
    if frame is None:
        return {"status": "no_frame"}
    if frame["patient_id"] != req.patient_id:
        return JSONResponse(status_code=400, content={"detail": "Kadr boshqa bemorga tegishli"})
    if frame["has_photo"] is None:
        threading.Thread(target=_check_then_queue, args=(req.patient_id, frame),
                         daemon=True, name="bodytester-photo-check").start()
        return {"status": "checking"}
    return {"status": _queue_photo(req.patient_id, frame, frame["has_photo"])}


@app.post("/face/enroll")
def face_enroll(req: FaceEnrollRequest):
    if api_client is None:
        return {"status": "not_configured"}

    patient = {k: v for k, v in {
        "first_name": req.first_name,
        "last_name": req.last_name,
        "gender": req.gender,
        "birth_date": req.birth_date,
        "phone_number": req.phone_number,
    }.items() if v is not None}

    try:
        result = api_client.enroll(req.embedding, quality_score=req.quality_score, **patient)
    except (bt.ApiError, requests.RequestException) as e:
        return {"status": "error", "detail": str(e)}

    server_status = result.get("status")
    if server_status == "ambiguous":
        # 409: bemor yaratilmadi — operator nomzodlardan tanlashi kerak.
        log.warning("Ro'yxatdan o'tkazish noaniq (409): %s", result.get("candidates"))
        return {"status": "ambiguous", "detail": result.get("detail"),
                "candidates": result.get("candidates", [])}

    if result.get("patient_id") is not None:
        # Hujjat, "Keshni yangilash": keyingi sinxronlashni kutmasdan
        # darhol keshga qo'shiladi. Ism ham shu yerda saqlanadi — bu
        # qurilma sinxronlash orqali hech qachon ism olmaydi.
        # 200 "updated" javobida ism bo'lmasligi mumkin — so'rovdagini olamiz.
        full_name = " ".join(
            x for x in [result.get("first_name") or req.first_name,
                        result.get("last_name") or req.last_name] if x
        ).strip()
        cache.upsert(result["patient_id"], req.embedding, name=full_name or None)

    if result.get("possible_duplicate_of"):
        log.warning("Yangi bemor (%s) mavjud yozuvga o'xshaydi: patient_id=%s, o'xshashlik=%s",
                    result.get("patient_id"), result["possible_duplicate_of"],
                    result.get("duplicate_similarity"))

    photo_status = None
    if photo_queue is not None and result.get("patient_id") is not None:
        has_photo = result.get("has_photo")
        photo_queue.remember(result["patient_id"], has_photo)
        frame = frames.pop(req.frame_id)
        if frame is not None:
            photo_status = _queue_photo(result["patient_id"], frame, has_photo)

    # "server_status": created (yangi bemor) yoki updated (mavjud bemor tanildi)
    return {**result, "status": "enrolled", "server_status": server_status,
            "photo": photo_status}


@app.post("/session/start")
def session_start():
    """
    Yangi bemor keldi. Oldingi bemorning qiymatlari tozalanadi — aks
    holda u o'lchatmagan ko'rsatkich (masalan bosim) oldingi bemordan
    olinib, noto'g'ri odamga yozilardi.
    """
    session.start()
    return {"status": "started"}


@app.post("/submit")
def submit(req: SubmitRequest):
    """
    Joriy sessiyadagi o'lchovlarni serverga yuboradi.

      201 sent      — saqlandi
      202 queued    — internet yo'q; diskka yozildi, keyin avtomatik ketadi
      422 rejected  — server rad etdi (masalan bemor boshqa klinikaniki).
                      Sessiya saqlanadi — tuzatib qayta yuborish mumkin
      400           — bu bemor uchun hech narsa o'lchanmagan
      503           — backend sozlanmagan
    """
    if measurement_queue is None:
        return JSONResponse(status_code=503,
                            content={"detail": f"Backend sozlanmagan: {api_config_error}"})

    measurement, dropped = bt.build_measurement(session.snapshot(), req.recommendation)
    auto_recommendation = False
    if not measurement.get("recommendation"):
        # Lokal tavsiya (health_advice — qoidalar jadvali, tarmoq/LLM yo'q)
        text = health_advice.recommendation_text(health_advice.assess({
            "weight": measurement.get("weight_kg"), "height": measurement.get("height_cm"),
            "temperature": measurement.get("temperature_c"), "oxygen": measurement.get("spO2"),
            "systolic": measurement.get("systolic_bp"), "diastolic": measurement.get("diastolic_bp"),
            "pulse": measurement.get("heart_rate"),
        }, birth_date=req.birth_date))
        if text:
            measurement["recommendation"] = text
            auto_recommendation = True

    if not bt.has_vitals(measurement):
        return JSONResponse(status_code=400, content={
            "detail": "Bu bemor uchun hech qanday o'lchov olinmagan",
            "dropped": dropped,
        })

    status, detail = measurement_queue.submit(req.patient_id, measurement)
    if status == bt.REJECTED and auto_recommendation:
        # Avtomatik tavsiya sabab rad etilgan bo'lishi mumkin (masalan uzunlik) —
        # o'lchov yo'qolmasin, tavsiyasiz qayta yuboramiz.
        log.warning("O'lchov rad etildi (%s) — tavsiyasiz qayta yuborilmoqda", detail)
        measurement.pop("recommendation", None)
        status, detail = measurement_queue.submit(req.patient_id, measurement)
    body = {"status": status, "detail": detail,
            "measurement": measurement, "dropped": dropped}

    if status == bt.REJECTED:
        return JSONResponse(status_code=422, content=body)

    session.start()          # keyingi bemor toza boshlasin
    return JSONResponse(status_code=201 if status == bt.SENT else 202, content=body)


class ReceiptRequest(BaseModel):
    temperature: Optional[str] = None
    weight: Optional[str] = None
    height: Optional[str] = None
    oxygen: Optional[str] = None
    blood_pressure: Optional[str] = None   # "121/81"
    pulse: Optional[str] = None
    birth_date: Optional[str] = None       # "YYYY-MM-DD" — tavsiya uchun
    name: Optional[str] = None             # chek boshida murojaat uchun (mehmonda bo'sh)


@app.post("/print-receipt")
def print_receipt(req: ReceiptRequest):
    """Chekni J16 dagi printerga chiqaradi (faqat o'lchangan ko'rsatkichlar)."""
    try:
        status = receipt_printer.print_receipt(req.model_dump())
    except ValueError as e:
        return JSONResponse(status_code=400, content={"detail": str(e)})
    except Exception as e:
        log.exception("Chek chiqarib bo'lmadi")
        return JSONResponse(status_code=500, content={"detail": f"Printer: {e}"})
    return {"status": status}


@app.get("/payment")
def payment_status():
    """NV10 dan kelgan impulslar va summa (oxirgi /payment/reset dan beri)."""
    if bills is None:
        return JSONResponse(status_code=503, content={"detail": "NV10 ishga tushmadi"})
    return bills.status()


@app.post("/payment/reset")
def payment_reset():
    if bills is None:
        return JSONResponse(status_code=503, content={"detail": "NV10 ishga tushmadi"})
    bills.reset()
    return bills.status()


# ============================================================
# ADMIN — yashirin panel (logotipga 5 marta bosish -> parol)
# ============================================================
# Parol lokal tekshiriladi (admin_auth.py, backend/admin_pin.json).
# Har bir amal X-Admin-Token sarlavhasini talab qiladi.

admin = admin_auth.AdminAuth()
KIOSK_PROFILE = os.path.expanduser("~/.config/bodytester-kiosk")
# Kiosk siklini to'xtatish belgisi — /run/user/<uid> da, ya'ni Pi qayta
# yonganda o'zi o'chadi va kiosk yana ochiladi.
KIOSK_EXIT_FLAG = os.path.join(os.getenv("XDG_RUNTIME_DIR", "/tmp"), "bodytester-admin-exit")
BOOT_TIME = time.time()


class AdminLogin(BaseModel):
    pin: str


class AdminChangePin(BaseModel):
    old_pin: str
    new_pin: str


def _admin_denied(token):
    if admin.valid(token):
        return None
    return JSONResponse(status_code=401, content={"detail": "Admin sessiyasi tugagan — qayta kiring"})


def _later(*cmd, delay=2):
    """Buyruqni javob qaytgandan keyin bajaradi (backend o'zini ham
    qayta yoqishi mumkin bo'lsin)."""
    # AccuracySec: taymer standart holda 1 daqiqagacha kechikadi.
    subprocess.Popen(["systemd-run", "--user", "--collect", "--quiet",
                      "--on-active=%d" % delay, "--timer-property=AccuracySec=100ms", *cmd],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@app.post("/admin/login")
def admin_login(req: AdminLogin):
    token, err = admin.login(req.pin)
    if err:
        log.warning("Admin: noto'g'ri kirish urinishi")
        return JSONResponse(status_code=401, content={"detail": err})
    log.info("Admin: kirildi")
    return {"token": token, "ttl": admin_auth.TOKEN_TTL}


@app.post("/admin/logout")
def admin_logout(x_admin_token: Optional[str] = Header(None)):
    admin.logout(x_admin_token)
    return {"status": "ok"}


@app.get("/admin/status")
def admin_status(x_admin_token: Optional[str] = Header(None)):
    denied = _admin_denied(x_admin_token)
    if denied:
        return denied
    try:
        throttled = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True,
                                   text=True, timeout=3).stdout.strip().split("=")[-1]
    except Exception:
        throttled = None
    try:
        ip = subprocess.run(["hostname", "-I"], capture_output=True, text=True,
                            timeout=3).stdout.split()
    except Exception:
        ip = []
    server_ok, server_detail = None, api_config_error
    if api_client is not None:
        try:
            api_client._get_token()
            server_ok, server_detail = True, api_client.base_url
        except Exception as e:
            server_ok, server_detail = False, str(e)
    weight = read_weight_kg() if hx is not None else None
    return {
        "serial": api_client.serial_number if api_client else None,
        "server_ok": server_ok,
        "server_detail": server_detail,
        "measurements_pending": measurement_queue.pending() if measurement_queue else 0,
        "photos_pending": photo_queue.pending() if photo_queue else 0,
        "faces_cached": cache.count(),
        "weight_kg": round(weight, 2) if weight is not None else None,
        "throttled": throttled,
        "ip": ip,
        "uptime_min": int((time.time() - BOOT_TIME) / 60),
    }


class DeviceConfigRequest(BaseModel):
    # Hammasi ixtiyoriy: bo'sh qoldirilgani joriy qiymatida qoladi
    serial: Optional[str] = None
    secret: Optional[str] = None
    api_url: Optional[str] = None   # Base URL; endpoint yo'llari o'zgarmaydi


@app.get("/admin/device-config")
def admin_device_config(x_admin_token: Optional[str] = Header(None)):
    """Joriy seriya va secret'ning faqat boshi/oxiri (to'liq ko'rsatilmaydi)."""
    denied = _admin_denied(x_admin_token)
    if denied:
        return denied
    env = device_config.read_env()
    return {
        "serial": env.get("BODYTESTER_SERIAL") or None,
        "secret_hint": device_config.mask_secret(env.get("BODYTESTER_SECRET")),
        "api_url": (env.get("BODYTESTER_API_URL") or bt.DEFAULT_API_URL).rstrip("/"),
        "measurements_pending": measurement_queue.pending() if measurement_queue else 0,
        "photos_pending": photo_queue.pending() if photo_queue else 0,
    }


@app.post("/admin/device-config")
def admin_set_device_config(req: DeviceConfigRequest, x_admin_token: Optional[str] = Header(None)):
    """Seriya/secret'ni almashtiradi. Avval YANGI kalitlar bilan serverdan
    token olib ko'riladi — olinmasa hech narsa saqlanmaydi. Saqlangach
    backend qayta ishga tushadi (yangi kalitlar bilan)."""
    denied = _admin_denied(x_admin_token)
    if denied:
        return denied
    env = device_config.read_env()
    old_url = env.get("BODYTESTER_API_URL") or bt.DEFAULT_API_URL
    serial = (req.serial or "").strip() or env.get("BODYTESTER_SERIAL", "")
    secret = (req.secret or "").strip() or env.get("BODYTESTER_SECRET", "")
    url = old_url
    if (req.api_url or "").strip():
        url, err = device_config.normalize_url(req.api_url)
        if err:
            return JSONResponse(status_code=400, content={"detail": err})
    err = device_config.validate(serial, secret)
    if err:
        return JSONResponse(status_code=400, content={"detail": err})
    if (serial == env.get("BODYTESTER_SERIAL") and secret == env.get("BODYTESTER_SECRET")
            and url == old_url.rstrip("/")):
        return JSONResponse(status_code=400, content={"detail": "Hech narsa o'zgarmadi"})

    try:
        bt.BodytesterClient(url, serial, secret, timeout=10)._get_token()
    except Exception as e:
        log.warning("Admin: yangi qurilma kalitlari tekshiruvdan o'tmadi (serial %s): %s", serial, e)
        return JSONResponse(status_code=400, content={
            "detail": f"Server yangi kalitlarni qabul qilmadi — saqlanmadi. ({e})"})

    old_serial = env.get("BODYTESTER_SERIAL")
    device_config.write_env({"BODYTESTER_SERIAL": serial, "BODYTESTER_SECRET": secret,
                             "BODYTESTER_API_URL": url})
    if serial != old_serial or url != old_url.rstrip("/"):
        # Boshqa qurilma yoki boshqa server = boshqa bemorlar: eski kesh
        # ishlatilmasin, yangi kalit/server bilan qayta yuklanadi.
        cache.clear()
    log.info("Admin: qurilma sozlamalari almashtirildi (serial %s -> %s, server %s -> %s)",
             old_serial, serial, old_url, url)
    admin.logout(x_admin_token)
    _later("systemctl", "--user", "restart", "bodytester-backend.service")
    return {"status": "ok", "serial": serial, "api_url": url}


@app.post("/admin/tare")
def admin_tare(x_admin_token: Optional[str] = Header(None)):
    """Tarozini nolga keltirish — tarozi BO'SH bo'lishi kerak."""
    denied = _admin_denied(x_admin_token)
    if denied:
        return denied
    if hx is None:
        return JSONResponse(status_code=503, content={"detail": "Tarozi ulanmagan"})
    try:
        hx.tare()
    except RuntimeError as e:
        return JSONResponse(status_code=503, content={"detail": str(e)})
    with open(ZERO_FILE, "w") as f:
        f.write(str(hx.offset))
    log.info("Admin: tarozi nolga keltirildi (offset=%s)", hx.offset)
    return {"status": "ok", "offset": hx.offset}


@app.post("/admin/change-pin")
def admin_change_pin(req: AdminChangePin, x_admin_token: Optional[str] = Header(None)):
    denied = _admin_denied(x_admin_token)
    if denied:
        return denied
    err = admin.change(req.old_pin, req.new_pin)
    if err:
        return JSONResponse(status_code=400, content={"detail": err})
    log.info("Admin: parol o'zgartirildi")
    return {"status": "ok"}


@app.post("/admin/exit-kiosk")
def admin_exit_kiosk(x_admin_token: Optional[str] = Header(None)):
    """Kiosk brauzerini yopadi va ish stoliga chiqadi (terminal ochiladi).
    Qaytish: ish stolidagi "Bodytester" yorlig'i yoki Pi'ni qayta yoqish."""
    denied = _admin_denied(x_admin_token)
    if denied:
        return denied
    open(KIOSK_EXIT_FLAG, "w").close()
    admin.logout(x_admin_token)
    _later("lxterminal", delay=2)
    _later("pkill", "-f", "--", "--user-data-dir=" + KIOSK_PROFILE, delay=1)
    log.info("Admin: kiosk'dan chiqildi")
    return {"status": "ok"}


@app.post("/admin/restart-app")
def admin_restart_app(x_admin_token: Optional[str] = Header(None)):
    denied = _admin_denied(x_admin_token)
    if denied:
        return denied
    admin.logout(x_admin_token)
    _later("systemctl", "--user", "restart",
           "bodytester-backend.service", "bodytester-frontend.service")
    log.info("Admin: dastur qayta ishga tushirilmoqda")
    return {"status": "ok"}


@app.post("/admin/reboot")
def admin_reboot(x_admin_token: Optional[str] = Header(None)):
    denied = _admin_denied(x_admin_token)
    if denied:
        return denied
    log.info("Admin: Pi qayta yoqilmoqda")
    _later("systemctl", "reboot")
    return {"status": "ok"}


@app.post("/admin/shutdown")
def admin_shutdown(x_admin_token: Optional[str] = Header(None)):
    denied = _admin_denied(x_admin_token)
    if denied:
        return denied
    log.info("Admin: Pi o'chirilmoqda")
    _later("systemctl", "poweroff")
    return {"status": "ok"}


@app.post("/print-logo")
def print_logo():
    """Keyingi chek uchun logoni oldindan bosadi (qog'oz almashtirilgandan keyin)."""
    try:
        receipt_printer.print_logo()
    except Exception as e:
        log.exception("Logoni chiqarib bo'lmadi")
        return JSONResponse(status_code=500, content={"detail": f"Printer: {e}"})
    return {"status": "printed"}


@app.get("/queue")
def queue_status():
    """Yuborilmay turgan o'lchovlar soni — internet yo'qligini tekshirish uchun."""
    if measurement_queue is None:
        return {"enabled": False, "detail": api_config_error}
    return {"enabled": True, "pending": measurement_queue.pending(),
            "photos_pending": photo_queue.pending() if photo_queue else 0}


FACE_CACHE_VIEW_HTML = """<!doctype html>
<html lang="uz">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Yuz keshi — sinxronlash</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 32px 20px; min-height: 100vh;
    background: #0b1220; color: #e6edf3;
    font-family: -apple-system, 'Segoe UI', Roboto, sans-serif;
    display: flex; justify-content: center;
  }
  .card {
    width: 100%; max-width: 520px; background: #121a2b;
    border: 1px solid #22304a; border-radius: 16px; padding: 28px;
  }
  h1 { font-size: 20px; margin: 0 0 4px; }
  .sub { color: #8b9bb4; font-size: 13px; margin-bottom: 24px; }
  .count { font-size: 56px; font-weight: 700; color: #54ffff; line-height: 1; }
  .count-label { color: #8b9bb4; font-size: 14px; margin-top: 4px; }
  .rows { margin-top: 24px; border-top: 1px solid #22304a; }
  .row {
    display: flex; justify-content: space-between; align-items: center;
    padding: 12px 0; border-bottom: 1px solid #22304a; font-size: 14px;
  }
  .row .k { color: #8b9bb4; }
  .row .v { font-weight: 600; text-align: right; }
  .badge { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; }
  .badge.ok { background: rgba(84,255,255,0.15); color: #54ffff; }
  .badge.bad { background: rgba(255,90,90,0.15); color: #ff5a5a; }
  .error {
    margin-top: 20px; padding: 12px 16px; border-radius: 10px;
    background: rgba(255,90,90,0.12); border: 1px solid rgba(255,90,90,0.4);
    color: #ff8a8a; font-size: 13px; display: none; word-break: break-word;
  }
  .dot { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:8px; background:#54ffff; animation: pulse 1.5s ease-in-out infinite; }
  @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: .3; } }
  .updated { color: #4a5a78; font-size: 12px; margin-top: 18px; text-align: center; }
  .ids-title { margin-top: 24px; font-size: 13px; color: #8b9bb4; }
  .ids {
    margin-top: 10px; display: flex; flex-wrap: wrap; gap: 8px;
    max-height: 260px; overflow-y: auto; padding-right: 4px;
  }
  .id-chip {
    background: #1a2540; border: 1px solid #22304a; border-radius: 8px;
    padding: 6px 12px; font-size: 13px; font-variant-numeric: tabular-nums;
  }
  .empty { color: #4a5a78; font-size: 13px; }
</style>
</head>
<body>
  <div class="card">
    <h1><span class="dot"></span>Yuz keshi sinxronlashi</h1>
    <div class="sub">Har 2 soniyada avtomatik yangilanadi</div>

    <div class="count" id="count">—</div>
    <div class="count-label">keshdagi bemorlar soni</div>

    <div class="rows">
      <div class="row"><span class="k">Backend</span><span class="v" id="backend">—</span></div>
      <div class="row"><span class="k">model_version</span><span class="v" id="model_version">—</span></div>
      <div class="row"><span class="k">threshold</span><span class="v" id="threshold">—</span></div>
      <div class="row"><span class="k">margin</span><span class="v" id="margin">—</span></div>
      <div class="row"><span class="k">Oxirgi sinxronlash</span><span class="v" id="last_synced_at">—</span></div>
    </div>

    <div class="error" id="error"></div>

    <div class="ids-title">Keshdagi patient_id lar</div>
    <div class="ids" id="ids"></div>

    <div class="updated" id="updated"></div>
  </div>

<script>
async function tick() {
  try {
    const res = await fetch('/face/cache/status', { cache: 'no-store' });
    const data = await res.json();

    document.getElementById('count').textContent = data.count;

    const idsEl = document.getElementById('ids');
    const ids = data.patient_ids || [];
    idsEl.innerHTML = ids.length
      ? ids.map(id => '<span class="id-chip">#' + id + '</span>').join('')
      : '<span class="empty">kesh bo\\'sh</span>';
    document.getElementById('model_version').textContent = data.model_version || '—';
    document.getElementById('threshold').textContent = data.threshold ?? '—';
    document.getElementById('margin').textContent = data.margin ?? '—';
    document.getElementById('last_synced_at').textContent = data.last_synced_at || 'hali yo\\'q';

    const backendEl = document.getElementById('backend');
    backendEl.innerHTML = data.backend_configured
      ? '<span class="badge ok">ulangan</span>'
      : '<span class="badge bad">sozlanmagan</span>';

    const errEl = document.getElementById('error');
    if (data.last_sync_error) {
      errEl.style.display = 'block';
      errEl.textContent = 'Oxirgi sinxronlash xatosi: ' + data.last_sync_error;
    } else {
      errEl.style.display = 'none';
    }

    document.getElementById('updated').textContent =
      'so\\'nggi tekshiruv: ' + new Date().toLocaleTimeString('uz-UZ');
  } catch (err) {
    document.getElementById('updated').textContent = 'Backendga ulanib bo\\'lmadi...';
  }
}
tick();
setInterval(tick, 2000);
</script>
</body>
</html>
"""


@app.get("/face/cache/status")
def face_cache_status():
    """Diagnostika: keshda nechta yuz bor va oxirgi sinxronlash holati."""
    return {
        "count": cache.count(),
        "patient_ids": sorted(cache.ids()),
        "model_version": cache.model_version(),
        "threshold": cache.threshold(),
        "margin": cache.margin(),
        "last_synced_at": cache.last_synced_at(),
        "last_sync_error": cache.last_sync_error(),
        "backend_configured": api_client is not None,
    }


@app.get("/face/cache/view")
def face_cache_view():
    """Yuz keshi sinxronlashini ko'rish uchun bitta sahifa (avtomatik yangilanadi)."""
    return HTMLResponse(FACE_CACHE_VIEW_HTML)


if __name__ == "__main__":
    # KIOSK_HOST=127.0.0.1 — UI shu qurilmada bo'lsa, tarmoqqa ochmaslik uchun
    uvicorn.run(app, host=os.getenv("KIOSK_HOST", "0.0.0.0"), port=8000)
