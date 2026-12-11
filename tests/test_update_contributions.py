"""Offline tests for scripts/update_contributions.py (no network)."""
import copy
import json
import sys
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import update_contributions as uc  # noqa: E402


def pr(state, merged_at=None, closed_at=None, updated_at="2026-12-04T09:44:41Z", login="niteshb3495", title="t"):
    return {"state": state, "merged_at": merged_at, "closed_at": closed_at, "updated_at": updated_at,
            "user": {"login": login}, "title": title}


class ClassifyTests(unittest.TestCase):
    def test_merged(self):
        self.assertEqual(uc.classify(pr("closed", merged_at="2026-12-04T03:08:40Z")), ("Merged", "2026-12-04"))

    def test_open_is_in_review(self):
        self.assertEqual(uc.classify(pr("open")), ("In review", None))

    def test_closed_unmerged(self):
        self.assertEqual(uc.classify(pr("closed", closed_at="2026-12-07T12:28:19Z")), ("Closed", None))

    def test_utc_to_berlin_date(self):
        # 23:30 UTC is 00:30 the next day in Berlin (CET).
        self.assertEqual(uc.berlin_date("2026-12-06T23:30:00Z"), "2026-12-07")


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(uc.DATA.read_text(encoding="utf-8"))

    def test_order_merged_review_closed(self):
        d = copy.deepcopy(self.data)
        fakes = {
            ("phoenixframework/phoenix_live_view", 4526): pr("closed", closed_at="2026-12-07T12:28:19Z"),
            ("rs/zerolog", 852): pr("open"),
            ("sharkdp/bat", 4191): pr("closed", merged_at="2026-12-04T03:08:40Z"),
            ("rrrene/credo", 1326): pr("open"),
        }
        uc.refresh(d, fetch=lambda r, n: fakes.get((r, n), pr("open")), today="2026-12-08")
        out = uc.render(d)
        pos = [out.find(x) for x in ("sharkdp/bat", "rs/zerolog", "rrrene/credo", "phoenixframework/phoenix_live_view")]
        self.assertEqual(pos, sorted(pos))
        self.assertIn(">Closed <time", out)

    def test_saving_only_when_set(self):
        d = copy.deepcopy(self.data)
        for c in d["contributions"]:
            c.setdefault("status", "In review")
            c.setdefault("last_updated", "2026-12-04")
            c.setdefault("title", "t")
        self.assertNotIn("Measured CI saving", uc.render(d))
        d["contributions"][1]["saving"] = "example text"
        self.assertEqual(uc.render(d).count("Measured CI saving"), 1)

    def test_html_is_escaped(self):
        d = copy.deepcopy(self.data)
        for c in d["contributions"]:
            c.setdefault("status", "In review")
            c.setdefault("last_updated", "2026-12-04")
            c["title"] = "<script>x</script>"
        out = uc.render(d)
        self.assertNotIn("<script>", out)
        self.assertIn("&lt;script&gt;", out)

    def test_foreign_author_rejected(self):
        d = copy.deepcopy(self.data)
        with self.assertRaises(RuntimeError):
            uc.refresh(d, fetch=lambda r, n: pr("open", login="someone-else"))

    def test_api_failure_writes_nothing(self):
        def boom(r, n):
            raise urllib.error.URLError("offline")
        d = copy.deepcopy(self.data)
        with self.assertRaises(urllib.error.URLError):
            uc.refresh(d, fetch=boom)

    def test_page_has_markers_and_committed_block_matches_data(self):
        page = uc.PAGE.read_text(encoding="utf-8")
        self.assertIn(uc.START, page)
        self.assertIn(uc.END, page)
        self.assertEqual(uc.splice(page, uc.render(self.data)), page, "page is out of sync with data/contributions.json")


if __name__ == "__main__":
    unittest.main()
