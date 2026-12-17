"""Admin paroli testlari:  cd backend && ../venv/bin/python -m unittest discover tests"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import admin_auth as aa  # noqa: E402


class AdminAuthTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "pin.json")
        self.auth = aa.AdminAuth(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_default_pin_hashed_not_plain(self):
        text = open(self.path).read()
        self.assertNotIn(aa.DEFAULT_PIN, text)
        self.assertEqual(oct(os.stat(self.path).st_mode & 0o777), "0o600")
        self.assertIn("hash", json.loads(text))

    def test_login_and_token(self):
        token, err = self.auth.login(aa.DEFAULT_PIN)
        self.assertIsNone(err)
        self.assertTrue(self.auth.valid(token))
        self.assertFalse(self.auth.valid("boshqa"))
        self.assertFalse(self.auth.valid(None))
        self.auth.logout(token)
        self.assertFalse(self.auth.valid(token))

    def test_wrong_pin(self):
        token, err = self.auth.login("xato")
        self.assertIsNone(token)
        self.assertIn("1/5", err)

    def test_lockout_after_5(self):
        for _ in range(5):
            self.auth.login("xato")
        token, err = self.auth.login(aa.DEFAULT_PIN)     # to'g'risi ham bloklangan
        self.assertIsNone(token)
        self.assertIn("Bloklangan", err)
        with mock.patch.object(aa.time, "time", return_value=aa.time.time() + aa.LOCK_SECONDS + 1):
            token, err = self.auth.login(aa.DEFAULT_PIN)
        self.assertIsNotNone(token)

    def test_token_expires(self):
        token, _ = self.auth.login(aa.DEFAULT_PIN)
        with mock.patch.object(aa.time, "time", return_value=aa.time.time() + aa.TOKEN_TTL + 1):
            self.assertFalse(self.auth.valid(token))

    def test_change_pin(self):
        token, _ = self.auth.login(aa.DEFAULT_PIN)
        self.assertIsNotNone(self.auth.change("xato", "yangi1234"))   # eski noto'g'ri
        self.assertIsNotNone(self.auth.change(aa.DEFAULT_PIN, "12"))  # juda qisqa
        self.assertIsNone(self.auth.change(aa.DEFAULT_PIN, "yangi1234"))
        self.assertFalse(self.auth.valid(token))                      # sessiyalar yopildi
        self.assertIsNone(self.auth.login(aa.DEFAULT_PIN)[0])
        # fayldan qayta o'qilganda ham yangi parol ishlaydi
        self.assertIsNotNone(aa.AdminAuth(self.path).login("yangi1234")[0])


if __name__ == "__main__":
    unittest.main()
