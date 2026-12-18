"""Reader IPC tests, without GPIO, SPI, SSH, or network access."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from reader_bridge import ReaderBridge


class ReaderBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.now = 100.0
        self.player = ReaderBridge(self.temp.name, clock=lambda: self.now)
        self.web = ReaderBridge(self.temp.name, clock=lambda: self.now)

    def poll(self, uid=None):
        active = self.player.capture_active(uid)
        self.player.publish(uid, self.player.learning, force=True)
        return active, self.web.status()

    def test_missing_and_stale_heartbeat_are_unavailable(self):
        self.assertFalse(self.web.status()["available"])
        self.player.publish("ABC", force=True)
        self.assertEqual(self.web.status()["uid"], "ABC")
        self.now += 9
        self.assertFalse(self.web.status()["available"])
        self.assertIsNone(self.web.status()["uid"])
        self.assertEqual(self.web.status()["last_uid"], "ABC")

    def test_capture_requires_reader_availability(self):
        with self.assertRaises(FileExistsError):
            self.web.start_capture()

    def test_capture_acknowledges_request_and_requires_fresh_card(self):
        self.poll("AAA")
        request = self.web.start_capture()
        active, state = self.poll("AAA")
        self.assertTrue(active)
        self.assertEqual(state["capture_id"], request)
        self.assertEqual(state["capture_state"], "waiting-removal")
        self.poll(None)
        active, state = self.poll("BBB")
        self.assertTrue(active)
        self.assertEqual(state["capture_state"], "captured")
        self.assertEqual(state["capture_uid"], "BBB")
        self.assertTrue(self.poll("BBB")[0])
        self.assertFalse(self.poll(None)[0])
        self.assertEqual(self.web.status()["capture_uid"], "BBB")
        self.assertNotEqual(self.web.start_capture(), request)

    def test_overlap_rejected_even_before_acknowledgement(self):
        self.poll()
        self.web.start_capture()
        with self.assertRaises(FileExistsError):
            self.web.start_capture()

    def test_successful_capture_survives_deadline_until_card_removed(self):
        self.poll()
        self.web.start_capture()
        self.poll()
        self.poll("ABC")
        self.now += 40
        active, state = self.poll("ABC")
        self.assertTrue(active)
        self.assertEqual(state["capture_state"], "captured")
        self.assertEqual(state["capture_uid"], "ABC")
        self.assertFalse(self.poll(None)[0])

    def test_capture_times_out_and_holds_until_removal(self):
        self.poll("AAA")
        self.web.start_capture()
        self.poll("AAA")
        self.now += 31
        active, state = self.poll("AAA")
        self.assertTrue(active)
        self.assertEqual(state["capture_state"], "timed-out")
        self.assertFalse(state["learning"])
        self.assertFalse(self.poll(None)[0])

    def test_cancel_must_match_request(self):
        self.poll()
        request = self.web.start_capture()
        self.poll()
        with self.assertRaises(FileExistsError):
            self.web.stop_capture("wrong")
        self.web.stop_capture(request)
        active, state = self.poll()
        self.assertFalse(active)
        self.assertEqual(state["capture_state"], "cancelled")

    def test_restart_does_not_accept_old_commands(self):
        self.poll()
        self.web.start_capture()
        restarted = ReaderBridge(self.temp.name, clock=lambda: self.now)
        self.assertFalse(restarted.capture_active("AAA"))

    def test_cancel_before_start_is_acknowledged_without_muting(self):
        self.poll()
        request = self.web.start_capture()
        self.web.stop_capture(request)
        active, state = self.poll("AAA")
        self.assertFalse(active)
        self.assertEqual(state["capture_id"], request)
        self.assertEqual(state["capture_state"], "cancelled")

    def test_corrupted_and_nonfinite_state_fails_closed(self):
        for text in ('{', '{"updated_at": NaN, "available": true}', '{"updated_at": Infinity}'):
            self.player.state_path.write_text(text)
            self.assertFalse(self.web.status()["available"])
        self.player.capture_path.write_text(json.dumps({
            "expires_at": self.now + 30, "instance_id": self.player.instance_id,
            "request_id": None,
        }))
        self.assertFalse(self.player.capture_active("AAA"))

    def test_shutdown_status_is_not_available(self):
        self.player.publish("AAA", available=False, force=True)
        self.assertFalse(self.web.status()["available"])


if __name__ == "__main__":
    unittest.main()
