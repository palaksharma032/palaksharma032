#!/usr/bin/env python3
"""Builds self-hosted profile cards (SVG) straight from the GitHub API.

No third-party servers, no pip installs: this only uses the Python standard
library, so nothing can go down or hit a rate limit except GitHub itself.

Writes into ./assets:
  header.svg         animated name banner
  stats.svg          GitHub numbers + streaks
  constellation.svg  your last year of contributions drawn as a night sky
  languages.svg      top languages across your public repos
  leetcode.svg       LeetCode solved counts (keeps the old file if LeetCode blocks us)
"""
import datetime as dt
import html
import json
import math
import os
import random
import sys
import urllib.request
from pathlib import Path

USER = os.environ.get("GH_USER", "palaksharma032")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
LEETCODE_USER = os.environ.get("LEETCODE_USER", "SNOZGle7Id")
OUT = Path("assets")
OUT.mkdir(exist_ok=True)

# Palette taken from the profile: dark navy body, purple/blue accents,
# peach/coral from the badge row.
BG, PANEL, BORDER = "#0D1117", "#161B22", "#30363D"
TEXT, MUTED = "#C9D1D9", "#8B949E"
PURPLE, BLUE, CYAN = "#A78BFA", "#60A5FA", "#22D3EE"
PEACH, CORAL = "#FFB4A2", "#FF6C61"

esc = html.escape
TODAY = dt.datetime.now(dt.timezone.utc).strftime("%d %b %Y")


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------
def gql(query, variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={
            "Authorization": f"bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "profile-cards",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    if data.get("errors"):
        raise RuntimeError(data["errors"])
    return data["data"]


QUERY = """
query($login:String!){
  user(login:$login){
    followers{ totalCount }
    repositories(ownerAffiliations:OWNER, isFork:false, first:100, privacy:PUBLIC){
      totalCount
      nodes{
        stargazerCount
        languages(first:6, orderBy:{field:SIZE, direction:DESC}){
          edges{ size node{ name color } }
        }
      }
    }
    contributionsCollection{
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      contributionCalendar{
        totalContributions
        weeks{ contributionDays{ date contributionCount } }
      }
    }
  }
}
"""


def fetch_github():
    u = gql(QUERY, {"login": USER})["user"]
    cc = u["contributionsCollection"]
    cal = cc["contributionCalendar"]

    days = []  # (date, count, weekday 0=Sun, week index)
    for wi, week in enumerate(cal["weeks"]):
        for d in week["contributionDays"]:
            date = dt.date.fromisoformat(d["date"])
            days.append((date, d["contributionCount"], date.isoweekday() % 7, wi))

    langs = {}
    stars = 0
    for repo in u["repositories"]["nodes"]:
        stars += repo["stargazerCount"]
        for e in repo["languages"]["edges"]:
            name = e["node"]["name"]
            color = e["node"]["color"] or "#8B949E"
            size, _ = langs.get(name, (0, color))
            langs[name] = (size + e["size"], color)

    counts = [c for _, c, _, _ in days]
    longest = run = 0
    for c in counts:
        run = run + 1 if c > 0 else 0
        longest = max(longest, run)
    i = len(counts) - 1
    if i >= 0 and counts[i] == 0:  # today may not be over yet
        i -= 1
    current = 0
    while i >= 0 and counts[i] > 0:
        current += 1
        i -= 1

    return {
        "total": cal["totalContributions"],
        "commits": cc["totalCommitContributions"],
        "prs": cc["totalPullRequestContributions"],
        "issues": cc["totalIssueContributions"],
        "repos": u["repositories"]["totalCount"],
        "stars": stars,
        "followers": u["followers"]["totalCount"],
        "days": days,
        "weeks": len(cal["weeks"]),
        "langs": langs,
        "current": current,
        "longest": longest,
    }


def fetch_leetcode():
    query = """
    query($u:String!){
      allQuestionsCount{ difficulty count }
      matchedUser(username:$u){ submitStats{ acSubmissionNum{ difficulty count } } }
    }"""
    req = urllib.request.Request(
        "https://leetcode.com/graphql",
        data=json.dumps({"query": query, "variables": {"u": LEETCODE_USER}}).encode(),
        headers={
            "Content-Type": "application/json",
            "Referer": "https://leetcode.com",
            "User-Agent": "Mozilla/5.0 (profile-cards)",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)["data"]
    solved = {x["difficulty"]: x["count"] for x in data["matchedUser"]["submitStats"]["acSubmissionNum"]}
    totals = {x["difficulty"]: x["count"] for x in data["allQuestionsCount"]}
    return solved, totals


# --------------------------------------------------------------------------
# SVG helpers
# --------------------------------------------------------------------------
def svg_open(w, h, css=""):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img">
<defs>
  <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="{BG}"/><stop offset="1" stop-color="#151B2B"/>
  </linearGradient>
  <linearGradient id="accent" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0" stop-color="{PURPLE}"/><stop offset="1" stop-color="{BLUE}"/>
  </linearGradient>
  <linearGradient id="warm" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0" stop-color="{PEACH}"/><stop offset=".5" stop-color="{CORAL}"/><stop offset="1" stop-color="{PURPLE}"/>
  </linearGradient>
</defs>
<style>
  text{{font-family:'Segoe UI',Ubuntu,'Helvetica Neue',Arial,sans-serif}}
  @media (prefers-reduced-motion: reduce){{ *{{animation:none !important}} }}
  {css}
</style>
<rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="14" fill="url(#bg)" stroke="{BORDER}"/>
"""


def write(name, content):
    (OUT / name).write_text(content, encoding="utf-8")
    print("wrote", OUT / name)


# --------------------------------------------------------------------------
# Cards
# --------------------------------------------------------------------------
def header_svg():
    w, h = 820, 250
    roles = ["B.Tech CSE Student", "Learning Full-Stack Development", "Exploring AI & Machine Learning"]
    role_text = "".join(
        f'<text class="role" style="animation-delay:{i * 4}s" x="410" y="178" text-anchor="middle" '
        f'font-size="20" fill="{TEXT}">{esc(r)}</text>'
        for i, r in enumerate(roles)
    )
    glyphs = ["{ }", "</>", "def", "=>", "[ ]", "AI", "git", "( )"]
    floats = "".join(
        f'<text class="fl" style="animation-delay:{-i * 1.7:.1f}s" x="{[36, 92, 150, 205, 615, 670, 730, 780][i]}" y="236" '
        f'font-size="15" fill="{PURPLE if i % 2 else BLUE}">{esc(g)}</text>'
        for i, g in enumerate(glyphs)
    )
    css = """
    .role{opacity:0;animation:role 12s ease-in-out infinite}
    @keyframes role{0%{opacity:0;transform:translateY(8px)}5%,30%{opacity:1;transform:none}35%,100%{opacity:0;transform:translateY(-8px)}}
    .fl{opacity:0;animation:fl 14s linear infinite;font-family:Consolas,Menlo,monospace}
    @keyframes fl{0%{opacity:0;transform:translateY(0)}10%{opacity:.5}80%{opacity:.25}100%{opacity:0;transform:translateY(-190px)}}
    .orb1{animation:o1 16s ease-in-out infinite alternate}
    .orb2{animation:o2 19s ease-in-out infinite alternate}
    @keyframes o1{to{transform:translate(90px,24px)}}
    @keyframes o2{to{transform:translate(-110px,-20px)}}
    """
    s = svg_open(w, h, css)
    s += f"""<defs><filter id="blur" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="38"/></filter>
<clipPath id="clip"><rect width="{w}" height="{h}" rx="14"/></clipPath></defs>
<g clip-path="url(#clip)">
  <circle class="orb1" cx="170" cy="70" r="90" fill="{PURPLE}" opacity=".35" filter="url(#blur)"/>
  <circle class="orb2" cx="660" cy="190" r="100" fill="{BLUE}" opacity=".28" filter="url(#blur)"/>
  <circle cx="420" cy="30" r="60" fill="{CORAL}" opacity=".16" filter="url(#blur)"/>
  {floats}
</g>
<text x="410" y="66" text-anchor="middle" font-size="11" letter-spacing="3" fill="{MUTED}">STUDENT DEVELOPER · ASPIRING SOFTWARE ENGINEER · OPEN SOURCE CONTRIBUTOR</text>
<text x="410" y="140" text-anchor="middle" font-size="58" font-weight="700" fill="url(#warm)">Palak Sharma</text>
{role_text}
<rect x="350" y="206" width="120" height="3" rx="1.5" fill="url(#accent)"/>
</svg>"""
    return s


def stats_svg(d):
    w, h = 820, 222
    tiles = [
        ("Contributions", f"{d['total']:,}", PURPLE),
        ("Commits", f"{d['commits']:,}", BLUE),
        ("Pull requests", f"{d['prs']:,}", CYAN),
        ("Issues opened", f"{d['issues']:,}", PEACH),
        ("Public repos", f"{d['repos']:,}", BLUE),
        ("Stars earned", f"{d['stars']:,}", PEACH),
        ("Current streak (days)", f"{d['current']}", CORAL),
        ("Longest streak (days)", f"{d['longest']}", PURPLE),
    ]
    css = """
    .t{opacity:0;animation:up .7s ease forwards}
    @keyframes up{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
    """
    s = svg_open(w, h, css)
    s += f'<text x="28" y="38" font-size="17" font-weight="600" fill="{PURPLE}">GitHub Signals · last 12 months</text>'
    s += f'<text x="792" y="38" text-anchor="end" font-size="11" fill="{MUTED}">@{esc(USER)} · refreshed {TODAY}</text>'
    tw, th, gap, x0, y0 = 180, 64, 14, 28, 58
    for i, (label, value, color) in enumerate(tiles):
        x = x0 + (i % 4) * (tw + gap)
        y = y0 + (i // 4) * (th + 12)
        s += f"""<g class="t" style="animation-delay:{i * 0.08:.2f}s">
  <rect x="{x}" y="{y}" width="{tw}" height="{th}" rx="10" fill="{PANEL}" stroke="{BORDER}"/>
  <rect x="{x}" y="{y + 12}" width="3" height="{th - 24}" rx="1.5" fill="{color}"/>
  <text x="{x + 16}" y="{y + 24}" font-size="12" fill="{MUTED}">{esc(label)}</text>
  <text x="{x + 16}" y="{y + 52}" font-size="25" font-weight="700" fill="{color}">{esc(value)}</text>
</g>"""
    return s + "</svg>"


def constellation_svg(d):
    w, h = 820, 250
    rng = random.Random(USER)  # same username -> same sky
    css = """
    .s{animation:tw 3.6s ease-in-out infinite}
    @keyframes tw{0%,100%{opacity:.5}50%{opacity:1}}
    .shoot{opacity:0;animation:shoot 9s linear infinite}
    @keyframes shoot{0%{opacity:0;transform:translate(560px,40px)}3%{opacity:1}12%{opacity:0;transform:translate(770px,120px)}100%{opacity:0;transform:translate(770px,120px)}}
    """
    s = svg_open(w, h, css)
    # faint background dust
    for _ in range(80):
        s += (f'<circle cx="{rng.uniform(14, w - 14):.1f}" cy="{rng.uniform(48, h - 28):.1f}" '
              f'r="{rng.uniform(.4, 1):.2f}" fill="{TEXT}" opacity="{rng.uniform(.08, .25):.2f}"/>')

    def tier(c):
        if c >= 10:
            return CORAL
        if c >= 6:
            return PEACH
        if c >= 3:
            return PURPLE
        return BLUE

    span = max(1, d["weeks"] - 1)
    pos, active = {}, 0
    for i, (date, count, dow, wi) in enumerate(d["days"]):
        r = random.Random(date.isoformat() + USER)
        x = 34 + wi * (752 / span) + r.uniform(-4, 4)
        y = 66 + dow * 22 + r.uniform(-5, 5)
        pos[i] = (x, y, count, wi)

    lines = ""
    for i in range(1, len(d["days"])):
        a, b = pos[i - 1], pos[i]
        if a[2] > 0 and b[2] > 0 and a[3] == b[3]:
            lines += (f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" '
                      f'stroke="{PURPLE}" stroke-opacity=".4" stroke-width=".9"/>')
    s += lines

    for i, (x, y, count, _) in pos.items():
        if count == 0:
            s += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="1" fill="{MUTED}" opacity=".18"/>'
            continue
        active += 1
        c = tier(count)
        r = 1.8 + math.sqrt(min(count, 14)) * 0.8
        delay = (i * 0.37) % 4
        if count >= 3:
            s += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r * 2.6:.1f}" fill="{c}" opacity=".16"/>'
        s += (f'<circle class="s" style="animation-delay:{delay:.2f}s" cx="{x:.1f}" cy="{y:.1f}" '
              f'r="{r:.1f}" fill="{c}"/>')

    s += (f'<g class="shoot"><line x1="0" y1="0" x2="-46" y2="-17" stroke="url(#warm)" '
          f'stroke-width="1.8" stroke-linecap="round"/><circle r="2" fill="{PEACH}"/></g>')
    s += f'<text x="28" y="36" font-size="17" font-weight="600" fill="{PURPLE}">Contribution Constellation</text>'
    s += (f'<text x="792" y="36" text-anchor="end" font-size="11" fill="{MUTED}">'
          f'{active} active days · {d["total"]:,} contributions · refreshed {TODAY}</text>')
    s += (f'<text x="28" y="{h - 12}" font-size="11" fill="{MUTED}">'
          f'Every star is a day I built something. Brighter means busier, and lines join days worked back to back.</text>')
    return s + "</svg>"


def languages_svg(d):
    w = 400
    h = 126 + 38 * math.ceil(min(len(d["langs"]), 7) / 2)
    s = svg_open(w, h, ".t{opacity:0;animation:up .7s ease forwards}@keyframes up{from{opacity:0}to{opacity:1}}")
    s += f'<text x="24" y="38" font-size="17" font-weight="600" fill="{PURPLE}">Top Languages</text>'
    langs = sorted(d["langs"].items(), key=lambda kv: kv[1][0], reverse=True)
    total = sum(v[0] for _, v in langs)
    if not total:
        s += f'<text x="24" y="100" font-size="13" fill="{MUTED}">Push some code and the languages show up here.</text>'
        return s + "</svg>"
    top = langs[:6]
    rest = total - sum(v[0] for _, v in top)
    rows = [(n, v[0], v[1]) for n, v in top]
    if rest > 0:
        rows.append(("Other", rest, MUTED))

    bar_x, bar_y, bar_w, bar_h = 24, 56, 352, 12
    s += f'<clipPath id="bar"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6"/></clipPath><g clip-path="url(#bar)">'
    x = bar_x
    for name, size, color in rows:
        seg = bar_w * size / total
        s += f'<rect x="{x:.1f}" y="{bar_y}" width="{seg + .5:.1f}" height="{bar_h}" fill="{color}"/>'
        x += seg
    s += "</g>"
    for i, (name, size, color) in enumerate(rows[:8]):
        col, row = i % 2, i // 2
        cx, cy = 24 + col * 180, 104 + row * 38
        pct = 100 * size / total
        s += f"""<g class="t" style="animation-delay:{i * .08:.2f}s">
  <circle cx="{cx + 6}" cy="{cy - 4}" r="5" fill="{color}"/>
  <text x="{cx + 20}" y="{cy}" font-size="13" fill="{TEXT}">{esc(name)}</text>
  <text x="{cx + 20}" y="{cy + 16}" font-size="11" fill="{MUTED}">{pct:.1f}%</text>
</g>"""
    s += f'<text x="24" y="{h - 14}" font-size="10" fill="{MUTED}">By code size across public repos · refreshed {TODAY}</text>'
    return s + "</svg>"


def leetcode_svg(solved, totals, ok=True):
    w, h = 820, 168
    s = svg_open(w, h)
    s += f'<text x="28" y="38" font-size="17" font-weight="600" fill="{PURPLE}">LeetCode Progress</text>'
    if not ok:
        s += (f'<text x="28" y="86" font-size="14" fill="{TEXT}">Solving problems in Python, one pattern at a time.</text>'
              f'<text x="28" y="112" font-size="12" fill="{MUTED}">Live counts will appear after the next successful refresh.</text>')
        return s + "</svg>"
    all_n = solved.get("All", 0)
    s += f'<text x="28" y="104" font-size="52" font-weight="700" fill="url(#warm)">{all_n}</text>'
    s += f'<text x="28" y="130" font-size="13" fill="{MUTED}">problems solved</text>'
    s += f'<text x="792" y="38" text-anchor="end" font-size="11" fill="{MUTED}">@{esc(LEETCODE_USER)} · refreshed {TODAY}</text>'
    colors = {"Easy": "#00B8A3", "Medium": "#FFC01E", "Hard": "#EF4743"}
    for i, level in enumerate(["Easy", "Medium", "Hard"]):
        y = 68 + i * 30
        n, tot = solved.get(level, 0), max(1, totals.get(level, 1))
        frac = min(1.0, n / tot)
        s += f'<text x="260" y="{y + 11}" font-size="13" fill="{TEXT}">{level}</text>'
        s += f'<rect x="330" y="{y}" width="380" height="10" rx="5" fill="{PANEL}" stroke="{BORDER}"/>'
        if n:
            bw = max(10, 380 * frac)
            s += (f'<rect x="330" y="{y}" width="{bw:.1f}" height="10" rx="5" fill="{colors[level]}">'
                  f'<animate attributeName="width" from="0" to="{bw:.1f}" dur="1.2s" begin="{(i + 1) * .2:.1f}s" fill="freeze"/></rect>')
        s += f'<text x="792" y="{y + 11}" text-anchor="end" font-size="13" fill="{MUTED}">{n} / {tot}</text>'
    return s + "</svg>"


# --------------------------------------------------------------------------
def main():
    write("header.svg", header_svg())

    failed = False
    try:
        data = fetch_github()
        write("stats.svg", stats_svg(data))
        write("constellation.svg", constellation_svg(data))
        write("languages.svg", languages_svg(data))
    except Exception as exc:  # keep going so LeetCode still gets a try
        print("GitHub data failed:", exc, file=sys.stderr)
        failed = True

    try:
        solved, totals = fetch_leetcode()
        write("leetcode.svg", leetcode_svg(solved, totals))
    except Exception as exc:
        print("LeetCode failed (keeping the old card if there is one):", exc, file=sys.stderr)
        if not (OUT / "leetcode.svg").exists():
            write("leetcode.svg", leetcode_svg({}, {}, ok=False))

    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
