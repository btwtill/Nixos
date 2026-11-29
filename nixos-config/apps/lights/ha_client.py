from __future__ import annotations
import json
import urllib.error
import urllib.request


class HAClient:
    def __init__(self, base_url: str, token: str, timeout: float = 3.0):
        self._base = base_url.rstrip("/")
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        self._timeout = timeout

    def get_state(self, entity_id: str) -> dict | None:
        req = urllib.request.Request(
            f"{self._base}/api/states/{entity_id}",
            headers=self._headers,
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                return json.loads(resp.read())
        except (urllib.error.URLError, OSError, json.JSONDecodeError):
            return None

    def call_service(self, domain: str, service: str, data: dict) -> bool:
        req = urllib.request.Request(
            f"{self._base}/api/services/{domain}/{service}",
            data=json.dumps(data).encode(),
            headers=self._headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                return resp.status == 200
        except (urllib.error.URLError, OSError):
            return False

    def render_template(self, template: str) -> str | None:
        """A Jinja template rendered by Home Assistant (None when it can't be reached)."""
        req = urllib.request.Request(
            f"{self._base}/api/template",
            data=json.dumps({"template": template}).encode(),
            headers=self._headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                return resp.read().decode().strip()
        except (urllib.error.URLError, OSError, UnicodeDecodeError):
            return None

    def get_states(self) -> list[dict] | None:
        """Every entity's state in one request (None when HA can't be reached)."""
        req = urllib.request.Request(f"{self._base}/api/states", headers=self._headers)
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                states = json.loads(resp.read())
        except (urllib.error.URLError, OSError, json.JSONDecodeError):
            return None
        return states if isinstance(states, list) else None

    def get_all_lights(self) -> tuple[list[dict], str]:
        """Fetch all light.* entities, sorted by friendly name.

        Returns (lights, error_msg). error_msg is empty on success.
        """
        req = urllib.request.Request(
            f"{self._base}/api/states",
            headers=self._headers,
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                raw = resp.read()
                states = json.loads(raw)
        except urllib.error.HTTPError as exc:
            return [], f"HTTP {exc.code} {exc.reason}"
        except urllib.error.URLError as exc:
            return [], f"URLError: {exc.reason}"
        except OSError as exc:
            return [], f"OSError: {exc}"
        except json.JSONDecodeError as exc:
            return [], f"JSONDecodeError: {exc}"
        if not isinstance(states, list):
            return [], f"unexpected response type: {type(states).__name__}"
        result = []
        for s in states:
            eid = s.get("entity_id", "")
            if eid.startswith("light."):
                fname = s.get("attributes", {}).get("friendly_name", eid)
                result.append({"entity_id": eid, "friendly_name": fname})
        result.sort(key=lambda x: x["friendly_name"].lower())
        return result, ""

    def get_light_full_state(self, entity_id: str) -> dict | None:
        """Returns {"intensity": 0-1, "hue": 0-360, "saturation": 0-1} or None on error.

        hue/saturation are None when HA doesn't report hs_color (e.g. white-only lights).
        """
        state = self.get_state(entity_id)
        if state is None:
            return None
        attrs = state.get("attributes", {})
        if state.get("state") == "off":
            intensity = 0.0
        else:
            brightness = attrs.get("brightness")
            intensity = max(0.0, min(1.0, brightness / 255.0)) if brightness is not None else 1.0
        hs = attrs.get("hs_color")
        if hs and len(hs) >= 2:
            hue        = float(hs[0]) % 360.0
            saturation = max(0.0, min(1.0, float(hs[1]) / 100.0))
        else:
            hue = saturation = None
        return {"intensity": intensity, "hue": hue, "saturation": saturation}

    def get_light_brightness_pct(self, entity_id: str) -> float | None:
        state = self.get_state(entity_id)
        if state is None:
            return None
        if state.get("state") != "on":
            return 0.0
        brightness = state.get("attributes", {}).get("brightness")
        if brightness is None:
            return 1.0
        return max(0.0, min(1.0, brightness / 255.0))

    def set_light_brightness(self, entity_id: str, pct: int) -> bool:
        pct = max(0, min(100, int(pct)))
        if pct == 0:
            return self.call_service("light", "turn_off", {"entity_id": entity_id})
        return self.call_service(
            "light", "turn_on",
            {"entity_id": entity_id, "brightness_pct": pct},
        )

    def set_light_color(self, entity_id: str, hue: float, saturation: float) -> bool:
        """hue: 0–360, saturation: 0–1."""
        return self.call_service(
            "light", "turn_on",
            {"entity_id": entity_id, "hs_color": [round(hue, 1), round(saturation * 100, 1)]},
        )


class LightSender:
    """Sends light changes to Home Assistant so the lights fade smoothly.

    What made changes jump before, and what this does instead:
      - no `transition` was sent, so each light used its integration's default
        (often: none). Every call here carries one.
      - brightness and colour went out as two separate calls whose fades cut
        each other off. Here they go out together, in one call.
      - a drag sent nothing until the finger paused (debounce), then one big
        step. Here a drag sends the latest value every `interval` seconds,
        with a fade as long as that interval, so the steps blend into one move.
      - every value went out on its own thread, so an older value could arrive
        after a newer one and the light jumped back. Here one thread sends
        everything in order, and only the latest value per light.

    Lights whose integration can't fade (no TRANSITION feature in Home
    Assistant, e.g. many Govee/Tuya bulbs) would show each step of a drag as a
    jump. They only get the value the finger let go at (and scenes), in one go.
    The same goes for the lights listed as `final_only` (see __init__).

    Slow lights (a cloud integration, a busy radio) can't finish a 0.4 s fade
    before the next step arrives: every step restarts the fade and the light
    falls behind. So each light is paced by how long Home Assistant takes to
    confirm its commands: steps no closer than ~3x that, each fading as long.
    """

    FINAL_FADE = 0.8    # s: fade for a finished change (drag released, scene applied)

    MAX_STEP = 1.2      # s: drag steps at least this often, however slow the light seems

    def __init__(self, ha: HAClient, interval: float = 0.3, final_only=(), log=None, on_result=None):
        """final_only: lights that get no steps during a drag at all (they fade
        but can't follow: e.g. a bulb that queues commands internally).
        on_result(entity_id, ok): called after each command (on the sender thread)."""
        import threading
        self._ha, self._interval = ha, interval
        self._final_only = set(final_only)
        self._log = log or (lambda msg: print(f"[lights] {msg}", flush=True))
        self._on_result = on_result
        self._latency: dict[str, float] = {}    # entity → seconds HA takes to confirm a command (smoothed)
        self._wake = threading.Condition()
        self._pending: dict[str, dict] = {}     # entity → {"brightness": 0-1, "hs": (h, s), "final": bool}
        self._last: dict[str, float] = {}       # entity → when it was last sent
        self._fades: dict[str, bool] = {}       # entity → can it fade (asked once)
        self._matter: dict[str, bool] = {}      # entity → is it a Matter light (asked once)
        self._threads: set[str] = set()         # lights with a sender thread

    TRANSITION = 32     # Home Assistant LightEntityFeature.TRANSITION

    def is_matter(self, entity_id: str) -> bool:
        """Whether the light is connected through Home Assistant's Matter
        integration (asked once, on the sender thread). Matter lights (seen with
        a Govee H6076) report a colour sent with a transition as done but don't
        show it; the same colour without one (HA's own colour picker, and this
        app before "add light fading") works. So they get no transition at all."""
        if entity_id not in self._matter:
            answer = self._ha.render_template(f"{{{{ '{entity_id}' in integration_entities('matter') }}}}")
            if answer is None:
                return False                    # unknown for now (HA unreachable): ask again next time
            self._matter[entity_id] = answer.lower() == "true"
            if self._matter[entity_id]:
                self._log(f"{entity_id}: Matter light, commands go out without transition")
        return self._matter[entity_id]

    def can_fade(self, entity_id: str) -> bool:
        """Whether the light's integration supports `transition` (asked once, on the sender thread)."""
        if entity_id not in self._fades:
            state = self._ha.get_state(entity_id)
            if state is None:
                return True                     # unknown for now (HA unreachable): ask again next time
            features = state.get("attributes", {}).get("supported_features", 0) or 0
            self._fades[entity_id] = bool(int(features) & self.TRANSITION)
            self._log(f"{entity_id}: {'fades' if self._fades[entity_id] else 'cannot fade, sends the final value only'}")
        return self._fades[entity_id]

    def _live(self, entity_id: str) -> bool:
        """Whether the light gets steps while a drag is still going on."""
        return entity_id not in self._final_only and self._fades.get(entity_id, True)

    def step_interval(self, entity_id: str) -> float:
        """Seconds between two steps of a drag for this light (also: how long each fades)."""
        return min(self.MAX_STEP, max(self._interval, 3 * self._latency.get(entity_id, 0)))

    def update(self, entity_id: str, brightness: float | None = None,
               hs: tuple[float, float] | None = None, final: bool = False,
               kelvin: float | None = None):
        """Queue a change; values not given stay as they are on the light.
        hs (hue 0-360, saturation 0-1) and kelvin (colour temperature) replace
        each other: the light is either coloured or white."""
        with self._wake:
            p = self._pending.setdefault(entity_id, {"final": False})
            if brightness is not None:
                p["brightness"] = brightness
            if hs is not None:
                p["hs"] = hs
                p.pop("kelvin", None)
            if kelvin is not None:
                p["kelvin"] = kelvin
                p.pop("hs", None)
            p["final"] = p["final"] or final
            if entity_id not in self._threads:
                import threading
                self._threads.add(entity_id)
                threading.Thread(target=self._run_light, args=(entity_id,), daemon=True).start()
            self._wake.notify_all()

    def _run_light(self, entity_id: str):
        """One thread per light: its commands go out in order, and a slow light
        never holds up a fast one."""
        import time
        while True:
            with self._wake:
                while True:
                    p = self._pending.get(entity_id)
                    now = time.monotonic()
                    wait = self.step_interval(entity_id) - (now - self._last.get(entity_id, 0))
                    # due: a final value (the drag is over) right away; a step once
                    # the light's interval has passed, and only for lights that get steps
                    if p and (p["final"] or (wait <= 0 and self._live(entity_id))):
                        break
                    self._wake.wait(max(wait, 0.01) if p and self._live(entity_id) else None)
                p = self._pending.pop(entity_id)
            if not p["final"] and (not self.can_fade(entity_id) or entity_id in self._final_only):
                with self._wake:                    # found out just now: hold it for the final value
                    held = self._pending.setdefault(entity_id, {"final": False})
                    for key, value in p.items():
                        held.setdefault(key, value)
                continue
            started = self._last[entity_id] = time.monotonic()
            try:
                ok = self._send(entity_id, p)
            except Exception as e:              # never let one error end this light's thread for good
                self._log(f"{entity_id}: sending failed ({e!r})")
                ok = False
            if self._on_result:
                try:
                    self._on_result(entity_id, ok)
                except Exception as e:
                    self._log(f"{entity_id}: on_result failed ({e!r})")
            if not ok:
                continue                        # a failed call says nothing about the light's speed
            took = time.monotonic() - started
            before = self._latency.get(entity_id)
            self._latency[entity_id] = took if before is None else 0.7 * before + 0.3 * took
            if before is None or abs(self.step_interval(entity_id) - min(self.MAX_STEP, max(self._interval, 3 * before))) > 0.2:
                self._log(f"{entity_id}: confirms in {took * 1000:.0f} ms, drag steps every {self.step_interval(entity_id):.1f} s")

    def _send(self, entity_id: str, p: dict) -> bool:
        # a step fades for as long as the light has until the next one (a bit longer, so they overlap)
        fade = round(max(self.FINAL_FADE, self.step_interval(entity_id)) if p["final"] else 1.3 * self.step_interval(entity_id), 2)
        if not self._fades.get(entity_id, True):
            fade = None                             # the integration would ignore it anyway
        elif self.is_matter(entity_id):
            fade = None                             # (see is_matter: as the first, working version: no transition)
        brightness = p.get("brightness")
        if brightness is not None and round(brightness * 100) <= 0:
            data = {"entity_id": entity_id}
            if fade is not None:
                data["transition"] = fade
            if not self._call(entity_id, "turn_off", data, p["final"]):
                self._log(f"{entity_id}: Home Assistant refused or unreachable: turn_off {data}")
                return False
            return True
        data: dict = {"entity_id": entity_id}
        if fade is not None:
            data["transition"] = fade
        if brightness is not None:
            data["brightness_pct"] = round(brightness * 100)
        if "hs" in p:
            hue, sat = p["hs"]
            data["hs_color"] = [round(hue % 360, 1), round(sat * 100, 1)]
        if "kelvin" in p:
            data["color_temp_kelvin"] = round(p["kelvin"])
        if not self._call(entity_id, "turn_on", data, p["final"]):
            self._log(f"{entity_id}: Home Assistant refused or unreachable: turn_on {data}")
            return False
        return True

    def _call(self, entity_id: str, service: str, data: dict, final: bool) -> bool:
        """One command to Home Assistant, logged (what went out, how long HA took)."""
        import time
        started = time.monotonic()
        ok = self._ha.call_service("light", service, data)
        sent = {k: v for k, v in data.items() if k != "entity_id"}
        self._log(f"{entity_id}: {service} {sent} {'final' if final else 'step'} "
                  f"-> {'ok' if ok else 'FAILED'} in {(time.monotonic() - started) * 1000:.0f} ms")
        return ok
