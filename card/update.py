"""Counts new commits and merged pull requests on GitHub and redraws the profile card.

The GitHub Action runs this every hour. It only needs Python, no packages.
history.json holds everything counted so far. Commits are only ever added to it, so a deleted
branch never makes the number go down. It holds dates and totals only, no repository names.
"""
import hashlib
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
TOKEN = os.environ.get("README_TOKEN") or os.environ.get("GITHUB_TOKEN")

# Organisation repositories are left out unless they are asked for by name.
AFFILIATIONS = "[OWNER, COLLABORATOR, ORGANIZATION_MEMBER]"
REPOSITORIES = """repositories(first: 100, affiliations: %s, ownerAffiliations: %s,
  orderBy: {field: PUSHED_AT, direction: DESC}) { nodes { id pushedAt isFork } }""" % (AFFILIATIONS, AFFILIATIONS)
PUBLIC = "query($login: String!) { user(login: $login) { id pullRequests(states: MERGED) { totalCount } %s } }" % REPOSITORIES
PRIVATE = "query { viewer { login %s } }" % REPOSITORIES
BRANCHES = """query($repo: ID!, $me: ID!, $since: GitTimestamp!, $after: String) { node(id: $repo) { ... on Repository {
  refs(refPrefix: "refs/heads/", first: 50, after: $after) { pageInfo { hasNextPage endCursor } nodes { target { ... on Commit {
    history(author: {id: $me}, since: $since, first: 100) { nodes { oid authoredDate parents(first: 1) { totalCount } } } } } } } } } }"""


def ask(query, **variables):
    """One question to GitHub. Logs of a public repository are public, so errors never print the reply."""
    body = json.dumps({"query": query, "variables": variables}).encode()
    request = urllib.request.Request(API, body, {"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json", "User-Agent": "profile-card"})
    try:
        with urllib.request.urlopen(request, timeout=60) as reply:
            answer = json.load(reply)
    except urllib.error.HTTPError as error:
        sys.exit(f"GitHub said {error.code}. If it is 401, README_TOKEN has expired or is wrong.")
    if not answer.get("data"):
        sys.exit("GitHub refused the question: " + ", ".join(e.get("type", "unknown") for e in answer.get("errors", [])))
    return answer["data"]


def collect(history):
    """Adds every commit made since the starting point, from every branch, and the merged pull requests."""
    since = history["count_from"]
    user = ask(PUBLIC, login=LOGIN)["user"]
    lists = [user]
    if os.environ.get("README_TOKEN"):  # without it, only public repositories can be seen
        viewer = ask(PRIVATE)["viewer"]
        if viewer["login"] != LOGIN:
            sys.exit("README_TOKEN belongs to another account")
        lists.append(viewer)
    repos = {r["id"] for l in lists for r in l["repositories"]["nodes"] if r and not r["isFork"] and (r["pushedAt"] or "") >= since}
    new = 0
    for repo in repos:
        after = None
        while True:
            refs = (ask(BRANCHES, repo=repo, me=user["id"], since=since + "T00:00:00Z", after=after)["node"] or {}).get("refs")
            if not refs:
                break
            for ref in refs["nodes"]:
                for commit in ((ref["target"] or {}).get("history") or {}).get("nodes", []):
                    day = datetime.fromisoformat(commit["authoredDate"].replace("Z", "+00:00")).astimezone(TIMEZONE).date().isoformat()
                    key = hashlib.sha256(commit["oid"].encode()).hexdigest()[:12]
                    if day < since or commit["parents"]["totalCount"] > 1 or key in history["seen"]:
                        continue  # already in the starting number, a merge, or counted before
                    history["seen"].append(key)
                    history["github"][day] = history["github"].get(day, 0) + 1
                    new += 1
            if not refs["pageInfo"]["hasNextPage"]:
                break
            after = refs["pageInfo"]["endCursor"]
    history["seen"].sort()
    history["github"] = dict(sorted(history["github"].items()))
    history["github_prs"] = max(history["github_prs"], user["pullRequests"]["totalCount"])
    print(f"{len(repos)} active repositories, {new} new commits")


def write(font, text, x, y, right=False):
    """Text as outlines. Returns the shapes and where the text ends."""
    if right:
        x -= sum(font[c][0] for c in text)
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
    github, bitbucket = sum(history["github"].values()), sum(history["bitbucket"].values())
    prs = history["github_prs"] + history["bitbucket_prs"]
    first = today - timedelta(days=(today.weekday() + 1) % 7 + (WEEKS - 1) * 7)  # a Sunday
    ASSETS.mkdir(exist_ok=True)
    for name in CARDS:
        svg = (HERE / f"{name}.svg").read_text(encoding="utf-8")
        at = json.loads(re.search(r"data-live='([^']+)'", svg)[1])
        title, _ = write(glyphs["imbue"], f"{github + bitbucket:,} commits", at["x"], at["title"])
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
        third, _ = write(glyphs["hanken"], f"{prs:,} PRs", at["right"], at["row"], right=True)
        live = (
            f'<clipPath id="n">{title}</clipPath><g fill="none" stroke="{IVORY}" stroke-width="1.5" stroke-linecap="round" opacity=".26"><path d="{empty}"/></g>'
            + stitches(gold, at["stitch"], GOLD) + stitches(pink, at["stitch"], PINK)
            + stitches([(at["x"] + 6, at["row"] - 6)], 5, GOLD) + stitches([(end + 15, at["row"] - 6)], 5, PINK)
            + f'<g fill="{IVORY}">{row}{second}{third}</g>'
        )
        svg = svg.replace('<image id="w"', f'<g fill="{SHADOW}" stroke="{SHADOW}" stroke-width="1.6" opacity=".62" transform="translate(-1.2 1.8)">{title}</g><image id="w"')
        svg = svg.replace("<!--LIVE-->", live).replace("<!--SHINE-->", f'<g fill="#fff3cd" opacity=".8">{title}</g>')
        (ASSETS / f"{name}.svg").write_text(re.sub(r" data-live='[^']+'", "", svg), encoding="utf-8", newline="\n")
    print(f"{github + bitbucket} commits ({github} GitHub, {bitbucket} Bitbucket), {prs} merged pull requests")


history = json.loads((HERE / "history.json").read_text(encoding="utf-8"))
if TOKEN:
    collect(history)
    (HERE / "history.json").write_text(json.dumps(history, indent=1) + "\n", encoding="utf-8", newline="\n")
else:
    print("No token, so only redrawing what is already counted")
draw(history, json.loads((HERE / "glyphs.json").read_text(encoding="utf-8")), datetime.now(TIMEZONE).date())
