"""Build dmv/: the California DMV (Chinese) quiz app, locked with the private.html password.

The app, its 305 questions and its images are packed into dmv/data.bin and encrypted
(PBKDF2-SHA256 -> AES-256-GCM), so the public repo only holds encrypted bytes. dmv/index.html is a
small loader: it asks for the password (or reuses the key private.html saved in this browser, because
both use the same salt), decrypts data.bin and starts the app.

Source: ../DMV_Quiz/web/ (index.html, questions.json, img/). Change the app there, then run:
    python tools/lock_dmv.py          (asks for the password; it is not stored anywhere)
lock_private.py also runs this automatically with the same password, so after re-locking
private.html (which picks a new salt) the quiz keeps sharing the saved key.
"""
import base64, getpass, json, mimetypes, os, pathlib, re, struct, sys
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT.parent / "DMV_Quiz" / "web"
PRIVATE = ROOT / "private.html"
OUT = ROOT / "dmv"
ROUNDS = 600_000
MAGIC = b"DMV1"

# The app is patched in the browser: images and questions come from decrypted blobs, not files.
PATCH_IMG = '"img/" + p.split("/").pop()'
PATCH_Q = 'fetch("questions.json")'


def derive(pw, salt, rounds):
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=rounds).derive(pw.encode("utf-8"))


def private_salt(pw):
    """Salt and rounds of private.html, after checking that pw really opens it (catches typos)."""
    if not PRIVATE.exists():
        return None
    page = PRIVATE.read_text(encoding="utf-8")
    get = lambda name: re.search(r"\b" + name + r" = '([^']+)'", page).group(1)
    salt, iv, ct = (base64.b64decode(get(n)) for n in ("SALT", "IV", "CT"))
    rounds = int(re.search(r"\bROUNDS = (\d+)", page).group(1))
    key = derive(pw, salt, rounds)
    try:
        AESGCM(key).decrypt(iv, ct, None)
    except Exception:
        sys.exit("This password does not open private.html, nothing written.")
    return salt, rounds, key


def pack():
    app = (SRC / "index.html").read_text(encoding="utf-8")
    for s in (PATCH_IMG, PATCH_Q):
        if s not in app:
            sys.exit(f"The app changed: {s!r} not found in {SRC / 'index.html'}; update tools/lock_dmv.py.")
    app = app.replace("<head>", '<head>\n<meta name="robots" content="noindex, nofollow">', 1)
    files, blobs, off = [], [], 0
    def add(name, data, mime):
        nonlocal off
        files.append([name, mime, off, len(data)]); blobs.append(data); off += len(data)
    add("questions.json", (SRC / "questions.json").read_bytes(), "application/json")
    for f in sorted((SRC / "img").iterdir()):
        if f.is_file():
            add("img/" + f.name, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")
    head = json.dumps({"app": app, "files": files, "patch": [PATCH_IMG, PATCH_Q]}, ensure_ascii=False).encode("utf-8")
    return struct.pack(">I", len(head)) + head + b"".join(blobs), len(files) - 1


def build(pw):
    if not (SRC / "index.html").exists():
        sys.exit(f"Quiz source not found: {SRC}")
    got = private_salt(pw)
    if got:
        salt, rounds, key = got
    else:
        salt, rounds = os.urandom(16), ROUNDS
        key = derive(pw, salt, rounds)
    body, n_img = pack()
    iv = os.urandom(12)
    data = MAGIC + struct.pack(">I", rounds) + salt + iv + AESGCM(key).encrypt(iv, body, None)
    OUT.mkdir(exist_ok=True)
    (OUT / "data.bin").write_bytes(data)
    (OUT / "index.html").write_text(LOADER, encoding="utf-8")
    print(f"Wrote dmv/data.bin ({len(data) // 1024} KB, {n_img} images) and dmv/index.html."
          + ("" if got else " (private.html not found: own salt, no shared saved key)"))


def main():
    pw = os.environ.get("LOCK_PASSWORD")   # for tests only; normally typed below
    if not pw:
        pw = getpass.getpass("Password (same as private.html): ")
    if len(pw) < 8:
        sys.exit("Use at least 8 characters.")
    build(pw)


LOADER = r"""<!doctype html>
<html lang="zh-Hant" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="robots" content="noindex, nofollow">
<title>加州駕照刷題 · Private</title>
<link rel="icon" href="../favicon.svg" type="image/svg+xml">
<script>try { const t = localStorage.getItem('theme'); if (t) document.documentElement.dataset.theme = t; } catch (e) {}</script>
<style>
  :root { --bg: #f7f8fa; --surface: #fff; --text: #15171c; --muted: #5d6470; --line: #e2e6ec; --accent: #0e7490; --err: #b91c1c; }
  :root[data-theme="dark"] { --bg: #0b0d12; --surface: #141821; --text: #eceef3; --muted: #9aa2b1; --line: #232a36; --accent: #22d3ee; --err: #f87171; }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--text); font-family: Inter, "Noto Sans TC", system-ui, sans-serif; line-height: 1.7; }
  header { max-width: 960px; margin: 0 auto; padding: 20px 16px; }
  header a { text-decoration: none; font-weight: 600; color: var(--text); }
  .lock { max-width: 360px; margin: 10vh auto 0; background: var(--surface); border: 1px solid var(--line); border-radius: 14px; padding: 28px; text-align: center; }
  .lock h1 { font-size: 20px; margin: 0 0 6px; }
  .lock p { color: var(--muted); font-size: 14px; margin: 0 0 18px; }
  .lock input[type=password] { width: 100%; font: inherit; padding: 10px 12px; border: 1px solid var(--line); border-radius: 8px; background: var(--bg); color: var(--text); }
  .lock label { display: flex; gap: 6px; align-items: center; justify-content: center; font-size: 13px; color: var(--muted); margin: 10px 0 0; }
  .lock button { width: 100%; margin-top: 14px; font: inherit; font-weight: 600; padding: 10px; border: 0; border-radius: 8px; background: var(--accent); color: #fff; cursor: pointer; }
  .lock button:disabled { opacity: .6; cursor: wait; }
  .err { color: var(--err); font-size: 14px; min-height: 1.5em; margin: 10px 0 0; }
  .wait { text-align: center; color: var(--muted); margin-top: 18vh; }
</style>
</head>
<body>
<header><a href="../private.html">← Private</a></header>
<p class="wait" id="wait">載入中… · Loading…</p>
<form class="lock" id="lock" hidden>
  <h1>🚗 加州駕照刷題</h1>
  <p>請輸入 Private 頁面的密碼<br>Enter the Private page password</p>
  <input type="password" id="pw" autocomplete="current-password" aria-label="Password" required>
  <label><input type="checkbox" id="remember"> 在這台裝置記住 · Remember on this device</label>
  <button type="submit">解鎖 Unlock</button>
  <div class="err" id="err" role="alert"></div>
</form>
<script>
(async () => {
  const $ = id => document.getElementById(id);
  const toB64 = u => { let s = ''; for (let i = 0; i < u.length; i += 8192) s += String.fromCharCode(...u.subarray(i, i + 8192)); return btoa(s); };
  const fromB64 = b => Uint8Array.from(atob(b), c => c.charCodeAt(0));
  let buf;
  try {
    const r = await fetch('data.bin', { cache: 'no-cache' });
    if (!r.ok) throw 0;
    buf = new Uint8Array(await r.arrayBuffer());
  } catch (e) { $('wait').textContent = '題庫載入失敗，請重新整理 · Could not load, please reload'; return; }
  if (new TextDecoder().decode(buf.subarray(0, 4)) !== 'DMV1') { $('wait').textContent = '檔案格式錯誤 · Bad data file'; return; }
  const rounds = new DataView(buf.buffer, buf.byteOffset + 4, 4).getUint32(0);
  const salt = buf.slice(8, 24), iv = buf.slice(24, 36), ct = buf.subarray(36);
  const KEY_NAME = 'private-key-' + toB64(salt).slice(0, 8);   // same name as private.html, so its saved key works here
  const store = {
    get: () => { try { return sessionStorage.getItem(KEY_NAME) || localStorage.getItem(KEY_NAME); } catch (e) { return null; } },
    set: (v, keep) => { try { (keep ? localStorage : sessionStorage).setItem(KEY_NAME, v); } catch (e) {} },
    clear: () => { try { sessionStorage.removeItem(KEY_NAME); localStorage.removeItem(KEY_NAME); } catch (e) {} },
  };
  const derive = async pw => {
    const base = await crypto.subtle.importKey('raw', new TextEncoder().encode(pw), 'PBKDF2', false, ['deriveBits']);
    return new Uint8Array(await crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt, iterations: rounds }, base, 256));
  };
  const decrypt = async raw => {
    const key = await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['decrypt']);
    return new Uint8Array(await crypto.subtle.decrypt({ name: 'AES-GCM', iv }, key, ct));
  };
  const start = plain => {
    const n = new DataView(plain.buffer, plain.byteOffset, 4).getUint32(0);
    const M = JSON.parse(new TextDecoder().decode(plain.subarray(4, 4 + n)));
    const base = 4 + n, url = {};
    for (const [name, mime, off, len] of M.files) url[name] = URL.createObjectURL(new Blob([plain.subarray(base + off, base + off + len)], { type: mime }));
    const img = {}; Object.keys(url).forEach(k => { if (k.startsWith('img/')) img[k.slice(4)] = url[k]; });
    const app = M.app.replace(M.patch[0], '(' + JSON.stringify(img) + ')[p.split("/").pop()]')
                     .replace(M.patch[1], 'fetch(' + JSON.stringify(url['questions.json']) + ')');
    document.open(); document.write(app); document.close();
  };
  const saved = store.get();
  if (saved) {
    try { start(await decrypt(fromB64(saved))); return; } catch (e) { store.clear(); }
  }
  $('wait').hidden = true; $('lock').hidden = false; $('pw').focus();
  $('lock').addEventListener('submit', async e => {
    e.preventDefault();
    const btn = e.target.querySelector('button[type=submit]'); btn.disabled = true; $('err').textContent = '';
    let raw, plain;
    try { raw = await derive($('pw').value); plain = await decrypt(raw); }
    catch (err) {
      $('err').textContent = window.isSecureContext ? '密碼錯誤 · Wrong password' : '需要 https 才能解鎖 · Needs https';
      btn.disabled = false; return;
    }
    store.set(toB64(raw), $('remember').checked);
    start(plain);
  });
})();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
