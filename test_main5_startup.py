import unittest
from unittest.mock import Mock, patch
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
            chrome.return_value.implicitly_wait.assert_called_once_with(10)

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
