"""
captions.py — post text for the preview, written from data.json with templates.

No AI and no API key: every number comes straight from the data. The wording
rotates by gameweek, and each post leads with the best story that week.
"""

import re

EMOJI = "😈🔒🎯📉🧱🃏⏳👇"
X_LIMIT = 280


def emoji_count(text: str) -> int:
    return sum(text.count(e) for e in EMOJI)


def x_length(text: str) -> int:
    """Length as X counts it: any link is 23 characters and an emoji is 2."""
    text = re.sub(r"\bantifpl\.com\b", "x" * 23, text)
    return len(text) + emoji_count(text)


def names(players: list[dict]) -> str:
    n = [p["name"] for p in players]
    return n[0] if len(n) == 1 else f"{', '.join(n[:-1])} and {n[-1]}"


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def leaders(group: dict) -> tuple[list[dict], int, int]:
    """Who is top, their count, and how many share it (some may not be shown)."""
    count = group["players"][0]["count"]
    top = [p for p in group["players"] if p["count"] == count]
    hidden = group["more_tied"] if group["tied_on"] == count else 0
    return top, count, len(top) + hidden


def top_line(group: dict, label: str, unit: str, teams: int) -> str:
    top, count, level = leaders(group)
    if level == 1:
        just = "just " if count / teams < 0.1 else ""
        return f"{label}: {top[0]['name']}, {just}{count} of {teams} teams"
    if level <= 3:
        return f"{label}: {names(top)}, level on {count}"
    return f"{label}: {level} players level on {plural(count, unit)}"


def swing(d: dict) -> list[dict]:
    """The bigger of the week's rise and fall, as a list because it can tie."""
    options = [g for g in (d["movers"]["fall"], d["movers"]["rise"]) if g]
    return max(options, key=lambda g: abs(g[0]["now"] - g[0]["before"]), default=[])


def swing_line(moved: list[dict]) -> str:
    p = moved[0]
    if len(moved) == 1:
        return f"{p['name']}: {plural(p['before'], 'captain')} last week, {p['now']} this week"
    change = p["now"] - p["before"]
    who = names(moved) if len(moved) <= 3 else f"{len(moved)} players"
    return f"{who}: {'up' if change > 0 else 'down'} {abs(change)} captains each on last week"


def chips_line(d: dict) -> str:
    n = d["chips"]["played_total"]
    return f"{plural(n, 'chip')} played" if n else "Nobody played a chip"


def transfers_line(d: dict) -> str:
    def side(way: str) -> str:
        top, count, level = leaders(d["transfers"][way])
        return f"{names(top) if level <= 2 else f'{level} players'} ({count})"
    return f"In: {side('in')}. Out: {side('out')}"


def lead(d: dict) -> tuple[str, str, str]:
    """(kind, emoji, hook) for the best story of the week."""
    gw, v = d["gw"], d["gw"] % 3
    top, count, level = leaders(d["captains"])
    unused = [r for r in d["chips"]["rows"] if r["penalty"] and r["left"]]
    moved = swing(d)
    if gw == d["chips"]["deadline_gw"] and unused:
        r = max(unused, key=lambda r: r["penalty"] * r["left"])
        who = plural(r["left"], "team")
        return "deadline", "⏳", [
            f"Chip deadline gone, and {who} never played a {r['label']}. That's +{r['penalty']}. Ouch.",
            f"{who} left a {r['label']} in the drawer. Too late now, that's +{r['penalty']}.",
            f"Time's up for chips. {who} never used a {r['label']}, and that costs +{r['penalty']}."][v]
    if moved:
        p = moved[0]
        if len(moved) > 1:
            return "swing", "📉", f"{swing_line(moved)}. Fickle lot."
        a, b, who = plural(p["before"], "captain"), p["now"], p["name"]
        if p["now"] < p["before"]:
            return "swing", "📉", [f"{who}: {a} last week, {b} this week. Cold.",
                                  f"{who} had {a} last week. This week? {b}.",
                                  f"From {a} to {b}. What did {who} do to you lot?"][v]
        return "swing", "🎯", [f"{who}: {a} last week, {b} this week. We're all in.",
                              f"{who} had {a} last week. This week? {b}.",
                              f"From {a} to {b}. {who} is suddenly everyone's favourite."][v]
    if level > 1:
        who = names(top) if level <= 3 else f"{level} players"
        return "tie", "🎯", f"{who} all square on {plural(count, 'captain')} each. Nobody can agree."
    if count / d["teams"] < 0.1:
        return "small", "🎯", (f"Our most popular captain has {plural(count, 'team')} out of {d['teams']}. "
                              "Nobody can agree.")
    return "started", "🧱", top_line(d["most_started"], "Most started", "team", d["teams"]) + ". Bold."




def question(d: dict) -> str:
    return ["Who's got your armband?", "Who did you captain?", "Who are you backing to flop?"][d["gw"] % 3]


def facts(d: dict, kind: str) -> list[str]:
    """Result lines, best first, leaving out whatever the hook already said."""
    cap = "🎯 " if kind not in ("tie", "small") else ""
    out = [cap + top_line(d["captains"], "Top captain", "captain", d["teams"])] if kind != "tie" else []
    if swing(d) and kind != "swing":
        out.append(swing_line(swing(d)))
    if d.get("transfers"):
        out.append(transfers_line(d))
    if kind != "started":
        out.append(top_line(d["most_started"], "Most started", "team", d["teams"]))
    return out[:3] + ["🃏 " + chips_line(d)]   # four short lines at most


def instagram(d: dict) -> str:
    kind, emoji, hook = lead(d)
    # A rising swing hook uses 🎯 already, so the captain line goes without.
    lines = [l.replace("🎯 ", "") if emoji == "🎯" else l for l in facts(d, kind)]
    return "\n\n".join([
        f"{hook} {emoji}", f"GW{d['gw']} teams are locked, and round here the lowest score wins 😈",
        "\n".join(lines), question(d), "antifpl.com",
        f"#FPL #AntiFPL #GW{d['gw']} #FantasyPremierLeague #FantasyFootball #PremierLeague"])


def reel(d: dict) -> str:
    return "\n\n".join([
        f"GW{d['gw']} teams are locked 🔒 Lowest score wins 😈",
        "🎯 " + top_line(d["captains"], "Top captain", "captain", d["teams"]) + "\n"
        + top_line(d["most_started"], "Most started", "team", d["teams"]),
        question(d), f"#FPL #AntiFPL #GW{d['gw']} #FantasyPremierLeague #FantasyFootball"])


def x_post(d: dict) -> str:
    kind, emoji, hook = lead(d)
    lines = [l.replace("🃏 ", "").replace("🎯 ", "" if emoji == "🎯" else "🎯 ") for l in facts(d, kind)]
    tags = f"#FPL #AntiFPL #GW{d['gw']}"
    while True:
        post = "\n\n".join([f"GW{d['gw']} teams are locked 🔒", f"{emoji} {hook}", "\n".join(lines),
                            "Lowest score wins 😈 antifpl.com", tags])
        if x_length(post) <= X_LIMIT or len(lines) == 1:
            return post
        lines.pop()   # least important last


def youtube(d: dict) -> tuple[str, str]:
    title = [f"GW{d['gw']} captains: who are we backing to flop? #shorts",
             f"The FPL league where the lowest score wins: GW{d['gw']} #shorts",
             f"GW{d['gw']} teams are locked. Lowest score wins #shorts"][d["gw"] % 3]
    return title, (f"GW{d['gw']} teams are locked 🔒 "
                   f"{top_line(d['captains'], 'Top captain', 'captain', d['teams'])} 🎯\n"
                   f"Lowest score wins 😈 antifpl.com #FPL #AntiFPL #GW{d['gw']}")


def stories(d: dict) -> list[tuple[str, str]]:
    """(line, sticker idea) per page, in page order."""
    options = " / ".join(p["name"] for p in d["captains"]["players"][:4])
    out = [("🎯 " + top_line(d["captains"], "Top captain", "captain", d["teams"]),
            f"Poll: who flops hardest? {options}"),
           ("🧱 " + top_line(d["most_started"], "Most started", "team", d["teams"]),
            "Emoji slider: how bad will this go?")]
    if d.get("transfers"):
        out.append((f"😈 {transfers_line(d)}", "Question box: who did you bring in?"))
    return out + [(f"🃏 {chips_line(d)}", "Link sticker: antifpl.com")]


def check(name: str, text: str, tags: tuple[int, int]) -> None:
    """Every post must follow the house rules, or the run stops."""
    n = emoji_count(text)
    if not 3 <= n <= 4:
        raise ValueError(f"{name}: {n} emojis, should be 3 or 4")
    hashtags = [t for t in re.findall(r"#\w+", text) if t != "#shorts"]
    if not tags[0] <= len(hashtags) <= tags[1] or not {"#FPL", "#AntiFPL"} <= set(hashtags):
        raise ValueError(f"{name}: wrong hashtags {hashtags}")
    if "lowest score wins" not in text.lower():
        raise ValueError(f"{name}: doesn't say the lowest score wins")


def build(d: dict) -> dict:
    title, description = youtube(d)
    out = {"instagram": instagram(d), "reel": reel(d), "x": x_post(d),
           "youtube_title": title, "youtube_description": description, "stories": stories(d)}
    check("Instagram post", out["instagram"], (5, 8))
    check("Instagram Reel", out["reel"], (5, 5))
    check("X post", out["x"], (2, 3))
    check("YouTube Short", f"{title}\n{description}", (3, 3))
    if x_length(out["x"]) > X_LIMIT:
        raise ValueError(f"X post: {x_length(out['x'])} characters")
    if len(title) >= 70 or not title.endswith("#shorts"):
        raise ValueError("YouTube title must be under 70 characters and end #shorts")
    return out


def as_text(d: dict) -> str:
    c = build(d)
    story = "\n\n".join(f"{i}. {line}\n   Sticker: {idea}" for i, (line, idea) in enumerate(c["stories"], 1))
    parts = [("INSTAGRAM POST", c["instagram"]), ("INSTAGRAM REEL", c["reel"]),
             ("INSTAGRAM STORIES", story), (f"X POST ({x_length(c['x'])}/{X_LIMIT})", c["x"]),
             ("YOUTUBE SHORT", f"Title: {c['youtube_title']}\n\n{c['youtube_description']}")]
    text = "\n\n\n".join(f"===== {name} =====\n\n{body}" for name, body in parts) + "\n"
    return ("MOCK-UP: last week's picks. Do not post.\n\n\n" if d.get("mock") else "") + text
