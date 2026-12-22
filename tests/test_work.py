import unittest
from unittest.mock import patch

from companion import work


class WorkSignalTests(unittest.TestCase):
    def test_desktop_is_optional(self):
        with patch.object(work.sys, "platform", "win32"), \
                patch("builtins.open", side_effect=FileNotFoundError) as connect:
            result = []
            with work.report_work():
                result.append("done")
        connect.assert_called_once()
        self.assertEqual(result, ["done"])

    def test_task_error_closes_pipe_without_sending_content(self):
        with patch.object(work.sys, "platform", "win32"), patch("builtins.open") as connect:
            with self.assertRaisesRegex(RuntimeError, "task failed"):
                with work.report_work():
                    raise RuntimeError("task failed")
        pipe = connect.return_value
        pipe.close.assert_called_once_with()
        pipe.write.assert_not_called()
        pipe.read.assert_not_called()

    def test_non_windows_never_opens_a_pipe(self):
        with patch.object(work.sys, "platform", "linux"), patch("builtins.open") as connect:
            with work.report_work():
                connect.assert_not_called()
        connect.assert_not_called()
