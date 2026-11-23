# CM5IO plata — ulanish sxemasi

Body Tester kioski Raspberry Pi **Compute Module 5** (CM5) va unga
maxsus yasalgan **CM5IO** platasida ishlaydi. Bu hujjatda har bir datchik
platadagi qaysi ulagichga, qaysi pin tartibida va CM5 ning qaysi GPIO'siga
ulangani yozilgan.

> Manba: KiCad loyihasi `plata/` (`CM5IO.kicad_pcb`, `CM5_GPIO.kicad_sch`,
> `production/bom.csv`, `production/netlist.ipc`). Jadvaldagi har bir
> ulanish PCB faylidagi tarmoqlardan (net) olingan.

---

## 1. Umumiy ko'rinish

```mermaid
flowchart LR
    subgraph PWR[Quvvat]
        J12[J12 DC jack 12V] --> V12((+12V))
        J11[J11 vint klemma 12V] --> V12
        V12 --> U7[U7 LM2596S-5<br/>12V → 5V]
        U7 --> F1[F1 saqlagich] --> V5((+5V))
    end

    subgraph CM5[CM5 moduli]
        UART2[UART2<br/>GPIO4/5]
        UART3[UART3<br/>GPIO8/9]
        UART4[UART4<br/>GPIO12/13]
        G23[GPIO2/3]
        I2C3[I2C3<br/>GPIO6/7]
        I2C1[I2C1<br/>GPIO10/11]
        G15[GPIO15]
    end

    U6[U6 TXS0108E<br/>3.3V ⇄ 5V]
    UART2 <--> U6
    UART3 <--> U6
    UART4 <--> U6
    G23 <-- "qayta ulangan, U6 siz" --> U8

    U6 <--> J10[J10 Bo'y o'lchagich<br/>DYP-H01]
    U6 <--> J13[J13 Tonometr<br/>UN300C]
    U6 <--> J16[J16 Chek printeri<br/>HS-QR24]
    U8[U8 HX711<br/>3.3V] <--> J19[J19 Tenzodatchik<br/>tarozi]

    I2C3 <--> J6[J6 Harorat<br/>MLX90614]
    I2C1 <--> J8[J8 Pulsoksimetr<br/>MAX3010x]

    J18[J18 NV10<br/>kupyura qabul qiluvchi] --> U9[U9 PC817<br/>optron] --> G15
```

| Qurilma | Ulagich | Interfeys | CM5 GPIO | Linux qurilmasi | Kod |
|---|---|---|---|---|---|
| Bo'y o'lchagich DYP-H01 | **J10** | UART2, 9600 | TX GPIO4, RX GPIO5 | `/dev/ttyAMA2` | `server.py` |
| Tonometr UN300C | **J13** | UART3, 4800 | TX GPIO8, RX GPIO9 | `/dev/ttyAMA3` | `server.py` |
| Chek printeri HS-QR24 | **J16** | UART4, 9600, ESC/POS | TX GPIO12, RX GPIO13 | `/dev/ttyAMA4` | `receipt_printer.py` |
| Tarozi (HX711) | **J19** | 2 simli (CLK/DAT), **qayta ulangan** | CLK GPIO3, DAT GPIO2 | `/dev/gpiochip0` | `hx711_weight_sensor.py` |
| Harorat MLX90614 (0x5A) | **J6** | I2C3 | SDA GPIO6, SCL GPIO7 | `/dev/i2c-3` | `server.py` |
| Pulsoksimetr (0x57) | **J8** | I2C1 | SDA GPIO10, SCL GPIO11 | `/dev/i2c-1` | `server.py` |
| Kupyura qabul qiluvchi NV10 | **J18** | impuls, optron orqali | GPIO15 (ichki pull-up) | `/dev/gpiochip0` | `bill_acceptor.py` |

---

## 2. Ulagichlar — pin tartibi

Barcha datchik ulagichlari **JST PH, 2.0 mm, 4 pin** (J18 dan tashqari).
Pin 1 platada `1` yoki uchburchak bilan belgilangan.

> ⚠️ **Pin 1 hamma joyda bir xil emas!** J10 da pin 1 = **+5V**,
> J13/J16/J18 da pin 1 = **+12V**, J6/J8 da pin 1 = **GND**.
> 3.3V datchikni 12V ulagichga ulash uni kuydiradi.

### J10 — Bo'y o'lchagich (DYP-H01, ultratovush, UART)

```
  J10 (JST PH 4)           U6 TXS0108E            CM5
 ┌───┬──────────┐
 │ 1 │ +5V      │
 │ 2 │ GND      │
 │ 3 │ ← TX dat.│──── B1 (19) ⇄ A1 (2) ──── GPIO5  UART2 RX  (modul pin 34)
 │ 4 │ → RX dat.│──── B2 (18) ⇄ A2 (3) ──── GPIO4  UART2 TX  (modul pin 54)
 └───┴──────────┘
```
Datchik simlari: qizil → 1 (+5V), qora → 2 (GND), datchikning **TX** → 3, datchikning **RX** → 4.
Protokol: so'rov `55 AA 01 01 SUM`, javob 7 bayt, masofa mm = `bayt4·256 + bayt5`.

### J13 — Tonometr (UN300C)

```
  J13 (JST PH 4)           U6 TXS0108E            CM5
 ┌───┬──────────┐
 │ 1 │ +12V     │
 │ 2 │ GND      │
 │ 3 │ ← TX mod.│──── B3 (17) ⇄ A3 (4) ──── GPIO9  UART3 RX  (modul pin 40)
 │ 4 │ → RX mod.│──── B4 (16) ⇄ A4 (5) ──── GPIO8  UART3 TX  (modul pin 39)
 └───┴──────────┘
```
4800 8N1. Kadrlar `STX(02) … ETX(03)` orasida:
- `143C0S3` — manjetadagi joriy bosim (143 mmHg)
- `999` — o'lchov tugadi → natija so'raladi: `02 "18;;DF" 03`
- `S1;A0;C00;M03;P116083096;R072;T    ;;01` — natija: `P` = SYS(116) DIA(083) MAP(096), `R` = puls(72), `M` = holat (00/03 — norma)

Natija kadri ikki bo'lakda keladi — kod uni ETX gacha yig'ib o'qiydi.

### J16 — Chek printeri (HS-QR24)

```
  J16 (JST PH 4)           U6 TXS0108E            CM5
 ┌───┬──────────┐
 │ 1 │ +12V     │
 │ 2 │ GND      │
 │ 3 │ ← TX pr. │──── B5 (15) ⇄ A5 (6) ──── GPIO13 UART4 RX  (modul pin 28)
 │ 4 │ → RX pr. │──── B6 (14) ⇄ A6 (7) ──── GPIO12 UART4 TX  (modul pin 31)
 └───┴──────────┘
```
9600 8N1, ESC/POS, 58 mm qog'oz (384 nuqta). Logo chek kesilgandan keyin
keyingi chek uchun oldindan bosib qo'yiladi (`receipt_printer.py`).

### J19 — Tarozi (tenzodatchik → U8 HX711 moduli)

**Asl loyiha (ishlamaydi):** U8 5V dan, CLK/DAT U6 ning B8/B7 kanallari orqali
(≈9 sm ichki qatlam In2.Cu dorojka) GPIO2/GPIO3 ga borardi. U6 (TXS0108E) ning
7-kanali HX711 DAT LOW bo'lganda **o'z-o'zidan tebranadi** (CLK bermasdan
~70 000 o'zgarish/s) — bitlar buziladi, ayniqsa yuk qo'yilganda.

**Hozirgi ulanish (2026-11-17, qo'lda qayta ishlangan):**

```
 Tenzodatchik   J19 (JST PH 4)    U8 HX711 moduli          qo'shimcha simlar          CM5
              ┌───┬─────┐        ┌──────────┐
  qizil  ─────│ 1 │ E+  │────────│ E+   VDD │── (7-pin kesilgan) ── U6 VA, pin 1 (+3.3V)
  qora   ─────│ 2 │ E-  │────────│ E-   GND │── GND (o'zgarmagan)
  oq     ─────│ 3 │ A-  │────────│ A-   CLK │── (8-pin kesilgan) ── U6 pin 8 plata tomoni ── GPIO3 (modul pin 56)
  yashil ─────│ 4 │ A+  │────────│ A+   DAT │── (9-pin kesilgan) ── U6 pin 9 plata tomoni ── GPIO2 (modul pin 58)
              └───┴─────┘        └──────────┘
           E+ ↔ E− orasida elektrolit kondensator (E+ regulyatori tebranmasligi uchun)
```

Qayta ishlash:
- U8 header pinlari **7, 8, 9** modul va plata orasidan kesilgan, modul tomoniga sim payvandlangan.
- U6 header pinlari **8 va 9** kesilgan — TXS0108E ning A7/A8 kanallari GPIO2/3 dan uzilgan.
  U8 simlari U6 pin 8/9 ning **plata tomonidagi** qoldiqlariga payvandlangan.
- Simlar loyihadagiga nisbatan **teskari** ulangan: CLK → GPIO3, DAT → GPIO2.
- U8 3.3V dan ishlaydi, shuning uchun sath o'zgartirgich kerak emas.
- E+ ↔ E− orasidagi kondensatorsiz 400 Ω tenzodatchik ulanganda HX711 regulyatori tebranib, chip javob bermaydi.

Kodda: `HX711(dat_pin=2, clk_pin=3, chip_path="/dev/gpiochip0")`, koeffitsient **8682.4**
(vaqtinchalik: 4.96 kg tosh bilan, tenzodatchik hali joyiga o'rnatilmagan; 300 kg datchik
joyiga qo'yilgach 20–80 kg yuk bilan qayta kalibrlash kerak).
Drayver bitni CLK tushgandan **keyin** o'qiydi: CLK HIGH paytida CLK DAT liniyasiga
o'tadi (DAT HIGH ko'rinadi). Shovqin ≈ ±30 g.

Tenzodatchik (1 dona, 300 kg, 4 simli): qizil–qora 400 Ω (E), oq–yashil 384 Ω (A).

**Keyingi plata reviziyasida:** U8 VDD ni +3.3V ga, CLK/DAT ni U6 siz to'g'ridan-to'g'ri
GPIO ga ulang, modulni CM5 ga yaqin joylashtiring, E+/E− ga 10–47 µF kondensator qo'ying.

### J6 — Harorat datchigi (MLX90614, I2C 0x5A)

```
  J6 (JST PH 4)                     CM5
 ┌───┬────────┐
 │ 1 │ GND    │
 │ 2 │ +3.3V  │
 │ 3 │ SDA    │──────────── GPIO6  I2C3 SDA  (modul pin 30)
 │ 4 │ SCL    │──────────── GPIO7  I2C3 SCL  (modul pin 37)
 └───┴────────┘
```
GY-906 modulida tartib odatda `VIN GND SCL SDA` — **platadagidan boshqacha**,
kabelni pinma-pin tekshirib ulang: VIN→2, GND→1, SDA→3, SCL→4.

### J8 — Pulsoksimetr (MAX30100/30102, I2C 0x57)

```
  J8 (JST PH 4)                     CM5
 ┌───┬────────┐
 │ 1 │ GND    │
 │ 2 │ +3.3V  │
 │ 3 │ SDA    │──────────── GPIO10 I2C1 SDA  (modul pin 44)
 │ 4 │ SCL    │──────────── GPIO11 I2C1 SCL  (modul pin 38)
 └───┴────────┘
```
Modulda tartib odatda `VIN SCL SDA INT …  GND` — yana boshqacha, pinma-pin ulang.
Platada I2C uchun tashqi pull-up rezistor **yo'q** — pull-up datchik modulida bo'lishi kerak.

### J18 — NV10 kupyura qabul qiluvchi (vint klemma, 3 pin)

```
  J18                          U9 PC817                         CM5
 ┌───┬──────────┐        +12V ─ R10 10k ─┐
 │ 1 │ +12V     │                        ▼ anod (1)
 │ 2 │ GND      │                       LED ─────── kollektor (4) ── GPIO15 (modul pin 51)
 │ 3 │ impuls   │──────── katod (2) ─────┘           emitter  (3) ── GND
 └───┴──────────┘
```
NV10 kupyurani qabul qilganda 3-pinni impuls bilan GND ga tortadi → optron
yonadi → GPIO15 LOW bo'ladi. GPIO15 da tashqi pull-up yo'q — kod ichki
pull-up yoqadi. NV10 **pulse** rejimida bo'lishi kerak; bir impuls necha
so'm ekani `BILL_PULSE_VALUE` bilan beriladi (standart 1000).
API: `GET /payment`, `POST /payment/reset`.

---

## 3. U6 — sath o'zgartirgich (TXS0108E / HW-221, ZC323900)

A tomoni CM5 (3.3V), B tomoni datchiklar (5V). `VA` = +3.3V, `VB` = +5V, `OE` = +3.3V (doim yoqiq).

| A pin | A tarmoq | CM5 GPIO | ⇄ | B pin | B tarmoq |
|---|---|---|---|---|---|
| A1 (2) | UART2_RX | GPIO5 | ⇄ | B1 (19) | J10.3 |
| A2 (3) | UART2_TX | GPIO4 | ⇄ | B2 (18) | J10.4 |
| A3 (4) | UART3_RX | GPIO9 | ⇄ | B3 (17) | J13.3 |
| A4 (5) | UART3_TX | GPIO8 | ⇄ | B4 (16) | J13.4 |
| A5 (6) | UART4_RX | GPIO13 | ⇄ | B5 (15) | J16.3 |
| A6 (7) | UART4_TX | GPIO12 | ⇄ | B6 (14) | J16.4 |
| A7 (8) | "58" | GPIO3 | ⇄ | B7 (13) | U8 DAT — **pin kesilgan, ishlatilmaydi** |
| A8 (9) | "56" | GPIO2 | ⇄ | B8 (12) | U8 CLK — **pin kesilgan, ishlatilmaydi** |

> Sxemada GPIO2/3 tarmoqlari `56` va `58` deb nomlangan — bu **modul pin
> raqamlari teskari** yozilgan: tarmoq `58` aslida modul pin 56 (GPIO3),
> tarmoq `56` — modul pin 58 (GPIO2). Jadvaldagi GPIO'lar PCB'dagi haqiqiy
> ulanish bo'yicha.

---

## 4. CM5 GPIO xaritasi (ishlatilganlari)

| GPIO | Modul pin | Vazifa | Ulagich |
|---|---|---|---|
| GPIO2 | 58 | HX711 DAT (to'g'ridan-to'g'ri sim) | J19 |
| GPIO3 | 56 | HX711 CLK (to'g'ridan-to'g'ri sim) | J19 |
| GPIO4 | 54 | UART2 TX | J10 |
| GPIO5 | 34 | UART2 RX | J10 |
| GPIO6 | 30 | I2C3 SDA | J6 |
| GPIO7 | 37 | I2C3 SCL | J6 |
| GPIO8 | 39 | UART3 TX | J13 |
| GPIO9 | 40 | UART3 RX | J13 |
| GPIO10 | 44 | I2C1 SDA | J8 |
| GPIO11 | 38 | I2C1 SCL | J8 |
| GPIO12 | 31 | UART4 TX | J16 |
| GPIO13 | 28 | UART4 RX | J16 |
| GPIO15 | 51 | NV10 impuls (PC817 orqali) | J18 |
| FAN_PWM | 19 | Ventilyator PWM (R4 10k pull-up) | J7 |
| FAN_TACHO | 16 | Ventilyator aylanish datchigi | J7 |

---

## 5. Quvvat

```
 J12 DC jack ─┐
 J11 klemma ──┴─ +12V ─┬─ C10 680µF
                      ├─ J13.1 tonometr, J16.1 printer, J18.1 NV10
                      ├─ J14, J15 (JWT 3.96 mm, 12V chiqish)
                      └─ U7 LM2596S-5 ─ L1 33µH / D3 1N5824 ─ C11 220µF ─ J17 (5V klemma)
                                                                │
                                                               F1 saqlagich
                                                                │
                                                               +5V ─ CM5, J1 USB-C, J10, U6 VB, J7 ventilyator
 CM5 ichki stabilizatori ─ +3.3V ─ J6, J8, U6 VA/OE, U8 HX711 (qayta ulangan)
```

## 6. Boshqa ulagichlar

| Ulagich | Vazifa |
|---|---|
| J1 | USB-C (USB 2.0, +5V) |
| J2 | USB 3.0 A (ikki qavatli) |
| J3 | HDMI |
| U5 | Ethernet (MagJack), J9 — Ethernet markaziy uchlari (TR0–TR3_TAP) |
| J4 (2×7) | Xizmat jumperlari: nRPIBOOT, EEPROM_nWP, SYNC_OUT, USBOTG, PMIC_ENABLE, PWR_BUT (har biri GND bilan juft) |
| J5 (1×3) | WL_nDis / BT_nDis (Wi-Fi / Bluetooth o'chirish jumperi) |
| J7 (JST SH 4) | Ventilyator: 1 +5V, 2 PWM, 3 GND, 4 TACHO |
| J14, J15 | +12V chiqish |
| J17 | LM2596 dan 5V chiqish |
| SW1 | Quvvat tugmasi (PWR_BUT) |
| BT1 | RTC batareyasi (VBAT) |
| D1 / D2 | Faollik / quvvat LEDlari |

---

## 7. Dasturiy sozlash

`/boot/firmware/config.txt`, `[cm5]` bo'limi:

```ini
[cm5]
dtoverlay=uart4                 # J16 printer   -> /dev/ttyAMA4
dtoverlay=uart2                 # J10 bo'y      -> /dev/ttyAMA2
dtoverlay=uart3                 # J13 tonometr  -> /dev/ttyAMA3
dtoverlay=i2c1-pi5,pins_10_11   # J8 SpO2       -> /dev/i2c-1
dtoverlay=i2c3-pi5              # J6 harorat    -> /dev/i2c-3
dtoverlay=dwc2,dr_mode=host
```

> ⚠️ `dtparam=i2c_arm=on` ni **yoqmang** — u I2C1 ni GPIO2/3 ga o'tkazadi,
> u yerda HX711 turibdi va tarozi ishlamay qoladi.

Tekshirish:

```bash
ls /dev/ttyAMA2 /dev/ttyAMA3 /dev/ttyAMA4 /dev/i2c-1 /dev/i2c-3
pinctrl get 2-15          # GPIO rejimlari: 6/7 = SDA3/SCL3, 10/11 = SDA1/SCL1
i2cdetect -y -r 3         # 5a — harorat datchigi
i2cdetect -y -r 1         # 57 — pulsoksimetr
```

Barcha pinlar kodda bir joyda: `backend/server.py` boshidagi `PINLAR` bloki.

---

## 8. Kamera va yuz tanish (2026-11-22)

### USB kamera

- Kamera: **Xmedia "Webcam gadget"** (`4653:3344`), UVC, MJPG 1280×720 @ 25 fps, ichida mikrofon bor.
- J2 ning ikkala porti ham ishlaydi, VBUS ikkalasida ham bor (PCB: A1/B1 → F1 → +5V, 0.23 mm dorojka).
  Tekshiruvda kamera B portda (xhci-hcd.1), sensorli ekran A portda (xhci-hcd.0) edi.
- Kamera ulanganda EXT5V 5.19 V → 5.08 V ga tushadi, quvvat yetishmasligi yo'q (`vcgencmd get_throttled` = 0x0).
- Avval "kamera yonmayapti" deyilgani plata nosozligi emas edi — kamera ulanmagan / kontakt yomon bo'lgan.

### Chromium kamerani ochmasligi

Chromium 156 kamerani PipeWire + xdg-desktop-portal orqali ochishga urinadi va bu platada
**osilib qoladi**: `enumerateDevices()` / `getUserMedia()` hech qachon javob bermaydi,
ekranda kamera tasviri chiqmaydi. Yechim — PipeWire kamerani o'chirish:

```bash
chromium --start-fullscreen \
  --use-fake-ui-for-media-stream \
  --disable-features=WebRtcPipeWireCamera \
  http://localhost:3000
```

`--use-fake-ui-for-media-stream` kamera ruxsatini so'ramasdan beradi (kiosk uchun).
Bu bayroqlar hali avtomatik ishga tushirishga qo'shilmagan.

### Yuz tanish

- Brauzer (face-api.js TinyFaceDetector) har 300 ms da yuz bor-yo'qligini tekshiradi;
  yuz to'g'ri turgan 2 ta ketma-ket kadrdan keyin `POST /face/identify` ga yuboradi.
- Backend InsightFace **buffalo_l** modeli bilan 512 o'lchamli vektor hisoblaydi
  (CM5 da ~1.3 s / kadr). Model `~/.insightface/models/buffalo_l` da (326 MB),
  birinchi ishlatilganda GitHub'dan o'zi yuklanadi — yangi platada internet kerak.
- Avval lokal keshdan (`backend/face_cache.sqlite3`), topilmasa serverdan qidiriladi.

Oqim:

| `/face/identify` javobi | Ekranda |
|---|---|
| `found` | "Bu sizmisiz? [ism]" — "Ha" yoki 6 s dan keyin o'lchovlarga |
| `not_found` | yangi mijoz: kadr saqlanadi → ism → tug'ilgan sana → jins → `POST /face/enroll` |
| "Yo'q, men emasman" | yangi mijoz sifatida davom etadi |
| `no_face` / `ambiguous` / `error` / `not_configured` | hech narsa, skanerlash davom etadi |

O'lchovlar oxirida `POST /submit` bilan `patient_id` ga yuboriladi; internet bo'lmasa
`pending_measurements.json` navbatiga yoziladi va keyin o'zi ketadi.
Mehmon rejimida serverga hech narsa yuborilmaydi.

### Server bilan aloqa (2026-11-23 holati)

1. API manzili o'zgardi: **`https://backend-micro.bodytester.uz/api`** (koddagi standart
   manzil yangilandi). Eski `bodytester-microservice.bodytester.uz` DNS da yo'q edi.
   `POST /api/clinic/devices/token/` ishlaydi (`serial_number` + `secret`).
   `/swagger/` admin login talab qiladi.
2. Qurilma seriya raqami: **`BT-001`** → platadagi `backend/.env` ga yozilgan.
3. Qoldi: `BODYTESTER_SECRET` (`dsk_…` kaliti) — backend dasturchisidan olinadi va
   `backend/.env` ga qo'yiladi. Kalitsiz yuborish o'chiq, faqat "Mehmon" rejimi ishlaydi.

(namuna: `backend/.env.example`; `backend/.env` git'ga tushmaydi).
