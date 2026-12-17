# CBUS Mahj Calendar: runbook

Live at **https://cbusmahjong.com** (GitHub Pages; `CNAME` file in repo).
Built from the CBus Tech Calendar pattern, but it refreshes on **GitHub Actions**
(free) instead of a Claude routine.

## How it works
| Piece | File | What it does |
|---|---|---|
| Page | `index.html` | Self-contained page. Event data is baked in by `build.py`. |
| Data | `events.json` | Dated games (scraped, submitted, or added by hand). |
| Standing games | `recurring.json` | "Your regular table" cards. Add `"days":[2]` (0=Sun…6=Sat) + `"time"` + `"loc"` to also show it on the calendar every week. Use only for verified schedules. |
| Scraper | `scrape.py` | Eventbrite + 7 library calendars + approved submissions. Never deletes; keeps hand edits. |
| Build | `build.py` | Writes data, JSON-LD (SEO), refreshed date and sitemap into the page. |
| Refresh | `.github/workflows/refresh.yml` | Mondays 6:17am ET: scrape, build, commit if changed. Actions tab → "Run workflow" to refresh now. |
| Instagram post | `make_carousel.py` | Builds the weekly "This week at the table" carousel (1080x1350 PNGs + caption) into `social/<monday>/` (git-ignored). The Sunday scheduled task posts the coming Mon–Sun to @cbusmahjong (hosts named in the caption, no @tags) and notifies Lauren with the link; it holds the post and sends the draft if a slide looks wrong. Run by the Sunday scheduled task, or `python3 make_carousel.py --week YYYY-MM-DD`. Add confirmed Instagram handles to `HANDLES`. |
| Inbox | `apps-script/Code.gs` | Form → Google Sheet → approve/reject emails. Setup: `apps-script/SETUP.md`. |

## Lauren's Instagram screenshots
Send the screenshot to Claude: "add this to the mahj calendar." Claude adds it to
`events.json` with `"_source": "manual"`, runs `build.py`, and commits.
Manual entries are never overwritten by the scraper.

## Sources (checked 2026-11-27)
- Eventbrite search "mahjong" near Columbus (Cincinnati-area results are filtered out)
- LibNet library calendars: Community Library (Sunbury), Delaware County, Upper Arlington,
  Grandview Heights, Plain City, Pickerington, Marysville
- Columbus Mahjong Society: event sitemap + JSON-LD on each event page. One event card often sells two games (e.g. Mahj 101 + Open Play, or 101 on one date and 102 on another): the scraper reads the page's ticket list and lists each (date, kind of game) as its own game at its pre-fee ticket price; combo tickets are noted as bundles (needs normal Accept headers; if their bot check ever blocks us, the source is skipped and logged).
- The Poppy Pair (added 2026-12-17, from their submissions): each class is a shop page on thepoppypair.com/gather. Only Ohio classes are kept (they also teach in West Virginia). Their robots.txt rules out `?format=json`, so the scraper reads the normal pages.
- **Not scrapable:**
  Instagram, Facebook groups. These are cards in `recurring.json` + screenshots.
- Columbus Metropolitan Library, Worthington and Westerville libraries are on other
  platforms and not wired up yet.
- **Adding a new group as a source?** Also add its card to `recurring.json` ("Your regular table").
  Those cards are hand-kept; the scraper never creates them.

## Gotchas
- Un-approving a game after it's on the site: change the sheet row's status, then
  ask Claude to delete it from `events.json` (the scraper only adds, never removes).
- The JCC "Sun & Thu 10am" schedule comes from a third-party directory, so it's shown
  as a card with "confirm with host" and isn't put on the calendar.
