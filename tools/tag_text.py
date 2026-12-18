"""Give the hand-written text of the pages a stable id (data-x="12") so the edit mode (edit.js) can
find it in the source when saving. Run again after adding text by hand; ids already given stay.

Tagged, inside <main> only: <span class="en"> / <span class="zh"> (the text you edit), list items
<li> and project / YouTube cards (<div class="card">, so they can be copied or removed). Skipped:
<script>/<style>, and the parts the sync scripts rewrite (the manuals list on the home page).
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = ["index.html", "life.html", "gallery.html"]
TAG = re.compile(r'<(span class="(?:en|zh)"|li|div class="card")(?=[\s>])(?![^>]*\bdata-x=)')
SKIP = [re.compile(r"<script\b.*?</script>", re.S), re.compile(r"<style\b.*?</style>", re.S),
        re.compile(r'<div class="grid2 manuals">.*?\n    </div>\n    <p id="mnone"', re.S)]


def tag(path):
    s = path.read_text(encoding="utf-8")
    a, b = s.find("<main"), s.find("</main>")
    if a < 0 or b < 0:
        return 0
    skip = [(m.start(), m.end()) for rx in SKIP for m in rx.finditer(s)]
    used = [int(x) for x in re.findall(r'data-x="(\d+)"', s)]
    n = [max(used, default=0)]
    def add(m):
        if not a < m.start() < b or any(x <= m.start() < y for x, y in skip):
            return m.group(0)
        n[0] += 1
        return f'<{m.group(1)} data-x="{n[0]}"'
    new = TAG.sub(add, s)
    if new != s:
        path.write_text(new, encoding="utf-8", newline="\n")
    return n[0] - max(used, default=0)


if __name__ == "__main__":
    for p in PAGES:
        print(p, tag(ROOT / p), "new ids")
