"""NV10 kupyura qabul qiluvchi, J18 (PLATA.md, "J18 — NV10").

Ulanish:  J18.3 (NV10 credit/pulse chiqishi, ochiq kollektor)
          -> PC817 (U9) LED katodi; anod R10 10k orqali +12V
          PC817 kollektori -> GPIO15 (CM5 modul pin 51), emitter -> GND

NV10 kupyurani qabul qilganda chiqishni impuls bilan LOW ga tortadi ->
optron yonadi -> GPIO15 LOW. Platada GPIO15 uchun tashqi pull-up YO'Q,
shuning uchun ichki pull-up yoqiladi. Har bir tushuvchi front = 1 impuls.

NV10 "pulse" rejimida bo'lishi kerak; bitta kupyura uchun nechta impuls
berishi NV10 ning o'zida sozlanadi. Bir impuls necha so'm —
BILL_PULSE_VALUE (muhit o'zgaruvchisi).
"""

import os
import threading
from datetime import timedelta

import gpiod
from gpiod.line import Bias, Direction, Edge

CHIP = "/dev/gpiochip0"
PIN = 15
PULSE_VALUE = int(os.getenv("BILL_PULSE_VALUE", "1000"))


class BillAcceptor:
    def __init__(self, chip=CHIP, pin=PIN):
        self.pin = pin
        self._pulses = 0
        self._lock = threading.Lock()
        self._req = gpiod.request_lines(
            chip,
            consumer="NV10",
            config={pin: gpiod.LineSettings(
                direction=Direction.INPUT,
                edge_detection=Edge.FALLING,
                bias=Bias.PULL_UP,
                debounce_period=timedelta(milliseconds=10),
            )},
        )
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            if self._req.wait_edge_events(timedelta(seconds=1)):
                n = len(self._req.read_edge_events())
                with self._lock:
                    self._pulses += n

    def status(self):
        with self._lock:
            pulses = self._pulses
        return {"pulses": pulses, "amount": pulses * PULSE_VALUE}

    def reset(self):
        with self._lock:
            self._pulses = 0
