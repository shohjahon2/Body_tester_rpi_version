"""
Yuz embeddingini hisoblash — Bodytester_Kiosk_API.docx 2-bo'limidagi
namuna kodga mos (InsightFace buffalo_l, ArcFace).

Model FaceAnalysis birinchi chaqiriqda yuklanadi (lazy) — server tezroq
ishga tushsin va kamera/sensor sozlamalariga xalaqit bermasin.
"""
import base64
import logging
import os
import threading

import cv2
import numpy as np

log = logging.getLogger("bodytester.face")

DET_SCORE_MIN = 0.5   # hujjat: past sifatli kadrni yubormang

# Tezlik (2026-12-18, CM5 da o'lchangan): buffalo_l ning 5 ta modelidan
# faqat 2 tasi kerak — detection va recognition (yosh/jins, 106/68
# landmark modellari embeddingga ta'sir qilmaydi). Kiosk kamerasida yuz
# katta, shuning uchun detektorga 320x320 yetarli. 640/5 model: ~1200 ms,
# 320/2 model: ~520 ms; embedding farqi cos >= 0.945 (o'rtacha 0.986).
DET_SIZE = int(os.getenv("BODYTESTER_FACE_DET_SIZE", "320"))

_app = None
_app_lock = threading.Lock()


def _get_app():
    global _app
    if _app is None:
        with _app_lock:
            if _app is None:
                from insightface.app import FaceAnalysis
                log.info("InsightFace (buffalo_l, det %d) modeli yuklanmoqda...", DET_SIZE)
                app = FaceAnalysis(name="buffalo_l", providers=["CPUExecutionProvider"],
                                   allowed_modules=["detection", "recognition"])
                app.prepare(ctx_id=0, det_size=(DET_SIZE, DET_SIZE))
                _app = app
                log.info("InsightFace tayyor")
    return _app


def warm_up():
    """Modelni oldindan yuklab, bir marta "bo'sh" ishlatib qo'yadi —
    birinchi bemor model yuklanishini (bir necha soniya) kutmasin."""
    try:
        import numpy as _np
        _get_app().get(_np.zeros((DET_SIZE, DET_SIZE, 3), dtype=_np.uint8))
    except Exception:
        log.exception("InsightFace oldindan yuklanmadi")


def embed_photo(photo_data_url):
    """
    `data:image/png;base64,...` ko'rinishidagi rasmdan yuz vektorini
    hisoblaydi.

    Qaytaradi: (embedding: 512 ta float, quality_score: float) yoki
    yuz topilmasa / sifati past bo'lsa None.
    """
    header, _, b64data = photo_data_url.partition(",")
    raw = base64.b64decode(b64data or header)

    arr = np.frombuffer(raw, dtype=np.uint8)
    frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if frame is None:
        return None

    faces = _get_app().get(frame)
    if not faces:
        return None

    # Kameraga eng yaqin odam — hujjat: "Bir nechta yuz: eng kattasini oling"
    face = max(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))

    if face.det_score < DET_SCORE_MIN:
        return None

    return face.normed_embedding.tolist(), float(face.det_score)
