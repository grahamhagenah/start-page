"""The readers for each source, against saved samples, so a change that breaks one isn't published."""

import json
import tempfile
import unittest
from pathlib import Path

import build

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name):
    return (FIXTURES / name).read_text()


class Quotes(unittest.TestCase):
    def test_drops_rate_limit_notice(self):
        self.assertEqual(build.parse_quotes(json.loads(fixture("zenquotes.json"))), [["Less, but better.", "Dieter Rams"]])

    def test_one_quote_a_day_kept_between_builds(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "quotes.json"
            first = build.quotes_by_day(["2026-11-28", "2026-11-29"], [["A", "a"], ["B", "b"], ["C", "c"]], log)
            self.assertEqual(first, {"2026-11-28": ["A", "a"], "2026-11-29": ["B", "b"]})
            # A later build the same day, with a different batch: the days already chosen keep their quotes,
            # and the new day gets one not used yet.
            later = build.quotes_by_day(["2026-11-28", "2026-11-29", "2026-11-30"], [["A", "a"], ["D", "d"]], log)
            self.assertEqual(later, {"2026-11-28": ["A", "a"], "2026-11-29": ["B", "b"], "2026-11-30": ["D", "d"]})

    def test_reuses_rather_than_leaving_a_day_bare(self):
        with tempfile.TemporaryDirectory() as folder:
            days = build.quotes_by_day(["2026-11-28", "2026-11-29"], [["A", "a"]], Path(folder) / "quotes.json")
            self.assertEqual(set(map(tuple, days.values())), {("A", "a")})


class Painting(unittest.TestCase):
    def test_reads_artwork(self):
        item = build.parse_painting({"id": 27992, "title": "A Sunday on La Grande Jatte — 1884",
                                     "artist_display": "Georges Seurat\nFrench, 1859–1891", "date_display": "1884–86",
                                     "image_id": "2d484387-2509-5e8e-2c43-22f9981972eb"})
        self.assertEqual(item["author"], "Georges Seurat")
        self.assertEqual(item["link"], "https://www.artic.edu/artworks/27992")
        self.assertEqual(item["image"], "https://www.artic.edu/iiif/2/2d484387-2509-5e8e-2c43-22f9981972eb/full/843,/0/default.jpg")

    def test_no_image(self):
        self.assertIsNone(build.parse_painting({"id": 1, "title": "x", "image_id": None}))


class Images(unittest.TestCase):
    def test_failed_download_keeps_original_address(self):
        build.fetch_bytes = lambda url, timeout=30: (_ for _ in ()).throw(OSError("blocked"))
        item = {"image": "https://example.org/a.jpg"}
        build.localize_images([item, {"image": ""}])
        self.assertEqual(item["image"], "https://example.org/a.jpg")

    def test_downloaded_image_is_served_locally(self):
        build.fetch_bytes = lambda url, timeout=30: b"jpeg"
        item = {"image": "https://example.org/b.jpg"}
        build.localize_images([item])
        self.assertTrue(item["image"].startswith("img/"))
        self.assertEqual((build.OUT / item["image"]).read_bytes(), b"jpeg")


class Page(unittest.TestCase):
    def test_script_json_cannot_close_the_script(self):
        text = build.script_json({"x": "</script><b>&"})
        self.assertNotIn("</script>", text)
        self.assertEqual(json.loads(text), {"x": "</script><b>&"})

    def test_template_has_data_slot(self):
        self.assertIn("/*DATA*/null", (build.ROOT / "template.html").read_text())


if __name__ == "__main__":
    unittest.main()
