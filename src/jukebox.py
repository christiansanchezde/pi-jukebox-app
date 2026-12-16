#!/usr/bin/env python3
"""RFID‑controlled jukebox (Embedded Device Refactor with gpiozero)."""
import os
import sys
import asyncio
import subprocess
import logging
from logging.handlers import RotatingFileHandler
from contextlib import suppress
from collections import OrderedDict

from jukebox_library import AUDIO_EXTS, MappingStore, folder_name as folder_name_checked
from reader_bridge import ReaderBridge

# ——————— Global filter to drop AUTH ERROR lines ———————
class FilterStream:
    def __init__(self, orig):
        self.orig = orig
    def write(self, data):
        if "AUTH ERROR" in data:
            return
        self.orig.write(data)
    def flush(self):
        self.orig.flush()

# ——————— Paths & config ———————
BASE_DIR      = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
MUSIC_ROOT    = os.path.join(BASE_DIR, 'music')
MAPPING_FILE  = os.path.join(BASE_DIR, 'mappings.cfg')
LOG_FILE      = os.path.join(BASE_DIR, 'jukebox.log')

# LED pins (BCM numbering)
GREEN_LED_PIN = 6    
BLUE_LED_PIN  = 12   
RED_LED_PIN   = 5    

POLL_INTERVAL  = 0.2  
BLINK_INTERVAL = 0.5  
MAX_HISTORY    = 50   

# ——————— Embedded Logging Setup ———————
logger = logging.getLogger('jukebox')

def configure_logging():
    """Avoid hardware and logging side effects when importing for host tests."""
    sys.stdout = FilterStream(sys.stdout)
    sys.stderr = FilterStream(sys.stderr)
    logging.basicConfig(
        level=logging.ERROR,
        format='%(asctime)s [%(levelname)s] %(message)s',
        handlers=[
            RotatingFileHandler(LOG_FILE, maxBytes=1024*1024, backupCount=1),
            logging.StreamHandler(sys.stdout),
        ],
    )

# ——————— Load tag→folder mappings ———————
def load_mappings(path):
    try:
        return MappingStore(path).load()
    except (OSError, ValueError) as error:
        logger.error("Error reading mappings file: %s", error)
        return {}, None

# ——————— Async playback task ———————
async def playback(folder: str, start_index: int = 0):
    try:
        files = await asyncio.to_thread(os.listdir, folder)
        files = sorted(f for f in files if f.lower().endswith(AUDIO_EXTS))
    except Exception as e:
        logger.error(f"Failed to read folder {folder!r}: {e}")
        return

    if not files:
        return

    if start_index:
        files = files[start_index:] + files[:start_index]

    paths = [os.path.join(folder, f) for f in files]

    try:
        proc = await asyncio.create_subprocess_exec(
            'cvlc', '--no-video', '--loop', *paths,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        logger.error("`cvlc` not found. Install VLC (`sudo apt-get install vlc`).")
        return
    except Exception as e:
        logger.error(f"Failed to start cvlc subprocess: {e}")
        return

    try:
        await proc.wait()
    except asyncio.CancelledError:
        try:
            proc.terminate() 
            with suppress(asyncio.TimeoutError):
                await asyncio.wait_for(proc.wait(), timeout=2.0)
            
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        except Exception as e:
            logger.error(f"Error terminating VLC process: {e}")
        raise

# ——————— Async LED blink task ———————
async def blink_led(led):
    try:
        while True:
            led.toggle()
            await asyncio.sleep(BLINK_INTERVAL)
    except asyncio.CancelledError:
        led.off()
        raise

# ——————— Main loop ———————
async def main(base_dir=BASE_DIR):
    from mfrc522 import SimpleMFRC522
    from gpiozero import LED

    music_root = os.path.join(base_dir, 'music')
    store = MappingStore(os.path.join(base_dir, 'mappings.cfg'))
    bridge = None
    try:
        bridge = ReaderBridge(base_dir)
    except (OSError, ValueError) as error:
        logger.error("Web reader integration unavailable: %s", error)

    # Initialize gpiozero LEDs
    green_led = LED(GREEN_LED_PIN)
    blue_led = LED(BLUE_LED_PIN)
    red_led = LED(RED_LED_PIN)

    green_led.on()   
    blue_led.off()
    red_led.off()

    mappings, default_folder = load_mappings(store.path)
    mapping_revision = None
    next_reload = 0
    last_uid = None                 
    play_task = blink_task = None   
    index_map = OrderedDict()  

    async def stop_playback():
        nonlocal play_task, blink_task
        for task in (play_task, blink_task):
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
        play_task = blink_task = None
        blue_led.off()
        red_led.off()

    try:
        try:
            reader = SimpleMFRC522()
        except Exception as error:
            logger.critical("Failed to initialize SPI reader: %s", error)
            return
        while True:
            now = asyncio.get_running_loop().time()
            if now >= next_reload:
                next_reload = now + 1
                try:
                    revision = await asyncio.to_thread(store.revision)
                    if revision != mapping_revision:
                        # Invalid or partial external edits leave the last-good mapping active.
                        updated, fallback = await asyncio.to_thread(store.load)
                        mappings, default_folder = updated, fallback
                        mapping_revision = revision
                except (OSError, ValueError) as error:
                    logger.error("Keeping last-good mappings: %s", error)
            healthy = True
            try:
                uid, _ = reader.read_no_block()
            except Exception:
                uid = None
                healthy = False
            uid_hex = format(uid, 'X').upper() if uid else None
            muted = False
            if bridge:
                try:
                    muted = (
                        await asyncio.to_thread(bridge.capture_active, uid_hex)
                        if healthy else bridge.learning or bridge.hold_until_removed
                    )
                    if muted:
                        # Acknowledgement must mean VLC has actually finished stopping.
                        await stop_playback()
                    await asyncio.to_thread(bridge.publish, uid_hex, bridge.learning, healthy)
                except (OSError, ValueError) as error:
                    # Telemetry failures must never bring down the appliance.
                    logger.error("Reader status update failed: %s", error)
                    muted = bridge.learning or bridge.hold_until_removed
            if muted:
                await stop_playback()
                last_uid = None
                await asyncio.sleep(POLL_INTERVAL)
                continue
            if uid:
                if uid_hex != last_uid:
                    await stop_playback()
                    folder_name = mappings.get(uid_hex, default_folder)
                    if not folder_name:
                        red_led.on()
                    else:
                        try:
                            # Read-only playback may use an existing linked development library.
                            folder_path = os.path.join(music_root, folder_name_checked(folder_name))
                        except ValueError:
                            red_led.on()
                            last_uid = uid_hex
                            await asyncio.sleep(POLL_INTERVAL)
                            continue
                        if not await asyncio.to_thread(os.path.isdir, folder_path):
                            logger.error(f"Folder mapped to {uid_hex} not found: {folder_path}")
                            red_led.on()
                        else:
                            try:
                                files = await asyncio.to_thread(os.listdir, folder_path)
                                files = sorted(f for f in files if f.lower().endswith(AUDIO_EXTS))
                            except Exception as e:
                                logger.error(f"File read error on {folder_path}: {e}")
                                files = []

                            if not files:
                                red_led.on()
                            else:
                                next_idx = (index_map.get(uid_hex, -1) + 1) % len(files)
                                index_map[uid_hex] = next_idx
                                index_map.move_to_end(uid_hex)
                                if len(index_map) > MAX_HISTORY:
                                    index_map.popitem(last=False)

                                red_led.off()
                                play_task = asyncio.create_task(
                                    playback(folder_path, start_index=next_idx)
                                )
                                blink_task = asyncio.create_task(blink_led(blue_led))

                    last_uid = uid_hex
            else:
                if last_uid is not None:
                    await stop_playback()
                    last_uid = None

            await asyncio.sleep(POLL_INTERVAL)

    except KeyboardInterrupt:
        pass 
    except Exception as exc:
        logger.critical(f"Unhandled exception in main loop: {exc}")
    finally:
        await stop_playback()
        if bridge:
            with suppress(OSError, ValueError):
                await asyncio.to_thread(bridge.publish, None, False, False, True)
        for led in (green_led, blue_led, red_led):
            led.close()

if __name__ == '__main__':
    configure_logging()
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
    except Exception as e:
        logger = logging.getLogger('jukebox')
        logger.critical(f"Entrypoint exception: {e}")
        sys.exit(1)
