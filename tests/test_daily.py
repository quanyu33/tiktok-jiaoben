"""Offline regression tests for daily rank refresh and interrupted runs."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import db
import fastmoss_client as fm


class DailyRefresh(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = patch.object(db, "DB_PATH", Path(tmp.name) / "test.db")
        path.start()
        self.addCleanup(path.stop)
        db.init_db()
        client = patch.object(fm, "FastMossClient")
        self.api = client.start().return_value
        self.addCleanup(client.stop)
        self.api.get_quota.return_value = {}
        self.api.get_top_selling_products.return_value = [{"product_id": "1"}]
        self.api.get_product_videos.return_value = [{"video_id": "101", "play_count": 100}]

    def test_repeat_and_next_day(self):
        # The same product appears in both enabled categories.
        run = fm.sync_enabled_categories
        self.assertEqual(run("2026-12-28")["api_calls"], {"topSelling": 2, "videoList": 1})
        self.assertEqual(run("2026-12-28")["api_calls"], {"topSelling": 0, "videoList": 0})
        conn = db.get_conn()
        self.addCleanup(conn.close)
        with conn:
            conn.execute("UPDATE videos SET status='analyzed', raw_transcript='kept'")
        self.api.get_product_videos.return_value = [
            {"video_id": "101", "play_count": 500}, {"video_id": "102"}]
        self.assertEqual(run("2026-12-29")["api_calls"], {"topSelling": 2, "videoList": 1})
        self.assertEqual(conn.execute("SELECT count(*) FROM videos").fetchone()[0], 2)
        row = conn.execute("SELECT first_seen_date,play_count,status,raw_transcript FROM videos WHERE video_id='101'").fetchone()
        self.assertEqual(tuple(row), ("2026-12-28", 500, "analyzed", "kept"))

    def test_resume_and_retry_unpublished(self):
        self.api.get_top_selling_products.side_effect = [
            [{"product_id": "1"}, {"product_id": "2"}], [], [{"product_id": "3"}]]
        self.api.get_product_videos.side_effect = [[], RuntimeError("offline"), [], []]
        run = fm.sync_enabled_categories
        with self.assertRaises(RuntimeError):
            run("2026-12-28")
        self.assertEqual(run("2026-12-28")["api_calls"], {"topSelling": 1, "videoList": 1})
        self.assertEqual(run("2026-12-28")["api_calls"], {"topSelling": 1, "videoList": 1})
        calls = self.api.get_product_videos.call_args_list
        self.assertEqual([c.kwargs["product_id"] for c in calls], ["1", "2", "2", "3"])


if __name__ == "__main__":
    unittest.main()
