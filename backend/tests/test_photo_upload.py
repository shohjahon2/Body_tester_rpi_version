"""
Rasm yuborish testlari — qurilma va internetsiz.
Ishga tushirish:  cd backend && ../venv/bin/python -m unittest discover tests -v
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bodytester_api as bt  # noqa: E402
import photo_upload as pu  # noqa: E402


def make_jpeg(w=1920, h=1080):
    img = np.full((h, w, 3), 128, dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    return buf.tobytes()


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def upload_photo(self, patient_id, jpeg):
        self.calls.append((patient_id, len(jpeg)))
        return self.responses.pop(0)


class PrepareJpegTest(unittest.TestCase):
    def test_resizes_long_side(self):
        out = pu.prepare_jpeg(make_jpeg(1920, 1080))
        img = cv2.imdecode(np.frombuffer(out, np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(max(img.shape[:2]), 1280)
        self.assertLess(len(out), pu.MAX_BYTES)

    def test_small_image_kept(self):
        out = pu.prepare_jpeg(make_jpeg(640, 480))
        img = cv2.imdecode(np.frombuffer(out, np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(img.shape[:2], (480, 640))

    def test_garbage(self):
        self.assertIsNone(pu.prepare_jpeg(b"not an image"))


class ClassifyTest(unittest.TestCase):
    def test_codes(self):
        self.assertEqual(pu.classify(200), pu.SAVED)
        self.assertEqual(pu.classify(400), pu.REENCODE)
        for code in (403, 404):
            self.assertEqual(pu.classify(code), pu.DROP)
        for code in (401, 429, 502, 503, 500):
            self.assertEqual(pu.classify(code), pu.RETRY)

    def test_schedule(self):
        self.assertEqual([pu.next_delay(n) for n in (1, 2, 3, 4, 9)],
                         [30, 120, 600, 1800, 1800])


class FrameStoreTest(unittest.TestCase):
    def test_pop_once(self):
        fs = pu.FrameStore()
        fid = fs.put(b"x", patient_id=5, has_photo=False, embedding=[])
        self.assertEqual(fs.pop(fid)["patient_id"], 5)
        self.assertIsNone(fs.pop(fid))
        self.assertIsNone(fs.pop(None))

    def test_expired(self):
        fs = pu.FrameStore()
        fid = fs.put(b"x", patient_id=5, has_photo=False, embedding=[])
        with mock.patch.object(pu.time, "time", return_value=pu.time.time() + 3600):
            self.assertIsNone(fs.pop(fid))


class PhotoQueueTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def queue(self, responses):
        client = FakeClient(responses)
        return pu.PhotoQueue(client, self.dir), client

    def test_saved_removes_and_remembers(self):
        q, c = self.queue([(200, "saved", None)])
        q.enqueue(7, make_jpeg(100, 100))
        self.assertIsNone(q.process_due())
        self.assertEqual(q.pending(), 0)
        self.assertTrue(q.known_has_photo(7))
        # diskda ham saqlangan
        self.assertTrue(pu.PhotoQueue(c, self.dir).known_has_photo(7))

    def test_retry_survives_restart(self):
        q, c = self.queue([(502, "502: x", None)])
        q.enqueue(7, make_jpeg(100, 100))
        wait = q.process_due()
        self.assertGreater(wait, 20)
        # "o'chib yondi": yangi navbat diskdan o'qiydi
        c2 = FakeClient([(200, "saved", None)])
        q2 = pu.PhotoQueue(c2, self.dir)
        self.assertEqual(q2.pending(), 1)
        q2.process_due(now=pu.time.time() + 31)
        self.assertEqual(q2.pending(), 0)
        self.assertEqual(len(c2.calls), 1)

    def test_network_error_retries(self):
        q, _ = self.queue([(None, "timeout", None)])
        q.enqueue(7, make_jpeg(100, 100))
        q.process_due()
        self.assertEqual(q.pending(), 1)

    def test_429_uses_retry_after(self):
        q, _ = self.queue([(429, "429", 90)])
        q.enqueue(7, make_jpeg(100, 100))
        wait = q.process_due()
        self.assertTrue(80 < wait <= 90, wait)

    def test_404_dropped(self):
        q, c = self.queue([(404, "404: topilmadi", None)])
        q.enqueue(7, make_jpeg(100, 100))
        q.process_due()
        self.assertEqual(q.pending(), 0)
        self.assertIsNone(q.known_has_photo(7))

    def test_400_reencodes_once_then_drops(self):
        q, c = self.queue([(400, "400", None), (400, "400", None)])
        q.enqueue(7, make_jpeg(100, 100))
        q.process_due()
        self.assertEqual(q.pending(), 1)      # qayta kodlandi
        q.process_due()
        self.assertEqual(q.pending(), 0)      # ikkinchisida tashlandi
        self.assertEqual(len(c.calls), 2)

    def test_gives_up_after_24h(self):
        q, _ = self.queue([(503, "503", None)])
        q.enqueue(7, make_jpeg(100, 100))
        q.process_due(now=pu.time.time() + pu.GIVE_UP_AFTER + 1)
        self.assertEqual(q.pending(), 0)

    def test_same_patient_replaces(self):
        q, _ = self.queue([])
        q.enqueue(7, make_jpeg(100, 100))
        q.enqueue(7, make_jpeg(100, 100))
        q.enqueue(8, make_jpeg(100, 100))
        self.assertEqual(q.pending(), 2)

    def test_remember_ignores_missing(self):
        q, _ = self.queue([])
        q.remember(7, None)                   # PR #5 yo'q — kelmadi
        self.assertIsNone(q.known_has_photo(7))
        q.remember(7, False)
        self.assertIs(q.known_has_photo(7), False)


class ClientUploadTest(unittest.TestCase):
    def client(self, statuses):
        c = bt.BodytesterClient("https://x/api", "s", "k")
        c._get_token = mock.Mock(return_value="tok")
        resps = []
        for code in statuses:
            r = mock.Mock(status_code=code, headers={"Retry-After": "45"})
            r.json.return_value = {"detail": "xato"}
            resps.append(r)
        c.session.post = mock.Mock(side_effect=resps)
        return c

    def test_multipart_field(self):
        c = self.client([200])
        self.assertEqual(c.upload_photo(12, b"jpg")[0], 200)
        args, kwargs = c.session.post.call_args
        self.assertTrue(args[0].endswith("/clinic/patients/12/photo/"))
        self.assertEqual(kwargs["files"]["photo"], ("face.jpg", b"jpg", "image/jpeg"))
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer tok")
        self.assertEqual(kwargs["timeout"], 20)

    def test_401_refreshes_once(self):
        c = self.client([401, 200])
        self.assertEqual(c.upload_photo(12, b"jpg")[0], 200)
        self.assertEqual(c._get_token.call_args_list[1], mock.call(force=True))

    def test_403_not_retried(self):
        c = self.client([403])
        self.assertEqual(c.upload_photo(12, b"jpg")[0], 403)
        self.assertEqual(c.session.post.call_count, 1)

    def test_429_retry_after(self):
        c = self.client([429])
        self.assertEqual(c.upload_photo(12, b"jpg"), (429, mock.ANY, 45))

    def test_network_error(self):
        c = self.client([])
        c.session.post = mock.Mock(side_effect=bt.requests.ConnectionError("yo'q"))
        status, _, _ = c.upload_photo(12, b"jpg")
        self.assertIsNone(status)


if __name__ == "__main__":
    unittest.main()
