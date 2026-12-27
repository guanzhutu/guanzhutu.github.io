"""Rebuild the memes page (memes.html) from the shared Google Drive "Meme" folder.

Drive folder layout (anyone-with-link, no API key needed):
    Meme/
        實驗失敗 | When the XRD has no peaks.png   -> caption "實驗失敗" / "When the XRD has no peaks"
        IMG_1234.jpg                             -> no caption (camera / screenshot names)
        some_folder/a.gif                        -> sub-folders are fine; their name is not shown
        _drafts/                                 -> anything starting with "_" is skipped
Caption = "中文 | English" (either side optional); "_" inside a name reads as a space.

Each new image is downloaded, shrunk to webp (large + thumbnail; GIFs stay animated) and saved
WITHOUT any metadata (EXIF, GPS). Results go to images/memes/<drive id>.webp and <drive id>_t.webp;
tools/memes.json remembers what was processed (and when it first appeared, for newest-first order),
so later runs only fetch new images. Images removed from Drive are removed here too.

Usage:  python tools/update_memes.py
"""
import json
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import gdown
from PIL import Image, ImageOps, ImageSequence

try:   # iPhone photos
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

FOLDER = "1IimsKuGu28LFvo-aN6QrHWjOoqIvDnyD"
ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "memes.html"
OUT = ROOT / "images" / "memes"
STATE = ROOT / "tools" / "memes.json"
EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic", ".heif", ".bmp"}
BIG, THUMB = 1400, 560   # long edge, px
CAMERA_NAME = re.compile(r"^(IMG|DSC|PXL|MVIMG|Screenshot|螢幕擷取畫面|截圖|image|photo|unnamed|download)?[_\-\s]*[\d_\-\s.()]*(~\d+)?$", re.I)


def caption(stem):
    """'實驗失敗 | When the XRD has no peaks' -> {'zh': ..., 'en': ...}; camera names -> None."""
    if CAMERA_NAME.match(stem):
        return None
    zh, _, en = stem.partition("|")
    zh, en = (re.sub(r"[\s_]+", " ", x).strip(" -") for x in (zh, en))
    if not zh and not en:
        return None
    return {"zh": zh or en, "en": en or zh}


def save(src, big, thumb):
    """Write both webp sizes; returns (w, h, animated). No exif= argument, so metadata is dropped."""
    im = Image.open(src)
    if getattr(im, "is_animated", False) and im.n_frames > 1:
        frames, durations = [], []
        for fr in ImageSequence.Iterator(im):
            frames.append(fr.convert("RGBA"))
            durations.append(fr.info.get("duration", 80))
        size = None
        for path, edge, q in ((big, BIG, 80), (thumb, THUMB, 70)):
            out = []
            for fr in frames:
                f = fr.copy()
                f.thumbnail((edge, edge), Image.LANCZOS)
                out.append(f)
            out[0].save(path, "WEBP", save_all=True, append_images=out[1:], duration=durations,
                        loop=0, quality=q, method=4)
            size = size or out[0].size
        return size[0], size[1], True
    im = ImageOps.exif_transpose(im)
    im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
    size = None
    for path, edge, q in ((big, BIG, 84), (thumb, THUMB, 76)):
        f = im.copy()
        f.thumbnail((edge, edge), Image.LANCZOS)
        f.save(path, "WEBP", quality=q, method=6)
        size = size or f.size
    return size[0], size[1], False


def main():
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    OUT.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with tempfile.TemporaryDirectory() as tmp:
        try:
            files = gdown.download_folder(id=FOLDER, output=str(Path(tmp) / "list"), quiet=True, skip_download=True) or []
        except Exception as e:   # an empty folder makes gdown raise; anything else: keep the page as it is
            if "empty" not in str(e).lower() and "no files" not in str(e).lower():
                print("Could not list the Drive folder:", e, file=sys.stderr)
                return 1
            files = []
        seen = set()
        for i, f in enumerate(files):
            rel = Path(f.path)
            if any(p.startswith("_") for p in rel.parts) or rel.suffix.lower() not in EXT:
                continue
            seen.add(f.id)
            t = caption(rel.stem)
            if f.id in state and (OUT / f"{f.id}.webp").exists():
                state[f.id]["t"] = t   # a renamed file only changes its caption
                state[f.id]["o"] = i
                continue
            src = Path(tmp) / f"{f.id}{rel.suffix.lower()}"
            if not gdown.download(id=f.id, output=str(src), quiet=True):
                print("skip (download failed):", rel, file=sys.stderr)
                continue
            try:
                w, h, anim = save(src, OUT / f"{f.id}.webp", OUT / f"{f.id}_t.webp")
            except Exception as e:
                print("skip (not an image):", rel, e, file=sys.stderr)
                continue
            state[f.id] = {"t": t, "w": w, "h": h, "a": anim, "added": now, "o": i}
            print("added:", rel)
    for pid in [k for k in state if k not in seen]:   # removed from Drive
        for suf in ("", "_t"):
            (OUT / f"{pid}{suf}.webp").unlink(missing_ok=True)
        del state[pid]
        print("removed:", pid)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")

    items = sorted(state.items(), key=lambda kv: (kv[1]["added"], -kv[1].get("o", 0)), reverse=True)
    data = {"memes": [{"id": k, "t": v["t"], "w": v["w"], "h": v["h"], **({"a": 1} if v.get("a") else {})} for k, v in items]}
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = PAGE.read_text(encoding="utf-8")
    new = re.sub(r'(<script id="meme-data" type="application/json">).*?(</script>)',
                 lambda m: m.group(1) + blob + m.group(2), html, count=1, flags=re.S)
    if new != html:
        PAGE.write_text(new, encoding="utf-8")
    print(f"{len(items)} memes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
