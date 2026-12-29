import { call } from './api.js';
import { LANGUAGES, ensureLang, loadLanguages, setLang, t } from './i18n.js';

// The order defines how the palette looks: sound first, then screens, then what
// goes on your head, then connectors, and marks at the end. The names are keys:
// they are stored in the device config, so every old one stays even if the
// drawing has changed.
const GLYPHS = [
  'speakers', 'edifier-r1700bts', 'soundbar', 'jbl-charge',
  'marshall-emberton-ii', 'homepod-mini', 'sonos-era-100',
  'tv', 'monitor', 'laptop', 'thinkpad', 'alienware-m18-r2',
  'headphones', 'headset', 'hyperx-cloud', 'earbuds', 'galaxy-buds',
  'sony-xm5', 'razer-kraken', 'powerbeats-pro-2',
  'microphone', 'hdmi', 'usb', 'bluetooth',
  'mark-cat', 'mark-clover', 'mark-duck', 'mark-wink', 'mark-ghost',
  'mark-skull', 'mark-reactor', 'mark-brain', 'mark-gamepad', 'mark-joystick',
  'mark-nintendo', 'mark-spotify', 'mark-vr', 'mark-ipod', 'mark-cassette',
  'mark-nfc', 'mark-crown', 'mark-bird', 'speaker-desk', 'speaker-radio',
  'mark-saturn', 'mark-saturn-speaker'];

const AVATAR_COLORS = ['#F0453A', '#4A154B', '#1DB954', '#5865F2', '#0A84FF', 'var(--avatar)', '#8E44AD'];

let state = null;
let mixerData = null;
let activeTab = 'devices';
let knobValue = 0;
let knobBusy = false;

const $ = (id) => document.getElementById(id);
const playBtn = document.querySelector('.tbtn[data-media="play"]');
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
// Icon next to a section heading. Through a mask rather than <img>: the colour
// has to come from the text, otherwise the icon would stay black on the dark
// panel.
const secIcon = (n) => `<span class="secico" style="-webkit-mask-image:url(icons/ui/${n}.svg);mask-image:url(icons/ui/${n}.svg)"></span>`;
// The palette shows the icon at 31 CSS pixels, so it needs the native 32-pixel
// version. Downscaling the 64-pixel one here eats the thin lines.
const iconDark = (n, size = 32) => `icons/devices/${GLYPHS.includes(n) ? n : 'speakers'}_dark_${size}.png`;
const iconLight = (n, size = 32) => `icons/devices/${GLYPHS.includes(n) ? n : 'speakers'}_light_${size}.png`;
const glyphSrc = (n, size = 32) => (document.documentElement.dataset.theme === 'light'
  ? iconLight(n, size) : iconDark(n, size));
const ICON_DENSITIES = [[32, 1], [40, 1.25], [48, 1.5], [64, 2]];
const glyphSrcset = (n, forceLight = false) => ICON_DENSITIES.map(([size, density]) => {
  const light = forceLight || document.documentElement.dataset.theme === 'light';
  return `${light ? iconLight(n, size) : iconDark(n, size)} ${density}x`;
}).join(', ');

// --------------------------------------------------------------- LCD windows
// Seven segments, like on a real panel: three volume digits and a percent sign.
const SEG_BOX = { a: [3, 0, 8, 3], b: [11, 3.4, 3, 6.7], c: [11, 13.9, 3, 6.7],
  d: [3, 21, 8, 3], e: [0, 13.9, 3, 6.7], f: [0, 3.4, 3, 6.7], g: [3, 10.5, 8, 3] };
const DIGITS = ['abcdef', 'bc', 'abdeg', 'abcdg', 'bcfg', 'acdfg', 'acdefg',
  'abc', 'abcdefg', 'abcdfg'];
const SEG_ORDER = 'abcdefg';

// Ten bars — as many as on the instrument meters of those years, and exactly as
// many as fit in the narrowest position of the window.
const BARS = 10, BAR_W = 4, BAR_GAP = 2.6, BAR_MIN = 7, BAR_MAX = 24, BAR_H = 25;

function buildDigit() {
  // Leaned a few degrees, the way segment displays are cut: upright digits read
  // as a font, not as glass.
  const rects = [...SEG_ORDER].map((s) => {
    const [x, y, w, h] = SEG_BOX[s];
    return `<rect class="lseg" data-seg="${s}" x="${x}" y="${y}" width="${w}" height="${h}" rx=".9" transform="skewX(-6) translate(1.6 0)"/>`;
  }).join('');
  return `<svg class="dg" viewBox="0 0 15.5 24" width="22" height="34">${rects}</svg>`;
}

// The volume bar under the digits: as many cells as there is room for, lit up
// to the volume with a taller one where it stands — the thumb. It turns with
// the knob and can be dragged instead of it.
const CELLS = 30;

function buildLcd() {
  // Left: three digits and a percent sign. The sign is always lit — it belongs
  // to the scale, not to the value, exactly like a symbol printed on the glass.
  $('lcd-vol').innerHTML = buildDigit().repeat(3)
    + `<svg class="pctsvg" viewBox="0 0 10 24" width="8" height="19">
         <rect class="pct" x="0" y="4" width="3.4" height="3.4" rx=".9"/>
         <rect class="pct" x="6.6" y="16.6" width="3.4" height="3.4" rx=".9"/>
         <line class="pct" x1="1.5" y1="20.4" x2="8.5" y2="4.6"
               stroke-width="2.1" stroke-linecap="round"/>
       </svg>`
    // Sound switched off: a crossed speaker in place of the number, in the
    // same ink. The knob keeps the level, as Windows does.
    + `<svg class="lcdmute" viewBox="0 0 30 24" width="30" height="24">
         <path class="pct" d="M2 8.5h5l6-5v17l-6-5H2z" stroke-width="1" stroke-linejoin="round"/>
         <path class="pct" d="M17.5 8l7.5 8M25 8l-7.5 8" fill="none" stroke-width="2.4" stroke-linecap="round"/>
       </svg>`;

  // Right: a staircase of bars. It grows to the right, so one glance shows how
  // loud it is without counting segments.
  const w = BARS * BAR_W + (BARS - 1) * BAR_GAP;
  const bars = Array.from({ length: BARS }, (_, i) => {
    const h = BAR_MIN + (BAR_MAX - BAR_MIN) * i / (BARS - 1);
    const x = i * (BAR_W + BAR_GAP);
    return `<rect class="lseg" data-bar="${i}" x="${x}" y="${(BAR_H - h).toFixed(2)}"
              width="${BAR_W}" height="${h.toFixed(2)}" rx="1"/>`;
  }).join('');
  $('lcd-lvl').innerHTML = `<svg viewBox="0 0 ${w} ${BAR_H}" width="${w}" height="${BAR_H}">${bars}</svg>`;
  $('volbar').innerHTML = '<i></i>'.repeat(CELLS);
}

function paintVolumeBar(value) {
  const thumb = Math.round(value / 100 * (CELLS - 1));
  $('volbar').querySelectorAll('i').forEach((c, i) => {
    c.className = i === thumb ? 'tip' : i < thumb ? 'on' : '';
  });
}

function paintVolume(pct) {
  const text = String(Math.round(pct)).padStart(3, ' ');
  $('lcd-vol').querySelectorAll('svg').forEach((svg, i) => {
    if (i > 2) return;                       // the fourth one is the percent sign
    const ch = text[i];
    // No ghost of a digit in front of the number: an unlit "8" before "62"
    // read as a third digit that had failed.
    svg.style.visibility = ch === ' ' ? 'hidden' : '';
    const lit = ch === ' ' ? '' : DIGITS[+ch];
    svg.querySelectorAll('.lseg').forEach((r) => {
      r.classList.toggle('on', lit.includes(r.dataset.seg));
    });
  });
}

/** Level in decibels, not in fractions: quiet sound is otherwise invisible. */
function toLevel(peak) {
  if (peak <= 0.0005) return 0;
  return Math.max(0, Math.min(1, (20 * Math.log10(peak) + 50) / 50));
}

function paintLevel(level, hold) {
  const lit = Math.round(level * BARS);
  const peakBar = hold > 0.02 ? Math.min(BARS - 1, Math.round(hold * BARS) - 1) : -1;
  $('lcd-lvl').querySelectorAll('.lseg').forEach((r, i) => {
    const on = i < lit;
    r.classList.toggle('on', on);
    // The peak mark is a hollow segment: that is how real meters show it, and
    // it does not compete with the filled bars.
    r.classList.toggle('peak', !on && i === peakBar);
  });
}

// The bridge is polled five times a second — too rarely for a needle. Between
// answers the level is eased along: fast rise, slow fall, like a real meter.
// The peak is held and then quietly settles.
let lvlTarget = 0, lvlNow = 0, lvlHold = 0, lvlHoldAt = 0;

// A hidden window keeps painting: WebView2 does not consider it invisible, and
// document.hidden stays false. So Python is the one that reports the hiding and
// we stop the frames — otherwise the program draws 165 frames per second around
// the clock for a picture nobody sees.
let painting = false;

function meterFrame(t) {
  if (!painting) return;
  lvlNow += (lvlTarget - lvlNow) * (lvlTarget > lvlNow ? 0.45 : 0.07);
  if (lvlNow >= lvlHold) { lvlHold = lvlNow; lvlHoldAt = t; }
  else if (t - lvlHoldAt > 850) lvlHold = Math.max(lvlNow, lvlHold - 0.005);
  paintLevel(lvlNow, lvlHold);
  requestAnimationFrame(meterFrame);
}

function setPainting(on) {
  if (on === painting) return;
  painting = on;
  if (on) requestAnimationFrame(meterFrame);
}

// -------------------------------------------------------------------- knob
const TICKS = 41, ARC_START = -135, ARC_SPAN = 270, C = 65, R = 55;

function buildTicks() {
  const svg = $('ticks');
  svg.innerHTML = '';
  for (let i = 0; i < TICKS; i++) {
    const a = (ARC_START + ARC_SPAN * i / (TICKS - 1)) * Math.PI / 180;
    const c = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    c.setAttribute('cx', (C + R * Math.sin(a)).toFixed(2));
    c.setAttribute('cy', (C - R * Math.cos(a)).toFixed(2));
    c.setAttribute('r', i % 10 === 0 ? 1.9 : 1.2);
    svg.appendChild(c);
  }
}

// The ring shows volume only. The signal level moved to the right-hand window
// and the "breathing" of the ticks is gone: the same value must not live in two
// places.
function paintKnob(value) {
  const lit = Math.round(value / 100 * (TICKS - 1));
  $('ticks').childNodes.forEach((d, i) => {
    d.setAttribute('fill', i <= lit ? 'var(--acc)' : 'rgba(128,128,128,.22)');
  });
  $('ind').style.transform = `rotate(${ARC_START + ARC_SPAN * value / 100}deg)`;
  $('knob').setAttribute('aria-valuenow', Math.round(value));
  paintVolume(value);
  paintVolumeBar(value);
  // The glass skin has no digits of glass and no cells: a number and a slider.
  $('vol-pct').textContent = `${Math.round(value)}%`;
  $('volbar').style.setProperty('--vol', value / 100);
}

// One call in flight per lane; the extra ones on the way collapse into the last
// value. Without this every mouse move spawned its own request: a hundred
// requests per second, each on its own thread and three milliseconds per COM
// write, arriving out of order — and the volume settled on a stale value even
// though the knob on screen stood in the right place.
const inFlight = new Map();

function push(lane, method, payload) {
  const job = inFlight.get(lane);
  if (job) { job.next = payload; return; }
  const state = { next: null };
  inFlight.set(lane, state);
  (async () => {
    let send = payload;
    while (send) {
      try { await call(method, send); } catch { /* window is closing */ }
      send = state.next;
      state.next = null;
    }
    inFlight.delete(lane);
  })();
}

function setKnob(value, { push: send = true } = {}) {
  knobValue = Math.max(0, Math.min(100, value));
  paintKnob(knobValue);
  if (send) {
    push('master', 'set_master', { value: knobValue / 100 });
    // Turning switches the sound back on (see set_volume in Python); the
    // number comes back now rather than at the next poll.
    showMuted(false);
  }
}

const FINE = 0.25;      // with Shift held down — fine adjustment
const R_DEAD = 8;       // right at the axis the cursor angle is undefined
const OVER = 15;        // how many points of "overturn" past the stop we tolerate

/** Angle of a point relative to the knob centre: 0 at the top, clockwise. */
function angleAt(cx, cy, x, y) {
  return Math.atan2(x - cx, cy - y) * 180 / Math.PI;
}

/** Angle difference reduced to the nearest direction: ±180°. */
const shortest = (d) => ((d + 540) % 360) - 180;

// The microphone key: raised and green while the microphone hears, pressed in
// and red while it is switched off.
let micMuted = false;
let micCalls = '';   // the microphone Windows uses for calls, from the meter

function paintMicKey(off, calls = micCalls) {
  micMuted = off;
  micCalls = calls;
  const key = $('btn-micmute');
  if (!key) return;
  key.classList.toggle('off', off);
  key.setAttribute('aria-pressed', off);
  key.querySelector('span').textContent = off ? t('mic_off') : t('mic_on');
  key.title = off ? t('unmute') : t('mute');
  // One word under the microphone in use, and green only when it is the truth:
  // muted, or the calls on some other microphone, is red with the reason.
  const now = $('mic-now');
  if (!now) return;
  const cur = state?.inputs?.find((d) => d.is_default);
  const bad = off ? t('mic_muted_s') : (cur && calls && calls !== cur.id) ? t('mic_not_calls') : '';
  now.classList.toggle('off', !!bad);
  now.textContent = bad || (state?.settings?.switch_microphone ? t('mic_works') : `${t('mic_works')} · ${t('mic_by_hand')}`);
}

// The level of the microphone in use. Windows only measures a microphone while
// something is recording from it; otherwise this stays dark, which is the truth.
function paintMicMeter(peak) {
  const cells = document.querySelectorAll('#mic-meter i');
  const lit = micMuted ? 0 : Math.round(toLevel(peak) * cells.length);
  cells.forEach((c, i) => c.classList.toggle('on', i < lit));
}

// Switched off: a crossed speaker in place of the digits and the mute key
// pressed in. The volume stays where it was, as in Windows.
function showMuted(on) {
  $('lcd-vol').classList.toggle('muted', on);
  $('vol-pct').classList.toggle('muted', on);
  const key = $('btn-mute');
  key.classList.toggle('down', on);
  key.setAttribute('aria-pressed', on);
  key.title = on ? t('unmute') : t('mute');
  key.setAttribute('aria-label', key.title);
}

// Dragging the volume bar: the same lane as the knob, so the two never argue.
function wireVolumeBar() {
  const bar = $('volbar');
  const at = (ev) => {
    const r = bar.getBoundingClientRect();
    return Math.max(0, Math.min(100, (ev.clientX - r.left) / r.width * 100));
  };
  bar.addEventListener('pointerdown', (e) => {
    bar.setPointerCapture(e.pointerId);
    knobBusy = true;
    setKnob(at(e));
    const move = (ev) => setKnob(at(ev));
    const up = () => {
      bar.removeEventListener('pointermove', move);
      bar.removeEventListener('pointerup', up);
      setTimeout(() => { knobBusy = false; }, 250);
    };
    bar.addEventListener('pointermove', move);
    bar.addEventListener('pointerup', up);
  });
}

function wireKnob() {
  const el = $('knob');
  let dragging = false, cx = 0, cy = 0, prev = 0, raw = 0;

  el.addEventListener('pointerdown', (e) => {
    // The grab point is bound hard to the cursor: from there the knob follows
    // its angle exactly, as if it were held by that point. The offset between
    // the grab point and the pointer mark is kept, so the mark does not jump
    // under the cursor.
    const r = el.getBoundingClientRect();
    cx = r.left + r.width / 2;
    cy = r.top + r.height / 2;
    prev = angleAt(cx, cy, e.clientX, e.clientY);
    raw = knobValue;
    dragging = knobBusy = true;
    el.classList.add('grabbing');
    el.setPointerCapture(e.pointerId);
    e.preventDefault();
  });

  el.addEventListener('pointermove', (e) => {
    if (!dragging) return;
    if (Math.hypot(e.clientX - cx, e.clientY - cy) < R_DEAD) return;
    // The angle is unwrapped step by step: the difference from the PREVIOUS
    // angle is always small, so reducing it to ±180° is safe and going round
    // through the bottom of the knob does not flip the sign. The old code
    // measured the angle from the grab point, and there that reduction cut off
    // half the scale and flipped the sign on a swing larger than 180°.
    const a = angleAt(cx, cy, e.clientX, e.clientY);
    const step = shortest(a - prev) * 100 / ARC_SPAN;
    prev = a;
    // The raw value goes past the stop, but no further than OVER: the binding
    // to the grab point is kept (the knob picks up at the same angle where the
    // stop was left), yet you can no longer wind it up "on credit" for half a
    // turn.
    raw = Math.max(-OVER, Math.min(100 + OVER, raw + step * (e.shiftKey ? FINE : 1)));
    setKnob(raw);
  });

  const release = () => {
    if (!dragging) return;
    dragging = false;
    el.classList.remove('grabbing');
    setTimeout(() => { knobBusy = false; }, 250);
  };
  el.addEventListener('pointerup', release);
  el.addEventListener('pointercancel', release);

  const onWheel = (e) => {
    // On glass there is no knob to turn the wheel over, the slider stands in for it.
    if (e.currentTarget !== el && document.documentElement.dataset.skin !== 'glass') return;
    e.preventDefault();
    knobBusy = true;
    setKnob(knobValue + (e.deltaY < 0 ? 2 : -2));
    clearTimeout(el._t);
    el._t = setTimeout(() => { knobBusy = false; }, 400);
  };
  for (const it of [el, $('volbar')]) it.addEventListener('wheel', onWheel, { passive: false });

  el.addEventListener('keydown', (e) => {
    // The arrows were here; the rest is what anyone who reaches a slider by
    // keyboard tries next, and what every other slider in Windows answers to.
    const step = { ArrowUp: 2, ArrowRight: 2, ArrowDown: -2, ArrowLeft: -2,
      PageUp: 10, PageDown: -10 }[e.key];
    if (step) { e.preventDefault(); return setKnob(knobValue + step); }
    if (e.key === 'Home') { e.preventDefault(); return setKnob(0); }
    if (e.key === 'End') { e.preventDefault(); return setKnob(100); }
  });
}

// ----------------------------------------------------------------- mini view
// The order matters and is the same in both directions: first fix up the page,
// wait for a frame, and only then ask Python to resize the window. When
// expanding, the page manages to lay itself out while the window is still
// clipped, and the new area arrives with the content already in place —
// otherwise you see an empty background for a frame.
let mini = false;
let miniBusy = false;

function applyMini(on) {
  mini = on;
  document.documentElement.classList.toggle('mini', on);
}

async function toggleMini(on) {
  if (miniBusy) return;
  miniBusy = true;
  try {
    if (on) openTab('devices');
    applyMini(on);
    await new Promise(requestAnimationFrame);
    const height = on ? Math.ceil($('console').getBoundingClientRect().bottom + 12) : null;
    await call('set_mini', { on, height });
  } catch (e) { /* window is closing */ } finally { miniBusy = false; }
}

// ---------------------------------------------------------------------- tabs
function openTab(name) {
  if (!['devices', 'mixer', 'settings', 'about'].includes(name)) name = 'devices';
  activeTab = name;
  document.querySelectorAll('.tab').forEach((b) =>
    b.setAttribute('aria-selected', String(b.dataset.tab === name)));
  for (const p of ['devices', 'mixer', 'settings', 'about'])
    $(`panel-${p}`).classList.toggle('hidden', p !== name);
  $('console').classList.toggle('hidden', name !== 'devices');
  $('scroller').scrollTop = 0;
  if (name === 'mixer') refreshMixer();
  updateFade();
}

function updateFade() {
  const s = $('scroller');
  $('fade').classList.toggle('hidden', s.scrollHeight - s.clientHeight < 6);
}

// -------------------------------------------------------------- devices tab
// A row: the device by its own name, what it is underneath, and on the one
// playing now a green "Playing now". The whole row is the drag handle and the
// switch; the tile is the icon picker. The "Enable" pill only shows on hover,
// to say what a click on the row does.
function deviceRow(d, { draggable = false, active = false } = {}) {
  const what = d.purpose ? esc(d.purpose) : '';
  const sub = active
    ? `<span class="now">${t('playing_now')}</span>${what ? `<span>· ${what}</span>` : ''}`
    : what;
  return `<div class="row ${active ? 'active' : ''}" data-id="${esc(d.id)}" ${draggable ? 'data-order' : ''}
               title="${esc(d.name)}">
      <button class="ic" data-act="icon" title="${t('icon_title')}">
        <img src="${glyphSrc(d.icon)}" srcset="${glyphSrcset(d.icon)}" alt="">
      </button>
      <div class="col"><span class="nm">${esc(d.title || d.name)}</span>
        ${sub ? `<div class="sub">${sub}</div>` : ''}</div>
      ${active ? '' : `<span class="go" aria-hidden="true">${t('switch_here')}</span>`}
      <button class="chk" data-act="cycle" role="checkbox" aria-checked="${d.in_cycle}"
              title="${t('in_cycle')}">
        <svg viewBox="0 0 24 24"><path d="M5 13l4 4L19 7"/></svg>
      </button>
    </div>`;
}

// A microphone row: the name, and under it one word about the one in use —
// "Works" in green only when it really does (the same microphone serves the
// calls and it is not muted), otherwise the reason in red. Nothing else: no
// marks, no tags. There used to be a coloured mark for the "base" microphone,
// and next to a green "in use" it read as two ways of saying "this one is on".
function micRow(d) {
  const sub = d.is_default
    ? `<span class="now" id="mic-now"></span><span class="mmeter" id="mic-meter">${'<i></i>'.repeat(14)}</span>`
    : (d.purpose ? esc(d.purpose) : '');
  return `<div class="row ${d.is_default ? 'active' : ''}" data-id="${esc(d.id)}" title="${esc(d.name)}">
      <button class="ic" data-act="icon" title="${t('icon_title')}">
        <img src="${glyphSrc(d.icon)}" srcset="${glyphSrcset(d.icon)}" alt="">
      </button>
      <div class="col"><span class="nm">${esc(d.title || d.name)}</span>
        ${sub ? `<div class="sub">${sub}</div>` : ''}</div>
      ${d.is_default ? '' : `<span class="go" aria-hidden="true">${t('mic_pick')}</span>`}
    </div>`;
}

const MIC_SVG = '<svg viewBox="0 0 24 24" class="mg"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21" fill="none"/></svg>';

function renderDevices() {
  // The order is exactly the one the devices are switched in — otherwise
  // dragging is pointless: the list would re-sort itself right afterwards.
  const outs = state.outputs;
  const mics = state.inputs;
  const expanded = !!state.settings.mics_expanded;

  // The display on the front panel names the device playing.
  const cur = outs.find((d) => d.is_default);
  $('lcd-name').textContent = cur ? (cur.title || cur.name) : '';
  const glyph = `url(icons/devices/${cur ? cur.icon : 'speakers'}.svg)`;
  $('lcd-glyph').style.webkitMaskImage = $('lcd-glyph').style.maskImage = glyph;

  const note = state.settings.switch_button === 'right' ? t('cycle_note_right') : t('cycle_note');
  const micNow = mics.find((d) => d.is_default);
  $('panel-devices').innerHTML =
    `<h2 class="lbl micro">${secIcon('ui-toggle')}${t('out_title')}<span class="aside">${t('in_queue')}</span></h2>
     ${outs.length
      ? `<div class="devgroup">${outs.map((d) => deviceRow(d, { draggable: true, active: d.is_default })).join('')}</div>`
      : `<div class="empty">${t('no_devices')}</div>`}
     <p class="foot">${note}</p>
     <h2 class="lbl micro in">${secIcon('ui-mic')}${t('in_title')}</h2>
     ${mics.length ? `<div class="devgroup" id="mics">
       <div class="fold" id="fold-mics" role="button" aria-expanded="${expanded}">
         <span class="arw"><svg viewBox="0 0 24 24"><path d="M9 5l7 7-7 7"/></svg></span>
         <span class="ttl">${t('mic_word')}</span>
         <span class="cur">${expanded ? '' : esc(micNow ? (micNow.title || micNow.name) : '')}</span>
         <button class="micbtn" id="btn-micmute" aria-pressed="false">${MIC_SVG}<span></span></button>
       </div>
       ${expanded ? `<div class="row opt">
         <div class="col"><span class="nm">${t('mic_follow')}</span><div class="sub wrap">${t('mic_follow_d')}</div></div>
         <button class="sw" data-set="switch_microphone" role="switch" aria-checked="${!!state.settings.switch_microphone}"><i></i></button>
       </div>` + mics.map(micRow).join('') : ''}
     </div>` : `<div class="empty">${t('no_devices')}</div>`}`;
  paintMicKey(micMuted);
}

// ----------------------------------------------------------------- mixer tab
function avatarColor(name) {
  let h = 0;
  for (const ch of name) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return AVATAR_COLORS[h % AVATAR_COLORS.length];
}

// The master volume icon is large, level with the device icons on the first
// tab. The old fifteen-pixel one got lost inside the coloured tile.
const SPEAKER_SVG = '<span class="mxico" style="-webkit-mask-image:url(icons/ui/vol-high.svg);mask-image:url(icons/ui/vol-high.svg)"></span>';
const SPEAKER_OFF_SVG = SPEAKER_SVG.replaceAll('vol-high', 'vol-x');
// An application's own icon is not touched: the mute mark sits in its corner.
const MUTE_BADGE = '<span class="mbadge"><svg viewBox="0 0 24 24"><path d="M3 9h4l5-4.5v15L7 15H3z"/><path d="M15.5 9l6 6m0-6l-6 6" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" fill="none"/></svg></span>';

// Every slider of the tab carries a thin live level under it, with the peak
// held a moment in the accent. The levels come from their own quick poll (see
// pollLevels), not from the list, so they move without the rows being redrawn.
const SLIDER = (pct) => `<div class="slider mxs" data-act="vol">
    <div class="track"></div><div class="fill" style="width:${pct}%"></div>
    <div class="lvl"><i class="lv"></i><i class="pk"></i></div>
    <div class="knb" style="left:${pct}%"></div>
  </div>`;
// Three bars that dance while the application is actually making sound: a
// shape, so it reads without relying on the colour.
const EQ = '<span class="eq" aria-hidden="true"><i></i><i></i><i></i></span>';

const PCT = (n) => `${n}<small>%</small>`;
// System sounds are Windows itself, not an application with an icon: a bell on
// a neutral tile rather than a coloured letter that looks like some program.
const BELL = '<span class="mxico sysico" style="-webkit-mask-image:url(icons/ui/ui-bell.svg);mask-image:url(icons/ui/ui-bell.svg)"></span>';

function sliderRow({ key, label, volume, muted, icon }) {
  const pct = Math.round(volume * 100);
  const system = key === 'System sounds';
  const face = system ? BELL : icon ? `<img src="appicon/${esc(icon)}" alt="">` : esc((label[0] || '?'));
  const bg = system ? 'var(--card-hi)' : icon ? 'transparent' : avatarColor(label);
  return `<div class="mx ${muted ? 'muted' : ''}" data-key="${esc(key)}" data-kind="app">
      <button class="ap" data-act="mute" style="background:${bg}"
              title="${muted ? t('unmute') : t('mute')}" aria-pressed="${muted}">
        ${face}${MUTE_BADGE}
      </button>
      <div class="col">
        <div class="top"><span class="nm">${esc(label)}</span>${EQ}<span class="pc">${PCT(pct)}</span></div>
        ${SLIDER(pct)}
      </div>
    </div>`;
}

function masterRow() {
  const m = mixerData.master;
  const pct = Math.round(m.volume * 100);
  const cur = state && state.outputs.find((d) => d.is_default);
  const glyph = cur ? cur.icon : 'speakers';
  return `<div class="mx master ${m.muted ? 'muted' : ''}" data-key="" data-kind="master">
      <button class="ap" data-act="mute" style="background:var(--acc)"
              title="${m.muted ? t('unmute') : t('mute')}" aria-pressed="${m.muted}">
        ${m.muted ? SPEAKER_OFF_SVG : SPEAKER_SVG}
      </button>
      <div class="col">
        <div class="top">
          <div class="who"><div class="micro">${t('master')}</div>
            <div class="dev"><span class="devico" style="-webkit-mask-image:url(icons/devices/${esc(glyph)}.svg);mask-image:url(icons/devices/${esc(glyph)}.svg)"></span>
              <span class="nm">${esc(mixerData.device || t('master'))}</span></div></div>
          <span class="pc">${PCT(pct)}</span>
        </div>
        ${SLIDER(pct)}
      </div>
    </div>`;
}

function renderMixer() {
  if (!mixerData) { $('panel-mixer').innerHTML = ''; return; }
  const apps = mixerData.sessions.map((s) => sliderRow({
    key: s.key,
    label: s.key === 'System sounds' ? t('system_sounds') : s.name,
    volume: s.volume, muted: s.muted, icon: s.icon,
  })).join('');
  $('panel-mixer').innerHTML =
    `${masterRow()}
     <h2 class="sec micro">${secIcon('ui-apps')}${t('apps')}</h2>
     ${apps ? `<div class="mxgroup">${apps}</div>` : `<div class="empty">${t('no_apps')}</div>`}`;
  updateFade();
}

async function refreshMixer() {
  try {
    mixerData = await call('get_mixer');
    renderMixer();
  } catch (e) { /* window is closing */ }
}

// Level lines: eased like the front panel's meter, the peak held for a moment
// and then let go. Only while the mixer is on screen — Python stops measuring
// the applications a moment after it stops being asked.
const levelNow = new Map(), peakHeld = new Map();
let levelsBusy = false;
const missingAsked = new Set();   // levels with no row, the list already fetched for them

function paintLine(row, target, t) {
  const key = row.dataset.kind === 'master' ? '' : row.dataset.key;
  const now = levelNow.get(key) || 0;
  const v = now + (target - now) * (target > now ? 0.55 : 0.18);
  levelNow.set(key, v);
  let [held, at] = peakHeld.get(key) || [0, 0];
  if (v >= held) { held = v; at = t; } else if (t - at > 900) held = Math.max(v, held - 0.02);
  peakHeld.set(key, [held, at]);
  row.querySelector('.lvl .lv').style.width = `${v * 100}%`;
  const pk = row.querySelector('.lvl .pk');
  pk.style.left = `${held * 100}%`;
  pk.style.opacity = held > 0.02 ? '.9' : '0';
  row.classList.toggle('sounding', target > 0.02);
}

async function pollLevels() {
  if (levelsBusy || activeTab !== 'mixer' || !painting || !mixerData) return;
  levelsBusy = true;
  try {
    const lv = await call('get_mixer_levels');
    const at = performance.now();
    document.querySelectorAll('#panel-mixer .mx').forEach((row) => {
      const master = row.dataset.kind === 'master';
      const raw = master ? lv.master : (lv.apps[row.dataset.key] || 0);
      const target = row.classList.contains('muted') ? 0 : toLevel(raw);
      paintLine(row, target, at);
    });
    // An application that has just started making sound is not in the list
    // yet: fetch the list again rather than wait for the tab to be reopened.
    // Once per newcomer: an application the list cannot show would otherwise
    // have the list fetched again on every tick, for as long as it plays.
    const shown = new Set(mixerData.sessions.map((s) => s.key));
    for (const k of missingAsked) if (!(k in lv.apps)) missingAsked.delete(k);
    const missing = Object.keys(lv.apps).filter((k) => !shown.has(k) && !missingAsked.has(k));
    if (missing.length) {
      missing.forEach((k) => missingAsked.add(k));
      await refreshMixer();
    }
  } catch (e) { /* window is closing */ }
  levelsBusy = false;
}

setInterval(pollLevels, 120);

// -------------------------------------------------------------- settings tab
// A settings row: name and explanation on the left, the control on the right.
// All rows of a section live in one `group` panel, so the right column lines
// itself up without any fixed widths. On glass the explanation is not printed —
// it is the tooltip of the row, the way an ordinary Windows program does it.
function stRow(label, desc, ctl, { stack = false } = {}) {
  const tip = desc && state.settings.skin === 'glass' ? ` title="${esc(desc)}"` : '';
  return `<div class="st ${stack ? 'stack' : ''}"${tip}>
      <div class="col"><div class="nm">${label}</div>${desc ? `<div class="ds">${desc}</div>` : ''}</div>
      <div class="ctl">${ctl}</div>
    </div>`;
}

function toggle(key, label, desc) {
  return stRow(label, desc,
    `<button class="sw" data-set="${key}" role="switch" aria-checked="${!!state.settings[key]}"><i></i></button>`);
}

const group = (rows) => `<div class="group">${rows.filter(Boolean).join('')}</div>`;

// ------------------------------------------------------ keyboard shortcut capture
// The names match the ones hotkey.py parses on the Python side.
const KEY_NAMES = {
  ' ': 'Space', Enter: 'Enter', Tab: 'Tab', Escape: 'Esc', Backspace: 'Backspace',
  ArrowLeft: 'Left', ArrowUp: 'Up', ArrowRight: 'Right', ArrowDown: 'Down',
  Home: 'Home', End: 'End', PageUp: 'PgUp', PageDown: 'PgDn',
  Insert: 'Ins', Delete: 'Del',
};

let capturing = false;

/** "Ctrl+Alt+H" from a keyboard event. null means the key is unfit for a combo. */
function comboFrom(e) {
  const key = e.key;
  if (['Control', 'Alt', 'Shift', 'Meta'].includes(key)) return null;
  let name = null;
  if (/^[a-zA-Zа-яА-Я0-9]$/.test(key)) name = (e.code.startsWith('Key') ? e.code.slice(3)
    : e.code.startsWith('Digit') ? e.code.slice(5) : key.toUpperCase());
  else if (/^F([1-9]|1[0-9]|2[0-4])$/.test(key)) name = key;
  else if (KEY_NAMES[key]) name = KEY_NAMES[key];
  if (!name) return null;
  const mods = [];
  if (e.ctrlKey) mods.push('Ctrl');
  if (e.altKey) mods.push('Alt');
  if (e.shiftKey) mods.push('Shift');
  if (e.metaKey) mods.push('Win');
  // A key with no modifier takes it away from the whole system — only the
  // F row is allowed.
  if (!mods.length && !/^F\d+$/.test(name)) return null;
  return [...mods, name].join('+');
}

function startCapture(btn, key) {
  capturing = true;
  btn.textContent = t('hk_press');
  btn.classList.add('armed');
  // Armed means two things are suspended: every keystroke in the window is
  // swallowed, and the settings stop refreshing so the button does not lose its
  // state mid-capture. Both have to end even when the person simply changes
  // their mind — a click elsewhere, another window, or walking away. Without
  // this the panel stayed frozen and the next stray keystroke was written into
  // a setting nobody was looking at any more.
  const done = () => {
    capturing = false;
    clearTimeout(timer);
    document.removeEventListener('keydown', onKey, true);
    document.removeEventListener('pointerdown', onElsewhere, true);
    window.removeEventListener('blur', done);
    renderAll();
  };
  const onElsewhere = (e) => { if (!e.target.closest('[data-capture]')) done(); };
  const onKey = async (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.key === 'Escape' && !e.ctrlKey && !e.altKey && !e.shiftKey) return done();
    const combo = comboFrom(e);
    if (!combo) return;
    done();
    state = await call('set_setting', { key, value: combo });
    renderAll();
  };
  const timer = setTimeout(done, 15000);
  document.addEventListener('keydown', onKey, true);
  document.addEventListener('pointerdown', onElsewhere, true);
  window.addEventListener('blur', done);
}

function renderSettings() {
  const theme = state.settings.theme || 'system';
  // The attribute is data-set-theme on purpose: data-theme sits on the page
  // root, and closest('[data-theme]') would find it on any click in the window.
  const seg = (v, label) => `<button class="seg" data-set-theme="${v}" aria-selected="${theme === v}">${label}</button>`;
  const skin = state.settings.skin || 'default';
  const skinSeg = (v, label) => `<button class="seg" data-set-skin="${v}" aria-selected="${skin === v}">${label}</button>`;
  const langOptions = LANGUAGES.map(([code, label]) =>
    `<option value="${code}" ${state.settings.language === code ? 'selected' : ''}>${label}</option>`).join('');

  const btn = state.settings.switch_button || 'left';
  const btnSeg = (v, label) =>
    `<button class="seg" data-set-button="${v}" aria-selected="${btn === v}">${label}</button>`;

  const hk = state.settings.hotkey || '';
  // What comes and goes and is worn or carried gets a switch of its own. The rest,
  // screens and everything Windows has piled up over the years, is in the list
  // below them. The computer's own speakers are in neither: they are always
  // there, so there is nothing for the sound to follow.
  const known = state.known_outputs || [];
  const inRows = (d) => d.followed || (d.active && !d.own_speakers && !d.screen);
  const others = known.filter((d) => !inRows(d) && !(d.active && d.own_speakers));
  const optGroup = (label, list) => (list.length
    ? `<optgroup label="${label}">${list.map((d) => `<option value="${esc(d.id)}">${esc(d.name)}</option>`).join('')}</optgroup>`
    : '');
  const followRows = known.filter(inRows).map((d) => stRow(esc(d.name), d.active ? '' : t('auto_away'),
    `<button class="sw" data-follow="${esc(d.id)}" role="switch" aria-checked="${d.followed}" aria-label="${esc(d.name)}"><i></i></button>`)
    // Chosen in an older version, or the headphones are in the socket at the
    // back, which Windows calls speakers too: hence a hint and not a refusal.
    + (d.followed && d.active && d.own_speakers
      ? `<div class="st"><div class="ds warn">${t('auto_speakers')}</div></div>` : ''));
  const headsets = [...new Set(known.filter((d) => d.followed && d.headset).map((d) => d.headset))];
  const untaught = [...new Set(known.filter((d) => d.followed && d.usb && !d.headset).map((d) => d.usb))];

  // The keyboard shortcut and the mouse button are about the same thing: what
  // to switch sound with. That is why they share a section, and the row names
  // talk about the control itself — otherwise the panel would read "Switch
  // sound" twice in a row.
  const keyRow = (setting, combo, taken) => ({
    ctl: `<button class="seg key" data-capture="${setting}">${combo ? esc(combo) : t('hk_none')}</button>`
      + (combo ? `<button class="seg drop" data-uncapture="${setting}">${t('hk_clear')}</button>` : ''),
    warn: combo && taken === false
      ? `<div class="st"><div class="ds warn">${t('hk_taken')}</div></div>` : '',
  });
  const hkKey = keyRow('hotkey', hk, state.settings.hotkey_ok);
  const hkCtl = hkKey.ctl;
  const hkWarn = hkKey.warn;

  // The nominated player. Only those we have actually seen are offered: a list
  // of everything installed would be a list of guesses, and the chosen one stays
  // in it even while it is not running.
  const player = state.settings.priority_player || '';
  const seen = state.settings.players || [];
  const playerOptions = `<option value="" ${player ? '' : 'selected'}>${t('player_none')}</option>`
    + seen.map((p) => `<option value="${esc(p.id)}" ${player === p.id ? 'selected' : ''}>${esc(p.name)}</option>`).join('');
  const hkPlay = keyRow('hotkey_play', state.settings.hotkey_play || '',
    state.settings.hotkey_play_ok);

  // Long lists are left under the name at full width: a device name like
  // "Headphones (HyperX Cloud Flight S)" would have to be truncated in the
  // right column.
  $('panel-settings').innerHTML =
    `<h2 class="lbl micro">${secIcon('sec-startup')}${t('startup')}</h2>
     ${group([state.settings.from_store
    ? stRow(t('autostart'), t('autostart_store'),
      `<button class="seg drop" data-act="startup">${t('open_btn')}</button>`)
    : toggle('autostart', t('autostart'), t('autostart_d'))])}
     <h2 class="sec micro">${secIcon('sec-auto')}${t('auto')}</h2>
     ${group([
      stRow(t('auto_device'), t('auto_device_d'), ''),
      ...followRows,
      others.length ? `<div class="st stack"><div class="ctl"><select id="auto-select" aria-label="${t('auto_add')}">
          <option value="" selected>${t('auto_add')}</option>${optGroup(t('auto_here'), others.filter((d) => d.active))}${optGroup(t('auto_away'), others.filter((d) => !d.active))}
        </select></div></div>` : '',
      headsets.length
        ? toggle('watch_dongle', t('dongle'), t('dongle_d').replace('%s', esc(headsets.join(', '))))
        : '',
      // Offered only for a dongle nothing is known about: for a recognised one
      // the switch above already does the job, and teaching it again could only
      // replace a verified rule with a guess.
      //
      // It used to live under Diagnostics, at the bottom of the page. Automatic
      // switching and teaching the dongle are two halves of one wish — the sound
      // following the headset — and the half that makes it work when the headset
      // is switched OFF sat under a heading that reads as logs and bug reports.
      // People set the device above, found nothing else, and concluded the
      // feature was broken.
      ...untaught.map((usb) => stRow(t('teach'), t('teach_d').replace('%s', usb),
        `<button class="seg drop" data-teach="${usb}">${t('teach_btn')}</button>`, { stack: true })),
    ])}
     <h2 class="sec micro">${secIcon('ui-wave')}${t('player')}</h2>
     ${group([
      stRow(t('player_row'), t('player_d'),
        `<select id="player-select">${playerOptions}</select>`, { stack: true }),
      stRow(t('player_key'), t('player_key_d'), `<div class="segs">${hkPlay.ctl}</div>`),
      hkPlay.warn,
    ])}
     <h2 class="sec micro">${secIcon('sec-control')}${t('control')}</h2>
     ${group([
      stRow(t('hk_row'), t('hk_switch_d'), `<div class="segs">${hkCtl}</div>`),
      hkWarn,
      stRow(t('btn_row'), btn === 'left' ? t('buttons_d_left') : t('buttons_d_right'),
        `<div class="segs">${btnSeg('left', t('btn_left'))}${btnSeg('right', t('btn_right'))}</div>`),
      // Only while a dock is showing us: without one, the tray icon is the only
      // way in and must not be switchable off.
      state.settings.dock_showing
        ? toggle('tray_with_dock', t('tray_dock'), t('tray_dock_d'))
        : '',
      toggle('hide_on_blur', t('hide_blur'), t('hide_blur_d')),
      toggle('tray_wheel', t('tray_wheel'), t('tray_wheel_d')),
    ])}
     <h2 class="sec micro">${secIcon('sec-switching')}${t('switching')}</h2>
     ${group([
      toggle('switch_communications', t('comms'), t('comms_d')),
      toggle('notify_on_switch', t('notify'), t('notify_d')),
      toggle('sound_on_switch', t('beep'), t('beep_d')),
    ])}
     <h2 class="sec micro">${secIcon('sec-appearance')}${t('appearance')}</h2>
     ${group([
      stRow(t('skin_row'), '',
        `<div class="segs wide">${skinSeg('default', t('skin_default'))}${skinSeg('glass', t('skin_glass'))}${skinSeg('classic', t('skin_classic'))}</div>`,
        { stack: true }),
      stRow(t('theme_row'), '',
        `<div class="segs wide">${seg('system', t('theme_system'))}${seg('dark', t('theme_dark'))}${seg('light', t('theme_light'))}</div>`,
        { stack: true }),
      // A language is a short word, so the list fits in the right column. That
      // does not work for the priority device: the names there run half a line.
      stRow(t('language'), '', `<select id="lang-select" class="narrow">${langOptions}</select>`),
    ])}
     <h2 class="sec micro">${secIcon('sec-diag')}${t('diag')}</h2>
     ${group([
      stRow(t('learn_open'), t('learn_open_d'),
        `<button class="seg drop" data-act="folder">${t('open_btn')}</button>`),
    ])}`;
}

// ------------------------------------------------------------------ updating
// A copy from the Microsoft Store is updated by the Store: quietly, in the
// background, better than we could. A copy from the releases page has nobody to
// do that for it, so it gets the button. One program, one build — which of the
// two it is, Windows is asked at startup.
let upClearing = null;

function updateBlock() {
  if (state.settings.from_store) {
    return `<div class="micro store">${t('up_store')}</div>`;
  }
  const up = state.settings.update || { state: 'idle' };
  const busy = ['checking', 'downloading', 'checking_file', 'installing'].includes(up.state);
  const label = {
    idle: t('updates'),
    checking: t('up_checking'),
    current: t('up_current'),
    available: t('up_available').replace('%s', up.detail || ''),
    downloading: `${t('up_downloading')} ${up.percent || 0}%`,
    checking_file: t('up_verifying'),
    installing: t('up_installing'),
    failed: t('up_retry'),
  }[up.state] || t('updates');

  // The answer to a check is not a state to sit in: three seconds and the
  // button is a button again, so nobody is left looking at a stale report.
  if (up.state === 'current' && !upClearing) {
    upClearing = setTimeout(() => {
      upClearing = null;
      call('update_action', { action: 'forget' }).catch(() => {});
    }, 3000);
  }

  const bar = up.state === 'downloading'
    ? `<div class="upbar"><i style="width:${up.percent || 0}%"></i></div>` : '';
  // Named reasons get a sentence of their own; anything else — an HTTP code,
  // say — is shown as it came, because it is the thing worth searching for.
  const named = { network: t('up_why_network'), signature: t('up_why_signature'),
    release: t('up_why_release') }[up.detail];
  const why = up.state === 'failed'
    ? `<div class="micro fail">${t('up_failed').replace('%s', named || esc(up.detail || ''))}</div>` : '';
  const kind = up.state === 'available' ? 'btn' : 'btn ghost';
  return `<button class="${kind}" data-act="update" ${busy ? 'disabled' : ''}>
      ${secIcon('ui-refresh')}${label}</button>${bar}${why}`;
}

function renderAbout() {
  $('panel-about').innerHTML = `<div class="about">
      <img class="logo" src="icons/app/logo_dark.png" alt="">
      <h2>Master Audio Switcher</h2>
      <div class="micro" style="margin-top:6px">${t('version')} ${state.settings.version}</div>
      <p>${t('about_text')}</p>
      <button class="btn" data-url="https://electronic-mars.github.io/#support">${secIcon('ui-heart')}${t('donate')}</button>
      <button class="btn ghost" data-url="https://electronic-mars.github.io/#mas">${secIcon('ui-globe')}${t('dev_site')}</button>
      ${updateBlock()}
      <button class="btn ghost quit" data-act="quit" style="margin-top:16px">${secIcon('ui-exit')}${t('quit')}</button>
    </div>`;
}

// -------------------------------------------------------------- icon palette
// Escape closes whatever is open over the page. Clicking the backdrop already
// did, but a backdrop is a thing you have to know about, and Escape is the thing
// everyone tries first — including everyone who is not using a mouse at all.
function closeOnEscape(close) {
  const onKey = (e) => {
    if (e.key !== 'Escape') return;
    e.preventDefault();
    document.removeEventListener('keydown', onKey, true);
    close();
  };
  document.addEventListener('keydown', onKey, true);
  return () => document.removeEventListener('keydown', onKey, true);
}

function openIconSheet(deviceId, currentGlyph) {
  $('overlays').innerHTML = `<div class="sheet" id="sheet"><div class="box">
      <div class="micro">${t('icon_title')}</div>
      <div class="grid">${GLYPHS.map((g) =>
    `<button class="gi" data-glyph="${g}" aria-selected="${g === currentGlyph}">
           <img src="${g === currentGlyph ? iconLight(g, 32) :
    (document.documentElement.dataset.theme === 'light' ? iconLight(g, 32) : iconDark(g, 32))}"
                srcset="${glyphSrcset(g, g === currentGlyph)}" alt="${g}"></button>`).join('')}</div>
    </div></div>`;
  const drop = closeOnEscape(() => { $('overlays').innerHTML = ''; });
  $('sheet').addEventListener('click', async (e) => {
    const btn = e.target.closest('.gi');
    if (btn) {
      state = await call('set_icon', { device_id: deviceId, glyph: btn.dataset.glyph });
      renderAll();
    }
    if (btn || e.target.id === 'sheet') { drop(); $('overlays').innerHTML = ''; }
  });
  // The first glyph takes focus, so the palette can be walked with Tab and
  // chosen with Enter without ever reaching for the mouse.
  $('sheet').querySelector('.gi')?.focus();
}

// ------------------------------------------------------------------- welcome
// The first run. It used to tell — three cards of text — and people still did
// not know where the program was or what a click would do. Now it shows: a slice
// of the taskbar with the icon ringed, the notification a click brings, and the
// very devices the click will go through, ticked or not, right here.
const MOUSE = (side) => `<svg viewBox="0 0 24 24"><rect x="6" y="2.5" width="12" height="19" rx="6"/>
    <path d="${side === 'left' ? 'M6 8.5A6 6 0 0 1 12 2.5L12 8.5Z' : 'M12 2.5A6 6 0 0 1 18 8.5L12 8.5Z'}"
      style="fill:var(--acc);stroke:none"/></svg>`;
const devMask = (glyph, cls = 'dm') => `<span class="${cls}" style="-webkit-mask-image:url(icons/devices/${glyph}.svg);mask-image:url(icons/devices/${glyph}.svg)"></span>`;
const UP = '<svg viewBox="0 0 24 24"><path d="M7 14l5-5 5 5"/></svg>';

function welcomeList() {
  const outs = state.outputs;
  return outs.map((d) => `<div class="li ${d.in_cycle ? '' : 'dim'}" data-id="${esc(d.id)}">
      <div class="di">${devMask(d.icon)}</div>
      <div class="nm">${esc(d.purpose || d.title || d.name)}${d.purpose ? ` <small>${esc(d.title)}</small>` : ''}</div>
      ${d.is_default ? '<span class="led"></span>' : ''}
      <button class="chk" data-act="wcycle" role="checkbox" aria-checked="${d.in_cycle}" title="${t('in_cycle')}">
        <svg viewBox="0 0 24 24"><path d="M5 13l4 4L19 7"/></svg></button>
    </div>`).join('');
}

function showWelcome() {
  const outs = state.outputs;
  const ring = outs.filter((d) => d.in_cycle);
  const cur = outs.find((d) => d.is_default) || outs[0];
  const i = ring.findIndex((d) => d.id === (cur && cur.id));
  const next = ring.length ? ring[(i + 1) % ring.length] : cur;
  const label = (d) => (d ? esc(d.purpose || d.title || d.name) : '');
  const right = state.settings.switch_button === 'right';
  $('overlays').innerHTML = `<div class="welcome intro" id="welcome">
      <div class="hero">
        <div class="micro acc">${t('w_hello')}</div>
        <h2>${t('w_head')}</h2>
        <p>${t('w_sub')}</p>
      </div>
      ${cur && next ? `<div class="stage">
        <div class="ghostdev">${t('w_click')} ${devMask(cur.icon, 'd')}<b>${label(cur)}</b>
          <svg class="ar" viewBox="0 0 12 12"><path d="M2 6h8M7 3l3 3-3 3"/></svg>${devMask(next.icon, 'd')}<b>${label(next)}</b></div>
        <div class="pop"><div class="ic">${devMask(next.icon, 'pi')}</div>
          <div><b>${label(next)}</b><span>${t('sw_done')}</span></div></div>
        <div class="bar">
          <div class="t">${UP}</div>
          <div class="t me"><img src="${iconDark(cur.icon, 32)}" alt=""></div>
          <div class="t"><svg viewBox="0 0 24 24"><path d="M2.5 9a14 14 0 0119 0M5.5 12.5a9.5 9.5 0 0113 0M8.7 15.8a5 5 0 016.6 0"/></svg></div>
          <div class="t"><svg viewBox="0 0 24 24"><path d="M4 9.5v5h3.5L12 18V6L7.5 9.5z"/><path d="M15.5 9a4 4 0 010 6"/></svg></div>
          <div class="clock">14:32<br>24.09</div>
        </div>
        <svg class="cursor" viewBox="0 0 16 22"><path d="M1 1v17l4.4-4.1 2.9 6.6 2.7-1.2-2.9-6.4H14z" fill="#fff" stroke="#111" stroke-width="1.2" stroke-linejoin="round"/></svg>
      </div>` : ''}
      <div class="gest2">
        <div class="g">${MOUSE(right ? 'right' : 'left')}<div><b>${right ? t('g_right') : t('g_left')}</b><span>${t('g_next')}</span></div></div>
        <div class="g">${MOUSE(right ? 'left' : 'right')}<div><b>${right ? t('g_left') : t('g_right')}</b><span>${t('g_right_d')}</span></div></div>
      </div>
      <div class="sect"><div class="micro">${right ? t('w_rotates_right') : t('w_rotates_left')}</div>
        <div class="micro cnt">${t('w_found').replace('{n}', outs.length)}</div></div>
      <div class="list" id="welcome-list">${welcomeList()}</div>
      <div class="wnote">${t('w_where')}</div>
      <div class="hint">${t('w_hint').replace('{arrow}', `<span class="k">${UP}</span>`)}</div>
      <button class="btn" id="welcome-ok">${t('welcome_ok')}</button>
    </div>`;
  $('welcome-list').addEventListener('click', async (e) => {
    const box = e.target.closest('[data-act="wcycle"]');
    if (!box) return;
    const id = box.closest('.li').dataset.id;
    const dev = state.outputs.find((d) => d.id === id);
    state = await call('toggle_cycle', { device_id: id, enabled: !dev.in_cycle });
    $('welcome-list').innerHTML = welcomeList();
    renderAll();
  });
  $('welcome-ok').addEventListener('click', async () => {
    await call('complete_onboarding').catch(() => {});
    $('overlays').innerHTML = '';
  });
}

// -------------------------------------------------------- teaching a dongle
// Four steps and not two, for the reason set out in core/dongle.py: one "on"
// and one "off" would also be told apart by a battery reading, and a wrong byte
// means headphones that seize the sound at random.
const WIZ_STEPS = ['on1', 'off1', 'on2', 'off2'];
// How long a step waits before letting you move on regardless. A dongle that
// says nothing is a real outcome — it just has to be reached, not sat in.
const WIZ_PATIENCE = 25000;

function showDongleWizard(usb) {
  let idx = 0, heard = 0, ready = false, result = null, timer = null, since = 0;

  const finished = () => idx === WIZ_STEPS.length - 1;

  function draw() {
    if (result) {
      $('overlays').innerHTML = `<div class="welcome wiz" id="wiz">
          <h2>${result.ok ? t('wiz_ok') : t('wiz_no')}</h2>
          <div class="note">${result.ok
    ? t('wiz_ok_d').replace('%s', esc(result.name))
    : t('wiz_no_d')}</div>
          <div class="log">${esc(result.report)}</div>
          <button class="btn" data-url="${encodeURI(result.url)}">${t('wiz_send')}</button>
          <button class="btn ghost" data-wiz="close">${t('wiz_close')}</button>
        </div>`;
      $('wiz').addEventListener('click', onClick);
      return;
    }
    $('overlays').innerHTML = `<div class="welcome wiz" id="wiz">
        <div class="step">${t('wiz_step').replace('%1', idx + 1).replace('%2', WIZ_STEPS.length)}</div>
        <h2>${t('wiz_title')}</h2>
        <div class="act">${t('wiz_' + WIZ_STEPS[idx])}</div>
        <div class="heard"></div>
        <button class="btn" data-wiz="next" style="margin-top:14px">
          ${finished() ? t('wiz_finish') : t('wiz_next')}</button>
        <button class="btn ghost" data-wiz="close">${t('wiz_cancel')}</button>
      </div>`;
    $('wiz').addEventListener('click', onClick);
    paint();
  }

  // Only the counter and the button change while a step runs. Redrawing the
  // whole panel for that would blink the instruction the person is reading.
  function paint() {
    const line = document.querySelector('.wiz .heard');
    const next = document.querySelector('.wiz [data-wiz="next"]');
    if (line) {
      line.innerHTML = heard
        ? t('wiz_heard').replace('%s', `<b>${heard}</b>`)
        : t('wiz_waiting');
    }
    if (next) next.disabled = !ready;
  }

  async function tick() {
    const st = await call('dongle_wizard', { action: 'poll' }).catch(() => null);
    if (!st || !st.running) return;
    heard = st.heard || 0;
    // "Settled" means the dongle has stopped talking: a headset takes seconds to
    // power up and then sends several reports in a row, and moving on in the
    // middle of that would file the rest of them under the next step.
    ready = st.settled || Date.now() - since > WIZ_PATIENCE;
    paint();
  }

  async function enter(i) {
    idx = i;
    heard = 0;
    ready = false;
    since = Date.now();
    draw();
    await call('dongle_wizard', { action: 'step', step: WIZ_STEPS[i] }).catch(() => {});
  }

  // The handler goes on the panel, which draw() replaces every step: on the
  // overlay container it would pile up one dead listener per opening, each with
  // its own idea of which step we are on.
  async function onClick(e) {
    const btn = e.target.closest('[data-wiz]');
    if (!btn) return;
    if (btn.dataset.wiz === 'close') {
      dropEscape();
      clearInterval(timer);
      $('overlays').innerHTML = '';
      if (!result) call('dongle_wizard', { action: 'cancel' }).catch(() => {});
      return;
    }
    if (!ready) return;
    btn.disabled = true;
    ready = false;
    if (!finished()) return void enter(idx + 1);
    clearInterval(timer);
    result = await call('dongle_wizard', { action: 'finish' }).catch(() => null);
    if (!result) return void ($('overlays').innerHTML = '');
    state = await call('get_state');
    renderAll();          // the switch above appears the moment the rule is saved
    draw();
  }

  // Escape leaves the wizard the way Cancel does — the dongle has to be let go,
  // or the listener stays open with nobody able to reach it.
  const dropEscape = closeOnEscape(() => {
    clearInterval(timer);
    $('overlays').innerHTML = '';
    if (!result) call('dongle_wizard', { action: 'cancel' }).catch(() => {});
  });

  call('dongle_wizard', { action: 'start', usb }).then((st) => {
    if (!st || !st.running) throw new Error('the dongle did not open');
    timer = setInterval(tick, 400);
    return enter(0);
  }).catch(() => { dropEscape(); $('overlays').innerHTML = ''; });
}

// -------------------------------------------------------------------- shared
let painted = '';

// The frosted glass is Windows' own and lies behind the page, so Python is asked
// to put it there. The page stays opaque until the answer is "it is there": on a
// Windows without it, or before it arrives, the skin is simply a plain colour.
async function paintWindow(skin, dark) {
  const root = document.documentElement;
  const want = `${skin} ${dark}`;
  if (want === painted) return;
  painted = want;
  if (skin !== 'glass') root.removeAttribute('data-glass');
  const real = await call('paint_window', { glass: skin === 'glass', dark }).catch(() => false);
  if (painted === want) root.toggleAttribute('data-glass', real === true);
}

function applyTheme() {
  const mode = state?.settings?.theme ?? 'system';
  const dark = mode === 'dark' ? true
    : mode === 'light' ? false
      : window.matchMedia('(prefers-color-scheme: dark)').matches;
  const skin = state?.settings?.skin || 'default';
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  document.documentElement.dataset.skin = skin;
  paintWindow(skin, dark);
}

function renderAll() {
  setLang(state.settings.language);
  applyTheme();
  document.documentElement.lang = state.settings.language;
  document.querySelectorAll('[data-t]').forEach((el) => { el.textContent = t(el.dataset.t); });
  document.querySelectorAll('[data-tip]').forEach((el) => { el.title = t(el.dataset.tip); });
  document.querySelectorAll('[data-label]').forEach((el) => { el.setAttribute('aria-label', t(el.dataset.label)); });
  renderDevices();
  renderMixer();
  renderSettings();
  renderAbout();
  updateFade();
}

async function refresh() {
  state = await call('get_state');
  // The language file is fetched before drawing, not during: t() is called from
  // every render function and cannot wait for a file.
  await ensureLang(state.settings.language);
  renderAll();
}

// -------------------------------------------------------------------- events
document.addEventListener('click', async (e) => {
  const tab = e.target.closest('.tab');
  if (tab) return openTab(tab.dataset.tab);

  // A key pressed with the mouse keeps focus, and a ring hangs around it even
  // though the person has already moved their hand away. Drop the focus at
  // once: the ring is only needed by someone walking the interface from the
  // keyboard, and they do not lose focus.
  const pressed = e.target.closest('.tbtn, .iconbtn');
  if (pressed) pressed.blur();

  const media = e.target.closest('[data-media]');
  if (media) return void call('media', { action: media.dataset.media }).catch(() => {});

  if (e.target.closest('#btn-micmute')) {
    const off = !micMuted;
    paintMicKey(off);
    return void call('set_input_mute', { muted: off }).catch(() => {});
  }

  if (e.target.closest('#btn-mute')) {
    const off = !$('btn-mute').classList.contains('down');
    showMuted(off);
    return void call('set_master_mute', { muted: off }).catch(() => {});
  }

  if (e.target.closest('#btn-mini')) return void toggleMini(!mini);
  if (e.target.closest('#btn-close')) return void call('hide_window').catch(() => {});

  const fold = e.target.closest('#fold-mics');
  if (fold) {
    state = await call('set_setting', { key: 'mics_expanded', value: !state.settings.mics_expanded });
    return renderAll();
  }

  const row = e.target.closest('.row[data-id]');
  if (row) {
    if (rowDragged) return;   // the row was dragged, not selected
    const act = e.target.closest('[data-act]')?.dataset.act;
    const dev = [...state.outputs, ...state.inputs].find((d) => d.id === row.dataset.id);
    if (!dev) return;
    if (act === 'cycle') {
      state = await call('toggle_cycle', { device_id: dev.id, enabled: !dev.in_cycle });
      return renderAll();
    }
    if (act === 'icon') return openIconSheet(dev.id, dev.icon);
    // A microphone can be picked again while it is the default: that puts it
    // on the calls as well, when Windows had those on another one.
    if (!dev.is_default || state.inputs.includes(dev)) {
      state = await call('switch_to', { device_id: dev.id });
      return renderAll();
    }
    return;
  }

  // Mute is on the application icon. Hovering shows a crossed-out speaker; when
  // muted the icon is desaturated and the row dims.
  const muteBtn = e.target.closest('.mx [data-act="mute"]');
  if (muteBtn) {
    const mx = muteBtn.closest('.mx');
    const pressed = muteBtn.getAttribute('aria-pressed') === 'true';
    if (mx.dataset.kind === 'master') await call('set_master_mute', { muted: !pressed });
    else await call('set_app_mute', { key: mx.dataset.key, muted: !pressed });
    return refreshMixer();
  }

  const sw = e.target.closest('.sw');
  if (sw?.dataset.follow) {
    state = await call('follow', { device_id: sw.dataset.follow, enabled: sw.getAttribute('aria-checked') !== 'true' });
    return renderAll();
  }
  if (sw) {
    const key = sw.dataset.set;
    state = await call('set_setting', { key, value: !state.settings[key] });
    return renderAll();
  }

  const grab = e.target.closest('[data-capture]');
  if (grab) {
    if (!capturing) startCapture(grab, grab.dataset.capture);
    return;
  }
  const drop = e.target.closest('[data-uncapture]');
  if (drop) {
    state = await call('set_setting', { key: drop.dataset.uncapture, value: '' });
    return renderAll();
  }

  const buttonSeg = e.target.closest('[data-set-button]');
  if (buttonSeg) {
    state = await call('set_setting', { key: 'switch_button', value: buttonSeg.dataset.setButton });
    return renderAll();
  }

  const themeBtn = e.target.closest('[data-set-theme]');
  if (themeBtn) {
    state = await call('set_setting', { key: 'theme', value: themeBtn.dataset.setTheme });
    return renderAll();
  }

  const skinBtn = e.target.closest('[data-set-skin]');
  if (skinBtn) {
    state = await call('set_setting', { key: 'skin', value: skinBtn.dataset.setSkin });
    return renderAll();
  }

  const urlBtn = e.target.closest('[data-url]');
  if (urlBtn) return void call('open_url', { url: urlBtn.dataset.url }).catch(() => {});

  const upBtn = e.target.closest('[data-act="update"]');
  if (upBtn) {
    // "Available" is the only state where the button installs. Everywhere else
    // — including after a failure — it goes back to asking.
    const now = state.settings.update?.state;
    state = await call('update_action',
      { action: now === 'available' ? 'install' : 'check' }).catch(() => state);
    return renderAll();
  }

  if (e.target.closest('[data-act="startup"]')) return void call('open_startup_settings').catch(() => {});
  const teach = e.target.closest('[data-teach]');
  if (teach) return void showDongleWizard(teach.dataset.teach);
  if (e.target.closest('[data-act="folder"]')) return void call('open_data_folder').catch(() => {});
  if (e.target.closest('[data-act="quit"]')) return void call('quit').catch(() => {});
});

document.addEventListener('change', (e) => onChange(e).catch(() => {
  // Not saved: draw the page from the state we have, so the dropdown goes
  // back to what is actually set instead of showing a choice that never took.
  renderAll();
}));

// A closed list that still has the focus takes arrows and letters for a choice,
// and a choice here is saved at once: look at what is set, close the list, press
// Down to scroll the page, and another device is chosen without a sign of it.
// So a key opens the list, and choosing stays something done on purpose.
document.addEventListener('keydown', (e) => {
  if (e.target.tagName !== 'SELECT' || e.ctrlKey || e.altKey || e.metaKey) return;
  if (e.key.length > 1 && !/^(Arrow|Page|Home|End)/.test(e.key)) return;   // Tab, Escape and the like
  e.preventDefault();
  e.target.showPicker();
});

async function onChange(e) {
  if (e.target.id === 'lang-select') {
    state = await call('set_setting', { key: 'language', value: e.target.value });
    // The file has to be here before anything is drawn in it. Without this the
    // dropdown moved and every other word stayed in the old language, until
    // something unrelated happened to force a full refresh — which made it look
    // as if picking a language worked at random.
    await ensureLang(state.settings.language);
    renderAll();
  }
  if (e.target.id === 'auto-select') {
    state = await call('follow', { device_id: e.target.value, enabled: true });
    renderAll();
  }
  if (e.target.id === 'player-select') {
    state = await call('set_setting', { key: 'priority_player', value: e.target.value });
    renderAll();
  }
}

// mixer sliders
document.addEventListener('pointerdown', (e) => {
  const slider = e.target.closest('.slider');
  if (!slider) return;
  const mx = slider.closest('.mx');
  const apply = (ev) => {
    const r = slider.getBoundingClientRect();
    const v = Math.max(0, Math.min(1, (ev.clientX - r.left) / r.width));
    slider.querySelector('.fill').style.width = `${v * 100}%`;
    slider.querySelector('.knb').style.left = `${v * 100}%`;
    mx.querySelector('.pc').innerHTML = PCT(Math.round(v * 100));
    // Moving the slider switches the sound back on (see set_volume in Python),
    // so the row stops looking muted right away rather than at the next refresh.
    mx.classList.remove('muted');
    if (mx.dataset.kind === 'master') mx.querySelector('.ap').innerHTML = SPEAKER_SVG;
    mx.querySelector('.ap').setAttribute('aria-pressed', 'false');
    const master = mx.dataset.kind === 'master';
    // Mixer sliders are dragged just as often, so they go through the same lane.
    if (master) push('master', 'set_master', { value: v });
    else push(`app:${mx.dataset.key}`, 'set_app_volume', { key: mx.dataset.key, value: v });
    if (master) { knobValue = v * 100; paintKnob(knobValue); }
  };
  apply(e);
  const move = (ev) => apply(ev);
  const up = () => {
    document.removeEventListener('pointermove', move);
    document.removeEventListener('pointerup', up);
  };
  document.addEventListener('pointermove', move);
  document.addEventListener('pointerup', up);
});

// Reordering the cycle is done with pointer events rather than built-in HTML
// drag and drop: the page forbids text selection, and in WebView2 that ban also
// kills native drag and drop — the row simply does not move.
let rowDragged = false;

document.addEventListener('pointerdown', (e) => {
  const row = e.target.closest('.row[data-order]');
  if (!row || e.target.closest('button')) return;
  const rows = [...row.parentElement.querySelectorAll('.row[data-order]')];
  if (rows.length < 2) return;

  const from = rows.indexOf(row);
  const step = rows[1].getBoundingClientRect().top - rows[0].getBoundingClientRect().top;
  const startY = e.clientY;
  let to = from, started = false;

  const move = (ev) => {
    const dy = ev.clientY - startY;
    if (!started) {
      if (Math.abs(dy) < 4) return;   // threshold so a plain click is not counted as a drag
      started = rowDragged = true;
      row.classList.add('dragging');
      row.setPointerCapture(ev.pointerId);
    }
    row.style.transform = `translateY(${dy}px)`;
    to = Math.max(0, Math.min(rows.length - 1, from + Math.round(dy / step)));
    // The neighbours step aside to make room: you can see where the row will land.
    rows.forEach((r, i) => {
      if (r === row) return;
      const shift = (i > from && i <= to) ? -step : (i < from && i >= to) ? step : 0;
      r.style.transform = shift ? `translateY(${shift}px)` : '';
    });
  };

  const up = async () => {
    document.removeEventListener('pointermove', move);
    document.removeEventListener('pointerup', up);
    document.removeEventListener('pointercancel', up);
    rows.forEach((r) => { r.style.transform = ''; });
    row.classList.remove('dragging');
    if (!started) return;
    setTimeout(() => { rowDragged = false; }, 0);  // swallow the click that follows
    if (to === from) return;
    const ids = rows.map((r) => r.dataset.id);
    ids.splice(to, 0, ids.splice(from, 1)[0]);
    state = await call('reorder', { device_ids: ids });
    renderAll();
  };

  document.addEventListener('pointermove', move);
  document.addEventListener('pointerup', up);
  document.addEventListener('pointercancel', up);
});

$('scroller').addEventListener('scroll', updateFade);
window.addEventListener('resize', updateFade);
window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
  if (!state) return;
  renderAll();
  // On this very event the window library puts its own backdrop in place of the
  // glass, sometimes after us: ask for the glass once more when it is done.
  setTimeout(() => { painted = ''; applyTheme(); }, 1000);
});

// ------------------------------------------------------------------- startup
buildTicks();
buildLcd();
wireKnob();
wireVolumeBar();
setPainting(true);
await call('selfcheck', { from: 'ui' }).catch(() => {});
await loadLanguages();
await refresh();
openTab('devices');
if (!state.settings.onboarded) showWelcome();

// The only channel: the interface asks by itself, Python never calls
// JavaScript — such a call from a background thread hung the window.
//
// The rhythm depends on whether anyone is looking. Visible, the level meter and
// the knob need every tick. Hidden, the page used to keep asking five times a
// second for a picture nobody was drawing: measured, that traffic and the work
// behind it were most of what the program burned while idle. Hidden it asks
// once a second, and only to notice that it has been shown again.
const TICK_SEEN = 200, TICK_UNSEEN = 1000;
let polling = false;
let wasHidden = true;        // the window starts out of sight
let lastRev = -1;
let tick = TICK_SEEN;
let timer = null;

function pace(ms) {
  if (ms === tick && timer !== null) return;
  tick = ms;
  clearInterval(timer);
  timer = setInterval(poll, ms);
}

// Waking up must not wait for the slow tick, or the panel would stand frozen
// for up to a second after the window appears. Showing the window raises these
// events, and any of them is enough to ask right now. Which ones actually fire
// depends on the engine, so we listen to all of them rather than pick.
for (const ev of ['focus', 'resize', 'visibilitychange', 'pointerover'])
  window.addEventListener(ev, () => { if (tick !== TICK_SEEN) poll(); });

// Whenever the window is shown or brought forward, the engine puts the focus on
// the first thing it can and treats that as a step by keyboard: the mini-view
// button came up ringed, with its tooltip hanging over the desktop, as though
// it had been tabbed to. Nobody tabbed anywhere — the person clicked the tray
// icon. So the page remembers where the focus was when the window lost it, and
// when the window gets it back puts it there again: on nothing, if it was on
// nothing, or on the glyph of the icon palette or the knob the person was
// working with the keyboard. That keeps the keyboard alive and the ring away.
//
// The engine moves the focus a moment after the window's own focus event, so
// every focus the page receives shortly after that, before the person has
// touched anything, is taken as the engine's and corrected.
let focusBefore = null;
let activatedAt = -1e9;

function dropStrayFocus() {
  const el = document.activeElement;
  if (!el || el === document.body) return;
  if (el.closest('input, select, textarea, [data-capture]')) return;
  el.blur();
}

function putFocusBack() {
  const was = focusBefore;
  if (document.activeElement === was) return;
  if (was && was !== document.body && document.contains(was)) was.focus({ preventScroll: true });
  else dropStrayFocus();
}

window.addEventListener('blur', () => { focusBefore = document.activeElement; });
window.addEventListener('focus', () => {
  activatedAt = performance.now();
  if (wasHidden) focusBefore = null;     // shown from hiding: nothing was chosen
  putFocusBack();
});
document.addEventListener('focusin', () => {
  if (performance.now() - activatedAt < 400) putFocusBack();
});
// Anything the person does ends the grace period: from then on the focus is theirs.
for (const ev of ['pointerdown', 'keydown'])
  document.addEventListener(ev, () => { activatedAt = -1e9; }, true);

// The window lost the focus. Whether it goes away is Python's call: it knows
// the setting, whether a dongle is being taught, and where the focus went.
window.addEventListener('blur', () => {
  if (state?.settings?.hide_on_blur) call('focus_lost').catch(() => {});
});

async function poll() {
  if (polling) return;
  polling = true;
  try {
    const m = await call('get_meter');
    // The window is hidden, so there is nothing to draw. The rest is handled as
    // usual: Python hands out the tab signal once, and it must not be missed.
    // Hidden: whatever had the focus is forgotten, so that the focus event on
    // the next show never puts it back — even when this poll's reply lands
    // before the window is given the focus and wasHidden is already off.
    if (m.hidden) { wasHidden = true; focusBefore = null; }
    setPainting(!m.hidden);
    pace(m.hidden ? TICK_UNSEEN : TICK_SEEN);
    if (!m.hidden) {
      if (wasHidden) { wasHidden = false; dropStrayFocus(); }
      if (!knobBusy) knobValue = m.volume * 100;
      paintKnob(knobValue);
      lvlTarget = m.muted ? 0 : toLevel(m.peak);
      showMuted(!!m.muted);
      if (!!m.mic_muted !== micMuted || (m.mic_calls || '') !== micCalls) paintMicKey(!!m.mic_muted, m.mic_calls || '');
      paintMicMeter(m.mic_peak || 0);
    }

    // While music is playing, the middle key shows the track instead of what
    // the key does — the same thing the tray icon shows. Music stops, the
    // description comes back.
    if (m.now) {
      const track = [m.now.artist, m.now.title].filter(Boolean).join(' — ');
      playBtn.title = m.now.playing && track ? track : t(playBtn.dataset.tip);
    }

    if (m.tab) openTab(m.tab === 'welcome' ? 'devices' : m.tab);
    // Python itself can turn the mini view off — for example when the tray asks
    // for the mixer, which the mini view does not have. The truth about the
    // mode lives there, and the page checks itself against it.
    if (m.mini !== undefined && m.mini !== mini && !miniBusy) applyMini(m.mini);
    // While a shortcut is being captured the settings must not be redrawn — the
    // button would lose its armed state. The update is picked up on the next
    // tick.
    if (m.rev !== lastRev && !capturing) {
      if (lastRev !== -1) await refresh();
      lastRev = m.rev;
    }
  } catch (e) { /* program is shutting down */ } finally { polling = false; }
}

pace(TICK_SEEN);
