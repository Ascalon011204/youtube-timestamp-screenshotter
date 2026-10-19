import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch
from main4 import YouTubeTimeEstimatorApp

class ExtensionTests(unittest.TestCase):
    def setUp(self):
        self.app = YouTubeTimeEstimatorApp.__new__(YouTubeTimeEstimatorApp)
        self.app.log = Mock()
        self.now = datetime(2026, 10, 19, 12)
        self.app.check_deadline = self.now
        self.app.estimate_precision = None
        self.app.max_count = 180
        self.app.extension_started = False
        self.app.latest_relative_text = ""
        self.app.fixed_hours = None

    def test_threshold(self):
        for width in (0, 50, 51):
            self.app.estimate_precision = width
            self.assertFalse(self.app.should_continue(self.now, "3時間前"))
        self.app.estimate_precision = 51.001
        self.assertTrue(self.app.should_continue(self.now, "3時間前"))
        self.assertEqual(self.app.check_deadline, self.now + timedelta(hours=1))

    def test_repeated_extensions(self):
        self.app.estimate_precision = 70
        for hour in range(3):
            now = self.now + timedelta(hours=hour)
            self.assertTrue(self.app.should_continue(now, "3時間前"))
            self.assertEqual(self.app.check_deadline, now + timedelta(hours=1))
        self.app.estimate_precision = 50
        self.assertFalse(self.app.should_continue(self.app.check_deadline, "6時間前"))

    def test_missing_estimate_extends(self):
        self.assertTrue(self.app.should_continue(self.now))
        self.assertEqual(self.app.check_deadline, self.now + timedelta(hours=1))

    def test_day_stops_during_extension(self):
        self.app.extension_started = True
        self.app.check_deadline = self.now + timedelta(hours=1)
        for text in ("1日前", "1 日前", "1 day ago", "2 days ago", "1週間前"):
            self.assertFalse(self.app.should_continue(self.now, text))
        self.assertTrue(self.app.should_continue(self.now, "23時間前"))

    def test_first_hour_accepts_day_then_stops_at_extension(self):
        for text in ("1日前", "3日前", "2 days ago"):
            self.app.extension_started = False
            self.app.check_deadline = self.now + timedelta(hours=1)
            self.assertTrue(self.app.should_continue(self.now, text))
            self.assertFalse(self.app.should_continue(self.app.check_deadline))

    def test_fixed_duration_ignores_day_and_precision(self):
        self.app.fixed_hours = 2
        self.app.check_deadline = self.now + timedelta(hours=2)
        for width in (None, 50, 100):
            self.app.estimate_precision = width
            for text in ("1日前", "3日前", "2 days ago"):
                self.assertTrue(self.app.should_continue(self.now, text))
                self.assertTrue(self.app.should_continue(self.now + timedelta(hours=1), text))
        deadline = self.app.check_deadline
        self.assertFalse(self.app.should_continue(deadline, "3日前"))
        self.assertEqual(self.app.check_deadline, deadline)
        self.assertFalse(self.app.extension_started)

    def test_fixed_fractional_duration(self):
        self.app.fixed_hours = 0.5
        self.app.check_deadline = None
        self.assertTrue(self.app.should_continue(self.now, "1日前"))
        self.assertEqual(self.app.check_deadline, self.now + timedelta(minutes=30))
        self.assertFalse(self.app.should_continue(self.now + timedelta(minutes=30), "1日前"))

    def test_duration_validation(self):
        for text in ("0", "-1", "nan", "inf", "abc", "", "1e100", "1e-100"):
            with self.subTest(text=text), self.assertRaises((ValueError, OverflowError)):
                self.app.parse_duration_hours(text)
        self.assertEqual(self.app.parse_duration_hours(" 0.5 "), 0.5)
        self.assertEqual(self.app.parse_duration_hours("2"), 2)

    def test_wait_stops_at_fixed_deadline_before_next_capture(self):
        self.app.fixed_hours = 1
        self.app.running = True
        with patch("main4.datetime") as clock, patch("main4.time.sleep") as sleep:
            clock.now.return_value = self.now
            self.assertFalse(self.app.wait_until(self.now + timedelta(seconds=40), 0.05))
            sleep.assert_not_called()

    def test_waits_until_hour_boundary(self):
        self.app.estimate_precision = 50
        self.assertTrue(self.app.should_continue(self.now - timedelta(seconds=1), "3時間前"))
        self.assertFalse(self.app.should_continue(self.now, "3時間前"))

    def test_estimator_resets_invalid_precision(self):
        with tempfile.TemporaryDirectory() as folder:
            self.app.estimate_file = str(Path(folder) / "estimate.txt")
            self.app.current_url = "test"
            self.app.load_observations = Mock(return_value=[
                {"capture_time": self.now, "relative_text": "1時間前", "amount": 1, "unit_seconds": 3600},
                {"capture_time": self.now + timedelta(seconds=50), "relative_text": "2時間前", "amount": 2, "unit_seconds": 3600},
            ])
            self.app.update_estimate_file()
            self.assertEqual(self.app.estimate_precision, 50)
            self.app.load_observations.return_value.append(
                {"capture_time": self.now, "relative_text": "10時間前", "amount": 10, "unit_seconds": 3600})
            self.app.update_estimate_file()
            self.assertIsNone(self.app.estimate_precision)
            self.assertTrue(self.app.should_continue(self.now, "3時間前"))

if __name__ == "__main__":
    unittest.main()
