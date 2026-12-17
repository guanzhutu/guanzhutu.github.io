"""Write tools/organize_gallery.gs: a Google Apps Script that sorts the Drive Gallery folder the way
the website groups it (run tools/update_gallery.py first, so gallery.html is current).

  Gallery/<year>/                    lone photos and 日常照片 (daily life) photos
  Gallery/<year>/<date>_<event>/     one folder per event card

Moving files is not possible through the Drive connector (its access scope cannot move files it did
not create), so the script runs in the owner's own account: open https://script.google.com, New
project, paste the file, run organizeGallery. Moving keeps each file's id, so nothing is downloaded
again; the page looks the same afterwards.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOLDER = "1gvKqrPBq_145e2zQhaQ-xMj2NNVDB_Os"
OUT = ROOT / "tools" / "organize_gallery.gs"


def main():
    html = (ROOT / "gallery.html").read_text(encoding="utf-8")
    data = json.loads(re.search(r'gallery-data" type="application/json">(.*?)</script>', html, re.S).group(1))["events"]
    state = json.loads((ROOT / "tools" / "gallery.json").read_text(encoding="utf-8"))
    moves = []
    for e in data:
        daily = e["t"]["zh"] == "日常照片"
        for p in e["photos"]:
            year = (p["d"] or e["d"])[:4] or "Undated"
            target = year if daily or len(e["photos"]) == 1 else f'{year}/{e["d"]}_{e["t"]["zh"]}'
            if target.split("/")[-1] != state[p["id"]]["folder"]:
                moves.append([p["id"], target])
    if not moves:
        print("Drive already matches the page; nothing to move.")
        OUT.unlink(missing_ok=True)
        return
    OUT.write_text(f"""// Sorts the Gallery folder on Google Drive like the website groups it ({len(moves)} photos).
// script.google.com -> New project -> paste this -> Run "organizeGallery" -> allow access.
const ROOT = '{FOLDER}';
const MOVES = [
{(","+chr(10)).join(json.dumps(m, ensure_ascii=False) for m in moves)}
];

function organizeGallery() {{
  const root = DriveApp.getFolderById(ROOT), made = {{}};
  const folder = path => made[path] || (made[path] = path.split('/').reduce((f, name) => {{
    const it = f.getFoldersByName(name);
    return it.hasNext() ? it.next() : f.createFolder(name);
  }}, root));
  let n = 0;
  for (const [id, path] of MOVES) {{
    try {{ DriveApp.getFileById(id).moveTo(folder(path)); n++; }}
    catch (e) {{ Logger.log('not moved: ' + id + ' ' + e); }}
  }}
  Logger.log('moved ' + n + ' of ' + MOVES.length + ' photos');
}}
""", encoding="utf-8", newline="\n")
    print(f"{len(moves)} photos to move -> {OUT}")


if __name__ == "__main__":
    main()
