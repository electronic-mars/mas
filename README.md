# Master Audio Switcher

A tray utility for Windows that moves the sound for you. Turn your headphones on
and the sound goes to them, the microphone too; turn them off and both come back.
It works even with a wireless headset on a USB dongle: Windows does not notice it
switching on, the program does. Anything else is one click on the tray icon.

![Switching to the headphones, the volume from 21 to 100 and back, then a wireless headset taking the sound and the microphone when it is switched on and giving them back when it is switched off](docs/demo/hero.gif)

## What it does

- **Automatic switching.** Tick your headphones once, one pair or all of them:
  radio, Bluetooth, wired. The moment they turn on, sound moves to them; when they
  turn off, it goes back to where it was. With several on, the ones turned on last
  have the sound. No click at all.
- **Wireless headsets on a USB dongle.** The dongle keeps the headset's audio
  endpoint alive whether it is powered on or off, so Windows never reports the
  change. Master Audio Switcher reads the dongle's own status report
  over HID — read-only, nothing is ever written to the device — so automatic
  switching works with them too.
- **One click on the tray icon** switches by hand, cycling through the devices
  you marked.
- **A microphone follows its headset**, and comes back when the sound does.
- **Volume mixer** with per-application levels.
- **Media keys** for the player that is actually in front.
- **A global hotkey** that works over a fullscreen game.

Nothing is sent anywhere. No telemetry, no accounts, no network calls except an
explicit check for a newer release.

## Screenshots

| The mixer and the themes | The compact window |
|---|---|
| ![Each application's volume from 21 to 100 and back, then the light, dark and system themes](docs/demo/tour.gif) | ![The compact window: the volume from 21 to 100 and back, the sound muted and back on](docs/demo/compact.gif) |

| A headset switched on | The mixer | The light theme |
|---|---|---|
| ![A wireless headset switched on has taken the sound and the microphone](docs/demo/headset.png) | ![The volume mixer: one program at 100, the others at 21](docs/demo/mixer.png) | ![The settings in the light theme](docs/demo/light.png) |
| **The volume at 100** | **The card after a switch** | **The compact window** |
| ![The devices page with the knob turned to 100](docs/demo/devices.png) | ![The card that shows where the sound went after a switch](docs/demo/switch.png) | ![The compact window: the knob, the player and mute](docs/demo/compact.png) |

Light theme, the welcome screen and the rest are in [docs/screens](docs/screens).

## Install

From the [Microsoft Store](https://apps.microsoft.com/detail/9N9J77WKQ4X6), which is the easy way: it installs and
updates the program for you, and Windows already trusts what the Store hands it.

Or take the installer or the archive from
[Releases](https://github.com/electronic-mars/mas/releases/latest). The installer
is per user and needs no administrator rights. The two are the same program; the
copy from here updates itself, the copy from the Store is updated by the Store.

The program is not code-signed, so Windows SmartScreen will warn about it:
**More info → Run anyway**. Every release carries `SHA256SUMS.txt`, and the
binaries are built in public by
[this workflow](https://github.com/electronic-mars/mas/actions) — you can check
what went into them. If an antivirus objects, that is a false positive worth
reporting to them; an unsigned program that synthesises keystrokes and reads HID
looks alarming to a heuristic, and there is nothing to be done about that short
of a paid certificate.

## Living in another program's panel

The program can be drawn by a companion program instead of sitting in the tray —
its own window already talks to it over a local interface, and that interface is
open to anyone on the machine who can find it. What to read, what to call, and
the one rule that comes with taking the tray icon away, are in
[docs/DOCK.md](docs/DOCK.md).

## Updating

**About → Check for updates.** It fetches the new installer, checks it and
restarts the program. Nothing happens without that press: there is no
background checking, and no version of this program contacts anything on its
own.

The check is a signature, not a checksum. Each release is signed on the build
server with a key that exists only in this repository's secrets, and the
program carries the public half compiled into it. An installer that key did not
sign is deleted rather than run — so nobody who does not hold the private key
can hand a running copy an executable, whatever they manage to put in front of
it. Windows does the checking, through its own CNG; there is no cryptography
written here.

If you installed from the Microsoft Store, there is no button: the Store brings
updates on its own, and it does it better. Same program, same build — it asks
Windows which of the two it is.

## Requirements

- Windows 11 (Windows 10 should work; less tested)
- [WebView2 runtime](https://developer.microsoft.com/microsoft-edge/webview2/) —
  present on Windows 11 by default

## Running from source

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m mas
```

Building the executable:

```
.venv\Scripts\pyinstaller build\mas.spec --distpath build\mas --workpath build\work
```

Note: PyInstaller does not re-embed the application icon when only the `.ico`
changes. Delete `build\work` first, or you will ship the previous icon.

Tests:

```
.venv\Scripts\python tests\test_smoke.py
.venv\Scripts\python tests\test_device_icons.py
```

## Wireless headsets

One dongle is recognised out of the box: **HyperX Cloud Flight S** (`0951:16EA`).

Any other one the program works out for itself. Settings → Diagnostics → Teach
this dongle asks you to switch the headset on and off twice, watches what the
dongle says each time, and finds the byte that changes with it. Two cycles and
not one, because a battery reading also differs between a single on and a single
off — and a byte that only looked like the state would mean headphones seizing
the sound at random.

The answer is saved on your machine and takes effect immediately: no release to
wait for. It is not sent anywhere. At the end there is a button that opens a
report already filled in, and pressing it is what adds your headset to the next
version for everyone else who owns one — but that press is yours to make.

## Languages

Twenty-two: English, Russian, Ukrainian, German, Spanish, French, Italian,
Portuguese, Polish, Czech, Dutch, Swedish, Hungarian, Romanian, Greek, Turkish,
Indonesian, Vietnamese, Thai, Chinese, Japanese, Korean.

English, Russian and Ukrainian are written by hand. The rest are machine
translated and then checked — corrections are very welcome, and they are the
easiest thing to contribute: the strings are one JSON file per language in
`src/mas/ui/locales/`, and adding a language is dropping a file in.

`tools/translate_locales.py` fills in what is missing from the English source;
it needs a `DEEPSEEK_API_KEY` and sends only the keys a language does not have
yet.

## Contributing

Fixing a translation is the easiest and most useful thing to do — see
[CONTRIBUTING.md](CONTRIBUTING.md), which also explains how to get a wireless
headset added.

## Ways to say thanks

If one of my programs saved you some time and you want to say thanks, pick
whatever is easiest for you. It buys time to keep working on them.

**[Ways to say thanks →](https://electronic-mars.github.io/#support)**

## Privacy

Nothing is collected and nothing is sent. The details, including what the log
contains before you attach it to a bug report, are in [PRIVACY.md](PRIVACY.md).

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).

Third-party components and their licenses: [THIRD-PARTY.md](THIRD-PARTY.md).
Icons are from the free [Hugeicons](https://hugeicons.com) set (MIT).
