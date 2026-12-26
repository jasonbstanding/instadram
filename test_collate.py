import io
import os
import tempfile
import unittest
from datetime import date
from unittest import mock

from PIL import Image

import collate


def bottle(id, bought=None, opened=None, finished=None, image="http://img"):
    return {"id": id, "title": f"Bottle {id}", "date_bought": bought,
            "date_opened": opened, "date_finished": finished, "image_lg": image}


def jpeg(size=(600, 900)):
    buffer = io.BytesIO()
    Image.new("RGB", size, "white").save(buffer, "JPEG")
    return buffer.getvalue()


class SelectTest(unittest.TestCase):
    def test_once_each_ordered_by_latest_event_in_year(self):
        bottles = [
            bottle(1, "2026-01-01", "2026-07-01", "2026-11-01"),
            bottle(2, "2026-03-01"),
            bottle(3, "2025-11-01", "2026-03-01", "2026-08-01"),
            bottle(4, "2025-01-01", None, "2027-01-01"),
        ]
        self.assertEqual([b["id"] for b in collate.select_bottles(bottles, 2026)], [2, 3, 1])
        self.assertEqual([b["id"] for b in collate.select_bottles(bottles, 2025)], [4, 3])


class RunTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = folder.name
        self.bottles = [bottle(i, "2026-01-01") for i in range(5)]
        self.photo = mock.Mock(content=jpeg())
        for patch in (
            mock.patch.object(collate, "OUTPUT_DIR", self.out),
            mock.patch.object(collate, "load_dotenv"),
            mock.patch.dict(os.environ, {"WP_URL": "http://wp", "WP_JWT": "t"}, clear=True),
            mock.patch.object(collate.requests, "get", side_effect=self.get),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.post = mock.patch.object(collate.requests, "post").start()
        self.addCleanup(mock.patch.stopall)

    def get(self, url, **kwargs):
        if url.endswith("/whisky"):
            return mock.Mock(json=lambda: self.bottles)
        return self.photo

    def size(self, name):
        with Image.open(os.path.join(self.out, name)) as image:
            return image.size

    def test_outputs_with_incomplete_last_row(self):
        self.assertEqual(collate.main(["2026"]), 0)
        self.assertEqual(self.size("collage-2026-full.jpg"), (1200, 1066))
        self.assertEqual(self.size("collage-2026-social.jpg"), (1080, 1350))
        with Image.open(os.path.join(self.out, "collage-2026-full.jpg")) as image:
            self.assertLess(sum(image.getpixel((1000, 800))), 30)  # empty cell is black
        self.post.assert_not_called()

    def test_default_year_is_last_year(self):
        with mock.patch.object(collate, "date") as fake:
            fake.today.return_value = date(2027, 1, 7)
            self.assertEqual(collate.main([]), 0)
        self.assertIn("collage-2026-full.jpg", os.listdir(self.out))

    def test_no_bottles_writes_nothing(self):
        self.assertEqual(collate.main(["2001"]), 1)
        self.assertEqual(os.listdir(self.out), [])

    def test_bottle_without_photo_is_named_and_left_out(self):
        self.bottles[0]["image_lg"] = None
        with self.assertLogs(level="WARNING") as logs:
            self.assertEqual(len(collate.fetch_tiles(self.bottles)), 4)
        self.assertIn("Bottle 0", logs.output[0])

    def test_broken_photo_writes_nothing(self):
        self.photo = mock.Mock(content=b"not an image")
        with self.assertLogs(level="ERROR") as logs:
            self.assertEqual(collate.main(["2026"]), 1)
        self.assertIn("Bottle 0", logs.output[0])
        self.assertEqual(os.listdir(self.out), [])

    def test_upload_sends_both_and_reports_original(self):
        self.post.return_value = mock.Mock(status_code=201, json=lambda: {
            "source_url": "http://wp/up/c-scaled.jpg",
            "media_details": {"original_image": "c.jpg"}})
        with self.assertLogs(level="INFO") as logs:
            self.assertEqual(collate.main(["2026", "--upload"]), 0)
        self.assertEqual(self.post.call_count, 2)
        self.assertIn("http://wp/up/c.jpg", "\n".join(logs.output))

    def test_rejected_upload_keeps_files(self):
        self.post.return_value = mock.Mock(status_code=403, text="no")
        self.assertEqual(collate.main(["2026", "--upload"]), 1)
        self.assertEqual(len(os.listdir(self.out)), 2)


if __name__ == "__main__":
    unittest.main()
