"""The detached session watcher must not steal focus from Assetto Corsa."""
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from app import system


class WindowsProcessTest(unittest.TestCase):
    def test_detached_watcher_checks_processes_without_opening_a_console(self):
        with mock.patch.object(system, "WIN", True), \
             mock.patch.object(system.subprocess, "CREATE_NO_WINDOW", create=True) as hidden, \
             mock.patch.object(system.subprocess, "run") as run:
            run.return_value.stdout = "acs.exe 1234 Console"
            self.assertTrue(system.running("acs.exe"))
            self.assertFalse(system.running("steam.exe"))
            run.return_value.stdout = "Map2Lap Server.exe 4567 Console"
            self.assertTrue(system.is_python(4567))
            self.assertFalse(system.is_python(1234))
        for call in run.call_args_list:
            self.assertIs(call.kwargs.get("creationflags"), hidden)


if __name__ == "__main__":
    unittest.main()
