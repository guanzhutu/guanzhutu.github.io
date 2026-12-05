"""Rebuild the travel-map data embedded in index.html from the trip playlists.

Usage (from the Personal_Website folder):
    python tools/update_travel.py

Trips, places and the title rules that sort videos into cities live in
tools/travel_trips.json. Needs yt-dlp (pip install yt-dlp). Also runs daily on
GitHub (.github/workflows/sync-manuals.yml).
"""
import json, pathlib, re, subprocess, sys

HERE = pathlib.Path(__file__).resolve().parent
SITE = HERE.parent / "index.html"
TRIPS = HERE / "travel_trips.json"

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
        sys.exit(f"Playlist {playlist} came back empty; index.html left unchanged.")
    return d.get("title") or playlist, entries

def build():
    cfg = json.loads(TRIPS.read_text(encoding="utf-8"))
    out = []
    for t in cfg["trips"]:
        name, entries = fetch(t["playlist"])
        stops = [dict(s, rx=re.compile(s.get("match", ".*"), re.I), videos=[]) for s in t["stops"]]
        dates = []
        for v in entries:
            title = v["title"]
            m = re.match(r"(\d{4})(\d{2})(\d{2})[_\s-]*(.*)", title)
            date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""
            shown = (m.group(4) if m else title).strip() or title
            if date:
                dates.append(date)
            stop = next((s for s in stops if s["rx"].search(title)), None)
            if stop is None:
                print(f"  no stop matched, skipped: {title}")
                continue
            stop["videos"].append([v["id"], shown, date])
        for s in stops:
            s["videos"].sort(key=lambda x: x[2])   # chronological within a city
        if not dates:   # titles carry no date: use the year in the playlist name, if any
            y = re.match(r"(\d{4})", name)
            dates = [y.group(1)] if y else []
        out.append({
            "playlist": t["playlist"],
            "title": t.get("title") or {"en": name, "zh": name},
            "start": min(dates) if dates else "",
            "end": max(dates) if dates else "",
            "count": sum(len(s["videos"]) for s in stops),
            "stops": [{"place": place_key(first(s.get("place"))), "a2": (first(s.get("place")) or "")[:2].upper(),
                       **({"also": [place_key(x) for x in s["place"][1:]]} if isinstance(s.get("place"), list) else {}),
                       "city": s["city"],
                       **({"lat": s["lat"], "lon": s["lon"]} if "lat" in s else {}),
                       "videos": s["videos"]} for s in stops if s["videos"]],
        })
        print(f"{t['playlist']}: {out[-1]['count']} videos -> " +
              ", ".join(f"{s['city']['en']} {len(s['videos'])}" for s in out[-1]["stops"]))
    out.sort(key=lambda x: x["start"], reverse=True)
    return out

def main():
    data = json.dumps({"trips": build()}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    s = SITE.read_text(encoding="utf-8")
    s, n = re.subn(r'(<script id="travel-data" type="application/json">).*?(</script>)',
                   lambda m: m.group(1) + data + m.group(2), s, count=1, flags=re.S)
    assert n == 1, "travel-data block not found in index.html"
    SITE.write_text(s, encoding="utf-8")
    print(f"Updated {SITE.name}")

if __name__ == "__main__":
    main()
