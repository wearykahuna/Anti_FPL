"""
sound.py — the reel's stadium noise over quiet guitar, made from scratch so there
is nothing to license. Whistles, cheers, "ohhh" and boos land with the pictures.
No voiceover, dings or music from the charts.
"""

from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, lfilter, resample_poly, sosfilt

SR = 24000   # nothing here goes above 6kHz, so work at half rate
OUT_SR = 48000
# Mouth shapes: (centre Hz, width Hz, level)
CHEER = [(730, 260, 1.0), (1150, 380, .8), (2500, 700, .16)]
OHHH = [(460, 130, 1.0), (820, 200, .4), (2400, 500, .03)]
BOO = [(310, 90, 1.0), (680, 160, .16)]
CHORDS = [(110.0, 164.8, 220.0, 261.6, 329.6), (87.3, 130.8, 174.6, 220.0, 261.6),
          (130.8, 164.8, 196.0, 261.6, 329.6), (98.0, 146.8, 196.0, 246.9, 293.7)]   # Am F C G


def band(x, lo, hi):
    return sosfilt(butter(2, [lo, hi], "band", fs=SR, output="sos"), x)


def envelope(n: int, points: list[tuple[float, float]]):
    t, v = zip(*points)
    return np.interp(np.arange(n) / SR, t, v)


def crowd(rng, seconds: float, mouth: list, low: float, high: float, bend: float,
          points: list, voices: int = 28):
    """Many people making the same sound, each slightly out of tune and time."""
    n = int(seconds * SR)
    t = np.arange(n) / SR
    raw = np.zeros(n)
    for _ in range(voices):
        pitch = rng.uniform(low, high) * (1 + (bend - 1) * np.clip(t / seconds + rng.uniform(-.15, .15), 0, 1))
        wobble = 1 + .02 * np.sin(2 * np.pi * rng.uniform(3, 7) * t + rng.uniform(0, 6))
        phase = np.cumsum(pitch * wobble) / SR + rng.uniform()
        raw += (2 * (phase % 1) - 1) * np.clip((t - rng.uniform(0, .18)) / .12, 0, 1)
    raw = raw / np.sqrt(voices) + rng.normal(0, .55, n)   # breath
    shaped = sum(level * band(raw, c - w / 2, c + w / 2) for c, w, level in mouth)
    shaped *= envelope(n, points)
    return shaped / (np.abs(shaped).max() + 1e-9)


def whistle(rng, seconds: float):
    """A referee's pea whistle: a high note chopped by the rattling pea."""
    n = int(seconds * SR)
    t = np.arange(n) / SR
    pea = np.sin(2 * np.pi * 34 * t + .5 * np.sin(2 * np.pi * 5 * t))
    phase = 2 * np.pi * np.cumsum(2910 + 45 * pea) / SR
    tone = np.sin(phase) + .12 * np.sin(2 * phase) + .1 * band(rng.normal(0, 1, n), 2500, 3500)
    return tone * (.68 + .32 * pea) * envelope(n, [(0, 0), (.015, 1), (seconds - .04, 1), (seconds, 0)])


def pluck(rng, freq: float, seconds: float = 1.6):
    """One guitar string: a burst of noise ringing round a loop."""
    n, loop = int(seconds * SR), int(SR / freq)
    burst = np.zeros(n)
    burst[:loop] = lfilter([.35], [1, -.65], rng.uniform(-1, 1, loop))
    a = np.zeros(loop + 2)
    a[0], a[loop], a[loop + 1] = 1, -.498, -.498
    y = lfilter([1], a, burst) * envelope(n, [(0, 1), (seconds - .1, .6), (seconds, 0)])
    return y / (np.abs(y).max() + 1e-9)


def soundtrack(names: list[str], cues: dict, beat: float, intro: float, page: float, outro: float):
    total = intro + page * len(names) + outro
    mix = np.zeros((int(total * SR) + 1, 2))
    rng = np.random.default_rng(18)

    def add(start: float, x, level: float, pan: float = 0):
        i = int(start * SR)
        x = x[:max(0, len(mix) - i)]
        mix[i:i + len(x), 0] += x * level * (1 - max(0, pan))
        mix[i:i + len(x), 1] += x * level * (1 + min(0, pan))

    def people(start: float, level: float, *args, **kw):
        for pan in (-.7, .7):   # a different crowd on each side
            add(start, crowd(rng, *args, **kw), level, pan)

    # The ground filling up, under everything
    murmur = envelope(len(mix), [(0, .5), (intro, 1), (total - .6, 1), (total, 0)])
    for side in (0, 1):
        hum = band(rng.normal(0, 1, len(mix)), 250, 1400)
        mix[:, side] += .02 * hum / hum.std() * murmur

    # Quiet guitar, one chord a bar
    for i in range(int(total / (beat / 2))):
        at, chord = i * beat / 2, CHORDS[i // 8 % 4]
        if i % 8 in (0, 3):
            for j, f in enumerate(chord):
                add(at + j * .012, pluck(rng, f), .05, .25)
        elif i % 2 == 0:
            add(at, pluck(rng, chord[1 + i // 2 % 4]), .045, -.25)

    add(.12, whistle(rng, .26), .16)
    add(.42, whistle(rng, .7), .2)
    people(.7, .13, 1.5, CHEER, 150, 420, 1.1, [(0, 0), (.5, 1), (1.1, .7), (1.5, 0)])

    for i, name in enumerate(names):
        start = intro + i * page
        lands = [start + c for c in cues[name]]
        if name == "captains":
            top = cues[name][-1]
            people(start + .2, .36, page - .3, CHEER, 150, 440, 1.12,
                   [(0, 0), (.5, .35), (top, .75), (top + .5, 1), (page - 1.5, .75), (page - .3, 0)])
        elif name in ("chips", "chip-fines", "bank-fines"):   # booed
            for at in lands:
                add(at, whistle(rng, .2), .1)
            people(lands[-1] + .25, .34, start + page - lands[-1] - .25, BOO, 95, 210, .94,
                   [(0, 0), (.35, 1), (page - cues[name][-1] - .8, .9), (page - cues[name][-1] - .25, 0)])
        else:
            for at in lands[:-1]:
                people(at, .27, .95, OHHH, 130, 300, .8, [(0, 0), (.15, 1), (.5, .7), (.95, 0)])
            loud = .37 if name == "most-started" else .28
            people(lands[-1], loud, 2.6, CHEER, 150, 460, 1.1,
                   [(0, 0), (.25, 1), (1.4, .85), (2.6, 0)])

    end = intro + page * len(names)
    for at, length in ((.05, .28), (.36, .28), (.67, 1.3)):
        add(end + at, whistle(rng, length), .19)
    people(end + .8, .32, outro - .8, CHEER, 150, 440, 1.05, [(0, 0), (.5, 1), (1.3, .8), (outro - .8, 0)])

    mix = np.tanh(mix * 1.25)                      # soft ceiling, no clipping
    return mix * (.7 / np.abs(mix).max())


def write(path: Path, *args) -> Path:
    full = resample_poly(soundtrack(*args), OUT_SR // SR, 1, axis=0)
    wavfile.write(path, OUT_SR, (full * 32767).astype(np.int16))
    return path
