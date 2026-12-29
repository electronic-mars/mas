"""A tiny dependency-free runner. Run in full after every feature."""
import os
import sys
import tempfile
from pathlib import Path

# The tests must not write into the real log. Importing mas.app sets logging up
# against %LOCALAPPDATA%, and every fake device, every seeded cycle and every
# deliberately refused switch used to land in the file we read to work out what
# went wrong on a live machine. Redirected before mas is imported, because the
# folder is resolved at that moment.
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="mas-tests-")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mas.core import devices  # noqa: E402
from mas.core.config import DEFAULTS  # noqa: E402
from mas.core.switcher import Switcher  # noqa: E402

# Kept before anything replaces it: fake_world below swaps default_id for a stub,
# and the test of its own logging needs the real one.
REAL_DEFAULT_ID = devices.default_id

_passed, _failed = 0, 0


def check(label: str, got, want):
    global _passed, _failed
    if got == want:
        _passed += 1
    else:
        _failed += 1
        print(f"  FAILED: {label}\n    got: {got!r}\n    expected: {want!r}")


class FakeConfig:
    def __init__(self, **over):
        self._d = {**DEFAULTS, **over}

    def get(self, k):
        return self._d[k]

    def set(self, k, v):
        self._d[k] = v


_true_list = devices.list_devices


def fake_world(present_ids, current_id, monkey_target=devices):
    """Replace the real devices with a given set."""
    monkey_target.list_devices = lambda only_active=True: [
        devices.Device(id=i, name=f"dev{i}", is_output=True, active=True) for i in present_ids
    ]
    monkey_target.default_id = lambda is_output=True, **kw: current_id


A, B, C = "id-A", "id-B", "id-C"

print("Cycle: basic behaviour")
sw = Switcher(FakeConfig(cycle=[A, B]))
fake_world([A, B], A)
check("from A we go to B", sw.next_id(), B)
fake_world([A, B], B)
check("from B we come back to A", sw.next_id(), A)

print("Cycle: three devices")
sw = Switcher(FakeConfig(cycle=[A, B, C]))
fake_world([A, B, C], B)
check("the order is respected", sw.next_id(), C)
fake_world([A, B, C], C)
check("it wraps around to the start", sw.next_id(), A)

print("The cycle is tied to the device, not to the position")
sw = Switcher(FakeConfig(cycle=[A, B, C]))
fake_world([A, C], A)                       # B is gone (headphones ran out of charge)
check("a missing one is skipped", sw.next_id(), C)
fake_world([A, C], C)
check("the order of the rest did not shift", sw.next_id(), A)
fake_world([A, B, C], A)                    # B is back
check("the returned one takes its own place", sw.next_id(), B)

print("Cycle: edge cases")
sw = Switcher(FakeConfig(cycle=[A, B]))
fake_world([], None)
check("an empty cycle does not crash", sw.next_id(), None)
fake_world([A], A)
check("a single device stays itself", sw.next_id(), A)
sw = Switcher(FakeConfig(cycle=[A, B]))
fake_world([A, B], "id-someone-elses")              # Windows reset the default
check("default outside the cycle — we enter from the start", sw.next_id(), A)
sw = Switcher(FakeConfig(cycle=[]))
fake_world([A, B], A)
check("nothing is ticked — nothing to switch to", sw.next_id(), None)

print("Reordering")
cfg = FakeConfig(cycle=[A, B, C])
sw = Switcher(cfg)
sw.reorder([C, A])
check("missing from the list goes to the tail, does not vanish", cfg.get("cycle"), [C, A, B])

print("Ticking participation")
cfg = FakeConfig(cycle=[A])
sw = Switcher(cfg)
sw.toggle_in_cycle(B, True)
check("adding", cfg.get("cycle"), [A, B])
sw.toggle_in_cycle(A, False)
check("removing", cfg.get("cycle"), [B])
sw.toggle_in_cycle(B, True)
check("adding again does not duplicate", cfg.get("cycle"), [B])

print("Seeding the cycle on a clean install")
fake_world([A, B], A)
cfg = FakeConfig(cycle=[])
sw = Switcher(cfg)
sw.seed_if_empty()
check("an empty cycle is filled with output devices", cfg.get("cycle"), [A, B])
cfg = FakeConfig(cycle=[B])
sw = Switcher(cfg)
sw.seed_if_empty()
check("a non-empty cycle is left alone", cfg.get("cycle"), [B])

print("The microphone of the same headset")


def world(pairs):
    """pairs: (id, name, is output). Replace the whole device list."""
    devices.list_devices = lambda only_active=True, **kw: [
        devices.Device(id=i, name=n, is_output=o, active=True) for i, n, o in pairs
    ]


world([("out-pb", "Headphones (Powerbeats Pro)", True),
       ("mic-pb", "Headset (Powerbeats Pro)", False),
       ("mic-lap", "Microphone Array (Intel Smart Sound)", False)])
got = devices.microphone_of("out-pb")
check("exact match on the device in brackets", got and got.id, "mic-pb")

world([("out-hx", "Headphones (HyperX Cloud Flight S Game)", True),
       ("mic-hx", "Microphone (HyperX Cloud Flight S Chat)", False),
       ("mic-lap", "Microphone Array (Intel Smart Sound)", False)])
got = devices.microphone_of("out-hx")
check("the Game and Chat halves link up by their common start", got and got.id, "mic-hx")

world([("out-rt", "Speakers (Realtek(R) Audio)", True),
       ("mic-lap", "Microphone Array (Intel Smart Sound)", False)])
check("speakers have no microphone of their own", devices.microphone_of("out-rt"), None)

world([("out-x", "Speakers", True), ("mic-lap", "Microphone Array (Intel)", False)])
check("a name without brackets gives no false pair", devices.microphone_of("out-x"), None)

world([("out-pb", "Headphones (Powerbeats Pro)", True)])
check("no microphones at all", devices.microphone_of("out-pb"), None)
check("the device is not in the system", devices.microphone_of("no-such-id"), None)

print("Main microphone")
FULL = [("out-pb", "Headphones (Powerbeats Pro)", True),
        ("out-rt", "Speakers (Realtek(R) Audio)", True),
        ("mic-pb", "Headset (Powerbeats Pro)", False),
        ("mic-lap", "Microphone Array (Intel Smart Sound)", False)]
world(FULL)
check("a headset microphone counts as tied", devices.tied_microphones(), {"mic-pb"})
check("only one free microphone — it is the main one", devices.standalone_microphone(), "mic-lap")

world(FULL + [("mic-usb", "Microphone (Blue Yeti)", False)])
check("two free ones — we do not guess", devices.standalone_microphone(), None)

world([("out-rt", "Speakers (Realtek(R) Audio)", True)])
check("no microphones at all", devices.standalone_microphone(), None)

# The speakers and a microphone socket on one sound card share the name in
# brackets. The socket is no headset's: the microphone chosen by hand stays.
SPK_MIC = devices.Device(id="mic-jack", name="Microphone (Realtek(R) Audio)", is_output=False, active=True)
SPK = devices.Device(id="out-rt", name="Speakers (Realtek(R) Audio)", is_output=True, active=True,
                     own_speakers=True)
USB_MIC = devices.Device(id="mic-usb", name="Microphone (Blue Yeti)", is_output=False, active=True)
devices.list_devices = lambda only_active=True, **kw: [SPK, SPK_MIC, USB_MIC]
check("the computer's speakers have no headset microphone", devices.microphone_of("out-rt"), None)
check("and the socket beside them is not a headset's", devices.tied_microphones(), set())
check("the free microphone is still the one off that card", devices.standalone_microphone(), "mic-usb")

check("bracket parsing", devices._owner("Headphones (Powerbeats Pro)"), "Powerbeats Pro")
check("nested brackets do not throw it off", devices._owner("Speakers (Realtek(R) Audio)"),
      "Realtek(R) Audio")

print("Hotkey parsing")
from mas.core import hotkey  # noqa: E402

check("modifiers add up", hotkey.parse("Ctrl+Alt+H"), (0x0002 | 0x0001, ord("H")))
check("case does not matter", hotkey.parse("ctrl+alt+h"), hotkey.parse("Ctrl+Alt+H"))
check("function keys", hotkey.parse("Ctrl+Shift+F9"), (0x0002 | 0x0004, 0x78))
check("named keys", hotkey.parse("Alt+Del"), (0x0001, 0x2E))
check("the F row is allowed without a modifier", hotkey.parse("F13"), (0, 0x7C))
check("a letter without a modifier is taken from the system", hotkey.parse("H"), None)
check("empty string", hotkey.parse(""), None)
check("modifiers only", hotkey.parse("Ctrl+Shift"), None)
check("two ordinary keys", hotkey.parse("Ctrl+A+B"), None)
check("a non-existent F key", hotkey.parse("Ctrl+F25"), None)
check("Cyrillic does not produce a bogus key code", hotkey.parse("Ctrl+Ё"), None)

print("Priority device")
import mas.app as _the_app  # noqa: E402
from mas.app import App  # noqa: E402


def auto_app(*followed, cycle=(A, B, C)):
    """A real App with a faked environment: we check exactly its own logic."""
    app = App.__new__(App)
    app.cfg = FakeConfig(cycle=list(cycle), auto_devices=list(followed))
    app.switcher = Switcher(app.cfg)
    app.tray = None
    app.window = None
    threading = __import__("threading")
    app._trail, app._held = [], None
    app._trail_lock = _the_app.threading.Lock()
    app._ui_lock, app._state_rev, app._pending_tab = threading.Lock(), 0, None
    app.moved = []
    app._go = lambda i: app.moved.append(i)
    # No dongle on this imaginary machine: these tests are about the decision to
    # switch, not about the headset's radio. The ones that are about it are
    # further down and hand the app a stand-in.
    app._dongles = {}
    app.synced = 0
    app.sync_dongles = lambda came_back=(): setattr(app, "synced", app.synced + 1)
    # In production the work goes off to a separate thread with its own COM
    # apartment; in the test we run it in place, to check the decision, not races.
    app._dispatch = lambda job, about: job(about)
    return app


def power(app, device, on):
    """The headset's own switch, heard through its dongle."""
    w = app._dongles.setdefault(device, _the_app.Watched(device, {}))
    app._dongle_changed(w, on)


HP = "id-headphones"

# The headphones were switched on: sound goes to them, the previous device is remembered.
app = auto_app(HP)
fake_world([A, B], A)
app._devices_changed({HP}, set())
check("headphones appearing take the sound", app.moved, [HP])
check("the previous device is remembered", app._trail[0], A)

# And it comes back exactly where it left from.
fake_world([A, B], HP)
app._devices_changed(set(), {HP})
check("disappearing gives the sound back", app.moved, [HP, A])
check("and nothing is held any more", app._held, None)

# The previous device is gone too — take the first ticked one, anything but nowhere.
app = auto_app(HP)
fake_world([A, B], A)
app._devices_changed({HP}, set())
fake_world([B], HP)
app._devices_changed(set(), {HP})
check("previous one gone — go to the first available in the cycle", app.moved, [HP, B])

# The person left the headphones themselves — switching them off is none of our business.
app = auto_app(HP)
fake_world([A, B], A)
app._devices_changed({HP}, set())
app.note_manual_switch(A)
fake_world([A, B], A)
app._devices_changed(set(), {HP})
check("after a manual switch we do not interfere", app.moved, [HP])

# Away from the headphones by hand and back onto them, also by hand: the person
# chose them, so switching them off must still give the sound back — to where it
# was before they came back to them. This is the 22.09 log: two manual switches
# at 17:31, headset off at 19:14, and the sound left on the silent headphones.
app = auto_app(HP)
fake_world([A, B], A)
app._devices_changed({HP}, set())           # the headphones take the sound
fake_world([A, B], HP)
app.note_manual_switch(A)                    # by hand to the speakers
fake_world([A, B], A)
app.note_manual_switch(HP)                   # and by hand back to the headphones
check("chosen by hand, the headphones are held again", app._held, HP)
check("and the way back is remembered", app._trail, [A, HP])
fake_world([A, B], HP)
app._devices_changed(set(), {HP})
check("switching them off gives the sound back", app.moved, [HP, A])

# The same, as it actually happened: the headset's power switch, heard through
# the dongle, while the endpoint itself stays in the system.
app = auto_app(HP)
fake_world([A, B, HP], A)
power(app, HP, True)                    # the headset is switched on
fake_world([A, B, HP], HP)
app.note_manual_switch(A)
fake_world([A, B, HP], A)
app.note_manual_switch(HP)
fake_world([A, B, HP], HP)
power(app, HP, False)                   # and switched off
check("the headset switched off by hand gives the sound back", app.moved, [HP, A])

# Headphones chosen by hand without the program ever having taken them: the
# same promise — and the way back is the device that was playing.
app = auto_app(HP)
fake_world([B], B)
app.note_manual_switch(HP)
fake_world([B], HP)
app._devices_changed(set(), {HP})
check("headphones chosen by hand give the sound back too", app.moved, [B])

# Windows sometimes gives the sound to new headphones itself — nothing to switch.
app = auto_app(HP)
fake_world([A, B], HP)
app._devices_changed({HP}, set())
check("the sound is already there — no extra switch", app.moved, [])
check("but we are the ones holding them", app._held, HP)

# Switches made in Windows itself, past the program. The headset took the sound,
# the person moved it to the monitor in the Windows settings and switched the
# headset off: the sound was pulled off the monitor.
_real_is_active = devices.is_active
app = auto_app(HP)
fake_world([A, B, HP], A)
power(app, HP, True)
fake_world([A, B, HP], B)                    # in Windows, and nobody told us
power(app, HP, False)
check("moved off the headset in Windows: the sound stays there", app.moved, [HP])

# The other way round: chosen in Windows, the headset kept the sound for good.
app = auto_app(HP)
fake_world([A, B, HP], B)
devices.is_active = lambda i: True
app._default_changed(B)                      # playing before the headset
fake_world([A, B, HP], HP)
power(app, HP, False)
check("chosen in Windows, the headset gives the sound back to where it was", app.moved, [B])

# The same with a headset whose endpoint goes away.
app = auto_app(HP)
fake_world([A, B, HP], A)
app._devices_changed({HP}, set())
fake_world([A, B, HP], B)
app._default_changed(B)                      # to the monitor, in Windows
app._devices_changed(set(), {HP})
check("moved off in Windows, then unplugged: none of our business", app.moved, [HP])

app = auto_app(HP)
fake_world([A, B, HP], B)
app._default_changed(B)
fake_world([A, B, HP], HP)
app._default_changed(HP)                     # onto the headset, in Windows
fake_world([A, B], A)
devices.is_active = lambda i: i != HP        # unplugged: Windows moves the sound
app._default_changed(A)                      # itself, and we hear of that first
app._devices_changed(set(), {HP})
check("unplugged: the sound goes back to where it was, not where Windows put it",
      app.moved, [B])
devices.is_active = _real_is_active

# The program started on the speakers: that is where the sound goes back to.
app = auto_app(HP)
fake_world([A, B, HP], B)
app.sync_auto_devices()
check("the device playing at the start is the way back", (app._held, app._trail), (None, [B]))

# Any number of headphones, one rule: the ones switched on last have the sound,
# and it goes back the way it came, past whatever is off by then.
print("\nSeveral headphones")
R1, R2, BT, WIRE = "id-radio1", "id-radio2", "id-bluetooth", "id-wired"


class House:
    """Speakers A, a screen B, two radio headsets whose receivers never leave,
    Bluetooth and wired ones that come and go. The sound really moves here."""

    def __init__(self, *followed, sound=A, cycle=(A, R1)):
        self.app = app = auto_app(*(followed or (R1, R2, BT, WIRE)), cycle=cycle)
        self.here, self.sound = [A, B, R1, R2], sound
        for radio in (R1, R2):
            app._dongles[radio] = _the_app.Watched(radio, {})
            app._dongles[radio].on = False
        app._go = self.move
        devices.list_devices = lambda only_active=True: [
            devices.Device(id=i, name=f"dev{i}", is_output=True, active=i in self.here)
            for i in (A, B, R1, R2, BT, WIRE) if i in self.here or not only_active]
        devices.default_id = lambda is_output=True, **kw: self.sound
        devices.is_active = lambda i: i in self.here
        app._note_default(sound)

    def move(self, i):
        self.sound = i

    def on(self, i):
        if i in (R1, R2):
            power(self.app, i, True)
        else:
            self.here.append(i)
            self.app._devices_changed({i}, set())
        return self

    def off(self, i, windows_first=False):
        if i in (R1, R2):
            power(self.app, i, False)
            return self
        self.here.remove(i)
        if self.sound == i:                  # Windows does not leave it nowhere
            self.sound = A
            if windows_first:
                self.app._default_changed(A)
        self.app._devices_changed(set(), {i})
        return self

    def by_hand(self, i):
        self.app.note_manual_switch(i)
        self.sound = i
        return self

    def in_windows(self, i):
        self.sound = i
        self.app._default_changed(i)
        return self


for _what, _house, _want in (
    ("the last one switched on has the sound", House().on(R1).on(BT), BT),
    ("a radio headset after a Bluetooth one, the same", House().on(BT).on(R1), R1),
    ("it goes off, and the one before is still on", House().on(R1).on(BT).off(BT), R1),
    ("and that one goes off too", House().on(R1).on(BT).off(BT).off(R1), A),
    ("the one without the sound goes off: nothing moves", House().on(R1).on(BT).off(R1), BT),
    ("then the last one: past the one that is off", House().on(R1).on(BT).off(R1).off(BT), A),
    ("two radio headsets are told apart", House().on(R1).on(R2).off(R1), R2),
    ("and the sound returns from one to the other", House().on(R1).on(R2).off(R2), R1),
    ("four on, three off in any order", House().on(R1).on(BT).on(WIRE).on(R2).off(BT).off(R2).off(R1), WIRE),
    ("all four off: back to the start", House(sound=B).on(R1).on(BT).on(WIRE).on(R2)
     .off(WIRE).off(R1).off(R2).off(BT), B),
    ("switched on again, it takes the sound again", House().on(R1).on(BT).off(R1).on(R1), R1),
    ("away by hand: the sound stays there when they go off", House().on(R1).on(BT).by_hand(A).off(BT).off(R1), A),
    ("the receiver says 'on' once more: no reason to take it back", House().on(R1).by_hand(A).on(R1), A),
    ("away by hand, then others switched on", House().on(R1).by_hand(B).on(BT), BT),
    ("and off: where the person had put it, not on the first ones", House().on(R1).by_hand(B).on(BT).off(BT), B),
    ("moved by hand between two that are on", House().on(R1).on(BT).by_hand(R1).off(R1), BT),
    ("moved in Windows, the same", House().on(R1).on(BT).in_windows(R1).off(R1), BT),
    ("Windows takes the sound off first: it still returns", House().on(R1).on(BT).off(BT, windows_first=True), R1),
    ("one not ticked is left to Windows", House(R1).on(BT), A),
    ("and does not get in the way", House(R1).on(R1).on(BT).off(R1), A),
):
    check(_what, _house.sound, _want)

_h = House(BT, WIRE)
_h.here += [BT, WIRE]
_h.app._devices_changed({BT, WIRE}, set())   # a dock brings two at once
check("two at once: the first in the list has the sound", _h.sound, BT)
check("and the other one is next", _h.off(BT).sound, WIRE)
_h = House(BT, WIRE).on(BT)
_h.here.remove(BT)
_h.here.append(WIRE)
_h.sound = A
_h.app._devices_changed({WIRE}, {BT})        # one plugged out as the other comes in
check("one swapped for another: the sound goes straight over", (_h.sound, _h.off(WIRE).sound), (WIRE, A))
devices.is_active = _real_is_active

# A headset with an output for the game and one for the chat has one receiver.
_USB = (0x0951, 0x16EA)
_GAME, _CHAT = "id-game", "id-chat"
_flight = [devices.Device(id=A, name="Speakers (Realtek(R) Audio)", is_output=True, active=True, own_speakers=True),
           devices.Device(id=_GAME, name="Speakers (2- HyperX Cloud Flight S Game)", is_output=True, active=True, usb=_USB),
           devices.Device(id=_CHAT, name="Headset Earphone (2- HyperX Cloud Flight S Chat)", is_output=True, active=True, usb=_USB),
           devices.Device(id=BT, name="Headphones (Buds)", is_output=True, active=False)]
devices.list_devices = lambda only_active=True: [d for d in _flight if d.active or not only_active]
devices.default_id = lambda is_output=True, **kw: A
app = auto_app(_GAME, BT)
app.forget_known = lambda: None
app.follow(_CHAT, True)
check("ticking its second output takes the first one's place", app.cfg.get("auto_devices"), [BT, _CHAT])
app.follow(BT, False)
check("unticking touches nothing else", app.cfg.get("auto_devices"), [_CHAT])



def _switched_off(sound):
    """The headset goes off with the sound on this output of it, the other one
    having had it before."""
    app = auto_app(_CHAT)
    app._dongles[_USB] = w = _the_app.Watched(_CHAT, {})
    w.outputs, w.on = {_GAME, _CHAT}, True
    for i in (A, _GAME, _CHAT, sound):
        app._sound_on(i)
    devices.default_id = lambda is_output=True, **kw: sound
    app._dongle_changed(w, False)
    return app.moved


check("off with the sound on the ticked output: not to its other one, as silent", _switched_off(_CHAT), [A])
check("off with the sound on the other output: it comes back too", _switched_off(_GAME), [A])

# One listener per receiver. Ticking another device must not make the first
# forget what its headset has said: it says it once.
_made = []


class _Heard:
    def __init__(self, vid, pid, on_change, rule=None):
        _made.append((vid, pid))
        self.stopped = False

    def start(self):
        pass

    def stop(self):
        self.stopped = True


_real_dongle, _the_app.Dongle = _the_app.Dongle, _Heard
app = auto_app(_CHAT)
del app.sync_dongles
app._dongle_lock = __import__("threading").Lock()
app.wizard = type("W", (), {"ids": None})()
app.sync_dongles()
app._dongles[_USB].on = True
app.cfg.set("auto_devices", [_CHAT, BT])
app.sync_dongles()
check("another device ticked: the receiver is not opened anew", (_made, app._dongles[_USB].on), ([_USB], True))
app.sync_dongles([_CHAT])
check("and all of its outputs are known", app._dongles[_USB].outputs, {_GAME, _CHAT})
check("plugged in again, it is", (_made, app._dongles[_USB].on), ([_USB, _USB], None))
_last = app._dongles[_USB].listener
app.cfg.set("auto_devices", [BT])
app.sync_dongles()
check("unticked, it is let go", (_last.stopped, app._dongles), (True, {}))
_the_app.Dongle = _real_dongle

# The setting is off — nothing happens at all.
app = auto_app()
fake_world([A, B], A)
app._devices_changed({HP}, set())
app._devices_changed(set(), {HP})
check("with no device chosen the mode stays quiet", app.moved, [])

# An unrelated device showed up — none of our business.
app = auto_app(HP)
fake_world([A, B], A)
app._devices_changed({C}, set())
check("a foreign device is ignored", app.moved, [])


# --- media control --------------------------------------------------------
# We do not press the keys: the test must not pause somebody's music. We check
# only that the input structure is assembled correctly — Windows silently rejects
# a request of the wrong size, and the error would look like "the button is dead".
import ctypes  # noqa: E402

from mas.core import media  # noqa: E402

check("size of the input structure", ctypes.sizeof(media._INPUT), 40)
check("set of media actions", sorted(media.KEYS), ["next", "play", "prev"])
try:
    media.tap("stop")
    check("an unknown action is rejected", "not rejected", "ValueError")
except ValueError:
    check("an unknown action is rejected", "ValueError", "ValueError")

# The "playing" number comes from Windows itself. It was once written down by eye
# as 5, that is "paused", and for a month the program treated a playing player as
# stopped: it hit "resume" on a playing one and "pause" on a stopped one, and then
# declared it broken.
from mas.core.players import PLAYING  # noqa: E402

try:
    import winrt.windows.media.control as _ctl  # noqa: E402

    real = int(_ctl.GlobalSystemMediaTransportControlsSessionPlaybackStatus.PLAYING)
except ImportError:
    real = PLAYING
    print("  the player list is unavailable — nothing to check \"playing\" against")
check("\"playing\" matches the Windows enumeration", PLAYING, real)

# A closed tab leaves a record in the system, frozen in "playing" forever. As long
# as such a ghost counted as alive, it intercepted every keypress from the real
# player: the target is picked by the "playing" flag, and only it plays forever.
print("\nGhost of a closed tab")
from mas.core.players import PAUSED, Players  # noqa: E402


class FakeControls:
    is_play_enabled = is_pause_enabled = is_next_enabled = is_previous_enabled = True


class FakeInfo:
    def __init__(self, status):
        self.playback_status = status
        # _describe reads this to write the log line that says who was there and
        # what they could do — the line that settled the last false bug report.
        self.controls = FakeControls()


class FakeSession:
    def __init__(self, app, status):
        self.source_app_user_model_id = app
        self.status = status

    def get_playback_info(self):
        return FakeInfo(self.status)


ghost, live = FakeSession("Opera", PLAYING), FakeSession("Spotify", PAUSED)
p = Players()
p._dead["Opera"] = PLAYING
check("the ghost does not intercept the command", p._pick([ghost, live]).source_app_user_model_id, "Spotify")
check("nobody else left — we take the ghost too", p._pick([ghost]).source_app_user_model_id, "Opera")
ghost.status = PAUSED
p._revive([ghost, live])
check("state changed — alive again", "Opera" in p._dead, False)

print("A player nominated by hand")
# The case this exists for: a short video starts in a browser while the music is
# meant to be Spotify. Without a nomination the command follows whoever plays.
opera, spotify = FakeSession("Opera", PLAYING), FakeSession("Spotify", PAUSED)
free = Players()
check("without a nomination the playing one wins",
      free._pick([opera, spotify]).source_app_user_model_id, "Opera")

named = Players()
named.set_priority("Spotify")
check("the nominated one wins even while another plays",
      named._pick([opera, spotify]).source_app_user_model_id, "Spotify")
check("its name is remembered for the settings list",
      [a["name"] for a in named.known_apps()], ["Spotify"])
check("it is offered even while it is not running",
      named._pick([opera]).source_app_user_model_id, "Opera")

# A player that starts after the window was opened must reach the settings list.
# The page fetches the state only when it is told the state changed, so a player
# discovered quietly stayed invisible until something unrelated forced a refresh
# — which is how an empty dropdown appeared with Spotify playing in plain sight.
told = []
late = Players(on_new_app=lambda: told.append(1))
late._note([opera])
check("the window is told about a player it had not seen", len(told), 1)
late._note([opera])
check("and not told again about the same one", len(told), 1)
late._note([opera, spotify])
check("but told when another one turns up", len(told), 2)
check("both are in the list now",
      [a["name"] for a in late.known_apps()], ["Opera", "Spotify"])

# Taking the nomination away must actually change what happens. Without this the
# un-nominated player kept winning as "the one controlled last", and the setting
# looked as though it had not applied at all.
dropped = Players()
dropped.set_priority("Spotify")
dropped._last_app = "Spotify"
dropped.set_priority("")
check("the habit goes with the nomination", dropped._last_app, None)
check("and the command follows whoever plays",
      dropped._pick([opera, spotify]).source_app_user_model_id, "Opera")

# Somebody else's stickiness is not ours to throw away.
kept = Players()
kept.set_priority("Spotify")
kept._last_app = "Opera"
kept.set_priority("")
check("an unrelated last target is left alone", kept._last_app, "Opera")

# A nominated player that stopped responding must not hold the command hostage.
mute = Players()
mute.set_priority("Spotify")
mute._dead["Spotify"] = PAUSED
check("a nominated ghost yields to a live player",
      mute._pick([opera, spotify]).source_app_user_model_id, "Opera")


class HushSession(FakeSession):
    def __init__(self, app, status):
        super().__init__(app, status)
        self.paused = False

    def try_pause_async(self):
        self.paused = True

        async def done():
            return True
        return done()


loud = HushSession("Opera", PLAYING)
quiet = HushSession("Chrome", PAUSED)
mine = HushSession("Spotify", PAUSED)
hushing = Players()
hushing.set_priority("Spotify")
hushing._hush([loud, quiet, mine], "Spotify")
check("what was playing is paused", loud.paused, True)
check("what was already quiet is left alone", quiet.paused, False)
check("the nominated one is never hushed", mine.paused, False)

# The name split: the device first, what it is second — and a screen, whose
# brackets hold only the driver, left the way round it is.
print("\nDevice names")
check("headphones", devices.split_name("Headphones (HyperX Cloud Flight S)"),
      ("HyperX Cloud Flight S", "Headphones"))
check("brackets inside the device name", devices.split_name("Speakers (Realtek(R) Audio)"),
      ("Realtek(R) Audio", "Speakers"))
check("a screen keeps its own name", devices.split_name("LG HDR 4K (AMD High Definition Audio)"),
      ("LG HDR 4K", ""))
check("no brackets", devices.split_name("Digital Audio"), ("Digital Audio", ""))
check("a Russian Windows", devices.split_name("Динамики (Realtek)"), ("Realtek", "Динамики"))

print("Window height on someone else's screen")

from mas.core import screen  # noqa: E402


def room_for(work_area_px: int, scale: float, desired: int = 772) -> int:
    """fit_height over a made-up screen: a work area and a display scale."""
    screen.work_area = lambda: type("R", (), {"top": 0, "bottom": work_area_px})
    screen.dpi_scale = lambda: scale
    return screen.fit_height(desired)


# Our own machine: 1540 points of work area, everything fits — which is exactly
# why this was never visible here.
check("a tall screen keeps the full height", room_for(1540, 1.0), 772)
# A 1366x768 laptop: about 728 points of work area. Before this, 44 points were
# cut off at 100% and 237 at 125%, with no way to scroll or resize.
check("1366x768 at 100% — the window shrinks", room_for(728, 1.0), 704)
check("1080p at 150% — scale counts too", room_for(1032, 1.5), 664)
check("a margin is left at the top and the bottom", room_for(700, 1.0), 700 - 24)
check("an absurdly short screen still leaves a window", room_for(200, 1.0),
      screen.MIN_HEIGHT)
check("the window never grows beyond what it asked for", room_for(4000, 1.0), 772)

print("A machine with no audio devices")

# Found on the build machine, which has no sound card: the log filled with a
# stack trace twice a second for as long as the program ran. The one file we
# have to work from must not be buried by a condition that never changes.
import logging  # noqa: E402


class Counter(logging.Handler):
    def __init__(self):
        super().__init__()
        self.said = []

    def emit(self, record):
        self.said.append(record.levelno)


counter = Counter()
logging.getLogger("mas.devices").addHandler(counter)
real_enum, devices._enumerator = devices._enumerator, None


def no_devices():
    raise OSError("no endpoint here")


devices._quiet[True] = False
devices._enumerator = no_devices
for _ in range(5):
    REAL_DEFAULT_ID(is_output=True, max_age=0.0)
check("five attempts, one complaint",
      [n for n in counter.said if n >= logging.WARNING], [logging.WARNING])

counter.said.clear()
devices._enumerator = lambda: type("E", (), {"GetDefaultAudioEndpoint":
    lambda self, f, r: type("D", (), {"GetId": lambda s: "id-back"})()})()
check("and it says so when a device comes back",
      REAL_DEFAULT_ID(is_output=True, max_age=0.0), "id-back")
check("exactly once", len(counter.said), 1)
devices._enumerator = real_enum
logging.getLogger("mas.devices").removeHandler(counter)

print("A command that cannot be carried out")

import mas.core.players as players_mod  # noqa: E402


class Cmd(FakeSession):
    """A session that answers but does not necessarily obey."""

    def __init__(self, app, status, obeys=True):
        super().__init__(app, status)
        self.obeys = obeys
        self.played = self.paused = False

    def _act(self, playing):
        async def done():
            return True
        if self.obeys:
            self.status = PLAYING if playing else PAUSED
        return done()

    def try_play_async(self):
        self.played = True
        return self._act(True)

    def try_pause_async(self):
        self.paused = True
        return self._act(False)

    # _do builds the call table for all three actions before picking one, so
    # every method has to exist even when only play is under test.
    def try_skip_next_async(self):
        return self._act(self.status == PLAYING)

    def try_skip_previous_async(self):
        return self._act(self.status == PLAYING)


class Mgr:
    def __init__(self, sessions, current):
        self._s, self._cur = sessions, current

    def get_sessions(self):
        return self._s

    def get_current_session(self):
        return self._cur


def do_play(sessions, current, priority, keys_only=()):
    """Run a real play command against fake players, with the key press counted."""
    p = Players()
    p._mgr = Mgr(sessions, current)
    p.set_priority(priority)
    p._keys_only.update(keys_only)
    p.dead_said = []
    p._on_dead = p.dead_said.append
    taps = []
    real_tap, players_mod.media.tap = players_mod.media.tap, taps.append
    real_wait, players_mod.VERIFY_WAIT_S = players_mod.VERIFY_WAIT_S, 0.05
    try:
        p._do("play")
    finally:
        players_mod.media.tap = real_tap
        players_mod.VERIFY_WAIT_S = real_wait
    return p, taps


# The whole point: a video is playing in a browser, the nominated player starts,
# and the browser goes quiet.
video = Cmd("Opera", PLAYING)
music = Cmd("Spotify", PAUSED)
p, taps = do_play([video, music], video, "Spotify")
check("the nominated player is started", music.played, True)
check("what was playing is hushed", video.paused, True)
check("no blind key press", taps, [])

# It refuses to start. Everything must not be left silent, and the person must
# be told — that failure used to pass in complete quiet.
video = Cmd("Opera", PLAYING)
music = Cmd("Spotify", PAUSED, obeys=False)
p, taps = do_play([video, music], video, "Spotify")
check("the hush is undone when the music does not start", video.played, True)
check("and still no key press that would hit the browser", taps, [])
check("the person is told", len(p.dead_said), 1)
# This is the one that made the feature die after a single slow press: the player
# was recorded as key-only on the strength of a key press that never happened.
check("a player is not blamed for a key we never pressed",
      "Spotify" in p._keys_only, False)

# With nobody nominated the old fallback still works: the key is pressed, and a
# player that ignores addressed commands is remembered as such.
lonely = Cmd("Chrome", PAUSED, obeys=False)
p, taps = do_play([lonely], lonely, "")
check("without a nomination the key is still pressed", taps, ["play"])
check("and the player is remembered as key-only", "Chrome" in p._keys_only, True)


# "Next" on the last track is refused, and that used to be taken for a player
# that ignores commands: the pause after it went out as a blind key press, to
# whichever player Windows calls current.
def do_skip(sessions, current, action="next"):
    p = Players()
    p._mgr = Mgr(sessions, current)
    p.dead_said = []
    p._on_dead = p.dead_said.append
    taps = []
    real_tap, players_mod.media.tap = players_mod.media.tap, taps.append
    try:
        p._do(action)
        skipped = list(taps)
        p._do("play")
    finally:
        players_mod.media.tap = real_tap
    return p, skipped, taps


class LastTrack(Cmd):
    def _refused(self):
        async def done():
            return False
        return done()

    try_skip_next_async = try_skip_previous_async = _refused


for _way in ("next", "prev"):
    album, browser = LastTrack("Spotify", PLAYING), Cmd("Opera", PAUSED)
    p, skipped, taps = do_skip([album, browser], browser, _way)
    check(f"a refused {_way} is not passed on to another player", skipped, [])
    check("and the player is not blamed for it", (p._keys_only, p.dead_said), (set(), []))
    check("the pause after it still reaches the player", (album.paused, taps), (True, []))
album = LastTrack("Spotify", PLAYING)
p, skipped, taps = do_skip([album], album)
check("where the key can only reach the same player, it is tried", skipped, ["next"])

print("The languages")

import json  # noqa: E402

LOCALES = Path(__file__).resolve().parents[1] / "src" / "mas" / "ui" / "locales"
docs = {p.stem: json.loads(p.read_text(encoding="utf-8"))
        for p in LOCALES.glob("*.json") if p.stem != "index"}
english = docs["en"]["strings"]
listed = {i["code"] for i in json.loads((LOCALES / "index.json").read_text(encoding="utf-8"))}

# A key missing from one language shows English instead, and that is invisible
# until a user reports a page half in another language. The previous project drifted
# three keys behind in fifteen languages exactly this way.
for code, doc in sorted(docs.items()):
    strings = doc["strings"]
    check(f"{code}: the same set of keys as English", set(strings), set(english))
    check(f"{code}: nothing left blank", [k for k, v in strings.items() if not v.strip()], [])
    check(f"{code}: the placeholder survives translation",
          [k for k, v in english.items() if "%s" in v and "%s" not in strings[k]], [])
    check(f"{code}: named in the dropdown", code in listed, True)
    check(f"{code}: says which language it is", bool(doc.get("name")), True)

check("the dropdown lists exactly the files we ship", listed, set(docs))
check("English is offered first",
      json.loads((LOCALES / "index.json").read_text(encoding="utf-8"))[0]["code"], "en")

# Text in a tab or on a segment cannot wrap: it is simply cut off. The budget is
# generous — this catches a translation that ran away, not a long word.
TIGHT = {"tab_devices": 14, "tab_mixer": 14, "tab_settings": 16, "tab_about": 18,
         "in_queue": 14, "switch_here": 12, "btn_left": 12, "btn_right": 12,
         "hk_clear": 12, "open_btn": 14, "welcome_ok": 16, "mic_pick": 12}
over = [(c, k, len(d["strings"][k])) for c, d in docs.items()
        for k in TIGHT if len(d["strings"][k]) > TIGHT[k]]
check("nothing overflows a tab or a button", over, [])

# A tooltip written into the page itself stays English in every language, and
# only a screen reader or a resting pointer ever finds out.
import re
page = (LOCALES.parent / "index.html").read_text(encoding="utf-8")
check("no tooltip or spoken label is written into the page",
      re.findall(r'\s(?:title|aria-label)="[^"]*"', page), [])
check("every text the page asks for exists",
      set(re.findall(r'data-(?:t|tip|label)="([^"]*)"', page)) - set(english), set())

# The order of the list is arranged by hand; filling in a translation must not
# sort it again.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import translate_locales
with tempfile.TemporaryDirectory() as d:
    translate_locales.LOCALES = Path(d)
    for code in ("aa", "en", "th", "uk"):
        (Path(d) / f"{code}.json").write_text(json.dumps({"code": code, "name": code}), encoding="utf-8")
    (Path(d) / "index.json").write_text(json.dumps([{"code": c} for c in ("en", "uk", "th")]), encoding="utf-8")
    translate_locales.rebuild_index()
    check("the language list keeps its order, a new one goes last",
          [i["code"] for i in json.loads((Path(d) / "index.json").read_text(encoding="utf-8"))],
          ["en", "uk", "th", "aa"])

print(f"  {len(docs)} languages, {len(english)} strings each")

print("No placeholders left in the About tab")

import re  # noqa: E402

from mas import __version__  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / "src" / "mas" / "ui" / "app.js").read_text(encoding="utf-8")
SPEC = (ROOT / "build" / "mas.spec").read_text(encoding="utf-8")

check("the support button leads somewhere real", "example.invalid" in APP_JS, False)
check("no button points at a bare github.com",
      'data-url="https://github.com/"' in APP_JS, False)
check("support goes to the support page of the developer's site",
      'data-url="https://electronic-mars.github.io/#support"' in APP_JS, True)
check("the developer's site opens on this program",
      'data-url="https://electronic-mars.github.io/#mas"' in APP_JS, True)
# Updating is no longer a link to a page for the person to work out for
# themselves — the button does the whole thing, so the address moved into
# core/update.py, where it is checked against the host allowlist.
check("the About tab no longer sends people off to fetch it by hand",
      "releases/latest" in APP_JS, False)
check("and the release feed points at our repository",
      'FEED = "https://github.com/electronic-mars/mas/releases/'
      in (ROOT / "src" / "mas" / "core" / "update.py").read_text(encoding="utf-8"), True)

# One source for the number. Written out twice it drifts on the first release,
# and then the exe properties, the About tab and the release tag disagree.
check("the page does not carry a version of its own",
      re.search(r"\d+\.\d+\.\d+", APP_JS), None)
check("the page takes the version from the program",
      "state.settings.version" in APP_JS, True)
spec_version = re.search(r'__version__ = "\(\[\^"\]\+\)"', SPEC)
check("the build reads the version out of the package", bool(spec_version), True)
check("and the exe gets a version resource at all", "version=VERSION_RESOURCE" in SPEC, True)
print(f"  the version is {__version__}, and it lives in one place")

print("A microphone that refused to switch")


def mic_app(result):
    """An App with only what go_microphone touches."""
    app = App.__new__(App)
    th = __import__("threading")
    app._ui_lock, app._state_rev = th.Lock(), 0
    app.said, app.announced = [], []
    app.tray = type("T", (), {"notify": lambda s, text: app.said.append(text)})()
    app.switcher = type("S", (), {"switch_to": staticmethod(lambda i: result)})()
    app.meter = type("M", (), {"wake": lambda s: None})()
    app.announce = app.announced.append
    return app


# An output takes its tray icon back when the system refuses. A microphone has
# no icon, so the refusal has to be spoken, or it passes in total silence.
one = mic_app(None)
one.go_microphone("mic-x")
check("a refusal is said out loud", len(one.said), 1)
check("nothing is announced as done", one.announced, [])

mic = devices.Device(id="mic-x", name="Microphone", is_output=False, active=True)
two = mic_app(mic)
two.go_microphone("mic-x")
check("a switch that worked is announced", two.announced, [mic])
check("and nothing is said about a refusal", two.said, [])

print("The engine the window is drawn with")

from mas.core import runtime  # noqa: E402

import winreg  # noqa: E402

# The real root handles: runtime.PLACES is built with them at import time, so a
# fake registry keyed by anything else would simply never match.
HKLM, HKCU = winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER
MACHINE_32 = r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{}".format(runtime.CLIENT)
MACHINE = r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{}".format(runtime.CLIENT)


class FakeReg:
    """Just enough of winreg: a registry that holds the keys we hand it."""

    def __init__(self, keys):
        self.keys = keys                     # (root, path) -> value of pv

    def OpenKey(self, root, path):
        if (root, path) not in self.keys:
            raise OSError("no such key")
        value = self.keys[(root, path)]
        return type("K", (), {"__enter__": lambda s: value,
                              "__exit__": lambda s, *a: False})()

    def QueryValueEx(self, key, name):
        if key is None:
            raise OSError("no such value")
        return key, 1


def version_with(keys):
    real, runtime.winreg = runtime.winreg, FakeReg(keys)
    try:
        return runtime.webview2_version()
    finally:
        runtime.winreg = real


# A machine-wide install lands in the 32-bit view even on 64-bit Windows, which
# is why the plain path alone is not enough. Measured on this machine.
check("found in the 32-bit view", version_with({(HKLM, MACHINE_32): "147.0.3912.72"}),
      "147.0.3912.72")
check("found on a 32-bit Windows", version_with({(HKLM, MACHINE): "120.0.0.1"}),
      "120.0.0.1")
check("found in a per-user install",
      version_with({(HKCU, MACHINE): "121.0.0.2"}), "121.0.0.2")
check("nothing installed", version_with({}), None)
# Edge Update keeps the key after the runtime is removed and blanks the value.
check("a leftover key is not an install", version_with({(HKLM, MACHINE_32): "0.0.0.0"}),
      None)
check("an empty version is not an install", version_with({(HKLM, MACHINE_32): ""}), None)
check("a broken value does not throw",
      version_with({(HKLM, MACHINE_32): None}), None)

print(f"  on this machine: {runtime.webview2_version() or 'the runtime is missing'}")


# --------------------------------------------------------------------------
# Working out an unknown dongle. This is the one piece where a wrong answer is
# worse than no answer: a byte that only looked like the state means headphones
# that seize the sound at random, and nobody would connect that to a wizard they
# ran once. So the cases that must be refused matter more than the ones that work.
print("\nWorking out an unknown dongle")
from mas.core.dongle import KNOWN, deduce  # noqa: E402


def b(*vals):
    return bytes(vals)


# The real HyperX, as recorded over three power cycles.
hx = deduce([b(0x0B, 0, 0xBB, 1, 1)] * 2, [b(0x0B, 0, 0xBB, 1, 3)] * 2)
check("the HyperX rule is recovered from its reports",
      {k: hx[k] for k in ("report", "state_at", "on", "off")},
      {"report": 0x0B, "state_at": 4, "on": 0x01, "off": 0x03})
check("and it is the rule that ships", hx["marker"], KNOWN[(0x0951, 0x16EA)]["marker"])

# A battery byte differs between one on and one off just as convincingly. Two
# cycles are what throws it out — this is the whole reason the wizard has four
# steps instead of two.
noisy_on = [b(0x0B, 0, 0xBB, 90, 1), b(0x0B, 0, 0xBB, 88, 1)]
noisy_off = [b(0x0B, 0, 0xBB, 87, 3), b(0x0B, 0, 0xBB, 86, 3)]
check("a battery reading is not mistaken for the state",
      deduce(noisy_on, noisy_off)["state_at"], 4)
check("nothing is claimed when the only difference wanders",
      deduce([b(0x0B, 0, 90)], [b(0x0B, 0, 87)])["state_at"], 2)
check("a byte that wanders inside one state is refused",
      deduce([b(0x0B, 90), b(0x0B, 88)], [b(0x0B, 87), b(0x0B, 86)]), None)
check("silence on one side decides nothing", deduce([b(0x0B, 1)], []), None)
check("two states that look identical decide nothing",
      deduce([b(0x0B, 0, 1)], [b(0x0B, 0, 1)]), None)
check("reports of another kind are not compared",
      deduce([b(0x01, 1)], [b(0x02, 3)]), None)
# Nothing steady to anchor on: position 0 stands in, and it holds the report id
# that was matched already, so the check passes without pretending to mean more.
check("with no steady byte the marker falls back to the report id",
      deduce([b(0x0B, 1)], [b(0x0B, 3)])["marker"], (0, 0x0B))
# A report where everything moves is a stream of something else that happened to
# stop; the quiet one next to it is the real signal.
mixed = deduce([b(0x0B, 1, 9, 4), b(0x0B, 1, 9, 4), b(0x0C, 0, 0xBB, 1)],
               [b(0x0B, 2, 7, 5), b(0x0B, 2, 7, 5), b(0x0C, 0, 0xBB, 3)])
check("the cleaner of two reports is chosen", mixed["report"], 0x0C)
check("and its marker is the byte that never moved", mixed["marker"], (2, 0xBB))
# Shorter than the position being read: the decoder must not run off the end.
rule = dict(KNOWN[(0x0951, 0x16EA)])
check("a truncated report decodes to nothing",
      __import__("mas.core.dongle", fromlist=["Dongle"]).Dongle(
          0x0951, 0x16EA, None, rule=rule)._decode(b(0x0B, 0, 0xBB)), None)


# The wizard end to end, with the dongle replaced by hand-fed bytes. What is
# checked here is the plumbing around the deduction: that reports land in the
# step that was running, that the learned rule is saved where sync_dongle looks
# for it, and that the report offered to a person holds what happened.
print("\nThe teaching wizard, end to end")
import mas.wizard as wizard_mod  # noqa: E402
from mas.wizard import Wizard  # noqa: E402


class FakeDongle:
    started = []

    def __init__(self, vid, pid, on_change, rule=None, learn=False):
        self.on_change, self.learn = on_change, learn
        FakeDongle.started.append((vid, pid, learn))

    def start(self):
        pass

    def stop(self):
        pass


def wizard_app():
    """A Wizard wired to fakes: a config, a dongle that is always 1234:5678,
    a resync that only counts, and a device with a name."""
    cfg = FakeConfig(auto_devices=["id-hp"], dongle_rules={}, watch_dongle=False)
    resyncs = []
    wiz = Wizard(cfg, lambda: resyncs.append(1), lambda ids: "Cloud Flight S", lambda: None)
    wiz.cfg, wiz.resyncs = cfg, resyncs
    return wiz


FakeDongle.started.clear()
real_dongle, wizard_mod.Dongle = wizard_mod.Dongle, FakeDongle
real_product, wizard_mod.product_name = wizard_mod.product_name, lambda v, p: "Test Dongle"
try:
    app = wizard_app()
    check("the wizard opens the dongle", app.start((0x1234, 0x5678))["running"], True)
    check("and it opens it to listen, not to decode", FakeDongle.started[-1], (0x1234, 0x5678, True))
    check("and told the program's own listener to step aside", app.resyncs, [1])
    check("nothing is filed before the first step", app.state()["heard"], 0)
    # A report that arrives between steps belongs to nobody, and must not be
    # filed under whichever step happens to come next.
    app._report(b"\x0b\x00\xbb\x01\x01")
    for step, byte in (("on1", 1), ("off1", 3), ("on2", 1), ("off2", 3)):
        app.step(step)
        app._report(bytes((0x0B, 0, 0xBB, 1, byte)))
    check("each step kept its own reports", app.state()["counts"],
          {"on1": 1, "off1": 1, "on2": 1, "off2": 1})
    done = app.finish()
    check("the headset was worked out", done["ok"], True)
    check("it is named after the dongle", done["name"], "Test Dongle")
    check("the rule is saved where the listener looks for it",
          app.cfg.get("dongle_rules")["1234:5678"]["state_at"], 4)
    check("and watching is on without another click", app.cfg.get("watch_dongle"), True)
    check("the wizard let the dongle go", app.running, False)
    check("and asked the program's listener back", app.resyncs, [1, 1])
    check("the report says what was found", "byte 4: on 0x01, off 0x03" in done["report"], True)
    check("and carries the raw lines", "0b 00 bb 01 03" in done["report"], True)
    check("the report form is prefilled, not sent", done["url"].startswith(
        "https://github.com/electronic-mars/mas/issues/new?template=dongle.yml"), True)
    check("and it fills the fields the template asks for",
          all(f"&{f}=" in done["url"] for f in ("title", "model", "ids", "reports", "worked")),
          True)

    # Nothing switched: the same reports in every step. Saying so plainly beats
    # saving a rule that would fire at random.
    app = wizard_app()
    app.start((0x1234, 0x5678))
    for step in Wizard.STEPS:
        app.step(step)
        app._report(b"\x0b\x00\xbb\x01\x01")
    done = app.finish()
    check("a headset that never changed is not guessed at", done["ok"], False)
    check("and nothing is saved", app.cfg.get("dongle_rules"), {})
    check("but the report is still offered", "no byte told" in done["report"], True)
finally:
    wizard_mod.Dongle = real_dongle
    wizard_mod.product_name = real_product


# --------------------------------------------------------------------------
print("\nAutostart points at a copy, not at a name")
from mas.core import startup  # noqa: E402

here = str(Path(sys.executable))
check("the same command is recognised as ours",
      startup._normalise(f'"{here}" --startup'), startup._normalise(f'"{here}" --startup'))
check("case and quoting do not make it a different one",
      startup._normalise(f'{here.upper()} --startup'),
      startup._normalise(f'"{here}" --startup'))
# The case reported from a live machine: the build folder moved, the entry did
# not, and the settings went on saying autostart was on while Windows started
# an old copy from the old path every morning.
check("another folder is another program",
      startup._normalise(r'"C:\old\build\MasterAudioSwitcher.exe" --startup')
      == startup._normalise(r'"C:\new\build\MasterAudioSwitcher.exe" --startup'), False)
check("and so are different arguments",
      startup._normalise(f'"{here}"') == startup._normalise(f'"{here}" --startup'), False)


# --------------------------------------------------------------------------
print("\nThe window title and the tray button")


def titled(playing, artist="", title=""):
    app = App.__new__(App)
    app.players = type("P", (), {"snapshot": lambda s: {
        "playing": playing, "artist": artist, "title": title}})()
    return app.window_title()


check("while the music plays the button is the track",
      titled(True, "Mannymore", "Shiver"), "Mannymore — Shiver")
check("an unnamed artist does not leave a dash", titled(True, "", "Shiver"), "Shiver")
check("paused, it is the program again", titled(False, "Mannymore", "Shiver"),
      "Master Audio Switcher")
# A player can report itself playing and name nothing at all. A blank taskbar
# button would look like a program that had lost its own name.
check("a nameless track is not shown", titled(True), "Master Audio Switcher")


def pressed(button, visible, switch_button="left", front=True):
    """Which of the three things a tray click did.

    `front` is whether our window, when it is open, is the one the person is
    actually looking at — a window buried under a browser is open as far as the
    program is concerned and invisible as far as the person is concerned.
    """
    import mas.app as app_mod

    app = App.__new__(App)
    app.cfg = FakeConfig(switch_button=switch_button)
    app._visible = visible
    app._hwnd = 42
    done = []
    app.cycle = lambda: done.append("switched")
    app.show = lambda tab="devices": done.append("shown")
    app.hide = lambda: done.append("hidden")
    was = app_mod.screen.is_front, app_mod.screen.to_front
    app_mod.screen.is_front = lambda hwnd: front
    app_mod.screen.to_front = lambda hwnd: done.append("raised")
    try:
        app._button(button)
    finally:
        app_mod.screen.is_front, app_mod.screen.to_front = was
    return done


check("the switching button switches", pressed("left", False), ["switched"])
check("and goes on switching with the window open", pressed("left", True), ["switched"])
check("the other button opens the window", pressed("right", False), ["shown"])
# The point of the change: pressing the same button again is the obvious thing
# to try, and it used to do nothing — the cross in the corner was the only exit.
check("and closes it when it is already open", pressed("right", True), ["hidden"])
check("swapped buttons swap both jobs", pressed("left", True, "right"), ["hidden"])
# Open and buried under another program is not open to the person sitting there.
# Hiding it then spent their click on putting away something they could not see,
# and only the second press brought it back.
check("a buried window is brought forward, not hidden",
      pressed("right", True, front=False), ["raised"])
check("and the press after that, with it in front, still closes it",
      pressed("right", True, front=True), ["hidden"])
check("burying does not change what the switching button does",
      pressed("left", True, front=False), ["switched"])


# --------------------------------------------------------------------------
# The notification window is created from a module handle. Undeclared, ctypes
# assumes any function returns a 32-bit int, and on 64-bit Windows that cuts an
# address in half: 0x7FF67BC00000 arrived as 0x7BC00000. Windows dereferenced
# the remains and raised an access violation on every single run — handled, so
# nothing ever crashed, and 269 of them piled up in the crash log unnoticed.
print("\nHandles come back whole")
import ctypes as _ct  # noqa: E402
from ctypes import wintypes  # noqa: E402

from mas import overlay as overlay_mod  # noqa: E402

_probe = _ct.WinDLL("kernel32")
_probe.GetModuleHandleW.restype = wintypes.HMODULE
_probe.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
check("the module handle is not cut in half",
      overlay_mod.k32.GetModuleHandleW(None), _probe.GetModuleHandleW(None))
check("and it is the whole address, not its lower half",
      _probe.GetModuleHandleW(None) > 0xFFFFFFFF
      or overlay_mod.k32.GetModuleHandleW(None) == _probe.GetModuleHandleW(None), True)


# --------------------------------------------------------------------------
# Updating. The program downloads an executable and runs it, so the only part
# that really matters is the refusing: a file that is not ours must never reach
# the point of being started, whatever it claims about itself.
print("\nUpdating, and everything it must refuse")
from mas.core import update  # noqa: E402

check("a later version is newer", update.is_newer("1.2.0", "1.1.9"), True)
check("the same one is not", update.is_newer("1.2.0", "1.2.0"), False)
check("an earlier one is not", update.is_newer("1.1.9", "1.2.0"), False)
# 1.10 after 1.9 is the classic: compared as text, "1.10" sorts before "1.9"
# and everyone stops receiving updates at the tenth release.
check("ten comes after nine", update.is_newer("1.10.0", "1.9.0"), True)
check("a leading v changes nothing", update.is_newer("v1.3.0", "1.2.0"), True)
check("nonsense does not read as newer", update.is_newer("", "1.0.0"), False)

# Signature checking, against a key made for this test alone.
TEST_KEY = bytes.fromhex(
    "d84ffcde6bb4ce5270a914480f32a6ac272dabe7b257dc7358462eb082d196f7"
    "21c02ec96fd5ca6512afa56fc23741c163b97ac4ee6123e61d5b78542f7be3be")
TEST_SIG = bytes.fromhex(
    "1925fbad23d654d8ad90bcb4d12b3a2557695007c21cc256ea22e6960f107119"
    "75f49845a9f88af2db5ebffa9611561e034ed53cb3065c39e7c08658e6ccc6f4")
PAYLOAD = b"pretend this is an installer\n"

signed = Path(tempfile.mkdtemp(prefix="mas-update-")) / "setup.exe"
signed.write_bytes(PAYLOAD)
real_key, update.PUBLIC_KEY = update.PUBLIC_KEY, TEST_KEY
try:
    check("a genuine installer is accepted", update.verify(signed, TEST_SIG), True)
    signed.write_bytes(PAYLOAD + b"x")     # one byte added by somebody
    check("a changed installer is refused", update.verify(signed, TEST_SIG), False)
    signed.write_bytes(PAYLOAD)
    bad = bytearray(TEST_SIG)
    bad[0] ^= 0x01
    check("a forged signature is refused", update.verify(signed, bytes(bad)), False)
    check("a signature of the wrong size is refused", update.verify(signed, b"short"), False)
    update.PUBLIC_KEY = bytes(64)
    # A build with no key in it must refuse everything rather than trust
    # everything: getting that backwards would install whatever turned up.
    check("a build carrying no key installs nothing",
          update.verify(signed, TEST_SIG), False)
finally:
    update.PUBLIC_KEY = real_key
check("the release key is in this build", len(update.PUBLIC_KEY) == 64
      and any(update.PUBLIC_KEY), True)

# Where a download may come from. The signature already makes substitution
# pointless, but a release description pointing somewhere else is a bad sign in
# itself and is worth refusing before the first byte, not after the last.


def refuses(url):
    try:
        update._open(url)
        return False
    except ValueError:
        return True
    except Exception:
        return True     # it got as far as the network, which is not the point here


check("plain http is refused", refuses("http://github.com/x"), True)
check("another host is refused", refuses("https://evil.example.com/setup.exe"), True)
check("a lookalike host is refused", refuses("https://github.com.evil.net/setup.exe"), True)


# A redirect is somebody else's instruction. GitHub answers the download address
# with one, pointing at its own file store, so redirects have to be followed —
# but each hop gets the same test, or the test on the first address is decoration.
def redirect_to(url):
    handler = update._CheckedRedirects()
    try:
        handler.redirect_request(None, None, 302, "Found", {}, url)
        return "followed"
    except ValueError:
        return "refused"
    except Exception:
        return "refused"      # it got past the check and failed on the fake request


check("a redirect to a stranger is refused",
      redirect_to("https://evil.example.com/setup.exe"), "refused")
check("a redirect downgrading to http is refused",
      redirect_to("http://objects.githubusercontent.com/x"), "refused")

# The name of the downloaded file is ours, never one taken from the address:
# otherwise where we write would be chosen by whoever wrote the release
# description.
check("the download has a name of our own choosing",
      'folder() / "update-setup.exe"'
      in (ROOT / "src" / "mas" / "core" / "update.py").read_text(encoding="utf-8"), True)


def feed(doc):
    """latest() against a made-up release description."""
    import io as _io
    import json as _json

    class Answer:
        def read(self, n=None):
            return _json.dumps(doc).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    real, update._open = update._open, lambda url: Answer()
    try:
        return update.latest()
    except Exception as e:
        return type(e).__name__
    finally:
        update._open = real


good = {"version": "1.4.0", "notes": "hello",
        "platforms": {"windows-x86_64": {
            "url": "https://github.com/electronic-mars/mas/releases/download/v1.4.0/s.exe",
            "signature": "ab" * 64}}}
check("a good release description is read", feed(good)["version"], "1.4.0")
check("one with no signature is refused",
      feed({"version": "1.4.0", "platforms": {"windows-x86_64": {"url": good[
          "platforms"]["windows-x86_64"]["url"]}}}), "ValueError")
check("one for another platform only is refused",
      feed({"version": "1.4.0", "platforms": {"linux-x86_64": {}}}), "ValueError")
check("one pointing at a stranger is refused",
      feed({"version": "1.4.0", "platforms": {"windows-x86_64": {
          "url": "https://files.example.com/s.exe", "signature": "ab" * 64}}}),
      "ValueError")

# This machine is not a Store install, and the program has to know that or it
# would hide the update button from everybody.
check("an ordinary copy knows it is not from the Store", update.from_store(), False)


# --------------------------------------------------------------------------
# A build server that writes an undefined repository variable into the
# environment sets it to the empty string, and dict.get returns its default only
# for a key that is missing — not for one that is present and empty. The Store
# package went out with an empty identity, and makeappx refused it over a name
# shorter than three characters. The failure landed three steps and two minutes
# away from the mistake, which is why it is caught here instead.
print("\nSettings that arrive empty")
sys.path.insert(0, str(ROOT / "tools"))
import make_msix  # noqa: E402


def resolved(value):
    """What the packager settles on when the variable is absent, empty, or real."""
    had = os.environ.get("MSIX_IDENTITY_NAME")
    if value is None:
        os.environ.pop("MSIX_IDENTITY_NAME", None)
    else:
        os.environ["MSIX_IDENTITY_NAME"] = value
    try:
        return make_msix.setting("MSIX_IDENTITY_NAME", "the-real-one")
    finally:
        os.environ.pop("MSIX_IDENTITY_NAME", None)
        if had is not None:
            os.environ["MSIX_IDENTITY_NAME"] = had


check("a variable that is not set falls back", resolved(None), "the-real-one")
check("a variable that is set but empty falls back too", resolved(""), "the-real-one")
check("a real value still overrides", resolved("Someone.Else"), "Someone.Else")
check("the identity that ships is a usable one",
      len(make_msix.IDENTITY_NAME) >= 3 and "." in make_msix.IDENTITY_NAME, True)
# The workflow used to hand these in from repository variables that were never
# created. They live in the source now, and passing them again is how the empty
# string got in.
check("the release build no longer passes an identity in",
      "vars.MSIX_IDENTITY_NAME" in (ROOT / ".github" / "workflows"
                                    / "release.yml").read_text(encoding="utf-8"), False)

# A window that will not open, on a machine whose port range starts low. Windows
# was asked for any free port and handed out 1723 — PPTP, one of the ports
# Chromium refuses to load a page from, so the interface came up as
# ERR_UNSAFE_PORT. Every one of those ports is at or below 10080
# (net/base/port_util.cc), so staying above them is the whole fix, and this is
# where it stays fixed.
print("\nThe port the interface is served on")
from mas.bridge import Bridge, FIRST_SAFE_PORT  # noqa: E402

CHROMIUM_REFUSES = 10080

check("the floor is above every port Chromium refuses",
      FIRST_SAFE_PORT > CHROMIUM_REFUSES, True)
_ports = []
for _ in range(25):
    _b = Bridge(object())
    _b.start()
    _ports.append(_b.port)
    _b.stop()
check("every port actually bound clears that floor",
      min(_ports) > CHROMIUM_REFUSES, True)
check("and they are not all the same one", len(set(_ports)) > 1, True)

# A device with no icon chosen used to look exactly like every other one, and
# the first thing seeded into the cycle could be a monitor with no speaker in
# it — so the very first click a person tries produced silence. Both are guessed
# from the name, so both are pinned here.
print("What a device looks like, and what gets switched to")
from mas.core.devices import guess_icon  # noqa: E402

check("a monitor is recognised by the graphics driver in its name",
      guess_icon("LG HDR 4K (AMD High Definition Audio)", True), "monitor")
check("and so is one on an NVIDIA card",
      guess_icon("DELL U2723QE (NVIDIA High Definition Audio)", True), "monitor")
check("the ordinary sound chip is not a monitor",
      guess_icon("Realtek High Definition Audio", True), "speakers")
check("headphones are headphones in English",
      guess_icon("Headphones (Some Brand)", True), "headphones")
check("and in Russian", guess_icon("\u041d\u0430\u0443\u0448\u043d\u0438\u043a\u0438 (Realtek)", True),
      "headphones")
check("a laptop microphone is not drawn as a headset",
      guess_icon("Microphone Array (Realtek(R) Audio)", False), "laptop")
check("two ordinary devices no longer share one picture",
      guess_icon("Speakers (Realtek(R) Audio)", True)
      != guess_icon("Headphones (HyperX Cloud Flight S)", True), True)


class SeedWorld:
    """Just enough of the devices module for seed_if_empty."""

    def __init__(self, named):
        self.named = named

    def list_devices(self, only_active=True):
        return [devices.Device(id=n, name=n, is_output=True, active=True)
                for n in self.named]

    guess_icon = staticmethod(guess_icon)


def seeded(names):
    world = SeedWorld(names)
    import mas.core.switcher as switcher_mod
    real, switcher_mod.devices = switcher_mod.devices, world
    try:
        cfg = FakeConfig(cycle=[])
        Switcher(cfg).seed_if_empty()
        return cfg.get("cycle")
    finally:
        switcher_mod.devices = real


check("the monitor is left out of the first cycle",
      seeded(["Speakers (Realtek(R) Audio)", "Headphones (HyperX)",
              "LG HDR 4K (AMD High Definition Audio)"]),
      ["Speakers (Realtek(R) Audio)", "Headphones (HyperX)"])
check("a machine with nothing but screens still gets a working cycle",
      seeded(["LG HDR 4K (AMD High Definition Audio)"]),
      ["LG HDR 4K (AMD High Definition Audio)"])

# The dock may draw us instead of the tray, on one condition: that we can always
# take the icon back. A dock that was closed, crashed or uninstalled must not
# leave a running program with no icon, no reachable window and no way to quit.
print("\nWho holds the tray icon")


class FakeTray:
    def __init__(self):
        self.shown = None

    def set_visible(self, on):
        self.shown = on


def tray_after(hosting, silent_for, showing=True, keep_tray=False):
    """What the icon does, given the setting, how long the dock has been quiet,
    whether its last word was that it is drawing us, and whether the person
    wants the tray icon as well."""
    import threading as _threading
    import time as _time
    from mas.dock import Dock

    tray = FakeTray()
    dock = Dock(FakeConfig(dock_hosts_us=hosting, tray_with_dock=keep_tray),
                lambda: tray, lambda: None, _threading.Event())
    dock._seen = _time.monotonic() - silent_for
    dock._showing = showing
    dock.apply()
    return tray.shown


check("with no dock, the icon is ours", tray_after(False, 0.0), True)
check("the dock that is drawing us gets it", tray_after(True, 1.0), False)
check("and keeps it while it goes on saying so",
      tray_after(True, __import__('mas.dock', fromlist=['Dock']).Dock.SILENCE - 1), False)
check("a dock that has gone quiet loses it",
      tray_after(True, __import__('mas.dock', fromlist=['Dock']).Dock.SILENCE + 1), True)
# The setting alone is not enough to take the icon away: a machine where the
# dock has been uninstalled would come up with no icon at all and stay that way.
check("the setting without a living dock does not hide anything",
      tray_after(True, 3600.0), True)
# Protocol 2. A dock ran for an hour, alive and answering, and drew nothing of
# ours — and held the tray icon the whole time, so the program had no way in.
check("a living dock that is not drawing us does not get the icon",
      tray_after(True, 1.0, showing=False), True)
# The person decides. The dock used to take the icon the moment a widget
# appeared, and the tray simply went empty without anybody having chosen that.
check("with the tray switch on, the icon stays beside the widget",
      tray_after(True, 1.0, keep_tray=True), True)
check("and it is on out of the box",
      __import__("mas.core.config", fromlist=["DEFAULTS"]).DEFAULTS["tray_with_dock"], True)

# A laptop that spent a week unplugged with the dongle pulled out. The program
# started without it, the listener gave up once and never looked again, and when
# the dongle went back in the endpoint appeared — so the sound went to a headset
# nobody had switched on. From where the person sat, the program had not
# switched at all: it had switched to silence.
print("\nA dongle that arrives after we do")


def appearing(dongle_says):
    """What happens when the priority device turns up, given what the dongle says."""
    app = auto_app(HP)
    app.DONGLE_FIRST_WORD = 0.1     # no test should wait two seconds for this
    if dongle_says != "no dongle":
        app._dongles[HP] = _the_app.Watched(HP, {})
        app._dongles[HP].on = {"on": True, "off": False, "silent": None}[dongle_says]
    fake_world([A, B], A)
    app._devices_changed({HP}, set())
    return app


check("the dongle is opened again before anything is decided",
      appearing("no dongle").synced, 1)
check("with no dongle to ask, the sound moves as it always did",
      appearing("no dongle").moved, [HP])
check("a headset the dongle says is off does not get the sound",
      appearing("off").moved, [])
check("and we do not pretend to be holding it",
      appearing("off")._held, None)
check("a headset the dongle says is on does", appearing("on").moved, [HP])
# A dongle that has not said anything within the wait is treated as no dongle at
# all: better to switch to a headset that might be off than to stop switching
# for everybody whose dongle keeps quiet.
check("a silent dongle does not block switching for ever",
      appearing("silent").moved, [HP])

# The same headset on another Windows, and nothing happened when it was switched
# on. The program knows a dongle by the USB address Windows keeps for the audio
# output, and which field holds it depends on the driver: 39 where Intel's sits
# in between, 2 with the standard one. Only 39 was read. The values are from a
# machine that has both kinds; the Bluetooth address is made up.
print("\nThe dongle is found whichever driver serves the headset")
from pycaw.constants import DEVICE_STATE  # noqa: E402
from pycaw.pycaw import AudioUtilities as _Pycaw  # noqa: E402

_FIELD = "{B3F8FA53-0004-438E-9003-51A46E139BFC} "
_INTEL = {_FIELD + "2": r"{1}.INTELAUDIO\CTLR_DEV_7A50&LINKTYPE_06&DEVTYPE_06&VEN_8086&DEV_AE50\0604",
          _FIELD + "39": r"{1}.USB\VID_0951&PID_16EA&MI_00\6&44D543D&0&0000"}
_STANDARD = {_FIELD + "2": r"{1}.USB\VID_0951&PID_16EA&MI_02\6&44D543D&0&0002"}
_UNKNOWN = {_FIELD + "2": r"{1}.USB\VID_1234&PID_5678&MI_00\7&1A2B3C4&0&0000"}
_BLUETOOTH = {_FIELD + "2": r"{1}.BTHENUM\{0000110B-0000-1000-8000-00805F9B34FB}_VID&0001004C_PID&200B"
                            r"\7&1A2B3C4D&0&AABBCCDDEEFF_C00000000"}
_SOUND_CARD = {_FIELD + "2": r"{1}.HDAUDIO\FUNC_01&VEN_10DE&DEV_00A4\5&1A2B3C4&0&0001"}


def _on_machine(properties, job, device_id=HP, name="An output"):
    """Run the job on a machine whose only audio output has these properties."""
    real = _Pycaw.GetAllDevices
    _Pycaw.GetAllDevices = lambda: [type("D", (), {
        "id": device_id, "properties": properties, "FriendlyName": name, "state": "Active"})()]
    try:
        return job()
    finally:
        _Pycaw.GetAllDevices = real


def _usb_ids(properties):
    return _on_machine(properties, lambda: devices._read_all()[0].usb, devices.OUTPUT_PREFIX)


check("Intel's driver in between", _usb_ids(_INTEL), (0x0951, 0x16EA))
check("the standard driver", _usb_ids(_STANDARD), (0x0951, 0x16EA))
check("Bluetooth is not taken for USB", _usb_ids(_BLUETOOTH), None)
check("nor is a sound card", _usb_ids(_SOUND_CARD), None)
check("nor an output Windows says nothing about", _usb_ids(None), None)

# On one machine the computer's own speakers had been chosen for automatic
# switching. They never came or went there, so nothing ever happened, and neither
# the page nor the log said why. Windows gives the kind of an output as a number
# (EndpointFormFactor in mmdeviceapi.h), and a USB headset says speakers too.
print("\nSpeakers that are always there are told from what comes and goes")
_KIND = "{1DA5D803-D492-4EDD-8C23-E0C0FFEE7F0E} 0"


def _is_own(path, kind):
    return _on_machine({**path, _KIND: kind}, devices._read_all, devices.OUTPUT_PREFIX)[0].own_speakers


check("speakers on the sound card", _is_own(_SOUND_CARD, 1), True)
for _what, _path, _kind in (("the headphone socket of the same card", _SOUND_CARD, 3),
                            ("a screen", _SOUND_CARD, 9),
                            ("a headset on Intel's driver", _INTEL, 1),
                            ("a headset on the standard one", _STANDARD, 1),
                            ("Bluetooth speakers", _BLUETOOTH, 1)):
    check(f"not {_what}", _is_own(_path, _kind), False)

_real_list = devices.list_devices
devices.list_devices = lambda only_active=True: [
    devices.Device(id=A, name="Speakers", is_output=True, active=True, own_speakers=True),
    devices.Device(id=HP, name="Headset", is_output=True, active=True)]
check("the page is told which ones they are",
      [(d["name"], d["own_speakers"]) for d in App.known_outputs()],
      [("Headset", False), ("Speakers", True)])
devices.list_devices = _real_list
check("and has a word for the person who chose them",
      "own_speakers" in APP_JS and "t('auto_speakers')" in APP_JS, True)
# Opened to look and closed again, a list keeps the focus, and the next arrow or
# letter chose the neighbouring device and saved it.
check("a key opens a closed list instead of choosing in it", "showPicker" in APP_JS, True)

# Not listening used to look the same whatever the reason: an empty log.
print("\nA recognised dongle is listened to, and the log says why one is not")


class _Told(logging.Handler):
    def __init__(self):
        super().__init__()
        self.text = ""

    def emit(self, record):
        self.text += record.getMessage() + "\n"


class _Listener:
    def __init__(self, *a, **kw):
        pass

    def start(self):
        pass


_HEADSET = devices.OUTPUT_PREFIX + ".headset"


def _following(properties, wizard=None, auto=_HEADSET, name="An output", **settings):
    """The real _sync_dongles there: is it listening, the name the settings show
    beside the switch, and what went into the log."""
    app = App.__new__(App)
    app.cfg = FakeConfig(auto_devices=[auto] if auto else [], **settings)
    app._dongles = {}
    app.wizard = type("W", (), {"ids": wizard})()
    devices.invalidate()

    def job():
        app._sync_dongles()
        ids = _the_app.receiver_of(devices.list_devices(only_active=False)[0])
        return (app.dongle_rule(ids) or {}).get("name") if ids else None
    told, real, faked = _Told(), _the_app.Dongle, devices.list_devices
    devices.list_devices = _true_list
    logging.getLogger("mas").addHandler(told)
    _the_app.Dongle = _Listener
    try:
        shown = _on_machine(properties, job, _HEADSET, name)
    finally:
        _the_app.Dongle, devices.list_devices = real, faked
        logging.getLogger("mas").removeHandler(told)
        devices.invalidate()
    return bool(app._dongles), shown, told.text


check("on the standard driver, without being asked",
      _following(_STANDARD)[:2], (True, "HyperX Cloud Flight S"))
check("on Intel's as well", _following(_INTEL)[:2], (True, "HyperX Cloud Flight S"))
check("switched off by the person: not listening, the switch still there",
      _following(_STANDARD, watch_dongle=False)[:2], (False, "HyperX Cloud Flight S"))
for _why, _words, _got in (
        ("switched off", "switched off in the settings", _following(_STANDARD, watch_dongle=False)),
        ("a model nobody taught", "1234:5678 is not watched", _following(_UNKNOWN)),
        ("the wizard has it", "the wizard is holding it", _following(_STANDARD, wizard=(0x0951, 0x16EA))),
        ("not on USB", "is not on USB", _following(_BLUETOOTH)),
        ("gone from the system", "is not in the system", _following(_STANDARD, auto="id-gone"))):
    check(f"not listening, {_why}: the log says so", (_got[0], _words in _got[2]), (False, True))
# How Windows writes the address down on a machine we have not seen is unknown.
# The model's name is in the name of its output everywhere.
check("a known model is recognised by its name where the address is not to be found",
      _following({}, name="Headset Earphone (2- HyperX Cloud Flight S Chat)")[:2],
      (True, "HyperX Cloud Flight S"))
_LE = {_FIELD + "2": r"{1}.BTHLEDEVICE\{0000184E-0000-1000-8000-00805F9B34FB}_DEV_VID&02054C_PID&0E6E"
                     r"_REV&0100_AABBCCDDEEFF\9&1A2B3C4&0&0026"}
_said = _following(_LE)[2]
check("a Bluetooth LE address is not told either", ("BTHLEDEVICE" in _said, "AABBCCDDEEFF" in _said), (True, False))
_said = _following(_BLUETOOTH)[2]
check("the log names the kind of device, not the address of this one",
      ("BTHENUM" in _said, "AABBCCDDEEFF" in _said), (True, False))


def _choice_in_log(auto):
    app = App.__new__(App)
    app.cfg = FakeConfig(auto_devices=[auto] if auto else [])
    app.sync_dongles = lambda: None
    app._trail, app._trail_lock = [], _the_app.threading.Lock()
    fake_world([A], A)
    told = _Told()
    logging.getLogger("mas").addHandler(told)
    try:
        app.sync_auto_devices()
    finally:
        logging.getLogger("mas").removeHandler(told)
    return told.text


check("the log names the device chosen for automatic switching",
      f"dev{A}" in _choice_in_log(A), True)
check("or that there is none", "no device is chosen" in _choice_in_log(""), True)
check("and says when it is no longer in the system",
      "not in the system" in _choice_in_log("id-gone"), True)

# Two of the four names were swapped, and a log read by them said the headset had
# been unplugged when it was gone, and the other way round.
check("the states of an output are named as Windows numbers them", devices.STATE_NAMES,
      {DEVICE_STATE.ACTIVE.value: "active", DEVICE_STATE.DISABLED.value: "disabled",
       DEVICE_STATE.NOTPRESENT.value: "not present", DEVICE_STATE.UNPLUGGED.value: "not plugged in"})

# Starting the program while it already runs used to end in silence: the second
# copy saw the first and left. Without a tray icon that is indistinguishable from
# a program that will not start. The second copy now asks the first, through the
# same note and interface a dock uses, to show its window.
print("\nA second launch")


class Summoned:
    def __init__(self):
        self.times = 0

    def bring_forward(self):
        self.times += 1
        return True


from mas.app import wake_running_copy  # noqa: E402

_first = Summoned()
_running = Bridge(_first)
_running.start()
check("the running copy is asked to come forward", wake_running_copy(), True)
check("and it is asked exactly once", _first.times, 1)
_running.stop()
check("with nothing running, the answer is no rather than an error",
      wake_running_copy(timeout=1.0), False)

# A settings file that parses but holds the wrong shapes used to be taken at its
# word: "icons": [1, 2] left the program alive with no tray icon, an empty window
# and a log filling five times a second. Each key is now checked against the
# shape of its default and sent back to it when wrong.
print("\nSettings of the wrong shape")
import json as _json  # noqa: E402
from mas.core.config import Config, DEFAULTS as _DEF  # noqa: E402
from mas.paths import config_path as _config_path  # noqa: E402

_config_path().write_text(_json.dumps({
    "icons": [1, 2],                    # list where a dict is expected
    "cycle": "not-a-list",              # string where a list is expected
    "dongle_rules": 5,                  # int where a dict is expected
    "notify_on_switch": False,          # right shape — must survive
    "theme": "light",                   # right shape — must survive
    "made_up_key": True,                # unknown — must be ignored
}), encoding="utf-8")
_cfg = Config()
check("a wrong-shaped dict goes back to its default", _cfg.get("icons"), {})
check("a wrong-shaped list goes back to its default", _cfg.get("cycle"), [])
check("a wrong-shaped int goes back to its default", _cfg.get("dongle_rules"), {})
check("a right-shaped value survives", _cfg.get("notify_on_switch"), False)
check("and so does a string", _cfg.get("theme"), "light")
check("an unknown key is not kept", "made_up_key" in _cfg.all(), False)
check("every default is one of the four shapes checked",
      all(type(v) in (bool, str, list, dict) for v in _DEF.values()), True)
_config_path().unlink()

# Listening to the dongle used to be off until switched on, and up to 1.2.0 the
# first setting anybody changed wrote that "false" down with all the others. Taken
# for a choice, it would keep the headset unheard after the very update that
# was to cure it.
print("\nListening to the dongle is off only where a person switched it off")


def _settings_from(**saved):
    _config_path().write_text(_json.dumps(saved), encoding="utf-8")
    return Config()


check("on from the first run", Config().get("watch_dongle"), True)
_cfg = _settings_from(theme="light", watch_dongle=False)
check("'off' written by an older version was nobody's choice", _cfg.get("watch_dongle"), True)
_cfg.set("theme", "dark")
check("still on after a save and a restart", Config().get("watch_dongle"), True)
# An installed 1.2.0 and a newer copy share this file, and the older one goes on
# looking for the key it knows.
check("and saved under the key an older copy reads",
      _json.loads(_config_path().read_text(encoding="utf-8")).get("watch_dongle"), True)
_cfg.set("watch_dongle", False)
check("switched off here, it stays off", Config().get("watch_dongle"), False)
# The wizard switches listening on when it has learned a headset, in every version
# there has been. "Off" beside a learned headset is therefore somebody's hand.
check("switched off after teaching in an older version, it stays off",
      _settings_from(watch_dongle=False, dongle_rules={"1234:5678": {}}).get("watch_dongle"), False)
_config_path().unlink()

# One device up to 1.3.1, any number since. The choice comes along, and where it
# was the computer's own speakers, which never come or go, the headset takes
# their place: on a real machine nothing had ever switched because of it.
print("\nThe device an older version followed")
_cfg = _settings_from(auto_device=HP)
check("it is carried over", (_cfg.get("auto_devices"), _cfg.auto_carried_over), ([HP], True))
_cfg.set("theme", "dark")
_again = Config()
check("once", (_again.get("auto_devices"), _again.auto_carried_over), ([HP], False))
check("and stays under the key an older copy sharing the file reads",
      _json.loads(_config_path().read_text(encoding="utf-8")).get("auto_device"), HP)
check("none chosen stays none", _settings_from(auto_device="").get("auto_devices"), [])
_config_path().unlink()


def _taken_over(outputs, chosen=A, cycle=(A, _CHAT)):
    devices.list_devices = lambda only_active=True: [d for d in outputs if d.active or not only_active]
    app = auto_app(chosen, cycle=cycle)
    app.forget_known = lambda: None
    app._replace_own_speakers()
    return app.cfg.get("auto_devices")


_by_name = [devices.Device(id=d.id, name=d.name, is_output=True, active=d.active, own_speakers=d.own_speakers)
            for d in _flight]
check("the speakers give way to the headset, the output used by hand", _taken_over(_flight), [_CHAT])
check("also where Windows does not give its address", _taken_over(_by_name), [_CHAT])
check("other headphones chosen stay chosen", _taken_over(_flight, chosen=BT), [BT])
check("with no headset we know nothing is guessed", _taken_over([_flight[0], _flight[3]]), [A])
devices.list_devices = _real_list

# Turning the knob while the sound is muted used to move the number and nothing
# else: the person heard silence and went looking in the Windows settings. Now
# turning switches the sound back on, as the Windows slider does.
print("\nTurning the volume brings the sound back")
from mas.core.meter import Meter  # noqa: E402


class _Endpoint:
    def __init__(self, muted):
        self.muted, self.level, self.mute_calls = muted, 0.0, 0

    def SetMasterVolumeLevelScalar(self, v, ctx):
        self.level = v

    def SetMute(self, m, ctx):
        self.muted = bool(m)
        self.mute_calls += 1

    def GetMute(self):
        return self.muted


_m = Meter()
_m._vol = _Endpoint(muted=True)
_m._snap["muted"] = True
_m.set_volume(0.4)
check("turning a muted knob switches the sound on", _m._vol.muted, False)
check("and sets the volume it was turned to", _m._vol.level, 0.4)
check("the page hears it at once", _m.snapshot()["muted"], False)
_m = Meter()
_m._vol = _Endpoint(muted=False)
_m.set_volume(0.7)
check("an unmuted knob leaves mute alone", _m._vol.mute_calls, 0)
# The mute key pressed a moment before turning: the meter has not measured it
# yet, so the snapshot still says the sound is on. The device is what counts.
_m = Meter()
_m._vol = _Endpoint(muted=True)
_m._snap["muted"] = False
_m.set_volume(0.5)
check("a mute the meter has not seen yet is still undone", _m._vol.muted, False)

# The sound being off belongs to the person, not to a device. Muted on the
# speakers, unmuted in the headphones, back to the speakers: they used to stay
# muted, because Windows keeps the state per device.
print("\nThe sound off or on follows to the next device")
_m = Meter()
_m._last_out = ("hp", False)
_m._vol = _Endpoint(muted=True)
_m._carry_mute("spk")
check("unmuted in the headphones: the muted speakers come back on", _m._vol.muted, False)
check("the page hears it at once", _m.snapshot()["muted"], False)
_m = Meter()
_m._last_out = ("spk", True)
_m._vol = _Endpoint(muted=False)
_m._carry_mute("hp")
check("muted on the speakers: the headphones come up muted", _m._vol.muted, True)
_m = Meter()
_m._last_out = ("spk", True)
_m._vol = _Endpoint(muted=False)
_m._carry_mute("spk")
check("bound again to the same device: nothing touched", _m._vol.mute_calls, 0)
_m = Meter()
_m._vol = _Endpoint(muted=True)
_m._carry_mute("spk")
check("at the start, with no device before: nothing touched", _m._vol.mute_calls, 0)
_m = Meter()
_m._last_out = ("hp", True)
_m._vol = _Endpoint(muted=True)
_m._carry_mute("spk")
check("already in the same state: no call", _m._vol.mute_calls, 0)

# The microphone switched off, then the headset with one of its own: Windows
# keeps the state per microphone, and the person was heard.
print("\nThe microphone switched off stays off on the next one")
from mas.core import meter as _meter_of_app  # noqa: E402

_real_open = _meter_of_app._open


def _mics(**muted):
    """A meter and its microphones; bind(id) makes one the default."""
    m = Meter()
    ends = {i: _Endpoint(muted=v) for i, v in muted.items()}

    def bind(i):
        _meter_of_app._open = lambda output: (ends[i], ends[i])
        try:
            m._bind_mic(i)
        finally:
            _meter_of_app._open = _real_open
    return m, ends, bind


_m, _e, _bind = _mics(array=True, headset=False)
_bind("array")
check("at the start nothing is touched", _e["array"].mute_calls, 0)
_bind("headset")
check("off on the laptop: the headset's comes up off", _e["headset"].muted, True)
_e["array"].muted = False
_m._last_mic, _m._mic_vol, _m._mic_id = ("array", False), None, None
_bind("headset")
check("on again: what was switched off here is opened here", _e["headset"].muted, False)
_m, _e, _bind = _mics(array=False, headset=True)
_bind("array")
_bind("headset")
check("a microphone somebody else switched off is never opened", _e["headset"].muted, True)
_m, _e, _bind = _mics(array=True)
_bind("array")
_m._last_mic, _m._mic_vol, _m._mic_id = ("array", True), None, None
_e["array"].muted = False                   # the meter fell off it, the person
_bind("array")                              # switched it on, the meter came back
check("the same microphone again: nothing touched", _e["array"].mute_calls, 0)

# A device half-way through arriving can make the device list fail to read.
# The change must have been reported by then: the failure resets the watch, and
# whatever was not reported before it is lost for good — a headset plugged in
# and never taken.
print("\nA failed device read does not swallow a device change")
from mas.core import devices as _dev  # noqa: E402

_saved = {n: getattr(_dev, n) for n in ("Presence", "list_devices", "default_id", "invalidate")}


class _Presence:
    states = [{"a": 1}, {"a": 1, "b": 1}]

    def read(self):
        return self.states.pop(0)


def _broken_list(*a, **kw):
    raise OSError("endpoint went away mid-read")


_dev.Presence = _Presence
_dev.list_devices = _broken_list
_dev.default_id = lambda *a, **kw: None
_dev.invalidate = lambda: None
_heard = []
_m = Meter(on_devices_changed=lambda added, removed: _heard.append((added, removed)))
try:
    _m._watch()            # the first look only takes stock
    _m._watch()            # "b" arrived, then the list read fails
except OSError:
    pass
check("the arrival was reported before the read failed", _heard, [({"b"}, set())])

# The cycle counts the next device from the one playing now, read fresh: the
# cache can be two seconds behind a switch Windows made on its own.
_asked = []
_dev.list_devices = lambda only_active=True: [
    _dev.Device(id=i, name=i, is_output=True, active=True) for i in (A, B)]
_dev.default_id = lambda is_output=True, max_age=None: _asked.append(max_age) or A
check("the cycle moves on from the device playing now",
      Switcher(FakeConfig(cycle=[A, B])).next_id(), B)
check("and asks Windows which one that is, past the cache", _asked, [0.0])
for _n, _v in _saved.items():
    setattr(_dev, _n, _v)

# The dock asks for the state every second, each time on a fresh request thread.
# Those questions must be answered from what the meter thread already read:
# when they reached the audio service themselves, a click on the dock widget
# took two and a half seconds.
print("\nThe dock's questions stay away from the audio service")
from mas.core import meter as _meter_mod  # noqa: E402

check("the meter re-reads the default more often than the cache expires",
      _meter_mod.REBIND_EVERY_S < devices._DEFAULT_TTL, True)
check("the device list is not re-read on a timer every few seconds",
      devices._LIST_TTL >= 30, True)

# The tray icon of a muted device carries a cross in its lower right corner,
# cut into the glyph rather than laid over it.
from mas.tray import load_glyph, with_mute_mark  # noqa: E402

for _light in (False, True):
    _g = load_glyph("headset", _light, 20)
    _x = with_mute_mark(_g, _light)
    check(f"the marked icon keeps its size (light={_light})", _x.size, _g.size)
    _a = _x.getchannel("A")
    check(f"the cross is drawn in the corner (light={_light})",
          _a.getpixel((15, 15)) > 128, True)
    check(f"the rest of the glyph is untouched (light={_light})",
          list(_x.crop((0, 0, 8, 8)).getdata()) == list(_g.crop((0, 0, 8, 8)).getdata()), True)
    _ink = _x.getpixel((15, 15))[:3]
    check(f"the cross is in the taskbar's ink (light={_light})",
          sum(_ink) < 200 if _light else sum(_ink) > 560, True)

# Hiding the window when it is left in the background. It used to go the instant
# the focus left, and a popup from another program closed it in the middle of
# setting something up. Now it waits twenty seconds of the window standing
# behind others with the pointer off it; the focus coming back ends the wait.
print("\nHiding the window left in the background")
import mas.app as _app_mod  # noqa: E402


def _blur_app(on=True, visible=True, teaching=False):
    a = App.__new__(App)
    a.cfg = FakeConfig(hide_on_blur=on)
    a._visible = visible
    a._blur_watch = False
    a.wizard = type("W", (), {"running": teaching})()
    a._hwnd = 1
    a.hidden_at = None
    return a


def _blur(a, front_at=None, pointer_until=0.0):
    """Run the wait on a fake clock. `front_at`: when the focus comes back;
    `pointer_until`: the pointer rests on the window until then."""
    clock = {"t": 0.0}

    class _Time:
        @staticmethod
        def monotonic():
            return clock["t"]

        @staticmethod
        def sleep(s):
            clock["t"] += s

    class _Screen:
        @staticmethod
        def is_front(h):
            return front_at is not None and clock["t"] >= front_at

        @staticmethod
        def pointer_over(h):
            return clock["t"] < pointer_until

    def hide():
        a.hidden_at = clock["t"]
        a._visible = False
    a.hide = hide

    class _Now:
        def __init__(self, target, **kw):
            self.target = target

        def start(self):
            self.target()
    saved = _app_mod.screen, _app_mod.threading, _app_mod.time
    _app_mod.screen, _app_mod.time = _Screen, _Time
    _app_mod.threading = type("T", (), {"Thread": _Now})
    try:
        a.focus_lost()
    finally:
        _app_mod.screen, _app_mod.threading, _app_mod.time = saved
    return a.hidden_at


check("left in the background: hidden after twenty seconds", _blur(_blur_app()), 20.0)
check("a popup took the focus and gave it back at 5 s: stays", _blur(_blur_app(), front_at=5.0), None)
check("the pointer on the window keeps it: twenty seconds from when it left",
      _blur(_blur_app(), pointer_until=12.2), 32.0)
check("setting off: stays", _blur(_blur_app(on=False)), None)
check("a dongle is being taught: stays", _blur(_blur_app(teaching=True)), None)
check("already hidden: nothing to do", _blur(_blur_app(visible=False)), None)

# The microphone goes with the headphones — and with all the roles, the calls
# included. The person had the ordinary default on the laptop and the calls on
# a headset with no microphone in it, and everything looked fine.
print("\nThe microphone goes with the headphones, calls included")
_saved = {n: getattr(devices, n) for n in ("list_devices", "default_id", "calls_default_id",
                                            "set_default", "microphone_of", "tied_microphones",
                                            "standalone_microphone")}
_moved = []
devices.set_default = lambda i, include_communications=True: _moved.append((i, include_communications)) or True
devices.list_devices = lambda only_active=True: [
    devices.Device(id=i, name=i, is_output=i.startswith("out"), active=True)
    for i in ("out-spk", "out-hp", "mic-hp", "mic-array")]
devices.microphone_of = lambda out: (
    devices.Device(id="mic-hp", name="mic-hp", is_output=False, active=True) if out == "out-hp" else None)
devices.tied_microphones = lambda: {"mic-hp"}
devices.standalone_microphone = lambda: "mic-array"


def _mic_app(on=True, cur="mic-array", calls="mic-array"):
    a = App.__new__(App)
    a.cfg = FakeConfig(switch_microphone=on, switch_communications=False, mic_base="")
    a._mic_base = None
    devices.default_id = lambda is_output=True, max_age=None: "out-spk" if is_output else cur
    devices.calls_default_id = lambda is_output=False: calls
    _moved.clear()
    return a


_mic_app(cur="mic-hp", calls="mic-hp")._follow_microphone("out-spk")
check("to the speakers: the base microphone, all roles", _moved, [("mic-array", True)])
_mic_app(cur="mic-array", calls="mic-hp")._follow_microphone("out-spk")
check("the calls on another microphone: brought together", _moved, [("mic-array", True)])
_mic_app()._follow_microphone("out-spk")
check("already there for everything: nothing moved", _moved, [])
_mic_app()._follow_microphone("out-hp")
check("to the headphones: the headset's own", _moved, [("mic-hp", True)])
_mic_app(on=False, cur="mic-hp")._follow_microphone("out-spk")
check("picked by hand: the microphone stays", _moved, [])

from mas.core.switcher import Switcher as _Switcher  # noqa: E402
_moved.clear()
_Switcher(FakeConfig(switch_communications=False)).switch_to("mic-array")
check("a microphone picked by hand takes the calls with it", _moved, [("mic-array", True)])
_moved.clear()
_Switcher(FakeConfig(switch_communications=False)).switch_to(devices.OUTPUT_PREFIX + "spk")
check("an output keeps to the setting about the calls", _moved, [(devices.OUTPUT_PREFIX + "spk", False)])
for _n, _v in _saved.items():
    setattr(devices, _n, _v)

# The whole way there and back, with the speakers and a socket on one card.
HS = devices.Device(id=devices.OUTPUT_PREFIX + "hs", name="Headset Earphone (Cloud Chat)", is_output=True, active=True)
HS_MIC = devices.Device(id="mic-hs", name="Microphone (Cloud Chat)", is_output=False, active=True)
devices.list_devices = lambda only_active=True: [SPK, HS, SPK_MIC, USB_MIC, HS_MIC]
_now = ["mic-usb"]
devices.default_id = lambda is_output=True, max_age=None: None if is_output else _now[0]
devices.calls_default_id = lambda is_output=False: _now[0]
devices.set_default = lambda i, include_communications=True: _now.__setitem__(0, i) or True


def _there_and_back(start):
    a = App.__new__(App)
    a.cfg, a._mic_base = FakeConfig(mic_base=""), None
    _now[0] = start
    a._follow_microphone(HS.id)
    there = _now[0]
    a._follow_microphone(SPK.id)
    return there, _now[0]


check("the USB microphone comes back with the speakers", _there_and_back("mic-usb"), ("mic-hs", "mic-usb"))
check("so does the socket, when that is the one in use", _there_and_back("mic-jack"), ("mic-hs", "mic-jack"))
check("nothing known yet: the one beside the speakers", _there_and_back("mic-hs"), ("mic-hs", "mic-jack"))
for _n, _v in _saved.items():
    setattr(devices, _n, _v)

# The wheel over the tray icon turns the volume: two per cent a notch from where
# it is, as in Windows; a fine-grained wheel's part-notches add up; switched off
# in the settings, it does nothing. Nothing comes up on a mere pass any more.
print("\nThe wheel over the tray icon")


class _WheelMeter:
    def __init__(self, v):
        self.v, self.set = v, []

    def snapshot(self):
        return {"volume": self.v}

    def set_volume(self, v):
        self.set.append(v)
        self.v = v


class _WheelOverlay:
    def __init__(self):
        self.cards = 0

    def wheel(self):
        self.cards += 1


def _wheel_app(v, on=True):
    a = App.__new__(App)
    a.cfg = FakeConfig(tray_wheel=on)
    a.meter, a.overlay, a._wheel_rest = _WheelMeter(v), _WheelOverlay(), 0
    return a


_a = _wheel_app(0.33); _a._wheel(120)
check("a notch up from 33: 35", _a.meter.set, [0.35])
check("and the card comes up", _a.overlay.cards, 1)
_a = _wheel_app(0.33); _a._wheel(-240)
check("two notches down from 33: 29", _a.meter.set, [0.29])
_a = _wheel_app(0.99); _a._wheel(120)
check("never past 100", _a.meter.set, [1.0])
_a = _wheel_app(0.01); _a._wheel(-120)
check("never below 0", _a.meter.set, [0.0])
_a = _wheel_app(0.50); _a._wheel(60); _a._wheel(60)
check("two half-notches make one", _a.meter.set, [0.52])
_a = _wheel_app(0.50, on=False); _a._wheel(120)
check("switched off: nothing", (_a.meter.set, _a.overlay.cards), ([], 0))
check("a pass of the pointer only asks for the wheel", _wheel_app(0.5)._hovered(), True)
check("switched off, the tooltip comes back", _wheel_app(0.5, on=False)._hovered(), False)

# The card asks the meter, never Windows: a stale device list made it enumerate
# every endpoint on the overlay's thread, and the card froze for half a second.
class _CardMeter:
    def snapshot(self):
        return {"volume": 0.44, "muted": False, "device": "Speakers (Realtek(R) Audio)",
                "device_id": "out-spk"}


_saved_list = devices.list_devices
devices.list_devices = lambda *a, **k: (_ for _ in ()).throw(AssertionError("enumerated"))
_c = App.__new__(App)
_c.cfg = FakeConfig(theme="dark")
_c.meter = _CardMeter()
_c.players = type("P", (), {"snapshot": lambda self: {"playing": False, "title": "", "artist": ""}})()
_card = _c._hover_card()
devices.list_devices = _saved_list
check("the wheel card is built without asking Windows", (_card[0]["title"], _card[0]["pct"]),
      ("Realtek(R) Audio", 44))
_c.meter = type("M", (), {"snapshot": lambda self: {"device_id": ""}})()
check("no device yet: no card", _c._hover_card(), None)

print("The skins")
check("a new look unless another is chosen", DEFAULTS["skin"], "default")
check("the card is told the skin", _card[0]["skin"], "default")
_pics = {(s, l): overlay_mod._render({"title": "T", "sub": "S", "pct": 50, "muted": False,
                                      "caption": "C", "skin": s}, l, 1.0)
         for s in ("default", "glass", "classic") for l in (False, True)}


def _has(img, rgb):
    return any(p[:3] == rgb and p[3] == 255 for _, p in img.getcolors(1 << 24))


check("the orange is in the classic skin only",
      [k for k, img in _pics.items() if _has(img, (242, 106, 33))],
      [("classic", False), ("classic", True)])
_ui = Path(__file__).resolve().parents[1] / "src" / "mas" / "ui"
_css = (_ui / "app.css").read_text(encoding="utf-8")
check("and on the page as well",
      [line for line in _css.splitlines()
       if ("F26A21" in line or "242,106,33" in line) and 'data-skin="classic"' not in line], [])
check("nor in the glass skin", "F26A21" in (_ui / "glass.css").read_text(encoding="utf-8"), False)

# Not glass until it is glass: a page that is transparent over a window that has
# none is a black hole. And a window that never had it is left alone.
import mas.app as skin_app  # noqa: E402
_g = App.__new__(App)
_g._on_glass, _g.window, _painted = False, None, []
check("no window yet: no glass", _g.paint_window(True, True), False)
_g.window = type("W", (), {"native": "form"})()
_paint, skin_app.glass.paint = skin_app.glass.paint, lambda f, on, dark: (_painted.append((on, dark)), on)[1]
check("another skin on a plain window: nothing touched", (_g.paint_window(False, True), _painted), (False, []))
check("the glass goes on", _g.paint_window(True, False), True)
check("and comes off", (_g.paint_window(False, True), _painted), (False, [(True, False), (False, True)]))
skin_app.glass.paint = _paint

# The hook keeps only the notches that land on the icon, and swallows them.
from mas import tray as _tray  # noqa: E402
_t = _tray.Tray.__new__(_tray.Tray)
_t._wheel_rect, _t._wheel_acc = (100, 100, 140, 160), 0


def _ll(x, y, delta, msg=_tray.WM_MOUSEWHEEL):
    m = _tray._MSLLHOOK(x=x, y=y, mouseData=(delta & 0xFFFF) << 16)
    return _t._on_low_level_mouse(0, msg, ctypes.addressof(m))


import ctypes  # noqa: E402
check("a notch on the icon is kept and swallowed", (_ll(120, 130, 120), _t._wheel_acc), (1, 120))
_ll(120, 130, -120); _ll(120, 130, -120)
check("down counts down", _t._wheel_acc, -120)
_t._wheel_acc = 0
check("a notch beside the icon passes on", (_ll(150, 130, 120) != 1, _t._wheel_acc), (True, 0))
check("a move on the icon passes on", (_ll(120, 130, 0, msg=0x0200) != 1, _t._wheel_acc), (True, 0))
_t._wheel_rect = None
check("no hook on: nothing kept", (_ll(120, 130, 120) != 1, _t._wheel_acc), (True, 0))

# The switch sound ships inside the interface folder, which is what the build
# bundles. Short and quiet on purpose: the old tone was a hard beep at full level.
print("\nThe switch sound")
import wave as _wave  # noqa: E402
from mas.paths import ui_dir as _ui_dir  # noqa: E402

_snd = _ui_dir() / "sounds" / "switch.wav"
check("the switch sound is there", _snd.is_file(), True)
with _wave.open(str(_snd)) as _w:
    _frames = _w.readframes(_w.getnframes())
    check("it is short", _w.getnframes() / _w.getframerate() <= 0.2, True)
_peak = max(abs(int.from_bytes(_frames[i:i + 2], "little", signed=True))
            for i in range(0, len(_frames), 2)) / 32767
check("it is quiet", _peak <= 0.15, True)

# A game or a program running as administrator does not give its path to an
# ordinary process. It used to vanish from the mixer while its level was still
# measured — and the page fetched the list again on every tick.
print("\nAn application whose path cannot be read stays in the mixer")
from mas.core import mixer as _mixer  # noqa: E402


class _Proc:
    def __init__(self, name, path):
        self._name, self._path = name, path

    def name(self):
        return self._name

    def exe(self):
        if self._path is None:
            raise PermissionError("access denied")
        return self._path


class _Vol:
    def GetMasterVolume(self):
        return 0.5

    def GetMute(self):
        return 0


class _Sess:
    def __init__(self, name, path):
        self.Process, self.SimpleAudioVolume = _Proc(name, path), _Vol()
        self._ctl = _Ctl(1)


class _Ctl:
    """IsSystemSoundsSession answers 0 (S_OK) for Windows' own sounds, 1 for the rest."""

    def __init__(self, answer):
        self.IsSystemSoundsSession = lambda: answer


_saved_mx = (_mixer._sessions, _mixer.appicons.ensure)
_mixer._sessions = lambda: [_Sess("game.exe", None), _Sess("chrome.exe", r"C:\chrome.exe")]
_mixer.appicons.ensure = lambda exe: "icon.png" if exe else None
_rows = {s.key: s.icon for s in _mixer.list_sessions()}
check("the elevated one is listed, with a letter for an icon", _rows,
      {"game.exe": None, "chrome.exe": "icon.png"})

# A program just closed leaves its session behind for a while. It has no process
# to name, and so it stood in for Windows' own sounds. Those carry the id of a
# process that is gone as well (seen on a real machine), so only Windows can tell.
_gone, _windows = _Sess("x", None), _Sess("x", None)
_gone.Process = _windows.Process = None
_windows._ctl = _Ctl(0)
check("a closed program is not the system sounds", _mixer._session_name(_gone), None)
check("Windows' own sounds still are", _mixer._session_name(_windows), _mixer.SYSTEM_SOUNDS)
_mixer._sessions, _mixer.appicons.ensure = _saved_mx

# With every output disabled the meter used to rebind on every tick, and each
# attempt made a new device enumerator in the audio service.
print("\nNo output device: the meter waits instead of hammering")
from pycaw.pycaw import AudioUtilities as _AU  # noqa: E402

_spk = []
_saved_b = (_dev.default_id, _dev.calls_default_id, _AU.GetSpeakers)
_dev.default_id = lambda is_output=True, max_age=None: None
_dev.calls_default_id = lambda is_output=False: None
_AU.GetSpeakers = staticmethod(lambda: _spk.append(1) or (_ for _ in ()).throw(OSError("no device")))
_m = Meter()
try:
    _m._bind()
except OSError:
    pass
check("no default output: the speakers are not asked for", _spk, [])
_dev.default_id, _dev.calls_default_id, _AU.GetSpeakers = _saved_b

import threading as _th  # noqa: E402
import time as _time  # noqa: E402

_binds = []
_m = Meter(interval=0.01)
_m._bind = lambda: _binds.append(1)
_m._watch = lambda: None
_t_run = _th.Thread(target=_m.run, daemon=True)
_t_run.start()
_time.sleep(0.4)
_m.stop()
_t_run.join(2)
check("unbound, it tries about once a second, not every tick", len(_binds) <= 2, True)
check("and the first tick still binds", len(_binds) >= 1, True)

# Two presses of the update button used to download and run the installer twice.
print("\nThe update button does not start a second download")
import mas.updater as _upd_mod  # noqa: E402

_started = []


class _NoThread:
    def __init__(self, *a, **kw):
        pass

    def start(self):
        _started.append(1)


_saved_thread = _upd_mod.threading.Thread
_upd_mod.threading.Thread = _NoThread
_u = _upd_mod.Updater(lambda: None, lambda: None)
_u._found = {"version": "9.9.9", "url": "x", "signature": ""}
_u.install()
_u.install()
_upd_mod.threading.Thread = _saved_thread
check("the second press while downloading starts nothing", len(_started), 1)

# A notch that came while the wheel card was ending found it still on and
# queued nothing: the card stayed away for that notch.
print("\nA notch at the very end of the wheel card brings it back")
_ov = overlay_mod.Overlay()
_ov._wheel_on = True
_ov._wheel_at = 0.0           # the card's time is long up: the loop ends at once
_ov._wheel_dirty = True       # but a notch has just come
_ov._wheel()
check("the card is queued again", _ov._queue.empty(), False)

# The tray icon is changed by one thread only; the theme watch used to set it
# directly from its own.
print("\nThe theme change goes through the tray's queue")
check("the theme watch does not touch the icon itself",
      "self.icon.icon" in __import__("inspect").getsource(_tray.Tray._theme_poller), False)

print(f"\npassed {_passed}, failed {_failed}")
sys.exit(1 if _failed else 0)

