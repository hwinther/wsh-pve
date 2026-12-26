// Browser SPARC: boots wisp's shell on QEMU (WebAssembly, TCG interpreter) with its serial console
// in xterm.js. The SS-5 (qemu-system-sparc) by default; ?arch= picks one of wisp's other machines
// from machines.json (sparc64 sun4u, x86_64 pc, aarch64 virt), each a QEMU module of its own, so
// a machine's page downloads only its own emulator, firmware, kernel and snapshot.
//
// The console: QEMU opens /dev/wsh-serial with `-chardev pipe` (one path, read and write). That
// path is a character device this script registers in Emscripten's file system before QEMU starts.
// The file system lives on the page's main thread, and QEMU's threads reach it through proxied
// system calls, so the device's handlers run here, next to the terminal: write() goes straight to
// xterm.js, read() takes what was typed, and poll() reports input waiting. QEMU's main loop sleeps
// in poll(); typing wakes it through the device node's listener queue (Emscripten's asynchronous
// poll for threads).
//
// The display modes (?mode=fb, ?mode=doom, ?mode=wshdemo, where machines.json gives the machine a
// "display"): wisp's framebuffer kernel with the machine's display device and keyboard, drawn on a
// canvas next to the terminal; in Doom and wshdemo modes PID 1 runs the program from the games disk.
// A mode with a "device" (sun4u's ?mode=ffb, ?mode=ffb-doom and ?mode=ffb-wshdemo, the Creator3D)
// runs on another of the display's "devices", whose fields replace the display's own; its "kind"
// says whether it is a framebuffer, a Doom or a wshdemo mode. A mode with "disk": false runs
// without the display's disk. QEMU runs with -display emscripten (web/patches/emscripten-display.patch): its main
// loop, in a worker, keeps an RGBA copy of the screen and a ring of input events in the module's
// memory (a SharedArrayBuffer), and calls Module.wshDisplay.attach() here with their address; this
// thread copies the updated rectangle to the canvas on every animation frame and puts keys (Linux
// key codes), mouse motion and buttons into the ring.
//
// Sound: the display modes' machines have their sound card ("sound" in machines.json) on QEMU's
// Emscripten audio driver (web/patches/emscripten-sound.patch), which writes what the guest plays into
// a ring in the module's memory. The Sound button creates an AudioContext (browsers want a click for
// that) with an AudioWorklet that plays the ring (audio-worklet.js). With the sound off, nothing reads
// the ring and QEMU throws the samples away; the guest never waits for either.

const params = new URLSearchParams(location.search);
const DEVICE = "/dev/wsh-serial";
// Set by main() from machines.json before QEMU starts: what the console shows once the machine is
// ready (wisp's prompt; in Doom mode fbDOOM's frame and fps lines, in wshdemo mode its FPS lines).
let READY = [];

const statusEl = document.getElementById("status");
const restartEl = document.getElementById("restart");

// For tests and the curious: timings in ms from the start of the page's script.
const state = (window.browserSparc = {
  phase: "starting",
  arch: null,
  t0: performance.now(),
  times: {},
  output: "",
  lines: [],
  exitCode: null,
});

function mark(name) {
  state.times[name] = Math.round(performance.now() - state.t0);
}

function setStatus(text) {
  statusEl.textContent = text;
}

function seconds(ms) {
  return (ms / 1000).toFixed(1) + " s";
}

// SharedArrayBuffer needs a cross-origin isolated page. GitHub Pages can't send the headers, so a
// service worker adds them (coi-sw.js) and the page reloads once under its control.
async function ensureIsolated() {
  if (window.crossOriginIsolated) return true;
  if (!("serviceWorker" in navigator)) return false;
  const flag = "browser-sparc-reloaded";
  let reloaded = false;
  try {
    reloaded = sessionStorage.getItem(flag) === "1";
  } catch (e) {
    // storage blocked: try once anyway
  }
  if (reloaded) return false;
  setStatus("Setting up cross-origin isolation...");
  await navigator.serviceWorker.register("coi-sw.js", { scope: "./" });
  await navigator.serviceWorker.ready;
  try {
    sessionStorage.setItem(flag, "1");
  } catch (e) {
    // ignore
  }
  location.reload();
  return new Promise(() => {}); // the reload takes over
}

async function fetchBytes(url, label) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${label}: HTTP ${response.status}`);
  return new Uint8Array(await response.arrayBuffer());
}

function makeTerminal() {
  const term = new window.Terminal({
    cols: 80,
    rows: 24,
    convertEol: false,
    cursorBlink: true,
    scrollback: 1000,
    // A named font for each system before the generic one: xterm.js measures the font once, when it
    // opens, and where `monospace` later drew as another font the ends of the lines were cut off.
    fontFamily:
      'ui-monospace, SFMono-Regular, Menlo, Consolas, "DejaVu Sans Mono", "Liberation Mono", "Noto Sans Mono", monospace',
    fontSize: 15,
    theme: { background: "#101418" },
  });
  term.open(document.getElementById("terminal"));
  return term;
}

// Keys typed before wisp's first prompt wait in `held` and go to the guest when it prints that
// prompt. Sent earlier, they were lost: on a resume the snapshot's transcript (and its prompt) is on
// the screen before QEMU has even started, QEMU's serial port takes the bytes while it still waits
// for the snapshot, and loading the snapshot then replaces the port's state with the saved one; on
// a cold boot the firmware or the kernel takes them before the shell reads.
function serialDevice(term) {
  const input = [];
  let held = "";
  const encoder = new TextEncoder();
  const decoder = new TextDecoder();
  let node = null;
  let FS = null;
  let promptSeen = false;
  let lineBuf = "";
  const plain = (s) => s.replace(/\x1b\[[0-9;]*[A-Za-z]/g, "");
  const POLLIN = 1;
  const POLLOUT = 4;
  const EAGAIN = 6; // Emscripten's errno value
  const send = (text) => {
    for (const b of encoder.encode(text)) input.push(b);
    // Wakes QEMU's main loop if it sleeps in poll() on the device.
    if (node && node.notifyListeners) node.notifyListeners(POLLIN);
  };

  const ops = {
    open(stream) {
      stream.seekable = false;
    },
    close() {},
    read(stream, buffer, offset, length) {
      if (input.length === 0) throw new FS.ErrnoError(EAGAIN);
      let n = 0;
      while (n < length && input.length) buffer[offset + n++] = input.shift();
      return n;
    },
    write(stream, buffer, offset, length) {
      // A copy: the heap is a SharedArrayBuffer, which xterm.js and TextDecoder don't take.
      const bytes = buffer.slice(offset, offset + length);
      term.write(bytes);
      const text = decoder.decode(bytes, { stream: true });
      state.output += text;
      if (state.output.length > 200000) state.output = state.output.slice(-100000);
      // The boot's console lines with their times, for the boot timings.
      for (const ch of text) {
        if (ch === "\n") {
          if (state.lines.length < 500) {
            state.lines.push([Math.round(performance.now() - state.t0), lineBuf.trimEnd()]);
          }
          lineBuf = "";
        } else lineBuf += ch;
      }
      if (!state.times.firstOutput) mark("firstOutput");
      if (!state.times.linux && state.output.includes("Linux version")) mark("linux");
      if (!state.times.banner && state.output.includes("WISP-BANNER")) mark("banner");
      // The prompt is coloured: compare without the escape sequences.
      if (!promptSeen && READY.some((r) => plain(state.output.slice(-200)).includes(r))) {
        promptSeen = true;
        mark("prompt");
        state.phase = "running";
        const took = seconds(state.times.prompt - state.times.qemuStart);
        setStatus(
          state.resume
            ? `Running, resumed from a snapshot of a booted machine in ${took}.`
            : `Running. Booted to the prompt in ${took}.`,
        );
        if (held) {
          // after this write has returned, as typing does
          const keys = held;
          held = "";
          state.heldKeys = keys.length;
          setTimeout(() => send(keys), 0);
        }
      }
      return length;
    },
    poll() {
      return (input.length ? POLLIN : 0) | POLLOUT;
    },
  };

  return {
    install(module) {
      FS = module.FS;
      const dev = FS.makedev(64, 0);
      FS.registerDevice(dev, ops);
      FS.mkdev(DEVICE, dev);
      node = FS.lookupPath(DEVICE).node;
    },
    // What the page itself sends, at once (the Return that asks for a fresh prompt).
    send,
    // What is typed: held until the first prompt.
    type(text) {
      if (promptSeen) {
        send(text);
        return;
      }
      if (!held) setStatus(`${statusEl.textContent} What you type is sent at the prompt.`);
      held += text;
    },
  };
}

// KeyboardEvent.code to Linux key codes (linux/input-event-codes.h), which QEMU's keyboards take.
const LINUX_KEYS = {
  Escape: 1, Digit1: 2, Digit2: 3, Digit3: 4, Digit4: 5, Digit5: 6, Digit6: 7, Digit7: 8, Digit8: 9,
  Digit9: 10, Digit0: 11, Minus: 12, Equal: 13, Backspace: 14, Tab: 15, KeyQ: 16, KeyW: 17, KeyE: 18,
  KeyR: 19, KeyT: 20, KeyY: 21, KeyU: 22, KeyI: 23, KeyO: 24, KeyP: 25, BracketLeft: 26,
  BracketRight: 27, Enter: 28, ControlLeft: 29, KeyA: 30, KeyS: 31, KeyD: 32, KeyF: 33, KeyG: 34,
  KeyH: 35, KeyJ: 36, KeyK: 37, KeyL: 38, Semicolon: 39, Quote: 40, Backquote: 41, ShiftLeft: 42,
  Backslash: 43, KeyZ: 44, KeyX: 45, KeyC: 46, KeyV: 47, KeyB: 48, KeyN: 49, KeyM: 50, Comma: 51,
  Period: 52, Slash: 53, ShiftRight: 54, NumpadMultiply: 55, AltLeft: 56, Space: 57, CapsLock: 58,
  F1: 59, F2: 60, F3: 61, F4: 62, F5: 63, F6: 64, F7: 65, F8: 66, F9: 67, F10: 68, NumLock: 69,
  ScrollLock: 70, Numpad7: 71, Numpad8: 72, Numpad9: 73, NumpadSubtract: 74, Numpad4: 75,
  Numpad5: 76, Numpad6: 77, NumpadAdd: 78, Numpad1: 79, Numpad2: 80, Numpad3: 81, Numpad0: 82,
  NumpadDecimal: 83, IntlBackslash: 86, F11: 87, F12: 88, NumpadEnter: 96, ControlRight: 97,
  NumpadDivide: 98, PrintScreen: 99, AltRight: 100, Home: 102, ArrowUp: 103, PageUp: 104,
  ArrowLeft: 105, ArrowRight: 106, End: 107, ArrowDown: 108, PageDown: 109, Insert: 110,
  Delete: 111, Pause: 119, MetaLeft: 125, MetaRight: 126, ContextMenu: 127,
};

// The page's side of QEMU's Emscripten display. Words of the block it shares (keep in step with
// ui/emscripten.c in web/patches/emscripten-display.patch):
const WD = {
  MAGIC: 0, VERSION: 1, LOCK: 2, WIDTH: 3, HEIGHT: 4, GENERATION: 5, FRAMES: 6,
  X0: 7, Y0: 8, X1: 9, Y1: 10, PIXELS_LO: 11, PIXELS_HI: 12, HEAD: 13, TAIL: 14, DROPPED: 15,
  HEADER: 16, EVENTS: 256,
};
const EV_KEY = 1;
const EV_MOTION = 2;
const EV_BUTTON = 3;

function displayClient(canvas) {
  const ctx = canvas.getContext("2d");
  let heap = null;
  let words = null;
  let generation = -1;
  let width = 0;
  let height = 0;
  let pixels = 0;
  let image = null;
  const pending = []; // events from before attach()
  const stats = (state.display = { attached: false, width: 0, height: 0, drawn: 0, updates: 0, fps: 0 });
  let second = performance.now();
  let drawnThen = 0;

  const lock = () => {
    while (Atomics.compareExchange(words, WD.LOCK, 0, 1) !== 0) {
      // QEMU holds it for a few stores
    }
  };
  const unlock = () => Atomics.store(words, WD.LOCK, 0);

  function resize(w, h) {
    canvas.width = w;
    canvas.height = h;
    canvas.style.width = `${w}px`; // one CSS pixel each; index.html limits it to the page
  }

  function frame(now) {
    lock();
    const gen = words[WD.GENERATION];
    let x0 = words[WD.X0];
    let y0 = words[WD.Y0];
    let x1 = words[WD.X1];
    let y1 = words[WD.Y1];
    words[WD.X1] = 0;
    const updates = words[WD.FRAMES];
    if (gen !== generation) {
      generation = gen;
      width = words[WD.WIDTH];
      height = words[WD.HEIGHT];
      pixels = (words[WD.PIXELS_LO] >>> 0) + (words[WD.PIXELS_HI] >>> 0) * 2 ** 32;
    }
    unlock();
    if (width && height && (canvas.width !== width || canvas.height !== height || !image)) {
      resize(width, height);
      image = ctx.createImageData(width, height);
      stats.width = width;
      stats.height = height;
      [x0, y0, x1, y1] = [0, 0, width, height];
    }
    if (image && x1 > x0 && pixels) {
      x1 = Math.min(x1, width);
      y1 = Math.min(y1, height);
      for (let y = y0; y < y1; y++) {
        const at = (y * width + x0) * 4;
        // a copy out of the shared heap, row by row
        image.data.set(heap.subarray(pixels + at, pixels + (y * width + x1) * 4), at);
      }
      ctx.putImageData(image, 0, 0, x0, y0, x1 - x0, y1 - y0);
      stats.drawn++;
    }
    stats.updates = updates;
    if (now - second >= 1000) {
      stats.fps = Math.round(((stats.drawn - drawnThen) * 1000) / (now - second));
      drawnThen = stats.drawn;
      second = now;
    }
    requestAnimationFrame(frame);
  }

  function push(ev) {
    if (!words) {
      pending.push(ev);
      return;
    }
    const head = Atomics.load(words, WD.HEAD);
    const tail = Atomics.load(words, WD.TAIL);
    if (((head - tail) >>> 0) >= WD.EVENTS) {
      Atomics.add(words, WD.DROPPED, 1);
      return;
    }
    words[WD.HEADER + ((head >>> 0) % WD.EVENTS)] = ev;
    Atomics.store(words, WD.HEAD, (head + 1) | 0);
  }

  const held = new Set();
  const key = (code, down) => {
    const lnx = LINUX_KEYS[code];
    if (lnx === undefined) return false;
    if (down) held.add(code);
    else held.delete(code);
    push((EV_KEY << 28) | (down ? 1 << 16 : 0) | lnx);
    return true;
  };
  const button = (b, down) => push((EV_BUTTON << 28) | (down ? 1 << 16 : 0) | b);
  const motion = (dx, dy) => {
    // 12 bits each: split larger moves
    while (dx || dy) {
      const x = Math.max(-2047, Math.min(2047, dx));
      const y = Math.max(-2047, Math.min(2047, dy));
      push((EV_MOTION << 28) | ((x & 0xfff) << 12) | (y & 0xfff));
      dx -= x;
      dy -= y;
    }
  };

  canvas.addEventListener("keydown", (e) => {
    if (e.repeat && LINUX_KEYS[e.code] !== undefined) {
      e.preventDefault(); // the guest repeats held keys itself
      return;
    }
    if (key(e.code, true)) e.preventDefault();
  });
  canvas.addEventListener("keyup", (e) => {
    if (key(e.code, false)) e.preventDefault();
  });
  // Keys still down when the canvas loses the focus would stay down in the guest.
  canvas.addEventListener("blur", () => {
    for (const code of [...held]) key(code, false);
  });
  const locked = () => document.pointerLockElement === canvas;
  canvas.addEventListener("mousedown", (e) => {
    canvas.focus();
    if (locked() && e.button <= 2) {
      button([0, 1, 2][e.button], true);
      e.preventDefault();
    }
  });
  canvas.addEventListener("mouseup", (e) => {
    if (locked() && e.button <= 2) button(e.button, false);
  });
  canvas.addEventListener("mousemove", (e) => {
    if (locked()) motion(e.movementX, e.movementY);
  });
  canvas.addEventListener("wheel", (e) => {
    if (!locked()) return;
    const b = e.deltaY < 0 ? 3 : 4;
    button(b, true);
    button(b, false);
    e.preventDefault();
  });
  canvas.addEventListener("contextmenu", (e) => e.preventDefault());

  return {
    resize,
    // Called by QEMU (ui/emscripten.c) on this thread: the module's heap and the block's address.
    attach(heapU8, address) {
      heap = heapU8;
      words = new Int32Array(heapU8.buffer, address, WD.HEADER + WD.EVENTS);
      stats.attached = true;
      for (const ev of pending.splice(0)) push(ev);
      requestAnimationFrame(frame);
    },
    key,
    button,
    motion,
    captureMouse() {
      canvas.requestPointerLock();
      canvas.focus();
    },
  };
}

// The page's side of QEMU's Emscripten audio driver. Words of the block it shares (keep in step with
// audio/emscriptenaudio.c in web/patches/emscripten-sound.patch and with audio-worklet.js):
const WA = { HEAD: 6, TAIL: 7, LISTEN: 8, ACTIVE: 9, DROPPED: 10, UNDERRUNS: 11, HEADER: 16 };

function soundClient(button) {
  let words = null;
  let address = 0;
  let context = null;
  let node = null; // the worklet, once there is something to play
  let wanted = false;
  const info = (state.sound = { attached: false, on: false, context: "none", error: null });

  // LISTEN is set only while the browser runs the worklet: QEMU fills the ring only then.
  function update() {
    const on = wanted && Boolean(node) && context.state === "running";
    if (words && on !== info.on) {
      if (on) node.port.postMessage({ restart: true });
      Atomics.store(words, WA.LISTEN, on ? 1 : 0);
    }
    info.on = on;
    info.context = context ? context.state : "none";
    button.setAttribute("aria-pressed", String(wanted));
    // "starting" for as long as the browser doesn't run the context (no sound card, or not yet)
    const waiting = wanted && info.context !== "running";
    button.textContent = info.error ? "Sound: not available" : `Sound: ${waiting ? "starting" : wanted ? "on" : "off"}`;
    button.disabled = Boolean(info.error);
  }

  async function connect() {
    if (node || !context || !words) return;
    node = new AudioWorkletNode(context, "wsh-sound", {
      numberOfInputs: 0,
      outputChannelCount: [2],
      processorOptions: { memory: words.buffer, address },
    });
    node.onprocessorerror = () => fail(new Error("the sound worklet stopped"));
    node.connect(context.destination);
  }

  function fail(error) {
    console.warn("sound:", error);
    info.error = String(error.message || error);
    wanted = false;
    update();
  }

  async function toggle() {
    wanted = !wanted;
    update();
    try {
      if (!context) {
        context = new AudioContext({ latencyHint: "playback" });
        context.onstatechange = update;
        await context.audioWorklet.addModule("audio-worklet.js");
        connect();
      }
      // The last click counts, also when the one before is still being carried out.
      if (wanted) await context.resume();
      else await context.suspend();
    } catch (error) {
      fail(error);
      return;
    }
    update();
  }

  button.hidden = false;
  button.addEventListener("click", toggle);
  update();
  return {
    // Called by QEMU (audio/emscriptenaudio.c) on this thread: the module's heap and the block's address.
    attach(heapU8, at) {
      words = new Int32Array(heapU8.buffer, at, WA.HEADER);
      address = at;
      info.attached = true;
      if (context) connect();
      update();
    },
    // For tests: the ring's counters, a listener that never reads, and what the worklet puts out, piece
    // by piece.
    pretend(listening) {
      Atomics.store(words, WA.LISTEN, listening ? 1 : 0);
    },
    counters() {
      if (!words) return null;
      const at = (i) => Atomics.load(words, i) >>> 0;
      return { written: at(WA.HEAD), read: at(WA.TAIL), listen: at(WA.LISTEN), active: at(WA.ACTIVE),
        dropped: at(WA.DROPPED), underruns: at(WA.UNDERRUNS) };
    },
    tap(receive) {
      node.port.onmessage = receive ? (e) => receive(e.data) : null;
      node.port.postMessage({ tap: Boolean(receive) });
      return context.sampleRate;
    },
  };
}

// Calls done() once QEMU has opened the snapshot and closed it again: the incoming migration is
// then loaded and the machine runs (QEMU starts it by itself without -S). The file system runs on
// this thread, so its open streams can be looked at directly.
function watchIncoming(FS, done) {
  let opened = false;
  const timer = setInterval(() => {
    const open = FS.streams.some((s) => s && s.path === "/snap/state");
    if (open) opened = true;
    else if (opened) {
      clearInterval(timer);
      setTimeout(done, 100);
    }
  }, 50);
}

// A display mode's display: the machine's, with the mode's own device in its place (keep in step with
// display_mode() in web/scripts/make-snapshot.py).
function displayOf(machine, entry) {
  const display = machine.display;
  return entry && entry.device ? { ...display, ...display.devices[entry.device] } : display;
}

// What a display mode does: "fb" (wisp's shells), "doom" (fbDOOM) or "wshdemo" (the 3dfx demo through
// the software renderer), by its "kind" or its key.
function kindOf(mode, entry) {
  return (entry && entry.kind) || mode;
}

// The machine picker (links in index.html, one per key of machines.json) and the line about the
// machine that runs.
function showMachine(arch, machine, mode) {
  for (const link of document.querySelectorAll("#arches a")) {
    if (link.dataset.arch === arch) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  const el = document.getElementById("machine");
  const display = machine.display;
  const shown = mode !== "serial" ? displayOf(machine, display.modes[mode]) : null;
  if (el) {
    el.textContent = `${machine.name} (${machine.detail})` +
      (shown ? `, ${shown.name}, ${shown.keyboard}` : "");
  }
  if (arch !== "sparc32" || mode !== "serial") {
    document.title = `Browser SPARC: ${machine.name}${mode !== "serial" ? ` (${display.modes[mode].name})` : ""}`;
  }
  // The mode picker: the serial shell, then the machine's display modes.
  const nav = document.getElementById("modes");
  if (!nav) return;
  const modes = { serial: "Serial shell" };
  for (const [key, entry] of Object.entries(display ? display.modes : {})) modes[key] = entry.name;
  nav.replaceChildren();
  for (const [key, name] of Object.entries(modes)) {
    const q = new URLSearchParams();
    if (arch !== "sparc32") q.set("arch", arch);
    if (key !== "serial") q.set("mode", key);
    const link = document.createElement("a");
    link.href = location.pathname + (q.toString() ? `?${q}` : "");
    link.dataset.mode = key;
    link.textContent = name;
    if (key === mode) link.setAttribute("aria-current", "page");
    nav.append(link);
  }
  nav.hidden = !display;
}

async function main() {
  if (!(await ensureIsolated())) {
    setStatus(
      "This browser can't isolate the page (no service worker, or it was refused), so QEMU's " +
        "threads can't start. Try a current Firefox, Chrome or Safari, outside private mode.",
    );
    return;
  }
  mark("isolated");
  restartEl.addEventListener("click", () => location.reload());

  const term = makeTerminal();
  const serial = serialDevice(term);
  term.onData((data) => serial.type(data));

  // The machine: its QEMU, options, firmware and kernel (machines.json, which the build's snapshot
  // scripts read too), and the mode: the serial shell, or one of its display's modes.
  const machines = await (await fetch("machines.json")).json();
  const arch = Object.hasOwn(machines, params.get("arch")) ? params.get("arch") : "sparc32";
  const machine = machines[arch];
  const mode =
    machine.display && Object.hasOwn(machine.display.modes, params.get("mode")) ? params.get("mode") : "serial";
  const entry = mode === "serial" ? null : machine.display.modes[mode];
  const display = entry ? displayOf(machine, entry) : null;
  const kind = entry ? kindOf(mode, entry) : "serial";
  // Doom and wshdemo: a program on the screen, no shell reading the console
  const program = kind === "doom" || kind === "wshdemo";
  state.arch = arch;
  state.mode = mode;
  READY = entry ? entry.ready : [`wisp:${arch}>`];
  showMachine(arch, machine, mode);
  // A display mode's snapshots are taken with the display's memory size; ?mem= is the serial shell's.
  const memoryMb = entry
    ? display.memory
    : Math.min(machine.maxMemory, Math.max(16, parseInt(params.get("mem"), 10) || machine.memory));
  const kernelName = entry ? display.kernel : machine.kernel;
  const kernelPath = `/wisp/${kernelName}`;
  // page file name to path in QEMU's file system; a display has a ROM of its own
  const firmwarePaths = { ...machine.files, ...(entry ? display.files : {}) };
  const firmware = Object.keys(firmwarePaths);
  // keep in step with machine_args() in web/scripts/make-snapshot.py
  const disk = entry && entry.disk !== false && display.disk ? display.disk : null;

  let screen = null;
  let sound = null;
  if (entry) {
    document.body.classList.add("with-display");
    document.getElementById("screen-wrap").hidden = false;
    const canvas = document.getElementById("screen");
    screen = displayClient(canvas);
    // the size QEMU will report, so that the page doesn't move when the machine starts
    screen.resize(display.width, display.height);
    document.getElementById("capture").addEventListener("click", () => screen.captureMouse());
    canvas.focus();
    // Pages carries this page as soon as it changes, the files next to it only when they are published
    // again (browser-sparc.yml): files from before the audio driver, and the interpreter's build, which
    // is too slow to mix sound, run the machine without the card and its program silent, as their
    // snapshots were taken. web/Dockerfile writes the line; load_machines() in make-snapshot.py does the same.
    if (display.sound) {
      const versions = await fetch("versions.txt").then((r) => (r.ok ? r.text() : "")).catch(() => "");
      if (/^audiodev: emscripten$/m.test(versions)) {
        sound = state.soundClient = soundClient(document.getElementById("sound"));
        document.getElementById("machine").append(`, ${display.sound.name}`);
      } else {
        entry.append = entry.append.replace("-sound.rsp", ".rsp").replace(" -slowsnd", "");
      }
    }
  } else {
    term.focus();
  }

  setStatus(
    `Downloading QEMU, ${firmware.length ? "the firmware, " : ""}the wisp kernel` +
      `${disk ? " and the games disk" : ""}...`,
  );
  // The snapshot: the machine saved at wisp's first prompt (in Doom mode at fbDOOM's title screen, in
  // wshdemo mode in its first part)
  // by a native QEMU built from the same tree (web/scripts/make-snapshot.py), with the console
  // transcript up to there. Optional: without it (or with ?cold) the page boots from the firmware.
  const snapName = `${(entry || machine).snapshot}-${memoryMb}m`;
  const optional = (url) =>
    fetch(url)
      .then((r) => (r.ok ? r.arrayBuffer().then((b) => new Uint8Array(b)) : null))
      .catch(() => null);
  const [factory, kernel, diskBytes, snapState, snapLog, ...firmwareBytes] = await Promise.all([
    import(`./${machine.qemu}.js`).then((m) => m.default),
    fetchBytes(kernelName, "wisp kernel"),
    disk ? fetchBytes(disk.file, "games disk") : null,
    params.has("cold") ? null : optional(`${snapName}.state`),
    params.has("cold") ? null : optional(`${snapName}.log`),
    ...firmware.map((name) => fetchBytes(name, name)),
  ]);
  const resume = Boolean(snapState && snapLog);
  state.resume = resume;
  const modeEl = document.getElementById("mode");
  const withArch = (query) => {
    const q = new URLSearchParams(query);
    if (arch !== "sparc32") q.set("arch", arch);
    if (mode !== "serial") q.set("mode", mode);
    const text = q.toString();
    return location.pathname + (text ? `?${text}` : "");
  };
  if (resume) {
    modeEl.href = withArch("cold");
  } else {
    modeEl.href = withArch("");
    modeEl.textContent = "Start from the snapshot";
    modeEl.hidden = !snapState && !params.has("cold");
  }
  mark("loaded");

  // Keep in step with machine_args() in web/scripts/make-snapshot.py: a snapshot only loads into
  // the machine it was taken on. (Its display modes run there with -display none and
  // -audiodev none: the display and audio backends have no migration state.)
  const args = entry
    ? [
        ...machine.args,
        ...display.args,
        ...(sound ? ["-audiodev", "emscripten,id=snd0", ...display.sound.args] : []),
        "-m", String(memoryMb),
        "-nodefaults",
        "-display", "emscripten",
        "-monitor", "none",
        "-chardev", `pipe,id=console,path=${DEVICE}`,
        "-serial", "chardev:console",
        ...(disk ? ["-drive", `file=/disk/${disk.file},format=raw,${disk.drive}`] : []),
        "-kernel", kernelPath,
        "-append", entry.append,
      ]
    : [
        ...machine.args,
        "-m", String(memoryMb),
        "-nodefaults",
        "-display", "none",
        "-monitor", "none",
        "-chardev", `pipe,id=console,path=${DEVICE}`,
        "-serial", "chardev:console",
        "-kernel", kernelPath,
        "-append", machine.append,
      ];
  if (resume) {
    args.push("-incoming", "file:/snap/state");
    term.write(snapLog);
    const at = { doom: "Doom's title screen", wshdemo: "wshdemo's cube" }[kind] || "wisp's prompt";
    setStatus(`Resuming the machine from a snapshot taken at ${at}...`);
  } else {
    setStatus(`Booting: ${firmware.length ? "the firmware, then " : ""}Linux (this can take minutes)...`);
  }
  state.args = args;
  mark("qemuStart");

  const stopped = (code) => {
    if (state.phase === "stopped") return;
    state.exitCode = code;
    state.phase = "stopped";
    mark("exit");
    setStatus(`The machine is off (QEMU exited with ${code}). Restart boots it again.`);
    term.write("\r\n\x1b[2m[QEMU exited]\x1b[0m\r\n");
  };

  await factory({
    arguments: args,
    // ui/emscripten.c calls wshDisplay.attach() on this thread (display modes only)
    wshDisplay: screen,
    // audio/emscriptenaudio.c calls wshAudio.attach() on it when the sound card opens its voice
    wshAudio: sound,
    print: (text) => console.log("qemu:", text),
    printErr: (text) => {
      console.warn("qemu:", text);
      // QEMU's exit() on power-off: Emscripten keeps the runtime alive for the pending
      // asynchronous work of its threads, so onExit isn't called; it says so on stderr.
      const m = /program exited \(with status: (-?\d+)\)/.exec(text);
      if (m) stopped(Number(m[1]));
    },
    preRun: [
      (module) => {
        module.FS.mkdir("/fw");
        module.FS.mkdir("/wisp");
        firmware.forEach((name, i) => module.FS.writeFile(firmwarePaths[name], firmwareBytes[i]));
        module.FS.writeFile(kernelPath, kernel);
        if (disk) {
          module.FS.mkdir("/disk");
          module.FS.writeFile(`/disk/${disk.file}`, diskBytes);
        }
        serial.install(module);
        if (resume) {
          module.FS.mkdir("/snap");
          module.FS.writeFile("/snap/state", snapState);
          watchIncoming(module.FS, () => {
            mark("restored");
            // Ask the shell for a fresh prompt: it is waiting in read() at the one in the
            // transcript. The prompt it prints marks the machine as running. In Doom and wshdemo
            // modes no shell reads the console: the program's next fps line does that.
            if (!program) serial.send("\r");
          });
        }
      },
    ],
    onExit: stopped,
  });
  restartEl.disabled = false;
}

main().catch((error) => {
  console.error(error);
  state.phase = "error";
  state.error = String(error);
  setStatus(`Failed: ${error.message || error}`);
  restartEl.disabled = false;
});
