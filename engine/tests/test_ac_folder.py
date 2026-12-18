"""Choosing AC in Settings, including errors from the game and Map2Lap folders."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import server
from app import settings, system


class AcFolderTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = root / "settings.json"
        self.enterContext(mock.patch.object(settings, "FILE", str(self.file)))
        self.enterContext(mock.patch.object(system, "steam_libraries", return_value=[]))
        self.previous = root / "old"
        self.ac = root / "Spiele mit Umlauten ä" / "assettocorsa"
        for folder in (self.previous, self.ac):
            (folder / "content" / "tracks").mkdir(parents=True)
        settings.save({"ac_path": str(self.previous), "cores": 40})

    def choose(self, path):
        handler = object.__new__(server.Handler)
        handler.command, handler.path = "POST", "/api/settings"
        handler.headers = {"Host": "localhost", "Content-Type": "application/json"}
        handler._body = lambda: {"ac_path": path}
        handler._send = mock.Mock()
        handler.do_POST()
        return handler._send.call_args.args

    def test_paste_from_explorer_and_reload(self):
        status, reply = self.choose(f'  "{self.ac}{os.sep}"  ')
        self.assertEqual(status, 200, reply)
        self.assertTrue(reply["ac_ok"])
        self.assertEqual(reply["ac_path"], str(self.ac))
        self.assertEqual(settings.ac_path(), str(self.ac))
        self.assertEqual(settings.load()["cores"], 40)

    def test_missing_and_unreadable_tracks_leave_previous_path_in_use(self):
        status, reply = self.choose(str(self.ac.parent))
        self.assertEqual(status, 400)
        self.assertIn("content/tracks", reply["error"])
        with mock.patch.object(os, "scandir", side_effect=PermissionError()):
            status, reply = self.choose(str(self.ac))
        self.assertEqual(status, 400)
        self.assertIn("permission", reply["error"].lower())
        self.assertIn("content/tracks", reply["error"])
        self.assertEqual(settings.ac_path(), str(self.previous))

    def test_unwritable_settings_file_explains_which_folder_to_fix_then_allows_retry(self):
        with mock.patch.object(os, "replace", side_effect=PermissionError("Access denied")):
            status, reply = self.choose(str(self.ac))
        self.assertEqual(status, 500)
        self.assertIn("settings.json", reply["error"])
        self.assertIn("Map2Lap", reply["error"])
        self.assertEqual(settings.ac_path(), str(self.previous))
        self.assertEqual(self.choose(str(self.ac))[0], 200)
        self.assertEqual(settings.ac_path(), str(self.ac))

    def test_transient_windows_file_lock_keeps_the_other_settings(self):
        locked = PermissionError("Sharing violation")
        locked.winerror = 32
        replace = os.replace
        with mock.patch.object(os, "replace", side_effect=[locked, mock.DEFAULT], wraps=replace) as commit:
            status, reply = self.choose(str(self.ac))
        self.assertEqual(status, 200, reply)
        self.assertEqual(commit.call_count, 2)
        self.assertEqual(settings.ac_path(), str(self.ac))
        self.assertEqual(settings.load()["cores"], 40)

    def test_an_unreadable_settings_file_is_not_overwritten_with_defaults(self):
        self.file.write_bytes(b'{"cores": 40,')
        status, reply = self.choose(str(self.ac))
        self.assertEqual(status, 500)
        self.assertIn("settings.json", reply["error"])
        self.assertEqual(self.file.read_bytes(), b'{"cores": 40,')

    def test_empty_field_still_uses_steam_detection(self):
        with mock.patch.object(settings, "find_ac", return_value=str(self.ac)):
            status, reply = self.choose("  ")
        self.assertEqual(status, 200)
        self.assertEqual(reply["ac_path"], str(self.ac))
        self.assertIsNone(settings.load()["ac_path"])

    def test_windows_picker_failure_is_distinct_from_cancel(self):
        with (mock.patch.object(system, "WIN", True),
              mock.patch.object(system.subprocess, "CREATE_NO_WINDOW", 0, create=True),
              mock.patch.object(system.subprocess, "run") as run):
            run.return_value = mock.Mock(returncode=0, stdout="")
            self.assertIsNone(system.browse_folder(""))
            run.return_value = mock.Mock(returncode=1, stdout="")
            with self.assertRaisesRegex(system.NoPicker, "type"):
                system.browse_folder("")

    def test_an_optional_debug_app_error_cannot_undo_a_saved_path(self):
        settings.save({"debug_app": True})
        with mock.patch.object(server.debugapp, "sync", side_effect=PermissionError()):
            status, reply = self.choose(str(self.ac))
        self.assertEqual(status, 200)
        self.assertIn("Track Debug", reply["warning"])
        self.assertEqual(reply["ac_path"], settings.ac_path())
        self.assertEqual(settings.ac_path(), str(self.ac))


if __name__ == "__main__":
    unittest.main()
