"""tools/needs_attention.md: what the nightly syncs could not finish on their own.

Each sync script rewrites only its own section (between <!-- name --> markers), so the
travel-map sync and the gallery sync can both write to the same file. Read it in the daytime
and fix everything in one pass (daily_places.json for clips, gallery_titles.json for titles).
"""
import datetime
import pathlib
import re

FILE = pathlib.Path(__file__).resolve().parent / "needs_attention.md"
HEAD = ("# Needs attention\n\n"
        "Written by the nightly GitHub syncs (no Claude usage). Empty sections mean nothing to do.\n")


def write_section(name, title, lines):
    text = FILE.read_text(encoding="utf-8") if FILE.exists() else HEAD
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    body = "\n".join(f"- {x}" for x in lines) if lines else "_Nothing to do._"
    block = f"<!-- {name} -->\n## {title} ({len(lines)})\n\nChecked {stamp} UTC.\n\n{body}\n<!-- /{name} -->"
    pat = re.compile(rf"<!-- {re.escape(name)} -->.*?<!-- /{re.escape(name)} -->", re.S)
    old = pat.search(text)
    if old:
        # keep the file unchanged when only the date would change, so quiet nights make no commit
        if re.sub(r"Checked \S+ UTC", "", old.group(0)) == re.sub(r"Checked \S+ UTC", "", block):
            return
        text = text[:old.start()] + block + text[old.end():]
    else:
        text = text.rstrip("\n") + "\n\n" + block + "\n"
    FILE.write_text(text, encoding="utf-8", newline="\n")
