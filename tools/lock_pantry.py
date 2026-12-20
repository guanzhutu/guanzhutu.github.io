"""Build pantry/data.bin: the Pantry Ledger (食帳本) page, locked with the private.html password.

The page, a snapshot of its data (data/data.json) and the product pictures are packed into one
encrypted file (PBKDF2-SHA256 -> AES-256-GCM, same salt as private.html), so the public repo only
holds encrypted bytes. private.html opens it from its card under 其他 · Other.

On the website the page shows the snapshot taken when this ran. To see and edit the live Google Sheet,
open ⚙ in the page and paste the Apps Script URL and password once per browser (kept only in that
browser, never in this repo).

Source: ../Pantry_Ledger/ (index.html, data/data.json, images/). Refresh the data there
(python update_data.py), then re-lock:
    python tools/lock_pantry.py       (asks for the password; it is not stored anywhere)
lock_private.py also runs this automatically with the same password.
"""
import base64, getpass, json, mimetypes, os, pathlib, struct, sys
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import lock_dmv   # same key handling (derive, private_salt)

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT.parent / "Pantry_Ledger"
OUT = ROOT / "pantry"
MAGIC = b"PAN1"

DATA_JS = '<script src="data/data.js"></script>'
LAN_JS = '<script src="data/lan.js"></script>'   # this PC's Wi-Fi address: not needed on the website
FETCH_SNAP = 'fetch("data/data.json", { cache: "no-store" })'


def pack():
    app = (SRC / "index.html").read_text(encoding="utf-8")
    for s in (DATA_JS, LAN_JS, FETCH_SNAP):
        if s not in app:
            sys.exit(f"The page changed: {s!r} not found in {SRC / 'index.html'}; update tools/lock_pantry.py.")
    data = json.loads((SRC / "data" / "data.json").read_text(encoding="utf-8"))
    n_img, cache = 0, {}
    for it in data.get("items", []) + data.get("nonfood", []):
        p = it.get("img") or ""
        f = SRC / p
        if p.startswith("images/") and f.is_file():
            if p not in cache:
                mime = mimetypes.guess_type(f.name)[0] or "image/jpeg"
                cache[p] = f"data:{mime};base64," + base64.b64encode(f.read_bytes()).decode()
                n_img += 1
            it["img"] = cache[p]
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    app = (app.replace("<head>", '<head>\n<meta name="robots" content="noindex, nofollow">', 1)
              .replace(DATA_JS, "<script>window.GROCERY_DATA = " + blob + ";</script>", 1)
              .replace(LAN_JS, "", 1)
              .replace(FETCH_SNAP, "Promise.reject()", 1))   # the snapshot is inside the page already
    head = json.dumps({"app": app, "files": [], "patch": []}, ensure_ascii=False).encode("utf-8")
    return struct.pack(">I", len(head)) + head, n_img, len(data.get("items", []))


def build(pw):
    if not (SRC / "index.html").exists():
        sys.exit(f"Pantry Ledger not found: {SRC}")
    got = lock_dmv.private_salt(pw)
    if not got:
        sys.exit("private.html not found: lock it first (python tools/lock_private.py).")
    salt, rounds, key = got
    body, n_img, n_items = pack()
    iv = os.urandom(12)
    data = MAGIC + struct.pack(">I", rounds) + salt + iv + AESGCM(key).encrypt(iv, body, None)
    OUT.mkdir(exist_ok=True)
    (OUT / "data.bin").write_bytes(data)
    print(f"Wrote pantry/data.bin ({len(data) // 1024} KB, {n_items} items, {n_img} pictures).")


def main():
    pw = os.environ.get("LOCK_PASSWORD")   # for tests only; normally typed below
    if not pw:
        pw = getpass.getpass("Password (same as private.html): ")
    build(pw)


if __name__ == "__main__":
    main()
