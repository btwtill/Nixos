"""Light scenes: the Lights app's second page (homy-neo-hmi's SceneTile grid and
ScenePopup). A scene is a stored state of some lights; it lives in lights.json
next to the lights, which it refers to by their id.

  a scene, tapped                    applied (each light's brightness, colour or
                                     colour temperature); tapped while active
                                     (the lights still show it): its lights off
  a scene, held (HOLD seconds)       the popup: the scene lifted, the other scenes
                                     faded, the card beside it:
                                       Update   the scene takes its lights' state now,
                                                and every light that is on joins it
                                       Rename   the card turns into a text field and the
                                                on-screen keyboard opens (osk show-shell: its
                                                keys come here, key()); Save or ⏎ keeps the
                                                name, the keyboard's hide key goes back
                                       Delete   held until its fill is full (DELETE_HOLD)
                                     a tap beside the card closes it
  page 1's + (last button)           a new scene from the selected lights, or
                                     from all lights when none is selected
  page 1's power (first button)      every light off

A page swipe that starts on a scene is neither a tap nor a hold: the pages'
scroll offset (lights/pagesX) is watched and a press that moved it is ignored;
so is one that scrolled the grid of scenes (lights/scenesY), which scrolls once
there are more than two rows.

homy-hmi, what the shell watches and sends:
  watch   lights/scenesAdd | lights/allOff                    1 down, 0 up, 2 slid off
          lights/scenes/2/press                               a scene
          lights/scenePopup/close|card                        the popup: beside the card, the card
          lights/scenePopup/actions/update|rename|delete/press   its rows (PopupRow)
          lights/scenePopup/renameCard/save/press             the rename view's Save
          lights/pagesX | lights/scenesY                      the pages' and the grid's scroll offset
  sends   list lights/scenes add SceneTileInterface           a scene
          color lights/scenes/2/colorA #4FBF3A (and colorB)   its gradient
          string lights/scenes/2/name Evening
          number lights/scenes/2/active 1                     its lights show it
          number lights/scenePopup/open 1, tileX/tileY, cardX/cardY
          number lights/scenes/2/dimmed 1                     faded while another one's popup is open
                                                              (2: hidden, its own popup's copy is over it)
          color lights/flyA|flyB #hex, number lights/fly 1    a new scene flies off page 1's +
          number lights/scenePopup/renaming 1                 the rename view
          string lights/scenePopup/renameCard/editName Evening|   the name being typed (| the cursor)
"""
from __future__ import annotations

import colorsys
import subprocess
import threading

LIST = "lights/scenes"
POPUP_PRESSES = {          # the popup's presses (its rows are PopupRow components) → what they are
    "lights/scenePopup/close": "close",
    "lights/scenePopup/card": "card",
    "lights/scenePopup/actions/update/press": "update",
    "lights/scenePopup/actions/rename/press": "rename",
    "lights/scenePopup/actions/delete/press": "delete",
    "lights/scenePopup/renameCard/save/press": "save",
}
ITEM = "SceneTileInterface"
POPUP = "lights/scenePopup"
MAX = 60                 # a sanity limit (the grid scrolls)
PAGE_H = 520             # the app area: the card stays inside it
HOLD = 0.5               # s: a scene held this long opens its popup
DELETE_HOLD = 1.0        # s: Delete held this long deletes (its fill: "Scene popup: delete hold 1 s")
SWIPE = 10               # px: the pages moved this far during a press: a swipe, not a tap
# where the grid puts scene i (page 2: 4 columns of SceneTile, 150 x 172, 20 apart)
GRID_X, GRID_Y, CELL_W, CELL_H, COLUMNS = 92, 14, 170, 172, 4
CARD_W, CARD_H, CARD_GAP = 238, 220, 12
NAME_MAX = 20            # characters
FLIGHT = 0.9             # s: page 1's "[Fly]" (0.8 s) has played; lights/fly back to 0
OFF_COLORS = ("#3A3A3A", "#262626")       # a scene whose lights are all off
LEVEL_SAME, HUE_SAME, KELVIN_SAME = 0.03, 4, 150


def _darker(hex_: str, f: float = 0.6) -> str:
    r, g, b = (int(hex_[i:i + 2], 16) for i in (1, 3, 5))
    return "#{:02X}{:02X}{:02X}".format(round(r * f), round(g * f), round(b * f))


def _hue_of(hex_: str) -> float:
    r, g, b = (int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return colorsys.rgb_to_hsv(r, g, b)[0]


class Scenes:
    """Runs inside Lights (its lock held): reads and changes its markers."""

    def __init__(self, lights, data: list[dict]):
        self.L = lights
        self.data = [s for s in data if isinstance(s, dict) and isinstance(s.get("lights"), dict)]
        self.hold_timer: threading.Timer | None = None
        self.delete_timer: threading.Timer | None = None
        self.held = False                 # the current press opened the popup
        self.popup: int | None = None     # the scene the popup is about
        self.pages_x = 0.0
        self.press_x = 0.0                # pages_x when a scene was pressed
        self.scenes_y = 0.0               # the grid's scroll offset (negative: scrolled down)
        self.press_y = 0.0
        self.active: list[bool] = []
        self.renaming = False
        self.edit = ""                    # the name being typed
        self.flight: threading.Timer | None = None

    # ── homy-hmi ────────────────────────────────────────────────────────────

    def ready(self):
        send = self.L.send
        for path in ("lights/scenesAdd", "lights/allOff", "lights/pagesX", "lights/scenesY"):
            send(f"watch {path}")
        for path in POPUP_PRESSES:
            send(f"watch {path}")
        send(f"number {POPUP}/open 0")
        send(f"number {POPUP}/renaming 0")
        self.popup, self.renaming = None, False
        send(f"list {LIST} clear")
        self.active = []
        for i in range(len(self.data)):
            self._add_item(i)
        self.refresh_active()

    def _add_item(self, i: int):
        send = self.L.send
        send(f"list {LIST} add {ITEM}")
        send(f"watch {LIST}/{i}/press")
        self._show(i)

    def _show(self, i: int):
        scene, send = self.data[i], self.L.send
        a, b = scene.get("colors") or OFF_COLORS
        send(f"color {LIST}/{i}/colorA {a}")
        send(f"color {LIST}/{i}/colorB {b}")
        send(f"string {LIST}/{i}/name {scene.get('name', 'Scene')}")

    def on_number(self, path: str, value: float) -> bool:
        if path == "lights/pagesX":
            self.pages_x = value
            if self.hold_timer and self._moved():
                self._cancel_hold()                  # a swipe: no popup
        elif path == "lights/scenesY":
            self.scenes_y = value
            if self.hold_timer and self._moved():
                self._cancel_hold()                  # the grid scrolled: no popup
        elif path == "lights/scenesAdd":
            if self.L._tapped(path, value):
                self._add()
        elif path == "lights/allOff":
            if self.L._tapped(path, value):
                self._all_off()
        elif path.startswith(LIST + "/") and path.endswith("/press"):
            self._press(int(path.split("/")[2]), value)
        elif path in POPUP_PRESSES:
            self._popup_press(POPUP_PRESSES[path], path, value)
        else:
            return False
        return True

    # ── a scene pressed ─────────────────────────────────────────────────────

    def _press(self, i: int, value: float):
        if i >= len(self.data) or self.popup is not None:
            return
        if value == 1:
            self.held = False
            self.press_x, self.press_y = self.pages_x, self.scenes_y
            self._cancel_hold()
            self.hold_timer = threading.Timer(HOLD, self._hold, (i,))
            self.hold_timer.daemon = True
            self.hold_timer.start()
            return
        pending = self.hold_timer is not None
        self._cancel_hold()
        if value == 0 and pending and not self.held and not self._moved():
            self._tap(i)

    def _moved(self) -> bool:
        """the pages or the grid scrolled during the current press: no tap, no hold"""
        return abs(self.pages_x - self.press_x) > SWIPE or abs(self.scenes_y - self.press_y) > SWIPE

    def _cancel_hold(self):
        if self.hold_timer:
            self.hold_timer.cancel()
            self.hold_timer = None

    def _hold(self, i: int):
        with self.L.lock:
            if self.hold_timer is None or self._moved():
                return
            self.hold_timer = None
            self.held = True
            self._open(i)

    def _tap(self, i: int):
        if self.active[i] if i < len(self.active) else False:
            self._apply(i, off=True)
        else:
            self._apply(i)

    # ── the popup ───────────────────────────────────────────────────────────

    def _open(self, i: int):
        send, scene = self.L.send, self.data[i]
        col, row = i % COLUMNS, i // COLUMNS
        x, y = GRID_X + col * CELL_W, GRID_Y + row * CELL_H + self.scenes_y
        right = x + 150 + CARD_GAP + CARD_W <= 844 - 8       # beside the tile, where there's room
        card_x = x + 150 + CARD_GAP + CARD_W / 2 if right else x - CARD_GAP - CARD_W / 2
        a, b = scene.get("colors") or OFF_COLORS
        send(f"color {POPUP}/tile/colorA {a}")
        send(f"color {POPUP}/tile/colorB {b}")
        send(f"string {POPUP}/tile/name {scene.get('name', 'Scene')}")
        send(f"number {POPUP}/tile/active {1 if self.active[i] else 0}")
        send(f"number {POPUP}/tileX {x}")
        send(f"number {POPUP}/tileY {y}")
        send(f"number {POPUP}/cardX {card_x}")
        send(f"number {POPUP}/cardY {self._card_y(y)}")
        send(f"number {POPUP}/renaming 0")
        for j in range(len(self.data)):            # the others fade; this one hides under
            send(f"number {LIST}/{j}/dimmed {2 if j == i else 1}")   # its lifted copy (names
                                                                      # would overlap while renaming)
        send(f"number {POPUP}/open 1")
        self.popup, self.renaming = i, False

    @staticmethod
    def _card_y(tile_y: float) -> float:
        """the card's centre: level with the tile, but on the page"""
        return max(CARD_H / 2 + 8, min(PAGE_H - CARD_H / 2 - 8, tile_y + 10 + CARD_H / 2))

    def _close(self):
        self._cancel_delete()
        if self.renaming:
            self._keyboard("hide")
        self.renaming = False
        self.L.send(f"number {POPUP}/open 0")
        for path, name in POPUP_PRESSES.items():     # its rows back at rest (a delete closes it
            if path.endswith("/press"):               # under the finger: the release never comes)
                self.L.send(f"number {path} 0")
        for j in range(len(self.data)):
            self.L.send(f"number {LIST}/{j}/dimmed 0")
        self.popup = None

    def _popup_press(self, name: str, path: str, value: float):
        if self.popup is None:
            return
        if name == "delete":
            if value == 1:
                self._cancel_delete()
                self.delete_timer = threading.Timer(DELETE_HOLD, self._delete_held, (self.popup,))
                self.delete_timer.daemon = True
                self.delete_timer.start()
            else:
                self._cancel_delete()                # let go early: nothing happens
        elif name in ("close", "update", "rename", "save") and self.L._tapped(path, value):
            if name == "update":
                self._update(self.popup)
                self._close()
            elif name == "rename":
                self._start_rename()
            elif name == "save":
                self._save_name()
            else:
                self._close()                        # a tap beside the card (renaming: not saved)

    # ── renaming ────────────────────────────────────────────────────────────

    def _start_rename(self):
        i, send = self.popup, self.L.send
        self.renaming = True
        self.edit = self.data[i].get("name", "")
        self._show_edit()
        row = i // COLUMNS
        if row:                                      # the keyboard covers the lower half: the card up
            send(f"number {POPUP}/cardY {GRID_Y + 10 + CARD_H / 2}")
        send(f"number {POPUP}/renaming 1")
        self._keyboard("show-shell")

    def _show_edit(self):
        self.L.send(f"string {POPUP}/renameCard/editName {self.edit}|")
        self.L.send(f"string {POPUP}/tile/name {self.edit}")

    def _save_name(self):
        i, name = self.popup, self.edit.strip()
        if name:
            self.data[i]["name"] = name
            self._show(i)
            self.L._save()
            self.L.log(f"scenes: renamed to {name}")
        self._close()

    def _back_to_actions(self):
        self.renaming = False
        i = self.popup
        self.L.send(f"string {POPUP}/tile/name {self.data[i].get('name', '')}")
        self.L.send(f"number {POPUP}/cardY {self._card_y(GRID_Y + (i // COLUMNS) * CELL_H + self.scenes_y)}")
        self.L.send(f"number {POPUP}/renaming 0")

    def key(self, k: str):
        """a key from the on-screen keyboard (osk show-shell): text:<c>, BackSpace,
        Return, hide (its hide key: back to the actions)"""
        if not self.renaming or self.popup is None:
            return
        if k.startswith("text:"):
            if len(self.edit) < NAME_MAX:
                self.edit += k[5:]
        elif k == "BackSpace":
            self.edit = self.edit[:-1]
        elif k == "Return":
            self._save_name()
            return
        elif k == "hide":
            self._back_to_actions()
            return
        self._show_edit()

    def _keyboard(self, command: str):
        try:
            subprocess.Popen(["osk", command], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            self.L.log(f"scenes: on-screen keyboard unavailable ({e})")

    def _cancel_delete(self):
        if self.delete_timer:
            self.delete_timer.cancel()
            self.delete_timer = None

    def _delete_held(self, i: int):
        with self.L.lock:
            if self.delete_timer is None or self.popup != i:
                return
            self.delete_timer = None
            self._close()
            self.L.send(f"list {LIST} remove {i}")
            name = self.data.pop(i).get("name")
            self.active.pop(i)
            self.L._save()
            self.L.log(f"scenes: {name} deleted")

    # ── scenes and lights ───────────────────────────────────────────────────

    def _capture(self, ms: list[int]) -> dict:
        """the state of lights ms, by their id"""
        out = {}
        for m in ms:
            mk = self.L.markers[m]
            state = {"level": round(mk.get("level", 0.0), 3)}
            for k in ("mode", "hue", "kelvin", "color"):
                if k in mk:
                    state[k] = mk[k]
            out[mk["id"]] = state
        return out

    @staticmethod
    def _colors(lights: dict) -> list[str]:
        """the tile's two colours: the lights that are on, by hue (first and last)"""
        on = [s.get("color") or "#EADFB6" for s in lights.values() if s.get("level", 0) > 0]
        unique = sorted(set(c.upper() for c in on), key=_hue_of)
        if not unique:
            return list(OFF_COLORS)
        if len(unique) == 1:
            return [unique[0], _darker(unique[0])]
        return [unique[0], unique[-1]]

    def _add(self):
        if self.L.edit or not self.L.markers:
            return
        if len(self.data) >= MAX:
            self.L.log(f"scenes: {MAX} scenes, no more")
            return
        ms = sorted(self.L.selected) or list(range(len(self.L.markers)))
        lights = self._capture(ms)
        used = {s.get("name") for s in self.data}
        n = 1
        while f"Scene {n}" in used:
            n += 1
        self.data.append({"name": f"Scene {n}", "lights": lights, "colors": self._colors(lights)})
        self.active.append(False)
        self.L._save()
        self._add_item(len(self.data) - 1)
        self.refresh_active()
        self._fly(self.data[-1]["colors"])
        self.L.log(f"scenes: Scene {n} added ({len(lights)} lights)")

    def _fly(self, colors: list[str]):
        """the new scene, small, out of page 1's + and off towards page 2"""
        send = self.L.send
        send(f"color lights/flyA {colors[0]}")
        send(f"color lights/flyB {colors[1]}")
        if self.flight:                          # one still flying: start over
            self.flight.cancel()
            send("number lights/fly 0")
            threading.Timer(0.05, send, ("number lights/fly 1",)).start()
        else:
            send("number lights/fly 1")
        self.flight = threading.Timer(FLIGHT, self._landed)
        self.flight.daemon = True
        self.flight.start()

    def _landed(self):
        self.flight = None
        self.L.send("number lights/fly 0")

    def _update(self, i: int):
        scene = self.data[i]
        ids = {mk["id"]: m for m, mk in enumerate(self.L.markers)}
        ms = {ids[k] for k in scene["lights"] if k in ids}       # its lights (still there) …
        ms |= {m for m, mk in enumerate(self.L.markers) if mk.get("level", 0) > 0}   # … and all that are on
        scene["lights"] = self._capture(sorted(ms))
        scene["colors"] = self._colors(scene["lights"])
        self._show(i)
        self.L._save()
        self.refresh_active()
        self.L.log(f"scenes: {scene.get('name')} updated")

    def _apply(self, i: int, off: bool = False):
        """scene i onto its lights (off: its lights off)"""
        L, scene = self.L, self.data[i]
        if L.ha_ok is False:
            L.log("lights: Home Assistant not reachable, the scene can't be applied")
            return
        ids = {mk["id"]: m for m, mk in enumerate(L.markers)}
        for key, state in scene["lights"].items():
            m = ids.get(key)
            if m is None or not L._connected(m):
                continue                              # deleted, or no HA light (stays off)
            mk = L.markers[m]
            level = 0.0 if off else state.get("level", 0.0)
            if mk.get("level", 0) > 0 and level == 0:
                mk["last_level"] = mk["level"]
            mk["level"] = level
            values = {"brightness": level}
            if level > 0 and not off:
                for k in ("mode", "hue", "kelvin", "color"):
                    if k in state:
                        mk[k] = state[k]
                if state.get("mode") == "temperature" and "kelvin" in state:
                    values["kelvin"] = state["kelvin"]
                elif state.get("mode") == "color" and state.get("hue") is not None:
                    values["hs"] = (state["hue"], 1.0)
            L._show_state(m)
            L._to_ha([m], final=True, **values)
        if L._control_lights():
            L._show_control()
        L._save()
        L.log(f"scenes: {scene.get('name')} {'off' if off else 'applied'}")

    def _all_off(self):
        L = self.L
        for m, mk in enumerate(L.markers):
            if mk.get("level", 0) > 0:
                mk["last_level"], mk["level"] = mk["level"], 0.0
                L._show_state(m)
                L._to_ha([m], final=True, brightness=0.0)
        L._save()
        L.log("scenes: all lights off")

    @staticmethod
    def _matches(mk: dict, state: dict) -> bool:
        level = state.get("level", 0.0)
        if abs(mk.get("level", 0.0) - level) > LEVEL_SAME:
            return False
        if level == 0:
            return True
        if state.get("mode") == "temperature" and "kelvin" in state:
            return mk.get("mode") == "temperature" and abs(mk.get("kelvin", 0) - state["kelvin"]) <= KELVIN_SAME
        if state.get("mode") == "color" and state.get("hue") is not None:
            h = mk.get("hue")
            return mk.get("mode") == "color" and h is not None and abs((h - state["hue"] + 180) % 360 - 180) <= HUE_SAME
        return True

    def refresh_active(self):
        """a scene is active while all its (still existing) lights show it"""
        ids = {mk.get("id"): mk for mk in self.L.markers if mk.get("entities")}   # (unconnected: always off)
        for i, scene in enumerate(self.data):
            known = [(ids[k], s) for k, s in scene["lights"].items() if k in ids]
            active = bool(known) and all(self._matches(mk, s) for mk, s in known)
            if i >= len(self.active):
                self.active.append(not active)        # (forces the first send)
            if self.active[i] != active:
                self.active[i] = active
                self.L.send(f"number {LIST}/{i}/active {1 if active else 0}")

    def store(self) -> list[dict]:
        return self.data
