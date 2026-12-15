"""Rebuild the travel-map data embedded in life.html from the trip playlists.

Usage (from the Personal_Website folder):
    python tools/update_travel.py

Trips come from two places:
  1. tools/travel_trips.json - hand-written entries (several cities per playlist, pins, title rules).
  2. Any playlist on the channel whose description has a line starting with 📍, e.g.
         📍 臺北市
         📍 臺北市 臺北動物園 / Taipei Zoo
         📍 JP 京都 / Kyoto @35.0116,135.7681
     = place (Taiwan county name or ISO country code), optional "中文 / English" name,
     optional "@lat,lon" pin. Several 📍 lines = one trip covering several places.
     To split some videos off to another place, end that line with "= keywords":
         📍 高雄市 高雄 / Kaohsiung
         📍 屏東縣 大鵬灣 / Dapeng Bay = 大鵬灣、Dapeng
     Videos whose title contains a keyword go there; the rest stay with the lines without "=".
     Entries in travel_trips.json win over 📍 lines for the same playlist.
  3. Otherwise, new channel playlists are grouped automatically by the county in each video's
     "🗺️ 地址：…" description line (written by the Shorts uploader); videos with no address go to the
     playlist's most common county. Results per video are kept in tools/travel_cache.json, so each video
     is looked up once. Playlists whose title matches NOT_TRAVEL (songs, lectures, random clips ...) are skipped.
     "python tools/update_travel.py --seed" marks all current videos as already checked.
Needs yt-dlp (pip install yt-dlp). Also runs daily on GitHub (.github/workflows/sync-manuals.yml).
"""
import json, pathlib, re, subprocess, sys

HERE = pathlib.Path(__file__).resolve().parent
SITE = HERE.parent / "life.html"   # the travel map lives on the Life page
TRIPS = HERE / "travel_trips.json"
CHANNEL = "UCWbAptTwLiiPZBKAZDiQ7hw"   # Kuan Chu Tu - scanned for 📍 playlists

# ISO 3166 alpha-2 -> numeric (the ids used by the world map). Add a line if you visit somewhere new.
ISO_NUM = {
    "AR": "032", "AT": "040", "AU": "036", "BE": "056", "BR": "076", "CA": "124", "CH": "756", "CL": "152",
    "CN": "156", "CZ": "203", "DE": "276", "DK": "208", "EG": "818", "ES": "724", "FI": "246", "FR": "250",
    "GB": "826", "GR": "300", "HU": "348", "ID": "360", "IE": "372", "IL": "376", "IN": "356", "IS": "352",
    "IT": "380", "JP": "392", "KH": "116", "KR": "410", "LA": "418", "LU": "442", "MA": "504", "MM": "104",
    "MN": "496", "MX": "484", "MY": "458", "NL": "528", "NO": "578", "NP": "524", "NZ": "554", "PE": "604",
    "PH": "608", "PL": "616", "PT": "620", "RU": "643", "SE": "752", "SG": "702", "TH": "764", "TR": "792",
    "TW": "158", "UA": "804", "US": "840", "VN": "704", "ZA": "710",
}
# Taiwan counties: Chinese / English name -> COUNTYID used by the Taiwan map
TW_COUNTY = {
    "臺北市": "A", "台北市": "A", "Taipei City": "A", "臺中市": "B", "台中市": "B", "Taichung City": "B",
    "基隆市": "C", "Keelung City": "C", "臺南市": "D", "台南市": "D", "Tainan City": "D",
    "高雄市": "E", "Kaohsiung City": "E", "新北市": "F", "New Taipei City": "F", "宜蘭縣": "G", "Yilan County": "G",
    "桃園市": "H", "Taoyuan City": "H", "嘉義市": "I", "Chiayi City": "I", "新竹縣": "J", "Hsinchu County": "J",
    "苗栗縣": "K", "Miaoli County": "K", "南投縣": "M", "Nantou County": "M", "彰化縣": "N", "Changhua County": "N",
    "新竹市": "O", "Hsinchu City": "O", "雲林縣": "P", "Yunlin County": "P", "嘉義縣": "Q", "Chiayi County": "Q",
    "屏東縣": "T", "Pingtung County": "T", "花蓮縣": "U", "Hualien County": "U", "臺東縣": "V", "台東縣": "V",
    "Taitung County": "V", "金門縣": "W", "Kinmen County": "W", "澎湖縣": "X", "Penghu County": "X",
    "連江縣": "Z", "Lienchiang County": "Z",
}

def place_key(place):
    """'FR' -> 'C250'; 'TW:嘉義縣' -> 'TW-Q'; None -> None"""
    if not place:
        return None
    if place.upper().startswith("TW:"):
        cid = TW_COUNTY.get(place[3:].strip())
        if not cid:
            sys.exit(f"Unknown Taiwan county in travel_trips.json: {place!r}")
        return "TW-" + cid
    num = ISO_NUM.get(place.upper())
    if not num:
        sys.exit(f"Country code {place!r} is not in ISO_NUM in update_travel.py - add it there.")
    return "C" + num

def first(place):
    return place[0] if isinstance(place, list) else place

def fetch(playlist):
    r = subprocess.run([sys.executable, "-m", "yt_dlp", "--flat-playlist", "-J",
                        f"https://www.youtube.com/playlist?list={playlist}"],
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        sys.exit(f"yt-dlp failed for {playlist}:\n" + r.stderr[-2000:])
    d = json.loads(r.stdout)
    entries = [e for e in d["entries"] if e.get("title") not in (None, "[Private video]", "[Deleted video]")]
    if not entries:
        sys.exit(f"Playlist {playlist} came back empty; life.html left unchanged.")
    return d.get("title") or playlist, entries, d.get("description") or ""

# Trip purpose from the playlist description: "🎯 JU 遊 / JU Tour", "目的：拉麵" or "Purpose: Ramen".
# Shown on the map under the place name; it overrides the title in travel_trips.json.
PURPOSE_LINE = re.compile(r"^\s*(?:🎯\s*(?:目的\s*[:：])?|目的\s*[:：]|Purpose\s*:)\s*(.+?)\s*$", re.M | re.I)

def parse_purpose(desc):
    m = PURPOSE_LINE.search(desc or "")
    if not m:
        return None
    zh, en = (re.split(r"\s*[/／]\s*", m.group(1), maxsplit=1) + [""])[:2]   # "中文 / English"
    return {"zh": zh, "en": en or zh}

def ytdlp_json(url, *extra):
    r = subprocess.run([sys.executable, "-m", "yt_dlp", "--flat-playlist", "-J", *extra, url],
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise RuntimeError(r.stderr[-500:])
    return json.loads(r.stdout)

PIN_LINE = re.compile(r"^\s*📍\s*(.+?)\s*$", re.M)
LATLON = re.compile(r"\s*@\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")

def county_names(name):
    """'臺北市' -> ('臺北市', 'Taipei City')"""
    cid = TW_COUNTY[name]
    zh = next(k for k, v in TW_COUNTY.items() if v == cid and not k.isascii())   # first spelling = official (臺)
    en = next(k for k, v in TW_COUNTY.items() if v == cid and k.isascii())
    return zh, en

def parse_pins(desc, title):
    """📍 lines in a playlist description -> a travel_trips.json-style trip, or None.

    Lines without '=' are the main place(s) and get every video not claimed elsewhere
    (several such lines = one stop covering several places). A line ending in
    '= keyword、keyword' is its own stop and takes the videos whose title contains a keyword.
    """
    short = re.sub(r"^\d{4}(-\d{4})?_\s*", "", title)
    main = {"places": [], "names": [], "pin": None}
    side = []
    for line in PIN_LINE.findall(desc or ""):
        line, eq, kw = (re.split(r"([=＝])", line, maxsplit=1) + ["", ""])[:3]   # "... = keyword、keyword"
        pin, m = None, LATLON.search(line)
        if m:
            pin, line = (float(m.group(1)), float(m.group(2))), line[:m.start()]
        tok, rest = (line.split(None, 1) + [""])[:2]   # any whitespace, incl. full-width space
        rest = rest.strip()
        if tok in TW_COUNTY:
            place, (dz, de) = "TW:" + tok, county_names(tok)
        elif re.fullmatch(r"[A-Za-z]{2}", tok) and tok.upper() in ISO_NUM:
            place, dz, de = tok.upper(), short, short
        else:
            print(f"  📍 not understood in {title!r}: {line!r} (use a Taiwan county like 臺北市 or a country code like JP)")
            continue
        if rest:
            zh, en = (re.split(r"[/／]", rest, maxsplit=1) + [""])[:2]   # "中文 / English"
            dz, de = zh.strip(), (en.strip() or zh.strip())
        words = [w.strip() for w in re.split(r"[|,，、;；]", kw) if w.strip()]
        if eq and words:
            side.append({"place": place, "city": {"zh": dz, "en": de},
                         "match": "|".join(re.escape(w) for w in words),
                         **({"lat": pin[0], "lon": pin[1]} if pin else {})})
            continue
        main["places"].append(place)
        if (dz, de) not in main["names"]:
            main["names"].append((dz, de))
        main["pin"] = main["pin"] or pin
    stops = side[:]
    if main["places"]:
        p, n = main["places"], main["names"]
        stop = {"place": p if len(p) > 1 else p[0],
                "city": {"zh": "、".join(x[0] for x in n), "en": " & ".join(x[1] for x in n)}, "match": ".*"}
        if main["pin"]:
            stop["lat"], stop["lon"] = main["pin"]
        stops.append(stop)
    return {"title": {"en": short, "zh": short}, "stops": stops} if stops else None

CACHE = HERE / "travel_cache.json"   # video id -> place read from its description ("" = none / old video)
# Channel playlists that are never travel trips (matched against the playlist title)
NOT_TRAVEL = re.compile(r"Random Clips|Ramdom Clips|Lecture|Songs|Meeting|Manual|BGM|Featured|Oral Defense|"
                        r"Chemistry|Physics|Spectroscopy|Renovation|NSRRC|Beamtime", re.I)
# "🗺️ 地址：…" (Shorts uploader), "📍 拍攝地點：…", or a bare "📍400台灣臺中市…" line
ADDR_LINE = re.compile(r"(?:🗺️?\s*地址\s*[:：]|📍\s*(?:拍攝地點\s*[:：])?)\s*(?:\d{3,6}\s*)?(?:[台臺]灣\s*)?(.+)")

# Country names as the Shorts uploader writes them at the start of overseas addresses ("日本京都府…")
COUNTRY_ZH = {
    "阿根廷": "AR", "奧地利": "AT", "澳大利亞": "AU", "澳洲": "AU", "比利時": "BE", "巴西": "BR", "加拿大": "CA",
    "瑞士": "CH", "智利": "CL", "中國": "CN", "中華人民共和國": "CN", "捷克": "CZ", "德國": "DE", "丹麥": "DK",
    "埃及": "EG", "西班牙": "ES", "芬蘭": "FI", "法國": "FR", "英國": "GB", "希臘": "GR", "匈牙利": "HU",
    "印尼": "ID", "印度尼西亞": "ID", "愛爾蘭": "IE", "以色列": "IL", "印度": "IN", "冰島": "IS", "義大利": "IT",
    "意大利": "IT", "日本": "JP", "柬埔寨": "KH", "南韓": "KR", "韓國": "KR", "大韓民國": "KR", "寮國": "LA",
    "老撾": "LA", "盧森堡": "LU", "摩洛哥": "MA", "緬甸": "MM", "蒙古": "MN", "墨西哥": "MX", "馬來西亞": "MY",
    "荷蘭": "NL", "挪威": "NO", "尼泊爾": "NP", "紐西蘭": "NZ", "新西蘭": "NZ", "秘魯": "PE", "菲律賓": "PH",
    "波蘭": "PL", "葡萄牙": "PT", "俄羅斯": "RU", "瑞典": "SE", "新加坡": "SG", "泰國": "TH", "土耳其": "TR",
    "烏克蘭": "UA", "美國": "US", "越南": "VN", "南非": "ZA",
}

def video_place(desc):
    """'🗺️ 地址：新北市瑞芳區…' (written by the Shorts uploader) -> 'TW:新北市'; '日本京都府…' -> 'JP'; '' if none."""
    for text in ADDR_LINE.findall(desc or ""):
        text = text.strip()
        country = next((c for name, c in sorted(COUNTRY_ZH.items(), key=lambda x: -len(x[0])) if text.startswith(name)), None)
        if country:
            return country
        hits = [(text.find(k), k) for k in TW_COUNTY if not k.isascii() and k in text]
        if hits:
            return "TW:" + county_names(min(hits)[1])[0]
    return ""

def place_label(place, title, several):
    """Group name for an auto trip: county name in Taiwan; abroad the playlist name, or None (= the page shows
    the country name) when the playlist covers several places."""
    if place.startswith("TW:"):
        return county_names(place[3:])
    if several:
        return None
    short = re.sub(r"^\d{4}(-\d{4})?_\s*", "", title)
    return short, short

def auto_trip(pl_id, title, entries, cache):
    """Group a playlist's videos by the county in each video's address; None if no video has one."""
    for e in entries:
        if e["id"] not in cache:
            try:
                cache[e["id"]] = video_place(ytdlp_json(f"https://www.youtube.com/watch?v={e['id']}",
                                                        "--skip-download").get("description"))
            except Exception as err:   # try again tomorrow
                print(f"  could not read video {e['id']}: {str(err)[-200:]}")
    found = {e["id"]: cache.get(e["id"]) for e in entries if cache.get(e["id"])}
    if not found:
        return None
    order = []
    for pl in found.values():
        if pl not in order:
            order.append(pl)
    main = max(order, key=list(found.values()).count)   # videos with no address go to the main place
    stops = []
    for pl in order:
        ids = [e["id"] for e in entries if found.get(e["id"], main) == pl]
        label = place_label(pl, title, len(order) > 1)
        stops.append({"place": pl, "city": label and {"zh": label[0], "en": label[1]}, "ids": ids})
    short = re.sub(r"^\d{4}(-\d{4})?_\s*", "", title)
    return {"playlist": pl_id, "title": {"en": short, "zh": short}, "stops": stops}

def scan_channel(known, seed=False):
    """New trips from the channel's playlists (anything not in travel_trips.json and not NOT_TRAVEL):
    a 📍 line in the playlist description wins; otherwise each video's 🗺️ address decides its county."""
    try:
        lists = ytdlp_json(f"https://www.youtube.com/channel/{CHANNEL}/playlists")["entries"]
    except Exception as e:
        print(f"Channel scan failed, using travel_trips.json only: {e}")
        return []
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    found = []
    for pl in lists:
        if pl["id"] in known or NOT_TRAVEL.search(pl.get("title") or ""):
            continue
        try:
            meta = ytdlp_json(f"https://www.youtube.com/playlist?list={pl['id']}")
        except Exception as e:
            print(f"  could not read {pl.get('title')!r}: {e}")
            continue
        title = meta.get("title") or pl.get("title") or pl["id"]
        entries = [e for e in meta.get("entries") or [] if e.get("title") not in (None, "[Private video]", "[Deleted video]")]
        if seed:   # mark today's videos as old (no address) so only future uploads get looked up
            for e in entries:
                cache.setdefault(e["id"], "")
            continue
        trip = parse_pins(meta.get("description"), title)
        trip = {"playlist": pl["id"], **trip} if trip else auto_trip(pl["id"], title, entries, cache)
        if trip:
            print(f"  auto: {title}: " + ", ".join(f"{st['city']['zh']} {len(st.get('ids') or [])}" for st in trip["stops"]))
            found.append(trip)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    return found


DAILY_DATE = r"(\d{4})(?:(\d{2})(\d{2})?)?(?=[_\s-])(?:_\d{3,4}(?=_))?[_\s-]*(.*)"


def same_day_order(title, pos):
    """Tie-break for videos with the same date: the time in the title (20240220_1530_...),
    else the clip number ([12]), else the playlist position."""
    t = re.match(r"\d{6,8}_(\d{4})(?=_)", title)
    n = re.search(r"\[(\d+)\]", title)
    return (int(t.group(1)) if t else -1, int(n.group(1)) if n else -1, pos)


def sort_videos(vids):
    """vids: [id, shown, date, tiebreak(, section)] -> sorted by date then tiebreak, tiebreak dropped."""
    vids.sort(key=lambda x: (x[2], x[3]))
    vids[:] = [x[:3] + x[4:] for x in vids]

def build():
    cfg = json.loads(TRIPS.read_text(encoding="utf-8"))
    trips = cfg["trips"] + scan_channel({t["playlist"] for t in cfg["trips"]}, seed="--seed" in sys.argv)
    out = []
    for t in trips:
        name, entries, desc = fetch(t["playlist"])
        stops = [dict(s, rx=re.compile(s.get("match", ".*"), re.I), ids=set(s.get("ids") or ()), videos=[]) for s in t["stops"]]
        dates = []
        for pos, v in enumerate(entries):
            title = v["title"]
            if t.get("by_year"):   # also reads "202205_…" / "2021_…" like the Random Clips titles
                m = re.match(DAILY_DATE, title)
                date = "-".join(x for x in m.groups()[:3] if x) if m else ""
            else:
                m = re.match(r"(\d{4})(\d{2})(\d{2})[_\s-]*(.*)", title)
                date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""
            shown = (m.group(4) if m else title).strip() or title
            date = date or t.get("dates", {}).get(v["id"], "")   # upload date for titles without one
            stop = next((s for s in stops if (v["id"] in s["ids"] if s["ids"] else s["rx"].search(title))), None)
            if stop is None:
                if not t.get("only_matched"):
                    print(f"  no stop matched, skipped: {title}")
                    UNPLACED.append(f"{name}: {title} — https://youtu.be/{v['id']} (add an id or match to its stop in travel_trips.json)")
                continue
            if date:
                dates.append(date)   # only videos on the map count for the trip dates
            sec = next(((i, x) for i, x in enumerate(stop.get("sections") or ()) if v["id"] in x["ids"]), None)
            stop["videos"].append([v["id"], shown, date, ((sec[0] if sec else 0),) + same_day_order(title, pos)]
                                  + ([{"zh": sec[1]["zh"], "en": sec[1]["en"]}] if sec else []))
        for s in stops:
            sort_videos(s["videos"])   # chronological within a city
        if not dates:   # titles carry no date: use the year in the playlist name, if any
            y = re.match(r"(\d{4})", name)
            dates = [y.group(1)] if y else []
        out.append({
            "playlist": t["playlist"],
            **({"kind": t["kind"]} if t.get("kind") else {}),   # "daily" = under the Daily life button
            **({"by_year": True} if t.get("by_year") else {}),
            "title": parse_purpose(desc) or t.get("title") or {"en": name, "zh": name},
            "start": min(dates) if dates else "",
            "end": max(dates) if dates else "",
            "count": sum(len(s["videos"]) for s in stops),
            "stops": [{"place": place_key(first(s.get("place"))), "a2": (first(s.get("place")) or "")[:2].upper(),
                       **({"also": [place_key(x) for x in s["place"][1:]]} if isinstance(s.get("place"), list) else {}),
                       "city": s["city"], **({"short": s["short"]} if s.get("short") else {}),
                       **({"lat": s["lat"], "lon": s["lon"]} if "lat" in s else {}),
                       **({"spots": s["spots"]} if s.get("spots") else {}),
                       "videos": s["videos"]} for s in stops if s["videos"]],
        })
        print(f"{t['playlist']}: {out[-1]['count']} videos -> " +
              ", ".join(f"{s['city']['en']} {len(s['videos'])}" for s in out[-1]["stops"]))
    out.sort(key=lambda x: x["start"], reverse=True)
    return out

DAILY = HERE / "daily_places.json"   # Random Clips playlists: places + which video was shot where

def build_daily():
    """Everyday clips (Random Clips playlists) -> one 'daily' trip per playlist (kind 'daily': shown under the
    map's Daily life button) plus one 'travel' trip for the day trips in it.

    tools/daily_places.json:
      places    key -> {place, city {zh, en}, lat, lon, kind ('daily' default, or 'travel'), match (title regex)}
      playlists id  -> {zh, en}  e.g. {"zh": "2025", "en": "2025"} (shown as 日常 2025 / Daily life 2025)
      videos    id  -> place key, or "" = leave off the map. Videos not listed here are placed by the first
                place whose 'match' finds their title; the rest are left off (listed in the output).
    """
    if not DAILY.exists():
        return []
    cfg = json.loads(DAILY.read_text(encoding="utf-8"))
    places, assigned = cfg["places"], cfg.get("videos", {})
    rules = [(k, re.compile(v["match"], re.I)) for k, v in places.items() if v.get("match")]
    out = []
    for pl, label in cfg["playlists"].items():
        _, entries, _ = fetch(pl)
        by = {}
        unplaced = []
        for pos, v in enumerate(entries):
            title = v["title"]
            # "20250711_…", "202205_2438_…" (year + month) or "2021_001_…" (year only)
            m = re.match(DAILY_DATE, title)
            date = "-".join(x for x in m.groups()[:3] if x) if m else ""
            shown = (m.group(4) if m else title).strip() or title
            date = date or cfg.get("dates", {}).get(v["id"], "")   # upload date for titles without one
            key = assigned.get(v["id"])
            if key is None:
                key = next((k for k, rx in rules if rx.search(title)), None)
            if not key:
                if key is None:
                    unplaced.append(title)
                    UNPLACED.append(f"日常 {label['zh']}: {title} — https://youtu.be/{v['id']} (add to daily_places.json videos)")
                continue
            by.setdefault(key, []).append([v["id"], shown, date, same_day_order(title, pos)])
        for kind, name in (("daily", {"zh": "日常 " + label["zh"], "en": "Daily life " + label["en"]}),
                           ("travel", {"zh": "一日遊 " + label["zh"], "en": "Day trips " + label["en"]})):
            stops = []
            for key, vids in by.items():
                pc = places[key]
                if pc.get("join"):   # goes into a trip's stop instead (e.g. a ramen clip -> the Ramen playlist)
                    if kind == "daily":
                        sort_videos(vids)
                        JOINS.append((pc["join"], place_key(pc["place"]), vids))
                    continue
                if pc.get("kind", "daily") != kind:
                    continue
                sort_videos(vids)
                stops.append({"place": place_key(pc["place"]), "a2": pc["place"][:2].upper(), "city": pc["city"],
                              **({"short": pc["short"]} if pc.get("short") else {}),
                              **({"lat": pc["lat"], "lon": pc["lon"]} if "lat" in pc else {}), "videos": vids})
            if not stops:
                continue
            dates = sorted(x[2] for st in stops for x in st["videos"] if x[2])
            out.append({"playlist": pl, "kind": kind, "title": name, "start": dates[0] if dates else "",
                        "end": dates[-1] if dates else "", "count": sum(len(st["videos"]) for st in stops), "stops": stops})
        print(f"{pl} (daily {label['en']}): " + ", ".join(f"{places[k]['city']['en']} {len(v)}" for k, v in by.items())
              + (f"; not placed: {len(unplaced)}" if unplaced else ""))
    return out

JOINS = []   # (trip playlist, place key, videos) collected by build_daily
UNPLACED = []   # clips the map could not place -> tools/needs_attention.md


def apply_joins(trips):
    for pl, place, vids in JOINS:
        t = next((t for t in trips if t["playlist"] == pl), None)
        st = t and next((s for s in t["stops"] if s["place"] == place), None)
        if not st:
            print(f"  join target {pl} / {place} not found; {len(vids)} videos left off")
            continue
        st["videos"] = sorted(st["videos"] + vids, key=lambda v: v[2])
        dates = sorted(v[2] for s in t["stops"] for v in s["videos"] if v[2])
        t.update(start=dates[0] if dates else t["start"], end=dates[-1] if dates else t["end"],
                 count=sum(len(s["videos"]) for s in t["stops"]))
    return trips


def merge_by_year(trips):
    """Trips marked "by_year" (e.g. the NSRRC playlist under Daily life) are split by year, and each
    year's videos join the same place in that year's Daily life group. Undated videos stay as a group of their own."""
    rest = [t for t in trips if not t.get("by_year")]
    for t in (t for t in trips if t.get("by_year")):
        for st in t["stops"]:
            years = {}
            for v in st["videos"]:
                years.setdefault(v[2][:4], []).append(v)
            for y, vids in years.items():
                host = next((x for x in rest if y and x.get("kind") == t.get("kind") == "daily"
                             and x["title"]["en"] == f"Daily life {y}"), None)
                if host is None:
                    host = {"playlist": t["playlist"], "kind": t.get("kind", "travel"),
                            "title": {"zh": f"日常 {y}", "en": f"Daily life {y}"} if y else t["title"],
                            "start": "", "end": "", "count": 0, "stops": []}
                    rest.append(host)
                stop = next((x for x in host["stops"] if x["city"]["en"] == st["city"]["en"]), None)
                if stop is None:
                    stop = {k: v for k, v in st.items() if k != "videos"} | {"videos": []}
                    host["stops"].append(stop)
                stop["videos"] = sorted(stop["videos"] + vids, key=lambda v: v[2])
                dates = sorted(v[2] for x in host["stops"] for v in x["videos"] if v[2])
                host.update(start=dates[0] if dates else "", end=dates[-1] if dates else "",
                            count=sum(len(x["videos"]) for x in host["stops"]))
    return rest


def main():
    data = json.dumps({"trips": sorted(merge_by_year(apply_joins(build() + build_daily())), key=lambda x: x["start"], reverse=True)}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    s = SITE.read_text(encoding="utf-8")
    s, n = re.subn(r'(<script id="travel-data" type="application/json">).*?(</script>)',
                   lambda m: m.group(1) + data + m.group(2), s, count=1, flags=re.S)
    assert n == 1, "travel-data block not found in life.html"
    SITE.write_text(s, encoding="utf-8")
    print(f"Updated {SITE.name}")
    from attention import write_section
    write_section("travel", "Clips not on the Travel Map", UNPLACED)

if __name__ == "__main__":
    main()
