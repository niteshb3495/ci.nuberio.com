"""Offline tests for scripts/update_contributions.py (no network)."""
import contextlib
import copy
import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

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


class FetchTests(unittest.TestCase):
    def fetch(self):
        response = io.BytesIO(json.dumps(pr("open")).encode())
        with mock.patch.object(uc.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value = response
            result = uc.fetch_pr("sharkdp/bat", 4191)
        self.assertEqual(result["state"], "open")
        return urlopen.call_args.args[0]

    def test_sends_token_when_set(self):
        out = io.StringIO()
        err = io.StringIO()
        with mock.patch.dict(uc.os.environ, {"GITHUB_TOKEN": "test-token"}):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                req = self.fetch()
        self.assertEqual(req.get_header("Authorization"), "Bearer test-token")
        self.assertNotIn("test-token", out.getvalue() + err.getvalue())

    def test_unauthenticated_when_token_missing_or_empty(self):
        for value in (None, "", "  "):
            with self.subTest(value=value), mock.patch.dict(uc.os.environ, {}, clear=False):
                if value is None:
                    uc.os.environ.pop("GITHUB_TOKEN", None)
                else:
                    uc.os.environ["GITHUB_TOKEN"] = value
                req = self.fetch()
                self.assertFalse(req.has_header("Authorization"))
                self.assertEqual(req.get_header("Accept"), "application/vnd.github+json")

    def test_regeneration_preserves_measured_results_and_chart(self):
        page = uc.PAGE.read_text(encoding="utf-8")
        data = json.loads(uc.DATA.read_text(encoding="utf-8"))
        out = uc.splice(page, uc.render(data))
        a = page.index("<!-- results:start")
        b = page.index("<!-- results:end -->")
        results = page[a:b]
        self.assertIn("kovidgoyal/kitty #11168", results)
        self.assertIn("summary-overlap-before-after.webp", results)
        self.assertIn(results, out)


if __name__ == "__main__":
    unittest.main()
