"""The power popup (homy-neo-hmi's PowerPopup, HMIInterface/power).

The sidebar's power button opens it instead of powering off right away:
  - sliding the knob to the end of its track and letting go powers the device off
  - the moon button puts it to sleep: the display goes off (DPMS) until it is touched
  - a tap next to the card closes it

The popup reports presses as numbers (1 finger down, 0 lifted, 2 slid off) and
the knob's position as `slide` (0 at the start of the track, 145 at its end).
"""

import os
import subprocess
import threading

ROOT = "power"
WATCH = ("close", "card", "knob", "sleep", "slide")
TRACK = 145                 # how far the knob travels
POWER_OFF_AT = TRACK - 10   # let go this close to the end: power off
SLEEP_AFTER = 0.3           # seconds: the popup fades out before the display goes off
XSET = os.environ.get("HOMY_XSET", "xset")


class Power:
    def __init__(self, send, log, on_close):
        self.send, self.log, self.on_close = send, log, on_close
        self.is_open = False
        self.slide = 0.0
        self.sliding = False          # a finger is on the knob
        self.down: set[str] = set()   # backdrop / sleep button with a finger down on them

    def ready(self):
        for prop in WATCH:
            self.send(f"watch {ROOT}/{prop}")
        self._show(False)

    def open(self):
        self.log("power popup")
        self._show(True)

    def close(self):
        self._show(False)
        self.on_close()

    def _show(self, is_open: bool):
        self.is_open, self.sliding, self.slide = is_open, False, 0.0
        self.down.clear()
        self.send(f"number {ROOT}/slide 0")
        self.send(f"number {ROOT}/open {int(is_open)}")

    def on_number(self, path: str, value: float) -> bool:
        root, _, prop = path.partition("/")
        if root != ROOT:
            return False
        if not self.is_open:
            return True
        if prop == "slide":
            self.slide = value
        elif prop == "knob":
            if value == 1:
                self.sliding = True
            elif value == 0:
                self._let_go()
        elif prop in ("close", "sleep"):
            if value == 1:
                self.down.add(prop)
            elif value == 0 and prop in self.down:
                self.down.discard(prop)
                if prop == "close":
                    self.close()
                else:
                    self._sleep()
            else:
                self.down.discard(prop)
            if value == 0 and self.sliding:      # lifted after sliding off the knob
                self._let_go()
        elif prop == "card" and value == 0 and self.sliding:
            self._let_go()
        return True

    def _let_go(self):
        self.sliding = False
        if self.slide >= POWER_OFF_AT:
            self.log("power popup → systemctl poweroff")
            threading.Thread(target=subprocess.run, args=(["systemctl", "poweroff"],), daemon=True).start()
        else:
            self.slide = 0.0
            self.send(f"number {ROOT}/slide 0")  # the knob slides back

    def _sleep(self):
        self.log("power popup → sleep (display off)")
        self.close()
        timer = threading.Timer(SLEEP_AFTER, subprocess.run, args=([XSET, "dpms", "force", "off"],))
        timer.daemon = True
        timer.start()
