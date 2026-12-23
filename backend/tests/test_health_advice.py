import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import health_advice as h  # noqa: E402
import receipt_printer as rp  # noqa: E402


class Boundaries(unittest.TestCase):
    def lvl(self, item):
        return item["level"]

    def test_bmi_categories(self):
        # 170 sm: 18.5 -> 53.5 kg, 25 -> 72.25 kg, 30 -> 86.7 kg
        self.assertIn("normal", h.bmi_advice(60, 170)["title"])
        self.assertIn("kam vazn", h.bmi_advice(50, 170)["title"])
        self.assertIn("ortiqcha", h.bmi_advice(75, 170)["title"])
        self.assertIn("semizlik I", h.bmi_advice(90, 170)["title"])
        self.assertEqual(h.bmi_advice(120, 170)["level"], h.URGENT)
        self.assertIsNone(h.bmi_advice(None, 170))
        self.assertIsNone(h.bmi_advice("--", "0"))

    def test_bmi_child(self):
        self.assertIn("18 yoshgacha", h.bmi_advice(50, 160, age=12)["text"])

    def test_bp(self):
        self.assertEqual(h.bp_advice(118, 76)["level"], h.NORMAL)
        self.assertEqual(h.bp_advice(132, 80)["level"], h.WATCH)
        self.assertIn("gipertoniya I", h.bp_advice(140, 85)["title"])
        self.assertIn("gipertoniya II", h.bp_advice(150, 100)["title"])
        self.assertEqual(h.bp_advice(181, 90)["level"], h.URGENT)
        self.assertIn("past", h.bp_advice(85, 55)["title"])

    def test_temperature(self):
        self.assertEqual(h.temperature_advice("36.6")["level"], h.NORMAL)
        self.assertEqual(h.temperature_advice(37.6)["level"], h.WATCH)
        self.assertIn("isitma", h.temperature_advice(38.2)["title"])
        self.assertEqual(h.temperature_advice(40.1)["level"], h.URGENT)

    def test_spo2_pulse(self):
        self.assertEqual(h.spo2_advice(97)["level"], h.NORMAL)
        self.assertEqual(h.spo2_advice(92)["level"], h.DOCTOR)
        self.assertEqual(h.spo2_advice(88)["level"], h.URGENT)
        self.assertEqual(h.pulse_advice(72)["level"], h.NORMAL)
        self.assertEqual(h.pulse_advice(130)["level"], h.DOCTOR)

    def test_age(self):
        from datetime import date
        self.assertEqual(h.age_from("2000-06-15", today=date(2026, 6, 14)), 25)
        self.assertEqual(h.age_from("2000-06-15", today=date(2026, 6, 15)), 26)
        self.assertIsNone(h.age_from("xato"))

    def test_platform_text(self):
        res = h.assess({"weight": 92.5, "height": 174, "temperature": 38.4, "oxygen": 93,
                        "systolic": 185, "diastolic": 115, "pulse": 130}, age=50)
        text = h.recommendation_text(res)
        self.assertLessEqual(len(text), h.MAX_TEXT)
        self.assertTrue(text.startswith("Umumiy holat: SHOSHILINCH"))
        self.assertTrue(text.endswith(h.DISCLAIMER))
        self.assertIsNone(h.recommendation_text(h.assess({})))

    def test_receipt_ascii_and_width(self):
        body = rp.build_body({"weight": "92.5", "height": "174", "temperature": "38.4",
                              "oxygen": "93", "blood_pressure": "148/95", "pulse": "104",
                              "birth_date": "1980-05-01"})
        self.assertTrue(all(b < 128 for b in body))
        self.assertIn(b"TAVSIYALAR", body)
        self.assertNotIn(b"O'zbekistonda", body)
        self.assertIn(b"\x1b3", body)   # qator oralig'i kengaytirilgan

    def test_receipt_sentences_fit_one_line(self):
        # Chekda har gap bitta qatorga sig'sin (32 belgi) — so'z ko'chmasin
        vals = [h.bmi_advice(w, 170) for w in (40, 50, 60, 75, 90, 100, 120)]
        vals += [h.bp_advice(s, d) for s, d in ((185, 100), (165, 90), (145, 85), (132, 80), (85, 55), (115, 75))]
        vals += [h.temperature_advice(t) for t in (34, 36.6, 37.6, 38.3, 39.2, 40.2)]
        vals += [h.spo2_advice(o) for o in (85, 92, 94, 98)]
        vals += [h.pulse_advice(p) for p in (40, 55, 70, 110, 130)]
        for item in vals:
            head = f"BMI {item['value']}: {item['cat']}" if item["key"] == "bmi" else f"{item['name']}: {item['cat']}"
            self.assertLessEqual(len(head), 32, head)
            for sentence in item["short"]:
                self.assertLessEqual(len(sentence), 32, sentence)

    def test_greeting(self):
        self.assertEqual(rp.greeting("Asadbek Urunov"), "Asadbek, sizning ko'rsatkichlaringiz:")
        self.assertEqual(rp.greeting("  asadbek "), "Asadbek, sizning ko'rsatkichlaringiz:")
        self.assertEqual(rp.greeting("Асадбек"), "Asadbek, sizning ko'rsatkichlaringiz:")
        self.assertEqual(rp.greeting("Oʻtkir"), "O'tkir, sizning ko'rsatkichlaringiz:")
        for empty in (None, "", "Mehmon", "guest"):
            self.assertEqual(rp.greeting(empty), "Sizning ko'rsatkichlaringiz:")
        body = rp.build_body({"weight": "70", "height": "175", "name": "Asadbek"})
        self.assertIn(b"Asadbek, sizning", body)
        self.assertTrue(all(b < 128 for b in body))

    def test_wrap(self):
        for line in h.wrap("a " * 50 + "x" * 70):
            self.assertLessEqual(len(line), 32)


if __name__ == "__main__":
    unittest.main()
