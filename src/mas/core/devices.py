"""Output and recording devices: enumeration and changing the default.

Changing the default goes through the undocumented COM interface IPolicyConfig —
there is no other way in Windows, and Audio Switcher and SoundSwitch are built
on the same one. Verified on Windows 11 build 26200.
"""
import ctypes
import threading
import time
import warnings
from ctypes import HRESULT, POINTER, c_void_p
from ctypes.wintypes import BOOL, DWORD, LPCWSTR
from dataclasses import dataclass

import comtypes
from comtypes import COMMETHOD, GUID, IUnknown

from .. import log

_log = log.get("devices")

# Device roles in Windows. Console and multimedia are ordinary sound,
# communications is a separate default for calls (Discord, Zoom, Teams).
ROLE_CONSOLE, ROLE_MULTIMEDIA, ROLE_COMMUNICATIONS = 0, 1, 2

OUTPUT_PREFIX = "{0.0.0.00000000}"
INPUT_PREFIX = "{0.0.1.00000000}"


class IPolicyConfig(IUnknown):
    _iid_ = GUID("{f8679f50-850a-41cf-9c72-430f290290c8}")
    _methods_ = (
        COMMETHOD([], HRESULT, "GetMixFormat",
                  (["in"], LPCWSTR, "d"), (["out"], POINTER(c_void_p), "p")),
        COMMETHOD([], HRESULT, "GetDeviceFormat",
                  (["in"], LPCWSTR, "d"), (["in"], BOOL, "b"), (["out"], POINTER(c_void_p), "p")),
        COMMETHOD([], HRESULT, "ResetDeviceFormat", (["in"], LPCWSTR, "d")),
        COMMETHOD([], HRESULT, "SetDeviceFormat",
                  (["in"], LPCWSTR, "d"), (["in"], c_void_p, "a"), (["in"], c_void_p, "b")),
        COMMETHOD([], HRESULT, "GetProcessingPeriod",
                  (["in"], LPCWSTR, "d"), (["in"], BOOL, "b"),
                  (["out"], POINTER(ctypes.c_longlong), "a"),
                  (["out"], POINTER(ctypes.c_longlong), "c")),
        COMMETHOD([], HRESULT, "SetProcessingPeriod",
                  (["in"], LPCWSTR, "d"), (["in"], POINTER(ctypes.c_longlong), "p")),
        COMMETHOD([], HRESULT, "GetShareMode",
                  (["in"], LPCWSTR, "d"), (["out"], POINTER(c_void_p), "p")),
        COMMETHOD([], HRESULT, "SetShareMode", (["in"], LPCWSTR, "d"), (["in"], c_void_p, "m")),
        COMMETHOD([], HRESULT, "GetPropertyValue",
                  (["in"], LPCWSTR, "d"), (["in"], BOOL, "f"),
                  (["in"], c_void_p, "k"), (["out"], POINTER(c_void_p), "v")),
        COMMETHOD([], HRESULT, "SetPropertyValue",
                  (["in"], LPCWSTR, "d"), (["in"], BOOL, "f"),
                  (["in"], c_void_p, "k"), (["in"], c_void_p, "v")),
        COMMETHOD([], HRESULT, "SetDefaultEndpoint", (["in"], LPCWSTR, "d"), (["in"], DWORD, "role")),
        COMMETHOD([], HRESULT, "SetEndpointVisibility", (["in"], LPCWSTR, "d"), (["in"], BOOL, "v")),
    )


CLSID_PolicyConfigClient = GUID("{870af99c-171d-4f9e-af0d-e63df40c2bc9}")
CLSID_MMDeviceEnumerator = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
DEVICE_STATE_ACTIVE = 0x1
DEVICE_STATE_ALL = 0xF
EDATAFLOW_ALL = 2
STATE_NAMES = {0x1: "active", 0x2: "disabled", 0x4: "not present", 0x8: "not plugged in"}


@dataclass(frozen=True)
class Device:
    id: str
    name: str
    is_output: bool
    active: bool
    own_speakers: bool = False   # of the computer itself, see _own_speakers

    @property
    def kind(self) -> str:
        return "output" if self.is_output else "input"


# Enumerating devices costs about 450 ms: pycaw reads the properties of every
# endpoint, including the disabled ones. It used to be called three times per
# switch — hence the second and a half of delay. We keep a snapshot and refresh
# it when needed, not on every question.
#
# "When needed" is decided by the meter thread, which watches the endpoints twice
# a second and drops the snapshot the moment one changes, and which re-reads the
# default devices every two seconds. The ages below are only a backstop for what
# that watch cannot see, such as a device being renamed. They used to be three
# seconds and half a second, and that put the cost on whoever asked next: the
# dock asks every second, each question on a fresh request thread, so every
# three seconds one of them enumerated fifty endpoints and every one of them
# built a new device enumerator. Measured on a live machine: questions taking up
# to 2.3 s and a click on the dock widget 2.5 s, because the audio service was
# busy answering all that.
_LIST_TTL = 60.0
_DEFAULT_TTL = 5.0

_lock = threading.Lock()
_cache: dict = {"devices": None, "ts": 0.0}
_default_cache: dict = {True: (None, 0.0), False: (None, 0.0)}
# Whether we have already complained that there is no default device, per flow.
_quiet: dict = {True: False, False: False}


# Names taken from the icon palette in ui/app.js. A device nobody has chosen an
# icon for used to fall back to "speakers" — every one of them, so a laptop and
# a headset wore the same picture, and the tray icon did not change when the
# sound moved between them. With notifications off, that left no feedback at
# all, and the program looked broken while working perfectly.
#
# Windows names its endpoints in the language of the system, so the words are
# matched in English and in Russian. What cannot be told apart from a name is
# left alone: the point is that two different devices look different, not that
# the guess is clever.
# Anything worn on the head, in both languages. Kept as one list because it
# answers two questions: which outputs are headphones, and which microphone
# belongs to a headset rather than to the machine.
_HEAD_WORN = ("hyperx", "earbud", "buds", "airpod", "вкладыш", "headphone",
              "headset", "наушник", "гарнитур", "головной телефон")

_BY_NAME = [
    # Worn on the head — checked first: "Headset Microphone" is a headset before
    # it is a microphone.
    (("hyperx",), "hyperx-cloud"),
    (("earbud", "buds", "airpod", "вкладыш"), "earbuds"),
    (("headphone", "headset", "наушник", "гарнитур", "головной телефон"), "headphones"),
    # Screens. Most of them never say "monitor" anywhere in the name: what gives
    # them away is the driver in brackets, because display audio belongs to the
    # graphics card. "LG HDR 4K (AMD High Definition Audio)" is a monitor; the
    # vendor has to be named, since "Realtek High Definition Audio" is the
    # ordinary sound chip and is not.
    (("hdmi",), "hdmi"),
    (("nvidia high definition audio", "amd high definition audio",
      "display audio", "displayport"), "monitor"),
    (("display", "монитор", "monitor"), "monitor"),
    (("tv", "телевизор"), "tv"),
    # Everything else that says what it is.
    (("soundbar", "саундбар"), "soundbar"),
    (("microphone array", "массив микрофонов", "микрофонный массив"), "laptop"),
    (("bluetooth",), "bluetooth"),
]


def guess_icon(name: str, is_output: bool) -> str:
    """The icon a device gets until somebody picks one for it."""
    low = (name or "").lower()
    if not is_output and any(w in low for w in _HEAD_WORN):
        # The headset drawing — headphones with a boom — is the only one in the
        # palette that says "a microphone on a head". It tells the headset's
        # microphone apart from the machine's own at a glance, which is the
        # whole point, and it does not repeat the picture the headset already
        # wears in the list of outputs above.
        return "headset"
    for words, glyph in _BY_NAME:
        if any(w in low for w in words):
            # A headset's microphone is drawn as a headset, and so is the headset
            # itself: they belong together, and the list they appear in already
            # says which is which.
            return glyph
    return "speakers" if is_output else "microphone"


def _enumerate():
    """pycaw is noisy with warnings on disabled devices — we silence them here."""
    from pycaw.pycaw import AudioUtilities
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        return AudioUtilities.GetAllDevices()


def _read_all() -> list[Device]:
    out: list[Device] = []
    for d in _enumerate():
        if not d.id:
            continue
        is_output = d.id.startswith(OUTPUT_PREFIX)
        if not is_output and not d.id.startswith(INPUT_PREFIX):
            continue
        out.append(Device(id=d.id, name=d.FriendlyName or "Device",
                          is_output=is_output, active=str(d.state).endswith("Active"),
                          own_speakers=_own_speakers(d.properties or {})))
    return out


def invalidate() -> None:
    """The set of devices changed — the snapshot is no good any more."""
    with _lock:
        _cache["devices"] = None


def list_devices(only_active: bool = True, max_age: float = _LIST_TTL) -> list[Device]:
    now = time.monotonic()
    with _lock:
        cached = _cache["devices"]
        fresh = cached is not None and now - _cache["ts"] <= max_age
    if not fresh:
        cached = _read_all()
        with _lock:
            _cache["devices"], _cache["ts"] = cached, now
    return [d for d in cached if d.active] if only_active else list(cached)


_local = threading.local()
FLOW_RENDER, FLOW_CAPTURE = 0, 1


def _enumerator():
    """One device enumerator per thread, kept for the life of that thread.

    pycaw's helpers build a fresh enumerator on every call, and that is not
    cheap: measured at 46 ms here. The meter asks for the default device every
    two seconds, so those 46 ms were 2.3% of a processor core burned around the
    clock — most of everything the program spent while nobody was looking.

    Per thread rather than one for all: the object belongs to the COM apartment
    that created it. And created once rather than per call for a second reason
    recorded in Presence below — making COM objects several times a second once
    left the whole system's audio service unresponsive.
    """
    enum = getattr(_local, "enum", None)
    if enum is None:
        from pycaw.pycaw import IMMDeviceEnumerator
        enum = comtypes.cast(
            comtypes.CoCreateInstance(CLSID_MMDeviceEnumerator, IMMDeviceEnumerator,
                                      comtypes.CLSCTX_INPROC_SERVER),
            POINTER(IMMDeviceEnumerator))
        _local.enum = enum
    return enum


def default_id(is_output: bool = True, max_age: float = _DEFAULT_TTL) -> str | None:
    now = time.monotonic()
    with _lock:
        value, ts = _default_cache[is_output]
    if value is not None and now - ts <= max_age:
        return value

    kind = "output" if is_output else "recording"
    try:
        flow = FLOW_RENDER if is_output else FLOW_CAPTURE
        value = _enumerator().GetDefaultAudioEndpoint(flow, ROLE_CONSOLE).GetId()
    except Exception:
        # Said once, not on every attempt. There is no default device when they
        # are all disabled, or on a machine that has no sound card at all — and
        # the meter asks twice a second, for as long as the program runs. On a
        # build machine that produced fifteen identical stack traces in twenty
        # five seconds; on a person's machine it would bury everything else in
        # the one file we have to work from.
        if not _quiet[is_output]:
            _quiet[is_output] = True
            _log.warning("no default device (%s) — will stay quiet about it "
                         "until one appears", kind, exc_info=True)
        return None
    if _quiet[is_output]:
        _quiet[is_output] = False
        _log.info("the default device (%s) is readable again", kind)
    with _lock:
        _default_cache[is_output] = (value, now)
    return value


def calls_default_id(is_output: bool = False) -> str | None:
    """The default for calls — the communications role — read fresh every time.
    Windows keeps it apart from the ordinary default, and the two drift apart:
    the person had the calls on a headset with no microphone in it while the
    ordinary default, the only one we used to look at, was fine."""
    try:
        flow = FLOW_RENDER if is_output else FLOW_CAPTURE
        return _enumerator().GetDefaultAudioEndpoint(flow, ROLE_COMMUNICATIONS).GetId()
    except Exception:
        return None


def _owner(name: str) -> str:
    """'Headphones (Powerbeats Pro)' -> 'Powerbeats Pro'.

    Windows builds the endpoint name as 'purpose (device)'. The property holding
    the parent device name is not always filled in — the Powerbeats output has
    none at all — while the parentheses in the name are always there.
    """
    head, sep, tail = name.partition(" (")
    return tail.rstrip(")").strip() if sep else ""


# What Windows puts before the brackets when the brackets hold the device, in
# the languages people are likely to run it in.
_PURPOSE_WORDS = {"headphones", "speakers", "headset", "headset earphone", "microphone",
                  "headset microphone", "microphone array", "line", "digital output",
                  "наушники", "динамики", "головные телефоны", "гарнитура", "микрофон",
                  "микрофон гарнитуры", "массив микрофонов", "микрофонная решетка",
                  "микрофонная решётка", "цифровой выход"}


def split_name(name: str) -> tuple[str, str]:
    """'Headphones (HyperX Cloud Flight S)' -> ('HyperX Cloud Flight S', 'Headphones').

    Windows leads with what the endpoint is and hides the device in brackets,
    so every name started with the same word and the thing a person recognises
    came last. A name with no brackets is its own title.

    Only when what stands before the brackets is a kind of endpoint: a screen
    is named the other way round, "LG HDR 4K (AMD High Definition Audio)", and
    there the device leads and the brackets hold nothing but the driver.
    """
    head, sep, _ = name.partition(" (")
    owner = _owner(name)
    if not (sep and owner):
        return name, ""
    if head.strip().lower() in _PURPOSE_WORDS:
        return owner, head.strip()
    return head.strip(), ""


def _common_words(a: str, b: str) -> int:
    wa, wb = a.split(), b.split()
    n = 0
    for x, y in zip(wa, wb):
        if x.lower() != y.lower():
            break
        n += 1
    return n


def is_active(device_id: str) -> bool:
    """Is the endpoint there right now? Asked past the cached list, which
    learns that a device has gone up to half a second late."""
    try:
        return _enumerator().GetDevice(device_id).GetState() == DEVICE_STATE_ACTIVE
    except Exception:
        return False


def microphone_of(output_id: str) -> Device | None:
    """The microphone of the headset the given output belongs to.

    The computer's own speakers have none: the microphone socket on the same
    sound card shares their name in brackets, and the sound coming back to them
    used to take that socket over the microphone the person had chosen.
    """
    out = next((d for d in list_devices(only_active=True) if d.id == output_id), None)
    return None if out is None or out.own_speakers else same_card_microphone(output_id)


def same_card_microphone(output_id: str) -> Device | None:
    """The microphone whose name points at the same device as the output's.

    First an exact match on the device in parentheses — that is how headphones
    are found whose output and recording are named the same. If there is no exact
    match, we look for a common beginning of two or more words: on some headsets
    the halves are called "... Game" and "... Chat", and only the shared prefix
    links them.
    """
    devs = list_devices(only_active=True)
    out = next((d for d in devs if d.id == output_id), None)
    if out is None:
        return None
    tag = _owner(out.name)
    if not tag:
        return None
    mics = [d for d in devs if not d.is_output]
    for m in mics:
        if _owner(m.name) == tag:
            return m
    best, score = None, 1
    for m in mics:
        n = _common_words(tag, _owner(m.name))
        if n > score:
            best, score = m, n
    return best


# Two endpoint properties holding the path of a device, with the vendor and
# product in it: "{1}.USB\VID_0951&PID_16EA&MI_00\...". The first is the device
# the endpoint belongs to: with the standard driver, the USB one itself. Where
# Intel's Smart Sound sits in between it is Intel's device, and the USB one is
# in the second, which is empty otherwise. One headset gives either, depending
# on the Windows it is plugged into, so both have to be read.
_PKEY_OWNER = "{B3F8FA53-0004-438E-9003-51A46E139BFC} 2"
_PKEY_BEHIND_OWNER = "{B3F8FA53-0004-438E-9003-51A46E139BFC} 39"
_PKEY_FORM_FACTOR = "{1DA5D803-D492-4EDD-8C23-E0C0FFEE7F0E} 0"
_SPEAKERS = 1                    # EndpointFormFactor in mmdeviceapi.h


def _own_speakers(props: dict) -> bool:
    """The speaker output of the computer's own sound card, which hardly ever
    comes or goes.

    Told by the kind of the output and not by its name, which Windows gives in
    its own language. A headset on USB calls itself speakers as well, and
    Bluetooth speakers do come and go, so neither counts. Headphones in the
    line-out of a desktop look just the same and can be followed, so this is
    good enough for a hint and not for a refusal.
    """
    path = f"{props.get(_PKEY_BEHIND_OWNER)} {props.get(_PKEY_OWNER)}"
    return (props.get(_PKEY_FORM_FACTOR) == _SPEAKERS
            and not any(bus in path for bus in ("USB", "BTH")))


def usb_ids_of(device_id: str) -> tuple[int, int] | None:
    """Vendor and product of the USB device behind an endpoint.

    Returns None if the endpoint is not on USB — Bluetooth, for example — or is
    gone from the system. Which of the two goes into the log: the headset is then
    not followed, and nothing else would say why.
    """
    import re
    for d in _enumerate():
        if d.id != device_id:
            continue
        props = d.properties or {}
        behind, owner = props.get(_PKEY_BEHIND_OWNER), props.get(_PKEY_OWNER)
        m = re.search(r"VID_([0-9A-F]{4})&PID_([0-9A-F]{4})", f"{behind} {owner}", re.I)
        if m:
            return int(m.group(1), 16), int(m.group(2), 16)
        # Without the last part of the path: it tells one unit from another, and
        # for Bluetooth it is the headset's own address. A log gets attached to
        # bug reports.
        behind, owner = (str(p).rpartition("\\")[0] or p for p in (behind, owner))
        _log.info("no dongle to watch: endpoint %s is not on USB (39: %s, 2: %s)",
                  device_id[-13:], behind, owner)
        return None
    _log.info("no dongle to watch: endpoint %s is not in the system", device_id[-13:])
    return None


def tied_microphones() -> set[str]:
    """Microphones that belong to some headset."""
    devs = list_devices(only_active=True)
    out = set()
    for d in devs:
        if d.is_output:
            m = microphone_of(d.id)
            if m is not None:
                out.add(m.id)
    return out


def standalone_microphone() -> str | None:
    """A microphone that belongs to no headset — usually the built-in one.

    We answer only when there is exactly one: if there are several, guessing
    which of them is "the main one" is above the program's station.
    """
    devs = list_devices(only_active=True)
    tied = {m.id for d in devs if d.is_output and (m := same_card_microphone(d.id))}
    free = [d for d in devs if not d.is_output and d.id not in tied]
    return free[0].id if len(free) == 1 else None


def note_default(device_id: str, is_output: bool = True) -> None:
    """We have just changed the default ourselves — no need to ask the system."""
    with _lock:
        _default_cache[is_output] = (device_id, time.monotonic())


class Presence:
    """The state of every audio endpoint — id and state, without properties.

    A full enumeration with properties costs about 300 ms, and this snapshot
    single milliseconds, so it can ask the system twice a second.

    We read the states themselves, not the list of active ones: on wireless
    headsets with a USB receiver the endpoint does not disappear when they are
    switched off, it changes state — and the difference in states shows what the
    composition of the list does not.
    The object must live on the thread that owns COM.
    """

    def __init__(self):
        # The enumerator is created once and lives with the thread. Creating COM
        # objects several times a second has already led, in this project, to the
        # audio service becoming unresponsive for the whole system.
        from pycaw.pycaw import IMMDeviceEnumerator
        self._enum = comtypes.cast(
            comtypes.CoCreateInstance(CLSID_MMDeviceEnumerator, IMMDeviceEnumerator,
                                      comtypes.CLSCTX_INPROC_SERVER),
            POINTER(IMMDeviceEnumerator))

    def read(self) -> dict[str, int]:
        coll = self._enum.EnumAudioEndpoints(EDATAFLOW_ALL, DEVICE_STATE_ALL)
        out = {}
        for i in range(coll.GetCount()):
            d = coll.Item(i)
            out[d.GetId()] = d.GetState()
        return out

    def close(self) -> None:
        self._enum = None


def set_default(device_id: str, include_communications: bool = True) -> bool:
    """Switch the sound and make sure the system agreed.

    Returns False if the default stayed the same after the switch. That does
    happen: a driver or a policy can refuse while still returning S_OK. The
    program used to record the intention as a fact — the tray icon showed
    headphones while the sound stayed in the speakers, and there was nothing to
    disprove it with.

    One switch takes about 90 ms. Rapid repeated calls are safe.
    """
    pc = comtypes.CoCreateInstance(CLSID_PolicyConfigClient, IPolicyConfig, comtypes.CLSCTX_ALL)
    roles = [ROLE_CONSOLE, ROLE_MULTIMEDIA]
    if include_communications:
        roles.append(ROLE_COMMUNICATIONS)
    for role in roles:
        pc.SetDefaultEndpoint(device_id, role)
    is_output = device_id.startswith(OUTPUT_PREFIX)
    note_default(device_id, is_output=is_output)
    # We check past the cache: we filled the cache ourselves a moment ago with
    # the value we wanted.
    actual = default_id(is_output=is_output, max_age=0.0)
    if actual == device_id:
        _log.info("default device: %s (roles %s)", device_id[-14:], roles)
        return True
    _log.error("the system did not accept the switch: asked for %s, got %s",
               device_id[-14:], actual[-14:] if actual else "nothing")
    note_default(actual, is_output=is_output) if actual else invalidate()
    return False
