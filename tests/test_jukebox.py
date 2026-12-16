"""Playback cancellation and single-owner capture integration with fake hardware."""
import asyncio
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import jukebox
from reader_bridge import ReaderBridge


class PlaybackTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancellation_terminates_vlc_and_propagates(self):
        process = SimpleNamespace(
            returncode=None, terminate=Mock(), kill=Mock(),
            wait=AsyncMock(side_effect=[asyncio.CancelledError(), None, None]),
        )
        with patch.object(jukebox.os, "listdir", return_value=["02.mp3", "01.mp3"]), patch.object(
            jukebox.asyncio, "create_subprocess_exec", AsyncMock(return_value=process),
        ) as spawn:
            with self.assertRaises(asyncio.CancelledError):
                await jukebox.playback("/fake/music", start_index=1)
        process.terminate.assert_called_once()
        process.kill.assert_called_once()
        self.assertEqual(spawn.call_args.args[-2:], ("/fake/music/02.mp3", "/fake/music/01.mp3"))

    async def test_empty_folder_does_not_start_vlc(self):
        with patch.object(jukebox.os, "listdir", return_value=[]), patch.object(
            jukebox.asyncio, "create_subprocess_exec", AsyncMock(),
        ) as spawn:
            await jukebox.playback("/fake/music")
            spawn.assert_not_called()

    async def test_capture_owns_one_reader_mutes_and_requires_removal(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            folder = root / "music" / "001"
            folder.mkdir(parents=True)
            (folder / "one.mp3").write_bytes(b"existing audio")
            (root / "mappings.cfg").write_text("ABC=001\n")
            web = ReaderBridge(root)
            led_instances = []
            def led_factory(pin):
                led = Mock()
                led_instances.append(led)
                return led
            count = 0
            def read():
                nonlocal count
                count += 1
                if count == 2:
                    web.start_capture()
                if count > 8:
                    raise KeyboardInterrupt()
                return (int("ABC", 16) if count in (1, 2, 4, 5, 7) else None), ""
            reader_factory = Mock(return_value=SimpleNamespace(read_no_block=read))
            starts = []
            async def fake_playback(folder, start_index=0):
                starts.append(start_index)
                await asyncio.Future()
            with patch.dict(sys.modules, {
                "gpiozero": SimpleNamespace(LED=led_factory),
                "mfrc522": SimpleNamespace(SimpleMFRC522=reader_factory),
            }), patch.object(jukebox, "POLL_INTERVAL", 0.01), patch.object(
                jukebox, "playback", fake_playback,
            ):
                await jukebox.main(root)
            reader_factory.assert_called_once()
            self.assertEqual(starts, [0, 0])
            self.assertEqual(web.status()["last_uid"], "ABC")
            self.assertFalse(web.status()["available"])
            for led in led_instances:
                led.close.assert_called_once()

    async def test_reader_telemetry_failure_does_not_stop_playback(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            folder = root / "music" / "001"
            folder.mkdir(parents=True)
            (folder / "one.mp3").write_bytes(b"audio")
            (root / "mappings.cfg").write_text("ABC=001\n")
            reader = SimpleNamespace(read_no_block=Mock(side_effect=[
                (int("ABC", 16), ""), (None, ""), KeyboardInterrupt(),
            ]))
            play = AsyncMock()
            with patch.dict(sys.modules, {
                "gpiozero": SimpleNamespace(LED=Mock(return_value=Mock())),
                "mfrc522": SimpleNamespace(SimpleMFRC522=Mock(return_value=reader)),
            }), patch.object(jukebox, "POLL_INTERVAL", 0.01), patch.object(
                jukebox, "playback", play,
            ), patch.object(ReaderBridge, "publish", side_effect=OSError("unwritable runtime")):
                await jukebox.main(root)
            play.assert_awaited_once()

    async def test_capture_acknowledgement_waits_for_playback_shutdown(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            folder = root / "music" / "001"
            folder.mkdir(parents=True)
            (folder / "one.mp3").write_bytes(b"audio")
            (root / "mappings.cfg").write_text("ABC=001\n")
            web = ReaderBridge(root)
            stopped = False
            acknowledgements = []
            count = 0
            def read():
                nonlocal count
                count += 1
                if count == 2:
                    web.start_capture()
                if count > 4:
                    raise KeyboardInterrupt()
                return (int("ABC", 16) if count < 3 else None), ""
            async def slow_playback(folder, start_index=0):
                nonlocal stopped
                try:
                    await asyncio.Future()
                except asyncio.CancelledError:
                    await asyncio.sleep(0.03)
                    stopped = True
                    raise
            original_publish = ReaderBridge.publish
            def publish(bridge, uid, learning=False, available=True, force=False):
                if learning:
                    acknowledgements.append(stopped)
                return original_publish(bridge, uid, learning, available, force)
            with patch.dict(sys.modules, {
                "gpiozero": SimpleNamespace(LED=Mock(return_value=Mock())),
                "mfrc522": SimpleNamespace(SimpleMFRC522=Mock(return_value=SimpleNamespace(read_no_block=read))),
            }), patch.object(jukebox, "POLL_INTERVAL", 0.01), patch.object(
                jukebox, "playback", slow_playback,
            ), patch.object(ReaderBridge, "publish", publish):
                await jukebox.main(root)
            self.assertTrue(acknowledgements)
            self.assertTrue(all(acknowledgements))

    async def mapping_reload_case(self, replacement, expected):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ("001", "002"):
                folder = root / "music" / name
                folder.mkdir(parents=True)
                (folder / "one.mp3").write_bytes(b"audio")
            mapping = root / "mappings.cfg"
            mapping.write_text("ABC=001\n")
            count = 0
            def read():
                nonlocal count
                count += 1
                if count == 2:
                    mapping.write_text(replacement)
                if count > 7:
                    raise KeyboardInterrupt()
                return (None if count == 6 else int("ABC", 16)), ""
            starts = []
            async def playback(folder, start_index=0):
                starts.append(Path(folder).name)
                await asyncio.Future()
            with patch.dict(sys.modules, {
                "gpiozero": SimpleNamespace(LED=Mock(return_value=Mock())),
                "mfrc522": SimpleNamespace(SimpleMFRC522=Mock(return_value=SimpleNamespace(read_no_block=read))),
            }), patch.object(jukebox, "POLL_INTERVAL", 0.21), patch.object(jukebox, "playback", playback):
                await jukebox.main(root)
            self.assertEqual(starts, ["001", expected])

    async def test_valid_mapping_reload_waits_for_next_card_presentation(self):
        await self.mapping_reload_case("ABC=002\n", "002")

    async def test_invalid_mapping_reload_keeps_last_good_mapping(self):
        await self.mapping_reload_case("ABC=002\nABC=001\n", "001")


if __name__ == "__main__":
    unittest.main()
