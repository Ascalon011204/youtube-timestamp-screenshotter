import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch
from selenium.common.exceptions import TimeoutException, InvalidSessionIdException
from main5 import YouTubeTimeEstimatorApp

class StartupTests(unittest.TestCase):
    def test_uses_selenium_manager_and_dynamic_port(self):
        app = YouTubeTimeEstimatorApp.__new__(YouTubeTimeEstimatorApp)
        app.log = Mock()
        with patch("main5.webdriver.Chrome") as chrome:
            self.assertIs(app.init_browser(), chrome.return_value)
            kwargs = chrome.call_args.kwargs
            self.assertNotIn("service", kwargs)
            self.assertIn("--remote-debugging-port=0", kwargs["options"].arguments)
            chrome.return_value.implicitly_wait.assert_called_once_with(0)
            chrome.return_value.set_page_load_timeout.assert_called_once_with(10)
            self.assertEqual(kwargs["options"].page_load_strategy, "eager")

    def test_navigation_timeout_never_uses_stale_timestamp(self):
        app = YouTubeTimeEstimatorApp.__new__(YouTubeTimeEstimatorApp)
        app.driver = Mock()
        app.log = Mock()
        app.extract_relative_time = Mock()
        app.driver.get.side_effect = TimeoutException("slow")
        self.assertFalse(app.load_for_capture("https://www.youtube.com/post/test"))
        app.extract_relative_time.assert_not_called()
        app.driver.execute_script.assert_called_once_with("window.stop();")

    def test_ready_page_is_accepted_without_waiting_for_images(self):
        app = YouTubeTimeEstimatorApp.__new__(YouTubeTimeEstimatorApp)
        app.running = True
        app.driver = Mock()
        app.should_continue = Mock(return_value=True)
        app.extract_relative_time = Mock(return_value="10時間前")
        self.assertTrue(app.load_for_capture("https://www.youtube.com/post/test"))

    def test_recovery_replaces_dead_session(self):
        app = YouTubeTimeEstimatorApp.__new__(YouTubeTimeEstimatorApp)
        old = Mock()
        old.quit.side_effect = InvalidSessionIdException("closed")
        app.driver = old
        app.log = Mock()
        app.running = True
        app.should_continue = Mock(return_value=True)
        replacement = Mock()
        app.init_browser = Mock(return_value=replacement)
        self.assertTrue(app.recover_browser())
        self.assertIs(app.driver, replacement)

    def test_expired_run_does_not_restart_browser(self):
        app = YouTubeTimeEstimatorApp.__new__(YouTubeTimeEstimatorApp)
        app.driver = Mock()
        app.running = True
        app.log = Mock()
        app.should_continue = Mock(return_value=False)
        app.init_browser = Mock()
        self.assertFalse(app.recover_browser())
        app.init_browser.assert_not_called()

    def test_late_reload_does_not_capture(self):
        app = YouTubeTimeEstimatorApp.__new__(YouTubeTimeEstimatorApp)
        app.prepare_output_directory = Mock(return_value="test")
        app.log = Mock()
        driver = Mock()
        app.init_browser = Mock(return_value=driver)
        app.fixed_hours = 1
        app.running = True
        app.root = Mock()
        app.should_continue = Mock(return_value=True)
        app.get_next_times = Mock(return_value=(datetime.now()-timedelta(seconds=9), datetime.now()-timedelta(seconds=13)))
        app.wait_until = Mock(return_value=True)
        def load(url):
            app.running = False
            return True
        app.load_for_capture = load
        app.prune_images = Mock()
        app.organize_output_directory = Mock()
        app.process_loop("https://www.youtube.com/post/test")
        driver.save_screenshot.assert_not_called()
        self.assertTrue(any("missed timing" in call.args[0] for call in app.log.call_args_list))
        driver.quit.assert_called_once()

    def test_url_completion(self):
        for raw in ("www.youtube.com/post/abc", "youtube.com/post/abc", "//www.youtube.com/post/abc"):
            normalized = YouTubeTimeEstimatorApp.normalize_url(raw)
            self.assertTrue(normalized.startswith("https://"))
        url = "https://www.youtube.com/post/abc?x=1&y=2"
        self.assertEqual(YouTubeTimeEstimatorApp.normalize_url("  " + url + "  "), url)
        self.assertEqual(YouTubeTimeEstimatorApp.normalize_url("http://www.youtube.com/post/abc"), "http://www.youtube.com/post/abc")

    def test_invalid_url_rejected(self):
        for raw in ("", " ", "not a url", "https://", "ftp://youtube.com/post/abc", "https://youtube.com:bad", "javascript:alert(1)"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                YouTubeTimeEstimatorApp.normalize_url(raw)

    def test_start_passes_completed_url_to_worker(self):
        app = YouTubeTimeEstimatorApp.__new__(YouTubeTimeEstimatorApp)
        app.url_var = Mock()
        app.url_var.get.return_value = "www.youtube.com/post/abc"
        app.thread = None
        app.fixed_duration_var = Mock()
        app.fixed_duration_var.get.return_value = False
        app.update_duration_controls = Mock()
        app.btn_start = Mock()
        app.lbl_status = Mock()
        app.log = Mock()
        with patch("main5.threading.Thread") as thread:
            app.start_process()
            self.assertEqual(thread.call_args.kwargs["args"], ("https://www.youtube.com/post/abc",))
            app.url_var.set.assert_called_once_with("https://www.youtube.com/post/abc")

    def test_startup_failure_is_logged(self):
        app = YouTubeTimeEstimatorApp.__new__(YouTubeTimeEstimatorApp)
        app.log = Mock()
        with patch("main5.webdriver.Chrome", side_effect=RuntimeError("failed")):
            self.assertIsNone(app.init_browser())
        self.assertIn("failed", app.log.call_args.args[0])

if __name__ == "__main__":
    unittest.main()
