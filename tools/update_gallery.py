"""Rebuild the photo gallery (gallery.html) from the shared Google Drive folder.

One photo = one event (like a group-site gallery: a picture and what it was).
Drive folder layout (anyone-with-link, no API key needed):
    Gallery/
        2026-11 實驗室聚餐 | Group dinner.jpg   -> event "實驗室聚餐" / "Group dinner", Nov 2026
        2025-03-08 化學年會 | Chemistry Meeting/ -> one event with several photos
            a.jpg, b.heic, ...
        _drafts/                                 -> anything starting with "_" is skipped
Name = "[date] 中文 | English" (English optional); "_" inside a title reads as " · ". The date in the name wins; otherwise the
photo's own EXIF date is used. Camera names (IMG_1234 ...) give an untitled event.

For each new photo: download, rotate upright, shrink to webp (large + thumbnail) and DROP ALL
METADATA (EXIF, GPS), so nothing about where a photo was taken reaches the site. Results go to
images/gallery/<drive id>.webp and <drive id>_t.webp; tools/gallery.json remembers what was
processed so later runs only fetch new photos. Photos removed from Drive are removed here too.

Usage:  python tools/update_gallery.py
"""
import json
import re
import sys
import tempfile
from pathlib import Path

import gdown
from PIL import Image, ImageOps

try:   # iPhone photos
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

FOLDER = "1gvKqrPBq_145e2zQhaQ-xMj2NNVDB_Os"
ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "gallery.html"
OUT = ROOT / "images" / "gallery"
STATE = ROOT / "tools" / "gallery.json"
EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tif", ".tiff"}
BIG, THUMB = 1800, 520   # long edge, px
CAMERA_NAME = re.compile(r"^(IMG|DSC|DSCN|DSCF|PXL|MVIMG|P|DJI|GOPR|Screenshot)?[_\-\s]?\d[\d_\-\s.]*(~\d+)?$", re.I)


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


def photo_date(im, stem):
    try:
        exif = im.getexif()
        raw = exif.get_ifd(0x8769).get(36867) or exif.get(306)   # DateTimeOriginal, else DateTime
        if raw:
            y, mo, d = raw[:10].split(":")
            return f"{y}-{mo}-{d}"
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
    seen = set()
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        # listing only; gdown still creates the folder tree under output, so keep it in tmp
        files = gdown.download_folder(id=FOLDER, output=str(Path(tmp) / "list"), quiet=True, skip_download=True) or []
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
            src = Path(tmp) / (f.id + Path(f.path).suffix.lower())
            if not gdown.download(id=f.id, output=str(src), quiet=True):
                print("  download failed:", f.path)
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

    events = {}   # a folder is one event; a loose photo is an event of its own
    for pid, e in state.items():
        key = e["folder"] or "\0" + pid
        ev = events.setdefault(key, {"src": e["folder"] or e["name"], "photos": []})
        ev["photos"].append({"id": pid, "w": e["w"], "h": e["h"], "d": e["date"]})
    data = []
    for ev in events.values():
        date, title = title_of(ev["src"])
        photos = sorted(ev["photos"], key=lambda p: (p["d"] or "9999", p["id"]))
        if not date:
            dates = sorted(p["d"] for p in photos if p["d"])
            date = dates[0] if dates else ""
        data.append({"t": title, "d": date, "photos": photos})
    data.sort(key=lambda x: x["d"], reverse=True)   # newest event first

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
