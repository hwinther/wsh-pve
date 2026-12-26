#!/usr/bin/env node
// The Browser SPARC page in a headless browser, once per machine (?arch=): types `mandel` before the
// resumed machine runs (the page holds the keys until the prompt), resumes the snapshot again,
// checks wisp's `mandel` against e2e/wisp/tests/mandel.txt, then compares the guest's uptime
// (wisp's `info`) with the wall clock, first idle and then with the page's main thread kept busy.
// The busy part is what made the SS-5's clock fall behind: QEMU's main loop sleeps in a poll()
// whose timeout is a setTimeout() on the page's thread, so it wakes up late and the sun4m timer
// runs several 10 ms periods at once (web/patches/slavio-timer-missed-ticks.patch). The other
// machines keep time from clocks that read QEMU's virtual clock, and are checked the same way.
//
//   node web/scripts/browser-check.mjs <dir with the page and its files> [seconds]
//
// The directory holds docs/public/browser-sparc/ and the build's files (web/dist/). It is served
// on 127.0.0.1 with the COOP/COEP headers the page needs. Environment: PLAYWRIGHT (the module to
// load, default playwright-core, resolved from the current directory), BROWSER (chromium or
// firefox, default chromium), CHANNEL (e.g. chrome: an installed browser instead of Playwright's)
// or EXECUTABLE (a browser binary, e.g. Debian's /usr/bin/chromium),
// ARCHES (comma-separated keys of machines.json, default all), MIN_RATIO (default 0.9), MANDEL
// (the expected rows, default e2e/wisp/tests/mandel.txt next to this script's checkout), BENCH=1
// (also runs `bench`), COLD=1 (also boots each machine from its firmware, ?cold, and times it).
// MODES (comma-separated, default serial,fb,doom,wshdemo): besides the serial shell (`serial`, the checks
// above), the display modes of the machines that have them in machines.json. `fb`: the canvas gets
// the machine's screen at the display's size; `fbtest` on the serial shell draws wisp's colour bars
// (a white border around eight vertical bars), which must be on the canvas pixel for pixel (and the
// canvas's SHA-256 is printed); then `keytest`, with A, B, Enter and Esc pressed on the focused
// canvas, must report the machine's own keyboard and Linux key codes 30, 48, 28 and 1, and
// `mousetest`, with the pointer captured, the machine's mouse, its motion and its buttons. `doom`: the
// snapshot resumes fbDOOM at its title (with -fps). The frame rate, from the frames and times fbDOOM
// prints (its demo follows the title, and loading a level is part of it), and the canvas's redraws
// are measured for DOOM_SECONDS (default 30), then Esc, Enter, Enter, Enter start a game and both
// are measured again; there must be frames each time and the canvas must change. `wshdemo`: the
// snapshot resumes wshdemo in its cube; it goes through its three parts by itself (10 s of the guest's
// time each) and prints `WSHDEMO: FPS part=P fps=F ms=M` on the serial console about once a second
// (once a frame when a frame takes longer). The check waits for the cube, the tunnel, the plasma, the
// cube and the tunnel again (at most WSHDEMO_TIMEOUT seconds, default 900), so that each part has had
// a whole turn after the one it was resumed in (whose frames include QEMU translating the code anew),
// and reports each part's frame rate over that turn: the frames drawn over the time they took, from
// the FPS lines, less the turn's first line, which can hold the end of the part before. There must
// be FPS lines for all three parts and the canvas must change. A mode's "kind" in machines.json says which
// of the three it is (sun4u's `ffb`, `ffb-doom` and `ffb-wshdemo`, on the Creator3D with the Sun
// keyboard and mouse, are an `fb`, a `doom` and a `wshdemo` mode); MODES takes kinds or the modes'
// own names. On the Creator3D wshdemo must store its frames into the card's mapped 32-bit view
// (e2e/3dfx/soft/fbdev.c) rather than write() them a byte at a time: its snapshot's transcript
// (<snapshot>-<memory>m.log next to the page) must say so.
// Sound (SOUND=0 leaves it out), in the display modes, after the checks above, which run with the
// page's sound off. What is checked is what the page's audio worklet puts out: a tap in it (audio-worklet.js)
// hands every block to the check, which writes them to a WAV file at the AudioContext's rate, so the
// ring, the rate conversion and the clock matching are all in it; only the browser's own mixer and the
// sound card are not. `fb`: the button starts "off" and QEMU then keeps nothing for the page; a tone plays
// at the wall clock's pace with the sound off, on, and with a reader that has stopped (the
// ring full, frames dropped); and with the sound on, wisp's `soundtest sig` at SOUND_RATES (default
// 22050,44100; 11025,22050 on the SS-5) must pass e2e/audio/wavcheck.py's signature check: per 500 ms segment and channel the
// frequency, the length, no gap, the channels not swapped. `wshdemo`: SOUND_SECONDS (default 25)
// of the music, with its level and its silent stretches; there must be sound, and no more than
// SOUND_MAX_GAPS (default 0.02) of the time silent for 20 ms or longer. `doom`: the pistol is fired in the
// started game; at least three effects must be heard. SOUND_DIR keeps the WAV files (<machine>-<mode>.wav).
// Prints a JSON line per machine with the numbers. Exits 1 when a check fails.
import { spawnSync } from "node:child_process";
import { createServer } from "node:http";
import { mkdtemp, readFile, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { createRequire } from "node:module";
import { dirname, extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";

const dir = process.argv[2];
const seconds = Number(process.argv[3] || 30);
if (!dir) {
  console.error("usage: browser-check.mjs <dir> [seconds]");
  process.exit(2);
}
const require = createRequire(join(process.cwd(), "index.js"));
const pw = require(process.env.PLAYWRIGHT || "playwright-core");
const minRatio = Number(process.env.MIN_RATIO || 0.9);
const here = dirname(fileURLToPath(import.meta.url));
const mandelPath = process.env.MANDEL || join(here, "..", "..", "e2e", "wisp", "tests", "mandel.txt");
// the 20 rows, each closed with '|' so that no editor trims the spaces
const mandelWant = (await readFile(mandelPath, "utf8")).split("\n").filter(Boolean).map((l) => l.replace(/\|$/, ""));
const machines = JSON.parse(await readFile(join(dir, "machines.json"), "utf8"));
const arches = (process.env.ARCHES || Object.keys(machines).join(",")).split(",");
const modes = (process.env.MODES || "serial,fb,doom,wshdemo").split(",");
const doomSeconds = Number(process.env.DOOM_SECONDS || 30);
const wshdemoTimeout = Number(process.env.WSHDEMO_TIMEOUT || 900);
const soundOn = process.env.SOUND !== "0";
const soundRatesSet = process.env.SOUND_RATES?.split(",").map(Number);
const soundSeconds = Number(process.env.SOUND_SECONDS || 25);
const soundMaxGaps = Number(process.env.SOUND_MAX_GAPS || 0.02);
const soundDir = process.env.SOUND_DIR || (await mkdtemp(join(tmpdir(), "browser-sound-")));
const wavcheck = process.env.WAVCHECK || join(here, "..", "..", "e2e", "audio", "wavcheck.py");
const WSHDEMO_PARTS = ["cube", "tunnel", "plasma"];
// The keyboard and mouse keytest and mousetest must find on each machine (e2e/wisp/framebuffer.py INPUT_DEVICES)
const KEYBOARDS = {
  sparc32: "Sun Type 5 keyboard", sparc64: "AT Translated Set 2 keyboard",
  x86_64: "AT Translated Set 2 keyboard", aarch64: "QEMU Virtio Keyboard",
};
const MICE = {
  sparc32: "Sun Mouse", sparc64: "ImExPS/2 Generic Explorer Mouse",
  x86_64: "ImExPS/2 Generic Explorer Mouse", aarch64: "QEMU Virtio Mouse",
};
// A mode's own display device with other input devices: the Creator3D's sun4u has the Sun keyboard and
// mouse on the EBus su ports (-machine sun-keyboard=on)
const DEVICE_INPUT = { ffb: ["Sun Type 5 keyboard", "Sun Mouse"] };

const types = {
  ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css",
  ".wasm": "application/wasm", ".json": "application/json",
};
const server = createServer(async (req, res) => {
  const path = normalize(decodeURIComponent(new URL(req.url, "http://x").pathname)).replace(/^([/\\])+/, "");
  try {
    const body = await readFile(join(dir, path || "index.html"));
    res.writeHead(200, {
      "Content-Type": types[extname(path)] || "application/octet-stream",
      "Cross-Origin-Opener-Policy": "same-origin",
      "Cross-Origin-Embedder-Policy": "require-corp",
      "Cross-Origin-Resource-Policy": "same-origin",
    });
    res.end(body);
  } catch {
    res.writeHead(404).end();
  }
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const base = `http://127.0.0.1:${server.address().port}/index.html`;

const browser = await pw[process.env.BROWSER || "chromium"].launch({
  headless: true,
  ...(process.env.CHANNEL ? { channel: process.env.CHANNEL } : {}),
  ...(process.env.EXECUTABLE ? { executablePath: process.env.EXECUTABLE } : {}),
});
const plain = (s) => s.replace(/\x1b\[[0-9;]*[A-Za-z]/g, "");
let failed = false;
const check = (rec, name, ok, detail) => {
  rec.checks[name] = ok ? "ok" : `FAILED${detail ? `: ${detail}` : ""}`;
  failed ||= !ok;
  console.log(`${rec.arch} ${name}: ${ok ? "ok" : "FAILED"}${detail ? ` (${detail})` : ""}`);
};

async function start(page, query, timeout) {
  await page.goto(`${base}?${query}`);
  await page.waitForFunction(
    () => ["running", "error", "stopped"].includes(window.browserSparc?.phase),
    null,
    { timeout, polling: 200 },
  );
  return page.evaluate(() => ({
    phase: window.browserSparc.phase, resume: window.browserSparc.resume,
    times: window.browserSparc.times, error: window.browserSparc.error,
  }));
}

// Types a command; returns the output after it once `done` matches, and the wall time it took.
async function run(page, command, done, timeout = 300000) {
  const before = await page.evaluate(() => window.browserSparc.output.length);
  await page.click("#terminal");
  const t0 = Date.now();
  await page.keyboard.type(`${command}\r`);
  await page.waitForFunction(
    ([b, re]) => new RegExp(re).test(window.browserSparc.output.slice(b).replace(/\x1b\[[0-9;]*[A-Za-z]/g, "")),
    [before, done.source],
    { timeout, polling: 100 },
  );
  const t1 = Date.now();
  const out = plain(await page.evaluate((b) => window.browserSparc.output.slice(b), before));
  return { out, t0, t1, ms: t1 - t0 };
}

// `mandel` typed as soon as the snapshot's transcript (with its prompt) is on the screen, before the
// machine runs: the page holds the keys until wisp's first prompt. Sent at once, the first ones
// went to the serial port before the snapshot replaced its state, and the shell got "andel".
async function earlyInput(page, query) {
  await page.goto(`${base}?${query}`);
  await page.waitForFunction(() => window.browserSparc?.times?.qemuStart !== undefined, null,
    { timeout: 180000, polling: 20 });
  await page.click("#terminal");
  const phase = await page.evaluate(() => window.browserSparc.phase);
  await page.keyboard.type("mandel\r");
  await page.waitForFunction(
    () => /points, \d+ iterations|unknown command/.test(window.browserSparc.output.replace(/\x1b\[[0-9;]*[A-Za-z]/g, "")),
    null,
    { timeout: 300000, polling: 100 },
  );
  const out = plain(await page.evaluate(() => window.browserSparc.output));
  return { typedIn: phase, ok: /points, \d+ iterations/.test(out), detail: (/\S*: unknown command/.exec(out) || [""])[0] };
}

// The canvas: its size and RGBA bytes (base64), and its SHA-256.
async function canvasPixels(page) {
  const r = await page.evaluate(async () => {
    const c = document.getElementById("screen");
    const data = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", data));
    let bin = "";
    for (let i = 0; i < data.length; i += 0x8000) bin += String.fromCharCode(...data.subarray(i, i + 0x8000));
    return { width: c.width, height: c.height, rgba: btoa(bin),
      sha256: [...hash].map((b) => b.toString(16).padStart(2, "0")).join("") };
  });
  return { ...r, rgba: Buffer.from(r.rgba, "base64") };
}

// wisp's fbtest image (e2e/wisp/framebuffer.py check_ppm): a white border, eight vertical bars
// (black, blue, green, cyan, red, magenta, yellow, white by bit 4 red, 2 green, 1 blue of the index).
function fbtestMismatch({ width, height, rgba }) {
  const rgb = (i) => [i & 4 ? 255 : 0, i & 2 ? 255 : 0, i & 1 ? 255 : 0];
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const border = x === 0 || y === 0 || x === width - 1 || y === height - 1;
      const want = rgb(border ? 7 : Math.floor((x * 8) / width));
      const at = (y * width + x) * 4;
      if (rgba[at] !== want[0] || rgba[at + 1] !== want[1] || rgba[at + 2] !== want[2] || rgba[at + 3] !== 255) {
        return `pixel (${x},${y}) is ${[...rgba.subarray(at, at + 4)]}, expected ${want},255`;
      }
    }
  }
  return null;
}

// The page's Sound button: clicks it and waits for the state it should lead to.
async function sound(page, on) {
  await page.click("#sound");
  await page.waitForFunction((want) => window.browserSparc.sound.on === want &&
    window.browserSparc.sound.context === (want ? "running" : "suspended"), on, { timeout: 20000 });
}

const counters = (page) => page.evaluate(() => window.browserSparc.soundClient.counters());

// Everything the worklet puts out from now until the returned function is called, which writes it to a
// WAV file (16-bit stereo at the context's rate). Pieces that don't follow each other are an error.
async function record(page, name) {
  const rate = await page.evaluate(() => {
    const pieces = (window.soundPieces = []);
    return window.browserSparc.soundClient.tap((piece) => pieces.push(piece));
  });
  return async () => {
    const got = await page.evaluate(() => {
      window.browserSparc.soundClient.tap(null);
      const pieces = window.soundPieces;
      const total = pieces.reduce((n, p) => n + p.left.length, 0);
      const pcm = new Int16Array(total * 2);
      const clip = (x) => Math.max(-32768, Math.min(32767, Math.round(x * 32768)));
      let at = 0;
      let jumps = 0;
      pieces.forEach((p, k) => {
        if (k && p.frame !== pieces[k - 1].frame + pieces[k - 1].left.length) jumps++;
        for (let i = 0; i < p.left.length; i++, at += 2) {
          pcm[at] = clip(p.left[i]);
          pcm[at + 1] = clip(p.right[i]);
        }
      });
      const bytes = new Uint8Array(pcm.buffer);
      let bin = "";
      for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
      return { jumps, pcm: btoa(bin) };
    });
    const pcm = Buffer.from(got.pcm, "base64");
    const head = Buffer.alloc(44);
    head.write("RIFF", 0);
    head.writeUInt32LE(36 + pcm.length, 4);
    head.write("WAVEfmt ", 8);
    head.writeUInt32LE(16, 16);
    head.writeUInt16LE(1, 20);
    head.writeUInt16LE(2, 22);
    head.writeUInt32LE(rate, 24);
    head.writeUInt32LE(rate * 4, 28);
    head.writeUInt16LE(4, 32);
    head.writeUInt16LE(16, 34);
    head.write("data", 36);
    head.writeUInt32LE(pcm.length, 40);
    const path = join(soundDir, `${name}.wav`);
    await writeFile(path, Buffer.concat([head, pcm]));
    const samples = new Int16Array(pcm.buffer, pcm.byteOffset, pcm.length / 2);
    return { path, rate, jumps: got.jumps, samples };
  };
}

// The level of a recording, from its first sound on: RMS in dBFS, the share of the time in silent
// stretches of 20 ms or longer (every sample within 1/1000 of full scale), the longest of them, and how
// many separate stretches of sound there are.
function loudness({ rate, samples }) {
  const quiet = (i) => Math.abs(samples[2 * i]) < 33 && Math.abs(samples[2 * i + 1]) < 33;
  const n = samples.length / 2;
  let first = 0;
  while (first < n && quiet(first)) first++;
  let sum = 0;
  let run = 0;
  let silent = 0;
  let longest = 0;
  let bursts = first < n ? 1 : 0;
  for (let i = first; i <= n; i++) {
    if (i < n && quiet(i)) {
      run++;
      continue;
    }
    if (run >= rate * 0.02) {
      silent += run;
      longest = Math.max(longest, run);
      if (i < n) bursts++;
    }
    run = 0;
    if (i < n) sum += samples[2 * i] ** 2 + samples[2 * i + 1] ** 2;
  }
  const span = n - first;
  return { seconds: Number((span / rate).toFixed(2)),
    rmsDbfs: sum ? Number((10 * Math.log10(sum / (2 * span) / 32768 ** 2)).toFixed(1)) : null,
    silentShare: span ? Number((silent / span).toFixed(4)) : 1,
    longestGapMs: Math.round((longest * 1000) / rate), bursts };
}

// A build without sound (versions.txt has no audiodev line: TCI) must not offer it.
async function hasSound(page, rec, mode) {
  if (/^audiodev: emscripten$/m.test(await readFile(join(dir, "versions.txt"), "utf8").catch(() => ""))) return true;
  check(rec, `${mode} no sound offered`, !(await page.isVisible("#sound")), "a build without sound");
  return false;
}

class DriverStall extends Error {}

async function checkSound(page, arch, rec, mode) {
  // the SS-5's driver holds 32 KB: twice as long at half the rate (see stalled5 below)
  const soundRates = soundRatesSet || (arch === "sparc32" ? [11025, 22050] : [22050, 44100]);
  const r = (rec[mode].sound = {});
  const label = await page.textContent("#sound");
  const before = await counters(page);
  // The SS-5's driver (Linux's sun-cs4231) stops for good when the CPU answers one of its interrupts a
  // buffer late, which a busy host can cause: write() then fails with EIO (5), and opening the device
  // again starts it afresh, or the drain at the end never returns. So there a sound that failed is played
  // again, twice at most; after that, or when soundtest hangs, the rest isn't checked, which the log says
  // (the music of the wshdemo mode must play all the same: its player copes with the driver).
  const stalled5 = (out) => arch === "sparc32" && /ok=0 errno=5/.test(out);
  r.driverStalls = 0;
  const again = async (play) => {
    for (let k = 0; ; k++) {
      const got = await play().catch((e) => {
        if (arch === "sparc32" && /Timeout/.test(e.message)) throw new DriverStall("soundtest hung");
        throw e;
      });
      if (!stalled5(got.out)) return got;
      r.driverStalls++;
      if (k === 2) throw new DriverStall("soundtest failed three times with errno=5");
    }
  };
  const tone = async (ms) => {
    const t = await again(() => run(page, `soundtest 440 ${ms}`, /WISP-SOUND v=1 .*\r?\n/, 240000));
    return { ok: new RegExp(`hz=440 ms=${ms} frames=${(ms * 441) / 10} ok=1`).test(t.out), ms: t.ms,
      line: (/WISP-SOUND.*/.exec(t.out) || [""])[0].trim() };
  };
  // soundtest's tone is always at 44,100 Hz, so the SS-5 plays the signature (4 s and a silence of 0.5 s)
  // at 11,025 Hz once and twice instead: the difference is 4.5 s.
  const wantMs = arch === "sparc32" ? 4500 : 3000;
  const signature = async (n) => {
    const t = await again(() => run(page, `soundtest sig ${Array(n).fill(11025).join(" ")}`,
      new RegExp(`(WISP-SOUND v=1 .*sig=1 [^]*?ok=1\\s[^]*?){${n}}|ok=0 errno=\\d+\\s`), 240000));
    return { ok: !/ok=0/.test(t.out), ms: t.ms, line: (/WISP-SOUND.*/.exec(t.out) || [""])[0].trim() };
  };
  // 4 s of a tone: the machine must play it in that time whatever the page does with it. A tone of 1 s
  // before it, on code that has run once, gives what typing, starting and ending take, to within some
  // tenths of a second on a busy host (the exact rate is the signature's to check).
  const pace = async () => {
    const short = arch === "sparc32" ? await signature(1) : await tone(1000);
    const long = arch === "sparc32" ? await signature(2) : await tone(4000);
    return { ...long, ok: short.ok && long.ok, shortMs: short.ms, longMs: long.ms };
  };
  await (arch === "sparc32" ? signature(1) : tone(1000));
  const off = await pace();
  const after = await counters(page);
  check(rec, `${mode} sound off`, label === "Sound: off" && off.ok && after && after.written === (before?.written ?? 0),
    `${label}; ${off.line}; ${after?.written} frames kept`);
  // a reader that has stopped: the page says it listens and nothing reads
  await page.evaluate(() => window.browserSparc.soundClient.pretend(true));
  const stalled = await pace();
  const full = await counters(page);
  await page.evaluate(() => window.browserSparc.soundClient.pretend(false));
  check(rec, `${mode} sound with a stopped reader`, stalled.ok && full.dropped > 0,
    `${stalled.line}; ${full.dropped} frames dropped`);
  await sound(page, true);
  const on = await pace();
  // (the quickest of the three short ones: a busy host only ever adds to them)
  const shortest = Math.min(off.shortMs, stalled.shortMs, on.shortMs);
  for (const p of [off, stalled, on]) p.ms = p.longMs - shortest;
  r.toneMs = { off: off.ms, stalled: stalled.ms, on: on.ms };
  const all = [off.ms, stalled.ms, on.ms];
  check(rec, `${mode} sound pace`, on.ok && Math.min(...all) >= 0.9 * wantMs && (r.driverStalls > 0 || Math.max(...all) <= 1.5 * wantMs),
    `${wantMs / 1000} s of sound in ${all.join(", ")} ms with the sound off, a stopped reader, on${r.driverStalls ? `; ${r.driverStalls} driver stalls` : ""}`);
  await page.waitForTimeout(1000);
  let c0;
  let c1;
  let wav;
  const sig = await again(async () => {
    const stop = await record(page, `${arch}-${mode}-signature`);
    c0 = await counters(page);
    const played = await run(page, `soundtest sig ${soundRates.join(" ")}`,
      new RegExp(`(WISP-SOUND v=1 .*sig=1 [^]*?ok=1\\s[^]*?){${soundRates.length}}|ok=0 errno=\\d+\\s`), 300000);
    await page.waitForTimeout(1500);
    wav = await stop();
    c1 = await counters(page);
    return played;
  });
  await sound(page, false);
  const py = spawnSync("python3", [wavcheck, wav.path, "--signature", String(soundRates.length)], { encoding: "utf8", maxBuffer: 1 << 24 });
  let result = null;
  try {
    result = JSON.parse(py.stdout);
  } catch {
    // reported below
  }
  r.contextRate = wav.rate;
  r.underruns = c1.underruns - c0.underruns;
  r.dropped = c1.dropped - c0.dropped;
  r.signatures = result?.signatures.map((s) => ({ s: s.duration_s, maxGapMs: Math.max(...s.max_gap_ms), rmsDbfs: s.rms_dbfs,
    leftHz: s.segments.map((x) => x.left_hz), rightHz: s.segments.map((x) => x.right_hz) }));
  r.wav = wav.path;
  check(rec, `${mode} sound signature`, Boolean(result?.ok) && wav.jumps === 0 && !/ok=0/.test(sig.out),
    result ? `${soundRates.join(", ")} Hz in a ${wav.rate} Hz context: ${result.signatures.map((s) => `${s.duration_s} s, longest gap ${Math.max(...s.max_gap_ms)} ms, ${s.rms_dbfs[0]} dBFS`).join("; ")}` +
      `; ${r.underruns} underruns, ${r.dropped} dropped${wav.jumps ? `, ${wav.jumps} pieces missing` : ""}${result.reasons.length ? `; ${result.reasons.slice(0, 6).join("; ")}` : ""}`
      : `wavcheck.py: ${(py.stderr || String(py.error)).trim().slice(-300)}`);
}

// Records what the page plays while the program in a Doom or wshdemo mode runs.
async function listen(page, arch, rec, mode, during) {
  await sound(page, true);
  const stop = await record(page, `${arch}-${mode}`);
  const c0 = await counters(page);
  await during();
  const wav = await stop();
  const c1 = await counters(page);
  await sound(page, false);
  const r = (rec[mode].sound = { ...loudness(wav), contextRate: wav.rate, jumps: wav.jumps,
    underruns: c1.underruns - c0.underruns, dropped: c1.dropped - c0.dropped, wav: wav.path });
  return r;
}

async function checkFb(page, arch, rec, mode, entry) {
  const query = `${arch === "sparc32" ? "" : `arch=${arch}&`}mode=${mode}`;
  const [keyboard, mouseName] = DEVICE_INPUT[entry.device] || [KEYBOARDS[arch], MICE[arch]];
  const st = await start(page, query, 300000);
  const r = (rec[mode] = { resume: st.resume, promptAfterQemuStartMs: st.times.prompt - st.times.qemuStart });
  check(rec, `${mode} snapshot start`, st.phase === "running" && st.resume, st.error || st.phase);
  if (st.phase !== "running") return;
  const shown = await page.evaluate(() => window.browserSparc.display);
  r.canvas = `${shown.width}x${shown.height}`;
  check(rec, `${mode} canvas`, shown.attached && shown.width > 0 && shown.drawn > 0, JSON.stringify(shown));

  const t = await run(page, "fbtest", /WISP-FB v=1 .* drawn=\d/, 300000);
  const fb = /WISP-FB v=1 dev=\S+ xres=(\d+) yres=(\d+) bpp=(\d+)/.exec(t.out);
  r.fbtest = fb ? `${fb[1]}x${fb[2]}x${fb[3]}` : t.out.slice(-200);
  r.fbtestMs = t.ms;
  let bad = "no WISP-FB line";
  let shot = null;
  for (let i = 0; fb && i < 20; i++) {
    await page.waitForTimeout(500);
    shot = await canvasPixels(page);
    bad = shot.width === Number(fb[1]) && shot.height === Number(fb[2])
      ? fbtestMismatch(shot) : `canvas ${shot.width}x${shot.height}, fbtest ${fb[1]}x${fb[2]}`;
    if (!bad) break;
  }
  if (shot) r.sha256 = shot.sha256;
  check(rec, `${mode} colour bars on the canvas`, !bad, bad || `sha256 ${shot.sha256}`);
  await run(page, "clear", new RegExp(`wisp:${arch}>`), 60000);

  // keytest on the serial shell; the keys pressed on the canvas
  const before = await page.evaluate(() => window.browserSparc.output.length);
  await page.click("#terminal");
  await page.keyboard.type("keytest\r");
  await page.waitForFunction(
    ([b]) => /WISP-KEYBOARD dev=\S+ name=.*\r?\n|keytest:/.test(window.browserSparc.output.slice(b)),
    [before], { timeout: 120000, polling: 100 });
  const opened = plain(await page.evaluate((b) => window.browserSparc.output.slice(b), before));
  const name = (/WISP-KEYBOARD dev=\S+ name=(.*?)\r?\n/.exec(opened) || [])[1];
  await page.focus("#screen");
  const t0 = Date.now();
  for (const key of ["a", "b", "Enter", "Escape"]) {
    await page.keyboard.press(key, { delay: 40 });
    await page.waitForTimeout(80);
  }
  await page.waitForFunction(
    ([b, p]) => window.browserSparc.output.slice(b).replace(/\x1b\[[0-9;]*[A-Za-z]/g, "").split("WISP-KEYBOARD")[1]?.includes(p),
    [before, `wisp:${arch}>`], { timeout: 120000, polling: 100 }).catch(() => {});
  const answer = plain(await page.evaluate((b) => window.browserSparc.output.slice(b), before));
  const codes = [...answer.matchAll(/^WISP-KEY v=1 code=(\d+) value=1\r?$/gm)].map((m) => Number(m[1]));
  r.keys = { keyboard: name, codes, ms: Date.now() - t0 };
  check(rec, `${mode} keyboard`, name === keyboard && codes.join() === "30,48,28,1",
    `${name}: ${codes.join(" ")}`);

  // mousetest the same way, with the pointer locked to the canvas ("Capture the mouse"): motion right
  // and down, a left click, then the right button, which ends it.
  // The pointer is captured first: Chromium sends one jump when the lock starts. Focusing the terminal
  // keeps the lock.
  const from = await page.evaluate(() => window.browserSparc.output.length);
  await page.click("#capture");
  await page.waitForFunction(() => document.pointerLockElement?.id === "screen", null, { timeout: 10000 });
  await page.waitForTimeout(500);
  // As DOM events: headless Chromium reports a locked pointer's movement wrongly for the mouse
  // Playwright drives (each press jumps by the pointer's position on the page).
  const send = (type, init) => page.evaluate(([t, o]) => {
    document.getElementById("screen").dispatchEvent(new MouseEvent(t, { bubbles: true, ...o }));
  }, [type, init]);
  // A Sun mouse sends at 1200 baud, and Linux opens it at 4800 and finds its rate from the breaks
  // a receiver at another rate gets: it loses the first packets, about 3 on the SS-5 and 9 on the
  // Creator3D sun4u, as when one first moves a real Sun's mouse. Move it first, as
  // e2e/wisp/framebuffer.py does (find_sun_mouse_rate()); always the same way, so that moves the
  // mouse sums while a packet is on its way never cancel out to no packet.
  if (mouseName === "Sun Mouse") {
    for (let i = 0; i < 24; i++) {
      await send("mousemove", { movementX: 2, movementY: 0 });
      await page.waitForTimeout(100);
    }
  }
  await page.focus("#terminal textarea");
  await page.keyboard.type("mousetest\r");
  await page.waitForFunction(
    ([b]) => /WISP-MOUSE dev=\S+ name=.*\r?\n|mousetest:/.test(window.browserSparc.output.slice(b)),
    [from], { timeout: 120000, polling: 100 });
  // Two moves, not more: the SS-5's kernel makes five events of each, mousetest prints a line for every
  // one, and at the SS-5's console speed (up to half a second a line on a CI runner) five moves
  // used up mousetest's 10 seconds before it got to the buttons.
  for (const movementY of [8, 7]) {
    await send("mousemove", { movementX: 15, movementY });
    await page.waitForTimeout(80);
  }
  for (const button of [0, 2]) {
    for (const type of ["mousedown", "mouseup"]) {
      await send(type, { button });
      await page.waitForTimeout(80);
    }
  }
  await page.waitForFunction(
    ([b, p]) => window.browserSparc.output.slice(b).replace(/\x1b\[[0-9;]*[A-Za-z]/g, "").split("WISP-MOUSE dev")[1]?.includes(p),
    [from, `wisp:${arch}>`], { timeout: 120000, polling: 100 }).catch(() => {});
  await page.evaluate(() => document.exitPointerLock());
  const mouse = plain(await page.evaluate((b) => window.browserSparc.output.slice(b), from));
  const events = [...mouse.matchAll(/^WISP-MOUSE-EV type=(\d+) code=(\d+) value=(-?\d+)\r?$/gm)].map((m) => m.slice(1).map(Number));
  const sum = (code) => events.filter(([t, c]) => t === 2 && c === code).reduce((n, [, , v]) => n + v, 0);
  const buttons = events.filter(([t]) => t === 1).map(([, c, v]) => `${c}:${v}`).join(" ");
  const device = (/WISP-MOUSE dev=\S+ name=(.*?)\r?\n/.exec(mouse) || [])[1];
  r.mouse = { device, x: sum(0), y: sum(1), buttons };
  // The Sun mouse (the SS-5's, the Creator3D sun4u's) splits a move and adds a compensating step:
  // only its direction counts, as in e2e/wisp/framebuffer.py.
  const moved = mouseName === "Sun Mouse" ? sum(0) > 0 && sum(1) > 0 : sum(0) === 30 && sum(1) === 15;
  check(rec, `${mode} mouse`, device === mouseName && moved && buttons === "272:1 272:0 273:1",
    `${device}: x ${sum(0)}, y ${sum(1)}, buttons ${buttons}`);
  if (soundOn && await hasSound(page, rec, mode)) {
    await checkSound(page, arch, rec, mode).catch((e) => {
      if (!(e instanceof DriverStall)) throw e;
      rec[mode].sound.notChecked = e.message;
      console.log(`${arch} ${mode} sound: NOT CHECKED further (the guest's sound driver: ${e.message})`);
    });
  }
}

async function checkDoom(page, arch, rec, mode) {
  const query = `${arch === "sparc32" ? "" : `arch=${arch}&`}mode=${mode}`;
  const st = await start(page, query, 600000);
  const r = (rec[mode] = { resume: st.resume, readyAfterQemuStartMs: st.times.prompt - st.times.qemuStart });
  check(rec, `${mode} snapshot start`, st.phase === "running" && st.resume, st.error || st.phase);
  if (st.phase !== "running") return;
  // fbDOOM's own frame rate (-fps: a line a second) and the canvas's redraws over a while
  const measure = async () => {
    const b = await page.evaluate(() => [window.browserSparc.output.length, window.browserSparc.display.drawn]);
    const t0 = Date.now();
    await page.waitForTimeout(doomSeconds * 1000);
    // Loading a level can take longer than that without a frame: wait for the first one (the rate
    // is computed from the frames' own time, so a longer window doesn't change it).
    await page.waitForFunction((from) => /fbdoom: fps \d+ \([1-9]/.test(window.browserSparc.output.slice(from)), b[0],
      { timeout: 180000, polling: 500 }).catch(() => {});
    const [out, drawn] = await page.evaluate((x) => [window.browserSparc.output.slice(x), window.browserSparc.display.drawn], b[0]);
    const secs = (Date.now() - t0) / 1000;
    // "fps N (F in M ms)": N is rounded, which says nothing near one frame a second, so the rate is
    // computed from the frames and the guest's time. The median and the slowest frame as well: loading
    // a level takes seconds without one.
    const lines = [...plain(out).matchAll(/^fbdoom: fps \d+ \((\d+) in (\d+) ms\)\r?$/gm)]
      .map((m) => [Number(m[1]), Number(m[2])]);
    const frames = lines.reduce((n, [f]) => n + f, 0);
    const ms = lines.reduce((n, [, t]) => n + t, 0);
    const each = lines.flatMap(([f, t]) => Array(f).fill(Math.round(t / f))).sort((x, y) => x - y);
    return { frames, guestMs: ms, wallS: Number(secs.toFixed(1)),
      fps: ms ? Number(((frames * 1000) / ms).toFixed(2)) : null,
      medianMs: each[each.length >> 1] ?? null, slowestMs: each.at(-1) ?? null,
      canvasRedrawsPerS: Number(((drawn - b[1]) / secs).toFixed(2)) };
  };
  r.title = await measure();
  const shotA = await canvasPixels(page);
  await page.focus("#screen");
  for (const key of ["Escape", "Enter", "Enter", "Enter"]) {
    await page.keyboard.press(key, { delay: 60 });
    await page.waitForTimeout(3000);
  }
  r.game = await measure();
  const shotB = await canvasPixels(page);
  r.sha256 = [shotA.sha256, shotB.sha256];
  console.log(`${arch} ${mode}: title ${JSON.stringify(r.title)}, game ${JSON.stringify(r.game)}`);
  check(rec, `${mode} frames`, r.title.frames > 0 && r.game.frames > 0 && shotA.sha256 !== shotB.sha256,
    `title ${r.title.fps} fps, game ${r.game.fps} fps, canvas ${shotA.sha256 === shotB.sha256 ? "unchanged" : "changed"}`);
  if (!soundOn || !(await hasSound(page, rec, mode))) return;
  // The game takes a key once a frame, so a slow one gets it held for two frames and time for two more. Below
  // a frame in 5 s (the Creator3D on a busy host) there are too few of them to judge the sound by.
  if (r.game.fps < 0.2) {
    console.log(`${arch} ${mode} sound: NOT CHECKED (the game runs at ${r.game.fps} fps)`);
    return;
  }
  const frameMs = 1000 / r.game.fps;
  const heard = await listen(page, arch, rec, mode, async () => {
    await page.focus("#screen");
    for (let i = 0; i < 6; i++) {
      await page.keyboard.press("ControlLeft", { delay: Math.max(400, 2 * frameMs) });
      await page.waitForTimeout(Math.max(3000, 2 * frameMs));
    }
  });
  check(rec, `${mode} sound`, heard.bursts >= 3 && heard.rmsDbfs > -50,
    `${heard.bursts} separate effects in ${heard.seconds} s, ${heard.rmsDbfs} dBFS, ${heard.underruns} underruns`);
}

// wshdemo's FPS lines, in order: [part, fps, ms] (ms: the mean frame time in the line's window)
function wshdemoLines(text) {
  return [...plain(text).matchAll(/^WSHDEMO: FPS part=(\w+) fps=([\d.]+) ms=([\d.]+)\r?$/gm)]
    .map((m) => [m[1], Number(m[2]), Number(m[3])]);
}

// Per part: the frames and their time from the FPS lines of its whole turns (not the first turn, the
// one the snapshot resumed, nor an unfinished last one, while there are others), each turn without its
// first line (its window can start in the part before) unless that is the turn's only line. A line covers a
// second, or one frame when a frame takes longer, and ms is its mean frame time: the frames over the
// time of all those windows (from ms, since fps has one decimal, which says little at 0.1-0.3).
function wshdemoRates(lines) {
  const runs = [];
  for (const [part, fps, ms] of lines) {
    if (!runs.length || runs.at(-1).part !== part) runs.push({ part, lines: [] });
    runs.at(-1).lines.push([fps, ms]);
  }
  const whole = runs.length > 2 ? runs.slice(1, -1) : runs;
  const out = {};
  for (const part of WSHDEMO_PARTS) {
    let mine = whole.filter((r) => r.part === part);
    if (!mine.length) mine = runs.filter((r) => r.part === part);
    const use = mine.flatMap((r) => (r.lines.length > 1 ? r.lines.slice(1) : r.lines));
    if (!use.length) continue;
    const windowMs = (ms) => Math.max(1000, ms);
    const frames = use.reduce((n, [, ms]) => n + windowMs(ms) / ms, 0);
    const ms = use.reduce((n, [, ms]) => n + windowMs(ms), 0);
    const each = use.map(([, m]) => m).sort((x, y) => x - y);
    out[part] = { lines: use.length, fps: Number(((frames * 1000) / ms).toFixed(frames * 1000 < ms * 10 ? 3 : 2)),
      medianFrameMs: each[each.length >> 1], minFps: Math.min(...use.map(([f]) => f)),
      maxFps: Math.max(...use.map(([f]) => f)) };
  }
  return out;
}

async function checkWshdemo(page, arch, rec, mode, entry) {
  if (entry.device === "ffb") {
    const log = await readFile(join(dir, `${entry.snapshot}-${machines[arch].display.memory}m.log`), "latin1").catch(() => "");
    const line = (/^WSHDEMO: INFO fb .*$/m.exec(plain(log)) || [""])[0].trim();
    check(rec, `${mode} dfb32`, line.includes("(dfb32)"), line || "no WSHDEMO: INFO fb line in the snapshot's transcript");
  }
  const query = `${arch === "sparc32" ? "" : `arch=${arch}&`}mode=${mode}`;
  const st = await start(page, query, 600000);
  const r = (rec[mode] = { resume: st.resume, readyAfterQemuStartMs: st.times.prompt - st.times.qemuStart });
  check(rec, `${mode} snapshot start`, st.phase === "running" && st.resume, st.error || st.phase);
  if (st.phase !== "running") return;
  const b = await page.evaluate(() => [window.browserSparc.output.length, window.browserSparc.display.drawn]);
  const t0 = Date.now();
  const shotA = await canvasPixels(page);
  // the cube it was resumed in, the tunnel, the plasma, the cube and the tunnel again: every part has
  // had a whole turn after the first
  await page.waitForFunction(
    (from) => {
      const parts = [...window.browserSparc.output.slice(from).replace(/\x1b\[[0-9;]*[A-Za-z]/g, "")
        .matchAll(/^WSHDEMO: FPS part=(\w+) /gm)].map((m) => m[1]).filter((p, i, a) => p !== a[i - 1]);
      return parts.join(" ").includes("cube tunnel plasma cube tunnel");
    },
    b[0], { timeout: wshdemoTimeout * 1000, polling: 500 }).catch(() => {});
  const [out, drawn] = await page.evaluate((x) => [window.browserSparc.output.slice(x), window.browserSparc.display.drawn], b[0]);
  const secs = (Date.now() - t0) / 1000;
  const shotB = await canvasPixels(page);
  const lines = wshdemoLines(out);
  r.wallS = Number(secs.toFixed(1));
  r.lines = lines.length;
  r.parts = wshdemoRates(lines);
  r.canvasRedrawsPerS = Number(((drawn - b[1]) / secs).toFixed(2));
  r.sha256 = [shotA.sha256, shotB.sha256];
  const summary = WSHDEMO_PARTS.map((p) => `${p} ${r.parts[p]?.fps ?? "-"} fps`).join(", ");
  console.log(`${arch} ${mode}: ${summary} (${JSON.stringify(r.parts)}), ${r.canvasRedrawsPerS} canvas redraws/s in ${r.wallS} s`);
  const missing = WSHDEMO_PARTS.filter((p) => !(r.parts[p]?.fps > 0));
  check(rec, `${mode} frames`, !missing.length && shotA.sha256 !== shotB.sha256,
    `${summary}${missing.length ? `, no frames in ${missing.join(" ")}` : ""}, canvas ${shotA.sha256 === shotB.sha256 ? "unchanged" : "changed"}`);
  if (!soundOn || !(await hasSound(page, rec, mode))) return;
  const from = await page.evaluate(() => window.browserSparc.output.length);
  const heard = await listen(page, arch, rec, mode, () => page.waitForTimeout(soundSeconds * 1000));
  heard.lines = wshdemoLines(await page.evaluate((x) => window.browserSparc.output.slice(x), from));
  check(rec, `${mode} music`, heard.rmsDbfs > -40 && heard.silentShare <= soundMaxGaps,
    `${heard.seconds} s at ${heard.rmsDbfs} dBFS, silent ${(heard.silentShare * 100).toFixed(1)}% of the time, longest gap ${heard.longestGapMs} ms, ${heard.underruns} underruns`);
}

async function checkMachine(arch) {
  const rec = { arch, checks: {} };
  const page = await browser.newPage();
  page.on("pageerror", (e) => console.log(`${arch} page error:`, e.message));
  try {
    // the display modes in the table's order, each by its kind
    for (const [mode, entry] of Object.entries(machines[arch].display?.modes || {})) {
      const kind = entry.kind || mode;
      if (!modes.includes(kind) && !modes.includes(mode)) continue;
      if (kind === "fb") await checkFb(page, arch, rec, mode, entry);
      else if (kind === "doom") await checkDoom(page, arch, rec, mode);
      else if (kind === "wshdemo") await checkWshdemo(page, arch, rec, mode, entry);
    }
    if (!modes.includes("serial")) return rec;
    const query = arch === "sparc32" ? "" : `arch=${arch}`;
    const early = await earlyInput(page, query);
    check(rec, "early input", early.ok, early.detail || `typed while ${early.typedIn}`);
    const st = await start(page, query, 180000);
    rec.snapshot = { resume: st.resume, loadedMs: st.times.loaded, restoredMs: st.times.restored,
      promptAfterQemuStartMs: st.times.prompt - st.times.qemuStart };
    check(rec, "snapshot start", st.phase === "running" && st.resume, st.error || st.phase);
    if (st.phase !== "running") return rec;

    // mandel, row by row
    const m = await run(page, "mandel", /points, \d+ iterations, \d+ ms/);
    const lines = m.out.split(/\r?\n/);
    const footer = lines.findIndex((l) => /^ {2}\d+ x \d+ points, /.test(l));
    const rows = lines.slice(Math.max(0, footer - mandelWant.length), footer).map((l) => l.slice(1));
    const bad = mandelWant.map((w, i) => (rows[i] === w ? -1 : i)).filter((i) => i >= 0);
    rec.mandel = { guestMs: Number(/iterations, (\d+) ms/.exec(m.out)[1]), wallMs: m.ms };
    check(rec, "mandel", bad.length === 0, bad.length ? `rows ${bad.slice(0, 5)} differ` : "");

    if (process.env.BENCH) {
      const b = await run(page, "bench", /crc32 0x[0-9a-f]{8} after \d+ rounds \(\d+ KiB\) in \d+ ms/, 600000);
      rec.bench = { guestMs: Number(/in (\d+) ms/.exec(b.out)[1]), wallMs: b.ms };
      rec.bench.ratio = Number((rec.bench.guestMs / rec.bench.wallMs).toFixed(3));
      console.log(`${arch} bench: guest ${rec.bench.guestMs} ms in ${b.ms} ms of wall time`);
    }

    // wisp's uptime, against the wall clock half-way between typing the command and its answer
    const uptime = async () => {
      const r = await run(page, "info", /uptime\s+\d+\.\d+ s/, 120000);
      return { wall: (r.t0 + r.t1) / 2000, guest: Number(/uptime\s+(\d+\.\d+) s/.exec(r.out)[1]) };
    };
    const measure = async (label, busyMs) => {
      const a = await uptime();
      if (busyMs) {
        // tasks of busyMs back to back on the page's thread, as a page busy rendering would have
        await page.evaluate((ms) => {
          window.clockCheckBusy = setInterval(() => {
            const t = performance.now();
            while (performance.now() - t < ms);
          }, 1);
        }, busyMs);
      }
      await page.waitForTimeout(seconds * 1000);
      if (busyMs) {
        await page.evaluate(() => clearInterval(window.clockCheckBusy));
        // The first command after it waits for the input that queued up and, on the SS-5, for the
        // guest to take the timer ticks it was owed; its uptime is right, but the half-way point of
        // a long wait is not when it was read. The next one answers at once.
        await uptime();
      }
      const b = await uptime();
      const ratio = (b.guest - a.guest) / (b.wall - a.wall);
      rec[label] = Number(ratio.toFixed(3));
      check(rec, `clock ${label}`, ratio >= minRatio,
        `guest ${(b.guest - a.guest).toFixed(2)} s in ${(b.wall - a.wall).toFixed(2)} s, ratio ${ratio.toFixed(3)}, minimum ${minRatio}`);
    };
    await measure("idle", 0);
    await measure("busy", 30);

    if (process.env.COLD) {
      const c = await start(page, `${query ? `${query}&` : ""}cold`, 1800000);
      rec.cold = { promptAfterQemuStartMs: c.times.prompt - c.times.qemuStart,
        firstOutputMs: c.times.firstOutput - c.times.qemuStart,
        linuxMs: c.times.linux ? c.times.linux - c.times.qemuStart : null };
      check(rec, "cold boot", c.phase === "running" && !c.resume, c.error || c.phase);
    }
  } catch (e) {
    check(rec, "run", false, String(e.message || e).split("\n")[0]);
  } finally {
    await page.close();
  }
  return rec;
}

try {
  for (const arch of arches) {
    if (!machines[arch]) throw new Error(`no machine ${arch} in machines.json`);
    console.log(`RESULT ${JSON.stringify(await checkMachine(arch))}`);
  }
} finally {
  await browser.close();
  server.close();
}
process.exit(failed ? 1 : 0);
