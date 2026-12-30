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


class OrderTest(unittest.TestCase):
    def test_distillery_then_official_first(self):
        def named(id, distillery, bottler):
            return {**bottle(id), "distillery": distillery, "bottler": bottler}

        bottles = [
            named(1, "", ""),
            named(2, "bowmore", ""),
            named(3, "Ardbeg", "Zed"),
            named(4, "Ardbeg", "Able &amp; Co"),
            named(5, "Ardbeg", ""),
            named(6, "Ardbeg", ""),
        ]
        ordered = sorted(bottles, key=collate.distillery_order)
        self.assertEqual([b["id"] for b in ordered], [5, 6, 4, 3, 2, 1])


class TallyTest(unittest.TestCase):
    def setUp(self):
        self.bottles = [
            {**bottle(1, "2026-01-05", None, "2026-12-01"), "distillery": "", "bottler": "A &amp; B"},
            {**bottle(2, "2025-03-01", "2026-03-01"), "distillery": "Oban", "bottler": ""},
            {**bottle(3, "2026-01-09"), "distillery": "Oban", "bottler": ""},
        ]

    def test_monthly(self):
        bought, opened, finished = collate.monthly_rows(self.bottles, 2026)
        self.assertEqual(bought, ["Bought", 2] + [0] * 11 + [2])
        self.assertEqual((opened[3], opened[-1]), (1, 1))
        self.assertEqual((finished[12], finished[-1]), (1, 1))

    def test_names_blank_last(self):
        self.assertEqual(collate.name_rows(self.bottles, 2026, "distillery", "Not recorded"),
                         [["Oban", 2, 1, 1, 0], ["Not recorded", 1, 1, 0, 1]])

    def test_content_escapes_once(self):
        content = collate.post_content(self.bottles, 2026, "http://s.jpg", "http://f.jpg")
        self.assertIn(">A &amp; B</a></td>", content)
        self.assertIn('href="http://f.jpg"><img src="http://s.jpg"', content)

    def test_links(self):
        rows = collate.linked_name_rows(self.bottles, 2026, "distillery", "Not recorded")
        app = "https://whisky.jasonbstanding.com/#/?distillery=Oban"
        self.assertEqual(rows[0], [("Oban", app), 2,
                                   (1, app + "&event=bought&year=2026"),
                                   (1, app + "&event=opened&year=2026"), 0])
        self.assertEqual(rows[1], ["Not recorded", 1, 1, 0, 1])
        # names go in the link exactly as the API sends them
        bottler = collate.linked_name_rows(self.bottles, 2026, "bottler", "Official")[0][0]
        self.assertTrue(bottler[1].endswith("?bottler=A%20%26amp%3B%20B"), bottler)
        total = collate.linked_monthly_rows(self.bottles, 2026)[0][-1]
        self.assertEqual(total, (2, "https://whisky.jasonbstanding.com/#/?event=bought&year=2026"))

    def test_none_term_is_blank(self):
        def named(id, distillery, bottler):
            return {**bottle(id, "2026-01-01"), "distillery": distillery, "bottler": bottler}

        bottles = [named(1, "(none)", "Zed"), named(2, "Oban", "Able"), named(3, "Oban", "(none)")]
        self.assertEqual([b["id"] for b in sorted(bottles, key=collate.distillery_order)], [3, 2, 1])

        rows = collate.linked_name_rows(bottles, 2026, "distillery", "Not recorded")
        app = "https://whisky.jasonbstanding.com/#/?distillery=%28none%29"
        self.assertEqual(rows[-1], [("Not recorded", app), 1,
                                    (1, app + "&event=bought&year=2026"), 0, 0])

        # one empty value alongside "(none)" would make the link's count wrong
        bottles.append(named(4, "", "Zed"))
        rows = collate.linked_name_rows(bottles, 2026, "distillery", "Not recorded")
        self.assertEqual(rows[-1], ["Not recorded", 2, 2, 0, 0])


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

    def test_order_is_in_file_names(self):
        self.assertEqual(collate.main(["2026", "--order", "distillery"]), 0)
        self.assertEqual(sorted(os.listdir(self.out)),
                         ["collage-2026-distillery-full.jpg", "collage-2026-distillery-social.jpg"])

    def respond(self, post_status):
        def post(url, **kwargs):
            if url.endswith("/media"):
                name = kwargs["files"]["file"][0]
                return mock.Mock(status_code=201, json=lambda: {"source_url": f"http://wp/{name}"})
            return mock.Mock(status_code=post_status, text="no", json=lambda: {"id": 7})
        self.post.side_effect = post

    def test_draft_post(self):
        self.respond(201)
        with self.assertLogs(level="INFO") as logs:
            self.assertEqual(collate.main(["2026", "--draft-post"]), 0)
        self.assertEqual(self.post.call_count, 3)
        sent = self.post.call_args.kwargs["json"]
        self.assertEqual((sent["status"], sent["title"]), ("draft", "Whisky in 2026"))
        self.assertIn('href="http://wp/collage-2026-full.jpg"><img src="http://wp/collage-2026-social.jpg"',
                      sent["content"])
        self.assertIn("post=7", "\n".join(logs.output))

    def test_rejected_draft_keeps_files(self):
        self.respond(403)
        self.assertEqual(collate.main(["2026", "--draft-post"]), 1)
        self.assertEqual(len(os.listdir(self.out)), 2)


if __name__ == "__main__":
    unittest.main()
