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

    def test_startup_failure_is_logged(self):
        app = YouTubeTimeEstimatorApp.__new__(YouTubeTimeEstimatorApp)
        app.log = Mock()
        with patch("main5.webdriver.Chrome", side_effect=RuntimeError("failed")):
            self.assertIsNone(app.init_browser())
        self.assertIn("failed", app.log.call_args.args[0])

if __name__ == "__main__":
    unittest.main()
