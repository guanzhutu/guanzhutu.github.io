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
    try:   # the DMV quiz (dmv/) uses the same password and salt; re-lock it so the saved key keeps working there
        import lock_dmv
        if (lock_dmv.SRC / "index.html").exists():
            lock_dmv.build(pw)
        import lock_pantry   # Pantry Ledger (pantry/), same password and salt
        if (lock_pantry.SRC / "index.html").exists():
            lock_pantry.build(pw)
    except ImportError:
        pass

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
  header { max-width: 960px; margin: 0 auto; padding: 20px 16px; display: flex; justify-content: space-between; align-items: center; }
  header a { text-decoration: none; font-weight: 600; color: var(--text); }
  header button { font: inherit; font-size: 14px; background: none; border: 1px solid var(--line); color: var(--muted); border-radius: 8px; padding: 4px 12px; cursor: pointer; }
  main { max-width: 960px; margin: 0 auto; padding: 0 16px 64px; }
  .lock { max-width: 360px; margin: 12vh auto 0; background: var(--surface); border: 1px solid var(--line); border-radius: 14px; padding: 28px; text-align: center; }
  .lock h1 { font-size: 20px; margin: 0 0 6px; }
  .lock p { color: var(--muted); font-size: 14px; margin: 0 0 18px; }
  .lock input[type=password] { width: 100%; font: inherit; padding: 10px 12px; border: 1px solid var(--line); border-radius: 8px; background: var(--bg); color: var(--text); }
  .lock label { display: flex; gap: 6px; align-items: center; justify-content: center; font-size: 13px; color: var(--muted); margin: 10px 0 0; }
  .lock button { width: 100%; margin-top: 14px; font: inherit; font-weight: 600; padding: 10px; border: 0; border-radius: 8px; background: var(--accent); color: #fff; cursor: pointer; }
  .lock button:disabled { opacity: .6; cursor: wait; }
  .err { color: var(--err); font-size: 14px; min-height: 1.5em; margin: 10px 0 0; }
  #content img { max-width: 100%; height: auto; border-radius: 8px; }
  /* page header + search */
  .phead { padding: 8px 0 8px; }
  .phead h1 { font-size: clamp(28px, 5vw, 38px); margin: 0 0 4px; letter-spacing: -.02em; }
  .phead h1 span, .tier h2 span { font-weight: 500; color: var(--muted); font-size: .55em; margin-left: 8px; letter-spacing: 0; }
  .phead p { margin: 0 0 16px; color: var(--muted); }
  .phead .en-sub { font-size: 14px; }
  .ptools { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
  .pview { display: inline-flex; padding: 3px; border: 1px solid var(--line); border-radius: 11px; background: var(--surface); }
  .pview button { font: inherit; font-size: 14px; border: 0; background: none; color: var(--muted); padding: 7px 14px; border-radius: 8px; cursor: pointer; }
  .pview button[aria-selected=true] { background: var(--accent); color: #fff; font-weight: 600; }
  .ptools .pfilter { flex: 1 1 220px; }
  .ct small, .cn small { display: block; font-size: 12px; font-weight: 400; color: var(--muted); line-height: 1.35; }
  .ct small { font-weight: 500; }
  .cn { min-width: 0; }
  .pfilter { width: 100%; max-width: 420px; font: inherit; padding: 10px 14px; border: 1px solid var(--line); border-radius: 10px; background: var(--surface); color: var(--text); }
  .pfilter:focus { outline: 2px solid var(--accent); outline-offset: 1px; }
  /* tiers and category cards */
  .tier { margin-top: 36px; }
  .tier h2 { font-size: 21px; margin: 0 0 14px; padding-bottom: 8px; border-bottom: 1px solid var(--line); }
  .cats { columns: 3 260px; column-gap: 14px; }   /* cards stack like a masonry wall, no gaps under short cards */
  .cat { break-inside: avoid; margin: 0 0 14px; --c: var(--accent); background: var(--surface); border: 1px solid var(--line); border-top: 3px solid var(--c); border-radius: 12px; padding: 14px 14px 10px; }
  .cat[data-c=chem] { --c: #0e7490; } .cat[data-c=lab] { --c: #7c3aed; } .cat[data-c=math] { --c: #d97706; } .cat[data-c=phys] { --c: #2563eb; }
  .cat[data-c=adv] { --c: #db2777; } .cat[data-c=mat] { --c: #059669; } .cat[data-c=aqua] { --c: #0284c7; } .cat[data-c=gen] { --c: #64748b; }
  .cat[data-c=lang] { --c: #b45309; } .cat[data-c=pe] { --c: #16a34a; } .cat[data-c=svc] { --c: #475569; } .cat[data-c=ext] { --c: #9333ea; }
  .cat[data-c=sr] { --c: #be123c; } .cat[data-c=m1] { --c: #1d4ed8; } .cat[data-c=m2] { --c: #15803d; } .cat[data-c=m3] { --c: #c2410c; } .cat[data-c=app] { --c: #0f766e; }
  :root[data-theme="dark"] .cat[data-c=sr] { --c: #fb7185; } :root[data-theme="dark"] .cat[data-c=m1] { --c: #93c5fd; } :root[data-theme="dark"] .cat[data-c=m2] { --c: #86efac; } :root[data-theme="dark"] .cat[data-c=m3] { --c: #fdba74; } :root[data-theme="dark"] .cat[data-c=app] { --c: #5eead4; }
  :root[data-theme="dark"] .cat[data-c=lang] { --c: #f59e0b; } :root[data-theme="dark"] .cat[data-c=pe] { --c: #4ade80; } :root[data-theme="dark"] .cat[data-c=svc] { --c: #cbd5e1; } :root[data-theme="dark"] .cat[data-c=ext] { --c: #c084fc; }
  :root[data-theme="dark"] .cat[data-c=chem] { --c: #22d3ee; } :root[data-theme="dark"] .cat[data-c=lab] { --c: #a78bfa; }
  :root[data-theme="dark"] .cat[data-c=math] { --c: #fbbf24; } :root[data-theme="dark"] .cat[data-c=phys] { --c: #60a5fa; }
  :root[data-theme="dark"] .cat[data-c=adv] { --c: #f472b6; } :root[data-theme="dark"] .cat[data-c=mat] { --c: #34d399; }
  :root[data-theme="dark"] .cat[data-c=aqua] { --c: #38bdf8; } :root[data-theme="dark"] .cat[data-c=gen] { --c: #94a3b8; }
  .cat h3 { display: flex; align-items: center; gap: 8px; font-size: 16px; margin: 0 0 8px; }
  .cat h3 .ci { display: inline-grid; place-items: center; width: 28px; height: 28px; border-radius: 8px; font-size: 15px;
    background: color-mix(in srgb, var(--c) 14%, transparent); color: var(--c); font-weight: 700; }
  .cat h3 .cc { margin-left: auto; font-size: 12px; font-weight: 600; color: var(--c); background: color-mix(in srgb, var(--c) 12%, transparent); padding: 1px 8px; border-radius: 999px; }
  .cat ul { list-style: none; margin: 0; padding: 0; }
  .cats.wide { columns: 1; } .cats.wide ul { columns: 3 220px; column-gap: 24px; } .cats.wide li { break-inside: avoid; }   /* a tier with one big card */
  .cat li a { display: flex; align-items: flex-start; gap: 8px; padding: 6px 8px; margin: 0 -8px; border-radius: 8px; color: var(--text); text-decoration: none; font-size: 14.5px; }
  .cat li a::before { content: ""; flex: none; margin-top: 6px; width: 15px; height: 12px; border-radius: 2px 3px 3px 3px; background: var(--c); opacity: .75;
    clip-path: polygon(0 0, 40% 0, 52% 18%, 100% 18%, 100% 100%, 0 100%); }
  .cat li a::after { content: "↗"; margin-left: auto; color: var(--muted); opacity: 0; transition: opacity .15s; }
  .cat li a:hover { background: color-mix(in srgb, var(--c) 9%, transparent); }
  .cat li a:hover::after { opacity: 1; }
  .nohit { color: var(--muted); margin-top: 24px; }
  .dmvframe { display: block; width: 100%; height: calc(100vh - 170px); height: calc(100dvh - 170px); min-height: 480px; margin-top: 18px;
    border: 1px solid var(--line); border-radius: 12px; background: var(--surface); }
  .dmvmsg { color: var(--muted); margin-top: 28px; }
  .pfilter[hidden] { display: none; }
  .pview button[data-view=dmv], .pview button[data-view=pantry] { display: none; }   /* opened from their cards under 其他 · Other */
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
    const dEl = $('content').querySelector('#pdata'), views = $('content').querySelector('#pviews');
    if (dEl && views) {   // course list (JSON) -> cards, grouped by type or by semester
      const D = JSON.parse(dEl.textContent);
      const esc = t => String(t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
      const row = x => x.href ? `<li><a href="${esc(x.href)}"><span class="cn">${esc(x.zh)}<small>${esc(x.en)}</small></span></a></li>` : x.view ? `<li><a href="#${esc(x.view)}" data-goto="${esc(x.view)}"><span class="cn">${esc(x.zh)}<small>${esc(x.en)}</small></span></a></li>` : `<li><a href="https://drive.google.com/drive/folders/${encodeURIComponent(x.id)}?usp=drive_link" target="_blank" rel="noopener"><span class="cn">${esc(x.zh)}<small>${esc(x.en)}</small></span></a></li>`;
      const card = (zh, en, icon, c, items) => `<div class="cat" data-c="${esc(c)}"><h3><span class="ci">${esc(icon)}</span><span class="ct">${esc(zh)}<small>${esc(en)}</small></span><small class="cc">${items.length}</small></h3><ul>${items.map(row).join('')}</ul></div>`;
      const group = (list, key) => { const out = []; list.forEach(g => { let t = out.find(t => t.zh === g[key][0]); if (!t) out.push(t = { zh: g[key][0], en: g[key][1], cards: [] }); t.cards.push(g.html); }); return out; };
      const tiers = ts => ts.map(t => `<section class="tier"><h2>${esc(t.zh)} <span>${esc(t.en)}</span></h2><div class="cats">${t.cards.join('')}</div></section>`).join('');
      const YC = { B1: 'math', B2: 'lab', B3: 'chem', B4: 'sr', M1: 'm1', M2: 'm3' };
      const render = {
        type: () => tiers(group(D.cats.filter(c => !c.life).map(c => ({ t: [c.tier, c.tier_en], html: card(c.zh, c.en, c.icon, c.c, D.courses.filter(x => x.cat === c.zh)) })), 't')),
        sem: () => tiers(group(D.sems.map(s => ({ s, items: D.courses.filter(x => x.sem.includes(s.k)) })).filter(g => g.items.length)
          .map(g => ({ y: g.s.year, html: card(g.s.zh, g.s.en, '📅', YC[g.s.k.slice(0, 2)] || 'app', g.items) })), 'y')),
        life: () => tiers(group(D.cats.filter(c => c.life).map(c => ({ t: [c.tier, c.tier_en], html: card(c.zh, c.en, c.icon, c.c, D.courses.filter(x => x.cat === c.zh)) })), 't')),
        dmv: () => '<p class="dmvmsg">題庫載入中… · Loading the quiz…</p>',
      };
      // apps packed and encrypted with this same key, loaded only when their card is opened:
      // dmv/data.bin (tools/lock_dmv.py). Pantry Ledger opens as its own page instead (pantry/, "href" in content.html)
      const APPS = { dmv: { bin: 'dmv/data.bin', magic: 'DMV1', title: '加州駕照刷題 · DMV quiz', tool: 'lock_dmv.py' } };
      const loaded = {};
      const loadApp = async v => {
        const A = APPS[v];
        if (!loaded[v]) loaded[v] = (async () => {
          const r = await fetch(A.bin, { cache: 'no-cache' });
          if (!r.ok) throw new Error('fetch');
          const buf = new Uint8Array(await r.arrayBuffer());
          if (new TextDecoder().decode(buf.subarray(0, 4)) !== A.magic || buf.subarray(8, 24).some((b, i) => b !== bytes(SALT)[i])) throw new Error('relock');
          const key = await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['decrypt']);
          const plain = new Uint8Array(await crypto.subtle.decrypt({ name: 'AES-GCM', iv: buf.slice(24, 36) }, key, buf.subarray(36)));
          const n = new DataView(plain.buffer, plain.byteOffset, 4).getUint32(0);
          const M = JSON.parse(new TextDecoder().decode(plain.subarray(4, 4 + n)));
          const url = {}, img = {};
          for (const [name, mime, off, len] of M.files) url[name] = URL.createObjectURL(new Blob([plain.subarray(4 + n + off, 4 + n + off + len)], { type: mime }));
          Object.keys(url).forEach(k => { if (k.startsWith('img/')) img[k.slice(4)] = url[k]; });
          if (!M.patch.length) return M.app;   // everything already inside the page (Pantry Ledger)
          return M.app.replace(M.patch[0], '(' + JSON.stringify(img) + ')[p.split("/").pop()]').replace(M.patch[1], 'fetch(' + JSON.stringify(url['questions.json']) + ')');
        })();
        try {
          const app = await loaded[v];
          if (!views.querySelector('.dmvmsg') || cur !== v) return;   // switched away meanwhile
          const f = document.createElement('iframe');
          f.className = 'dmvframe'; f.title = A.title; f.srcdoc = app;
          views.innerHTML = ''; views.appendChild(f);   // (not replaceChildren: missing before iOS 14)
        } catch (e) {
          loaded[v] = null;
          const m = views.querySelector('.dmvmsg');
          if (m && cur === v) m.textContent = e.message === 'relock' ? `需要重新上鎖（python tools/${A.tool}）· Needs to be re-locked` : '載入失敗，請重新整理 · Could not load, please reload';
        }
      };
      let cur = '';
      const btns = $('content').querySelectorAll('.pview button');
      const show = v => {
        if (!render[v]) v = 'type';
        views.innerHTML = render[v](); cur = v;
        const pf = $('content').querySelector('.pfilter'); if (pf) pf.hidden = !!APPS[v];
        if (APPS[v]) loadApp(v);
        btns.forEach(b => b.setAttribute('aria-selected', b.dataset.view === (APPS[v] ? 'life' : v)));   // the apps sit under Life
        try { localStorage.setItem('private-view', v); } catch (e) {}
        const q = $('content').querySelector('.pfilter'); if (q && q.value) q.dispatchEvent(new Event('input'));
      };
      btns.forEach(b => b.addEventListener('click', () => show(b.dataset.view)));
      views.addEventListener('click', e => { const a = e.target.closest('[data-goto]'); if (a) { e.preventDefault(); show(a.dataset.goto); scrollTo(0, 0); } });
      let v0 = 'type'; try { v0 = localStorage.getItem('private-view') || 'type'; } catch (e) {}
      show(v0);
    }
    const f = $('content').querySelector('.pfilter');
    if (f) f.addEventListener('input', () => {   // search: hide folders, cards and tiers with no match
      const q = f.value.trim().toLowerCase(); let any = false;
      $('content').querySelectorAll('.cat').forEach(c => {
        const title = c.querySelector('h3').textContent.toLowerCase(); let n = 0;
        c.querySelectorAll('li').forEach(li => { const hit = !q || title.includes(q) || li.textContent.toLowerCase().includes(q); li.hidden = !hit; n += hit; });
        c.hidden = !n; any = any || n > 0;
      });
      $('content').querySelectorAll('.tier').forEach(t => { t.hidden = ![...t.querySelectorAll('.cat')].some(c => !c.hidden); });
      let m = $('content').querySelector('.nohit');
      if (!any && !m) { m = document.createElement('p'); m.className = 'nohit'; m.textContent = '找不到符合的課程 · No match'; $('content').append(m); }
      if (any && m) m.remove();
    });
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
