# Changelog

One section per release, newest first. Version numbers follow
[semantic versioning](https://semver.org/).

## 1.4.0

- automatic switching works with any number of headphones, on a USB receiver,
  Bluetooth or a cable. The ones switched on last have the sound; when they go
  off, it returns to the device before them, passing over any that is off by then,
  and in the end to the speakers. Ones going off that do not have the sound change
  nothing, and neither does anything after you have moved the sound away by hand,
  until headphones are switched on again. Each receiver is listened to on its own;
- the settings have a switch for every pair instead of a list to choose one from.
  The computer's own speakers are not offered: they are always there, so choosing
  them meant that nothing ever switched. Where an earlier version had them chosen
  and a headset the program knows has been connected, the headset takes their
  place by itself, once;
- a known headset is recognised by the name of its output as well, where Windows
  does not give its USB address;
- the log lists every output at the start, what it is connected through and
  whether the sound follows it.

## 1.3.1

- Glass: every section stands on a plate of its own, under its icon on a coloured
  tile, and the chosen tab or option is a white pill. The settings used to read as
  one long list.

## 1.3.0

- a new look, and a choice of three under Settings, Appearance, Style. Standard
  is the same instrument in teal instead of orange. Glass is an ordinary Windows
  window on Windows' own frosted glass, dark or light with the theme: no knob and
  no display, a plain slider, and the explanations of the settings in tooltips.
  Classic is the program exactly as it was, orange and all. The notifications and
  the volume card follow the choice. The frosted glass needs Windows 11 22H2;
  before that the same skin stands on a plain colour;
- a new icon: a speaker ringed by two arrows. It is also among the icons a device
  can have in the tray, together with its second version, a speaker cabinet with
  the same ring;
- a wireless headset on a USB receiver is recognised whichever driver Windows
  uses for it. Its USB address was read from a field that is filled in only
  where Intel's audio driver sits in between; with the standard driver the
  program found nothing, did not follow the headset and did not offer to be
  taught it;
- a recognised headset is followed without being asked: "Watch the USB receiver"
  is on from the start. An "off" saved by an earlier version is replaced once,
  because it was written for everybody; switched off now, it stays off. A
  headset that was taught and then switched off by hand stays off as well;
- choosing the computer's own speakers for automatic switching now shows a hint
  under the list. They hardly ever come or go, so there was nothing to react to:
  the setting looked broken, and nothing said why;
- a key pressed on a closed list in the settings opens it. It used to choose the
  next line, or the one starting with that letter, and to save it at once: enough
  to look at the list, close it and press Down for another device to be chosen;
- the window opens at its full size. It used to come up smaller by the frame
  Windows gives a window, and grew after a trip to the mini view and back;
- the log names the device chosen for automatic switching, says why a headset is
  not followed, and begins with the version of the program and the build of
  Windows. Two states of an audio output, "not present" and "not plugged in", had
  their names swapped in it;
- a device chosen in Windows itself counts as chosen. Moved off the headset
  there, the sound stays where it was put when the headset is switched off;
  moved onto the headset there, it goes back to the device it came from. Only
  switches made in the program used to be remembered;
- a microphone switched off stays off when the headset brings its own: the
  person used to be heard. On the way back the program switches on only a
  microphone it had switched off itself;
- the microphone chosen by hand comes back with the speakers even when the
  speakers' sound card has a microphone socket of its own. The socket used to
  be taken for a headset's microphone and chosen instead;
- "next" on the last track no longer turns the player over to the media key for
  the rest of the session, where the following pause could reach another player;
- a program that has just been closed is no longer shown in the mixer as the
  system sounds;
- long tab names keep clear of the tab's outline. "Einstellungen",
  "Inställningar" and "Налаштування" ran into it; such a tab is now a little
  wider than the others. "Про програму" is back on one line;
- the hints on the knob, the player keys and the two window buttons follow the
  chosen language, on the screen and in a screen reader. They were in English
  everywhere;
- Thai, Chinese, Japanese and Korean headings and buttons are set without the
  wide spacing between letters, which is meant for capitals.

## 1.2.0

- seven more languages: Swedish, Hungarian, Romanian, Greek, Indonesian,
  Vietnamese and Thai, twenty-two in all. A Windows set to one of them opens
  the program in it on the first run, as with the others;
- a game or a program running as administrator shows up in the mixer, with a
  letter for an icon. It used to be left out, and the mixer then asked for
  the list again several times a second for as long as it played;
- with every output device switched off or unplugged, the program waits
  quietly for one to come back instead of asking Windows ten times a second;
- the "playing 0 of 6" line above the mixer is gone: the level line under
  each application already shows which ones play, and in Ukrainian the "з"
  read as the digit 3;
- About: "Developer website" in place of the GitHub button, and "Support the
  project" leads to the support page of that site;
- smaller fixes: settings are saved one at a time; the headset receiver is
  never listened to twice; the tray icon is redrawn for a new theme from one
  thread only; a notch at the very end of the wheel card brings it back; a
  second press of Install does not download the update twice; a language or
  device picked from a list that could not be saved shows what is really set.

## 1.1.4

- the mouse wheel over the tray icon turns the volume, two per cent a notch as
  in Windows, and brings up the card with the device and the level; it fades a
  moment after the last notch. A mere pass of the pointer brings nothing up any
  more. The switch is in Controls, in place of the card on hover;
- a crash after many hours of running is gone: the headset receiver was read
  with a request cancelled every half second of silence, and Windows finished
  the cancelled one into memory already freed. Now one read waits for as long
  as it takes, and is cancelled only when listening stops;
- the sound being off or on belongs to the person, not to a device: muted on
  the speakers and unmuted in the headphones, the speakers come back on when
  the sound returns to them. Windows keeps the state per device, so they used
  to stay muted. Carried on every switch, ours or not, the moment it happens.

## 1.1.3

- every string in all fifteen languages went through a plain-language review
  (two free models per language, then by hand): "Switch" instead of "Turn
  on" on a device row, no more "byte", "runtime" or "release" in a hint,
  "USB receiver" instead of "dongle", the polite form throughout, and the
  half-sentences ("the left click goes through", "sound goes back") finished.

## 1.1.2

- the microphone has two ways and nothing else: with the headphones (the
  headset's microphone while they play, the laptop's otherwise), or the one
  picked by hand, which stays. The switch is in the list itself; the "main"
  mark, the microphone-per-output setting and the settings toggle are gone;
- a microphone picked by hand takes the calls with it: Discord and Teams used
  to stay on the old one, and the list showed the new one as working;
- the word under the microphone in use is the truth: "Works" in green only
  when it is not muted and serves the calls too, otherwise "Muted" or "Not
  for calls" in red;
- every decision about the microphone is written to the log, "already there"
  included: it used to fall silent for half an hour of switching;
- the mini-view button no longer comes up outlined when the window is shown
  and the page learns it is shown before the window is given the focus.

## 1.1.1

- the card on the tray icon waits for two seconds of the pointer resting there
  and can be switched off in Controls;
- "hide when left in the background" waits twenty seconds of the window standing
  behind others with the pointer off it, instead of going at the first popup;
- the mini-view button no longer comes up outlined when the window is brought
  forward from the tray while already open.

## 1.1.0

A redesign, every piece of it compared blind against the old screens before it
went in.

- the front panel has one display: the device playing, the volume in segment
  digits with the signal beside it, and a volume bar that turns with the knob
  and can be dragged instead of it; a fourth key switches the sound off;
- the device list is one card: each device by its own name ("HyperX Cloud
  Flight S") with what it is underneath ("Headphones"), a green "Playing now"
  on the one playing;
- sound input: a key on the microphone row switches it off; the main
  microphone is picked with a round mark and remembered across restarts; a
  microphone can be pinned to each output in the settings, automatic by default;
- the mixer: one grid, a live level under every slider, a mark and a count of
  the applications making sound;
- the notification after a switch is a card with the volume, and the same card
  with the track comes up while the pointer rests on the tray icon;
- the first run shows the taskbar, the icon and what a click does, and lets the
  devices it goes through be ticked right there;
- the window can hide itself when another window is clicked (Controls, off by
  default).

## 1.0.9

- the sound after a switch is two soft short notes instead of a hard beep;
- the window no longer opens with the mini-view button outlined and its
  tooltip hanging over the desktop: the engine gave that button the focus as
  though it had been reached with the keyboard.

## 1.0.8

- headphones chosen by hand give the sound back when they are switched off,
  just as the ones the program took by itself. Any manual switch used to drop
  that, including a switch onto the headphones: switched away and back by hand,
  the headset was turned off and the sound stayed on it, silent. Choosing a
  microphone by hand no longer affects it at all.

## 1.0.7

Three things the speed-up in 1.0.6 got wrong, found in review:

- a headset plugged in could be missed: the device list was re-read before the
  change was reported, and a read failing on a device half-way through
  arriving lost the change;
- a click within two seconds of Windows switching the sound on its own could
  land on the device already playing and do nothing;
- turning the volume right after pressing the mute key could leave the sound
  off.

## 1.0.6

- a click on the Master Control Dock widget switches in a fifth of a second
  again; it had come to take two and a half, and up to ten on a bad day. The
  dock asks for the state every second, and every third question enumerated
  all fifty audio endpoints of the system while each one built a new device
  enumerator — enough to keep the Windows audio service busy for everybody,
  including this program's own switches. The answers now come from what the
  program already watches in its own thread, in two milliseconds;
- switched-off sound is visible: the volume window shows a crossed speaker in
  place of the number, the tray icon gets a cross in its corner, and in the
  mixer the speaker tile changes and a muted application gets a mark on its
  icon. It used to show only as a greyed row in the mixer, and a person with
  the sound off by a keyboard key had to find the cause in Windows;
- turning the knob or a mixer slider switches the sound back on, as the Windows
  slider does;
- `dock_hello` also answers the volume and whether the sound is off.

## 1.0.5

- the tray icon beside the dock widget is the person's choice. Master Control
  Dock can draw this program as a widget; whether the tray icon stays as well is
  a switch in Controls, shown only while a dock is actually drawing us, and on
  by default. The dock must now say it is showing the widget, not merely that
  it is alive — a dock that answered for an hour without drawing anything used
  to keep the icon the whole time (docs/DOCK.md, protocol 2);
- starting the program while it is already running opens its window instead of
  leaving in silence, which with no icon anywhere looked like a program that
  would not start;
- a tray icon held back from a start at sign-in and shown later did not always
  appear; every show now clears its place first;
- a settings file that parses but holds the wrong shapes no longer leaves the
  program alive and useless — each key goes back to its default when wrong;
- the notification after a switch cost a quarter of a second of processor to
  draw; it costs nothing now;
- a content-security policy on the window, for the day a device name is not
  escaped somewhere: the page holds the key to the program.

## 1.0.4

The first minute of the program, taken apart after it was installed on a second
machine and looked broken while working perfectly.

- every device gets its own icon before anybody picks one, guessed from its
  name in English and Russian. They all used to wear the same picture, so the
  laptop and the headset looked identical and the tray icon did not change when
  the sound moved between them. A headset's microphone is drawn as a headset;
  the one built into the laptop, as the laptop;
- notifications are on out of the box. Switching sound is invisible, and without
  them a click that worked said nothing at all;
- the microphone follows the headset out of the box, and goes back when the
  sound does;
- a monitor is no longer put into the switching list on first run: most have no
  speaker, and the very first click would have sent the sound into silence.
  Screens are recognised by the graphics driver in their name;
- the welcome screen teaches the two clicks that matter, draws which mouse
  button is meant, and makes the one sentence people miss — that Windows hides
  new tray icons — a card of its own instead of grey small print;
- teaching an unknown headset dongle moved from Diagnostics into the headphones
  section, next to automatic switching, which it is the other half of. That
  setting is called "Automatic switching" now, which is what people search for;
- clicking the tray icon brings the window forward when it is open but buried
  under another program. It used to hide it — a click spent on putting away
  something nobody could see;
- a headset dongle plugged in after the program started is noticed. The
  listener looked for it once, at startup, and gave up for the whole session if
  it was not there — a week with the dongle out of the laptop, and the headset
  could no longer switch the sound on or off. And the sound is no longer handed
  to a headset the dongle says is switched off;
- Master Control Dock can draw this program as one of its widgets instead of a
  tray icon. The icon always comes back on its own if the dock stops answering.
  How a companion program finds and talks to this one is in docs/DOCK.md.

## 1.0.3

- the window opens on machines whose port range starts low. The interface is
  served over a local address, Windows was asked for any free port, and it could
  hand out one that the browser engine refuses to load a page from — the window
  then came up empty with ERR_UNSAFE_PORT. Seen in the wild on 1723, which is
  PPTP. The port is now chosen above all of them.

## 1.0.2

- clicking the tray icon brings the window in front of what is already open. It
  did appear before — behind the browser, behind the editor — because Windows
  gives the foreground to whoever the person last interacted with, and clicking a
  tray icon counts as talking to the shell, not to us;
- the tray icon is the right one from the moment it appears. It used to show the
  default speakers and change to the real device a second later, at the wrong
  size on a scaled display into the bargain.

## 1.0.1

- the update button now finishes what it starts. In 1.0.0 the program handed
  over to the installer and quit, and the installer — running silently, with
  nobody to answer its questions — took the safe default for both of them and
  gave up: first because the program was still closing, then because the program
  will not close on request, since closing its window means going to the tray.
  The installer now ends the running copy itself and starts the new one. Anyone
  on 1.0.0 gets this by pressing update: the fix is in the installer that arrives,
  not in the copy that is running.

## 1.0.0

The first public release.

- switching audio by clicking the tray icon, cycling through the devices you
  marked;
- priority device: sound moves to it the moment it appears and returns when it
  goes away;
- watching a wireless headset through its USB dongle (HyperX Cloud Flight S),
  plus a learning mode for unknown dongles;
- volume mixer with per-application levels;
- media keys aimed at the player that is actually in front, with verification
  that the command was obeyed;
- a global hotkey that works over a fullscreen game;
- the microphone follows its headset and comes back afterwards;
- a window in the spirit of Braun instruments: dark and light themes, a compact
  view, a first-run welcome;
- an icon set built on Hugeicons: 44 devices and marks in seven sizes, plus 32
  interface icons;
- fifteen languages, with the interface opening in the language Windows is set
  to on the first run;
- a nominated player: media commands address it whatever else is playing, and
  starting it pauses the others.
