"""Build private.html: a password-locked page for the website.

You write the page in private/content.html (that folder is NOT uploaded to GitHub, see .gitignore).
This script encrypts it with your password (PBKDF2-SHA256 600k rounds -> AES-256-GCM) and writes
private.html, which only holds the encrypted text. The browser decrypts it after the password is typed;
without the password nobody (GitHub, search engines, visitors reading the source) can read it.

Images: put them in private/ and use <img src="photo.jpg"> in content.html; they are embedded
inside the encrypted page, so they are not public either.

Run:  python tools/lock_private.py        (asks for the password twice; it is not stored anywhere)
Then: commit and push private.html.

Forgot the password? Run this again with a new one; the old private.html is replaced.
"""
import base64, getpass, mimetypes, os, pathlib, re, sys
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "private"
SRC = SRC_DIR / "content.html"
OUT = ROOT / "private.html"
ROUNDS = 600_000

STARTER = """<h1>Private</h1>
<p>這一頁只有知道密碼的人看得到。直接改這個檔案（private/content.html），再執行 python tools/lock_private.py。</p>
<h2>範例</h2>
<ul>
  <li><a href="https://drive.google.com/" target="_blank" rel="noopener">連結</a></li>
</ul>
"""

def inline_images(html):
    """<img src="x.jpg"> with a file in private/ -> data: URI, so the image is encrypted too."""
    def sub(m):
        src = m.group(2)
        f = SRC_DIR / src
        if re.match(r"^[a-z]+:|^//", src) or not f.is_file():
            return m.group(0)
        mime = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        return f'{m.group(1)}data:{mime};base64,{base64.b64encode(f.read_bytes()).decode()}{m.group(3)}'
    return re.sub(r'(<img\b[^>]*?\bsrc=")([^"]+)(")', sub, html, flags=re.I)

def main():
    if not SRC.exists():
        SRC_DIR.mkdir(exist_ok=True)
        SRC.write_text(STARTER, encoding="utf-8")
        print(f"Created {SRC} - write your page there, then run this again.")
        return
    pw = os.environ.get("LOCK_PASSWORD")   # for tests only; normally typed below
    if not pw:
        pw = getpass.getpass("Password: ")
        if pw != getpass.getpass("Again: "):
            sys.exit("Passwords differ, nothing written.")
    if len(pw) < 8:
        sys.exit("Use at least 8 characters (longer is safer: anyone can try passwords offline).")
    body = inline_images(SRC.read_text(encoding="utf-8")).encode("utf-8")
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ROUNDS).derive(pw.encode("utf-8"))
    ct = AESGCM(key).encrypt(iv, body, None)
    b64 = lambda b: base64.b64encode(b).decode()
    page = TEMPLATE.replace("%SALT%", b64(salt)).replace("%IV%", b64(iv)).replace("%CT%", b64(ct)).replace("%ROUNDS%", str(ROUNDS))
    OUT.write_text(page, encoding="utf-8")
    print(f"Wrote {OUT.name} ({len(page) // 1024} KB). Commit and push it; private/ stays on this PC.")

TEMPLATE = r"""<!doctype html>
<html lang="zh-Hant" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>Private · Guan-Zhu Tu</title>
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<script>try { const t = localStorage.getItem('theme'); if (t) document.documentElement.dataset.theme = t; } catch (e) {}</script>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Noto+Sans+TC:wght@400;500;700&display=swap" rel="stylesheet">
<style>
  :root { --bg: #f7f8fa; --bg-2: #eef1f5; --surface: #fff; --text: #15171c; --muted: #5d6470; --line: #e2e6ec; --accent: #0e7490; --err: #b91c1c; }
  :root[data-theme="dark"] { --bg: #0b0d12; --bg-2: #10131a; --surface: #141821; --text: #eceef3; --muted: #9aa2b1; --line: #232a36; --accent: #22d3ee; --err: #f87171; }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--text); font-family: Inter, "Noto Sans TC", system-ui, sans-serif; line-height: 1.7; }
  a { color: var(--accent); }
  header { max-width: 880px; margin: 0 auto; padding: 20px 16px; display: flex; justify-content: space-between; align-items: center; }
  header a { text-decoration: none; font-weight: 600; color: var(--text); }
  header button { font: inherit; font-size: 14px; background: none; border: 1px solid var(--line); color: var(--muted); border-radius: 8px; padding: 4px 12px; cursor: pointer; }
  main { max-width: 880px; margin: 0 auto; padding: 0 16px 64px; }
  .lock { max-width: 360px; margin: 12vh auto 0; background: var(--surface); border: 1px solid var(--line); border-radius: 14px; padding: 28px; text-align: center; }
  .lock h1 { font-size: 20px; margin: 0 0 6px; }
  .lock p { color: var(--muted); font-size: 14px; margin: 0 0 18px; }
  .lock input[type=password] { width: 100%; font: inherit; padding: 10px 12px; border: 1px solid var(--line); border-radius: 8px; background: var(--bg); color: var(--text); }
  .lock label { display: flex; gap: 6px; align-items: center; justify-content: center; font-size: 13px; color: var(--muted); margin: 10px 0 0; }
  .lock button { width: 100%; margin-top: 14px; font: inherit; font-weight: 600; padding: 10px; border: 0; border-radius: 8px; background: var(--accent); color: #fff; cursor: pointer; }
  .lock button:disabled { opacity: .6; cursor: wait; }
  .err { color: var(--err); font-size: 14px; min-height: 1.5em; margin: 10px 0 0; }
  #content img { max-width: 100%; height: auto; border-radius: 8px; }
  #content table { border-collapse: collapse; } #content td, #content th { border: 1px solid var(--line); padding: 6px 10px; }
</style>
</head>
<body>
<header><a href="./">← Guan-Zhu Tu 凃冠竹</a><button type="button" id="logout" hidden>上鎖 Lock</button></header>
<main>
  <form class="lock" id="lock">
    <h1>🔒 Private</h1>
    <p>請輸入密碼 · Enter the password</p>
    <input type="password" id="pw" autocomplete="current-password" aria-label="Password" required autofocus>
    <label><input type="checkbox" id="remember"> 在這台裝置記住 · Remember on this device</label>
    <button type="submit">解鎖 Unlock</button>
    <div class="err" id="err" role="alert"></div>
  </form>
  <article id="content" hidden></article>
</main>
<script>
(() => {
  const SALT = '%SALT%', IV = '%IV%', CT = '%CT%', ROUNDS = %ROUNDS%;
  const KEY_NAME = 'private-key-' + SALT.slice(0, 8);   // a new lock (new salt) forgets old saved keys
  const bytes = b => Uint8Array.from(atob(b), c => c.charCodeAt(0));
  const $ = id => document.getElementById(id);
  const store = {
    get: () => { try { return sessionStorage.getItem(KEY_NAME) || localStorage.getItem(KEY_NAME); } catch (e) { return null; } },
    set: (v, keep) => { try { (keep ? localStorage : sessionStorage).setItem(KEY_NAME, v); } catch (e) {} },
    clear: () => { try { sessionStorage.removeItem(KEY_NAME); localStorage.removeItem(KEY_NAME); } catch (e) {} },
  };
  const derive = async pw => {
    const base = await crypto.subtle.importKey('raw', new TextEncoder().encode(pw), 'PBKDF2', false, ['deriveBits']);
    return new Uint8Array(await crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt: bytes(SALT), iterations: ROUNDS }, base, 256));
  };
  const open = async raw => {
    const key = await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['decrypt']);
    const html = new TextDecoder().decode(await crypto.subtle.decrypt({ name: 'AES-GCM', iv: bytes(IV) }, key, bytes(CT)));
    $('content').innerHTML = html; $('content').hidden = false; $('lock').hidden = true; $('logout').hidden = false;
  };
  const toB64 = u => btoa(String.fromCharCode(...u));
  const saved = store.get();
  if (saved) open(bytes(saved)).catch(store.clear);
  $('lock').addEventListener('submit', async e => {
    e.preventDefault();
    const btn = e.target.querySelector('button[type=submit]'); btn.disabled = true; $('err').textContent = '';
    try {
      const raw = await derive($('pw').value);
      await open(raw);
      store.set(toB64(raw), $('remember').checked);
      $('pw').value = '';
    } catch (err) {
      $('err').textContent = window.isSecureContext ? '密碼錯誤 · Wrong password' : '需要 https 才能解鎖 · Needs https';
    }
    btn.disabled = false;
  });
  $('logout').addEventListener('click', () => { store.clear(); location.reload(); });
})();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
