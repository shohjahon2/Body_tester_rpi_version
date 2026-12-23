import os
import stat
import tempfile
import unittest

import device_config as dc


class DeviceConfigTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, ".env")
        with open(self.path, "w") as f:
            f.write("# izoh\nBODYTESTER_SERIAL=old-1\nBODYTESTER_SECRET=dsk_oldsecret123\nOTHER=x\n")

    def tearDown(self):
        self.dir.cleanup()

    def test_write_replaces_keeps_others(self):
        dc.write_env({"BODYTESTER_SERIAL": "new-2", "BODYTESTER_SECRET": "dsk_New_Secret-99"}, self.path)
        env = dc.read_env(self.path)
        self.assertEqual(env["BODYTESTER_SERIAL"], "new-2")
        self.assertEqual(env["BODYTESTER_SECRET"], "dsk_New_Secret-99")
        self.assertEqual(env["OTHER"], "x")
        self.assertIn("# izoh", open(self.path).read())
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)
        self.assertEqual(dc.read_env(self.path + ".bak")["BODYTESTER_SERIAL"], "old-1")

    def test_write_appends_missing(self):
        dc.write_env({"NEWKEY": "1"}, self.path)
        self.assertEqual(dc.read_env(self.path)["NEWKEY"], "1")

    def test_validate(self):
        self.assertIsNone(dc.validate("bt-001", "dsk_Abc-123_xyz"))
        self.assertIsNotNone(dc.validate("", "dsk_Abc-123_xyz"))
        self.assertIsNotNone(dc.validate("bt 001", "dsk_Abc-123_xyz"))
        self.assertIsNotNone(dc.validate("bt-001", "short"))
        self.assertIsNotNone(dc.validate("bt-001", "dsk_abc\nBODYTESTER_X=1"))

    def test_normalize_url(self):
        self.assertEqual(dc.normalize_url(" https://api.klinika.uz/api/ "), ("https://api.klinika.uz/api", None))
        self.assertEqual(dc.normalize_url("http://192.168.1.10:8000/api")[0], "http://192.168.1.10:8000/api")
        for bad in ("", "api.klinika.uz", "ftp://x.uz/api", "https://", "https://x.uz/api?a=1", "https://x .uz/api"):
            self.assertIsNotNone(dc.normalize_url(bad)[1], bad)

    def test_mask(self):
        m = dc.mask_secret("dsk_ABCDEFGHIJKLMNOP1234")
        self.assertEqual(m, "dsk_…1234")
        self.assertNotIn("EFGH", m)


if __name__ == "__main__":
    unittest.main()
