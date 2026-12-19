"""Rebuild the photo gallery (gallery.html) from the shared Google Drive folder.

One photo = one event (like a group-site gallery: a picture and what it was).
Drive folder layout (anyone-with-link, no API key needed):
    Gallery/
        2026-11 實驗室聚餐 | Group dinner.jpg   -> event "實驗室聚餐" / "Group dinner", Nov 2026
        2025-03-08 化學年會 | Chemistry Meeting/ -> one event with several photos
            a.jpg, b.heic, cover.jpg ...      -> "cover…" / "封面…" is the card picture
        _drafts/                                 -> anything starting with "_" is skipped
Name = "[date] 中文 | English" (English optional); "_" inside a title reads as " · ". The date in the name wins; otherwise the
photo's own EXIF date is used. Camera names (IMG_1234 ...) give an untitled event.

For each new photo: download, rotate upright, shrink to webp (large + thumbnail) and DROP ALL
METADATA (EXIF, GPS), so nothing about where a photo was taken reaches the site. Results go to
images/gallery/<drive id>.webp and <drive id>_t.webp; tools/gallery.json remembers what was
processed so later runs only fetch new photos. Photos removed from Drive are removed here too.
An event whose date falls in a trip on the Travel Map (or matches a video's date) links to it.

Usage:  python tools/update_gallery.py
"""
import json
from difflib import SequenceMatcher
import re
from datetime import date
import sys
import tempfile
from pathlib import Path

import gdown
import os
from PIL import Image, ImageOps

try:   # iPhone photos
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

FOLDER = "1gvKqrPBq_145e2zQhaQ-xMj2NNVDB_Os"
ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "gallery.html"
LIFE = ROOT / "life.html"   # travel-map data, to link an event to its videos
OUT = ROOT / "images" / "gallery"
STATE = ROOT / "tools" / "gallery.json"
TITLES_EN = ROOT / "tools" / "gallery_titles.json"   # Chinese title -> English, for files named without "| English"
CJK = re.compile(r"[\u3400-\u9fff]")
TODAY = date.today().isoformat()
YEAR_FOLDER = re.compile(r"^(19|20)\d{2}$")   # a Drive folder "2017" only sorts photos by year
DAILY_NAME = re.compile(r"^(日常|daily)", re.I)   # a file named "2017-03-02_日常_1.jpg" is a daily photo   # (main() uses "date" as a variable name)
EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tif", ".tiff"}
BIG, THUMB = 1800, 520   # long edge, px
COVER = re.compile(r"^\s*(cover|封面)", re.I)   # the event card / carousel picture of a folder
CAMERA_NAME = re.compile(r"^(IMG|DSC|DSCN|DSCF|PXL|MVIMG|P|DJI|GOPR|Screenshot)?[_\-\s]?\d[\d_\-\s.]*(~\d+)?$", re.I)


SEQ_SUFFIX = re.compile(r"[\s_\-]+\d{1,3}$")   # "嘉義教育旅行_8" -> "嘉義教育旅行"


def _days(a, b):
    try:
        return abs((date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days)
    except ValueError:
        return 999


DATE_IN_NAME = re.compile(r"^\s*((?:19|20)\d{2})(?:[-_.]?(\d{2}))?(?:[-_.]?(\d{2}))?(?=[\s_\-]|$)[\s_\-]*")


def title_of(name):
    """'2026-11 實驗室聚餐 | Group dinner' -> ('2026-11', {'zh': '實驗室聚餐', 'en': 'Group dinner'})"""
    if CAMERA_NAME.match(name):
        return "", None
    m = DATE_IN_NAME.match(name)
    date = "-".join(x for x in m.groups() if x) if m else ""
    rest = name[m.end():] if m else name
    zh, _, en = rest.partition("|")
    zh, en = (re.sub(r"\s*_+\s*", " · ", x.strip(" _-")) for x in (zh, en))   # "Thanksgiving_Lake Tahoe" -> "Thanksgiving · Lake Tahoe"
    if not zh and not en:
        return date, None
    return date, {"zh": zh or en, "en": en or zh}


GRADE = re.compile(r"^(?:(?:國|高|大|碩|博)[一二三四五六](?:上|下)?(?:暑假|寒假)?|(?:國|高|大|碩|博)?(?:暑假|寒假)|畢業暑假)$")


SCHOOL_YEAR = re.compile(r"^\s*((?:19|20)\d{2})\s*[-–~]\s*(?:19|20)\d{2}(?=[\s_\-]|$)[\s_\-]*")


def name_date(stem):
    """Date at the start of a name -> ('2017-09-03' / '2017-09' / '2017', rest of the name).
    A school year '2016-2017' counts as its first year; impossible months / days are dropped."""
    m = SCHOOL_YEAR.match(stem)
    if m:
        return m.group(1), stem[m.end():]
    m = DATE_IN_NAME.match(stem)
    if not m:
        return "", stem
    y, mo, dd = m.groups()
    if mo and not 1 <= int(mo) <= 12:
        mo = dd = None
    if dd and not 1 <= int(dd) <= 31:
        dd = None
    return "-".join(x for x in (y, mo, dd) if x), stem[m.end():]


def parse_name(stem):
    """'2020-08-12_大一暑假_JU遊_海邊日出' -> ('2020-08-12', 'JU遊', '海邊日出', '大').
    The school-year word (大一暑假, 高三, 畢業暑假 ...) is not shown; it only tells the school stage
    (國 / 高 / 大) for photos dated by year alone. The next part is the event, the rest describes the
    photo, and a trailing number (_2) only keeps names unique. Without a school-year word the first
    part is the event ('2017-09_台南教育旅行_水晶教堂'); '中文 | English' names keep the older rule."""
    if CAMERA_NAME.match(stem):
        return "", None, None, None
    date, rest = name_date(stem)
    rest = SEQ_SUFFIX.sub("", rest).strip(" _-")
    parts = [x.strip() for x in rest.split("_") if x.strip()]
    stage = None
    if len(parts) >= 2 and GRADE.match(parts[0]):
        word = parts.pop(0)
        stage = word[0] if word[0] in "國高大碩博" else None
    if "|" in rest or not parts:
        _, title = title_of(rest)
        return date, title, None, stage   # title is a {zh, en} dict here (or None)
    return date, parts[0], " · ".join(parts[1:]) or None, stage


SMALL_WORDS = {"a", "an", "the", "and", "or", "nor", "but", "of", "in", "on", "at", "to", "for", "with", "by", "from", "as", "vs"}


def title_case(en):
    """English titles in Title Case: 'Daily life photos' -> 'Daily Life Photos', 'Ordering at McDonald's'
    keeps 'at' small; words that already have capitals (NTU, McDonald's, PLD) stay as they are."""
    words = en.split(" ")
    def cap(w, first):   # each part of a hyphenated word on its own: Mid-autumn -> Mid-Autumn
        if not w or w.startswith(("d'", "l'")) or (not first and w.lower() in SMALL_WORDS):
            return w
        return "-".join(x if any(c.isupper() for c in x) else x[:1].upper() + x[1:] for x in w.split("-"))
    return " ".join(cap(w, i == 0) for i, w in enumerate(words))


def map_links():
    """Travel-map lookups: real trips (playlist + date range) and every video by its date."""
    try:
        html = LIFE.read_text(encoding="utf-8")
        data = json.loads(re.search(r'<script id="travel-data" type="application/json">(.*?)</script>', html, re.S).group(1))
    except Exception:
        return [], {}
    trips, by_day = [], {}
    for t in data["trips"]:
        named = t.get("kind") is None and t.get("playlist") and len(t.get("start", "")) == 10 == len(t.get("end", ""))
        # a real trip: not Daily life / Day trips by year, and not a theme playlist spanning years (Ramen)
        if named and (date.fromisoformat(t["end"]) - date.fromisoformat(t["start"])).days <= 31:
            trips.append((t["start"], t["end"], t["playlist"], t["title"]))
        for s in t["stops"]:
            if not s.get("place"):
                continue
            for v in s["videos"]:
                if v[2] and len(v[2]) == 10:
                    by_day.setdefault(v[2], []).append((0 if t.get("kind") != "daily" else 1, v[0], s.get("city") or t["title"]))
    return trips, by_day


def link_for(dates, trips, by_day):
    """The map link of an event: the trip it falls in, else a video shot the same day."""
    days = sorted(d for d in dates if d and len(d) == 10)
    if not days:
        return None
    for start, end, pl, title in trips:
        if start <= days[0] <= end or start <= days[-1] <= end:
            return {"q": "pl=" + pl, "l": title}
    for d in days:
        if d in by_day:
            _, vid, where = min(by_day[d], key=lambda x: x[0])
            return {"q": "v=" + vid, "l": where}
    return None


def translate(zh):
    """Free machine translation for a title with no English (Google's free endpoint, else MyMemory).
    Returns None when both fail; the title is then listed in needs_attention.md instead."""
    import urllib.parse, urllib.request
    q = urllib.parse.quote(zh)
    tries = [
        (f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=zh-TW&tl=en&dt=t&q={q}",
         lambda j: "".join(x[0] for x in j[0] if x and x[0])),
        (f"https://api.mymemory.translated.net/get?q={q}&langpair=zh-TW|en",
         lambda j: j["responseData"]["translatedText"] if j.get("responseStatus") == 200 else ""),
    ]
    for url, pick in tries:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            out = pick(json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))).strip()
        except Exception:
            continue
        if out and not CJK.search(out):
            return out[0].upper() + out[1:]
    return None


def photo_date(im, stem):
    try:
        exif = im.getexif()
        raw = exif.get_ifd(0x8769).get(36867) or exif.get(306)   # DateTimeOriginal, else DateTime
        if raw:
            y, mo, dd = raw[:10].split(":")
            return f"{y}-{mo}-{dd}"
    except Exception:
        pass
    m = re.search(r"(20\d{2}|19\d{2})[-_.]?(\d{2})[-_.]?(\d{2})", stem)
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""


def save(im, path, edge, quality):
    im = im.copy()
    im.thumbnail((edge, edge), Image.LANCZOS)
    im.save(path, "WEBP", quality=quality, method=6)   # no exif= argument: metadata is dropped
    return im.size


def main():
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    seen, failed = set(), []
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        # listing only; gdown still creates the folder tree under output, so keep it in tmp
        files = gdown.download_folder(id=FOLDER, output=str(Path(tmp) / "list"), quiet=True, skip_download=True) or []
        listed = sum(1 for f in files if Path(f.path).suffix.lower() in EXT)
        if state and listed < len(state) / 2 and not os.environ.get("GALLERY_ALLOW_SHRINK"):
            # Drive answered with far fewer photos than last time: a half-done upload or a listing glitch.
            # Keep the page as it is rather than removing most of it; the next run looks again.
            print(f"Drive lists {listed} photos, last time {len(state)}: nothing changed this run (set GALLERY_ALLOW_SHRINK=1 if that is intended)")
            return 0
        for f in files:
            parts = Path(f.path).parts
            if any(p.startswith("_") for p in parts) or Path(f.path).suffix.lower() not in EXT:
                continue
            seen.add(f.id)
            folder = parts[-2] if len(parts) > 1 else ""
            stem = Path(f.path).stem
            entry = state.get(f.id)
            if entry:   # already processed: only follow renames / moves
                entry.update(folder=folder, name=stem)
                continue
            done = OUT / f"{f.id}.webp"
            if done.exists() and (OUT / f"{f.id}_t.webp").exists():   # processed by a run that stopped early
                with Image.open(done) as im0:
                    state[f.id] = {"folder": folder, "name": stem, "date": photo_date(im0, stem), "w": im0.width, "h": im0.height}
                continue
            src = Path(tmp) / (f.id + Path(f.path).suffix.lower())
            try:
                ok = gdown.download(id=f.id, output=str(src), quiet=True)
            except Exception as e:   # Drive refuses now and then (too many requests); the next run tries again
                ok = False
                print("  download refused:", f.path, type(e).__name__)
            if not ok:
                failed.append(f.path)
                continue
            try:
                with Image.open(src) as im0:
                    date = photo_date(im0, stem)
                    im = ImageOps.exif_transpose(im0).convert("RGB")
            except Exception as e:
                print("  not an image, skipped:", f.path, e)
                continue
            w, h = save(im, OUT / f"{f.id}.webp", BIG, 82)
            save(im, OUT / f"{f.id}_t.webp", THUMB, 72)
            state[f.id] = {"folder": folder, "name": stem, "date": date, "w": w, "h": h}
            print("  added:", f.path)
    for gone in set(state) - seen:   # removed (or moved to a "_" folder) on Drive
        for p in (OUT / f"{gone}.webp", OUT / f"{gone}_t.webp"):
            p.unlink(missing_ok=True)
        print("  removed:", state.pop(gone)["name"])
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    if failed:
        print(f"  {len(failed)} photo(s) not downloaded this time; the next run tries again")

    # A folder is one event. Loose photos are named "<date>_<年級>_<活動>_<說明>_<n>"
    # (2020-08-12_大一暑假_JU遊_海邊日出) or the older "<date>_<活動>_<n>" (2017-10-17_嘉義教育旅行_2).
    # Photos with the same 活動 and dates at most 7 days apart are one event, however they were
    # uploaded; 說明 becomes the photo's caption. A lone photo from the school years goes into that
    # year's 日常照片 card, captioned "活動 · 說明".
    # Photos with no real theme (no title, or a title listed in "_daily" of gallery_titles.json, such as
    # 班級合照) go into one "日常照片 · Daily life photos" event per year. Folders named only by a
    # year ("2017") are just for sorting on Drive, not events.
    try:
        en_of = json.loads(TITLES_EN.read_text(encoding="utf-8"))
    except Exception:
        en_of = {}
    daily_titles = set(en_of.get("_daily", []))
    own_titles = set(en_of.get("_own", []))
    # "_cards": when present, only these titles (and "_own") get a card of their own; every other photo goes
    # into that year's 日常照片 card, captioned with its activity name. Cards are picked by hand in the edit mode.
    card_titles = set(en_of.get("_cards", []))
    cards_only = "_cards" in en_of
    def is_daily(t):
        return t in daily_titles or (cards_only and t not in card_titles and t not in own_titles)
    rename = {k: v for k, v in en_of.get("_rename", {}).items() if not k.startswith("_")}
    covers = set(en_of.get("_cover", []))   # photo ids chosen as card covers in the edit mode
    photo_to = {k: v for k, v in en_of.get("_photo", {}).items() if not k.startswith("_")}   # photo id -> card name / "@daily"
    moved = []   # always a card of their own, even with one photo (Lake Tahoe)
    # "_periods": a stretch of years shown under one heading, e.g. "2014–2016 (LKJH)" (林口國中);
    # inside it, cards work as usual (themed events, plus one 日常照片 card per year).
    periods = en_of.get("_periods", [])
    same = {k: v for k, v in en_of.get("_same", {}).items() if not k.startswith("_")}
    events, loose = {}, []
    def period_of(d, stage=None):
        if stage:   # 高一 etc. decides, so a photo dated "2016" alone still lands in the right period
            k = next((k for k, x in enumerate(periods) if stage in x.get("stage", "")), -1)
            if k >= 0:
                return k
        return next((k for k, x in enumerate(periods) if d and x["from"][:len(d)] <= d[:10] <= x["to"]), -1)
    def near(a, b):   # same event if at most 7 days apart; dates given as a month or a year only must match
        if len(a) < 10 or len(b) < 10:
            n = min(len(a), len(b))
            return a[:n] == b[:n]
        return _days(a, b) <= 7
    def to_daily(photo, d, pi):
        year = d[:4] or "—"   # 2016 photos before / after the summer belong to different periods
        events.setdefault(f"\2{year}\0{pi}", {"daily": year, "per": pi, "photos": []})["photos"].append(photo)
    # The same picture uploaded twice (same or different name): show it once and list it in the report.
    # Of the copies, the longer name is kept (usually the corrected one: 2016-2017_高一_… over 2017_高一_…).
    def look(pid):   # tiny grey copy of the thumbnail: equal for the same picture, whatever the file name
        try:
            with Image.open(OUT / f"{pid}_t.webp") as im:
                return im.convert("L").resize((16, 16)).tobytes()
        except Exception:
            return pid
    copies = {}
    for pid in sorted(state, key=lambda k: (-len(state[k]["name"]), state[k]["folder"], k)):
        copies.setdefault(look(pid), []).append(pid)
    duplicates = []
    for keep, *extra in copies.values():
        for x in extra:
            duplicates.append(f'Same picture twice on Drive: {state[x]["folder"] + "/" if state[x]["folder"] else ""}{state[x]["name"]}'
                              f' (shown: {state[keep]["name"]}) — delete one copy')
    hidden = {x for keep, *extra in copies.values() for x in extra}
    for pid, e in state.items():
        if pid in hidden:
            continue
        photo = {"id": pid, "w": e["w"], "h": e["h"], "d": e["date"], "cover": bool(COVER.match(e["name"])) or pid in covers}
        if pid in photo_to:   # "_photo" in gallery_titles.json: this photo was moved in the edit mode
            ndate, event, desc, stage = parse_name(e["name"])
            event = event["zh"] if isinstance(event, dict) else event
            photo["d"] = ndate or e["date"] or ""
            photo["k"] = event
            photo["c"] = ([event] if event else []) + ([desc] if desc else [])
            if photo_to[pid] == "@daily":
                to_daily(photo, photo["d"], period_of(photo["d"], stage))
            else:
                moved.append((photo_to[pid], photo, stage))
            continue
        folder = "" if YEAR_FOLDER.match(e["folder"]) else e["folder"]
        if folder:   # a folder is one event; each photo's own name (minus the folder's title) is its caption
            ndate, event, desc, stage = parse_name(e["name"])
            photo["d"] = ndate or e["date"]
            event = event["zh"] if isinstance(event, dict) else event
            fdate, ft = title_of(folder)
            fz = ft["zh"] if ft else folder
            photo["k"] = event or fz   # the photo's own activity name, for the edit mode
            cap = ([event] if event and event != fz else []) + ([desc] if desc else [])
            if is_daily(fz):   # a folder for something listed in "_daily": its photos go to the 日常照片 card
                photo["c"] = cap or [fz]
                to_daily(photo, photo["d"] or fdate, period_of(photo["d"] or fdate, stage))
                continue
            if cap:
                photo["c"] = cap
            ev = events.setdefault(folder, {"src": folder, "photos": [], "fz": fz, "k": fz, "kf": 1, "per": period_of(fdate or photo["d"], stage)})
            ev["photos"].append(photo)
            continue
        ndate, event, desc, stage = parse_name(e["name"])
        d = ndate or e["date"] or ""
        photo["d"] = d
        pi = period_of(d, stage)
        if isinstance(event, dict):   # older names: {zh, en}
            if event["en"] != event["zh"]:
                photo["t"] = event   # English given in the name ("中文 | English")
            event = event["zh"]
        photo["k"] = event   # the photo's own activity name, for the edit mode
        own = event   # "_same" in gallery_titles.json: names you want merged by hand (暑期活動 -> 數資班畢旅)
        event = same.get(event, event)
        if event is None or DAILY_NAME.match(event):
            to_daily(photo, d, pi)
        elif is_daily(event):
            photo["c"] = [event] + ([desc] if desc else [])   # what this picture is about, shown in the viewer
            to_daily(photo, d, pi)
        else:
            if desc:
                photo["c"] = [desc]
            photo["_ev"] = event if own in daily_titles else own   # a plain name (暑期活動) makes no caption
            loose.append((event, d, photo, pi))
    # photos of one event uploaded at different times: same event name, at most 7 days apart
    loose.sort(key=lambda x: (x[0], x[1]))
    runs, run = [], None
    for event, d, photo, pi in loose:
        if run and run["event"] == event and d and run["last"] and near(run["last"], d):
            run["photos"].append((d, photo)); run["last"] = d
        else:
            run = {"event": event, "last": d, "photos": [(d, photo)], "per": pi}
            runs.append(run)
    # Names written a little differently for one event (慶生 / 慶生活動, 中秋烤肉 / 中秋過夜): merge runs
    # whose names share at least two characters (one name inside the other, or a common part such
    # as 中秋) and whose dates are at most 7 days apart. Photos that only share a day stay apart
    # (麥當勞點餐 and 房間耍廢 on the same evening are different things).
    def common(a, b):
        m = SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b))
        part = a[m.a:m.a + m.size].strip(" ·-")
        return part if len(part) >= (2 if CJK.search(part) else 4) else ""
    def close(r1, r2):   # a date given as a year or month only is "close" only to one written the same way
        return any(near(a, b) for a, _ in r1["photos"] for b, _ in r2["photos"] if a and b and (len(a) == len(b) or min(len(a), len(b)) >= 10))
    for r in runs:
        r["names"] = [r["event"]]
    merged = True
    while merged:
        merged = False
        for i, a in enumerate(runs):
            for b in runs[i + 1:]:
                if a["per"] == b["per"] and close(a, b) and any(common(x, y) for x in a["names"] for y in b["names"]):
                    a["photos"] += b["photos"]; a["names"] += [n for n in b["names"] if n not in a["names"]]
                    runs.remove(b); merged = True
                    break
            if merged:
                break
    # a new loose upload that belongs to an event already sorted into a folder joins that folder's card
    for r in runs[:]:
        for ev in events.values():
            if "fz" in ev and ev["per"] == r["per"] and any(common(n, ev["fz"]) for n in r["names"]) \
                    and any(near(a, p["d"]) for a, _ in r["photos"] for p in ev["photos"] if a and p["d"]):
                for _, ph in r["photos"]:
                    own = ph.pop("_ev")
                    if own != ev["fz"]:
                        ph["c"] = [own] + ph.get("c", [])
                    ph.pop("t", None)
                    ev["photos"].append(ph)
                runs.remove(r)
                break
    for r in runs:
        if len(r["names"]) > 1:   # card title: the shortest name if it is inside all the others, else their common part
            short = min(r["names"], key=len)
            if all(short in n for n in r["names"]):
                r["event"] = short
            else:
                part = r["names"][0]
                for n in r["names"][1:]:
                    part = common(part, n) or part
                r["event"] = part if all(part in n for n in r["names"]) else short
            r["photos"].sort(key=lambda x: x[0])
        for _, ph in r["photos"]:   # a photo whose own name differs from the card title keeps it as its caption
            ev = ph.pop("_ev", r["event"])
            if ev != r["event"] or is_daily(r["event"]):
                ph["c"] = [ev] + ph.get("c", [])
    for r in runs:
        d0 = min((d for d, _ in r["photos"] if d), default="")
        if is_daily(r["event"]) and r["per"] >= 0:   # merged into one name listed in "_daily" (中秋烤肉 + 中秋過夜 -> 中秋)
            for d, photo in r["photos"]:
                photo.pop("t", None)
                to_daily(photo, d, r["per"])
            continue
        if len(r["photos"]) == 1 and r["per"] >= 0 and r["event"] not in own_titles:   # a lone photo in the school years: into that year's 日常照片
            d, photo = r["photos"][0]
            photo["c"] = [r["event"]] + photo.get("c", [])
            photo.pop("t", None)
            to_daily(photo, d, r["per"])
            continue
        t = next((ph["t"] for _, ph in r["photos"] if ph.get("t")), None)
        if len(r["photos"]) == 1 and not t and r["photos"][0][1].get("c"):   # a lone photo: its description joins the title
            t = {"zh": " · ".join([r["event"]] + r["photos"][0][1].pop("c"))}
            t["en"] = t["zh"]
        for _, ph in r["photos"]:
            ph.pop("t", None)
        events["\1" + r["photos"][0][1]["id"]] = {"title": t or {"zh": r["event"], "en": r["event"]}, "d": d0, "per": r["per"], "k": r["event"],
                                                  "photos": [ph for _, ph in r["photos"]]}
    for target, photo, stage in moved:   # photos moved by hand join the card with that name (else 日常照片)
        ev = next((x for x in events.values() if x.get("k") == target), None)
        if ev is None:
            to_daily(photo, photo["d"], period_of(photo["d"], stage))
            continue
        if photo["c"] and photo["c"][0] == target:
            photo["c"] = photo["c"][1:]
        if not photo["c"]:
            photo.pop("c")
        ev["photos"].append(photo)
    trips, by_day = map_links()
    missing = set()
    date_today = TODAY
    auto_before = json.dumps(en_of, sort_keys=True)
    data = []
    def english(t):
        """English for a Chinese-only title: the table, else machine translation (saved to the table)."""
        if t["en"] != t["zh"] or not CJK.search(t["zh"]):
            return t
        if t["zh"] not in en_of:
            en = translate(t["zh"])
            if en:
                en_of[t["zh"]] = en
                en_of.setdefault("_auto", {})[t["zh"]] = date_today
                print(f"  auto-translated: {t['zh']} -> {en}")
        if t["zh"] in en_of:
            t["en"] = en_of[t["zh"]]
        else:
            missing.add(t["zh"])
        return t
    for ev in events.values():   # (English titles and captions get Title Case below)
        for ph in ev["photos"]:
            if ph.get("c"):
                parts = [english({"zh": x, "en": x}) for x in ph["c"]]
                ph["c"] = {"zh": " · ".join(x["zh"] for x in parts), "en": " · ".join(title_case(x["en"]) for x in parts)}
        if ev.get("daily"):
            photos = sorted(ev["photos"], key=lambda p: (not p.pop("cover"), p["d"] or "9999", p["id"]))
            data.append({"t": {"zh": "日常照片", "en": "Daily Life Photos"}, "d": ev["daily"].strip("—"), "photos": photos, "_per": ev["per"]})
            continue
        if "title" in ev:
            date, title = ev["d"], dict(ev["title"])
        else:
            date, title = title_of(ev["src"])
        if title and ev.get("k") in rename:   # "_rename" in gallery_titles.json: card name -> new title (edit mode)
            title = {"zh": rename[ev["k"]], "en": rename[ev["k"]]}
        if title and title["en"] == title["zh"] and CJK.search(title["zh"]):   # no English given in the name
            if title["zh"] not in en_of:
                en = translate(title["zh"])
                if en:   # saved to the table, so it is translated once and can be corrected there
                    en_of[title["zh"]] = en
                    en_of.setdefault("_auto", {})[title["zh"]] = date_today
                    print(f"  auto-translated: {title['zh']} -> {en}")
            if title["zh"] in en_of:
                title["en"] = en_of[title["zh"]]
            else:
                missing.add(title["zh"])
        # the cover (a file named "cover…" / "封面…") first, then by date; otherwise the earliest photo leads
        photos = sorted(ev["photos"], key=lambda p: (not p.pop("cover"), p["d"] or "9999", p["id"]))
        if not date:
            dates = sorted(p["d"] for p in photos if p["d"])
            date = dates[0] if dates else ""
        if title:
            title = {"zh": title["zh"], "en": " · ".join(title_case(x) for x in title["en"].split(" · "))}
        item = {"t": title, "d": date, "photos": photos, "k": ev.get("k")}
        if ev.get("kf"):
            item["kf"] = 1   # a Drive folder: can't be merged by name
        if ev.get("per", -1) >= 0:
            item["_per"] = ev["per"]
        link = link_for([date] + [p["d"] for p in photos], trips, by_day)
        if link:
            item["m"] = link
        data.append(item)
    for x in data:   # which period a card belongs to: daily cards know it, other cards go by their date
        pi = x.pop("_per", None)
        if pi is None:
            pi = next((i for i, per in enumerate(periods) if len(x["d"]) >= 10 and per["from"] <= x["d"][:10] <= per["to"]), -1)
        x["_pi"] = pi
    # newest first; a year split between two periods (2019: 附中 until summer, then 臺大) keeps each period together
    data.sort(key=lambda x: (x["d"][:4], periods[x["_pi"]]["from"] if x["_pi"] >= 0 else "9", x["d"]), reverse=True)
    for i, per in enumerate(periods):   # section heading for the cards of a period, with the years it really covers
        inside = [x for x in data if x["_pi"] == i]
        a, b = per["from"][:4], per["to"][:4]   # the years the period stands for; "to" far ahead = still going
        zh, en = (f"{a} 至今", f"{a}–present") if b >= "2090" else ((a, a) if a == b else (f"{a}–{b}",) * 2)
        for x in inside:
            x["g"] = {"zh": f"{zh}（{per['zh']}）", "en": f"{en} ({per['en']})"}
    for x in data:
        x.pop("_pi")
    if missing:
        print("No English title (add to tools/gallery_titles.json):", ", ".join(sorted(missing)))
    from attention import write_section
    todo = [f"{zh} — no English title (add to tools/gallery_titles.json, or name the file '中文 | English')" for zh in sorted(missing)]
    auto = {k: v for k, v in en_of.get("_auto", {}).items() if k in en_of and _days(v, date_today) <= 14}
    todo += [f"{zh} → {en_of[zh]} — auto-translated {d}; fix it in tools/gallery_titles.json if it reads oddly" for zh, d in sorted(auto.items())]
    if json.dumps(en_of, sort_keys=True) != auto_before:
        TITLES_EN.write_text(json.dumps(en_of, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    todo += [f"Photo from {x['d'] or 'unknown date'} has no title (rename it on Drive like 2019-07-08_活動名稱_1.jpg)" for x in data if not x["t"]]
    write_section("gallery", "Gallery photos to name", todo + sorted(duplicates))

    html = PAGE.read_text(encoding="utf-8")
    blob = json.dumps({"events": data}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    new = re.sub(r'(<script id="gallery-data" type="application/json">).*?(</script>)',
                 lambda m: m.group(1) + blob + m.group(2), html, count=1, flags=re.S)
    if new != html:
        PAGE.write_text(new, encoding="utf-8", newline="\n")
        print("Updated gallery.html")
    print(f"{sum(len(x['photos']) for x in data)} photos in {len(data)} events")


if __name__ == "__main__":
    sys.exit(main())
