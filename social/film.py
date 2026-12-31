"""
film.py — the Instagram Reel and YouTube Short, from the same pages as the images.

Each scene is filmed to its own file, named by its contents, so changing one page
only re-films that page. Everything is timed to the beat of the soundtrack.
"""

import hashlib
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

import pages
import sound

FPS = 30
BEAT = 14 / FPS              # 0.467s; four beats to a bar
INTRO, PAGE, OUTRO = 56, 168, 98   # frames: 1, 3 and 1.75 bars
LAND = 0.65                  # seconds for a part to land and finish counting
FORMAT = "instagram-story"
SIZE = (1080, pages.FORMATS[FORMAT]["h"])
ENDINGS = {"instagram-reel": "Who's your captain? Comment below",
           "youtube-short": "Subscribe for every gameweek"}

CARD_CSS = """<style>
.c{position:absolute;left:0;width:1080px;text-align:center;white-space:nowrap}
.c h2{font-size:150px;line-height:150px;font-weight:850;letter-spacing:-5px}
.c .pill{display:inline-block;border-radius:62px}
</style>"""

# Puts the page exactly as it should look t seconds into the scene.
SEEK = """(cues) => {
  const clamp = v => Math.max(0, Math.min(1, v));
  const out = v => 1 - Math.pow(1 - v, 3);
  const back = v => 1 + 2.2 * Math.pow(v - 1, 3) + 1.2 * Math.pow(v - 1, 2);
  const parts = [...document.querySelectorAll('[data-in]')].map(e => ({
    e, start: cues[+e.dataset.in], move: e.dataset.move,
    nums: [...e.querySelectorAll('[data-n]')], bars: [...e.querySelectorAll('[data-w]')].map(b => [b, parseFloat(b.style.width)])}));
  window.seek = t => { for (const p of parts) {
    const v = clamp((t - p.start) / .42), n = out(clamp((t - p.start) / .65));
    p.e.style.visibility = v > 0 ? 'visible' : 'hidden';
    p.e.style.opacity = clamp(v * 2.2);
    const off = 1 - back(v);
    p.e.style.transform = v >= 1 ? 'none' : p.move === 'drop' ? `translateY(${-110 * off}px) scale(${1 + .14 * (1 - out(v))})`
      : p.move === 'slide' ? `translateX(${40 * off}px)` : `translateY(${50 * off}px)`;
    for (const x of p.nums) x.textContent = Math.round(+x.dataset.n * n);
    for (const [b, w] of p.bars) b.style.width = w * n + '%';
  } };
}"""


def cues(name: str, parts: int) -> list[float]:
    """When each part lands: evenly from beat 1 to beat 5, chips slightly later."""
    if name in ("intro", "outro"):
        return [0.0, 0.1, 0.25, 0.4][:parts]
    last = 5.5 if parts == 4 else 5
    return [BEAT * (1 + i * (last - 1) / max(1, parts - 1)) for i in range(parts)]


def part_count(d: dict, name: str) -> int:
    return {"bank-fines": min(4, len(d.get("bank_fines") or [])),
            "chip-fines": len((d.get("chip_fines") or {"rows": []})["rows"]) + bool((d.get("chip_fines") or {}).get("clear")),
            "captains": len(d["captains"]["players"]), "most-started": len(d["most_started"]["players"]),
            "transfers": 3, "chips": 4}[name]


def card(d: dict, parts: list[tuple[int, str]], theme: str, colour: str) -> str:
    mock = '<div class="a mock" style="left:64px;top:240px">MOCK-UP</div>' if d.get("mock") else ""
    body = "".join(f'<div class="c" data-in="{i}" data-move="rise" style="top:{top}px">{inner}</div>'
                   for i, (top, inner) in enumerate(parts))
    return pages.document(theme, SIZE[1], f"{CARD_CSS}<style>body{{background:{colour}}}</style>{body}{mock}")


def intro(d: dict) -> str:
    return card(d, [
        (582, f'<span class="pill" style="background:{pages.RED};padding:0 50px;font-size:80px;line-height:123px;'
              f'font-weight:800">GW{d["gw"]}</span>'),
        (748, "<h2>Teams are<br><em>locked.</em></h2>"),
        (1080, '<div style="font-size:47px;line-height:62px;font-weight:500">Who are we backing to flop?</div>')],
        "dark", pages.INK)


def outro(d: dict, ending: str) -> str:
    return card(d, [
        (570, '<h2 style="font-size:138px;line-height:146px">Lowest score<br>wins.</h2>'),
        (900, '<div style="font-size:74px;line-height:104px;font-weight:750">antifpl.com</div>'),
        (1050, f'<span class="pill" style="background:#fff;color:{pages.INK};padding:0 45px;font-size:44px;'
               f'line-height:98px;font-weight:700">{ending}</span>')], "dark", pages.RED)


def ffmpeg(*args: str, stdin=None) -> subprocess.Popen:
    return subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", *args],
                            stdin=stdin, stderr=subprocess.PIPE)


def finish(proc: subprocess.Popen) -> None:
    err = proc.communicate()[1]
    if proc.returncode:
        raise RuntimeError(f"ffmpeg failed: {err.decode(errors='replace')[-600:]}")


def film_scene(job: tuple[str, str, int, Path]) -> None:
    """Photograph the moving frames, then hold the finished page to the cut."""
    name, html, frames, path = job
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        tab = browser.new_page(viewport={"width": SIZE[0], "height": SIZE[1]})
        tab.set_content(html)
        safe = list(pages.FORMATS[FORMAT]["safe"])
        problems = tab.evaluate(pages.FIT_AND_CHECK, safe)
        if problems:
            raise RuntimeError(f"{name} scene: " + "; ".join(problems))
        parts = tab.evaluate("1 + Math.max(...[...document.querySelectorAll('[data-in]')].map(e => +e.dataset.in))")
        times = cues(name, parts)
        moving = int((times[-1] + LAND) * FPS) + 2
        if frames - moving < 0.8 * FPS:
            raise RuntimeError(f"{name} scene: the last part lands too close to the cut")
        tab.evaluate(SEEK, times)
        tmp = path.with_suffix(".part.mp4")
        enc = ffmpeg("-f", "image2pipe", "-c:v", "mjpeg", "-r", str(FPS), "-i", "-",
                     "-vf", f"tpad=stop_mode=clone:stop={frames},scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                     "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
                     "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                     "-video_track_timescale", "15360", str(tmp), stdin=subprocess.PIPE)
        for i in range(moving):
            tab.evaluate("t => seek(t)", i / FPS)
            enc.stdin.write(tab.screenshot(type="jpeg", quality=95))
        browser.close()
    finish(enc)
    tmp.replace(path)


def make(d: dict, out: Path) -> list[Path]:
    scenes_dir = out / "scenes"
    scenes_dir.mkdir(parents=True, exist_ok=True)
    names = pages.best_four(d)
    scenes = {"intro": (intro(d), INTRO), **{n: (pages.html(d, n, FORMAT), PAGE) for n in names},
              **{f"outro-{k}": (outro(d, text), OUTRO) for k, text in ENDINGS.items()}}
    files, jobs = {}, []
    timing = Path(__file__).read_bytes()
    for key, (html, frames) in scenes.items():
        digest = hashlib.sha1(html.encode() + timing).hexdigest()[:10]
        files[key] = scenes_dir / f"{key}-{digest}.mp4"
        if not files[key].exists():
            jobs.append((key.split("-")[0] if key.startswith("outro") else key, html, frames, files[key]))
    for old in set(scenes_dir.glob("*.mp4")) - set(files.values()):
        old.unlink()

    # One thread per scene, each with its own browser: the work happens in Chromium.
    with ThreadPoolExecutor(max(2, min(4, (os.cpu_count() or 2) // 2))) as pool:
        track = pool.submit(sound.write, out / "scenes" / "sound.wav", names,
                            {n: cues(n, part_count(d, n)) for n in names},
                            BEAT, INTRO / FPS, PAGE / FPS, OUTRO / FPS)
        list(pool.map(film_scene, jobs))
        wav = track.result()

    saved = []
    for key in ENDINGS:
        order = [files["intro"], *(files[n] for n in names), files[f"outro-{key}"]]
        playlist = scenes_dir / f"{key}.txt"
        playlist.write_text("".join(f"file '{p.name}'\n" for p in order), encoding="utf-8")
        path = out / f"gw{d['gw']}-{key}.mp4"
        finish(ffmpeg("-f", "concat", "-i", str(playlist), "-i", str(wav), "-c:v", "copy",
                      "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(path)))
        saved.append(path)
    return saved
