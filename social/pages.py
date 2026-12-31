"""
pages.py — the preview pages in all three sizes, drawn as HTML and photographed
with headless Chromium. Matches the look of "gw18 examples/". Pages read only the
dict saved in data.json, never the database.
"""

import base64
from html import escape
from pathlib import Path

from playwright.sync_api import sync_playwright

from site_data import ROOT

FONT = Path(__file__).parent / "assets" / "InterVariable.woff2"

# Positions measured off the GW18 examples. The taller sizes use the same parts
# drawn 1.25x bigger. x lists: players across, by how many are in that row.
FORMATS = {
    "instagram": dict(h=1080, k=1, dy=0, right=0, mid=540, pitch=(295, 665),
                      front_x={1: [540], 2: [398, 682]}, front=(167, 320, 495),
                      back_x={0: [], 1: [540], 2: [320, 760], 3: [214, 540, 866]}, back=(132, 655, 795),
                      narrow=246, more=838, columns=(313, 958), rows=(313, 958), row_k=1, safe=(30, 1060)),
    "instagram-story": dict(h=1920, k=1.25, dy=176, right=56, mid=512, pitch=(606, 1314),
                      front_x={1: [512], 2: [334, 690]}, front=(244, 700, 951),
                      back_x={0: [], 1: [512], 2: [294, 730], 3: [192, 512, 832]}, back=(168, 1203, 1377),
                      narrow=240, more=1215, columns=(571, 1420), rows=(571, 1331), row_k=1.1, safe=(233, 1590)),
    "x": dict(h=1350, k=1.25, dy=0, right=0, mid=540, pitch=(365, 920),
                      front_x={1: [540], 2: [362, 718]}, front=(208, 430, 646),
                      back_x={0: [], 1: [540], 2: [310, 770], 3: [200, 540, 880]}, back=(165, 878, 1049),
                      narrow=246, more=895, columns=(388, 1285), rows=(388, 1285), row_k=1.25, safe=(30, 1330)),
}

RED, WHITE, INK = "#d62828", "#ffffff", "#111111"
# club: (body, stripe or None, sleeves). Colours only: no badges, no sponsors.
KITS = {
    "ARS": ("#e02531", None, WHITE),        "AVL": ("#7a1f3d", None, "#8ec5eb"),
    "BOU": ("#d3202f", INK, INK),           "BRE": (WHITE, "#e02531", "#e02531"),
    "BHA": (WHITE, "#1f5fc4", "#1f5fc4"),   "CHE": ("#1c3f9e", None, "#1c3f9e"),
    "COV": ("#7cc0ea", None, "#7cc0ea"),    "CRY": ("#c8202f", "#1b458f", "#1b458f"),
    "EVE": ("#1d4ca8", None, "#1d4ca8"),    "FUL": (WHITE, None, INK),
    "HUL": ("#f5a01d", INK, INK),           "IPS": ("#2350b5", None, WHITE),
    "LEE": (WHITE, None, WHITE),            "LIV": ("#c8102e", None, "#c8102e"),
    "MCI": ("#7cc0ea", None, "#7cc0ea"),    "MUN": ("#d3202f", None, "#d3202f"),
    "NEW": (WHITE, INK, INK),               "NFO": ("#d3202f", None, "#d3202f"),
    "TOT": (WHITE, None, "#16224d"),        "SUN": (WHITE, "#e02531", WHITE),
}
CHIP_STYLE = {"wildcard": ("WC", "#8b5cf6"), "freehit": ("FH", "#e08a00"),
              "bboost": ("BB", "#0fa3c4"), "3xc": ("TC", "#ff4b4b")}
CHIP_NAMES = {"bboost": "Bench Boost", "3xc": "Triple Captain"}

CSS = """
*{box-sizing:border-box;margin:0}
body{width:1080px;overflow:hidden;position:relative;font-family:Inter;
  background:var(--bg);color:var(--fg);-webkit-font-smoothing:antialiased}
.dark{--bg:#111;--fg:#fff;--accent:#ff4b4b;--sub:#b4b4b4;--rule:#353535}
.light{--bg:#fff;--fg:#111;--accent:#d62828;--sub:#5c5c5c;--rule:#dcdcdc}
.a{position:absolute}
.g{position:absolute;transform-origin:0 0}
em{font-style:normal;color:var(--accent)}
.lion{left:51px;top:48px;width:64px}
.word{left:129px;top:59px;font-size:52px;line-height:62px;font-weight:800;letter-spacing:-.9px}
.gw{right:51px;top:50px;height:63px;padding:0 24px;border-radius:32px;background:#d62828;color:#fff;
  font-size:37px;line-height:63px;font-weight:800;letter-spacing:.8px}
h1{left:52px;top:157px;font-size:66px;line-height:80px;font-weight:850;letter-spacing:-2.7px;white-space:nowrap}
h1.big{top:155px;font-size:86px;line-height:100px;letter-spacing:-2.7px}
.sub{left:52px;top:243px;font-size:26px;line-height:32px;font-weight:500;letter-spacing:.45px;color:var(--sub);white-space:nowrap}
.big+.sub{top:261px}
.two h1{top:141px;width:608px;font-size:70px;line-height:70px;white-space:normal}
.two .sub{top:290px}
.foot{left:52px;top:978px;font-size:29px;line-height:36px;font-weight:750;letter-spacing:.05px}
.small{left:52px;top:1016px;font-size:18px;line-height:24px;font-weight:450;color:var(--sub)}
.strip{top:1303px;font-size:24px;line-height:30px;font-weight:750}
.strip.r{right:64px;font-size:20px;font-weight:500;color:var(--sub)}
.mock{padding:6px 18px;border-radius:10px;background:#ffd21f;color:#111;font-size:28px;font-weight:850}
.pitch{left:0;width:1080px}
.shirt{overflow:visible;filter:drop-shadow(0 6px 5px rgba(0,0,0,.3))}
.card{border-radius:13px;overflow:hidden;text-align:center;color:#fff;box-shadow:0 5px 12px rgba(0,0,0,.28)}
.name{background:#fff;color:#111;font-weight:750;letter-spacing:-.3px;white-space:nowrap;padding:0 10px}
.count{position:relative;height:56px;background:#d62828;font-size:23px;font-weight:700;line-height:56px;white-space:nowrap}
.count b{font-size:38px;font-weight:850;letter-spacing:-1px}
.count i{position:absolute;left:10px;top:-2px;font-style:normal;font-size:24px;color:#ffc9c9}
.pct{height:38px;background:#111;font-size:24px;line-height:38px;font-weight:700}
.more{width:156px;padding:12px 6px;border-radius:13px;background:#111;color:#fff;
  text-align:center;font-size:23px;line-height:28px;font-weight:700}
.rule{height:2px;background:var(--rule)}
.badge{left:51px;width:96px;height:96px;border-radius:20px;color:#fff;text-align:center;
  font-size:42px;line-height:96px;font-weight:850;letter-spacing:-2px}
.rn{left:168px;font-size:44px;line-height:52px;font-weight:750;letter-spacing:-.8px;white-space:nowrap}
.rs{left:168px;font-size:22px;line-height:28px;font-weight:500;color:var(--sub);white-space:nowrap}
.bar{left:168px;right:218px;height:13px;border-radius:7px;background:#333;overflow:hidden}
.bar div{height:100%;border-radius:7px}
.num{right:52px;font-size:74px;line-height:80px;font-weight:850;letter-spacing:-3px;text-align:right}
.unit{right:54px;font-size:20px;line-height:26px;font-weight:600;color:var(--sub);text-align:right}
.hero{left:0;right:0;text-align:center;white-space:nowrap;font-weight:850;letter-spacing:-2px}
.way{height:50px;border-radius:12px;color:#fff;font-size:27px;line-height:50px;font-weight:800;text-align:center}
.tn{left:118px;right:0;padding-left:12px;font-size:37px;line-height:44px;font-weight:750;letter-spacing:-.5px;white-space:nowrap}
.tc{left:130px;font-size:23px;line-height:44px;font-weight:650;white-space:nowrap}
.tc b{font-size:38px;font-weight:850;letter-spacing:-1px}
.tc i{font-style:normal;color:var(--sub);font-weight:600}
.tied{left:0;right:0;text-align:center;font-size:21px;line-height:26px;font-weight:600;color:var(--sub)}
"""

# Shrink long names to fit, then report anything clipped or overlapping.
FIT_AND_CHECK = """async ([top, bottom]) => {
  await document.fonts.ready;
  if (![...document.fonts].some(f => f.family === 'Inter' && f.status === 'loaded')) return ['Inter did not load'];
  const box = e => { const r = document.createRange(); r.selectNodeContents(e); return r.getBoundingClientRect(); };
  const room = e => e.getBoundingClientRect().width - 24;   // at least 12px clear on each side
  for (const n of document.querySelectorAll('.fit')) {
    let size = parseFloat(getComputedStyle(n).fontSize);
    while (box(n).width > room(n) && size > 18) n.style.fontSize = --size + 'px';
  }
  const bad = [];
  const texts = [...document.querySelectorAll('.t')];
  for (const e of texts) {
    const b = box(e);
    if ((e.matches('.fit') && b.width > room(e)) || b.left < 30 || b.right > 1050 || b.top < top || b.bottom > bottom)
      bad.push('clipped or outside the safe area: ' + e.textContent);
  }
  const solid = [...document.querySelectorAll('.card,.more,.gw,.mock,h1,.sub,.rn,.rs,.num,.foot,.small,.strip,.way,.tn,.tc,.tied,.hero')];
  solid.forEach((e, i) => solid.slice(i + 1).forEach(f => {
    const text = x => x.matches('.card,.more,.gw,.mock') ? x.getBoundingClientRect() : box(x);
    const p = text(e), q = text(f);
    const w = Math.min(p.right, q.right) - Math.max(p.left, q.left);
    const h = Math.min(p.bottom, q.bottom) - Math.max(p.top, q.top);
    if (w > 1 && h > 12) bad.push(`overlap: "${e.textContent}" and "${f.textContent}"`);
  }));
  return bad;
}"""


def data_uri(path: Path, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def shirt(club: str, cx: float, top: float, width: float, armband: bool = False,
          outline_colour: str = INK) -> str:
    if club not in KITS:
        raise ValueError(f"No shirt colours for {club}: add it to KITS in pages.py")
    body, stripe, sleeve = KITS[club]
    outline = "M213 68 285 47Q343 118 403 47L475 68 487 585H200Z"
    stripes = "".join(f'<rect x="{x}" y="30" width="55" height="560" fill="{stripe}"/>'
                      for x in (262, 373)) if stripe else ""
    band = ('<path d="M534 105 616 180 548 300 478 243Z" fill="#ffd21f"/>'
            '<text transform="translate(545 207) rotate(32)" text-anchor="middle" dy="31" stroke="none" '
            f'fill="{INK}" font-size="88" font-weight="850">C</text>') if armband else ""
    clip = f"c{int(cx)}-{int(top)}"
    return f"""<svg class="a shirt" viewBox="50 40 587 552" style="left:{cx - width / 2}px;top:{top}px;width:{width}px">
      <defs><clipPath id="{clip}"><path d="{outline}"/></clipPath></defs>
      <g stroke="{outline_colour}" stroke-width="15" stroke-linejoin="round">
      <path d="M213 68 57 212 133 303 207 240Z" fill="{sleeve}"/><path d="M475 68 630 210 552 303 480 240Z" fill="{sleeve}"/>
      <g clip-path="url(#{clip})" stroke="none"><path d="{outline}" fill="{body}"/>{stripes}</g>
      <path d="{outline}" fill="none"/>{band}</g></svg>"""


def pitch(f: dict) -> str:
    top, height = f["pitch"]
    bands = "".join(f'<rect y="{i * 83.125}" width="1080" height="83.6" fill="{c}"/>'
                    for i, c in enumerate(["#23975a", "#1f8a4c"] * 4))
    return f"""<svg class="a pitch" viewBox="0 0 1080 665" preserveAspectRatio="none"
      style="top:{top}px;height:{height}px">{bands}
      <g fill="none" stroke="#fff" stroke-opacity=".48" stroke-width="{4 * f['k']}">
      <g vector-effect="non-scaling-stroke">
      <path vector-effect="non-scaling-stroke" d="M109 0 20 665M971 0 1060 665M52 425H1028M330 0 300 113H780L750 0M440 0 428 46H652L640 0M440 113Q540 166 640 113"/>
      <ellipse vector-effect="non-scaling-stroke" cx="540" cy="426" rx="191" ry="70"/></g></g></svg>"""


def scaled(x: float, y: float, k: float, body: str, width: float = 0, cls: str = "") -> str:
    """A group drawn at 1x and enlarged k times, with its top left at (x, y)."""
    return (f'<div class="g {cls}" style="left:{x}px;top:{y}px;width:{width}px;'
            f'transform:scale({k})">{body}</div>')


def pop(body: str, order: int, f: dict, x: float, y: float, move: str = "drop") -> str:
    """Mark a part that lands on its own in the reel. Changes nothing in the images."""
    return (f'<div class="a" data-in="{order}" data-move="{move}" style="left:0;top:0;width:1080px;'
            f'height:{f["h"]}px;transform-origin:{x}px {y}px">{body}</div>')


def player(p: dict, teams: int, unit: str, cx: int, spot: tuple, width: int,
           k: float, armband: bool) -> str:
    shirt_w, top, card_top = spot
    unit = unit if p["count"] != 1 else unit.rstrip("s")
    pct = int(100 * p["count"] / teams + 0.5)
    name_h, size = (54, 34) if width > 250 else (50, 31)
    card = f"""<div class="card" style="width:{width}px">
      <div class="name fit t" style="height:{name_h}px;line-height:{name_h}px;font-size:{size}px">{escape(p['name'])}</div>
      <div class="count t"><i>{p['rank']}</i><b data-n="{p['count']}">{p['count']}</b> {unit}</div>
      <div class="pct">{pct}% of teams</div></div>"""
    return shirt(p["club"], cx, top, shirt_w, armband) + scaled(cx - width * k / 2, card_top, k, card, width)


def pitch_page(f: dict, group: dict, teams: int, unit: str, armband: bool) -> str:
    players = group["players"]
    top_n = 2 if len(players) == 5 else 1
    front, back = players[:top_n], players[top_n:]
    out = pitch(f)
    last = len(players) - 1   # the reel counts down, so last place lands first
    for i, (p, x) in enumerate(zip(front, f["front_x"][len(front)])):
        out += pop(player(p, teams, unit, x, f["front"], 264, f["k"], armband), last - i, f, x, f["front"][2])
    for i, (p, x) in enumerate(zip(back, f["back_x"][len(back)]), top_n):
        out += pop(player(p, teams, unit, x, f["back"], f["narrow"] if len(back) == 3 else 264,
                          f["k"], armband), last - i, f, x, f["back"][2])
    if group["more_tied"]:
        out += pop(scaled(f["mid"] - 78 * f["k"], f["more"], f["k"],
                      f'<div class="more">+{group["more_tied"]} more tied on {group["tied_on"]}</div>', 156),
                   0, f, f["mid"], f["more"])
    return out


def row_page(f: dict, rows: list, height: float) -> str:
    """Ruled rows filling the page. Each row is a function of its middle line."""
    k, (top, bottom) = f["row_k"], f["rows"]
    left, right = 51 * f["k"], 1080 - 51 * f["k"] - f["right"]
    width = (right - left) / k + 102
    step = (bottom - top) / len(rows)
    out = ""
    for i, body in enumerate(rows):
        y = top + i * step
        out += (f'<div class="a rule" style="top:{y}px;left:{left}px;width:{right - left}px"></div>'
                + pop(scaled(left - 51 * k, y + (step - height * k) / 2, k, body, width),
                      i, f, 540, y + step / 2, "slide"))
    if f["h"] == 1080:
        out += f'<div class="a rule" style="top:{bottom}px;left:{left}px;width:{right - left}px"></div>'
    return out


def ordinal(n: int) -> str:
    return f"{n}{'th' if n % 100 in (11, 12, 13) else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def pounds(tenths: int) -> str:
    return f"£{tenths / 10:.1f}m"


def bank(d: dict, f: dict) -> tuple[str, str, str]:
    fines = d["bank_fines"]
    limit = pounds(d["bank_limit"])
    why = f"For leaving over {limit} in the bank" if len(fines) == 1 else f"{len(fines)} teams left over {limit} in the bank"
    title = (f'<h1 class="a big t"><em>+{fines[0]["penalty"]}</em> cash fine</h1>'
             f'<div class="a sub t">{why}</div>')
    if len(fines) == 1:   # the usual case: one team, front and centre
        (top, bottom), k = f["rows"], f["k"]
        left, right = 51 * k, 1080 - 51 * k - f["right"]
        width = (right - left) / k
        hero = f"""<div class="a hero fit t" style="top:0;font-size:76px;line-height:100px">{escape(fines[0]['team'])}</div>
          <div class="a hero t" style="top:100px;font-size:210px;line-height:256px;letter-spacing:-10px;color:var(--accent)">{pounds(fines[0]['bank'])}</div>
          <div class="a hero t" style="top:358px;font-size:34px;line-height:44px;font-weight:600;letter-spacing:0">in the bank. Fined before a ball is kicked.</div>"""
        y = (top + bottom) / 2 - 201 * k
        rule = f'<div class="a rule" style="top:{top}px;left:{left}px;width:{right - left}px"></div>'
        return "dark", title, rule + pop(scaled(left, y, k, hero, width), 0, f, (left + right) / 2, y + 201 * k)
    rows = [f"""<div class="a badge" style="top:31px;background:{RED}">+{r['penalty']}</div>
          <div class="a rn fit t" style="left:156px;right:270px;padding-left:12px;top:34px">{escape(r['team'])}</div>
          <div class="a rs t" style="top:90px">Fined before a ball is kicked</div>
          <div class="a num t" style="top:24px;font-size:64px">{pounds(r['bank'])}</div>
          <div class="a unit" style="top:102px">in the bank</div>""" for r in fines[:4]]
    return "dark", title, row_page(f, rows, 156.5)


def chip_fines(d: dict, f: dict) -> tuple[str, str, str]:
    c = d["chip_fines"]
    n = c["teams"]
    title = (f'<h1 class="a big t"><em>{n}</em> team{"" if n == 1 else "s"} fined</h1>'
             f'<div class="a sub t">{c["points"]:,} points for chips never played by GW{d["gw"]}</div>')
    colours = {0: RED, 1: "#e08a00", 2: "#0fa3c4"}
    rows = []
    for i, r in enumerate(c["rows"]):
        chips = [CHIP_NAMES[x] for x in r["chips"]]
        label = "Neither BB nor TC" if len(chips) == 2 else f"No {chips[0]}"
        top = f'Highest: {escape(r["top_team"])}, {ordinal(r["top_place"])}' if r["top_team"] else ""
        rows.append((f'+{r["penalty"]}', colours[i], label, top, r["teams"]))
    if c["clear"]:
        rows.append(("0", "#1f8a4c", "All clear", "Played both in time", c["clear"]))
    drawn = [f"""<div class="a badge" style="top:31px;background:{colour}">{badge}</div>
          <div class="a rn t" style="top:34px">{label}</div>
          <div class="a rs fit t" style="left:156px;right:190px;padding-left:12px;top:90px">{sub}</div>
          <div class="a num t" style="top:24px" data-n="{num}">{num}</div>
          <div class="a unit" style="top:102px">team{'' if num == 1 else 's'}</div>"""
             for badge, colour, label, sub, num in rows]
    return "light", title, row_page(f, drawn, 156.5)


def captains(d: dict, f: dict) -> tuple[str, str, str]:
    return ("dark", '<h1 class="a t">Who got the <em>armband?</em></h1>'
            f'<div class="a sub t">Top captain picks across our {d["teams"]} teams</div>',
            pitch_page(f, d["captains"], d["teams"], "captains", True))


def most_started(d: dict, f: dict) -> tuple[str, str, str]:
    return ("light", '<h1 class="a t">The most <em>started</em> players</h1>'
            f'<div class="a sub t">Most picked in the starting XI across our {d["teams"]} teams</div>',
            pitch_page(f, d["most_started"], d["teams"], "teams", False))


def chips(d: dict, f: dict) -> tuple[str, str, str]:
    c, teams = d["chips"], d["teams"]
    costly = " and ".join(CHIP_STYLE[r["chip"]][0] for r in c["rows"] if r["penalty"])
    n = c["played_total"]
    title = (f'<h1 class="a big t"><em>{n}</em> chip{"" if n == 1 else "s"} played</h1>'
             f'<div class="a sub t">Unused {costly} cost points after GW{c["deadline_gw"]}</div>')
    rows = []
    for r in c["rows"]:
        code, colour = CHIP_STYLE[r["chip"]]
        cost = f' at +{r["penalty"]} each' if r["penalty"] and r["left"] else ""
        rows.append(f"""<div class="a badge" style="top:31px;background:{colour}">{code}</div>
          <div class="a rn t" style="top:26px">{r['label']}</div>
          <div class="a rs t" style="top:79px">{r['used']} of {teams} used · {r['left']} left{cost}</div>
          <div class="a bar" style="top:117px"><div data-w style="width:{100 * r['used'] / teams:.1f}%;background:{colour}"></div></div>
          <div class="a num t" style="top:28px" data-n="{r['played']}">{r['played']}</div>
          <div class="a unit" style="top:101px">this GW</div>""")
    return "dark", title, row_page(f, rows, 156.5)


def transfers(d: dict, f: dict) -> tuple[str, str, str]:
    title = ('<h1 class="a t">Transfers: <em>in and out</em></h1>'
             f'<div class="a sub t">Most bought and sold across our {d["teams"]} teams</div>')
    k, (top, bottom) = f["row_k"], f["columns"]
    left, right = 51 * f["k"], 1080 - 51 * f["k"] - f["right"]
    gap = 44
    width, height = (right - left - gap) / 2 / k, (bottom - top) / k
    out = f'<div class="a rule" style="top:{top}px;left:{left}px;width:{right - left}px"></div>'
    for i, (way, label, colour) in enumerate((("in", "▲ In", "#1f8a4c"), ("out", "▼ Out", RED))):
        group = d["transfers"][way]
        body = f'<div class="a way" style="left:0;top:26px;width:{width}px;background:{colour}">{label}</div>'
        x0 = left + i * (width * k + gap)
        out += scaled(x0, top, k, body, width)
        step = (height - 76 - 40) / 3
        for j, p in enumerate(group["players"]):
            mid = 76 + (j + .5) * step
            unit = "team" if p["count"] == 1 else "teams"
            row = f"""{shirt(p['club'], 58, mid - 52, 110, outline_colour='#cfcfcf')}
              <div class="a tn fit t" style="top:{mid - 46}px">{escape(p['name'])}</div>
              <div class="a tc t" style="top:{mid - 2}px"><i>{p['rank']}</i>&ensp;<b data-n="{p['count']}">{p['count']}</b> {unit}</div>"""
            out += pop(scaled(x0, top, k, row, width), max(0, 2 - j), f, x0 + width * k / 2, top + mid * k)
        if group["more_tied"]:
            tied = (f'<div class="a tied t" style="top:{height - 42}px">'
                    f'+{group["more_tied"]} more tied on {group["tied_on"]}</div>')
            out += pop(scaled(x0, top, k, tied, width), 0, f, x0 + width * k / 2, top + height * k)
    if f["h"] == 1080:
        out += f'<div class="a rule" style="top:{bottom}px;left:{left}px;width:{right - left}px"></div>'
    return "dark", title, out


PAGES = {"bank-fines": bank, "chip-fines": chip_fines,
         "captains": captains, "most-started": most_started, "transfers": transfers, "chips": chips}


def page_names(d: dict) -> list[str]:
    """The pages with a real story this week, in order."""
    needs = {"bank-fines": "bank_fines", "chip-fines": "chip_fines", "transfers": "transfers"}
    return [n for n in PAGES if n not in needs or d.get(needs[n])]


def best_four(d: dict) -> list[str]:
    """X allows four images, and four pages keeps a reel under half a minute."""
    names = page_names(d)
    drop = ["transfers", "chips", "most-started"] if d.get("chip_fines") else ["transfers", "most-started"]
    for name in drop:
        if len(names) > 4 and name in names:
            names.remove(name)
    return names


def document(theme: str, height: int, body: str) -> str:
    return f"""<!DOCTYPE html><meta charset="utf-8"><style>
      @font-face{{font-family:Inter;src:url({data_uri(FONT, 'font/woff2')});font-weight:100 900}}{CSS}</style>
      <body class="{theme}" style="height:{height}px">{body}</body>"""


def html(d: dict, name: str, fmt: str) -> str:
    f = FORMATS[fmt]
    theme, title, body = PAGES[name](d, f)
    two = "two" if fmt == "instagram-story" and name in ("captains", "most-started") else ""
    head = scaled(0, f["dy"], f["k"], f"""<img class="a lion" src="{data_uri(ROOT / 'logo_lion.svg', 'image/svg+xml')}">
      <div class="a word">anti<em>fpl</em></div><div class="a gw">GW{d['gw']}</div>{title}""",
                  (1080 - f["right"]) / f["k"], two)
    foot = {"instagram": f"""<div class="a foot">Lowest score wins. antifpl.com</div>
              <div class="a small">GW{d['gw']} picks at the deadline. Independent, unofficial fan site.</div>""",
            "x": """<div class="a strip" style="left:64px">Lowest score wins. antifpl.com</div>
              <div class="a strip r">Independent, unofficial fan site.</div>""",
            "instagram-story": ""}[fmt]
    spot = {"instagram": "right:51px;top:982px", "x": "left:460px;top:62px",
            "instagram-story": "left:64px;top:160px"}[fmt]
    mock = f'<div class="a mock" style="{spot}">MOCK-UP</div>' if d.get("mock") else ""
    return document(theme, f["h"], head + body + foot + mock)


def render(d: dict, out: Path, only: str | None = None) -> list[Path]:
    """Draw each page in each size, refusing to save clipped or overlapping text."""
    saved = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for fmt, f in FORMATS.items():
            (out / fmt).mkdir(parents=True, exist_ok=True)
            if not only:   # page numbers can change, so clear our own old pages
                for old in (out / fmt).glob("[0-9]-*.png"):
                    old.unlink()
            tab = browser.new_page(viewport={"width": 1080, "height": f["h"]})
            for i, name in enumerate(best_four(d) if fmt == "x" else page_names(d), 1):
                if only and name != only:
                    continue
                tab.set_content(html(d, name, fmt))
                problems = tab.evaluate(FIT_AND_CHECK, list(f["safe"]))
                if problems:
                    raise RuntimeError(f"{fmt} {name} page: " + "; ".join(problems))
                path = out / fmt / f"{i}-{name}.png"
                tab.screenshot(path=path)
                saved.append(path)
            tab.close()
        browser.close()
    return saved
