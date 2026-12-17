"""
Bemor rasmini serverga yuborish ("Kiosk: bemor rasmini yuborish
integratsiyasi" hujjati).

  POST /clinic/patients/<patient_id>/photo/   multipart, maydon: photo

Qoidalar (hujjat, 3-4 bo'limlar):
  * Rasm faqat server `has_photo: false` deganda yuboriladi.
    `has_photo` umuman kelmasa (backend PR #5 hali yo'q) — yuborilmaydi.
  * ambiguous / enroll 409 da yuborilmaydi.
  * Yuborish fon navbatida, o'lchovlarni to'xtatmaydi; navbat diskda
    saqlanadi (kiosk o'chib yonsa ham yo'qolmaydi).
  * 400 -> JPEG qilib qayta kodlab bir marta; keyin tashlanadi.
    401 -> yangi token bilan bir marta (client ichida).
    403 / 404 -> qayta urinilmaydi.
    429 -> Retry-After; 502 / 503 / tarmoq -> 30 s, 2 daq, 10 daq,
    keyin har 30 daqiqada, jami 24 soat.

Bu faylda uskuna yo'q — qurilmasiz sinab ko'rish mumkin.
"""
import base64
import json
import logging
import os
import threading
import time
import uuid

log = logging.getLogger("bodytester.photo")

MAX_BYTES = 5 * 1024 * 1024
LONG_SIDE = 1280
JPEG_QUALITY = 88
UPLOAD_TIMEOUT = 20          # backend rasm servisini 15 s kutadi
RETRY_SCHEDULE = (30, 120, 600)
RETRY_EVERY = 30 * 60
GIVE_UP_AFTER = 24 * 3600

# upload_photo natijalari
SAVED = "saved"
RETRY = "retry"        # vaqtinchalik — navbatda qoladi
DROP = "drop"          # qayta urinish foydasiz
REENCODE = "reencode"  # 400 — bir marta JPEG qilib qayta kodlash mumkin


def classify(status_code):
    if status_code == 200:
        return SAVED
    if status_code == 400:
        return REENCODE
    if status_code in (403, 404):
        return DROP
    # 401 bu yerga faqat yangi token bilan ham kelsa tushadi (masalan
    # qurilma vaqtincha bloklangan) — keyinroq qayta urinamiz.
    return RETRY          # 401, 429, 502, 503, boshqa 5xx


def next_delay(attempts):
    """attempts — shu paytgacha muvaffaqiyatsiz urinishlar soni (1 dan)."""
    if attempts <= len(RETRY_SCHEDULE):
        return RETRY_SCHEDULE[attempts - 1]
    return RETRY_EVERY


# ------------------------------------------------------------ rasm

def _cv2():
    import cv2  # og'ir import — faqat kerak bo'lganda
    return cv2


def data_url_to_bytes(data_url):
    header, _, b64data = data_url.partition(",")
    return base64.b64decode(b64data or header)


def prepare_jpeg(raw):
    """
    Kamera kadrini serverga mos JPEG qiladi: uzun tomoni 1280 px gacha,
    sifat 88. Kadr frontendda allaqachon to'g'ri burchakka aylantirilgan
    (Registration.jsx, drawRotated). Ochilmasa None.
    """
    import numpy as np
    cv2 = _cv2()
    img = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return None
    h, w = img.shape[:2]
    scale = LONG_SIDE / float(max(h, w))
    if scale < 1:
        img = cv2.resize(img, (int(round(w * scale)), int(round(h * scale))),
                         interpolation=cv2.INTER_AREA)
    quality = JPEG_QUALITY
    while True:
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if not ok:
            return None
        data = buf.tobytes()
        if len(data) <= MAX_BYTES or quality <= 50:
            return data if len(data) <= MAX_BYTES else None
        quality -= 10


# ------------------------------------------------------------ kadrlar

class FrameStore:
    """
    identify paytida olingan kadrlar — xotirada, qisqa muddat.

    Rasm darhol yuborilmaydi: "found" bo'lsa ham bemor "bu menmi?"
    savoliga "Ha" deyishi kerak, aks holda boshqa odamning rasmi
    yozilib qolardi. Frontend keyin faqat frame_id ni qaytaradi —
    katta base64 qayta yuborilmaydi.
    """

    TTL = 30 * 60
    MAX_ITEMS = 20

    def __init__(self):
        self._lock = threading.Lock()
        self._items = {}

    def put(self, jpeg, **meta):
        frame_id = uuid.uuid4().hex
        now = time.time()
        with self._lock:
            self._items = {k: v for k, v in self._items.items()
                           if now - v["at"] < self.TTL}
            while len(self._items) >= self.MAX_ITEMS:
                oldest = min(self._items, key=lambda k: self._items[k]["at"])
                del self._items[oldest]
            self._items[frame_id] = dict(meta, jpeg=jpeg, at=now)
        return frame_id

    def pop(self, frame_id):
        with self._lock:
            item = self._items.pop(frame_id or "", None)
        if item and time.time() - item["at"] < self.TTL:
            return item
        return None


# ------------------------------------------------------------ navbat

class PhotoQueue:
    """
    Diskdagi navbat: <dir>/<job_id>.jpg + <dir>/<job_id>.json.
    Rasm AVVAL diskka yoziladi, KEYIN yuboriladi.

    Bir bemorga bitta ish: yangi rasm kelsa eskisini almashtiradi
    (server ham shunday qiladi — eski rasm yangisi bilan almashadi).
    """

    def __init__(self, client, directory, status_path=None):
        self.client = client
        self.dir = directory
        os.makedirs(self.dir, exist_ok=True)
        # Rasmi borligi aniq bo'lgan bemorlar (server true degan yoki biz
        # yuklaganmiz) — keshdan tanilganda serverga ortiqcha so'rov
        # ketmasligi uchun.
        self.status_path = status_path or os.path.join(self.dir, "has_photo.json")
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._has_photo = self._load_status()

    # --- has_photo xotirasi ---

    def _load_status(self):
        try:
            with open(self.status_path, encoding="utf-8") as f:
                data = json.load(f)
            return {int(k): bool(v) for k, v in data.items()}
        except (FileNotFoundError, ValueError, OSError):
            return {}

    def _save_status(self):
        tmp = self.status_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({str(k): v for k, v in self._has_photo.items()}, f)
        os.replace(tmp, self.status_path)

    def remember(self, patient_id, has_photo):
        """Server javobidagi has_photo ni eslab qoladi (bool bo'lsa)."""
        if not isinstance(has_photo, bool) or patient_id is None:
            return
        with self._lock:
            if self._has_photo.get(int(patient_id)) is not has_photo:
                self._has_photo[int(patient_id)] = has_photo
                self._save_status()

    def known_has_photo(self, patient_id):
        with self._lock:
            return self._has_photo.get(int(patient_id))

    # --- disk ---

    def _paths(self, job_id):
        return (os.path.join(self.dir, job_id + ".jpg"),
                os.path.join(self.dir, job_id + ".json"))

    def _write_meta(self, job):
        _, meta_path = self._paths(job["id"])
        tmp = meta_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(job, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, meta_path)

    def _jobs(self):
        jobs = []
        for name in os.listdir(self.dir):
            if not name.endswith(".json") or name == os.path.basename(self.status_path):
                continue
            try:
                with open(os.path.join(self.dir, name), encoding="utf-8") as f:
                    job = json.load(f)
                if os.path.exists(self._paths(job["id"])[0]):
                    jobs.append(job)
                else:
                    os.remove(os.path.join(self.dir, name))
            except (ValueError, OSError, KeyError):
                log.warning("Navbatdagi rasm yozuvi o'qilmadi: %s", name)
        return sorted(jobs, key=lambda j: j["created_at"])

    def _delete(self, job_id):
        for p in self._paths(job_id):
            try:
                os.remove(p)
            except FileNotFoundError:
                pass

    def pending(self):
        with self._lock:
            return len(self._jobs())

    # --- ish ---

    def enqueue(self, patient_id, jpeg):
        """Rasmni diskka yozadi va ishchini uyg'otadi. Qaytaradi: job_id."""
        patient_id = int(patient_id)
        now = time.time()
        with self._lock:
            for job in self._jobs():
                if job["patient_id"] == patient_id:
                    self._delete(job["id"])
            job = {"id": uuid.uuid4().hex, "patient_id": patient_id,
                   "created_at": now, "next_try": now, "attempts": 0,
                   "reencoded": False, "last_error": None}
            jpg_path, _ = self._paths(job["id"])
            with open(jpg_path, "wb") as f:
                f.write(jpeg)
                f.flush()
                os.fsync(f.fileno())
            self._write_meta(job)
        log.info("Rasm navbatga qo'yildi: patient_id=%s (%d KB)",
                 patient_id, len(jpeg) // 1024)
        self._wake.set()
        return job["id"]

    def process_due(self, now=None):
        """
        Vaqti kelgan ishlarni yuboradi. Qaytaradi: keyingi ishgacha
        soniya (yoki ish yo'q bo'lsa None).
        """
        with self._lock:
            jobs = self._jobs()
        now = now or time.time()
        for job in jobs:
            if job["next_try"] > now:
                continue
            self._run(job, now)
        with self._lock:
            jobs = self._jobs()
        if not jobs:
            return None
        return max(1.0, min(j["next_try"] for j in jobs) - time.time())

    def _run(self, job, now):
        jpg_path, _ = self._paths(job["id"])
        try:
            with open(jpg_path, "rb") as f:
                jpeg = f.read()
        except OSError:
            self._delete(job["id"])
            return

        status, detail, retry_after = self.client.upload_photo(job["patient_id"], jpeg)
        outcome = classify(status) if status is not None else RETRY

        if outcome == REENCODE and not job["reencoded"]:
            fixed = prepare_jpeg(jpeg)
            if fixed:
                with open(jpg_path, "wb") as f:
                    f.write(fixed)
                job.update(reencoded=True, next_try=now, last_error=detail)
                with self._lock:
                    self._write_meta(job)
                log.warning("Rasm 400 (%s) — JPEG qilib qayta yuboriladi", detail)
                return
            outcome = DROP

        if outcome == SAVED:
            log.info("Rasm saqlandi: patient_id=%s", job["patient_id"])
            self.remember(job["patient_id"], True)
            with self._lock:
                self._delete(job["id"])
        elif outcome in (DROP, REENCODE):
            log.error("Rasm rad etildi, tashlandi: patient_id=%s — %s",
                      job["patient_id"], detail)
            with self._lock:
                self._delete(job["id"])
        else:
            job["attempts"] += 1
            job["last_error"] = detail
            if now - job["created_at"] >= GIVE_UP_AFTER:
                log.error("Rasm 24 soatda yuborilmadi, tashlandi: patient_id=%s — %s",
                          job["patient_id"], detail)
                with self._lock:
                    self._delete(job["id"])
                return
            delay = retry_after if retry_after else next_delay(job["attempts"])
            job["next_try"] = now + delay
            with self._lock:
                self._write_meta(job)
            log.warning("Rasm hali yuborilmadi (%s), %d s dan keyin qayta: patient_id=%s",
                        detail, delay, job["patient_id"])

    def start_worker(self):
        def loop():
            delay = 5               # o'chib-yonishdan qolganlar
            while True:
                self._wake.wait(delay)
                self._wake.clear()
                try:
                    nxt = self.process_due()
                    delay = 60 if nxt is None else min(nxt, 60)
                except Exception:
                    log.exception("Rasm navbati ishchisi xatosi")
                    delay = 60

        threading.Thread(target=loop, daemon=True, name="bodytester-photo").start()
