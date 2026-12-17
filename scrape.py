#!/usr/bin/env python3
"""
scrape.py: weekly event scraper for the CBUS Mahj Calendar (cbusmahjong.com).

Pulls upcoming (~3 months) Central Ohio mahjong events, normalizes them into the
events.json shape, classifies each by type, dedupes against events.json, and
writes the merged list back. Same rules as the CBus Tech Calendar scraper:

  * Each source runs in its own try/except. A failing source is SKIPPED and
    logged; it can never wipe the calendar.
  * Hand-entered events (from Lauren's Instagram screenshots, `_source: manual`)
    and hand-edited fields are PRESERVED. A scrape only fills gaps.
  * Past events are kept (the page greys them out).
  * We don't fight bot walls. Sites behind a bot check (Columbus Mahjong
    Society today) stay in recurring.json as "check their calendar" cards.

Sources (all plain HTTP, stdlib only, nothing to install):
  eventbrite   Eventbrite search "mahjong" near Columbus (schema.org JSON-LD)
  cms          Columbus Mahjong Society (Wix event sitemap + JSON-LD)
  poppypair    The Poppy Pair (Squarespace shop pages; Ohio classes only)
  libnet:*     Library calendars on the Communico/LibNet platform (JSON API)
  submissions  Approved organizer submissions from the Google Apps Script feed

Usage:
    python3 scrape.py                 # fetch, merge, write events.json
    python3 scrape.py --dry-run       # fetch + report, write nothing
    python3 scrape.py --only eventbrite
"""
import datetime
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
EVENTS_JSON = os.path.join(HERE, "events.json")
CONFIG_JSON = os.path.join(HERE, "config.json")

TODAY = datetime.date.today()
HORIZON = TODAY + datetime.timedelta(days=95)
UA = ("Mozilla/5.0 (compatible; CBusMahjBot/1.0; +https://cbusmahjong.com) "
      "weekly community mahjong calendar")

# Columbus metro (~45 min). Cincinnati/Dayton-area towns that show up in
# Eventbrite's "near Columbus" results (Mason, Loveland…) are dropped.
METRO = [
    "columbus", "dublin", "worthington", "westerville", "hilliard", "powell",
    "new albany", "gahanna", "grove city", "upper arlington", "marysville",
    "delaware", "lewis center", "reynoldsburg", "bexley", "grandview",
    "clintonville", "short north", "italian village", "german village",
    "polaris", "easton", "plain city", "pickerington", "canal winchester",
    "groveport", "sunbury", "galena", "pataskala", "granville", "newark",
    "london", "circleville", "lancaster", "obetz", "whitehall", "blacklick",
    "raymond", "ostrander", "johnstown", "central ohio",
]

# Type classification. Order matters: first match wins.
TYPE_RULES = [
    ("tourney", ["tournament", "league", "competition", "championship"]),
    ("guided",  ["guided play", "guided"]),
    ("lesson",  ["101", "102", "201", "lesson", "class", "learn", "beginner",
                 "intro to", "introduction", "workshop", "how to play", "series"]),
    ("open",    ["open play", "open mahj", "meetup", "mahjong group", "drop-in",
                 "drop in", "play night", "game night", "weekly play"]),
]


def classify(title, desc=""):
    """Title decides first (a "102" class whose blurb mentions guided play is
    still a class); the description is only a fallback."""
    for text in (title.lower(), (desc or "").lower()):
        for typ, kws in TYPE_RULES:
            if any(k in text for k in kws):
                return typ
    return "social"


def is_mahjong(title, desc=""):
    return re.search(r"mah[\s-]?j", (title + " " + (desc or "")).lower()) is not None


def in_metro(loc):
    loc = (loc or "").lower()
    if not loc:
        return True  # unknown location: include, Lauren can cull
    return any(c in loc for c in METRO)


def norm_title(t):
    t = re.sub(r"[^a-z0-9 ]", " ", (t or "").lower())
    return " ".join(w for w in t.split() if w not in {"the", "a", "at", "with", "and", "of"})


def norm_key(title, date):
    return date + "|" + norm_title(title)[:40]


def fetch(url, timeout=25, accept="text/html,application/xhtml+xml,application/xml;q=0.9,application/json,*/*;q=0.8"):
    # Normal browser-style Accept headers (with our honest bot User-Agent):
    # some Wix/Cloudflare sites show a "Checking your request" page without them.
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept,
                                               "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def clean(s, n=400):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def fmt_hm(h, m):
    ap = "am" if h < 12 else "pm"
    h12 = h % 12 or 12
    return "%d:%02d%s" % (h12, m, ap) if m else "%d%s" % (h12, ap)


def cost_from_text(text):
    t = (text or "").lower()
    if re.search(r"\bfree\b", t):
        return "Free"
    m = re.search(r"\$\s?(\d+(?:\.\d{2})?)", t)
    return ("$" + m.group(1)) if m else ""


# ---------------------------------------------------------------------------
# Sources
# ---------------------------------------------------------------------------
def eventbrite_details(url, date):
    """Search results give date only and no organizer; the event page's
    JSON-LD has the time and who's running it. Returns (time, organizer)."""
    try:
        page = fetch(url)
    except Exception:  # noqa: BLE001
        return "", ""
    org = ""
    o = re.search(r'"organizer"\s*:\s*\{[^{}]*?"name"\s*:\s*"([^"]+)"', page)
    if o:
        org = clean(json.loads('"%s"' % o.group(1)), 80)
    m = re.search(r'"startDate"\s*:\s*"(\d{4}-\d\d-\d\dT(\d\d):(\d\d))', page)
    if not m or m.group(1)[:10] != date:
        return "", org
    t = fmt_hm(int(m.group(2)), int(m.group(3)))
    e = re.search(r'"endDate"\s*:\s*"(\d{4}-\d\d-\d\d)T(\d\d):(\d\d)', page)
    if e and e.group(1) == date:
        t += " – " + fmt_hm(int(e.group(2)), int(e.group(3)))
    return t, org


def src_eventbrite():
    """Eventbrite search results carry a schema.org ItemList of Events."""
    out, seen = [], set()
    for page in (1, 2, 3):
        url = "https://www.eventbrite.com/d/oh--columbus/mahjong/?page=%d" % page
        try:
            page_html = fetch(url)
        except urllib.error.HTTPError as e:
            if page == 1:
                raise
            break
        found = 0
        for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', page_html, re.S):
            try:
                data = json.loads(m.group(1))
            except ValueError:
                continue
            items = data.get("itemListElement") if isinstance(data, dict) else None
            for it in items or []:
                ev = it.get("item", it) if isinstance(it, dict) else None
                if not isinstance(ev, dict) or not ev.get("startDate"):
                    continue
                name = clean(ev.get("name"), 140)
                desc = clean(ev.get("description"), 300)
                if not is_mahjong(name, desc):
                    continue
                loc = ev.get("location") or {}
                addr = loc.get("address") or {}
                if isinstance(addr, dict):
                    town = addr.get("addressLocality") or ""
                    street = addr.get("streetAddress") or ""
                else:
                    town, street = "", str(addr)
                venue = clean(loc.get("name"), 80)
                if re.match(r"\d", venue):  # venue "name" is just the street again
                    venue = ""
                loc_txt = ", ".join(x for x in [venue, street, town] if x)
                if not in_metro(loc_txt + " " + town):
                    continue
                date = ev["startDate"][:10]
                time = "See event page"
                if "T" in ev["startDate"]:
                    hh, mm = int(ev["startDate"][11:13]), int(ev["startDate"][14:16])
                    time = fmt_hm(hh, mm)
                    if ev.get("endDate", "")[:10] == date and "T" in ev.get("endDate", ""):
                        time += " – " + fmt_hm(int(ev["endDate"][11:13]), int(ev["endDate"][14:16]))
                u = (ev.get("url") or "").split("?")[0]
                k = (date, u)
                if k in seen:
                    continue
                seen.add(k)
                found += 1
                page_time, page_org = eventbrite_details(u, date) if u else ("", "")
                if time == "See event page" and page_time:
                    time = page_time
                org = ev.get("organizer") or {}
                if not (isinstance(org, dict) and org.get("name")) and page_org:
                    org = {"name": page_org}
                out.append({
                    "date": date, "title": name, "type": classify(name, desc),
                    "time": time, "loc": loc_txt, "desc": desc, "url": u,
                    "cost": cost_from_text(name + " " + desc),
                    "host": clean(org.get("name"), 80) if isinstance(org, dict) and org.get("name") else "",
                    "via": "Eventbrite", "_source": "eventbrite",
                })
        if not found:
            break
    return out


# Library systems on Communico/LibNet in the metro (checked Nov 2026).
LIBNET = {  # subdomain: (system name, home town)
    "yourcl": ("Community Library", "Sunbury"),
    "delawarelibrary": ("Delaware County District Library", "Delaware"),
    "ualibrary": ("Upper Arlington Public Library", "Upper Arlington"),
    "ghpl": ("Grandview Heights Public Library", "Grandview Heights"),
    "plaincitylib": ("Plain City Public Library", "Plain City"),
    "pickeringtonlibrary": ("Pickerington Public Library", "Pickerington"),
    "marysvillelib": ("Marysville Public Library", "Marysville"),
}


def src_libnet(sub):
    req = {"private": False, "date": TODAY.isoformat(), "days": 95, "locations": [],
           "ages": [], "types": [], "search": "mahjong"}
    url = "https://%s.libnet.info/eeventcaldata?event_type=0&req=%s" % (
        sub, urllib.parse.quote(json.dumps(req)))
    data = json.loads(fetch(url, accept="application/json"))
    out = []
    for e in data or []:
        title = clean(e.get("title"), 140)
        desc = clean(e.get("long_description") or e.get("description"), 300)
        if not is_mahjong(title, desc):
            continue
        start = e.get("event_start") or e.get("raw_start_time") or ""
        if len(start) < 10:
            continue
        system, town = LIBNET[sub]
        branch = e.get("location") or e.get("library") or system
        if system.split()[0] not in branch:
            branch = "%s (%s)" % (branch, system)
        branch += ", " + town
        room = clean(e.get("room") or "", 60) if isinstance(e.get("room"), str) else ""
        typ = classify(title, desc)
        if typ == "social":
            typ = "open"  # library mahjong groups are open play unless they say class
        out.append({
            "date": start[:10], "title": title, "type": typ,
            "time": (e.get("time_string") or "See event page").replace(" - ", " – "),
            "loc": branch + (" · " + room if room else ""),
            "desc": desc, "cost": "Free", "free": True,
            "url": "https://%s.libnet.info/event/%s" % (sub, e.get("id")),
            "host": system, "via": system + " calendar", "_source": "libnet",
        })
    return out


def src_submissions():
    """Approved submissions from the Apps Script feed (see apps-script/)."""
    cfg = json.load(open(CONFIG_JSON)) if os.path.exists(CONFIG_JSON) else {}
    feed = os.environ.get("SUBMISSIONS_FEED") or cfg.get("submissions_feed")
    if not feed:
        return []
    rows = json.loads(fetch(feed, accept="application/json"))
    out = []
    for r in rows.get("events", []) if isinstance(rows, dict) else rows:
        if not r.get("date") or not r.get("title"):
            continue
        out.append({
            "date": r["date"][:10], "title": clean(r["title"], 140),
            "type": r.get("type") if r.get("type") in ("open", "lesson", "guided", "tourney", "social") else classify(r["title"], r.get("desc", "")),
            "time": clean(r.get("time"), 40) or "See event page",
            "loc": clean(", ".join(x for x in [r.get("venue", ""), r.get("address", "")] if x), 140),
            "desc": clean(r.get("desc"), 400), "cost": clean(r.get("cost"), 60),
            "level": clean(r.get("level"), 40), "host": clean(r.get("host"), 80),
            "url": r.get("url", "") if re.match(r"https?://", r.get("url", "")) else "",
            "via": "Submitted by the host", "_source": "submission", "_sid": r.get("id", ""),
        })
    return out


def src_cms():
    """Columbus Mahjong Society (Wix). Its event sitemap lists every event page,
    and each page carries schema.org Event JSON-LD (time, venue, full address,
    prices). robots.txt allows crawling; we fetch politely, a second apart."""
    import time
    base = "https://www.columbusmahjongsociety.com"
    sm = fetch(base + "/event-pages-sitemap.xml")
    if "Checking Your Request" in sm:
        raise RuntimeError("bot check page")
    urls = []
    for m in re.finditer(r"<url>\s*<loc>([^<]+/event-details/[^<]+)</loc>\s*<lastmod>(\d{4}-\d\d-\d\d)", sm):
        # skip pages untouched for 6+ months: those events are long over
        if datetime.date.fromisoformat(m.group(2)) >= TODAY - datetime.timedelta(days=180):
            urls.append(html.unescape(m.group(1)))
    out = []
    for u in urls[:60]:
        time.sleep(1)
        try:
            page = fetch(u)
        except Exception:  # noqa: BLE001 — one bad page shouldn't drop the rest
            continue
        for m in re.finditer(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S):
            try:
                ev = json.loads(m.group(1))
            except ValueError:
                continue
            if not isinstance(ev, dict) or ev.get("@type") != "Event" or not ev.get("startDate"):
                continue
            if "Cancelled" in str(ev.get("eventStatus", "")):
                continue
            st, en = ev["startDate"], ev.get("endDate", "")
            date = st[:10]
            time_txt = "See event page"
            if "T" in st:
                time_txt = fmt_hm(int(st[11:13]), int(st[14:16]))
                if en[:10] == date and "T" in en:
                    time_txt += " – " + fmt_hm(int(en[11:13]), int(en[14:16]))
            loc = ev.get("location") or {}
            addr = loc.get("address") if isinstance(loc, dict) else ""
            if isinstance(addr, dict):
                addr = ", ".join(x for x in [addr.get("streetAddress"), addr.get("addressLocality")] if x)
            venue = clean(loc.get("name"), 80) if isinstance(loc, dict) else ""
            loc_txt = ", ".join(x for x in [venue, clean(addr, 120)] if x)
            offers = ev.get("offers") or {}
            lo, hi = offers.get("lowPrice") or offers.get("price"), offers.get("highPrice")
            if lo is not None and float(lo or 0) == 0 and not hi:
                cost = "Free"
            elif lo:
                # Their listed prices include a 2.5% booking fee ($15 -> $15.38).
                # Show the ticket price the society advertises (Lauren, 2026-12-07).
                def nofee(p):
                    p = float(p) / 1.025
                    return round(p) if abs(p - round(p)) < 0.02 else round(p, 2)
                cost = "$%g" % nofee(lo) + ("–$%g" % nofee(hi) if hi and float(hi) != float(lo) else "")
            else:
                cost = ""
            name = clean(html.unescape(ev.get("name", "")), 140)
            if not cost and re.search(r"\bfree\b", name, re.I):
                cost = "Free"
            desc = clean(html.unescape(ev.get("description", "")), 300)
            base = {"date": date, "title": name, "type": classify(name, desc),
                    "time": time_txt, "loc": loc_txt, "desc": desc, "url": u,
                    "cost": cost, "free": cost == "Free",
                    "host": "Columbus Mahjong Society", "via": "Columbus Mahjong Society website",
                    "_source": "cms"}
            # One event card often sells two different games (e.g. a Mahj 101
            # lesson + Open Play, or Mahj 101 on Dec 10 and Mahj 102 on Dec 11),
            # each with its own ticket and price. List each as its own game.
            tickets = cms_tickets(page)
            parts = cms_split(base, tickets, st, en, venue)
            if parts:
                out.extend(parts)
                continue
            if tickets:  # ticket prices are pre-fee, so prefer them
                if all(t["free"] for t in tickets):
                    base["cost"] = "Free"
                else:
                    amts = [t["amount"] for t in tickets if t["amount"] is not None and not t["free"]]
                    if amts:
                        base["cost"] = money(min(amts), max(amts))
                base["free"] = base["cost"] == "Free"
            if en[:10] and en[:10] != date:
                base["desc"] = (desc + " " if desc else "") + "Runs %s to %s; see the event page." % (date, en[:10])
            out.append(base)
    return out


MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def cms_tickets(page):
    """The Wix event page embeds its ticket types as JSON: "tickets":[{name,
    price:{amount}, free, ...}]. Prices there are before the booking fee."""
    i = page.find('"tickets":[{')
    if i < 0:
        return []
    try:
        tickets, _ = json.JSONDecoder().raw_decode(page, i + len('"tickets":'))
    except ValueError:
        return []
    out = []
    for t in tickets if isinstance(tickets, list) else []:
        if not isinstance(t, dict) or not t.get("name"):
            continue
        amt = (t.get("price") or {}).get("amount")
        try:
            amt = float(amt) if amt not in (None, "") else None
        except ValueError:
            amt = None
        out.append({"name": clean(html.unescape(t["name"]), 100),
                    "free": bool(t.get("free")) or amt == 0, "amount": amt})
    return out


def money(lo, hi):
    if lo is None:
        return ""
    return "$%g" % lo + ("–$%g" % hi if hi is not None and hi != lo else "")


def cms_split(base, tickets, st, en, venue):
    """Turn one event card into one game per (date, kind of game) its tickets
    sell. Returns [] when the card is really a single game."""
    if len(tickets) < 2:
        return []
    year, mon = int(st[:4]), int(st[5:7])

    def ticket_date(name):
        m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b(?!\s*(?:&|and|-|–)\s*\d)", name, re.I)
        if not m:
            return base["date"]
        mo, d = MONTHS[m.group(1).lower()[:3]], int(m.group(2))
        y = year + 1 if mo < mon else year
        try:
            return datetime.date(y, mo, d).isoformat()
        except ValueError:
            return base["date"]

    # A combo ticket ("Mahj 101 & 102", "Mahj 101 and Open Play") is a bundle
    # of the others, not its own game.
    singles, bundles = [], []
    for t in tickets:
        (bundles if re.search(r"&|\band\b|\+", t["name"]) else singles).append(t)
    groups = {}
    for t in singles:
        label = re.sub(r"\(.*?\)|\bonly\b", " ", t["name"], flags=re.I)
        label = re.sub(r"\s+", " ", label).strip(" -–:")
        key = (ticket_date(t["name"]), classify(label))
        groups.setdefault(key, {"labels": [], "tickets": []})
        groups[key]["labels"].append(label)
        groups[key]["tickets"].append(t)
    if len(groups) < 2:
        return []
    multi_day = en[:10] and en[:10] != st[:10]
    daily = base["time"]
    if multi_day and "T" in st and "T" in en:
        daily = fmt_hm(int(st[11:13]), int(st[14:16])) + " – " + fmt_hm(int(en[11:13]), int(en[14:16]))
    bundle_note = " ".join("%s: %s." % (b["name"], "Free" if b["free"] else money(b["amount"], None))
                           for b in bundles)
    parts = []
    for (d, typ), g in sorted(groups.items()):
        ts = g["tickets"]
        if all(t["free"] for t in ts):
            cost = "Free"
        else:
            amts = [t["amount"] for t in ts if t["amount"] is not None and not t["free"]]
            cost = money(min(amts), max(amts)) if amts else ""
        label = g["labels"][0]
        title = label  # the venue shows on its own line everywhere
        desc = base["desc"]
        if bundle_note:
            desc = (desc + " " if desc else "") + "Bundle: " + bundle_note
        anchor = re.sub(r"[^a-z0-9]+", "-", (label + " " + d).lower()).strip("-")
        parts.append(dict(base, date=d, title=clean(title, 140), type=typ,
                          time=daily if multi_day else base["time"], desc=clean(desc, 400),
                          url=base["url"] + "#" + anchor, cost=cost, free=cost == "Free"))
    return parts


def src_poppypair():
    """The Poppy Pair (Squarespace). Each class is a shop product: the list page
    links to them, and each page spells out date, time, address and price. They
    also teach in West Virginia, so only Ohio metro classes are kept. Their
    robots.txt disallows ?format=json, so we read the normal pages."""
    import time
    base = "https://www.thepoppypair.com"
    slugs = sorted(set(re.findall(r"/gather/p/([\w-]+)", fetch(base + "/gather"))))
    if not slugs:
        raise RuntimeError("no class links found (page layout changed?)")
    out = []
    for slug in slugs:
        if re.search(r"gift-card|at-sea|(^|-)wv(-|$)", slug):
            continue
        time.sleep(1)
        u = base + "/gather/p/" + slug
        try:
            page = fetch(u)
        except Exception:  # noqa: BLE001 — one bad page shouldn't drop the rest
            continue
        prod = {}
        for m in re.finditer(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S):
            try:
                d = json.loads(m.group(1))
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("@type") == "Product":
                prod = d
        text = clean(re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S), 10 ** 6)
        # The breadcrumb "The Gathering Place › <product name> Image 1 of 1"
        nm = re.search(r"The Gathering Place › (.{3,140}?) Image \d+ of \d+", text)
        dm = re.search(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? (\d{1,2}), (20\d\d)\b", text[nm.end():] if nm else "")
        if not prod or not nm or not dm:
            continue
        body = text[nm.end():]
        date = datetime.date(int(dm.group(3)), MONTHS[dm.group(1).lower()], int(dm.group(2))).isoformat()
        after = body[dm.end():dm.end() + 200]
        tm = re.search(r"(\d{1,2})(?::(\d\d))?\s*([ap])?\.?(?:m\.?)?\s*[–-]\s*(\d{1,2})(?::(\d\d))?\s*([ap])\.?m\b\.?", after, re.I)
        when = "See event page"
        if tm:
            def h24(h, ap):
                return int(h) % 12 + (12 if ap.lower() == "p" else 0)
            when = fmt_hm(h24(tm.group(1), tm.group(3) or tm.group(6)), int(tm.group(2) or 0)) + " – " + \
                fmt_hm(h24(tm.group(4), tm.group(6)), int(tm.group(5) or 0))
            after = after[tm.end():]
        where = after.split("$")[0].strip(" |")
        om = re.search(r"\b(?:OH|Ohio)\b(?: \d{5})?", where)
        if not om or not in_metro(where[:om.end()]):
            continue
        # "Venue 3946 Broadway Grove City, OH 43123" -> commas between the parts
        where = where[:om.end()].replace(" • ", ", ")
        where = re.sub(r"(?<=[^\d,]) (?=\d+ [A-Z])", ", ", where, count=1)
        where = re.sub(r"(?<=[a-z.]) (?=(?:%s), (?:OH|Ohio))" % "|".join(METRO), ", ", where, flags=re.I)
        # "2027-03-10 - Mahj 101 - Grove City Brewing Co." -> "Mahj 101"
        parts = [x.strip() for x in re.split(r"\s+[-–—]\s+", nm.group(1))]
        parts = [x for x in parts if x and not re.match(r"20\d\d-\d\d-\d\d$", x)]
        title = parts[0] if parts else nm.group(1)
        desc = clean(prod.get("description"), 300)
        if re.match(r"[\w ]+, (OH|Ohio)$", where):  # town only: the blurb names the venue
            vm = re.search(r" at ([A-Z][^,]{3,60}?) (?:on|in) ", desc)
            where = (vm.group(1) + ", " if vm else "") + where
        offer = prod.get("offers") or {}
        price = offer.get("price") if isinstance(offer, dict) else None
        out.append({
            "date": date, "title": clean(title, 140), "type": classify(title, desc),
            "time": when, "loc": clean(where, 140), "desc": desc, "url": u,
            "cost": "$%g" % float(price) if price else "", "host": "The Poppy Pair",
            "via": "The Poppy Pair website", "_source": "poppypair",
        })
    return out


SOURCES = {"eventbrite": ("Eventbrite", src_eventbrite),
           "cms": ("Columbus Mahjong Society", src_cms),
           "submissions": ("Organizer submissions", src_submissions),
           # after submissions, so a host's own wording wins for the same class
           "poppypair": ("The Poppy Pair", src_poppypair)}
for _sub, (_label, _town) in LIBNET.items():
    SOURCES["libnet:" + _sub] = (_label, (lambda s: (lambda: src_libnet(s)))(_sub))


# ---------------------------------------------------------------------------
# Merge
# ---------------------------------------------------------------------------
# Known Columbus mahj groups. When one is named in a listing's title or
# description, it's the group running the game, even if a venue or library
# posted it (e.g. Community Library lists North Columbus Mahjong Meetup).
KNOWN_GROUPS = [
    "North Columbus Mahjong Meetup", "Cap City Mahj", "Columbus Mahjong Society",
    "Columbus Mahjong Social", "Let's Get Mahj'd", "The Poppy Pair",
]


def facilitator(ev):
    if ev.get("_source") == "submission":
        return ev.get("host", "")
    text = (ev.get("title", "") + " " + ev.get("desc", "")).replace("’", "'")
    for g in KNOWN_GROUPS:
        if g.lower() in text.lower():
            return g
    m = re.search(r"\bwith ([A-Z][\w'’&. ]{2,40})$", ev.get("title", ""))
    if m:
        return m.group(1).strip()
    return ev.get("host", "")


def within_window(ev):
    try:
        d = datetime.date.fromisoformat(ev["date"])
    except (KeyError, ValueError):
        return False
    return TODAY <= d <= HORIZON


def same_event(a, b):
    """Two organizers sometimes list one event (venue + teacher both post it).
    Same date + same street number + 3 shared title/venue words = duplicate."""
    if a.get("date") != b.get("date"):
        return False
    # One source listing two things at one venue is two events (e.g. paid Guided
    # Play and Free Open Play at Otie's, same night), not a duplicate.
    if a.get("_source") and a.get("_source") == b.get("_source") and a.get("url") != b.get("url"):
        return False
    na = re.match(r"\D*?(\d+)", a.get("loc", "") or "")
    nb = re.match(r"\D*?(\d+)", b.get("loc", "") or "")
    if not (na and nb and na.group(1) == nb.group(1)):
        return False
    wa = set(norm_title(a.get("title", "") + " " + a.get("loc", "")).split())
    wb = set(norm_title(b.get("title", "") + " " + b.get("loc", "")).split())
    return len(wa & wb) >= 4


def merge(existing, scraped):
    by_key = {norm_key(e.get("title", ""), e.get("date", "")): e for e in existing}
    by_url = {(e.get("date"), e.get("url")): e for e in existing if e.get("url")}
    by_sid = {e.get("_sid"): e for e in existing if e.get("_sid")}
    added, filled = [], []
    for s in scraped:
        cur = (by_sid.get(s.get("_sid")) if s.get("_sid") else None) \
            or by_url.get((s["date"], s.get("url"))) \
            or by_key.get(norm_key(s["title"], s["date"])) \
            or next((e for e in existing if same_event(e, s)), None)
        if cur:
            for f in ("url", "cost", "time", "desc", "host", "level", "via"):
                if not cur.get(f) and s.get(f):
                    cur[f] = s[f]
                    filled.append(cur)
            continue
        s["_added"] = TODAY.isoformat()
        existing.append(s)
        by_key[norm_key(s["title"], s["date"])] = s
        if s.get("url"):
            by_url[(s["date"], s["url"])] = s
        added.append(s)
    return added, filled


def main():
    dry = "--dry-run" in sys.argv
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    existing = json.load(open(EVENTS_JSON, encoding="utf-8")) if os.path.exists(EVENTS_JSON) else []
    before = len(existing)

    scraped, report = [], []
    for key, (label, fn) in SOURCES.items():
        if only and key != only:
            continue
        try:
            evs = [e for e in (fn() or []) if within_window(e)]
            for e in evs:
                e["host"] = facilitator(e)
            scraped.extend(evs)
            report.append("  OK    %-36s %2d upcoming" % (label, len(evs)))
        except urllib.error.HTTPError as e:
            report.append("  SKIP  %-36s HTTP %s" % (label, e.code))
        except urllib.error.URLError as e:
            report.append("  SKIP  %-36s network: %s" % (label, e.reason))
        except Exception as e:  # noqa: BLE001 — never let one source kill the run
            report.append("  SKIP  %-36s %s: %s" % (label, type(e).__name__, str(e)[:80]))

    added, filled = merge(existing, scraped)
    print("scrape %s (window to %s)" % (TODAY, HORIZON))
    print("\n".join(report))
    print("  scraped: %d  new: %d  gap-filled: %d" % (len(scraped), len(added), len(filled)))
    for a in added:
        print("     + %s  %-50s (%s)" % (a["date"], a["title"][:50], a["type"]))
    if dry:
        print("  DRY RUN: events.json not written")
        return
    existing.sort(key=lambda e: (e.get("date", ""), e.get("title", "")))
    with open(EVENTS_JSON, "w", encoding="utf-8") as f:
        json.dump(existing, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("  wrote events.json (%d → %d)" % (before, len(existing)))


if __name__ == "__main__":
    main()
