import gpiod
import time

class HX711:
    def __init__(self, dat_pin=2, clk_pin=3, chip_path='/dev/gpiochip0', factor=14950.0):
        try:
            self.chip = gpiod.Chip(chip_path)
        except FileNotFoundError:
            self.chip = gpiod.Chip('/dev/gpiochip0')

        self.dat_pin = dat_pin
        self.clk_pin = clk_pin
        self.factor = factor
        self.offset = 0

        # Настройка DAT как вход
        self.dat_line = self.chip.request_lines(
            config={
                self.dat_pin: gpiod.LineSettings(
                    direction=gpiod.line.Direction.INPUT,
                    # CM5IO (qayta ulangan): DAT faqat ichki pull-down bilan to'g'ri
                    # o'qiladi; pull-up/AS_IS da doim HIGH ko'rinadi.
                    bias=gpiod.line.Bias.PULL_DOWN,
                )
            }
        )
        
        # Настройка CLK как выход с начальным значением LOW (INACTIVE)
        self.clk_line = self.chip.request_lines(
            config={
                self.clk_pin: gpiod.LineSettings(
                    direction=gpiod.line.Direction.OUTPUT,
                    output_value=gpiod.line.Value.INACTIVE # Вместо 0
                )
            }
        )

    def _wait_us(self, us):
        t = time.perf_counter() + us / 1e6
        while time.perf_counter() < t:
            pass

    def read_raw(self, timeout_s=1.0):
        """Bitta 24-bit o'lchov. HX711 javob bermasa None qaytaradi.

        Bit CLK tushgandan KEYIN o'qiladi: CM5IO platasida CLK HIGH paytida
        DAT liniyasiga CLK "o'tadi" (CLK HIGH da DAT ham HIGH ko'rinadi),
        CLK LOW bo'lgach esa haqiqiy bit turadi.
        """
        timeout = time.time() + timeout_s
        while self.dat_line.get_value(self.dat_pin) == gpiod.line.Value.ACTIVE:
            if time.time() > timeout:
                return None

        HIGH, LOW = gpiod.line.Value.ACTIVE, gpiod.line.Value.INACTIVE
        val = 0
        for _ in range(24):
            self.clk_line.set_value(self.clk_pin, HIGH)
            self.clk_line.set_value(self.clk_pin, LOW)
            self._wait_us(2)
            bit = self.dat_line.get_value(self.dat_pin) == HIGH
            val = (val << 1) | bit

        # 25-impuls: keyingi o'lchov uchun A kanal, gain 128
        self.clk_line.set_value(self.clk_pin, HIGH)
        self.clk_line.set_value(self.clk_pin, LOW)

        return val - 0x1000000 if val & 0x800000 else val

    def read_median(self, n=5, timeout_s=1.0):
        """n ta o'qishning medianasi (yakka xatolarni chiqarib tashlaydi). Javob yo'q bo'lsa None."""
        vals = [v for v in (self.read_raw(timeout_s) for _ in range(n)) if v is not None]
        if not vals:
            return None
        vals.sort()
        return vals[len(vals) // 2]

    def tare(self, times=10):
        """Bo'sh tarozi nol nuqtasi. HX711 javob bermasa RuntimeError."""
        v = self.read_median(times)
        if v is None:
            raise RuntimeError("HX711 javob bermayapti (DAT LOW bo'lmadi)")
        self.offset = v

    def get_weight(self):
        val = self.read_raw()
        if val is None:
            return None
        return (val - self.offset) / self.factor

    def cleanup(self):
        self.dat_line.release()
        self.clk_line.release()
        self.chip.close()