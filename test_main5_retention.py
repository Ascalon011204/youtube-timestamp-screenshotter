import tempfile
import threading
import unittest
from pathlib import Path
from datetime import datetime, timedelta
from unittest.mock import Mock
from main5 import YouTubeTimeEstimatorApp

class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = YouTubeTimeEstimatorApp.__new__(YouTubeTimeEstimatorApp)
        self.app.log = Mock()
        self.app.screenshot_dir = self.tmp.name
        self.app.prepare_output_directory("https://www.youtube.com/post/example")
        self.app.estimate_precision = None
        self.now = datetime(2026, 10, 30, 12)

    def capture(self, seconds, label, name):
        (Path(self.app.output_dir) / name).write_bytes(b"test image")
        self.app.session_images.add(name)
        self.app.record_observation(self.now + timedelta(seconds=seconds), label, name)
        self.app.prune_images()

    def images(self):
        return {p.name for p in Path(self.app.output_dir).glob("*.png")}

    def test_rolling_retention_and_final_pair(self):
        self.capture(0, "1時間前", "old.png")
        self.capture(10, "1時間前", "before.png")
        self.assertEqual(self.images(), {"old.png", "before.png"})
        self.capture(60, "2時間前", "after.png")
        self.capture(70, "2時間前", "latest.png")
        self.assertEqual(self.images(), {"old.png", "before.png", "after.png", "latest.png"})
        self.capture(80, "2時間前", "extra.png")
        self.capture(90, "2時間前", "extra2.png")
        self.capture(100, "2時間前", "extra3.png")
        self.assertTrue(self.app.finish_ready)
        self.app.prune_images(final=True)
        self.assertEqual(self.images(), {"old.png", "before.png", "after.png", "latest.png"})
        self.assertTrue(Path(self.app.observations_file).exists())
        self.assertTrue(Path(self.app.estimate_file).exists())

    def test_exactly_51_seconds_keeps_pair(self):
        self.capture(-5, "1時間前", "before_prev.png")
        self.capture(0, "1時間前", "before.png")
        self.capture(51, "2時間前", "after.png")
        self.capture(56, "2時間前", "after_next.png")
        self.app.prune_images(final=True)
        self.assertEqual(len(self.images()), 4)

    def test_over_51_seconds_deletes_all(self):
        self.capture(-5, "1時間前", "before_prev.png")
        self.capture(0, "1時間前", "before.png")
        self.capture(52, "2時間前", "after.png")
        self.capture(57, "2時間前", "after_next.png")
        self.assertFalse(self.app.finish_ready)
        self.app.prune_images(final=True)
        self.assertEqual(self.images(), set())

    def test_incomplete_four_images_are_not_retained(self):
        self.capture(-5, "1時間前", "before_prev.png")
        self.capture(0, "1時間前", "before.png")
        self.capture(50, "2時間前", "after.png")
        self.assertFalse(self.app.finish_ready)
        self.app.prune_images(final=True)
        self.assertFalse(self.images())

    def test_unparseable_capture_deleted_on_exit(self):
        self.capture(0, "取得失敗", "invalid.png")
        self.app.prune_images(final=True)
        self.assertFalse(self.images())

    def test_inconsistent_estimate_deletes_even_good_pair(self):
        self.capture(0, "1時間前", "before.png")
        self.capture(50, "2時間前", "after.png")
        self.capture(60, "10時間前", "invalid.png")
        self.assertIsNone(self.app.estimate_precision)
        self.app.prune_images(final=True)
        self.assertFalse(self.images())

    def test_other_images_untouched(self):
        outside = Path(self.tmp.name) / "previous.png"
        outside.write_bytes(b"previous")
        untracked = Path(self.app.output_dir) / "untracked.png"
        untracked.write_bytes(b"untracked")
        self.capture(0, "1時間前", "ours.png")
        self.app.prune_images(final=True)
        self.assertEqual(outside.read_bytes(), b"previous")
        self.assertEqual(untracked.read_bytes(), b"untracked")

    def test_path_escape_rejected(self):
        outside = Path(self.app.output_dir).parent / "outside.png"
        outside.write_bytes(b"safe")
        self.app.session_images.add("../outside.png")
        with self.assertRaises(ValueError):
            self.app.prune_images(final=True)
        self.assertEqual(outside.read_bytes(), b"safe")

    def test_success_moves_four_images_and_metadata_in_date_url_order(self):
        for seconds, label, name in [(0, "1時間前", "a.png"), (5, "1時間前", "b.png"), (55, "2時間前", "c.png"), (60, "2時間前", "d.png")]:
            self.capture(seconds, label, name)
        source = Path(self.app.output_dir)
        self.app.prune_images(final=True)
        self.app.organize_output_directory()
        expected = Path(self.tmp.name) / "2026-10-30_10.00" / "example"
        self.assertEqual(Path(self.app.output_dir), expected.resolve())
        self.assertFalse(source.exists())
        self.assertFalse(source.parent.exists())
        self.assertEqual({p.name for p in expected.iterdir()}, {"a.png", "b.png", "c.png", "d.png", "observations.tsv", "estimated_post_time.txt"})
        self.assertEqual(Path(self.app.observations_file).parent, expected.resolve())
        self.app.organize_output_directory()  # 再呼び出しでも移動しない

    def test_move_preserves_nonempty_original_url_directory(self):
        self.capture(0, "1時間前", "a.png")
        self.capture(50, "2時間前", "b.png")
        source = Path(self.app.output_dir)
        other = source.parent / "other_run"
        other.mkdir()
        (other / "keep.txt").write_text("keep")
        self.app.organize_output_directory()
        self.assertFalse(source.exists())
        self.assertTrue(source.parent.exists())
        self.assertEqual((other / "keep.txt").read_text(), "keep")
        self.assertTrue(Path(self.app.output_dir).exists())

    def test_failure_keeps_original_directory(self):
        source = self.app.output_dir
        for width in (None, 51.001):
            self.app.estimate_precision = width
            self.app.organize_output_directory()
            self.assertEqual(self.app.output_dir, source)
            self.assertTrue(Path(source).exists())

    def test_destination_collision_preserves_both_results(self):
        self.capture(0, "1時間前", "a.png")
        self.capture(51, "2時間前", "b.png")
        source = Path(self.app.output_dir)
        destination = Path(self.tmp.name) / self.app.estimated_post_time.strftime("%Y-%m-%d_%H.%M") / "example"
        destination.mkdir(parents=True)
        (destination / "existing.txt").write_text("preserve")
        self.app.organize_output_directory()
        self.assertTrue(source.exists())
        self.assertEqual((destination / "existing.txt").read_text(), "preserve")
        self.assertEqual(self.app.output_dir, str(source))

    def test_process_stops_after_four_and_moves_without_another_capture(self):
        app = self.app
        app.running = True
        app.fixed_hours = 5
        app.root = Mock()
        app.capture_lock = threading.Lock()
        app.count = 0
        app.finish_ready = False
        app.prepare_output_directory = Mock(return_value="example")
        driver = Mock()
        app.init_browser = Mock(return_value=driver)
        app.get_next_times = Mock(side_effect=lambda now: (now + timedelta(seconds=10), now))
        app.wait_until = Mock(return_value=True)
        app.extract_relative_time = Mock(side_effect=["1時間前"] * 4 + ["2時間前"] * 4)
        capture_index = [0]
        def save(path):
            # テストでは実時間を待たないため一意の名前を使う。
            Path(path).write_bytes(b"image")
            return True
        driver.save_screenshot.side_effect = save
        original_record = app.record_observation
        def record(actual, text, name):
            i = capture_index[0]
            unique = f"capture{i}.png"
            (Path(app.output_dir) / name).rename(Path(app.output_dir) / unique)
            app.session_images.discard(name)
            app.session_images.add(unique)
            original_record(self.now + timedelta(seconds=[0, 5, 55, 60][i]), text, unique)
            capture_index[0] += 1
        app.record_observation = record
        app.process_loop("https://www.youtube.com/post/example")
        self.assertEqual(driver.save_screenshot.call_count, 4)
        self.assertEqual(driver.get.call_count, 4)
        driver.quit.assert_called_once()
        self.assertEqual(Path(app.output_dir), (Path(self.tmp.name) / "2026-10-30_10.00" / "example").resolve())
        self.assertEqual(len(self.images()), 4)
        app.root.after.assert_called_once_with(0, app.stop_process)

    def test_session_directories_are_unique(self):
        old = self.app.output_dir
        self.app.prepare_output_directory("https://www.youtube.com/post/example")
        self.assertNotEqual(old, self.app.output_dir)

if __name__ == "__main__":
    unittest.main()
