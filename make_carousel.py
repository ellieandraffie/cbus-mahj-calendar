#!/usr/bin/env python3
"""
make_carousel.py: build the weekly "This week at the table" Instagram carousel
from events.json (and weekly games in recurring.json that have `days`).

Output (NOT committed; social/ is git-ignored):
    social/<monday>/slide-1.png ... slide-N.png   1080x1350 (Instagram 4:5)
    social/<monday>/caption.txt
    social/<monday>/slides/*.html                  the source pages

It never posts anything. Lauren reviews and schedules the post herself.

Usage:
    python3 make_carousel.py                 # the week (Mon-Sun) containing today; on a Sunday, the coming week
    python3 make_carousel.py --week 2026-12-07   # the week containing that date
    python3 make_carousel.py --from 2026-12-10 --to 2026-12-13 --tag "Updated games this week"
                                             # any date range (one-off "updated games" posts)
Needs Google Chrome installed (headless screenshot). Fonts load from Google Fonts.
"""
import datetime
import html
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

# Instagram handles we have confirmed. Hosts not listed are shown by name only:
# never guess a handle (a wrong tag sends people to a stranger).
HANDLES = {
    "Columbus Mahjong Society": "@columbusmahjongsociety",
    "DrinkUp PC": "@drinkuppc",
    "Let's Get Mahj'd": "@letsgetmahjd",
    "Columbus Mahjong Social": "@cbusmahjsocial",
}
TOWNS = ["New Albany", "Dublin", "Westerville", "Lewis Center", "Hilliard", "Delaware",
         "Upper Arlington", "Canal Winchester", "Worthington", "Powell", "Gahanna",
         "Grove City", "Reynoldsburg", "Bexley", "Grandview Heights", "Marysville",
         "Pickerington", "Plain City", "Sunbury", "Clintonville", "Columbus"]
TYPES = {"open": ("Open play", "#24466E", "#fff"), "lesson": ("Lesson", "#B8312F", "#fff"),
         "guided": ("Guided play", "#C98A1B", "#231A17"), "social": ("Mahj night", "#7A3E6E", "#fff"),
         "tourney": ("Tournament", "#1F6F78", "#fff")}
DAY = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
CAPACITY = 3.2          # a game card = 1 unit, a day label = 0.35
E = html.escape


# ---------------------------------------------------------------- data
def week_games(monday, sunday=None):
    sunday = sunday or monday + datetime.timedelta(days=6)
    events = json.load(open(os.path.join(HERE, "events.json"), encoding="utf-8"))
    out = [e for e in events if monday.isoformat() <= e.get("date", "") <= sunday.isoformat()]
    # weekly standing games with confirmed `days` (0=Sun..6=Sat, JS convention)
    for r in json.load(open(os.path.join(HERE, "recurring.json"), encoding="utf-8")):
        day = monday
        while day <= sunday:
            if (day.weekday() + 1) % 7 in (r.get("days") or []) and \
                    not any(e["date"] == day.isoformat() and e.get("host") == r.get("host") for e in out):
                out.append(dict(r, date=day.isoformat()))
            day += datetime.timedelta(days=1)
    out.sort(key=lambda e: (e["date"], start_minutes(e.get("time", ""))))
    return out


def start_minutes(t):
    m = re.search(r"(\d{1,2})(?::(\d\d))?\s*([ap])", t or "", re.I)
    if not m:
        return 9999
    return (int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0)) * 60 + int(m.group(2) or 0)


def fmt_time(t):
    """'6pm – 8pm' -> ('6pm', 'until 8pm'); '12pm' -> ('Noon', '')."""
    parts = re.split(r"\s*[–—-]\s*", (t or "").strip())
    if not parts[0] or not re.search(r"\d", parts[0]):
        return "Time TBA", "see event page"
    def nice(x):
        x = x.replace(" ", "").lower().replace(":00", "")
        return "Noon" if x == "12pm" else x
    start = nice(parts[0])
    if start != "Noon" and len(parts) > 1 and not re.search(r"[ap]m", start) and re.search(r"[ap]m", parts[1]):
        start += re.search(r"[ap]m", parts[1].lower()).group(0)
    return start, ("until " + nice(parts[1])) if len(parts) > 1 else ""


def place(loc):
    parts = [p.strip() for p in (loc or "").split(",") if p.strip()]
    parts = [p for p in parts if p.lower().rstrip(".") not in ("inc", "llc", "usa", "us")]
    venue = next((p for p in parts if not re.match(r"\d", p)), parts[0] if parts else "")
    town = ""
    for p in reversed(parts):
        hit = next((t for t in TOWNS if t.lower() in p.lower()), "")
        if hit:
            town = hit
            break
    venue = re.sub(r"\s*\((.*?)\)", "", venue)
    return venue if not town or town in venue else "%s · %s" % (venue, town)


def title_parts(t, host=""):
    t = re.sub(r"\s+", " ", t or "").strip()
    if host:  # "Mahj 102 at Bada with Cap City Mahj": the host is already on the card
        t = re.sub(r"\s+with\s+" + re.escape(host) + r"\b", "", t, flags=re.I)
    m = re.match(r"(.*?)\s*\((.+)\)\s*$", t)
    main, extra = (m.group(1), m.group(2)) if m else (t, "")
    if len(main) > 60:
        main = main[:58].rsplit(" ", 1)[0] + "…"
    return main, extra[:40]


def host_label(h):
    return HANDLES.get(h, h or "")


# ---------------------------------------------------------------- html
CSS = """<link href="https://fonts.googleapis.com/css2?family=Anton&family=Archivo:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
html,body{margin:0;width:1080px;height:1350px;overflow:hidden}
body{background:#F6EFE3;font-family:Archivo,sans-serif;color:#231A17;position:relative}
.top{position:absolute;left:0;right:0;top:0;height:22px;background:#8E1F1D}.bot{position:absolute;left:0;right:0;bottom:0;height:22px;background:#1B2A41}
.pad{position:absolute;inset:22px 0;padding:70px 80px}
.tag{display:inline-block;background:#24466E;color:#fff;font:700 26px/1 Archivo;letter-spacing:.07em;text-transform:uppercase;padding:14px 18px;border-radius:6px}
.h{font:160px/1.02 Anton;color:#B8312F;margin:34px 0 0}.h em{font-style:normal;color:#1B2A41;display:block}
.k{font:700 28px/1 Archivo;letter-spacing:.08em;text-transform:uppercase;color:#8E1F1D}
.t{width:200px;display:block}
.handle{position:absolute;left:80px;bottom:62px;font:700 28px/1 Archivo;color:#5A4A43}
.pg{position:absolute;right:80px;bottom:62px;font:700 26px/1 Archivo;color:#8E1F1D;letter-spacing:.05em}
.day{font:130px/1 Anton;color:#1B2A41;margin:22px 0 36px}.day span{color:#B8312F}
.dl{margin:8px 0 18px}
.g{background:#FFFDF8;border:2px solid #DCCFBA;border-radius:22px;padding:32px 36px;margin-bottom:24px;display:grid;grid-template-columns:200px 1fr;gap:6px 26px}
.g .tm{font:62px/1 Anton;color:#1B2A41;grid-row:1/span 4}
.g .tm small{display:block;font:600 24px/1.3 Archivo;color:#5A4A43;margin-top:8px}
.pill{justify-self:start;font:700 22px/1 Archivo;letter-spacing:.05em;text-transform:uppercase;padding:9px 14px;border-radius:999px}
.g .ti{font:700 40px/1.2 Archivo;color:#231A17}.g .ti span{font-weight:500;color:#5A4A43}
.g .by{font:500 28px/1.3 Archivo;color:#5A4A43}.g .by b{color:#8E1F1D}
.g .wh{font:500 29px/1.35 Archivo;color:#5A4A43}.g .wh i{font-style:normal;white-space:nowrap}
.note{font:500 26px/1.4 Archivo;color:#5A4A43}
</style>"""


def tile(inner):
    return '<svg viewBox="0 0 100 130" class="t"><use href="#tilebody"/>%s</svg>' % inner


TILES = {
    "nut1": tile('<use href="#nut" x="30" y="34" width="48" height="48"/>'),
    "nut2": tile('<use href="#nut" x="38" y="14" width="32" height="32"/><use href="#nut" x="38" y="72" width="32" height="32"/>'),
    "card": tile('<use href="#cardinal" x="16" y="22" width="78" height="78"/>'),
    "flow": tile('<use href="#carnation" x="18" y="18" width="74" height="86"/>'),
    "soap": tile('<use href="#soap"/>'),
    "crak": tile('<use href="#crak3"/>'),
}


def card(e):
    label, bg, fg = TYPES.get(e.get("type"), TYPES["social"])
    big, small = fmt_time(e.get("time"))
    main, extra = title_parts(e.get("title"), e.get("host", ""))
    cost = (e.get("cost") or "").strip()
    who = host_label(e.get("host"))
    return ('<div class="g"><div class="tm">%s<small>%s</small></div>'
            '<span class="pill" style="background:%s;color:%s">%s</span>'
            '<div class="ti">%s%s</div>%s<div class="wh">%s%s</div></div>') % (
        E(big), E(small) or "&nbsp;", bg, fg, label, E(main),
        (' <span>(%s)</span>' % E(extra)) if extra else "",
        ('<div class="by">Run by <b>%s</b></div>' % E(who)) if who else "",
        E(place(e.get("loc"))), (' · <i>%s</i>' % E(cost)) if cost else "")


def paginate(games):
    """Pack games into slides of ≤ CAPACITY units, keeping each day's games
    together: a game card = 1 unit, plus a 0.35 day label per day on mixed-day
    slides (single-day slides have no labels). A day only splits if it alone
    won't fit on one slide."""
    def cost(g):
        n = len({e["date"] for e in g})
        return len(g) + (0.35 * n if n > 1 else 0)

    days = []
    for e in games:
        if days and days[-1][0]["date"] == e["date"]:
            days[-1].append(e)
        else:
            days.append([e])

    slides, cur, per = [], [], max(1, int(CAPACITY))
    for d in days:
        if cur and cost(cur + d) <= CAPACITY:
            cur += d
            continue
        if cur:
            slides.append(cur)
        chunks = [d] if cost(d) <= CAPACITY else [d[i:i + per] for i in range(0, len(d), per)]
        slides.extend(chunks[:-1])
        cur = list(chunks[-1])
    if cur:
        slides.append(cur)
    return slides


def dt(s):
    return datetime.date.fromisoformat(s)


def slide_body(group, tag="This week at the table"):
    days = sorted({e["date"] for e in group})
    if len(days) == 1:
        d = dt(days[0])
        head = '%s <span>%s %d</span>' % (DAY[d.weekday()][:3], MON[d.month - 1], d.day)
    elif all(dt(x).weekday() >= 5 for x in days):
        head = 'The <span>weekend</span>'
    else:
        head = '%s <span>– %s</span>' % (DAY[dt(days[0]).weekday()][:3], DAY[dt(days[-1]).weekday()][:3])
    body = '<span class="tag">%s</span><div class="day">%s</div>' % (E(tag), head)
    last = None
    for e in group:
        if len(days) > 1 and e["date"] != last:
            d = dt(e["date"])
            body += '<div class="k dl">%s, %s %d</div>' % (DAY[d.weekday()], MON[d.month - 1], d.day)
            last = e["date"]
        body += card(e)
    return body


def page(defs, body, n, total):
    return ('<!DOCTYPE html><html><head><meta charset="utf-8">' + CSS + '</head><body>' + defs +
            '<div class="top"></div><div class="bot"></div><div class="pad">' + body + '</div>'
            '<div class="handle">@cbusmahjong · cbusmahjong.com</div><div class="pg">%d / %d</div></body></html>' % (n, total))


def build(monday, sunday=None, tag="This week at the table"):
    """monday..sunday is the date range (a full Mon–Sun week by default; any
    range with --from/--to, e.g. a Thu–Sun "updated games" post)."""
    full_week = sunday is None
    sunday = sunday or monday + datetime.timedelta(days=6)
    games = week_games(monday, sunday)
    out = os.path.join(HERE, "social", monday.isoformat() if full_week else
                       "%s_to_%s" % (monday.isoformat(), sunday.isoformat()))
    if not games:
        print("No games found for %s – %s; nothing made." % (monday, sunday))
        return None
    src = open(os.path.join(HERE, "index.html"), encoding="utf-8").read()
    defs = re.search(r'(<svg width="0" height="0".*?</svg>)\s*\n\s*<div class="strip">', src, re.S).group(1)

    if sunday.month == monday.month:
        rng = "%s %d–%d" % (MON[monday.month - 1], monday.day, sunday.day)
    else:
        rng = "%s %d –<br>%s %d" % (MON[monday.month - 1], monday.day, MON[sunday.month - 1], sunday.day)
    kinds = sorted({TYPES.get(e.get("type"), TYPES["social"])[0].lower() for e in games})
    kinds_txt = ", ".join(kinds[:-1]) + (" and " if len(kinds) > 1 else "") + kinds[-1]
    kinds_txt = kinds_txt.replace("lesson", "lessons").replace("mahj night", "mahj nights")
    day_list = " · ".join(DAY[dt(d).weekday()][:3] for d in sorted({e["date"] for e in games}))
    n = len(games)
    cover = ('<span class="tag">%s</span><div class="h">%s</div>'
             '<div style="font:600 46px/1.3 Archivo;color:#1B2A41;margin-top:34px;max-width:860px">%d mahjong game%s around Columbus: %s.</div>'
             '<div class="k" style="margin-top:30px">%s</div>'
             '<div style="display:flex;gap:30px;margin-top:80px">%s%s%s%s</div>'
             '<div class="k" style="margin-top:70px">Swipe for times &amp; places →</div>') % (
        E(tag), rng, n, "" if n == 1 else "s", E(kinds_txt), E(day_list),
        TILES["nut1"], TILES["card"], TILES["flow"], TILES["soap"])
    closer = ('<span class="tag">Every game, every week</span><div class="h" style="font-size:180px">Mahj around <em>CBUS</em></div>'
              '<div style="font:600 46px/1.35 Archivo;color:#1B2A41;margin-top:40px">Full calendar, links &amp; sign-ups at<br>'
              '<span style="color:#B8312F;font-weight:700">cbusmahjong.com</span> (link in bio)</div>'
              '<div style="display:flex;gap:30px;margin-top:80px">%s%s</div>'
              '<div class="note" style="margin-top:60px">Hosting a game? List it free on the site.<br>'
              'Times change, so check the host\'s page before you go.</div>') % (TILES["crak"], TILES["nut2"])
    bodies = [cover] + [slide_body(g, tag) for g in paginate(games)] + [closer]

    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, "slides"))
    for i, b in enumerate(bodies, 1):
        hp = os.path.join(out, "slides", "slide-%d.html" % i)
        open(hp, "w", encoding="utf-8").write(page(defs, b, i, len(bodies)))
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--virtual-time-budget=7000", "--window-size=1080,1350",
                        "--screenshot=" + os.path.join(out, "slide-%d.png" % i), "file://" + hp],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # caption
    lines = [tag + " 🀄 %s %d – %s%d" % (MON[monday.month - 1], monday.day,
             "" if sunday.month == monday.month else MON[sunday.month - 1] + " ", sunday.day), "",
             "%d mahjong game%s around Columbus:" % (n, "" if n == 1 else "s")]
    last = None
    for e in games:
        if e["date"] != last:
            d = dt(e["date"])
            lines += ["", "%s %d/%d" % (DAY[d.weekday()][:3].upper(), d.month, d.day)]
            last = e["date"]
        big, small = fmt_time(e.get("time"))
        when = big + ("–" + small.replace("until ", "") if small and small != "see event page" else "")
        who = host_label(e.get("host"))
        lines.append("• %s: %s, %s%s" % (when, re.sub(r"\s+", " ", e.get("title", "")).strip(),
                                          place(e.get("loc")).replace(" · ", ", "),
                                          (" (%s)" % who) if who else ""))
    towns = sorted({t for e in games for t in TOWNS if t.lower() in (e.get("loc") or "").lower()} - {"Columbus"})
    tags = ["#columbusmahjong", "#mahjong", "#mahj", "#americanmahjong", "#columbusohio", "#cbus"] + \
           ["#" + re.sub(r"\W", "", t).lower() + ("" if t in ("Upper Arlington",) else "ohio") for t in towns]
    lines += ["", "Times and seats change, so check the host's page before you go. "
              "Full calendar and sign-up links: cbusmahjong.com (link in bio).", "",
              "Hosting a game in Central Ohio? List it free on the site.", "", " ".join(tags[:15])]
    open(os.path.join(out, "caption.txt"), "w", encoding="utf-8").write("\n".join(lines) + "\n")

    untagged = sorted({e.get("host") for e in games if e.get("host") and e.get("host") not in HANDLES})
    print("Made %d slides for %s – %s (%d games) in %s" % (len(bodies), monday, sunday, n, out))
    if untagged:
        print("No Instagram handle on file (shown by name only): " + ", ".join(untagged))
    return out


def main():
    day = datetime.date.today()
    tag = sys.argv[sys.argv.index("--tag") + 1] if "--tag" in sys.argv else None
    if "--from" in sys.argv and "--to" in sys.argv:
        a = datetime.date.fromisoformat(sys.argv[sys.argv.index("--from") + 1])
        b = datetime.date.fromisoformat(sys.argv[sys.argv.index("--to") + 1])
        return build(a, b, tag or "Coming up at the table")
    if "--week" in sys.argv:
        day = datetime.date.fromisoformat(sys.argv[sys.argv.index("--week") + 1])
    elif day.weekday() == 6:
        # Run on a Sunday, it posts the coming Mon–Sun so Monday's games get a day's notice.
        day += datetime.timedelta(days=1)
    build(day - datetime.timedelta(days=day.weekday()))


if __name__ == "__main__":
    main()
