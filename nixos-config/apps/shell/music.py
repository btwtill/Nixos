"""The music page (homy-neo-hmi's MusicApp, sidebar button 4): what AirPlay
plays (shairport-sync over MPRIS, see airplay.py) and the output's volume.

  the cover                 the track's art; without one the note shows
  title, artist             the track; "No Song Playing" / "No Artists at Work"
                            when nothing plays
  ⏮ ⏯ ⏭                    previous / play-pause / next (sent to the iPhone/Mac)
  the slider                the volume of the default audio output (wpctl)

homy-hmi, what the shell watches and sends:
  watch   music/action 1|2|3             a button tapped (the shell sets it back to 0)
          music/volume/value 0.45        the slider
  sends   string music/title …, string music/artist …
          number music/playIcon 1|2      play / pause on the middle button
          image music/cover/image FILE   the art (an empty image: the note)
          number music/volume/value 0.45
"""
from __future__ import annotations

import hashlib
import struct
import subprocess
import threading
import time
import zlib
from pathlib import Path

import airplay

NO_TITLE, NO_ARTIST = "No Song Playing", "No Artists at Work"
ACTIONS = {1: "prev", 2: "play_pause", 3: "next"}
CACHE = Path.home() / ".cache" / "homy" / "music"
VOLUME_EVERY = 0.08            # s: at most this often to wpctl while the slider is dragged
VOLUME_POLL = 5.0              # s: the volume is read back this often (changed elsewhere)
SINK = "@DEFAULT_AUDIO_SINK@"


def _empty_png() -> bytes:
    """a 1×1 transparent PNG: the cover without art (the note shows through)"""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00\x00")) + chunk(b"IEND", b""))


def _get_volume() -> float | None:
    try:
        out = subprocess.run(["wpctl", "get-volume", SINK], capture_output=True, text=True, timeout=3).stdout
        return float(out.split()[1])            # "Volume: 0.45" (maybe "[MUTED]" after it)
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        return None


class Music:
    def __init__(self, send, log):
        self.send, self.log = send, log
        self.lock = threading.Lock()
        self.lines: dict[str, str] = {}          # what the page shows, replayed when homy-hmi restarts
        self.volume_wanted: float | None = None  # the slider's latest value, not yet sent to wpctl
        self.volume_shown = -1.0
        self.dragged_at = -60.0                  # (monotonic time: never, so far)
        CACHE.mkdir(parents=True, exist_ok=True)
        self.no_art = CACHE / "none.png"
        self.no_art.write_bytes(_empty_png())
        self._set("string", "music/title", NO_TITLE)
        self._set("string", "music/artist", NO_ARTIST)
        self._set("number", "music/playIcon", "1")
        self._set("image", "music/cover/image", str(self.no_art))

    def start(self):
        airplay.AirPlayWatcher(self._track).start()
        threading.Thread(target=self._volume_loop, daemon=True).start()

    def ready(self):
        """homy-hmi (re)started: watch the page, show what it showed"""
        self.send("watch music/action")
        self.send("watch music/volume/value")
        with self.lock:
            for line in self.lines.values():
                self.send(line)

    def _set(self, kind: str, path: str, value: str):
        line = f"{kind} {path} {value}"
        with self.lock:
            if self.lines.get(path) == line:
                return
            self.lines[path] = line
        self.send(line)

    # ── AirPlay ─────────────────────────────────────────────────────────────

    def _track(self, info: airplay.TrackInfo):
        self._set("string", "music/title", info.title or NO_TITLE)
        self._set("string", "music/artist", info.artist or NO_ARTIST)
        self._set("number", "music/playIcon", "2" if info.playing else "1")
        art = self.no_art
        if info.art:
            art = CACHE / f"cover-{hashlib.sha1(info.art).hexdigest()[:12]}.img"
            if not art.exists():
                for old in CACHE.glob("cover-*.img"):     # one cover at a time
                    old.unlink(missing_ok=True)
                art.write_bytes(info.art)
        self._set("image", "music/cover/image", str(art))

    def on_number(self, path: str, value: float) -> bool:
        if path == "music/action":
            if int(value) in ACTIONS:
                airplay.run_action(ACTIONS[int(value)])
                self.send("number music/action 0")        # armed for the next tap
            return True
        if path == "music/volume/value":
            if abs(value - self.volume_shown) > 0.001:   # (not just what was shown here)
                with self.lock:
                    self.volume_wanted = max(0.0, min(1.0, value))
                    self.dragged_at = time.monotonic()
            return True
        return False

    # ── the volume ──────────────────────────────────────────────────────────

    def _volume_loop(self):
        polled = -VOLUME_POLL                    # read it right away
        while True:
            with self.lock:
                wanted, self.volume_wanted = self.volume_wanted, None
                dragging = time.monotonic() - self.dragged_at < 1.0
            if wanted is not None:
                subprocess.run(["wpctl", "set-volume", SINK, f"{wanted:.3f}"], capture_output=True, timeout=3)
                self.volume_shown = wanted
            elif not dragging and time.monotonic() - polled > VOLUME_POLL:
                polled = time.monotonic()
                v = _get_volume()
                if v is not None and abs(v - self.volume_shown) > 0.005:
                    self.volume_shown = min(1.0, v)
                    self._set("number", "music/volume/value", f"{self.volume_shown:.3f}")
            time.sleep(VOLUME_EVERY)
