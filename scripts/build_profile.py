#!/usr/bin/env python3
"""Builds self-hosted profile cards (SVG) straight from the GitHub API.

Standard library only, no third-party servers, so nothing can go down or hit a
rate limit except GitHub itself.

Writes into ./assets:
  stats.svg          contributions donut + key numbers + streaks
  orbit.svg          languages as planets orbiting a sun
  rhythm.svg         which weekdays you commit on
  constellation.svg  your last year of contributions drawn as a night sky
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
OUT = Path("assets")
OUT.mkdir(exist_ok=True)

# Palette taken from the profile: dark navy body, purple/blue accents,
# peach/coral from the badge row.
BG, PANEL, BORDER = "#0D1117", "#161B22", "#30363D"
TEXT, MUTED = "#C9D1D9", "#8B949E"
PURPLE, BLUE, CYAN = "#A78BFA", "#60A5FA", "#22D3EE"
PEACH, CORAL = "#FFB4A2", "#FF6C61"
DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
DAYS_LONG = ["Sundays", "Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays"]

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

    langs, stars = {}, 0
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

    weekday = [0] * 7
    for _, c, dow, _ in days:
        weekday[dow] += c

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
        "active": sum(1 for c in counts if c > 0),
        "weekday": weekday,
    }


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
  <linearGradient id="warm" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="{PEACH}"/><stop offset=".55" stop-color="{CORAL}"/><stop offset="1" stop-color="{PURPLE}"/>
  </linearGradient>
  <linearGradient id="bar" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="{BLUE}"/><stop offset="1" stop-color="{PURPLE}" stop-opacity=".55"/>
  </linearGradient>
  <linearGradient id="barhot" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="{PEACH}"/><stop offset="1" stop-color="{CORAL}" stop-opacity=".7"/>
  </linearGradient>
</defs>
<style>
  text{{font-family:'Segoe UI',Ubuntu,'Helvetica Neue',Arial,sans-serif}}
  @media (prefers-reduced-motion: reduce){{ *{{animation:none !important}} }}
  {css}
</style>
<rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="14" fill="url(#bg)" stroke="{BORDER}"/>
"""


def title(text, right=None, w=820, pad=28):
    s = f'<text x="{pad}" y="38" font-size="17" font-weight="600" fill="{PURPLE}">{esc(text)}</text>'
    if right:
        s += f'<text x="{w - pad}" y="38" text-anchor="end" font-size="11" fill="{MUTED}">{esc(right)}</text>'
    return s


def write(name, content):
    (OUT / name).write_text(content, encoding="utf-8")
    print("wrote", OUT / name)


# --------------------------------------------------------------------------
# Cards
# --------------------------------------------------------------------------
def donut(cx, cy, r, parts, width=14):
    c = 2 * math.pi * r
    out = (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{BORDER}" '
           f'stroke-width="{width}" opacity=".6"/>')
    parts = [(v, col) for v, col in parts if v > 0]
    total = sum(v for v, _ in parts)
    if not total:
        return out
    gap = 3 if len(parts) > 1 else 0
    offset = 0.0
    for v, col in parts:
        seg = c * v / total
        dash = max(seg - gap, 0.5)
        out += (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{col}" stroke-width="{width}" '
                f'stroke-dasharray="{dash:.2f} {c - dash:.2f}" stroke-dashoffset="{-offset:.2f}" '
                f'transform="rotate(-90 {cx} {cy})"/>')
        offset += seg
    return out


def stats_svg(d):
    w, h = 820, 244
    css = ".t{opacity:0;animation:up .7s ease forwards}@keyframes up{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}"
    s = svg_open(w, h, css)
    s += title("GitHub Signals", f"last 12 months · refreshed {TODAY}")

    # left panel: contribution mix donut
    px, py, pw, ph = 28, 58, 300, 164
    s += f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="12" fill="{PANEL}" stroke="{BORDER}"/>'
    cx, cy = px + 84, py + ph // 2
    s += donut(cx, cy, 44, [(d["commits"], BLUE), (d["prs"], PURPLE), (d["issues"], PEACH)])
    s += f'<text x="{cx}" y="{cy + 4}" text-anchor="middle" font-size="22" font-weight="700" fill="{TEXT}">{d["total"]:,}</text>'
    s += f'<text x="{cx}" y="{cy + 20}" text-anchor="middle" font-size="10" fill="{MUTED}">contributions</text>'
    legend = [("Commits", d["commits"], BLUE), ("Pull requests", d["prs"], PURPLE), ("Issues opened", d["issues"], PEACH)]
    for i, (name, val, col) in enumerate(legend):
        ly = py + 42 + i * 40
        s += f'<circle cx="{px + 188}" cy="{ly - 4}" r="5" fill="{col}"/>'
        s += f'<text x="{px + 202}" y="{ly}" font-size="12" fill="{MUTED}">{name}</text>'
        s += f'<text x="{px + 202}" y="{ly + 18}" font-size="16" font-weight="700" fill="{TEXT}">{val:,}</text>'

    # right: 3 x 2 tiles
    tiles = [
        ("Public repos", f"{d['repos']:,}", BLUE),
        ("Stars earned", f"{d['stars']:,}", PEACH),
        ("Followers", f"{d['followers']:,}", PURPLE),
        ("Current streak", f"{d['current']} days", CORAL),
        ("Longest streak", f"{d['longest']} days", CYAN),
        ("Active days", f"{d['active']:,}", PURPLE),
    ]
    tw, th, gap, x0 = 141, 76, 12, 344
    for i, (label, value, col) in enumerate(tiles):
        x = x0 + (i % 3) * (tw + gap)
        y = 58 + (i // 3) * (th + 12)
        s += f"""<g class="t" style="animation-delay:{i * .08:.2f}s">
  <rect x="{x}" y="{y}" width="{tw}" height="{th}" rx="12" fill="{PANEL}" stroke="{BORDER}"/>
  <rect x="{x + 14}" y="{y + 16}" width="22" height="3" rx="1.5" fill="{col}"/>
  <text x="{x + 14}" y="{y + 38}" font-size="12" fill="{MUTED}">{esc(label)}</text>
  <text x="{x + 14}" y="{y + 63}" font-size="22" font-weight="700" fill="{TEXT}">{esc(value)}</text>
</g>"""
    return s + "</svg>"


def orbit_svg(d):
    w, h = 400, 300
    s = svg_open(w, h)
    s += title("Language Orbit", "by code size", w=w, pad=24)
    langs = sorted(d["langs"].items(), key=lambda kv: kv[1][0], reverse=True)[:6]
    total = sum(v[0] for _, v in d["langs"].items())
    if not total:
        s += f'<text x="24" y="110" font-size="13" fill="{MUTED}">Push some code and your languages will start to orbit here.</text>'
        return s + "</svg>"

    cx, cy = 200, 150
    for i, (name, (size, color)) in enumerate(langs):
        r = 30 + 13 * i
        share = size / total
        pr = 4 + 8 * math.sqrt(share)
        a = i * 67
        s += f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{BORDER}" stroke-dasharray="2 5"/>'
        s += (f'<g><animateTransform attributeName="transform" type="rotate" from="{a} {cx} {cy}" '
              f'to="{a + 360} {cx} {cy}" dur="{12 + 6 * i}s" repeatCount="indefinite"/>'
              f'<circle cx="{cx + r}" cy="{cy}" r="{pr * 2:.1f}" fill="{color}" opacity=".18"/>'
              f'<circle cx="{cx + r}" cy="{cy}" r="{pr:.1f}" fill="{color}"/></g>')
    s += f'<circle cx="{cx}" cy="{cy}" r="22" fill="{CORAL}" opacity=".15"/>'
    s += f'<circle cx="{cx}" cy="{cy}" r="13" fill="url(#warm)"/>'

    for i, (name, (size, color)) in enumerate(langs):
        x = 24 + (i % 3) * 128
        y = 264 + (i // 3) * 22
        s += f'<circle cx="{x + 5}" cy="{y - 4}" r="5" fill="{color}"/>'
        s += (f'<text x="{x + 16}" y="{y}" font-size="12" fill="{TEXT}">{esc(name)} '
              f'<tspan fill="{MUTED}" font-size="11">{100 * size / total:.0f}%</tspan></text>')
    return s + "</svg>"


def rhythm_svg(d):
    w, h = 400, 300
    s = svg_open(w, h)
    s += title("Weekly Rhythm", "last 12 months", w=w, pad=24)
    wd = d["weekday"]
    peak = max(1, max(wd))
    base, top, left, slot, bw = 214, 80, 24, 352 / 7, 28

    for frac in (0.25, 0.5, 0.75, 1.0):
        y = base - (base - top) * frac
        s += f'<line x1="{left}" y1="{y:.1f}" x2="376" y2="{y:.1f}" stroke="{BORDER}" stroke-opacity=".6" stroke-dasharray="2 5"/>'
    s += f'<line x1="{left}" y1="{base}" x2="376" y2="{base}" stroke="{BORDER}"/>'

    hot = wd.index(max(wd)) if max(wd) > 0 else -1
    for i, val in enumerate(wd):
        x = left + i * slot + (slot - bw) / 2
        bh = (base - top) * val / peak
        fill = "url(#barhot)" if i == hot else "url(#bar)"
        s += (f'<rect x="{x:.1f}" y="{base - bh:.1f}" width="{bw}" height="{max(bh, 0):.1f}" rx="6" fill="{fill}">'
              f'<animate attributeName="height" from="0" to="{max(bh, 0):.1f}" dur="1s" begin="{(i + 1) * .12:.2f}s" fill="freeze"/>'
              f'<animate attributeName="y" from="{base}" to="{base - bh:.1f}" dur="1s" begin="{(i + 1) * .12:.2f}s" fill="freeze"/></rect>')
        s += f'<text x="{x + bw / 2:.1f}" y="{base - bh - 7:.1f}" text-anchor="middle" font-size="11" fill="{TEXT if i == hot else MUTED}">{val}</text>'
        s += f'<text x="{x + bw / 2:.1f}" y="{base + 20}" text-anchor="middle" font-size="12" fill="{MUTED}">{DAYS[i]}</text>'

    msg = f"Most active on {DAYS_LONG[hot]}" if hot >= 0 else "Your weekly pattern will appear after your next commits"
    s += f'<text x="24" y="274" font-size="13" fill="{TEXT}">{esc(msg)}</text>'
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

    for i in range(1, len(d["days"])):
        a, b = pos[i - 1], pos[i]
        if a[2] > 0 and b[2] > 0 and a[3] == b[3]:
            s += (f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" '
                  f'stroke="{PURPLE}" stroke-opacity=".4" stroke-width=".9"/>')

    for i, (x, y, count, _) in pos.items():
        if count == 0:
            s += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="1" fill="{MUTED}" opacity=".18"/>'
            continue
        active += 1
        c = tier(count)
        r = 1.8 + math.sqrt(min(count, 14)) * 0.8
        if count >= 3:
            s += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r * 2.6:.1f}" fill="{c}" opacity=".16"/>'
        s += (f'<circle class="s" style="animation-delay:{(i * 0.37) % 4:.2f}s" cx="{x:.1f}" cy="{y:.1f}" '
              f'r="{r:.1f}" fill="{c}"/>')

    s += (f'<g class="shoot"><line x1="0" y1="0" x2="-46" y2="-17" stroke="{PEACH}" '
          f'stroke-width="1.8" stroke-linecap="round"/><circle r="2" fill="{PEACH}"/></g>')
    s += title("Contribution Constellation", f"{active} active days · {d['total']:,} contributions · refreshed {TODAY}")
    s += (f'<text x="28" y="{h - 12}" font-size="11" fill="{MUTED}">'
          f'Every star is a day I built something. Brighter means busier, and lines join days worked back to back.</text>')
    return s + "</svg>"


# --------------------------------------------------------------------------
def main():
    try:
        data = fetch_github()
    except Exception as exc:
        print("GitHub data failed:", exc, file=sys.stderr)
        sys.exit(1)
    write("stats.svg", stats_svg(data))
    write("orbit.svg", orbit_svg(data))
    write("rhythm.svg", rhythm_svg(data))
    write("constellation.svg", constellation_svg(data))


if __name__ == "__main__":
    main()
