"""Rebuild the "Lab Manuals" section of index.html from the YouTube playlist.

Usage (from the Personal_Website folder):
    python tools/update_manuals.py

Needs yt-dlp (pip install yt-dlp). Video titles must start with an instrument tag
in square brackets, e.g. "[UV-Vis] Reflection Measurement Part 1". Tags are grouped
into cards by CATS below; a tag not listed there goes into an "Other" card, so a new
instrument still shows up, and the script prints a note so you can file it properly.
"""
import html, json, pathlib, re, subprocess, sys, urllib.parse, urllib.request

PLAYLIST = "PLdTzv0UsPDUmKgmrBOFFYHhz5m9t3N4yF"
SITE = pathlib.Path(__file__).resolve().parent.parent / "index.html"
STATE = pathlib.Path(__file__).resolve().parent / "manuals_titles.json"   # last accepted full titles

# (card icon, English heading, Chinese heading, [(display name, tag in brackets, extra search words)])
CATS = [
    ("layers", "Synthesis &amp; fabrication", "薄膜製備與元件製作", [
        ("Pulsed Laser Deposition", "Pulse Laser Deposition", "PLD 脈衝雷射"),
        ("Sputter", "Sputter", "濺鍍"),
        ("Spin coater", "Spin Coater", "旋轉塗佈"),
        ("Tube furnace", "Tube Furnace", "管狀爐 高溫爐"),
        ("Box furnace", "Box Furnace", "箱型爐 高溫爐"),
        ("Hydrothermal autoclave", "Hydrothermal Autoclave Reactor", "水熱"),
        ("Electrode fabrication", "Electrode Fabrication", "電極製作")]),
    ("microscope", "Characterization", "材料分析", [
        ("XRD", "XRD", "X-ray diffraction 繞射"),
        ("UV-Vis", "UV-Vis", "absorbance reflectance 吸收 反射"),
        ("Photoluminescence", "Photoluminescence", "PL 螢光"),
        ("Andor", "Andor", "spectrometer camera CCD"),
        ("SEM", "SEM", "電子顯微鏡"),
        ("ICP-MS", "ICP-MS", "ICP 感應耦合電漿"),
        ("Sheet resistance", "Sheet Resistance", "four-point probe 四點探針 片電阻")]),
    ("zap", "(Photo)electrochemistry", "（光）電化學", [
        ("Zahner", "Zahner", "PEC 光電化學"),
        ("Autolab", "Autolab", "PEC potentiostat 電化學"),
        ("Gas chromatography", "Gas Chromatography", "GC 氣相層析")]),
    ("orbit", "Synchrotron (NSRRC)", "同步輻射（NSRRC）", [
        ("XAS", "XAS", "X-ray absorption 吸收光譜"),
        ("RIXS", "RIXS", "resonant inelastic scattering")]),
    ("chart-line", "Data analysis", "數據分析", [
        ("CasaXPS", "CasaXPS", "XPS fitting"),
        ("Igor Pro", "Igor Pro", "fitting"),
        ("ImageJ", "ImageJ", "image analysis 影像")]),
]

def key(tag):
    return re.sub(r"[\s_\-]+", "", tag.lower())

def fmt(sec):
    if not sec:
        return ""
    sec = int(sec); h, m, s = sec // 3600, sec // 60 % 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"

def fetch():
    r = subprocess.run([sys.executable, "-m", "yt_dlp", "--flat-playlist", "-J",
                        f"https://www.youtube.com/playlist?list={PLAYLIST}"],
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        sys.exit("yt-dlp failed:\n" + r.stderr[-2000:])
    entries = [e for e in json.loads(r.stdout)["entries"]
               if e.get("title") not in (None, "[Private video]", "[Deleted video]")]
    if not entries:   # never wipe the section because of a bad fetch
        sys.exit("Playlist came back empty; index.html left unchanged.")
    return entries

def oembed_title(vid):
    url = "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(f"https://www.youtube.com/watch?v={vid}")
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            return json.load(r)["title"]
    except Exception as ex:
        print(f"  oEmbed failed for {vid}: {ex}")
        return None

def reconcile(entries):
    """YouTube's playlist listing is sometimes served from a stale cache (seen on GitHub's
    servers), which would undo a rename. Accept a changed title only when the video's own
    oEmbed title agrees; otherwise keep the last accepted title and try again next run."""
    prev = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    for v in entries:
        old = prev.get(v["id"])
        if old is None or old == v["title"]:
            continue
        check = oembed_title(v["id"])
        if check == v["title"]:
            print(f"  renamed: {old!r} -> {v['title']!r}")
        else:
            print(f"  kept {old!r} (playlist says {v['title']!r}, video page says {check!r})")
            v["title"] = old
    STATE.write_text(json.dumps({v["id"]: v["title"] for v in entries}, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    return entries

def build(entries):
    e = html.escape
    groups, order = {}, []
    for v in entries:
        m = re.match(r"\s*\[([^\]]+)\]\s*[_\-:]?\s*(.*)", v["title"])
        tag, rest = (m.group(1), m.group(2)) if m else ("Other", v["title"])
        k = key(tag)
        if k not in groups:
            groups[k] = (tag, []); order.append(k)
        groups[k][1].append((v["id"], rest.strip() or "Full tutorial", fmt(v.get("duration"))))

    cats = [list(c) for c in CATS]
    known = {key(t) for c in CATS for _, t, _ in c[3]}
    extra = [k for k in order if k not in known]
    if extra:
        print("Not in CATS (shown under 'Other'):", ", ".join(groups[k][0] for k in extra))
        cats.append(["file-text", "Other", "其他", [(groups[k][0], groups[k][0], "") for k in extra]])

    cards, total = [], 0
    for ic, en, zh, items in cats:
        rows = []
        for name, tag, kw in items:
            g = groups.get(key(tag))
            if not g:
                print(f"No videos for [{tag}] - skipped"); continue
            total += len(g[1])
            lis = "".join(
                f'<li><a href="https://www.youtube.com/watch?v={vid}&amp;list={PLAYLIST}"><span>{e(t)}</span>'
                + (f"<time>{ln}</time>" if ln else "") + "</a></li>" for vid, t, ln in g[1])
            rows.append(f'          <details data-k="{e((name + " " + kw).strip())}"><summary>{name}<b>{len(g[1])}</b></summary><ol>{lis}</ol></details>')
        if rows:
            cards.append(f'''      <div class="card">
        <h3><svg class="ic" aria-hidden="true"><use href="#i-{ic}"/></svg><span class="en">{en}</span><span class="zh">{zh}</span></h3>
        <div class="mlist">
{chr(10).join(rows)}
        </div>
      </div>''')
    return "\n".join(cards), total

def main():
    s = SITE.read_text(encoding="utf-8")
    cards, total = build(reconcile(fetch()))
    s, n = re.subn(r'(<div class="grid2 manuals">\n).*?(\n    </div>\n    <p id="mnone")',
                   lambda m: m.group(1) + cards + m.group(2), s, count=1, flags=re.S)
    assert n == 1, "Lab Manuals card grid not found in index.html"
    s = re.sub(r"\d+ instrument and data-analysis tutorials", f"{total} instrument and data-analysis tutorials", s)
    s = re.sub(r"錄製整理的 \d+ 部", f"錄製整理的 {total} 部", s)
    s = re.sub(r"\d+ instrument tutorials", f"{total} instrument tutorials", s)
    s = re.sub(r"\d+ 部儀器教學", f"{total} 部儀器教學", s)
    SITE.write_text(s, encoding="utf-8")
    print(f"Updated {SITE.name}: {total} videos")

if __name__ == "__main__":
    main()
