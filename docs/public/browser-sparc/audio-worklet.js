// Browser SPARC's sound output: an AudioWorkletProcessor that plays the ring QEMU's Emscripten audio
// driver fills in the module's shared memory (audio/emscriptenaudio.c in
// web/patches/emscripten-sound.patch). It runs on the browser's audio thread and only loads and stores
// a few shared words: it never waits for QEMU, and QEMU never waits for it.
//
// - Rate: the ring is at QEMU's rate (44100 Hz), the output at the AudioContext's. A cubic (Catmull-Rom)
//   interpolation converts between them.
// - Clocks: QEMU's virtual clock paces the ring, the sound card's this side, and they drift apart. The
//   conversion ratio follows the ring's fill level, by at most half a per cent (9 cents).
// - Gaps: playing starts once `target` seconds are in the ring (or what there is has waited that long: a
//   short sound). When the ring runs dry the output goes silent and starts again the same way; if the
//   guest was still playing, that counts as an underrun and the target grows, up to MAX_TARGET.
// - After a stall QEMU makes up for the time and writes a burst: more than MAX_EXTRA seconds above the
//   target is skipped, so that the sound doesn't stay behind the picture.

// The shared block's words (keep in step with audio/emscriptenaudio.c)
const WA = {
  MAGIC: 0, VERSION: 1, RATE: 2, FRAMES: 3, DATA_LO: 4, DATA_HI: 5, HEAD: 6, TAIL: 7, LISTEN: 8,
  ACTIVE: 9, DROPPED: 10, UNDERRUNS: 11, HEADER: 16,
};
const FIRST_TARGET = 0.12;
const MAX_TARGET = 0.4;
const MAX_EXTRA = 0.5;
const MAX_BEND = 0.005;
const FADE = 0.002; // seconds, at a start and before a stop
const TAP_FRAMES = 4096;

class WshSound extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const { memory, address } = options.processorOptions;
    this.words = new Int32Array(memory, address, WA.HEADER);
    const data = (this.words[WA.DATA_LO] >>> 0) + (this.words[WA.DATA_HI] >>> 0) * 2 ** 32;
    this.size = this.words[WA.FRAMES];
    this.rate = this.words[WA.RATE];
    this.ring = new Int16Array(memory, data, this.size * 2);
    this.target = FIRST_TARGET;
    this.tap = null;
    this.restart();
    this.port.onmessage = (e) => {
      if (e.data.restart) this.restart();
      if (e.data.tap !== undefined) {
        this.tap = e.data.tap ? { left: new Float32Array(TAP_FRAMES), right: new Float32Array(TAP_FRAMES), n: 0 } : null;
      }
    };
  }

  // Forget what is in the ring: the sound was off, and what is left there is old.
  restart() {
    this.tail = Atomics.load(this.words, WA.HEAD) >>> 0;
    Atomics.store(this.words, WA.TAIL, this.tail | 0);
    this.fraction = 0;
    this.playing = false;
    this.waited = 0;
    this.level = 0; // the ring's fill in seconds, smoothed
    this.gain = 0;
  }

  // The output for one block; the frames read from the ring move `tail`.
  render(left, right) {
    const { words, ring, rate } = this;
    const mask = this.size - 1;
    const n = left.length;
    const head = Atomics.load(words, WA.HEAD) >>> 0;
    let have = (head - this.tail) >>> 0;
    if (!this.playing) {
      if (!have) {
        this.waited = 0;
        return;
      }
      this.waited += n / sampleRate;
      if (have / rate < this.target && this.waited < this.target) return;
      this.playing = true;
      this.level = have / rate;
      this.gain = 0;
    }
    if (have / rate > this.target + MAX_EXTRA) {
      const skip = have - Math.round(this.target * rate);
      this.tail = (this.tail + skip) >>> 0;
      have -= skip;
      this.level = this.target;
      this.gain = 0;
    }
    // about a second to follow the level: QEMU writes in bursts, a block here is 3 ms
    this.level += (have / rate - this.level) * (n / sampleRate);
    const bend = Math.max(-1, Math.min(1, (this.level - this.target) / this.target)) * MAX_BEND;
    const step = (rate / sampleRate) * (1 + bend);
    const fade = 1 / (FADE * sampleRate);
    const fadeFrames = FADE * rate;
    let at = this.fraction; // position after tail, in ring frames
    let i = 0;
    for (; i < n; i++) {
      const whole = Math.floor(at);
      // The interpolation takes frames whole to whole + 3 and gives a point between the second and third
      if (whole + 3 >= have) break;
      const t = at - whole;
      const f = this.tail + whole;
      const a = (f & mask) * 2;
      const b = ((f + 1) & mask) * 2;
      const c = ((f + 2) & mask) * 2;
      const d = ((f + 3) & mask) * 2;
      this.gain = Math.min(1, this.gain + fade);
      const g = Math.min(this.gain, (have - 3 - at) / fadeFrames) / 32768;
      left[i] = cubic(ring[a], ring[b], ring[c], ring[d], t) * g;
      right[i] = cubic(ring[a + 1], ring[b + 1], ring[c + 1], ring[d + 1], t) * g;
      at += step;
    }
    const used = Math.min(Math.floor(at), have);
    this.fraction = at - Math.floor(at);
    this.tail = (this.tail + used) >>> 0;
    if (i < n) {
      // Dry. The last three frames, silence or all but, go with it.
      this.tail = head;
      this.fraction = 0;
      this.playing = false;
      this.waited = 0;
      if (Atomics.load(words, WA.ACTIVE)) {
        Atomics.add(words, WA.UNDERRUNS, 1);
        this.target = Math.min(MAX_TARGET, this.target * 1.5);
      }
    }
    Atomics.store(words, WA.TAIL, this.tail | 0);
  }

  process(_inputs, outputs) {
    const [left, right] = outputs[0];
    this.render(left, right);
    if (this.tap) this.copy(left, right);
    return true;
  }

  // For tests: what goes out, in order, with the context's frame number of each piece's first frame.
  copy(left, right) {
    const tap = this.tap;
    if (tap.n === 0) tap.frame = currentFrame;
    tap.left.set(left, tap.n);
    tap.right.set(right, tap.n);
    tap.n += left.length;
    if (tap.n + left.length > TAP_FRAMES) {
      this.port.postMessage({ frame: tap.frame, left: tap.left.slice(0, tap.n), right: tap.right.slice(0, tap.n) });
      tap.n = 0;
    }
  }
}

function cubic(a, b, c, d, t) {
  return b + 0.5 * t * (c - a + t * (2 * a - 5 * b + 4 * c - d + t * (3 * (b - c) + d - a)));
}

registerProcessor("wsh-sound", WshSound);
