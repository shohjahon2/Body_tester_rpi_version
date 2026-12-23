"""Lokal sog'liq tavsiyalari: BMI, qon bosimi, harorat, SpO2, puls.

LLM yoki tarmoq yo'q. Xalqaro klinik me'yorlarga asoslangan qoidalar
jadvali — har bir ko'rsatkich bitta jadvaldan bir marta o'tadi (O(1)),
model fayli yuklanmaydi, xotira va CPU sarfi sezilmaydi. Shuning uchun
CM5 da chek chiqarish yoki serverga yuborishni sekinlashtirmaydi.

Manbalar (chegaralar shulardan olingan):
  BMI          — WHO: kattalar uchun BMI tasnifi (18 yoshdan).
  Qon bosimi   — ESH 2023 (Yevropa Gipertoniya Jamiyati) tasnifi.
  Harorat      — klinik amaliyot: 37.5+ subfebril, 38.0+ isitma, 39.0+ yuqori.
  SpO2         — WHO pulsoksimetriya qo'llanmasi: <94 past, <90 shoshilinch.
  Puls         — tinch holatdagi kattalar: 60–100 /min.
Bu tibbiy tashxis emas — chekda va platformada shu haqda ogohlantiriladi.
"""

from datetime import date

# Darajalar: 0 norma, 1 e'tibor, 2 shifokorga murojaat, 3 shoshilinch
NORMAL, WATCH, DOCTOR, URGENT = 0, 1, 2, 3


DISCLAIMER = "Bu tashxis emas. Aniq xulosa uchun shifokorga murojaat qiling."


def _num(v):
    """'36.6', 36.6, '--', None -> float yoki None (0 = o'lchanmagan)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f > 0 else None


def age_from(birth_date, today=None):
    """'YYYY-MM-DD' -> yosh (butun) yoki None."""
    if not birth_date:
        return None
    try:
        y, m, d = (int(x) for x in str(birth_date)[:10].split("-"))
        b = date(y, m, d)
    except (ValueError, TypeError):
        return None
    t = today or date.today()
    age = t.year - b.year - ((t.month, t.day) < (b.month, b.day))
    return age if 0 <= age < 130 else None


def _item(key, level, name, value, cat, text, short=()):
    """
    text  — platforma uchun to'liq tavsiya.
    short — chek uchun qisqa gaplar (har biri chekda yangi qatordan).
    """
    return {"key": key, "level": level, "name": name, "value": value, "cat": cat,
            "title": f"{name} {value} - {cat}", "text": text, "short": list(short)}


# ------------------------------------------------------------------ BMI

def bmi_advice(weight, height, age=None):
    w, h = _num(weight), _num(height)
    if not w or not h or h < 50:
        return None
    m = h / 100.0
    bmi = round(w / (m * m), 1)
    lo, hi = round(18.5 * m * m), round(24.9 * m * m)
    norm = f"Bo'yingiz uchun me'yoriy vazn: {lo}-{hi} kg."
    norm_s = f"Me'yor: {lo}-{hi} kg"

    if age is not None and age < 18:
        return _item("bmi", NORMAL, "BMI", bmi, "yosh bo'yicha",
                     "18 yoshgacha BMI yosh va jins bo'yicha (WHO o'sish jadvallari) "
                     "baholanadi. Pediatrga ko'rsating.",
                     ["18 yoshgacha pediatr baholaydi."])

    lose, gain = round(w - hi, 1), round(lo - w, 1)
    if bmi < 16:
        return _item("bmi", DOCTOR, "BMI", bmi, "og'ir kam vazn",
                     f"{norm} Kamqonlik, immunitet pasayishi, suyak mo'rtlashishi xavfi bor. "
                     "Shifokor va dietologga murojaat qiling.",
                     [f"{norm_s} (+{gain} kg).", "Shifokor, dietologga ko'rining."])
    if bmi < 18.5:
        return _item("bmi", WATCH, "BMI", bmi, "kam vazn",
                     f"{norm} Normagacha ~{gain} kg. Oqsil va kaloriyaga boy, muntazam "
                     "ovqatlaning; vazn sababsiz kamaysa shifokorga ko'rining.",
                     [f"{norm_s} (+{gain} kg).", "Oqsilga boy ovqat yeng."])
    if bmi < 25:
        return _item("bmi", NORMAL, "BMI", bmi, "normal",
                     f"{norm} Vazningiz me'yorda. Kuniga 30 daqiqa harakat va "
                     "muvozanatli ovqatlanishni davom ettiring.",
                     [f"{norm_s}."])
    if bmi < 30:
        return _item("bmi", WATCH, "BMI", bmi, "ortiqcha vazn",
                     f"{norm} Normagacha ~{lose} kg. Gipertoniya, 2-tur diabet, "
                     "yurak-qon tomir kasalliklari xavfi oshadi. Haftasiga 150 daqiqa "
                     "jismoniy faollik, shirinlik, yog'li ovqat va nonni kamaytiring.",
                     [f"{norm_s} (-{lose} kg).", "Diabet, gipertoniya xavfi bor.",
                      "Kuniga 30 daqiqa yuring."])
    if bmi < 35:
        return _item("bmi", DOCTOR, "BMI", bmi, "semizlik I",
                     f"{norm} Normagacha ~{lose} kg. 2-tur diabet, gipertoniya, "
                     "yurak ishemik kasalligi, bo'g'im (artroz) va uyqu apnoesi xavfi "
                     "yuqori. Qand va xolesterin tahlilini topshiring, shifokor bilan "
                     "vazn kamaytirish rejasini tuzing.",
                     [f"{norm_s} (-{lose} kg).", "Diabet va yurak xavfi yuqori.",
                      "Shifokorga ko'rining."])
    return _item("bmi", URGENT if bmi >= 40 else DOCTOR, "BMI", bmi,
                 "semizlik III" if bmi >= 40 else "semizlik II",
                 f"{norm} Normagacha ~{lose} kg. Diabet, yurak yetishmovchiligi, "
                 "insult va ayrim saraton turlari xavfi ancha yuqori. Endokrinolog "
                 "va kardiologga tez orada murojaat qiling.",
                 [f"{norm_s} (-{lose} kg).", "Xavf juda yuqori.", "Endokrinologga ko'rining."])


# ------------------------------------------------------------ Qon bosimi

def bp_advice(systolic, diastolic, age=None):
    s, d = _num(systolic), _num(diastolic)
    if not s or not d:
        return None
    s, d = int(s), int(d)
    v = f"{s}/{d}"

    if s >= 180 or d >= 110:
        return _item("bp", URGENT, "Bosim", v, "gipertoniya III",
                     "Juda yuqori. Bosh og'rig'i, ko'krak og'rig'i, nafas qisishi yoki "
                     "ko'rish buzilishi bo'lsa darhol 103 ga qo'ng'iroq qiling. "
                     "Bugunoq shifokorga ko'rining.",
                     ["Bugunoq shifokorga ko'rining.", "Og'riq bo'lsa darhol 103."])
    if s >= 160 or d >= 100:
        return _item("bp", DOCTOR, "Bosim", v, "gipertoniya II",
                     "Yuqori. Yaqin kunlarda kardiolog yoki terapevtga murojaat qiling. "
                     "Tuzni kuniga 5 g dan kamaytiring, chekish va spirtli "
                     "ichimliklardan voz keching.",
                     ["Kardiologga murojaat qiling.", "Tuzni kamaytiring."])
    if s >= 140 or d >= 90:
        return _item("bp", DOCTOR, "Bosim", v, "gipertoniya I",
                     "Ko'tarilgan. Bir necha kun tinch holatda qayta o'lchang; "
                     "140/90 dan yuqori takrorlansa shifokorga ko'rining. Tuz, yog'li "
                     "ovqatni kamaytiring, kuniga 30 daqiqa yuring.",
                     ["Takrorlansa shifokorga boring.", "Tuz va yog'ni kamaytiring."])
    if s >= 130 or d >= 85:
        return _item("bp", WATCH, "Bosim", v, "yuqori-normal",
                     "Me'yorning yuqori chegarasi. Tuzni kamaytiring, vaznni nazorat "
                     "qiling, bosimni muntazam tekshirib turing.",
                     ["Tuzni kamaytiring."])
    if s < 90 or d < 60:
        return _item("bp", WATCH, "Bosim", v, "past",
                     "Past. Bosh aylanishi, holsizlik bo'lsa yetarli suyuqlik iching, "
                     "keskin turmang; tez-tez takrorlansa shifokorga ko'rining.",
                     ["Suyuqlik iching, keskin turmang."])
    return _item("bp", NORMAL, "Bosim", v, "normal",
                 "Bosim me'yorda. Yiliga kamida bir marta tekshirib turing.")


# ----------------------------------------------------------------- Puls

def pulse_advice(pulse):
    p = _num(pulse)
    if not p:
        return None
    p = int(p)
    if p > 120:
        return _item("pulse", DOCTOR, "Puls", p, "juda tez",
                     "Juda tez. 10 daqiqa dam olib qayta o'lchang; yurak urishi sezilsa "
                     "yoki bosh aylansa shifokorga murojaat qiling.",
                     ["Dam olib qayta o'lchang.", "Takrorlansa shifokorga."])
    if p > 100:
        return _item("pulse", WATCH, "Puls", p, "tezlashgan",
                     "Tinch holatda me'yordan tez (60-100). Hayajon, isitma, kofe "
                     "ta'sir qilishi mumkin; dam olib qayta o'lchang.",
                     ["Dam olib qayta o'lchang."])
    if p < 45:
        return _item("pulse", DOCTOR, "Puls", p, "juda sekin",
                     "Juda sekin. Holsizlik, bosh aylanishi bo'lsa kardiologga ko'rining.",
                     ["Kardiologga ko'rining."])
    if p < 60:
        return _item("pulse", WATCH, "Puls", p, "sekin",
                     "Me'yordan sekin. Sportchilarda normal; holsizlik bo'lsa "
                     "shifokorga ko'rining.",
                     ["Holsizlik bo'lsa shifokorga."])
    return _item("pulse", NORMAL, "Puls", p, "normal", "Puls me'yorda (60-100).")


# --------------------------------------------------------------- Harorat

def temperature_advice(temp):
    t = _num(temp)
    if not t:
        return None
    v = f"{t:.1f} C"
    if t >= 40.0:
        return _item("temp", URGENT, "Harorat", v, "juda yuqori",
                     "Xavfli darajada yuqori. Darhol 103 ga qo'ng'iroq qiling yoki "
                     "shifokorga murojaat qiling.",
                     ["Darhol 103 ga qo'ng'iroq qiling."])
    if t >= 39.0:
        return _item("temp", DOCTOR, "Harorat", v, "yuqori isitma",
                     "Ko'p suyuqlik iching, dam oling. Bugun shifokorga ko'rining; "
                     "isitma tushirish dorisini faqat ko'rsatma bo'yicha iching.",
                     ["Bugun shifokorga ko'rining.", "Ko'p suyuqlik iching."])
    if t >= 38.0:
        return _item("temp", DOCTOR, "Harorat", v, "isitma",
                     "Isitma bor. Ko'p suyuqlik iching, dam oling. 3 kundan oshsa "
                     "yoki holat og'irlashsa shifokorga murojaat qiling.",
                     ["Ko'p suyuqlik iching, dam oling.", "3 kundan oshsa shifokorga."])
    if t >= 37.5:
        return _item("temp", WATCH, "Harorat", v, "biroz yuqori",
                     "Biroz ko'tarilgan. Dam oling, suyuqlik iching va 1-2 soatdan keyin "
                     "qayta o'lchang.",
                     ["Keyinroq qayta o'lchang."])
    if t < 35.0:
        return _item("temp", WATCH, "Harorat", v, "past",
                     "Past ko'rsatkich. Peshona sovuq bo'lishi mumkin, isinib, qayta "
                     "o'lchang; takrorlansa shifokorga ko'rining.",
                     ["Isinib qayta o'lchang."])
    return _item("temp", NORMAL, "Harorat", v, "normal", "Tana harorati me'yorda.")


# ------------------------------------------------------------------ SpO2

def spo2_advice(spo2):
    o = _num(spo2)
    if not o:
        return None
    o = int(round(o))
    v = f"{o}%"
    if o < 90:
        return _item("spo2", URGENT, "SpO2", v, "juda past",
                     "Qondagi kislorod xavfli darajada past. Nafas qisishi bo'lsa "
                     "darhol 103 ga qo'ng'iroq qiling.",
                     ["Nafas qisilsa darhol 103."])
    if o < 94:
        return _item("spo2", DOCTOR, "SpO2", v, "past",
                     "Me'yordan past (95-100%). Barmoqni isitib qayta o'lchang; "
                     "takrorlansa yoki nafas qisishi bo'lsa shifokorga ko'rining.",
                     ["Takrorlansa shifokorga boring."])
    if o < 95:
        return _item("spo2", WATCH, "SpO2", v, "chegarada",
                     "Me'yorning quyi chegarasi. Qayta o'lchang, chuqur nafas oling.",
                     ["Qayta o'lchang."])
    return _item("spo2", NORMAL, "SpO2", v, "normal", "Qondagi kislorod me'yorda.")


# ---------------------------------------------------------------- Umumiy

def assess(values, birth_date=None, age=None):
    """
    values: weight, height, temperature, oxygen, systolic, diastolic, pulse
            (str/float/None — o'lchanmaganlari tashlab ketiladi).
    Qaytaradi: {"items": [...], "level": 0..3}
    """
    if age is None:
        age = age_from(birth_date)
    items = [i for i in (
        bmi_advice(values.get("weight"), values.get("height"), age),
        temperature_advice(values.get("temperature")),
        spo2_advice(values.get("oxygen")),
        bp_advice(values.get("systolic"), values.get("diastolic"), age),
        pulse_advice(values.get("pulse")),
    ) if i]
    return {"items": items, "level": max((i["level"] for i in items), default=NORMAL)}


# Chek uchun qisqa xulosa
OVERALL_SHORT = {
    NORMAL: "Ko'rsatkichlar me'yorda.",
    WATCH: "Ayrim ko'rsatkichlarga e'tibor bering.",
    DOCTOR: "Shifokorga murojaat qiling.",
    URGENT: "SHOSHILINCH yordam kerak!",
}
DISCLAIMER_SHORT = "Bu tashxis emas."

_OVERALL = {
    NORMAL: "Umumiy holat: ko'rsatkichlar me'yorda.",
    WATCH: "Umumiy holat: ayrim ko'rsatkichlarga e'tibor bering.",
    DOCTOR: "Umumiy holat: shifokorga murojaat qilish tavsiya etiladi.",
    URGENT: "Umumiy holat: SHOSHILINCH tibbiy yordam kerak bo'lishi mumkin.",
}

MAX_TEXT = 1000   # platformadagi tavsiya maydoni uchun xavfsiz uzunlik
# (server rad etsa — server.py o'lchovni tavsiyasiz qayta yuboradi)


def recommendation_text(result):
    """Platformaga yuboriladigan bitta matn (yoki o'lchov bo'lmasa None).
    Juda uzun bo'lsa avval yengil ko'rsatkichlar matni, keyin hammasi
    faqat sarlavha bilan qoldiriladi — xulosa va ogohlantirish kesilmaydi."""
    if not result["items"]:
        return None

    def build(min_level_for_text):
        parts = [_OVERALL[result["level"]]]
        for i in result["items"]:
            parts.append(f"{i['title']}: {i['text']}" if i["level"] >= min_level_for_text
                         else i["title"] + ".")
        parts.append(DISCLAIMER)
        return "\n".join(parts)

    for min_level in (NORMAL, WATCH, DOCTOR, URGENT, URGENT + 1):
        text = build(min_level)
        if len(text) <= MAX_TEXT:
            return text
    return text[:MAX_TEXT]


def wrap(text, width=32):
    """Chek uchun so'z bo'yicha qatorlarga bo'lish."""
    lines, cur = [], ""
    for word in text.split():
        while len(word) > width:
            if cur:
                lines.append(cur)
                cur = ""
            lines.append(word[:width])
            word = word[width:]
        if not cur:
            cur = word
        elif len(cur) + 1 + len(word) <= width:
            cur += " " + word
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines
