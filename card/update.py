"""Counts new contributions on GitHub and redraws the profile card.

The GitHub Action runs this every hour. It only needs Python, no packages and no personal token:
"Private contributions" is switched on in the profile, so GitHub shares how many there were each day,
without saying where. history.json holds what is counted so far, as dates and totals only.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

LOGIN = "Venom150204"
TIMEZONE = timezone(timedelta(hours=5, minutes=30))  # India
WEEKS = 53  # how many weeks of stitches the card shows
CARDS = ["card", "card-still", "phone", "phone-still"]
GOLD, PINK, IVORY, SHADOW = "#dcb65a", "#ee93ad", "#d9d8d2", "#04122e"

HERE = Path(__file__).parent
ASSETS = HERE.parent / "assets"
API = os.environ.get("GITHUB_GRAPHQL_URL", "https://api.github.com/graphql")
TOKEN = os.environ.get("GITHUB_TOKEN")
QUERY = """query($login: String!, $from: DateTime!, $to: DateTime!) { user(login: $login) { contributionsCollection(from: $from, to: $to) {
  contributionCalendar { weeks { contributionDays { date contributionCount } } } } } }"""


def collect(history, now):
    """Adds the days since the starting point: commits, pull requests, issues and reviews."""
    start = max(history["count_from"], (now - timedelta(days=300)).date().isoformat())  # GitHub answers for a year at most
    variables = {"login": LOGIN, "from": start + "T00:00:00Z", "to": now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    body = json.dumps({"query": QUERY, "variables": variables}).encode()
    request = urllib.request.Request(API, body, {"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json", "User-Agent": "profile-card"})
    try:
        with urllib.request.urlopen(request, timeout=60) as reply:
            answer = json.load(reply)
    except urllib.error.HTTPError as error:
        sys.exit(f"GitHub said {error.code}, nothing was changed")
    if answer.get("errors") or not answer.get("data"):
        sys.exit("GitHub refused the question, nothing was changed")
    for week in answer["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]:
        for day in week["contributionDays"]:
            # Never lower a day that was already counted, for example when a branch is deleted later.
            count = max(day["contributionCount"], history["github"].get(day["date"], 0))
            if day["date"] >= start and count:
                history["github"][day["date"]] = count
    history["github"] = dict(sorted(history["github"].items()))


def write(font, text, x, y):
    """Text as outlines. Returns the shapes and where the text ends."""
    shapes = ""
    for c in text:
        if font[c][1]:
            shapes += f'<path transform="translate({x:.2f} {y})" d="{font[c][1]}"/>'
        x += font[c][0]
    return shapes, x


def diamonds(points, size):
    whole = "".join(f"M{x:.2f} {y - size:.2f}l{size} {size}l-{size} {size}l-{size}-{size}z" for x, y in points)
    lit = "".join(f"M{x:.2f} {y - size:.2f}l-{size} {size}h{size}z" for x, y in points)
    return whole, lit


def stitches(points, size, color):
    whole, lit = diamonds(points, size)
    return f'<path d="{whole}" transform="translate(-.8 1.2)" fill="{SHADOW}" opacity=".6"/><path d="{whole}" fill="{color}"/><path d="{lit}" fill="#fff" opacity=".28"/>'


def draw(history, glyphs, today):
    github, bitbucket = [sum(history[host].values()) + history["merged_pull_requests_before"][host] for host in ("github", "bitbucket")]
    first = today - timedelta(days=(today.weekday() + 1) % 7 + (WEEKS - 1) * 7)  # a Sunday
    ASSETS.mkdir(exist_ok=True)
    for name in CARDS:
        svg = (HERE / f"{name}.svg").read_text(encoding="utf-8")
        at = json.loads(re.search(r"data-live='([^']+)'", svg)[1])
        title, _ = write(glyphs["imbue"], f"{github + bitbucket:,} contributions", at["x"], at["title"])
        gold, pink, empty = [], [], ""
        for i in range(WEEKS * 7):  # up to the end of this week, so an ordinary day changes nothing
            day = (first + timedelta(days=i)).isoformat()
            x, y = at["x"] + at["stitch"] + i // 7 * at["pitch"], at["days"] + at["stitch"] + i % 7 * at["pitch"]
            g, b = history["github"].get(day, 0), history["bitbucket"].get(day, 0)
            if g or b:
                (pink if b > g else gold).append((x, y))
            else:
                empty += f"M{x:.2f} {y:.2f}h0"
        row, end = write(glyphs["hanken"], f"{github:,} GitHub", at["x"] + 18, at["row"])
        second, _ = write(glyphs["hanken"], f"{bitbucket:,} Bitbucket", end + 27, at["row"])
        live = (
            f'<clipPath id="n">{title}</clipPath><g fill="none" stroke="{IVORY}" stroke-width="1.5" stroke-linecap="round" opacity=".26"><path d="{empty}"/></g>'
            + stitches(gold, at["stitch"], GOLD) + stitches(pink, at["stitch"], PINK)
            + stitches([(at["x"] + 6, at["row"] - 6)], 5, GOLD) + stitches([(end + 15, at["row"] - 6)], 5, PINK)
            + f'<g fill="{IVORY}">{row}{second}</g>'
        )
        svg = svg.replace('<image id="w"', f'<g fill="{SHADOW}" stroke="{SHADOW}" stroke-width="1.6" opacity=".62" transform="translate(-1.2 1.8)">{title}</g><image id="w"')
        svg = svg.replace("<!--LIVE-->", live).replace("<!--SHINE-->", f'<g fill="#fff3cd" opacity=".8">{title}</g>')
        (ASSETS / f"{name}.svg").write_text(re.sub(r" data-live='[^']+'", "", svg), encoding="utf-8", newline="\n")
    print(f"{github + bitbucket} contributions ({github} GitHub, {bitbucket} Bitbucket)")


now = datetime.now(TIMEZONE)
history = json.loads((HERE / "history.json").read_text(encoding="utf-8"))
if TOKEN:
    collect(history, now)
    (HERE / "history.json").write_text(json.dumps(history, indent=1) + "\n", encoding="utf-8", newline="\n")
else:
    print("No token, so only redrawing what is already counted")
draw(history, json.loads((HERE / "glyphs.json").read_text(encoding="utf-8")), now.date())
