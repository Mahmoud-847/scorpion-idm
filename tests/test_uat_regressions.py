# -*- coding: utf-8 -*-
"""Problems found by the end-to-end acceptance run of 2.1.36."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "native_app"))
sys.path.insert(0, str(ROOT / "tests"))
import scorpion_qt as sq  # noqa: E402
from scorpion_cards import apply_schedule  # noqa: E402
from test_segment_steal import _make_engine  # noqa: E402


class UatRegressionTests(unittest.TestCase):
    def test_pause_all_also_stops_waiting_downloads(self):
        with tempfile.TemporaryDirectory() as td:
            e = _make_engine(Path(td))
            e.downloads = {s: {"id": s, "status": s} for s in ("queued", "scheduled", "completed", "error")}
            e.pause_all()  # closing the app keeps the queue for the next start
            self.assertEqual(e.downloads["queued"]["status"], "queued")
            e.pause_all(include_queued=True)
            self.assertEqual([d["status"] for d in e.downloads.values()], ["paused", "scheduled", "completed", "error"])

    def test_schedule_time_already_past_waits_for_tomorrow(self):
        now = time.strptime("2026-12-31 15:30", "%Y-%m-%d %H:%M")
        s = {"schedEnabled": False, "schedTime": "02:00", "schedLastFired": ""}
        apply_schedule(s, True, "02:00", now)
        self.assertEqual((s["schedEnabled"], s["schedLastFired"]), (True, "2026-12-31"))
        apply_schedule(s, True, "18:00", now)  # still ahead today
        self.assertEqual((s["schedTime"], s["schedLastFired"]), ("18:00", ""))
        s["schedLastFired"] = "2026-12-31"  # it ran; saving other settings must not run it again
        apply_schedule(s, True, "18:00", now)
        self.assertEqual(s["schedLastFired"], "2026-12-31")

    def test_long_names_are_shortened_and_keep_their_extension(self):
        name = sq.sanitize_filename("ملف" * 100 + ".zip")
        self.assertLessEqual(len(name), sq.MAX_FILENAME_CHARS)
        self.assertTrue(name.endswith(".zip"))
        self.assertEqual(sq.sanitize_filename("short name.pdf"), "short name.pdf")
        self.assertEqual([sq.file_extension(n) for n in ("a.zip", "v1.5", "Dr. Ahmed lecture", "a.mp4", "x")],
                         [".zip", "", "", ".mp4", ""])

    def test_typed_name_wins_over_the_server_name(self):
        name = sq.ScorpionNativeEngine._name_for_item
        self.assertEqual(name({"filename": "mine.zip", "nameChosen": True}, "server.zip"), "mine.zip")
        self.assertEqual(name({"filename": "تقرير", "nameChosen": True}, "server.pdf"), "تقرير.pdf")
        self.assertEqual(name({"filename": "guess.bin"}, "server.zip"), "server.zip")

    def test_unwritable_file_is_reported_instead_of_hanging(self):
        with tempfile.TemporaryDirectory() as td:
            e = _make_engine(Path(td))
            item = {"status": "downloading"}
            e._fail_file_creation(item)
            self.assertEqual(item["status"], "error")
            self.assertIn("Could not create", sq.localize_error_msg(item["errorMsg"], False))

    def test_checkpoint_records_progress_of_running_downloads(self):
        with tempfile.TemporaryDirectory() as td:
            e = _make_engine(Path(td))
            del e.save_state  # the real one
            seg = {"startByte": 0, "currentByte": 700, "endByte": 999, "downloaded": 700}
            vid = {"startByte": 500, "currentByte": 0, "endByte": 999, "downloaded": 0,
                   "localStart": 0, "localEnd": 499, "localCur": 40}
            with open(Path(td) / "a", "wb", buffering=0) as fa, open(Path(td) / "b", "wb", buffering=0) as fb:
                e.downloads = {"f": {"id": "f", "status": "downloading", "downloadedBytes": 0, "segments": [seg]},
                               "v": {"id": "v", "status": "downloading", "downloadedBytes": 0, "segments": [vid]},
                               "p": {"id": "p", "status": "paused", "downloadedBytes": 5, "segments": []}}
                e.controllers = {"f": {"aborted": False, "file": fa, "file_lock": threading.Lock()},
                                 "v": {"aborted": False, "video_stream_files": [fb], "file_lock": threading.Lock()}}
                e.checkpoint_progress()
            saved = {d["id"]: d for d in json.loads(Path(e.state_file).read_text(encoding="utf-8"))["downloads"]}
            self.assertEqual([saved[k]["downloadedBytes"] for k in "fvp"], [700, 40, 5])
            self.assertEqual(saved["v"]["segments"][0]["currentByte"], 540)

    def test_errors_are_readable(self):
        self.assertIn("(HTTP 404)", sq.localize_error_msg("HTTP 404", True))
        self.assertIn("not on the server", sq.localize_error_msg("HTTP 404", False))
        self.assertIn("server has a problem", sq.localize_error_msg("HTTP 503", False))
        reason = sq.connection_error_reason(requests.exceptions.ConnectionError("HTTPConnectionPool(host='x', port=9)"))
        for ar in (True, False):
            self.assertNotIn("Pool", sq.localize_error_msg(reason, ar))
        self.assertIn("للخادم", sq.localize_error_msg(reason, True))


if __name__ == "__main__":
    unittest.main()
