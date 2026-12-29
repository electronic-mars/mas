"""Entry point: tray, window and core."""
import ctypes
import gc
import os
import queue
import sys
import threading
import time

import logging

from . import __version__, log
from .bridge import PROTOCOL, Bridge
from .core import demo, devices, mixer, startup
from .core.config import Config
from .core.dongle import KNOWN as KNOWN_DONGLES
from .core.dongle import Dongle
from .dock import Dock
from .core.hotkey import Hotkeys
from .core.meter import Meter
from .core.players import Players
from .core import glass, language, runtime, screen, strings, update
from .overlay import Overlay
from .core.switcher import Switcher
from .paths import is_frozen, log_path, ui_dir
from .tray import Tray
from .updater import Updater
from .wizard import Wizard

_log = log.get("app")

# Local, not Global. A standard user is not allowed to create a Global mutex:
# CreateMutexW then fails with "access denied" rather than "already exists", the
# check below reads that as "nobody here", and a second copy starts as if the
# first did not exist — silently, on exactly the machines a per-user installer
# targets. Per session is also what we want: one tray icon per signed-in person.
MUTEX_NAME = "Local\\MasterAudioSwitcherSingleInstance"
ERROR_ALREADY_EXISTS = 183
FULL_SIZE = (440, 772)      # full window view in logical points, before fitting
# The window is created under this name, and goes back to it whenever there is
# no track to show. It is also what the window is first found by — see own_hwnd.
WINDOW_TITLE = "Master Audio Switcher"


def already_running() -> bool:
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW(None, False, MUTEX_NAME)
    return kernel32.GetLastError() == ERROR_ALREADY_EXISTS


class Api:
    """Methods available to the interface through the bridge."""

    def __init__(self, app: "App"):
        self.app = app
        self.selfcheck_seen = False

    def selfcheck(self, **kw):
        self.selfcheck_seen = True
        _log.info("SELFCHECK: the interface reached the bridge")
        return {"python": sys.version.split()[0], "frozen": is_frozen(), "log": str(log_path())}

    def get_state(self):
        return self.app.state()

    def switch_next(self):
        self.app.cycle()
        return self.app.state()

    def switch_to(self, device_id: str):
        if device_id.startswith(devices.OUTPUT_PREFIX):
            # Only an output decides who holds the sound: choosing a microphone
            # by hand says nothing about where the person wants to listen.
            self.app.note_manual_switch(device_id)
            self.app._go(device_id)          # same path as the tray: the mic follows
        else:
            # Picked by hand: it stays. The following is switched off, and the
            # switch in the list shows it. A microphone that belongs to no
            # headset is also remembered as the base one, for when the
            # following is on again.
            if device_id not in devices.tied_microphones():
                self.app.set_base_mic(device_id)
            if self.app.cfg.get("switch_microphone"):
                self.app.cfg.set("switch_microphone", False)
                _log.info("the microphone was picked by hand — it no longer follows the output")
            self.app.go_microphone(device_id)
        return self.app.state()

    def toggle_cycle(self, device_id: str, enabled: bool):
        self.app.switcher.toggle_in_cycle(device_id, enabled)
        return self.app.state()

    def reorder(self, device_ids: list):
        self.app.switcher.reorder(device_ids)
        return self.app.state()

    def set_icon(self, device_id: str, glyph: str):
        icons = dict(self.app.cfg.get("icons"))
        icons[device_id] = glyph
        self.app.cfg.set("icons", icons)
        self.app.refresh_tray()
        return self.app.state()

    def set_setting(self, key: str, value):
        if key == "autostart" and not startup.set_enabled(bool(value)):
            return self.app.state()  # registry refused — don't lie about it
        self.app.cfg.set(key, value)
        if key == "language":
            strings.use(value)
            self.app.refresh_tray()
        elif key == "hotkey":
            self.app.hotkeys.bind("switch", value)
        elif key == "hotkey_play":
            self.app.hotkeys.bind("play", value)
        elif key == "priority_player":
            self.app.players.set_priority(value)
        elif key == "watch_dongle":
            self.app.sync_dongles()
        elif key == "switch_microphone" and value:
            # Switched back on: the microphone goes where the output is now.
            out = devices.default_id(is_output=True, max_age=0.0)
            if out:
                self.app._follow_microphone(out)
        elif key == "tray_with_dock":
            self.app.dock.apply()
        return self.app.state()

    def follow(self, device_id: str, enabled: bool):
        """Tick or untick a device the sound follows by itself."""
        self.app.follow(device_id, enabled)
        return self.app.state()

    # --- updating ------------------------------------------------------
    def dock_hello(self, showing: bool = False):
        """The dock saying it is there, and asking what to draw.

        Also the heartbeat, and since protocol 2 a promise: `showing` is the
        dock saying our widget is on the screen right now. Without it the tray
        icon comes back. Being alive is not enough — a dock that ran for an hour
        without drawing us had the icon all that time, and the person had no way
        in to the program at all.
        """
        app = self.app
        app.dock.seen(bool(showing))
        snap = app.meter.snapshot()
        return {"protocol": PROTOCOL, "version": __version__,
                "hosting": bool(app.cfg.get("dock_hosts_us")),
                "master": {"volume": snap["volume"], "muted": snap["muted"]},
                "state": app.state()}

    def dock_take_over(self, hosting: bool):
        """The dock offering to draw us instead of the tray, or handing it back."""
        app = self.app
        app.dock.seen(bool(hosting))
        app.cfg.set("dock_hosts_us", bool(hosting))
        _log.info("the dock %s drawing us", "takes over" if hosting else "hands back")
        app.dock.apply()
        return {"hosting": bool(hosting)}

    def bring_forward(self):
        """Another launch of the program, asking this one to show itself."""
        self.app.show("devices")
        return True

    def update_action(self, action: str):
        """One entry point: check, install, poll, forget."""
        up = self.app.updater
        if action == "check":
            return up.check()
        if action == "install":
            return up.install()
        if action == "forget":
            return up.forget()
        raise ValueError(f"no such action: {action}")

    # --- teaching an unknown dongle ------------------------------------
    def dongle_wizard(self, action: str, step: str = "", usb: str = ""):
        """One entry point for the wizard: start, step, poll, finish, cancel."""
        app = self.app
        if action == "start":
            vid, pid = usb.split(":")
            return app.wizard.start((int(vid, 16), int(pid, 16)))
        if action == "step":
            return app.wizard.step(step)
        if action == "poll":
            return app.wizard.state()
        if action == "finish":
            return app.wizard.finish()
        if action == "cancel":
            app.wizard.stop()
            app.sync_dongles()
            return {"running": False}
        raise ValueError(f"no such action: {action}")

    # --- mixer and volume --------------------------------------------
    def get_mixer(self):
        snap = self.app.meter.snapshot()
        return {
            "master": {"volume": snap["volume"], "muted": snap["muted"]},
            "device": snap["device"],
            "sessions": [vars(s) for s in mixer.list_sessions()],
        }

    def get_mixer_levels(self):
        """Levels only, for the mixer's frequent poll: the master from the meter
        snapshot, the applications from the meter thread. No COM here."""
        return {"master": self.app.meter.snapshot()["peak"],
                "apps": self.app.meter.levels()}

    def set_input_mute(self, muted: bool):
        self.app.meter.set_input_mute(muted)
        return True

    def set_base_mic(self, device_id: str):
        """The base microphone chosen in the list. If the sound is not on a
        headset with a microphone of its own right now, it takes over at once."""
        app = self.app
        app.set_base_mic(device_id)
        cur = devices.default_id(is_output=True, max_age=0.0)
        if cur and devices.microphone_of(cur) is None:
            app.go_microphone(device_id)
        return app.state()

    def set_master(self, value: float):
        self.app.meter.set_volume(value)
        return True

    def set_master_mute(self, muted: bool):
        self.app.meter.set_mute(muted)
        return True

    def set_app_volume(self, key: str, value: float):
        return mixer.set_volume(key, value)

    def set_app_mute(self, key: str, muted: bool):
        return mixer.set_mute(key, muted)

    def get_meter(self):
        """A ready snapshot from the meter thread plus signals for the interface.
        COM is not touched here at all."""
        return {**self.app.meter.snapshot(), **self.app.take_ui_signal()}

    # --- other ---------------------------------------------------------
    def complete_onboarding(self):
        self.app.cfg.set("onboarded", True)
        return True

    def open_url(self, url: str):
        import webbrowser
        if not url.startswith(("http://", "https://")):
            raise ValueError("link is not allowed")
        webbrowser.open(url)
        return True

    def open_startup_settings(self):
        """Windows' own startup list. In a package that is where autostart
        actually lives — our registry entry would be written into the package's
        private copy of the registry and start nothing."""
        import subprocess
        subprocess.Popen(["explorer", "ms-settings:startupapps"])
        return True

    def open_data_folder(self):
        """Show the log folder — nobody types a %LOCALAPPDATA% path by hand."""
        from .paths import data_dir
        import subprocess
        subprocess.Popen(["explorer", str(data_dir())])
        return True

    def media(self, action: str):
        """Pause and track skipping go to the chosen player, not to the one the
        system guessed. The selection rule is described in core/players.py."""
        self.app.players.command(action)
        return True

    def now_playing(self):
        """Who we control and what is playing. The snapshot is updated by the
        players thread."""
        self.app.players.refresh()
        return self.app.players.snapshot()

    def set_mini(self, on: bool, height: int | None = None):
        return self.app.set_mini(on, height)

    def paint_window(self, glass: bool, dark: bool):
        """The skin and the theme the page is drawn in, for what is behind the page.
        True when Windows' glass is there."""
        return self.app.paint_window(glass, dark)

    def hide_window(self):
        self.app.hide()
        return True

    def focus_lost(self):
        self.app.focus_lost()
        return True

    def quit(self):
        self.app.quit()
        return True


def usb_text(ids: tuple[int, int]) -> str:
    return f"{ids[0]:04X}:{ids[1]:04X}"


def receiver_of(dev: devices.Device) -> tuple[int, int] | None:
    """The USB receiver a device sits on. By its address, and for a model we know
    by the name as well: which field the address is in depends on the driver."""
    return dev.usb or next((ids for ids, rule in KNOWN_DONGLES.items()
                            if rule["name"] in dev.name), None)


class Watched:
    """A dongle being listened to, and what it has said about its headset."""

    def __init__(self, device: str, rule: dict):
        self.device, self.rule = device, rule
        self.listener: Dongle | None = None
        self.on: bool | None = None      # None: not a word yet
        # Everything the headset plays through: it can have one output for the
        # game and one for the chat, and they go silent together.
        self.outputs = {device}


class App:
    def __init__(self):
        self.cfg = Config()
        self.switcher = Switcher(self.cfg)
        self.meter = Meter(on_devices_changed=self._devices_changed,
                           on_default_changed=self._default_changed,
                           on_mute_changed=self._mute_changed)
        if not self.cfg.get("language"):
            self.cfg.set("language", language.pick())
        # The tray and the notifications speak the same language as the window.
        strings.use(self.cfg.get("language"))
        self.players = Players(on_track=self.refresh_title, on_dead=self._player_dead,
                               on_new_app=self.push_state)
        self.players.set_priority(self.cfg.get("priority_player"))
        self.hotkeys = Hotkeys(
            {"switch": self.cycle, "play": lambda: self.players.command("play")},
            {"switch": self.cfg.get("hotkey"), "play": self.cfg.get("hotkey_play")})
        self.api = Api(self)
        self.bridge = Bridge(self.api)
        self.window = None      # webview.Window, but the module loads later — see run()
        self.tray: Tray | None = None
        self.overlay = Overlay(hover_card=self._hover_card)
        self._quitting = False
        # Version of the engine the window is drawn with, None when it is not
        # installed. Then there is no window at all, and the program lives in
        # the tray alone — where its main job is done anyway.
        self._engine: str | None = None
        self._engine_asking = False
        self._stopped = threading.Event()
        # The tray is made in run(); the dock asks for it when it needs it.
        self.dock = Dock(self.cfg, lambda: self.tray, self.push_state, self._stopped)
        self.launched_by_startup = startup.STARTUP_FLAG in sys.argv[1:]
        self._ui_lock = threading.Lock()
        self._pending_tab: str | None = None
        self._state_rev = 0
        # Mini view is session state, not a setting: it is not written to config.
        self._mini = False
        self._mini_height = 250
        self._on_glass = False      # whether the window was put on Windows' glass
        # The full height the window is allowed on this screen. The real value
        # is measured in run(), once the window module has set DPI awareness.
        self._full_height = FULL_SIZE[1]
        # Whether the window is visible. A hidden window keeps drawing: the page
        # does not know about it (document.hidden stays false for a hidden
        # window), so the knowledge comes from Python on the next poll.
        self._visible = False
        # Snapshot of the "known outputs" list: dropped on a device-set event,
        # not on a timer.
        self._known_cache: list[dict] | None = None
        self._known_pinned: list[str] = []
        # Automatic switching. The outputs the sound has been on, the latest
        # last: that is the way back when the headphones go off. And the followed
        # device that has the sound now, if one has: when any other goes off, or
        # the person has moved the sound away by hand, we do not interfere.
        self._trail: list[str] = []
        self._trail_lock = threading.Lock()     # a click and the job thread
        self._held: str | None = None
        # The base microphone is the one a person uses without a headset.
        self._mic_base: str | None = self.cfg.get("mic_base") or None
        self._blur_watch = False     # a wait to hide the window is running
        self._wheel_rest = 0         # part of a wheel notch not yet turned into volume
        # The USB dongles being listened to, by vendor and product.
        self._dongles: dict[tuple[int, int], Watched] = {}
        self._dongle_lock = threading.Lock()
        self.wizard = Wizard(self.cfg, self.sync_dongles, self.headset_name, self.push_state)
        # What the window is called right now, and its handle. The title follows
        # the track, so the handle has to be remembered rather than looked up by
        # a name that no longer stands still.
        self._title = WINDOW_TITLE
        self._hwnd: int | None = None
        self.updater = Updater(self.push_state, self.quit)
        self._jobs: queue.SimpleQueue = queue.SimpleQueue()

    def own_hwnd(self) -> int | None:
        """Our window, found once and kept."""
        if self._hwnd is None:
            self._hwnd = screen.own_window(WINDOW_TITLE)
        return self._hwnd

    def headset_name(self, ids: tuple[int, int]) -> str:
        """The followed device that sits on this USB receiver."""
        followed = self.cfg.get("auto_devices")
        return next((d.name for d in devices.list_devices(only_active=False)
                     if d.id in followed and receiver_of(d) == ids), "")

    # --- state for the interface ---------------------------------------
    def state(self) -> dict:
        cur_out = devices.default_id(is_output=True)
        cur_in = devices.default_id(is_output=False)
        icons = self.cfg.get("icons")
        cycle = self.cfg.get("cycle")
        devs = devices.list_devices(only_active=True)

        def pack(d: devices.Device) -> dict:
            title, what = devices.split_name(d.name)
            return {
                "id": d.id, "name": d.name, "kind": d.kind,
                "title": title, "purpose": strings.purpose(what),
                "icon": icons.get(d.id) or devices.guess_icon(d.name, d.is_output),
                "in_cycle": d.id in cycle,
                "is_default": d.id == (cur_out if d.is_output else cur_in),
            }

        outputs = [pack(d) for d in devs if d.is_output]
        outputs.sort(key=lambda x: cycle.index(x["id"]) if x["id"] in cycle else len(cycle))
        settings = self.cfg.all()
        # One source for the version number: the package. It used to be written
        # out again as a literal in the page, and would have drifted from the
        # build on the very first release.
        settings["version"] = __version__
        settings["autostart"] = startup.is_enabled()  # source of truth is the registry
        settings["hotkey_ok"] = self.hotkeys.ok["switch"]
        settings["hotkey_play_ok"] = self.hotkeys.ok["play"]
        settings["players"] = self.players.known_apps()
        # Installed from the Store, updating is the Store's job: the button
        # would be against its rules and would duplicate work already done.
        settings["from_store"] = update.from_store()
        # The tray switch is only worth offering while there is a dock that
        # actually shows us; otherwise the tray icon is the only one there is.
        settings["dock_showing"] = self.dock.showing()
        # The update button's whole state travels with everything else, so the
        # page needs no poller of its own: the counter it already watches is
        # bumped on every step, including each slice of the download.
        settings["update"] = self.updater.state()
        known = []
        for d in self.known_outputs_cached(settings["auto_devices"]):
            rule = self.dongle_rule(d["ids"]) if d["ids"] else None
            known.append({**d, "followed": d["id"] in settings["auto_devices"],
                          "usb": usb_text(d["ids"]) if d["ids"] else "",
                          "headset": rule["name"] if rule else ""})
        return {
            "outputs": outputs,
            "inputs": [pack(d) for d in devs if not d.is_output],
            "known_outputs": known,
            "settings": settings,
        }

    def known_outputs_cached(self, pinned: list[str]) -> list[dict]:
        """The same list, but computed once.

        Enumerating every endpoint, including the disabled ones, costs half a
        second, and the window asks for the state on every refresh. The set of
        devices changes rarely, and the watcher tells us when it does — the
        snapshot is dropped on that, not on a timer.
        """
        if self._known_cache is None or self._known_pinned != pinned:
            self._known_cache = self.known_outputs(pinned)
            self._known_pinned = pinned
        return self._known_cache

    def forget_known(self) -> None:
        self._known_cache = None

    @staticmethod
    def known_outputs(pinned: list[str] = ()) -> list[dict]:
        """The list for choosing the devices the sound follows.

        You have to choose them exactly when the headphones are off, so the
        endpoints that are absent right now are needed too. But Windows piles up
        their duplicates over the years: four separate "Digital Audio (HDMI)"
        entries add up. Identical names mean one and the same jack, so we keep
        one record per name, preferring a live one, and drop unnamed endpoints
        entirely.
        """
        outputs = [d for d in devices.list_devices(only_active=False)
                   # "Device" is the fallback name devices.py gives an endpoint that
                   # reports none of its own — it is data, and must match that literal.
                   if d.is_output and d.name not in ("", "Device")]
        # Those already chosen stay in the list, otherwise the setting would look
        # reset even though it is in force.
        chosen = [d for d in outputs if d.id in pinned]
        best = {d.name: d for d in sorted(outputs, key=lambda d: d.active)}
        for d in chosen:
            best.pop(d.name, None)
        ordered = sorted([*chosen, *best.values()], key=lambda d: (not d.active, d.name.lower()))
        return [{"id": d.id, "name": d.name, "active": d.active,
                 "own_speakers": d.own_speakers, "ids": receiver_of(d),
                 "screen": devices.guess_icon(d.name, True) in Switcher.SCREENS}
                for d in ordered]

    def current_device(self) -> devices.Device | None:
        cur = devices.default_id(is_output=True)
        return next((d for d in devices.list_devices() if d.id == cur), None) if cur else None

    # --- actions --------------------------------------------------------
    def cycle(self) -> None:
        """The icon changes BEFORE the sound is switched.

        Changing the device in Windows takes about 90 ms, and if the icon is
        drawn after that, the person sees the response with a delay and decides
        the click did not work. Show the result first, do the work second.
        """
        target = self.switcher.next_id()
        if target is None:
            if self.tray:
                self.tray.notify(strings.t("msg_none_marked"))
            return
        self.note_manual_switch(target)
        self._go(target)

    def _go(self, device_id: str) -> None:
        """The common switching path: icon first, sound second.

        The icon changes before the switch for the sake of responsiveness —
        changing the device in Windows takes about 90 ms. But if the system
        refuses, what was shown has to be taken back: a utility with a single
        job has no right to lie about whether it did that job.
        """
        dev = self.switcher.device_by_id(device_id)
        self.show_device(dev)
        try:
            done = self.switcher.switch_to(device_id)
        except Exception:
            # The device managed to disappear between drawing the list and the
            # click: Windows answers "element not found". That is no reason to
            # crash, but staying silent is not an option either — the icon
            # already shows the wrong thing.
            _log.warning("the switch failed with an error", exc_info=True)
            done = None
        if done is None:
            _log.warning("the switch did not happen, reverting the icon")
            self.show_device(self.current_device())
            if self.tray:
                self.tray.notify(strings.t("msg_switch_failed"))
            self.push_state()
            return
        self.meter.wake()   # the sound off or on goes with it, at once
        self._follow_microphone(device_id)
        self.meter.wake()   # and so does the microphone switched off
        self.announce(dev, tray_done=True)

    def go_microphone(self, device_id: str) -> None:
        """A microphone picked by hand in the list.

        Outputs get the whole ceremony in _go, including taking the tray icon
        back when the system refuses. A microphone has no tray icon, so the
        refusal used to pass in complete silence: announce(None) returns at once
        and the row in the list kept showing the old choice with no explanation.
        The switch is verified the same way — it just has to be said out loud.
        """
        try:
            dev = self.switcher.switch_to(device_id)
        except Exception:
            _log.warning("the microphone switch failed with an error", exc_info=True)
            dev = None
        if dev is None:
            _log.warning("the microphone did not switch")
            if self.tray:
                self.tray.notify(strings.t("msg_mic_failed"))
            self.push_state()
            return
        self.meter.wake()   # a microphone switched off stays off, at once
        self.announce(dev)

    def _follow_microphone(self, output_id: str) -> None:
        """The microphone goes with the headphones: the headset's own while
        they play, the base one — the one that belongs to no headset — otherwise.

        Asking "which microphone was it a minute ago" is not allowed: Windows
        sometimes moves the microphone to the headset before we do, and then the
        previous one turns out to be that very microphone. So the base
        microphone is determined by meaning.

        Every branch is written down, "nothing to do" included: the log once
        fell silent for half an hour of switching, and there was no telling
        whether the microphone had been left alone on purpose or not at all.
        """
        if not self.cfg.get("switch_microphone"):
            _log.info("the microphone stays where it is: picked by hand")
            return
        try:
            # On the way to a headset as well: that is the last moment the
            # microphone chosen without one can be seen.
            cur = devices.default_id(is_output=False, max_age=0.0)
            if cur and cur not in devices.tied_microphones():
                self.set_base_mic(cur)   # belongs to no headset — so it is the base
            mic = devices.microphone_of(output_id)
            if mic is not None:
                self._put_microphone(mic.id, "the headset's own")
                return
            base = self._mic_base
            if not (base and any(d.id == base for d in devices.list_devices(only_active=True))):
                near = devices.same_card_microphone(output_id)
                base = near.id if near else devices.standalone_microphone()
            if base:
                self._put_microphone(base, "the base one")
            else:
                _log.info("no base microphone known — leaving the microphone alone")
        except Exception:
            _log.exception("could not switch the microphone")

    def _put_microphone(self, mic_id: str, what: str) -> None:
        """Make this the microphone for everything. Both defaults are checked —
        the ordinary one and the one for calls — and the move takes all the
        roles: the person had the calls on a headset with no microphone in it
        while the ordinary default alone looked right."""
        cur = devices.default_id(is_output=False, max_age=0.0)
        calls = devices.calls_default_id()
        if cur == mic_id and calls == mic_id:
            _log.info("the microphone is already %s", what)
            return
        name = next((d.name for d in devices.list_devices(only_active=False) if d.id == mic_id), mic_id)
        if devices.set_default(mic_id, include_communications=True):
            _log.info("the microphone moved to %s — %s%s", name, what,
                      " (the calls were on another one)" if cur == mic_id else "")
        else:
            _log.warning("the microphone did not move to %s", name)

    def set_base_mic(self, device_id: str) -> None:
        """Remembered across restarts: it used to live in memory only, and after
        every start the program guessed again."""
        self._mic_base = device_id
        if self.cfg.get("mic_base") != device_id:
            self.cfg.set("mic_base", device_id)

    # --- automatic switching ---------------------------------------------
    #
    # One rule for any number of headphones: the ones switched on last have the
    # sound; when they go off, it returns to the device it was on before them, or
    # to the one before that if it is no longer there. Ones going off that do not
    # have the sound change nothing.
    def _sound_on(self, device_id: str | None) -> None:
        """Note where the sound is."""
        if not device_id:
            return
        with self._trail_lock:
            self._trail = [i for i in self._trail if i != device_id] + [device_id]
        self._held = device_id if device_id in self.cfg.get("auto_devices") else None

    def note_manual_switch(self, target: str) -> None:
        """The person switched by hand, to `target`.

        Away from the headphones: we no longer "hold" them, and there is no
        need to butt in with our fallback when they vanish. But onto them, the
        person has said exactly what the program does by itself — listen here
        while they are on — and the sound must come back when they go off. It
        used to be dropped either way: switched away and back by hand, the
        headphones were switched off and the sound stayed on them, silent.
        """
        self._sound_on(devices.default_id(is_output=True, max_age=0.0))
        self._sound_on(target)

    def follow(self, device_id: str, enabled: bool) -> None:
        """Tick or untick a device. A headset with two outputs, one for the game
        and one for the chat, is on or off as a whole, and the sound can go to one
        of them only: ticking the second takes the first one's place."""
        ids = {d.id: receiver_of(d) for d in devices.list_devices(only_active=False)}
        mine = ids.get(device_id)
        chosen = [i for i in self.cfg.get("auto_devices")
                  if i != device_id and not (enabled and mine and ids.get(i) == mine)]
        self.cfg.set("auto_devices", chosen + [device_id] if enabled else chosen)
        self.forget_known()
        self.sync_auto_devices()

    def _replace_own_speakers(self) -> None:
        """An older version let the computer's own speakers be chosen, and with
        them nothing ever switched: they are always there. If a headset the
        program knows has been plugged into this machine, it is what was meant."""
        outputs = [d for d in devices.list_devices(only_active=False) if d.is_output]
        chosen = self.cfg.get("auto_devices")
        if not any(d.id in chosen and d.active and d.own_speakers for d in outputs):
            return
        cycle = self.cfg.get("cycle")
        headsets = [d for d in outputs if (ids := receiver_of(d)) and self.dongle_rule(ids)]
        # Of its two outputs, the one the person switches to by hand.
        headsets.sort(key=lambda d: (d.id not in cycle, not d.active))
        if headsets:
            _log.info("the computer's own speakers were chosen for automatic switching: "
                      "following %s instead", headsets[0].name)
            self.cfg.set("auto_devices", [headsets[0].id])
            self.forget_known()

    def log_outputs(self) -> None:
        """What there is and what is done about it: "it does not switch" cannot be
        looked into from another machine without this."""
        followed = self.cfg.get("auto_devices")
        for d in devices.list_devices(only_active=False):
            if d.is_output and (d.active or d.id in followed):
                _log.info("output %s: %s, %s%s; on %s", d.name,
                          "followed" if d.id in followed else "not followed",
                          "here" if d.active else "away",
                          ", the computer's own speakers" if d.own_speakers else "", d.bus)

    def sync_auto_devices(self) -> None:
        """The setting could have been turned on while the headphones are
        already connected. We consider them held if the sound really is on them
        — otherwise the very first time they are turned off the setting would
        look like it does nothing."""
        followed = self.cfg.get("auto_devices")
        names = {d.id: d.name for d in devices.list_devices(only_active=False)}
        _log.info("automatic switching follows %s", ", ".join(
            names.get(i) or f"{i[-13:]}, which is not in the system" for i in followed)
            or "nothing: no device is chosen")
        self._held = None
        self._sound_on(devices.default_id(is_output=True, max_age=0.0))
        self.sync_dongles()

    def dongle_rule(self, ids: tuple[int, int]) -> dict | None:
        """A shipped model first, then whatever this copy worked out itself."""
        return KNOWN_DONGLES.get(ids) or self.cfg.get("dongle_rules").get(usb_text(ids))

    def sync_dongles(self, came_back: list[str] = ()) -> None:
        """Listen to the dongles of the followed headsets, and to no others.

        Called from the job thread (a headset's device came back) and from
        request threads (a setting changed, the wizard closed). Two at once
        could each start a listener, and the one overwritten kept running with
        nobody able to stop it."""
        with self._dongle_lock:
            self._sync_dongles(came_back)

    def _sync_dongles(self, came_back: list[str] = ()) -> None:
        known = {d.id: d for d in devices.list_devices(only_active=False)}
        wanted = {}
        for device_id in self.cfg.get("auto_devices"):
            dev = known.get(device_id)
            ids = receiver_of(dev) if dev else None
            if ids is None:
                _log.info("no dongle to watch: %s", f"{dev.name} is not on USB ({dev.bus})"
                          if dev else f"endpoint {device_id[-13:]} is not in the system")
                continue
            rule, usb = self.dongle_rule(ids), usb_text(ids)
            if rule is None:
                _log.info("dongle %s is not watched: the program does not know this model "
                          "and has not been taught it", usb)
            elif self.wizard.ids == ids:
                _log.info("dongle %s is not watched: the wizard is holding it", usb)
            elif not self.cfg.get("watch_dongle"):
                _log.info("dongle %s is not watched: switched off in the settings", usb)
            else:
                wanted[ids] = (device_id, rule)
        for ids, w in list(self._dongles.items()):
            # One that stays keeps what it has heard: the headset is not going to
            # say it again. One whose device has just come back starts afresh.
            if wanted.get(ids) == (w.device, w.rule) and w.device not in came_back:
                del wanted[ids]
            else:
                w.listener.stop()
                del self._dongles[ids]
        for ids, (device_id, rule) in wanted.items():
            outputs = {d.id for d in known.values() if d.is_output and receiver_of(d) == ids}
            w = Watched(device_id, rule)
            w.outputs = outputs
            w.listener = Dongle(*ids, lambda on, w=w: self._dongle_changed(w, on), rule=rule)
            self._dongles[ids] = w
            w.listener.start()

    def _dongle_changed(self, w: "Watched", on: bool) -> None:
        """The dongle reported that the headset was turned on or off.

        Reports arrive in batches: at startup the dongle dumps several of them
        in a row, and each one used to count as an event — the program threw the
        sound back and forth several times a second (314 such events in the
        log). We react only to a change of state.
        """
        if on == w.on:
            return
        w.on = on
        if on:
            self._dispatch(self._grab_auto, w.device)
        else:
            self._dispatch(self._headset_off, w)

    def _headset_off(self, w: "Watched") -> None:
        """The headset was switched off, its receiver still in the machine. The
        sound comes back only if it is on the headset now, however it got there:
        the person can also choose a device in Windows itself, and what we
        remember of our own switches knows nothing about that."""
        current = devices.default_id(is_output=True, max_age=0.0)
        self._sound_on(current)
        if current in w.outputs:
            self._held = w.device
        else:
            _log.info("the sound is not on the headset: it stays where it is")
        self._release_auto(w.device)

    def _devices_changed(self, added: set, removed: set) -> None:
        """Called from the meter thread: the set of endpoints has changed."""
        self.forget_known()
        self.push_state()
        followed = self.cfg.get("auto_devices")
        # What has come before what has gone: with one pair swapped for another
        # the sound goes straight over, without a stop at the speakers.
        if here := [i for i in followed if i in added]:
            self._dispatch(self._auto_appeared, here)
        for gone in followed:
            if gone in removed:
                self._dispatch(self._release_auto, gone)

    def _default_changed(self, device_id: str) -> None:
        """The default device changed — no matter who changed it."""
        self.refresh_tray()
        self.push_state()
        self._dispatch(self._note_default, device_id)

    def _note_default(self, _device_id: str) -> None:
        """Keep up with switches made outside the program, in Windows itself:
        whether the sound is on a followed device, and where it was before."""
        current = devices.default_id(is_output=True, max_age=0.0)
        if not current or current == self._held:
            return
        if self._held:
            if not devices.is_active(self._held):
                # The headphones have gone and Windows moved the sound itself.
                # That is no choice of the person's: _release_auto is on its way.
                return
            _log.info("the sound was moved off the headphones outside the program")
        self._sound_on(current)

    def _dispatch(self, job, about) -> None:
        self._jobs.put((job, about))

    def _job_loop(self) -> None:
        """One thread for the whole session that switches sound on events.

        Switching right in the meter thread is not allowed: enumerating devices
        creates pycaw objects, at the end the meter thread runs garbage
        collection, and objects belonging to other threads are released
        somewhere other than where they were created — the process crashes.
        Starting a thread per event is not allowed either: some of the objects
        end up in reference cycles, outlive the thread and are released in an
        already closed COM environment — the same crash. So there is one
        environment here and it lives to the end.
        """
        import comtypes
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        while True:
            job, about = self._jobs.get()
            try:
                job(about)
            except Exception:
                _log.exception("automatic switching failed")

    # How long a freshly opened dongle is given to say what the headset is
    # doing, before we give up and behave as though there were none.
    #
    # Measured: an already-open dongle says nothing at all while nothing is
    # changing — eight seconds of silence with the handle open. It speaks on
    # transitions. So this wait is for the one case it might help, a dongle
    # that has just been plugged in and announces itself; when it does not, the
    # wait expires and we switch exactly as before. Two seconds after somebody
    # has physically pushed a plug into a socket is not a delay anybody feels.
    DONGLE_FIRST_WORD = 2.0

    def _headset_asleep(self, device_id: str) -> bool:
        """Does the dongle say the headset is not switched on?

        Only meaningful while we are listening to one — with no dongle, or an
        unknown one, there is nobody to ask and the answer is no.
        """
        w = next((w for w in list(self._dongles.values()) if w.device == device_id), None)
        if w is None:
            return False
        end = time.monotonic() + self.DONGLE_FIRST_WORD
        while w.on is None and time.monotonic() < end:
            time.sleep(0.05)
        return w.on is False

    def _auto_appeared(self, here: list[str]) -> None:
        """Followed devices are back in the system.

        For a wireless headset that means its dongle has just been plugged in,
        which says nothing about whether the headset itself is switched on. And
        the listener that would know died at startup if the dongle was not in
        the machine then — it never looked again for the rest of the session.
        So: open the dongle first, ask it, and only then decide.
        """
        self.sync_dongles(here)
        # Several at once, with a dock for example: the first in the list ends up
        # with the sound, and the others stand behind it on the way back.
        for device_id in reversed(here):
            self._grab_auto(device_id)

    def _grab_auto(self, device_id: str) -> None:
        dev = self.switcher.device_by_id(device_id)
        name = dev.name if dev else device_id[-13:]
        if self._headset_asleep(device_id):
            # Handing the sound to a headset nobody has switched on is worse
            # than doing nothing: it goes somewhere silent, and the person is
            # left wondering what broke.
            _log.info("%s is here, but the headset is off", name)
            return
        current = devices.default_id(is_output=True, max_age=0.0)
        if current == device_id:
            # Windows already gave the sound to the headphones on its own —
            # there is nothing to switch, but the tray icon is still ours and it
            # must show the new device.
            self.show_device(dev)
            self.push_state()
        else:
            self._sound_on(current)
            _log.info("%s switched on, taking the sound", name)
            self._go(device_id)
        self._sound_on(device_id)

    def _release_auto(self, device_id: str) -> None:
        """The headphones have gone off. If they had the sound, it goes back."""
        if self._held != device_id:
            return
        self._held = None
        off = {device_id}.union(*(w.outputs for w in list(self._dongles.values()) if w.on is False))
        present = {d.id for d in devices.list_devices(only_active=True) if d.is_output} - off
        # Nowhere we remember is there any more — take the first one marked in the
        # cycle, just so the sound does not stay nowhere.
        back = next((i for i in [*reversed(self._trail), *self.switcher.available()]
                     if i in present), None)
        if back is None:
            _log.info("the headphones went off, and there is nothing to return the sound to")
            return
        _log.info("the headphones went off, returning the sound")
        self._go(back)
        self._sound_on(back)

    def _button(self, pressed: str) -> None:
        if pressed == self.cfg.get("switch_button"):
            return self.cycle()
        hwnd = self.own_hwnd()
        if self._visible and hwnd and not screen.is_front(hwnd):
            # Open, but behind the browser — so from where the person is sitting
            # it is not open at all. Hiding it here is what the program used to
            # do, and it looked like the click did nothing: the first press put
            # away a window they could not see, and only the second brought it
            # back. A window that is not in front is asking to be brought
            # forward, not put away.
            screen.to_front(hwnd)
        elif self._visible:
            # The button that opened the window closes it. Until now the only
            # way back was the cross in the corner, and pressing the icon again
            # — the obvious thing to try — did nothing at all.
            self.hide()
        else:
            self.show("devices")

    def show_device(self, dev: devices.Device | None) -> None:
        """Only the icon — the fastest part of the feedback."""
        if dev is None or not self.tray:
            _log.warning("icon not updated: device %s, tray %s",
                         "not found" if dev is None else "there",
                         "there" if self.tray else "missing")
            return
        glyph = self.cfg.get("icons").get(dev.id) or devices.guess_icon(
            dev.name, dev.is_output)
        # Written to the log: the complaint "the tray icon never changed" is
        # otherwise impossible to settle.
        _log.info("tray icon: %s (%s)", glyph or "default", dev.name)
        self.tray.set_device(glyph)

    def window_title(self) -> str:
        """What the taskbar button says.

        While the music plays it is the track, the way Spotify does it, and for
        the same reason: the button is the one place the track can be read
        without switching to the program at all.
        """
        now = self.players.snapshot()
        if now["playing"]:
            track = " — ".join(x for x in (now["artist"], now["title"]) if x)
            if track:
                return track
        return WINDOW_TITLE

    def refresh_title(self) -> None:
        """Put the current title on the window.

        Only while it is visible: hidden, it has no taskbar button to read, and
        the call is not free — it crosses to the interface thread and waits for
        it. Measured on this machine at well under a millisecond, but it is
        skipped when there is nothing to show for it.
        """
        if not self.window or not self._visible:
            return
        title = self.window_title()
        if title == self._title:
            return
        try:
            self.window.set_title(title)
            self._title = title
        except Exception:
            _log.warning("the window title did not change", exc_info=True)

    def _player_dead(self, who: str) -> None:
        """The player is listed in the system but does not answer: usually the
        tab has already been closed."""
        if self.tray:
            self.tray.notify(strings.t("msg_player_dead", who))

    def announce(self, dev: devices.Device | None, tray_done: bool = False) -> None:
        """Feedback is mandatory: without it a person switches blind."""
        if dev is None:
            return
        if not tray_done:
            self.refresh_tray()
        if self.cfg.get("notify_on_switch"):
            self.overlay.show(self._card(dev, caption=strings.t("sw_done")),
                              self._light_theme())
        if self.cfg.get("sound_on_switch"):
            self._beep()
        self.push_state()

    def _card(self, dev: devices.Device, caption: str | None = None,
              track: bool = False) -> dict:
        """What the notification and the hover card say about a device: its
        name, what it is, and for an output the volume it plays at."""
        title, what = devices.split_name(dev.name)
        snap = self.meter.snapshot()
        card = {"glyph": self.cfg.get("icons").get(dev.id)
                or devices.guess_icon(dev.name, dev.is_output),
                "title": title, "sub": strings.purpose(what),
                "pct": round(snap["volume"] * 100) if dev.is_output else None,
                "muted": bool(snap["muted"]) if dev.is_output else False,
                "caption": caption, "skin": self.cfg.get("skin")}
        if track:
            now = self.players.snapshot()
            if now["playing"] and now["title"]:
                card["track"] = (now["title"], now["artist"])
        return card

    def _hovered(self) -> bool:
        """The pointer moved over the tray icon: is the wheel wanted there?
        False gives the tray its system tooltip back. Nothing comes up on a
        mere pass — the card answers the wheel only."""
        return bool(self.cfg.get("tray_wheel"))

    # The volume per notch of the wheel over the tray icon, in whole per cent,
    # as in the Windows volume flyout: two up or two down from where it is.
    WHEEL_STEP = 2

    def _wheel(self, delta: int) -> None:
        """The wheel turned over the tray icon: `delta` in 120ths of a notch,
        up positive. Fine-grained wheels send less than a notch at a time, so
        the remainder is kept for the next turn."""
        if not self.cfg.get("tray_wheel"):
            return
        self._wheel_rest += delta
        notches = int(self._wheel_rest / 120)
        if not notches:
            return
        self._wheel_rest -= notches * 120
        now = round(self.meter.snapshot()["volume"] * 100)
        value = max(0, min(100, now + notches * self.WHEEL_STEP)) / 100
        self.meter.set_volume(value)    # turning brings the sound back on, as in Windows
        self.overlay.wheel()

    def _hover_card(self):
        """The card the wheel brings up, asked for at every notch so it shows
        the volume just set. The device comes from the meter, which already
        knows it: asking Windows here enumerated all the endpoints whenever the
        list had gone a minute old — half a second, on the overlay's thread,
        with the card frozen at its last number while the wheel kept turning."""
        snap = self.meter.snapshot()
        if not snap.get("device_id"):
            return None
        dev = devices.Device(id=snap["device_id"], name=snap["device"], is_output=True, active=True)
        return self._card(dev, track=True), self._light_theme()

    def _light_theme(self) -> bool:
        """The overlay follows the window theme, and with "like Windows" — the
        system theme."""
        mode = self.cfg.get("theme")
        if mode in ("light", "dark"):
            return mode == "light"
        from .tray import taskbar_is_light
        return taskbar_is_light()

    @staticmethod
    def _beep() -> None:
        """The sound plays on the default device, that is, already on the new
        one — you hear where the sound went. Asynchronous, so the click is not
        held up. Two soft notes (tools/make_switch_sound.py); it used to be
        winsound.Beep, a hard 880 Hz tone that people found harsh."""
        import winsound
        # Written down every time: "a sound played though the setting is off"
        # is otherwise impossible to tell from the headset's own chime.
        _log.info("the switch sound played")
        try:
            winsound.PlaySound(str(ui_dir() / "sounds" / "switch.wav"),
                               winsound.SND_FILENAME | winsound.SND_ASYNC
                               | winsound.SND_NODEFAULT)
        except RuntimeError:
            _log.warning("the switch sound did not play", exc_info=True)

    def _mute_changed(self, muted: bool) -> None:
        if self.tray:
            self.tray.set_muted(muted)

    def refresh_tray(self) -> None:
        if not self.tray:
            return
        dev = self.current_device()
        if dev is None:
            self.tray.set_device(None)
            return
        self.show_device(dev)

    def push_state(self) -> None:
        """Only mark that the state changed. The interface will fetch it."""
        with self._ui_lock:
            self._state_rev += 1

    # --- window ----------------------------------------------------------
    def set_mini(self, on: bool, height: int | None = None) -> bool:
        """Mini view: only the front panel is left, the window shrinks in height.

        The interface measures the height itself and sends it here: it depends
        on the fonts and the screen scale, and guessing it with a number in the
        code is lying to yourself. The mode is deliberately not kept between
        runs: otherwise one day a person gets a stub of a window at start and
        decides the program is broken.
        """
        hwnd = self.own_hwnd()
        if not hwnd:
            return False
        if height:
            self._mini_height = max(120, min(int(height), 420, self._full_height))
        self._mini = bool(on)
        size = (FULL_SIZE[0], self._mini_height if on else self._full_height)
        ok = screen.resize_at_tray(hwnd, *size)
        _log.info("mini view: %s, window %s×%s", on, *size)
        return ok

    def paint_window(self, on_glass: bool, dark: bool) -> bool:
        form = getattr(self.window, "native", None)
        if form is None or not (on_glass or self._on_glass):
            return False            # nothing to put there and nothing to take away
        self._on_glass = on_glass
        return glass.paint(form, on_glass, dark)

    def leave_mini(self) -> None:
        """Mini view is cancelled when we need to show what it does not have."""
        if self._mini:
            self.set_mini(False)
            self.push_state()

    def _offer_engine(self, modal: bool = False) -> None:
        """Say that the engine the window needs is missing, and offer to get it.

        A notification always; a dialog only when the person is standing at the
        screen — they started the program by hand, or they just clicked the icon
        asking for the window. From autostart it stays a notification, otherwise
        it would be a modal box in the face at every sign-in.
        """
        if self.tray:
            self.tray.notify(strings.t("msg_no_engine"))
        if not modal or self._engine_asking:
            return
        self._engine_asking = True
        threading.Thread(target=self._engine_dialog, daemon=True,
                         name="mas-engine").start()

    def _engine_dialog(self) -> None:
        MB_YESNO, MB_ICONWARNING, IDYES = 0x4, 0x30, 6
        try:
            answer = ctypes.windll.user32.MessageBoxW(
                None, strings.t("dlg_no_engine"),
                "Master Audio Switcher", MB_YESNO | MB_ICONWARNING)
            if answer == IDYES:
                import webbrowser
                webbrowser.open(runtime.DOWNLOAD_URL)
        finally:
            self._engine_asking = False

    def show(self, tab: str = "devices") -> None:
        """Python does not call JavaScript. The tab we need goes into the
        snapshot, and the interface picks it up on the next poll. Calling
        evaluate_js from a background thread into a hidden window used to hang
        the whole program dead."""
        if not self.window:
            # Silence here would look like a broken program: the person clicked
            # and nothing happened. If there is no window because the engine is
            # missing, say so every time they ask — they asked, after all.
            if self._engine is None:
                self._offer_engine(modal=True)
            return
        # The mixer and the settings have nowhere to go in mini view — leave it.
        if tab != "devices" and self._mini:
            self.set_mini(False)
        with self._ui_lock:
            self._pending_tab = tab
            self._state_rev += 1
        try:
            self.window.show()
            self._visible = True
            self.meter.set_idle(False)
            hwnd = self.own_hwnd()
            if hwnd:
                # The corner where the tray is, and the size along with it:
                # pywebview sizes the window before taking its frame off, so
                # it comes to us smaller by exactly that frame.
                screen.resize_at_tray(hwnd, FULL_SIZE[0],
                                      self._mini_height if self._mini else self._full_height)
                screen.to_front(hwnd)        # and in front of what is already open
            self.refresh_title()
            _log.info("window shown, tab %s", tab)
        except Exception:
            _log.exception("the window did not show up")

    def take_ui_signal(self) -> dict:
        with self._ui_lock:
            tab, self._pending_tab = self._pending_tab, None
            return {"tab": tab, "rev": self._state_rev, "mini": self._mini,
                    "hidden": not self._visible, "now": self.players.snapshot()}

    # How long the window has to stand in the background before it hides itself.
    # It used to go the instant the focus left, and a popup from some other
    # program closed it in the middle of setting something up: the person had
    # not left at all. Twenty seconds is long enough for any such interruption
    # and short enough that a window forgotten behind the others does go.
    HIDE_AFTER = 20.0

    def focus_lost(self) -> None:
        """The page says the window has lost the focus. With the setting on, it
        goes away once it has stood in the background for HIDE_AFTER seconds
        with the pointer off it — the pointer over it means the person is still
        here, whatever took the focus. The focus coming back ends the wait, and
        so does the window being hidden some other way. Never while a dongle is
        being taught: the person is reaching for the headset."""
        if (not self.cfg.get("hide_on_blur") or not self._visible or self.wizard.running
                or self._blur_watch):
            return
        self._blur_watch = True

        def watch():
            try:
                hwnd = self.own_hwnd()
                deadline = time.monotonic() + self.HIDE_AFTER
                while self._visible and self.cfg.get("hide_on_blur") and not self.wizard.running:
                    if screen.is_front(hwnd):
                        return                        # the person came back
                    if screen.pointer_over(hwnd):
                        deadline = time.monotonic() + self.HIDE_AFTER
                    if time.monotonic() >= deadline:
                        _log.info("the window stood in the background for %d s — hiding it",
                                  self.HIDE_AFTER)
                        self.hide()
                        return
                    time.sleep(0.5)
            finally:
                self._blur_watch = False

        threading.Thread(target=watch, daemon=True, name="mas-blur").start()

    def hide(self) -> None:
        if not self.window:
            return
        try:
            self.window.hide()
        except Exception:
            _log.warning("the window did not hide", exc_info=True)
            return
        # The order matters: hide first, then put everything into sleep mode.
        self._visible = False
        self.meter.set_idle(True)
        if self._title != WINDOW_TITLE:
            # Back to the program's own name. A hidden window has no taskbar
            # button to read a track from, and Alt+Tab would still be offering
            # a song title with nothing behind it.
            try:
                self.window.set_title(WINDOW_TITLE)
                self._title = WINDOW_TITLE
            except Exception:
                _log.warning("the window title did not go back", exc_info=True)
        if self.wizard.running:
            # The wizard lives in the window. Closing it mid-way would otherwise
            # leave the dongle held open by a listener nobody can reach again.
            self.wizard.stop()
            self.sync_dongles()
        with self._ui_lock:
            self._state_rev += 1      # so the page learns of it on the next poll

    def _shutdown_com(self) -> None:
        """Let COM go before the window unloads the .NET runtime.

        Otherwise the garbage collector calls Release in an already destroyed
        environment, and the process crashes with a memory access violation —
        caught by the crash trap.
        """
        self.hotkeys.stop()
        self.players.stop()
        self.meter.stop()
        self.meter.join(timeout=1.5)
        devices.invalidate()

    def quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        _log.info("exit on request")
        self._stopped.set()          # releases run() when there is no window
        self._shutdown_com()
        if self.tray:
            self.tray.stop()
        self.bridge.stop()
        if self.window:
            try:
                self.window.destroy()
            except Exception:
                pass

    # --- startup ---------------------------------------------------------
    def run(self) -> int:
        # The window module is loaded here and not at the top of the file: it
        # drags .NET along with it and costs about 90 ms, and until the tray
        # icon appears it is not needed at all.
        import webview

        # Asked before anything is drawn. Without the runtime pywebview does not
        # fail — it silently falls back to the Internet Explorer engine, and our
        # page renders there as an empty rectangle. A black window with a title
        # bar and no explanation is worse than no window at all.
        self._engine = runtime.webview2_version()
        _log.info("window engine: %s", self._engine or "MISSING")

        # Only now, after the window module has declared this process DPI aware,
        # does the screen report its real size. A window taller than the screen
        # cannot be scrolled or resized — it is simply cut off at the bottom.
        self._full_height = screen.fit_height(FULL_SIZE[1])
        if self._full_height != FULL_SIZE[1]:
            _log.info("the screen is short: window height %s instead of %s",
                      self._full_height, FULL_SIZE[1])

        url = self.bridge.start()
        self.meter.start()
        self.hotkeys.start()
        self.players.start()
        threading.Thread(target=self._job_loop, daemon=True, name="mas-auto").start()

        # The buttons are read on every click instead of being remembered at
        # startup: the setting gets changed on the fly, and restarting the
        # program for that would be silly.
        self.tray = Tray(
            on_left=lambda: self._button("left"),
            on_right=lambda: self._button("right"),
            on_middle=lambda: self.show("mixer"),
            on_hover=self._hovered,
            on_click=self.overlay.unhover,
            on_wheel=self._wheel,
            on_quit=self.quit,
            # Last time we ran, the dock was drawing us. Hold the icon back
            # rather than flash it for three seconds at every start — the dock's
            # watch shows it within Dock.WATCH if the dock does not appear.
            outside_decides=bool(self.cfg.get("dock_hosts_us"))
            and not self.cfg.get("tray_with_dock"),
        )
        # The meter may have heard the mute state before the tray existed.
        self.tray.set_muted(self.meter.snapshot()["muted"])
        self.overlay.start()
        threading.Thread(target=self.tray.run, daemon=True, name="mas-tray").start()
        threading.Thread(target=self._boot_watchdog, daemon=True, name="mas-boot").start()
        threading.Thread(target=self.dock.watch, daemon=True, name="mas-dock").start()

        # Our own title bar instead of the native frame. easy_drag is off: with
        # it the window is dragged by any point of the page, and the sliders and
        # the knob stop working. The drag zone is set in the markup by the
        # pywebview-drag-region class.
        if self._engine is not None:
            self.window = webview.create_window(
                WINDOW_TITLE, url, width=FULL_SIZE[0], height=self._full_height,
                resizable=False, frameless=True, easy_drag=False, hidden=True,
                background_color=glass.SOLID,
            )
        try:
            if self.window is None:
                # No engine, so no window — but the program is not useless: its
                # main job is a click on the tray icon, and that needs nothing
                # from a browser. We keep the tray alive and wait for the exit.
                # A manual start is told by show() further down, which is where
                # the request for a window actually arrives; from autostart
                # nobody asked for anything, so a notification is enough.
                if self.launched_by_startup:
                    self._offer_engine()
                self._stopped.wait()
                _log.info("exit without a window")
            else:
                webview.start()
                # We get here both when the window was closed and when the
                # WebView2 engine crashed. Telling them apart matters: in the
                # second case the program is obliged to say so.
                _log.info("window loop finished (exit requested: %s)", self._quitting)
        finally:
            self._shutdown_com()
            self.bridge.stop()
            _log.info("=== exit ===")
            log.note_clean_exit()
            logging.shutdown()
            # We cut the process off without letting the interpreter shut down.
            # On exit the WebView2 window unloads the .NET runtime, that runtime
            # starts garbage collection, and it releases the remaining COM
            # objects in an already collapsing environment — the process crashes
            # with a memory access violation five times out of five. There is
            # nothing to clean up: the settings are written immediately, and the
            # memory is given back by the system.
            os._exit(0)
        return 0

    def _boot_watchdog(self) -> None:
        # Devices are enumerated here and not in the main thread: the main one
        # is the only one with the single-threaded COM model, and the COM objects
        # created there are later released by the garbage collector from another
        # thread, and the process crashes.
        self.switcher.seed_if_empty()
        # The icon first, before anything is waited for. It is what puts the
        # program in the tray at all, and the wait below is about the window.
        self.refresh_tray()
        # We wait not "two seconds just in case" but for exactly what we are
        # waiting for: the first binding of the meter to a device. The window
        # used to appear 2.5 s after a manual start only because of that pause.
        if not self.meter.ready.wait(timeout=2.0):
            _log.info("the meter did not bind within 2 s — showing the window as is")
        if self.cfg.auto_carried_over:
            self._replace_own_speakers()
        self.log_outputs()
        self.sync_auto_devices()
        # A manual start is obliged to show the window: Windows hides a new icon
        # in the tray overflow, and the person decides the program did not
        # start. A start from autostart goes to the tray silently, otherwise the
        # window pops up every time the computer is turned on.
        if self.launched_by_startup:
            # The window was never opened — put the meter into the sleepy rhythm
            # right away, otherwise it spins at full rate until the window is
            # first shown, that is, possibly for the whole session.
            self.meter.set_idle(True)
            _log.info("started from autostart — not showing the window")
        else:
            _log.info("manual start — showing the window")
            self.show("devices")
        dev = self.current_device()
        _log.info("SELFCHECK RESULT: bridge=%s, tray=%s, device=%s",
                  "alive" if self.api.selfcheck_seen else "SILENT",
                  "there" if self.tray else "missing",
                  dev.name if dev else "unknown")


def set_app_id() -> None:
    """Without an app id of its own Windows signs notifications with the process
    name — when started from source, "Python" shows up in the title."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MasterAudioSwitcher.App")
    except Exception:
        _log.warning("the application id was not set", exc_info=True)


def main() -> int:
    # Cyclic garbage collection is disabled on purpose, and this is not an
    # optimization. COM objects live in different threads, while the collector
    # fires in whichever thread got unlucky and releases someone else's object
    # outside its environment — the process crashes with a memory access
    # violation. Caught by the trap on the path back from the headset. Reference
    # counting releases everything by itself, in the right thread. The price is
    # measured: 8 KB for a full device enumeration, and those same kilobytes are
    # not given back by a manual collection either — that is, there is no price
    # at all.
    gc.disable()
    if demo.ON:
        demo.install()      # before the log and the settings: both go to its own folder
    log.setup()
    # Before anything measures the screen. pywebview calls exactly this when it
    # starts the window (platforms/winforms.py), and until then Windows lies to
    # us about sizes: the tray asks for a 16-pixel icon on a 125% display, we
    # draw one, and a second later the truth arrives and the icon is redrawn at
    # 20, blurred in between. Calling it first costs nothing — the second call
    # from inside pywebview simply finds it already done.
    ctypes.windll.user32.SetProcessDPIAware()
    set_app_id()
    # Which of the two builds this is decides who updates it, and it is the
    # first thing worth knowing when reading somebody else's log. So are the
    # version and the Windows it runs on: the same headset can work under one
    # and not under another.
    _log.info("=== start %s, Windows build %d, frozen=%s, from=%s ===", __version__,
              sys.getwindowsversion().build, is_frozen(),
              "the Microsoft Store" if update.from_store() else "the releases page")
    if already_running():
        # Somebody started the program by hand while it is already running —
        # most likely because they cannot see it. Quietly leaving did nothing
        # visible at all, which reads as a program that will not start. So we
        # ask the running copy to open its window. Not when Windows starts us:
        # a second copy at sign-in is not a request for anything.
        if startup.STARTUP_FLAG in sys.argv[1:]:
            _log.warning("an instance is already running, exiting")
        elif wake_running_copy():
            _log.info("an instance is already running — asked it to show itself")
        else:
            _log.warning("an instance is already running and did not answer")
        return 0
    return App().run()


def wake_running_copy(timeout: float = 3.0) -> bool:
    """Ask the copy that is already running to bring its window forward.

    Through the same note and the same interface a dock uses: nothing new to
    keep in step, and it works for whichever copy holds the note.
    """
    import json
    import urllib.request
    from .bridge import NOTE, TOKEN_HEADER
    from .paths import data_dir
    try:
        note = json.loads((data_dir() / NOTE).read_text(encoding="utf-8"))
        req = urllib.request.Request(
            note["url"] + "api/bring_forward", data=b"{}", method="POST",
            headers={TOKEN_HEADER: note["token"], "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as answer:
            return json.loads(answer.read().decode("utf-8")).get("ok") is True
    except (OSError, ValueError, KeyError):
        return False


if __name__ == "__main__":
    sys.exit(main())
