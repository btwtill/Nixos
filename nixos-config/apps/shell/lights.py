"""The Lights app (homy-neo-hmi's LightsApp): lights placed on the floorplan.

  add-light button (bulb with plus)  a new light, at the free spot closest to
                                     the middle of the plan
  settings button (gear)             edit mode on/off: the lights show the move
                                     icon and can be dragged; the pages don't
                                     scroll meanwhile
  a light, tapped                    on/off, when the finger lifts
  a light, held (HOLD seconds)       selected (check badge): starts a selection;
                                     the release after it does not switch it
  a light, tapped, while any light   in or out of the selection (not on/off),
  is selected                        so several lights can be selected
  the plan, tapped beside the lights the selection is cleared (also: edit mode)
  a light, touched in edit mode      selected, alone (no multi-selection while
                                     editing); dragging it still moves it
  the side panel in edit mode        the selected light's settings:
                                       switch   the light's size on the plan:
                                                on = large marker, off = small
                                       list     Home Assistant's lights: a tap
                                                assigns that one to it (one per
                                                light: it replaces the one
                                                before), tapped again: none;
                                                the list scrolls
                                       Delete   removes the light
  the side panel                     slides in while any light is selected; the
                                     pages don't scroll, the plan can be dragged
                                     sideways (also while editing) to show what
                                     the panel covers. Not editing: the
                                     control page for the selected lights:
                                       ring     brightness
                                       switch   (upright) colour wheel ↔ temperature
                                       wheel    the hue: the knob's angle
                                       ring     colour temperature (cold → warm)
                                       button   (small, arrow) a bigger colour
                                                popup: not built yet

  lights button (two bulbs, first)   all lights selected (the side panel's control
                                     page then drives them all); highlighted while
                                     all are; tapped then: none. Not in edit mode.

A light shows what its Home Assistant light is doing: `level` (brightness
0-1, 0 = off) and `color`; the file fades both over 1.5 s. Until a light is
connected to one (`entities`, the settings page's list), it shows the
not-connected icon and a tap switches only its look (level 1 / 0, kept in the
file below). Connected, both directions:
  here → HA   a tap (on/off, back to the brightness it had), the brightness
              ring, the wheel (hue, full saturation), the temperature ring
              (colour_temp_kelvin) go out through LightSender (light_client):
              steps while dragging, paced per light, and the final value when
              the finger lifts off the panel (sidePanel/press 0)
  HA → here   the connected lights' states every POLL seconds: level, colour,
              and wheel/temperature from HA's colour mode. After a change from
              here, a light's states are ignored until they show that change
              (at most EXPECT s), so HA's lagging state doesn't pull the light
              and the controls back.
Lights that can't follow a drag smoothly can be listed in secrets.json:
  "lights_final_only": ["light.wohnzimmer_decke"]   (only the final value)

The lights are kept in ~/.config/homy/lights.json:
  {"markers": [{"x": 375, "y": 176, "large": true}, …]}
x/y: the light's centre on the floorplan (750 × 353); large: the marker's
size (the settings switch; missing = small).

  homy-hmi → here   number lights/add 1|0|2                  the button: down, up, slid off
                    number lights/editPress 1|0|2            the gear
                    number lights/selectAll 1|0|2            the lights button (first)
                    number lights/floorplan/markers/3/x 280  a light was dragged (edit mode)
                    number lights/floorplan/markers/3/press  a light: 1 down, 0 up, 2 slid off
                    number lights/floorplan/planPress        the plan (also under a light or the panel)
                    number lights/sidePanel/press            the side panel
                    number lights/sidePanel/toggle/press     settings: the switch
                    number lights/sidePanel/lights/2/press   settings: a Home Assistant light
                    number lights/sidePanel/delete/press     settings: Delete
                    number lights/sidePanel/brightness/value 0.6       control: brightness ring
                    number lights/sidePanel/wheel/dragX|dragY -40     control: the wheel's knob
                    number lights/sidePanel/temperature/value 0.3      control: temperature ring
                    number lights/sidePanel/mode/press       control: the upright switch
                    number lights/sidePanel/toggle/on 0.4    a switch's knob while it is slid
                                                             (also mode/on); tapped or slid,
                                                             the state is decided on release
                    number lights/sidePanel/expand/press     control: the small arrow button
  here → homy-hmi   list lights/floorplan/markers add PlacedLightInterface   one more light
                    number lights/floorplan/markers/3/x 245  its marker's top left
                    number lights/edit 1                     the gear highlighted
                    number lights/allSelected 1              the lights button highlighted
                    number lights/scroll 0                   the pages don't scroll
                    number lights/panel 1                    the side panel in (0: out)
                    number lights/sidePanel/page 1           its page: 0 none, 1 settings,
                                                             2 control (wheel), 3 control (temperature)
                    number lights/sidePanel/mode/on 1        control: the switch (1: temperature)
                    color lights/sidePanel/wheel/color #FF8A1E   control: the knob's dot
                    number lights/sidePanel/toggle/on 1      the switch
                    list lights/sidePanel/lights add LightRowInterface   a row
                    string lights/sidePanel/lights/2/label Ceiling Light 02
                    number lights/sidePanel/lights/2/selected 1   assigned to the light
                    number lights/floorplan/markers/3/edit 1 the light can be dragged
                    number lights/floorplan/markers/3/marker/icon 1   0 bulb, 1 move, 2 not connected
                    number lights/floorplan/markers/3/marker/level 0.5  brightness (0: off)
                    color lights/floorplan/markers/3/marker/color #FFD9A0   the ring's colour
                    number lights/floorplan/markers/3/marker/selected 1   the check badge
                    number lights/floorplan/markers/3/marker/isLarge 1    large marker (0: small)

The lights are a list in the file (FloorPlan's `markers`, one PlacedLight per
item), so there is no fixed number of them.
"""
from __future__ import annotations

import colorsys
import json
import math
import threading
import time
import uuid
from pathlib import Path

from light_client import HAClient, LightSender
from scenes import Scenes

SECRETS = Path.home() / ".config" / "home-app" / "secrets.json"
STORE = Path.home() / ".config" / "homy" / "lights.json"

LIST = "lights/floorplan/markers"
ITEM = "PlacedLightInterface"   # the view model of one list item (artboard PlacedLight)
SIZE = 100              # the LightMarker artboard
PLAN_W, PLAN_H = 750, 353
SPACING = 110           # new lights are placed at least this far apart
SAVE_AFTER = 1.0        # s: a dragged light is saved once it rests this long
SLID = 0.25             # a switch's knob moved this far (of its way): slid, not tapped
PAN_MAX = 287           # px the plan can move left with the side panel open: its right
                        # edge clear of the panel (the file clamps the same, "Plan pan")
PAN_TAP = 8             # px: a plan touch that moved less is still a tap
POLL = 2.0              # s: Home Assistant's light states are fetched this often
EXPECT = 10.0           # s: after a change from here, HA's states of that light are ignored
                        # until they show it (a slow light), at most this long
REST = 1.5              # s: the final value of a drag whose release wasn't seen
RELEASED = 0.05         # s: the final value after the finger lifted (its last report first)
HOLD = 0.5              # s: a light held this long is selected instead of switched
SAME_TOUCH = 0.1        # s: a plan press this close to a light press is that light's touch
DEFAULT_COLOR = "#EADFB6"   # the ring of a light with no colour (white light, not connected)
ICON_BULB, ICON_MOVE, ICON_NOT_CONNECTED = 0, 1, 2
PANEL = "lights/sidePanel"
ROWS = PANEL + "/lights"
ROW = "LightRowInterface"       # the view model of one row (artboard LightRow)
PAGE_NONE, PAGE_SETTINGS, PAGE_COLOR, PAGE_TEMPERATURE = 0, 1, 2, 3
CONTROLS = (PANEL + "/brightness/value", PANEL + "/wheel/dragX", PANEL + "/wheel/dragY",
            PANEL + "/temperature/value")
WHEEL_KNOB = 60         # the knob's distance from the wheel's centre when a light's hue is shown
HUE_AT_RIGHT = 300      # the wheel's hue at 3 o'clock; it grows clockwise (ColorWheel.png)
# The temperature ring, start → end: cold → warm (the ring's coldColor/midColor/hotColor)
KELVIN_COLD, KELVIN_WARM = 6500, 2200
TEMPERATURE_COLORS = ((0x7E, 0xC4, 0xF8), (0xF4, 0xEE, 0xE6), (0xFF, 0x84, 0x18))


def _clamp(v: float) -> float:
    return max(0.0, min(1.0, v))


def _hue_hex(hue: float) -> str:
    """a fully saturated colour of that hue (0-360), as #RRGGBB"""
    r, g, b = colorsys.hsv_to_rgb((hue % 360) / 360, 1.0, 1.0)
    return "#{:02X}{:02X}{:02X}".format(round(r * 255), round(g * 255), round(b * 255))


def _temperature_hex(t: float) -> str:
    """the temperature ring's colour at t (0 cold … 1 warm), as #RRGGBB"""
    (a, b), f = ((TEMPERATURE_COLORS[0], TEMPERATURE_COLORS[1]), t * 2) if t < 0.5 else \
                ((TEMPERATURE_COLORS[1], TEMPERATURE_COLORS[2]), t * 2 - 1)
    return "#{:02X}{:02X}{:02X}".format(*(round(x + (y - x) * f) for x, y in zip(a, b)))


class Lights:
    def __init__(self, send, log):
        self.send, self.log = send, log
        self.lock = threading.Lock()
        self.markers: list[dict] = self._load()
        self.scenes = Scenes(self, self._load_scenes())   # page 2 (scenes.py)
        self.pressed: set[str] = set()           # buttons with a finger down on them
        self.edit = False
        self.wake = threading.Condition(self.lock)    # the jobs thread (_run_jobs)
        self.due: dict[str, float] = {}               # job → when it runs
        self.jobs = {"save": self._save, "final": self._send_final, "wheel": self._wheel_moved}
        self.selected: set[int] = set()
        self.hold_timer: threading.Timer | None = None
        self.held = False                        # the current touch selected its light
        self.light_down = -1.0                   # when a light or the panel was last pressed
        self.plan_down = -1.0                    # when the plan was last pressed
        try:
            secrets = json.loads(SECRETS.read_text())
        except (OSError, json.JSONDecodeError):
            secrets = {}
        self.ha = HAClient(secrets.get("ha_url", "http://localhost:8123"), secrets.get("ha_token", ""))
        self.sender = LightSender(self.ha, final_only=secrets.get("lights_final_only", []),
                                  log=lambda msg: log(f"lights: {msg}"), on_result=self._sent)
        self.expect: dict[str, tuple[float, dict]] = {}   # HA light → (until, what was sent to it)
        self.final_values: dict[str, dict] = {}  # HA light → what goes out when the finger lifts
        self.touching = False                    # a finger is on the side panel (its controls)
        self.touch_at = 0.0                      # … since then
        self.ha_ok: bool | None = None           # Home Assistant answered the last poll (None: not asked yet)
        self.started = False
        self.ha_lights: list[dict] = []          # Home Assistant's lights: {"entity_id", "name"}
        self.ha_error = ""                       # why the list is empty, if it is
        self.rows_shown: tuple | None = None     # what the list rows show now
        self.settings_for: int | None = None     # the light the settings page shows
        self.wheel = {"X": 0.0, "Y": 0.0}        # the colour wheel's drag point (from its centre)
        self.switch_pos: dict[str, float] = {}   # a switch with a finger on it → its knob's place
        self.pan = 0.0                           # the plan's sideways offset (side panel open)
        self.panned = False                      # the plan was panned since the finger went down
        self.pan_start = 0.0                     # … from here

    def ready(self):
        """homy-hmi (re)started: watch the buttons, show the lights."""
        self.send("watch lights/add")
        self.send("watch lights/editPress")
        self.send("watch lights/selectAll")
        self.send("watch lights/floorplan/planPress")
        self.send("watch lights/pan")
        self.send("watch lights/sidePanel/press")
        for name in ("toggle", "delete", "mode", "expand"):
            self.send(f"watch {PANEL}/{name}/press")
        for path in CONTROLS:
            self.send(f"watch {path}")
        for name in ("toggle", "mode"):
            self.send(f"watch {PANEL}/{name}/on")   # the knob, while it slides
        self.rows_shown = None
        with self.lock:
            self._show_edit()
            self.send(f"list {LIST} clear")
            for m in range(len(self.markers)):
                self._add_item(m)
            self.scenes.ready()
            if not self.started:
                self.started = True
                threading.Thread(target=self._run_jobs, daemon=True).start()
                threading.Thread(target=self._poll_ha, daemon=True).start()

    def key(self, k: str):
        """a key from the on-screen keyboard, sent to the shell (scene rename)"""
        with self.lock:
            self.scenes.key(k)

    def on_number(self, path: str, value: float) -> bool:
        if not path.startswith("lights/"):
            return False
        with self.lock:
            if self.scenes.on_number(path, value):
                return True
            if path == "lights/add":
                if self._tapped(path, value):
                    self._add()
            elif path == "lights/editPress":
                if self._tapped(path, value):
                    self.edit = not self.edit
                    if self.edit:
                        self._clear_selection()          # editing moves lights, nothing is selected
                    self._show_edit()
                    for m in range(len(self.markers)):
                        self._show_edit_item(m)
                    if not self.edit:
                        self._save()
            elif path == "lights/selectAll":
                if self._tapped(path, value):
                    self._select_all()
            elif path.startswith(LIST + "/") and path.endswith(("/x", "/y")):
                self._dragged(int(path.split("/")[3]), path[-1], value)
            elif path.startswith(LIST + "/") and path.endswith("/press"):
                self._light_press(int(path.split("/")[3]), value)
            elif path == "lights/pan":
                self._pan(value)
            elif path == "lights/floorplan/planPress":
                self._plan_press(value)
            elif path == "lights/sidePanel/press":
                if value == 1:                   # the plan underneath reports it too: not a plan tap
                    self.light_down = self.touch_at = time.monotonic()
                    self.touching = True
                elif value == 0:                 # the finger lifted: the controls' final values
                    self.touching = False
                    self._run_now("wheel")
                    if self.final_values:        # (a control's last value may come right after this)
                        self._later("final", RELEASED)
                # 2: slid off the panel, still dragging (a ring pulled outwards): REST decides
            elif path == f"{PANEL}/toggle/press":
                large = self._switch_state("toggle")
                new = None if large is None else self._switch("toggle", value, large)
                if new is not None and new != large:
                    self._toggle_large(self._panel_light())
            elif path in (f"{PANEL}/toggle/on", f"{PANEL}/mode/on"):
                self._switch_moved(path.split("/")[2], value)
            elif path == f"{PANEL}/delete/press":
                m = self._panel_light()
                if self._tapped(path, value) and m is not None:
                    self._delete(m)
            elif path.startswith(ROWS + "/") and path.endswith("/press"):
                if self._tapped(path, value):
                    self._toggle_entity(int(path.split("/")[3]))
            elif path == f"{PANEL}/mode/press":
                temperature = self._switch_state("mode")
                new = None if temperature is None else self._switch("mode", value, temperature)
                if new is not None and new != temperature:
                    self._toggle_mode()
            elif path == f"{PANEL}/expand/press":
                if self._tapped(path, value):
                    self.log("lights: colour popup (not built yet)")
            elif path == f"{PANEL}/brightness/value":
                self._set_brightness(value)
            elif path in (f"{PANEL}/wheel/dragX", f"{PANEL}/wheel/dragY"):
                self.wheel[path[-1]] = value     # X and Y come as two reports: one hue from both
                if "wheel" not in self.due:      # (not pushed back by every frame: it'd never run)
                    self._later("wheel", 0.01)
            elif path == f"{PANEL}/temperature/value":
                self._set_temperature(value)
            else:
                return False
        return True

    def _light_press(self, m: int, value: float):
        """tap: on/off when the finger lifts, or, while lights are selected, in or
        out of the selection; hold: select it (that release does nothing)"""
        if m >= len(self.markers):
            return
        if self.edit:                            # editing: the touched light alone is selected
            if value == 1:
                self.light_down = time.monotonic()
                self._set_selected(m, True)      # first: the selection never empties, so the
                for other in sorted(self.selected - {m}):   # panel stays and the plan keeps its pan
                    self._set_selected(other, False)
            return
        if self.hold_timer:
            self.hold_timer.cancel()
            self.hold_timer = None
        if value == 1:
            self.light_down = time.monotonic()
            self.held = False
            self.hold_timer = threading.Timer(HOLD, self._hold, (m,))
            self.hold_timer.daemon = True
            self.hold_timer.start()
        elif value == 0 and not self.held and self.selected:
            self._set_selected(m, m not in self.selected)
        elif value == 0 and not self.held:
            self._toggle_level(m)
        # 2: slid off, nothing

    def _connected(self, m: int) -> bool:
        """light m has a Home Assistant light; one without stays off, without a colour"""
        return bool(self.markers[m].get("entities"))

    def _toggle_level(self, m: int):
        """on/off: on, back to the brightness it had. Not connected: nothing."""
        mk = self.markers[m]
        if not self._connected(m):
            return
        if self.ha_ok is False:
            self.log("lights: Home Assistant not reachable, the light can't be switched")
            return                                # (its look stays what the light really does)
        if mk.get("level", 0) > 0:
            mk["last_level"], mk["level"] = mk["level"], 0.0
        else:
            mk["level"] = mk.get("last_level") or 1.0
        self._show_state(m)
        self._to_ha([m], final=True, brightness=mk["level"])
        if m in self._control_lights():
            self._show_control()
        self._save()

    def _select_all(self):
        """the lights button: all lights selected, or none when they all are"""
        if self.edit or not self.markers:
            return
        if len(self.selected) == len(self.markers):
            self._clear_selection()
            return
        for m in range(len(self.markers)):
            if m not in self.selected:
                self.selected.add(m)
                self.send(f"number {LIST}/{m}/marker/selected 1")
        self._show_edit()

    # ── Home Assistant ───────────────────────────────────────────────────────

    def _to_ha(self, lights: list[int], final: bool = False, **values):
        """values (brightness 0-1, hs (hue, saturation 0-1), kelvin) → the HA
        lights of these lights. A step (final=False, a control being dragged)
        is followed by the final value when the finger lifts off the panel
        (or, if that isn't seen, once the controls rest REST seconds)."""
        for m in lights:
            for e in self.markers[m].get("entities", []):
                self.sender.update(e, final=final, **values)
                self._expect(e, values)
                if final:
                    self.final_values.pop(e, None)
                    continue
                p = self.final_values.setdefault(e, {})
                if "hs" in values:
                    p.pop("kelvin", None)
                if "kelvin" in values:
                    p.pop("hs", None)
                p.update(values)
        if not final and self.final_values:
            self._later("final", REST if self.touching else RELEASED)

    def _send_final(self):
        values, self.final_values = self.final_values, {}
        for e, v in values.items():
            self.sender.update(e, final=True, **v)
            self._expect(e, v)

    def _expect(self, e: str, values: dict):
        """what HA should report for e once the change arrived: until then (at
        most EXPECT seconds) its reports are older states and are ignored —
        they would pull the light and the controls back"""
        until, target = self.expect.get(e, (0.0, {}))
        target = dict(target) if until > time.monotonic() else {}   # (an expired one is no target any more)
        if "brightness" in values:
            target["level"] = values["brightness"]
        if "hs" in values:
            target.pop("kelvin", None)
            target["hue"] = values["hs"][0]
        if "kelvin" in values:
            target.pop("hue", None)
            target["kelvin"] = values["kelvin"]
        self.expect[e] = (time.monotonic() + EXPECT, target)

    def _sent(self, e: str, ok: bool):
        """LightSender: a command to e went out (ok) or was lost (HA down, refused).
        Lost: nothing to wait for — HA's next state is the truth again, and the
        light and the controls show it."""
        if not ok:
            with self.lock:
                self.expect.pop(e, None)

    @staticmethod
    def _arrived(state: dict, target: dict) -> bool:
        """whether HA's state shows the change that was sent"""
        attrs = state.get("attributes", {}) or {}
        on = state.get("state") == "on"
        if "level" in target:
            if (target["level"] > 0) != on:
                return False
            b = attrs.get("brightness")
            if on and b is not None and abs(b / 255 - target["level"]) > 0.03:
                return False
        if not on:
            return "level" in target           # off: no colour to compare
        if "hue" in target:
            hs = attrs.get("hs_color")
            if not hs or abs((float(hs[0]) - target["hue"] + 180) % 360 - 180) > 6:
                return False
        if "kelvin" in target:
            k = attrs.get("color_temp_kelvin")
            if not k or abs(float(k) - target["kelvin"]) > 150:
                return False
        return True

    def _turned_on(self, m: int) -> dict:
        """a colour picked for a light that is off turns it on (as HA does):
        here too, at the brightness it had"""
        mk = self.markers[m]
        if mk.get("level", 0) > 0:
            return {}
        mk["level"] = mk.get("last_level") or 1.0
        return {"brightness": mk["level"]}

    def _poll_ha(self):
        """Home Assistant's light states → the lights connected to them (in the
        background). Only the connected lights, one small request each: all of
        /api/states (every entity) every POLL s costs a Pi and HA too much."""
        while True:
            with self.lock:
                wanted = {mk["entities"][0] for mk in self.markers if mk.get("entities")}
            states = {}
            for e in wanted:
                s = self.ha.get_state(e)
                if isinstance(s, dict):
                    states[e] = s
            now = time.monotonic()
            with self.lock:
                if wanted and bool(states) != self.ha_ok:   # HA came up / went away (e.g. still starting)
                    self.ha_ok = bool(states)
                    self.log(f"lights: Home Assistant {'reachable' if self.ha_ok else 'NOT reachable'}")
                    for m in range(len(self.markers)):
                        self._show_edit_item(m)
                if self.touching and now - self.touch_at < 15:
                    states = {}                       # a finger on the controls: don't move them under it
                for e, s in states.items():
                    until, target = self.expect.get(e, (0.0, {}))
                    if e in self.expect:
                        arrived = self._arrived(s, target)
                        if now < until and not arrived:
                            continue                  # an older state: the change is still on its way
                        if not arrived:               # HA said ok, but the light didn't take it
                            a = s.get("attributes", {}) or {}
                            self.log(f"lights: {e} did not take {target} within {EXPECT:.0f} s: HA reports "
                                     f"{s.get('state')}, brightness {a.get('brightness')}, mode {a.get('color_mode')}, "
                                     f"hs {a.get('hs_color')}, kelvin {a.get('color_temp_kelvin')}")
                        del self.expect[e]
                    if e in self.final_values:        # a control is still being dragged
                        continue
                    for m, mk in enumerate(self.markers):
                        if (mk.get("entities") or [None])[0] == e:
                            self._show_ha_state(m, s)
            time.sleep(POLL)

    def _show_ha_state(self, m: int, state: dict):
        """a Home Assistant light state → light m's level, colour, hue/temperature"""
        attrs = state.get("attributes", {}) or {}
        on = state.get("state") == "on"
        new = {"level": round((attrs.get("brightness") or 255) / 255, 3) if on else 0.0}
        kelvin, hs = attrs.get("color_temp_kelvin"), attrs.get("hs_color")
        if on and attrs.get("color_mode") == "color_temp" and kelvin:
            k = max(KELVIN_WARM, min(KELVIN_COLD, float(kelvin)))
            t = (KELVIN_COLD - k) / (KELVIN_COLD - KELVIN_WARM)
            new.update(mode="temperature", kelvin=round(k), color=_temperature_hex(t))
        elif on and hs and len(hs) >= 2:
            r, g, b = colorsys.hsv_to_rgb((float(hs[0]) % 360) / 360, _clamp(float(hs[1]) / 100), 1.0)
            new.update(mode="color", hue=round(float(hs[0]) % 360, 1),
                       color="#{:02X}{:02X}{:02X}".format(round(r * 255), round(g * 255), round(b * 255)))
        if m in self._control_lights():
            # shown on the control page: the page stays as picked here (HA's
            # colour mode would switch it back before a colour was even sent)
            new.pop("mode", None)
        mk = self.markers[m]
        if all(mk.get(k) == v for k, v in new.items()):
            return
        if mk.get("level", 0) > 0 and new["level"] == 0:
            mk["last_level"] = mk["level"]
        mk.update(new)
        self._show_state(m)
        lights = self._control_lights()
        if lights and lights[0] == m:
            self._show_control()
        self._save()

    def _toggle_large(self, m: int):
        """the settings switch: the light's marker large or small"""
        mk = self.markers[m]
        mk["large"] = not mk.get("large", False)
        self._show_size(m)
        self._save()

    # ── the side panel's switches: tapped or slid ────────────────────────────
    # The file moves a switch's knob with the finger while it slides and writes
    # the knob's place to `on` (0 … 1); the state is decided here, on release.

    def _switch_state(self, name: str) -> bool | None:
        """what the switch shows now (None: its page isn't shown)"""
        if name == "toggle":
            m = self._panel_light()
            return None if m is None else self.markers[m].get("large", False)
        lights = self._control_lights()
        return None if not lights else self.markers[lights[0]].get("mode") == "temperature"

    def _switch(self, name: str, value: float, state: bool) -> bool | None:
        """the switch's press: 1 down, 0 up, 2 slid off. Returns the new state
        once the finger is gone (None before): slid, the side the knob was let
        go on; tapped, the other side. The knob is put back on its side."""
        path = f"{PANEL}/{name}/press"
        if value == 1:
            self.pressed.add(path)
            self.switch_pos[name] = float(state)
            return None
        was_down = path in self.pressed
        self.pressed.discard(path)
        pos = self.switch_pos.pop(name, float(state))
        if abs(pos - float(state)) > SLID:
            new = pos >= 0.5
        elif was_down and value == 0:
            new = not state
        else:
            new = state
        self.send(f"number {PANEL}/{name}/on {1 if new else 0}")
        return new

    def _switch_moved(self, name: str, value: float):
        """a switch's knob moved with the finger (it reports where, 0 … 1)"""
        if name in self.switch_pos:
            self.switch_pos[name] = value
            return
        state = self._switch_state(name)          # moved after the finger was gone: back to its side
        if state is not None and value != float(state):
            self.send(f"number {PANEL}/{name}/on {1 if state else 0}")

    def _show_size(self, m: int):
        large = self.markers[m].get("large", False)
        self.send(f"number {LIST}/{m}/marker/isLarge {1 if large else 0}")
        if m == self._panel_light():              # the settings page's switch follows it
            self.send(f"number {PANEL}/toggle/on {1 if large else 0}")

    # ── the side panel's control page (lights selected, not editing) ─────────
    # Brightness ring, and per light either the colour wheel (mode "color") or
    # the temperature ring (mode "temperature"), switched by the upright switch.
    # It shows the first selected light; a change goes to all selected lights.
    # A light connected to Home Assistant follows (see _to_ha); the others: their look only.

    def _control_lights(self) -> list[int]:
        return [] if self.edit else sorted(self.selected)

    def _show_control(self):
        lights = self._control_lights()
        mk = self.markers[lights[0]]
        temperature = mk.get("mode") == "temperature"
        self.send(f"number {PANEL}/page {PAGE_TEMPERATURE if temperature else PAGE_COLOR}")
        self.send(f"number {PANEL}/mode/on {1 if temperature else 0}")
        self.send(f"number {PANEL}/brightness/value {round(mk.get('level', 0.0), 3)}")
        if "kelvin" in mk:
            t = (KELVIN_COLD - mk["kelvin"]) / (KELVIN_COLD - KELVIN_WARM)
            self.send(f"number {PANEL}/temperature/value {round(t, 3)}")
        hue = mk.get("hue")
        if hue is None:                           # no colour picked yet: the knob in the middle
            x = y = 0.0
        else:
            a = math.radians(hue - HUE_AT_RIGHT)
            x, y = WHEEL_KNOB * math.cos(a), WHEEL_KNOB * math.sin(a)
        self.wheel = {"X": x, "Y": y}
        self.send(f"number {PANEL}/wheel/dragX {x:.1f}")
        self.send(f"number {PANEL}/wheel/dragY {y:.1f}")
        self.send(f"color {PANEL}/wheel/color {_hue_hex(hue) if hue is not None else mk.get('color') or DEFAULT_COLOR}")

    def _toggle_mode(self):
        lights = self._control_lights()
        if not lights:
            return
        mode = "color" if self.markers[lights[0]].get("mode") == "temperature" else "temperature"
        for m in filter(self._connected, lights):  # the lights take that mode's colour (if they have one)
            mk = self.markers[m]
            mk["mode"] = mode
            if mode == "temperature" and "kelvin" in mk:
                t = (KELVIN_COLD - mk["kelvin"]) / (KELVIN_COLD - KELVIN_WARM)
                mk["color"] = _temperature_hex(t)
                self._to_ha([m], final=True, kelvin=mk["kelvin"], **self._turned_on(m))
            elif mode == "color" and mk.get("hue") is not None:
                mk["color"] = _hue_hex(mk["hue"])
                self._to_ha([m], final=True, hs=(mk["hue"], 1.0), **self._turned_on(m))
            self._show_state(m)
        self._show_control()
        self._save()

    def _set_brightness(self, value: float):
        level = _clamp(value)
        lights = self._control_lights()
        if lights and abs(level - self.markers[lights[0]].get("level", 0.0)) < 0.005:
            return                                # what was shown here, reported back: no change
        for m in filter(self._connected, lights):
            mk = self.markers[m]
            if mk.get("level", 0) > 0 and level == 0:
                mk["last_level"] = mk["level"]
            mk["level"] = level
            self._show_state(m)
        self._to_ha(lights, brightness=level)
        self._save_soon()

    def _wheel_moved(self):
        """the colour wheel's knob was dragged: its angle is the hue"""
        x, y = self.wheel["X"], self.wheel["Y"]
        if math.hypot(x, y) < 4:                  # the very middle has no hue
            return
        hue = (math.degrees(math.atan2(y, x)) + HUE_AT_RIGHT) % 360
        hue = round(hue, 1)
        lights = self._control_lights()
        if lights and self.markers[lights[0]].get("hue") is not None and abs((hue - self.markers[lights[0]]["hue"] + 180) % 360 - 180) < 1:
            return
        color = _hue_hex(hue)
        self.send(f"color {PANEL}/wheel/color {color}")
        for m in filter(self._connected, lights):
            on = self._turned_on(m)
            self.markers[m].update(hue=hue, color=color)
            self._show_state(m)
            self._to_ha([m], hs=(hue, 1.0), **on)
        self._save_soon()

    def _set_temperature(self, value: float):
        t = _clamp(value)
        kelvin = round(KELVIN_COLD - t * (KELVIN_COLD - KELVIN_WARM))
        lights = self._control_lights()
        if lights and abs(kelvin - self.markers[lights[0]].get("kelvin", -100)) < 10:
            return
        color = _temperature_hex(t)
        for m in filter(self._connected, lights):
            on = self._turned_on(m)
            self.markers[m].update(kelvin=kelvin, color=color)
            self._show_state(m)
            self._to_ha([m], kelvin=kelvin, **on)
        self._save_soon()

    def _save_soon(self):
        """save once the controls rest (they report every frame while dragged)"""
        self._later("save", SAVE_AFTER)

    # ── jobs for later: one thread for all of them ───────────────────────────
    # (a threading.Timer per report would start a thread per frame while dragging)

    def _later(self, job: str, delay: float):
        """run job ("save", "final", "wheel") in delay seconds; again: from now"""
        self.due[job] = time.monotonic() + delay
        self.wake.notify()

    def _run_now(self, job: str):
        if self.due.pop(job, None) is not None:
            self.jobs[job]()

    def _run_jobs(self):
        with self.lock:
            while True:
                now = time.monotonic()
                for job in [j for j, t in self.due.items() if t <= now]:
                    del self.due[job]
                    try:
                        self.jobs[job]()
                    except Exception as e:            # one bad job must not stop the others
                        self.log(f"lights: {job} failed ({e!r})")
                nxt = min(self.due.values(), default=None)
                self.wake.wait(None if nxt is None else max(0.0, nxt - time.monotonic()))

    # ── the side panel's settings page ───────────────────────────────────────
    def _panel_light(self) -> int | None:
        """the light the settings page is about: the one selected in edit mode"""
        if self.edit and len(self.selected) == 1:
            return next(iter(self.selected))
        return None

    def _show_settings(self):
        m = self._panel_light()
        if m is None:
            if self._control_lights():
                self._show_control()
            else:
                self.send(f"number {PANEL}/page {PAGE_NONE}")
            return
        self.send(f"number {PANEL}/page {PAGE_SETTINGS}")
        self.send(f"number {PANEL}/toggle/on {1 if self.markers[m].get('large', False) else 0}")
        mine = set(self.markers[m].get("entities", []))
        rows = [(l["name"], l["entity_id"] in mine) for l in self.ha_lights] or [(self.ha_error or "Loading …", False)]
        shown = tuple(name for name, _ in rows)
        if self.rows_shown is None or tuple(n for n, _ in self.rows_shown) != shown:
            self.send(f"list {ROWS} clear")
            for r, (name, _) in enumerate(rows):
                self.send(f"list {ROWS} add {ROW}")
                self.send(f"string {ROWS}/{r}/label {name}")
                self.send(f"watch {ROWS}/{r}/press")
        for r, (_, on) in enumerate(rows):
            self.send(f"number {ROWS}/{r}/selected {1 if on else 0}")
        self.rows_shown = tuple(rows)

    def _refresh_ha_lights(self):
        """Home Assistant's lights, for the list (in the background)"""
        states = self.ha.get_states()
        with self.lock:
            if states is None:
                self.ha_lights, self.ha_error = [], "Home Assistant not reachable"
            else:
                lights = [s for s in states if s.get("entity_id", "").startswith("light.")]
                self.ha_lights = sorted(({"entity_id": s["entity_id"],
                                          "name": s.get("attributes", {}).get("friendly_name", s["entity_id"])}
                                         for s in lights), key=lambda l: l["name"].lower())
                self.ha_error = "" if lights else "No lights in Home Assistant"
            self._show_settings()

    def _toggle_entity(self, row: int):
        """a Home Assistant light tapped in the list: the light's one HA light
        (replacing the one before), or none when it was already that one.
        `entities` stays a list, so several per light remain possible later."""
        m = self._panel_light()
        if m is None or row >= len(self.ha_lights):
            return
        entities = self.markers[m].setdefault("entities", [])
        e = self.ha_lights[row]["entity_id"]
        entities[:] = [] if e in entities else [e]
        self._show_state(m)                       # (none any more: off)
        self._save()
        self._show_settings()
        self._show_edit_item(m)

    def _delete(self, m: int):
        """the light goes: off the plan, out of the list and the file"""
        self.send(f"list {LIST} remove {m}")
        self.markers.pop(m)
        self.selected = {i - (i > m) for i in self.selected if i != m}
        self._save()
        self._show_edit()
        self.log(f"lights: light {m} deleted")

    def _hold(self, m: int):
        with self.lock:
            self.hold_timer = None
            self.held = True
            self._set_selected(m, True)

    def _plan_press(self, value: float):
        """the plan tapped beside the lights: clear the selection. A press on a
        light reaches the plan too (it lies underneath): those are left out."""
        now = time.monotonic()
        if value == 1:
            self.plan_down = now
            self.panned = False
            self.pan_start = self.pan
        elif value == 0 and self.light_down < self.plan_down - SAME_TOUCH and not self.panned:
            self._clear_selection()                # (a pan's release is no tap)

    def _pan(self, value: float):
        """the plan was dragged sideways (the side panel is open): keep it in
        range — the file shows it clamped, the drag point is brought back here"""
        if abs(value - self.pan_start) > PAN_TAP:
            self.panned = True
        pan = max(-PAN_MAX, min(0.0, value))
        if pan != value:
            self.send(f"number lights/pan {pan}")
        self.pan = pan

    def _set_selected(self, m: int, on: bool):
        if (m in self.selected) == on:
            return
        (self.selected.add if on else self.selected.discard)(m)
        self.send(f"number {LIST}/{m}/marker/selected {1 if on else 0}")
        self._show_edit()                         # the panel: in with the first, out with the last

    def _clear_selection(self):
        for m in sorted(self.selected):
            self._set_selected(m, False)

    def _show_state(self, m: int):
        mk = self.markers[m]
        if not self._connected(m) and mk.get("level", 0) > 0:
            mk["level"] = 0.0                     # (switched on before it lost its HA light)
        level = mk.get("level", 0.0) if self._connected(m) else 0.0
        color = (mk.get("color") or DEFAULT_COLOR) if self._connected(m) else DEFAULT_COLOR
        self.send(f"number {LIST}/{m}/marker/level {round(level, 3)}")
        self.send(f"color {LIST}/{m}/marker/color {color}")
        self.scenes.refresh_active()              # page 2: which scene the lights show now

    def _icon(self, m: int) -> int:
        if self.edit:
            return ICON_MOVE
        connected = self.markers[m].get("entities") and self.ha_ok is not False
        return ICON_BULB if connected else ICON_NOT_CONNECTED

    def _tapped(self, path: str, value: float) -> bool:
        """a tap: the finger went down and came up on the button (2: slid off)"""
        if value == 1:
            self.pressed.add(path)
            return False
        was_down = path in self.pressed
        self.pressed.discard(path)
        return was_down and value == 0

    def _add(self):
        x, y = self._free_spot()
        self.markers.append({"id": uuid.uuid4().hex[:8], "x": x, "y": y})
        self._save()
        self._add_item(len(self.markers) - 1)
        self._show_edit()                         # (the lights button: not all selected any more)
        self.log(f"lights: light {len(self.markers) - 1} added at {x:.0f},{y:.0f}")

    def _free_spot(self) -> tuple[float, float]:
        """the spot closest to the middle of the plan that no light covers"""
        cx, cy = PLAN_W / 2, PLAN_H / 2
        spots = [(cx + dx * SPACING, cy + dy * SPACING) for dx in range(-3, 4) for dy in range(-1, 2)]
        spots = [(x, y) for x, y in spots if SIZE / 2 <= x <= PLAN_W - SIZE / 2 and SIZE / 2 <= y <= PLAN_H - SIZE / 2]
        spots.sort(key=lambda p: math.hypot(p[0] - cx, p[1] - cy))
        for x, y in spots:
            if all(math.hypot(x - m["x"], y - m["y"]) >= SPACING - 1 for m in self.markers):
                return x, y
        return cx, cy                             # all taken: on top of the others

    def _dragged(self, m: int, axis: str, value: float):
        """a light was dragged in edit mode: keep it on the plan, save it once it rests"""
        if m >= len(self.markers):
            return
        limit = (PLAN_W if axis == "x" else PLAN_H) - SIZE
        top_left = max(0.0, min(limit, value))
        if top_left != value:                     # dragged off the plan: back to the edge
            self.send(f"number {LIST}/{m}/{axis} {top_left}")
        self.markers[m][axis] = top_left + SIZE / 2
        self._later("save", SAVE_AFTER)

    def _add_item(self, m: int):
        """one more item in the file's list, for light m"""
        self.send(f"list {LIST} add {ITEM}")
        for prop in ("x", "y", "press"):
            self.send(f"watch {LIST}/{m}/{prop}")
        self._show(m)
        self._show_edit_item(m)
        self._show_state(m)
        self._show_size(m)
        if m in self.selected:
            self.send(f"number {LIST}/{m}/marker/selected 1")

    def _show(self, m: int):
        self.send(f"number {LIST}/{m}/x {self.markers[m]['x'] - SIZE / 2}")
        self.send(f"number {LIST}/{m}/y {self.markers[m]['y'] - SIZE / 2}")

    def _show_edit(self):
        self.send(f"number lights/edit {1 if self.edit else 0}")
        self.send(f"number lights/scroll {0 if self.edit or self.selected else 1}")
        self.send(f"number lights/panel {1 if self.selected else 0}")
        all_selected = bool(self.markers) and len(self.selected) == len(self.markers) and not self.edit
        self.send(f"number lights/allSelected {1 if all_selected else 0}")
        pannable = bool(self.selected)            # the panel is open, editing too (a drag on a
                                                  # light moves the light: its drag area blocks the pan)
        self.send(f"number lights/panArea {1 if pannable else 0}")
        if not self.selected and self.pan:        # the panel closed: the plan back in its place
            self.pan = 0.0
            self.send("number lights/pan 0")
        was, self.settings_for = self.settings_for, self._panel_light()
        if self.settings_for is not None and was is None:
            threading.Thread(target=self._refresh_ha_lights, daemon=True).start()   # the page opens: fresh list
        self._show_settings()

    def _show_edit_item(self, m: int):
        self.send(f"number {LIST}/{m}/edit {1 if self.edit else 0}")
        self.send(f"number {LIST}/{m}/marker/icon {self._icon(m)}")

    def _load(self) -> list[dict]:
        try:
            markers = json.loads(STORE.read_text()).get("markers", [])
        except (OSError, json.JSONDecodeError, AttributeError):
            return []
        lights = []
        for m in markers:
            if not isinstance(m, dict):
                continue
            m = {**m, "x": float(m.get("x", PLAN_W / 2)), "y": float(m.get("y", PLAN_H / 2))}
            if "on" in m:                         # saved before level existed
                m.setdefault("level", 1.0 if m.pop("on") else 0.0)
            m.setdefault("id", uuid.uuid4().hex[:8])   # what scenes refer to (saved with the next save)
            lights.append(m)
        return lights

    @staticmethod
    def _load_scenes() -> list[dict]:
        try:
            scenes = json.loads(STORE.read_text()).get("scenes", [])
        except (OSError, json.JSONDecodeError, AttributeError):
            return []
        return scenes if isinstance(scenes, list) else []

    def _save(self):
        try:
            STORE.parent.mkdir(parents=True, exist_ok=True)
            tmp = STORE.with_suffix(".tmp")
            tmp.write_text(json.dumps({"markers": self.markers, "scenes": self.scenes.store()}, indent=2))
            tmp.replace(STORE)
        except OSError as e:
            self.log(f"lights: cannot save {STORE} ({e})")
