"""The local multiplayer endpoints use the site's stream clock, ticket and live subscribers."""
import io
import json
from pathlib import Path
import queue
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import server
from app import multiplayer


class FeedRoutes(unittest.TestCase):
    def setUp(self):
        self.grid = {"track": "m2l_ring", "cars": [], "track_version": 1, "server_time_ms": 1000}
        self.frame = {"grid": self.grid, "ready": {"grid"}, "grid_age_s": 2, "state": "open", "silent_s": 0}
        self.feed = mock.Mock()
        self.feed.snapshot.side_effect = lambda: self.frame
        self.enterContext(mock.patch.object(server, "feed", self.feed, create=True))
        self.enterContext(mock.patch.object(multiplayer, "request", side_effect=AssertionError("unexpected site request")))
        self.get = self.enterContext(mock.patch.object(multiplayer, "site_get", create=True))
        self.enterContext(mock.patch.object(server.settings, "ac_path", return_value=""))
        self.enterContext(mock.patch.object(server, "race_ini", return_value="race.ini"))
        self.enterContext(mock.patch.object(server, "_remote_ready"))
        self.enterContext(mock.patch.object(multiplayer, "installed", return_value=True))
        self.enterContext(mock.patch.object(multiplayer, "has_car", return_value=True))
        self.launch = self.enterContext(mock.patch.object(server, "_launch_remote"))

    def handler(self):
        handler = object.__new__(server.Handler)
        handler.path, handler.command = "/api/multiplayer", "GET"
        handler.headers, handler.wfile = {"Host": "localhost"}, io.BytesIO()
        handler.send_response, handler.send_header, handler.end_headers = mock.Mock(), mock.Mock(), mock.Mock()
        return handler

    def test_grid_reads_the_local_stream_and_advances_the_display_clock(self):
        handler = self.handler()
        handler.do_GET()
        view = json.loads(handler.wfile.getvalue())
        self.assertEqual((view["track"], view["server_time_ms"]), ("m2l_ring", 3000))
        self.assertEqual(view["feed"]["state"], "open")
        self.get.assert_not_called()
        self.feed.want.assert_called_once()

    def test_before_the_first_grid_the_page_gets_null(self):
        self.frame.update(grid=None, ready=set(), grid_age_s=None, state="connecting")
        handler = self.handler()
        handler.do_GET()
        self.assertIsNone(json.loads(handler.wfile.getvalue())["grid"])
        handler.send_response.assert_called_once_with(200)
        self.get.assert_not_called()

    def test_join_uses_fresh_grid_and_checks_its_age_again_at_launch(self):
        ticket = {"race_id": "one", "start_at_ms": 3500, "car": "car", "track": "m2l_ring"}
        self.grid.update(join=ticket)
        with mock.patch.object(server.time, "monotonic", return_value=7) as clock:
            self.assertEqual(server.join_multiplayer("one"), {"ok": True})
            check = self.launch.call_args.args[2]
            check()
            clock.return_value += .6
            with self.assertRaisesRegex(multiplayer.Refused, "started"):
                check()
        self.get.assert_not_called()

    def test_join_missing_or_expired_fresh_ticket_is_refused_locally(self):
        with self.assertRaisesRegex(multiplayer.Refused, "closed"):
            server.join_multiplayer("one")
        self.grid["join"] = {"race_id": "one", "start_at_ms": 2999}
        with self.assertRaisesRegex(multiplayer.Refused, "closed"):
            server.join_multiplayer("one")
        self.get.assert_not_called()
        self.launch.assert_not_called()

    def test_reconnect_ping_cannot_revalidate_previous_ticket(self):
        self.frame["ready"] = {"lobby"}
        self.get.return_value = {**self.grid, "join": None}
        with self.assertRaisesRegex(multiplayer.Refused, "closed"):
            server.join_multiplayer("one")
        self.get.assert_called_once_with("races/next")

    def test_install_checks_track_and_version_from_the_stream(self):
        handler = self.handler()
        handler.path, handler.command = "/api/multiplayer/install", "POST"
        data = json.dumps({"track": "m2l_wrong", "track_version": 1}).encode()
        handler.headers.update({"Content-Type": "application/json", "Content-Length": str(len(data))})
        handler.rfile = io.BytesIO(data)
        handler.do_POST()
        self.assertIn("race track changed", json.loads(handler.wfile.getvalue())["error"])
        self.get.assert_not_called()

    def test_spectator_installs_current_version_while_registration_uses_another_course(self):
        self.grid["current"] = {"race_id": "live", "track": "m2l_pass", "track_version": 2}
        handler = self.handler()
        handler.path, handler.command = "/api/multiplayer/install", "POST"
        data = json.dumps({"view_race_id": "live", "track": "m2l_pass", "track_version": 2}).encode()
        handler.headers.update({"Content-Type": "application/json", "Content-Length": str(len(data))})
        handler.rfile = io.BytesIO(data)
        entry = {"folder": "m2l_pass", "version": 2}
        with mock.patch.object(Path, "is_file", return_value=True), mock.patch.object(multiplayer, "request") as fetch, \
                mock.patch.object(server.official, "parse_catalog", return_value=[entry]), \
                mock.patch.object(server, "install_official_entry", return_value=(200, {"ok": True})) as install:
            handler.do_POST()
            fetch.assert_called_once_with("track/pass/2")
            install.assert_called_once_with(entry)
        handler.send_response.assert_called_once_with(200)

    def test_live_request_releases_its_listener_when_the_page_leaves(self):
        handler = self.handler()
        handler.path = "/api/multiplayer/live"
        events = self.feed.listen.return_value
        events.get.side_effect = [{"cars": []}, queue.Empty, BrokenPipeError()]
        handler.do_GET()
        self.assertIn(b'data: {"cars": []}\n\n', handler.wfile.getvalue())
        self.assertIn(b': ping\n\n', handler.wfile.getvalue())
        self.feed.unlisten.assert_called_once_with(events)


if __name__ == "__main__":
    unittest.main()
