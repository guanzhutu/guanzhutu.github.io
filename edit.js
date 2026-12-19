// Edit mode for guanzhutu.github.io — open any page with #edit at the end of the address.
// Saves straight to the GitHub repository with your own access key (a fine-grained token for this one
// repository, Contents: read and write). The key is stored only in this browser, encrypted with a
// password you choose; nothing secret is in the site's files.
//   · Page text: click any text and type (switch 中文/EN to edit the other language); list items and
//     project cards get ⧉ copy / ✕ delete. "儲存文字" commits the page.
//   · Gallery page: click a card to rename it, fix English, merge it, move photos to 日常照片 …
//     (writes tools/gallery_titles.json; GitHub rebuilds the gallery in about two minutes).
//   · Life page, Travel Map: open a place, then 📍 on a daily-life clip moves it to another place
//     (writes tools/daily_places.json; GitHub rebuilds the map in a few minutes).
const REPO = 'guanzhutu/guanzhutu.github.io', BRANCH = 'main', API = `https://api.github.com/repos/${REPO}`;
const KEY_STORE = 'gz-edit-key', TOKEN_SESSION = 'gz-edit-token';
const PAGE = (location.pathname.split('/').pop() || 'index.html');

// ---------- small helpers ----------
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const b64 = buf => btoa(String.fromCharCode(...new Uint8Array(buf)));
const unb64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
const utf8b64 = s => { const b = new TextEncoder().encode(s); let out = ''; for (let i = 0; i < b.length; i += 0x8000) out += String.fromCharCode(...b.subarray(i, i + 0x8000)); return btoa(out); };
const b64utf8 = s => new TextDecoder().decode(unb64(s.replace(/\n/g, '')));

async function keyFrom(password, salt) {
  const base = await crypto.subtle.importKey('raw', new TextEncoder().encode(password), 'PBKDF2', false, ['deriveKey']);
  return crypto.subtle.deriveKey({ name: 'PBKDF2', salt, iterations: 310000, hash: 'SHA-256' }, base, { name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']);
}
async function lockToken(token, password) {
  const salt = crypto.getRandomValues(new Uint8Array(16)), iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, await keyFrom(password, salt), new TextEncoder().encode(token));
  localStorage.setItem(KEY_STORE, JSON.stringify({ salt: b64(salt), iv: b64(iv), ct: b64(ct) }));
}
async function unlockToken(password) {
  const k = JSON.parse(localStorage.getItem(KEY_STORE));
  const pt = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: unb64(k.iv) }, await keyFrom(password, unb64(k.salt)), unb64(k.ct));
  return new TextDecoder().decode(pt);
}

// ---------- GitHub ----------
let TOKEN = null;
async function gh(path, opt = {}) {
  const r = await fetch(API + path, { ...opt, headers: { Authorization: `Bearer ${TOKEN}`, Accept: 'application/vnd.github+json', ...(opt.headers || {}) } });
  if (!r.ok) { const e = new Error(`GitHub ${r.status}: ${(await r.json().catch(() => ({}))).message || r.statusText}`); e.status = r.status; throw e; }
  return r.json();
}
async function getFile(path) {
  const j = await gh(`/contents/${encodeURI(path)}?ref=${BRANCH}&t=${Date.now()}`);
  return { sha: j.sha, text: b64utf8(j.content) };
}
// Read a file, change it, write it back; retried once if someone (the nightly sync) wrote it meanwhile.
async function editFile(path, change, message) {
  for (let attempt = 0; ; attempt++) {
    const f = await getFile(path), text = change(f.text);
    if (text === f.text) return false;
    try {
      await gh(`/contents/${encodeURI(path)}`, { method: 'PUT', body: JSON.stringify({ message: message + '\n\n(edit mode)', content: utf8b64(text), sha: f.sha, branch: BRANCH }) });
      return true;
    } catch (e) { if ((e.status === 409 || e.status === 422) && attempt < 2) continue; throw e; }
  }
}
// JSON files keep their layout: 1-space indent, Chinese as is, the file's own line endings.
const editJSON = (path, change, message) => editFile(path, text => {
  const crlf = text.includes('\r\n'), obj = JSON.parse(text);
  change(obj);
  const out = JSON.stringify(obj, null, 1) + '\n';
  return crlf ? out.replace(/\n/g, '\r\n') : out;
}, message);

// ---------- UI: bar, dialogs, notices ----------
function css() {
  const st = document.createElement('style');
  st.textContent = `
  body.gz-editing [data-x][contenteditable] { outline: 1px dashed color-mix(in srgb, var(--accent, #0b7) 55%, transparent); outline-offset: 2px; border-radius: 3px; cursor: text; }
  body.gz-editing [data-x][contenteditable]:focus { outline: 2px solid var(--accent, #0b7); background: color-mix(in srgb, var(--accent, #0b7) 8%, transparent); }
  body.gz-editing .gz-dirty { box-shadow: inset 0 -2px 0 #e0a000; }
  .gz-bar { position: fixed; left: 50%; bottom: 14px; transform: translateX(-50%); z-index: 9999; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; justify-content: center;
    background: var(--card, #fff); color: var(--text, #111); border: 1px solid var(--line, #ccc); border-radius: 14px; padding: 8px 12px; box-shadow: 0 6px 24px rgba(0,0,0,.18); font: 14px/1.3 system-ui, sans-serif; max-width: calc(100vw - 24px); }
  .gz-bar b { color: var(--accent, #0b7); }
  .gz-btn { font: inherit; border: 1px solid var(--line, #ccc); background: transparent; color: inherit; border-radius: 9px; padding: 5px 10px; cursor: pointer; }
  .gz-btn.primary { background: var(--accent, #0b7); border-color: transparent; color: #fff; }
  .gz-btn:disabled { opacity: .5; cursor: default; }
  .gz-ctl { position: absolute; top: 4px; right: 4px; display: flex; gap: 4px; z-index: 5; }
  .gz-ctl button { font: 12px system-ui; border: 1px solid var(--line, #ccc); background: var(--card, #fff); color: var(--text, #111); border-radius: 6px; padding: 1px 6px; cursor: pointer; opacity: .85; }
  .gz-host { position: relative; }
  .gz-modal { position: fixed; inset: 0; z-index: 10000; background: rgba(0,0,0,.45); display: flex; align-items: center; justify-content: center; padding: 16px; }
  .gz-box { background: var(--card, #fff); color: var(--text, #111); border-radius: 14px; padding: 18px; width: min(640px, 100%); max-height: calc(100vh - 32px); overflow: auto; font: 14px/1.45 system-ui, sans-serif; }
  .gz-box h3 { margin: 0 0 10px; font-size: 17px; }
  .gz-box label { display: block; margin: 8px 0 3px; font-weight: 600; }
  .gz-box input[type=text], .gz-box input[type=password], .gz-box input[type=number], .gz-box select { width: 100%; box-sizing: border-box; font: inherit; padding: 6px 8px; border: 1px solid var(--line, #ccc); border-radius: 8px; background: transparent; color: inherit; }
  .gz-box select option { color: #111; }
  .gz-box .row { display: flex; gap: 8px; } .gz-box .row > * { flex: 1; }
  .gz-box .muted { color: var(--muted, #666); font-size: 13px; }
  .gz-box .acts { display: flex; gap: 8px; justify-content: flex-end; margin-top: 14px; }
  .gz-box .ph { display: grid; grid-template-columns: 64px 1fr; gap: 10px; padding: 8px 0; border-top: 1px solid var(--line, #ddd); }
  .gz-box .ph img { width: 64px; height: 64px; object-fit: cover; border-radius: 8px; }
  .gz-box .chk { display: flex; gap: 8px; align-items: center; font-weight: 400; margin: 6px 0; }
  .gz-pin { margin-left: 6px; font: 12px system-ui; border: 1px solid var(--line, #ccc); border-radius: 6px; background: var(--card, #fff); color: inherit; cursor: pointer; padding: 1px 5px; vertical-align: middle; }
  .gz-toast { position: fixed; left: 50%; top: 16px; transform: translateX(-50%); z-index: 10001; background: #222; color: #fff; padding: 8px 14px; border-radius: 10px; font: 14px system-ui; max-width: calc(100vw - 32px); }
  `;
  document.head.appendChild(st);
}
function toast(msg, ms = 4000) {
  const t = document.createElement('div'); t.className = 'gz-toast'; t.textContent = msg; document.body.appendChild(t);
  setTimeout(() => t.remove(), ms);
}
function modal(html, onOpen) {
  return new Promise(done => {
    const m = document.createElement('div'); m.className = 'gz-modal'; m.innerHTML = `<div class="gz-box">${html}</div>`;
    document.body.appendChild(m);
    const close = v => { m.remove(); done(v); };
    m.addEventListener('click', e => { if (e.target === m) close(null); });
    m.addEventListener('keydown', e => { if (e.key === 'Escape') close(null); });
    onOpen?.(m.firstChild, close);
    setTimeout(() => $('input, select, button', m)?.focus(), 30);
  });
}

// ---------- unlock ----------
async function unlock() {
  TOKEN = sessionStorage.getItem(TOKEN_SESSION);
  if (TOKEN) return true;
  if (!localStorage.getItem(KEY_STORE)) return setup();
  return modal(`<h3>✎ 編輯模式</h3>
    <label>密碼</label><input type="password" id="gzpw" autocomplete="current-password">
    <p class="muted" id="gzerr"></p>
    <div class="acts"><button class="gz-btn" data-reset>重設金鑰</button><button class="gz-btn" data-no>取消</button><button class="gz-btn primary" data-ok>解鎖</button></div>`, (box, close) => {
    const ok = async () => {
      try { TOKEN = await unlockToken($('#gzpw', box).value); sessionStorage.setItem(TOKEN_SESSION, TOKEN); close(true); }
      catch { $('#gzerr', box).textContent = '密碼不對。'; }
    };
    $('[data-ok]', box).onclick = ok; $('#gzpw', box).onkeydown = e => { if (e.key === 'Enter') ok(); };
    $('[data-no]', box).onclick = () => close(false);
    $('[data-reset]', box).onclick = async () => { close(false); localStorage.removeItem(KEY_STORE); location.reload(); };
  });
}
function setup() {
  return modal(`<h3>✎ 設定編輯金鑰（只要做一次）</h3>
    <p class="muted">1. 到 <a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noopener">GitHub → Fine-grained token</a> 建立金鑰：
      Repository access 選「Only select repositories → guanzhutu.github.io」，Permissions 的 <b>Contents</b> 設為 <b>Read and write</b>，期限自訂。<br>
      2. 把產生的金鑰貼在下面，再設一個密碼。金鑰只會加密存在這個瀏覽器裡，換裝置要再設定一次。</p>
    <label>GitHub 金鑰</label><input type="password" id="gztok" autocomplete="off" placeholder="github_pat_…">
    <div class="row"><div><label>密碼</label><input type="password" id="gzpw1" autocomplete="new-password"></div>
      <div><label>再輸入一次</label><input type="password" id="gzpw2" autocomplete="new-password"></div></div>
    <p class="muted" id="gzerr"></p>
    <div class="acts"><button class="gz-btn" data-no>取消</button><button class="gz-btn primary" data-ok>檢查並儲存</button></div>`, (box, close) => {
    $('[data-no]', box).onclick = () => close(false);
    $('[data-ok]', box).onclick = async () => {
      const tok = $('#gztok', box).value.trim(), p1 = $('#gzpw1', box).value, p2 = $('#gzpw2', box).value, err = $('#gzerr', box);
      if (!tok || p1.length < 4) return err.textContent = '請貼上金鑰，密碼至少 4 個字。';
      if (p1 !== p2) return err.textContent = '兩次密碼不一樣。';
      TOKEN = tok; err.textContent = '檢查中…';
      try {
        const repo = await gh('');
        if (!repo.permissions?.push) throw new Error('這個金鑰沒有寫入權限（Contents 要設 Read and write）。');
        await lockToken(tok, p1); sessionStorage.setItem(TOKEN_SESSION, tok); close(true);
      } catch (e) { TOKEN = null; err.textContent = '無法使用：' + e.message; }
    };
  });
}

// ---------- page text ----------
const ops = [];            // ordered changes to this page's source: text / dup / del
const orig = new WeakMap(), dirty = new Set();
let nextId = 0;
// typed text becomes a "text" change here: before saving, and before copying / deleting an item,
// so the source and the page always see the changes in the same order
function flush() {
  dirty.forEach(el => {
    const html = el.innerHTML.replace(/&nbsp;/g, ' ');
    if (html !== orig.get(el)) { orig.set(el, html); ops.push({ t: 'text', id: el.dataset.x, html }); }
  });
  dirty.clear();
}
function makeEditable(root) {
  $$('span[data-x]', root).forEach(el => {
    if (el.isContentEditable) return;
    orig.set(el, el.innerHTML);
    el.contentEditable = 'true'; el.spellcheck = false;
    el.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); el.blur(); } });
    el.addEventListener('paste', e => { e.preventDefault(); document.execCommand('insertText', false, (e.clipboardData || window.clipboardData).getData('text/plain')); });
    el.addEventListener('input', () => { dirty.add(el); el.classList.add('gz-dirty'); bar(); });
  });
  $$('li[data-x], div.card[data-x]', root).forEach(el => {
    if ($(':scope > .gz-ctl', el)) return;
    el.classList.add('gz-host');
    const c = document.createElement('div'); c.className = 'gz-ctl';
    c.innerHTML = '<button type="button" title="複製一份">⧉</button><button type="button" title="刪除">✕</button>';
    const [dup, del] = c.children;
    dup.onclick = e => { e.preventDefault(); e.stopPropagation(); duplicate(el); };
    del.onclick = e => { e.preventDefault(); e.stopPropagation(); if (confirm('刪除這一項？（按「儲存文字」後才會寫入）')) { flush(); ops.push({ t: 'del', id: el.dataset.x }); el.remove(); bar(); } };
    el.appendChild(c);
  });
}
function duplicate(el) {
  flush();
  const copy = el.cloneNode(true);
  $$('.gz-ctl', copy).forEach(c => c.remove());
  copy.classList.remove('gz-host');
  const nodes = [copy, ...$$('[data-x]', copy)].filter(n => n.dataset.x), ids = nodes.map(() => ++nextId);
  ops.push({ t: 'dup', id: el.dataset.x, ids });
  nodes.forEach((n, i) => { n.dataset.x = ids[i]; n.removeAttribute('contenteditable'); n.classList.remove('gz-dirty'); });
  el.after(copy); makeEditable(copy.parentNode); bar();
}
// Find the element with data-x="id" in the page source: [start, innerStart, innerEnd, end]
function locate(src, id) {
  const at = src.indexOf(`data-x="${id}"`); if (at < 0) return null;
  const start = src.lastIndexOf('<', at), tag = /^<([a-zA-Z0-9]+)/.exec(src.slice(start))[1], inner = src.indexOf('>', at) + 1;
  const re = new RegExp(`<(/?)${tag}(?=[\\s>/])[^>]*>`, 'g'); re.lastIndex = inner;
  for (let depth = 1, m; (m = re.exec(src));) {
    if (m[1]) { if (--depth === 0) return [start, inner, m.index, m.index + m[0].length]; }
    else if (!m[0].endsWith('/>')) depth++;
  }
  return null;
}
function applyOps(src) {
  for (const op of ops) {
    const p = locate(src, op.id);
    if (!p) throw new Error(`找不到要修改的位置（data-x=${op.id}），可能這段剛被別處改過；請重新整理再改一次。`);
    if (op.t === 'text') src = src.slice(0, p[1]) + op.html + src.slice(p[2]);
    else if (op.t === 'del') {
      const ls = src.lastIndexOf('\n', p[0]) + 1, whole = /^\s*$/.test(src.slice(ls, p[0])) && src[p[3]] === '\n';
      src = whole ? src.slice(0, ls) + src.slice(p[3] + 1) : src.slice(0, p[0]) + src.slice(p[3]);
    } else if (op.t === 'dup') {
      let k = 0; const piece = src.slice(p[0], p[3]).replace(/data-x="\d+"/g, () => `data-x="${op.ids[k++]}"`);
      const ls = src.lastIndexOf('\n', p[0]) + 1, indent = src.slice(ls, p[0]);
      src = src.slice(0, p[3]) + (/^\s*$/.test(indent) ? '\n' + indent : '') + piece + src.slice(p[3]);
    }
  }
  return src;
}
async function saveText() {
  flush();
  if (!ops.length) return;
  const n = ops.length; bar('儲存中…');
  try {
    await editFile(PAGE, applyOps, `Edit text on ${PAGE}`);
    ops.length = 0; $$('.gz-dirty').forEach(e => e.classList.remove('gz-dirty'));
    toast(`已儲存 ${n} 處修改，網站約 1 分鐘後更新。`);
  } catch (e) { alert('儲存失敗：' + e.message); }
  bar();
}

// ---------- gallery ----------
function galleryEditor() {
  const node = $('#gallery-data'); if (!node || PAGE !== 'gallery.html') return;
  const data = JSON.parse(node.textContent).events;
  document.addEventListener('click', e => {
    const card = e.target.closest('.gcard[data-e]'); if (!card) return;
    e.preventDefault(); e.stopPropagation(); editCard(data, +card.dataset.e);
  }, true);
}
const splitCap = c => { const zh = c.zh.split(' · '), en = c.en.split(' · '); return zh.map((z, i) => [z, en.length === zh.length ? en[i] : (i ? '' : c.en)]); };
async function editCard(data, i) {
  const e = data[i], daily = !e.k, cards = data.filter(x => x.k && x !== e);
  const kinds = daily ? [...new Set(e.photos.map(p => p.k).filter(Boolean))] : [];
  const opts = (sel = '') => cards.map(x => `<option value="${esc(x.k)}"${x.k === sel ? ' selected' : ''}>${esc(x.t.zh)}（${esc(x.d)}）</option>`).join('');
  const photos = e.photos.map((p, j) => `<div class="ph" data-j="${j}"><img src="images/gallery/${p.id}_t.webp" alt="">
    <div><div class="muted">${esc(p.d || '')} · 活動名：${esc(p.k || '—')}
      <label class="chk" style="display:inline-flex;margin:0 0 0 10px"><input type="radio" name="gzcover" value="${esc(p.id)}"${j === 0 ? ' checked' : ''}> 封面</label></div>
      ${(p.c ? splitCap(p.c) : []).map(([z, en], q) => `<div class="row" style="align-items:center"><span style="flex:0 0 auto">${esc(z)}</span><input type="text" data-cap="${q}" data-zh="${esc(z)}" value="${esc(en)}" placeholder="English"></div>`).join('')}
      <label style="font-weight:400" class="muted">這張移到…</label><select data-move><option value="">（不動）</option>${daily ? '' : '<option value="@daily">當年的日常照片</option>'}${opts()}<option value="@reset">取消之前的移動（回到原本的位置）</option></select>
    </div></div>`).join('');
  const ok = await modal(`<h3>${daily ? `日常照片 · ${esc(e.d)}` : '編輯卡片'}</h3>
    ${daily ? `<p class="muted">日常照片沒有標題；可以選封面、修改每張照片說明的英文，或把照片移到某張卡片。</p>
      ${kinds.length ? `<label>獨立成卡（勾選的活動會變成自己的卡片，同名的照片都會過去）</label>
        <div>${kinds.map(k => `<label class="chk" style="display:inline-flex;margin:0 14px 4px 0"><input type="checkbox" data-card="${esc(k)}"> ${esc(k)}（${e.photos.filter(p => p.k === k).length}）</label>`).join('')}</div>` : ''}` : `
      <div class="row"><div><label>中文標題</label><input type="text" id="gzzh" value="${esc(e.t.zh)}"></div>
        <div><label>English title</label><input type="text" id="gzen" value="${esc(e.t.en)}"></div></div>
      <label class="chk"><input type="checkbox" id="gzdaily"> 併入當年的日常照片（照片保留各自說明）</label>
      ${e.photos.length === 1 ? '<label class="chk"><input type="checkbox" id="gzown"> 單張也獨立成卡</label>' : ''}
      <label>整張併到另一張卡</label><select id="gzmerge"><option value="">（不合併）</option>${opts()}</select>`}
    <div style="margin-top:12px">${photos}</div>
    <p class="muted">儲存後 GitHub 約 2 分鐘重建相簿，重新整理就會看到。Drive 上的檔案不會被移動或改名。</p>
    <div class="acts"><button class="gz-btn" data-no>取消</button><button class="gz-btn primary" data-ok>儲存</button></div>`, (box, close) => {
    $('[data-no]', box).onclick = () => close(null);
    $('[data-ok]', box).onclick = () => {
      const r = { caps: {}, moves: [], cover: $('input[name=gzcover]:checked', box)?.value,
        cards: $$('input[data-card]:checked', box).map(x => x.dataset.card) };
      if (!daily) {
        r.zh = $('#gzzh', box).value.trim(); r.en = $('#gzen', box).value.trim();
        r.daily = $('#gzdaily', box).checked; r.own = $('#gzown', box)?.checked; r.merge = $('#gzmerge', box)?.value || '';
      }
      $$('.ph', box).forEach(row => {
        const p = e.photos[+row.dataset.j];
        $$('input[data-cap]', row).forEach(inp => { const [z, en] = splitCap(p.c)[+inp.dataset.cap]; if (inp.value.trim() && inp.value.trim() !== en) r.caps[z] = inp.value.trim(); });
        const mv = $('select[data-move]', row)?.value; if (mv) r.moves.push([p.id, mv]);
      });
      close(r);
    };
  });
  if (!ok) return;
  const msg = daily ? `Gallery: edit photos of daily life ${e.d}` : `Gallery: edit "${e.t.zh}"`;
  try {
    const changed = await editJSON('tools/gallery_titles.json', o => {
      const list = (k, name, on) => { o[k] = o[k] || []; const has = o[k].includes(name); if (on && !has) o[k].push(name); if (!on && has) o[k] = o[k].filter(x => x !== name); };
      const obj = k => (o[k] = o[k] || {});
      const setEn = (zh, en) => { if (zh && en && zh !== en) { o[zh] = en; if (o._auto) delete o._auto[zh]; } };
      if (!daily) {
        if (ok.zh && ok.zh !== e.t.zh) obj('_rename')[e.k] = ok.zh;
        setEn(ok.zh || e.t.zh, ok.en);
        list('_daily', e.k, ok.daily);
        if (o._cards) list('_cards', e.k, !ok.daily);
        if (ok.own !== undefined) list('_own', e.k, ok.own);
        if (ok.merge) e.photos.forEach(p => { obj('_photo')[p.id] = ok.merge; });
      }
      (ok.cards || []).forEach(k => { list('_cards', k, true); list('_daily', k, false); });
      Object.entries(ok.caps).forEach(([zh, en]) => setEn(zh, en));
      if (ok.cover && ok.cover !== e.photos[0].id) {   // one cover per card: the chosen photo leads the card
        const ids = new Set(e.photos.map(p => p.id));
        o._cover = (o._cover || []).filter(id => !ids.has(id)).concat(ok.cover);
      }
      ok.moves.forEach(([id, to]) => { if (to === '@reset') delete obj('_photo')[id]; else obj('_photo')[id] = to; });
    }, msg);
    toast(changed ? '已儲存。GitHub 正在重建相簿，約 2 分鐘後重新整理就會看到。' : '沒有變更。', 6000);
  } catch (err) { alert('儲存失敗：' + err.message); }
}

// ---------- travel map ----------
let places = null;
async function travelEditor() {
  const panel = $('#tpanel'); if (!panel) return;
  try { places = await (await fetch(`tools/daily_places.json?t=${Date.now()}`)).json(); } catch { return; }
  const deco = () => $$('.tvids li a[href*="watch?v="]', panel).forEach(a => {
    if (a.parentNode.querySelector('.gz-pin')) return;
    const id = new URL(a.href).searchParams.get('v'); if (!(id in places.videos)) return;
    const b = document.createElement('button'); b.type = 'button'; b.className = 'gz-pin'; b.textContent = '📍'; b.title = '移到其他地點';
    b.onclick = ev => { ev.preventDefault(); ev.stopPropagation(); moveVideo(id, a.textContent.trim()); };
    a.after(b);
  });
  new MutationObserver(deco).observe(panel, { childList: true, subtree: true }); deco();
}
async function moveVideo(id, title) {
  const P = places.places, cur = places.videos[id] || '';
  const opts = Object.entries(P).sort((a, b) => (a[1].city?.zh || a[0]).localeCompare(b[1].city?.zh || b[0], 'zh'))
    .map(([k, v]) => `<option value="${esc(k)}"${k === cur ? ' selected' : ''}>${esc(v.city?.zh || k)} · ${esc(v.city?.en || '')}（${esc(k)}）</option>`).join('');
  const ok = await modal(`<h3>📍 移動影片</h3><p class="muted">${esc(title)}</p>
    <label>地點</label><select id="gzpl"><option value=""${cur ? '' : ' selected'}>（不放在地圖上）</option>${opts}<option value="@new">＋ 新增地點…</option></select>
    <div id="gznew" hidden>
      <div class="row"><div><label>代號（英文小寫）</label><input type="text" id="gzk" placeholder="e.g. tamsui"></div><div><label>縣市</label><input type="text" id="gzc" value="TW:臺北市"></div></div>
      <div class="row"><div><label>中文名</label><input type="text" id="gzzh"></div><div><label>English</label><input type="text" id="gzen"></div></div>
      <div class="row"><div><label>緯度 lat</label><input type="number" step="any" id="gzlat"></div><div><label>經度 lon</label><input type="number" step="any" id="gzlon"></div></div>
      <label class="chk"><input type="checkbox" id="gztr"> 算「旅行」（一日遊），不是日常</label>
      <p class="muted">經緯度可在 Google 地圖對地點按右鍵複製。</p>
    </div>
    <p class="muted">儲存後 GitHub 會重建地圖，幾分鐘後重新整理就會看到。</p>
    <div class="acts"><button class="gz-btn" data-no>取消</button><button class="gz-btn primary" data-ok>儲存</button></div>`, (box, close) => {
    const sel = $('#gzpl', box); sel.onchange = () => { $('#gznew', box).hidden = sel.value !== '@new'; };
    $('[data-no]', box).onclick = () => close(null);
    $('[data-ok]', box).onclick = () => {
      if (sel.value !== '@new') return close({ key: sel.value });
      const k = $('#gzk', box).value.trim().toLowerCase(), zh = $('#gzzh', box).value.trim(), en = $('#gzen', box).value.trim();
      const lat = parseFloat($('#gzlat', box).value), lon = parseFloat($('#gzlon', box).value);
      if (!/^[a-z0-9_]+$/.test(k) || P[k]) return alert('代號要是英文小寫／數字，且不能和現有的重複。');
      if (!zh || !en || isNaN(lat) || isNaN(lon)) return alert('請填中文名、English 和經緯度。');
      const place = { place: $('#gzc', box).value.trim() || 'TW:臺北市', city: { zh, en }, lat, lon };
      if ($('#gztr', box).checked) place.kind = 'travel';
      close({ key: k, place });
    };
  });
  if (!ok || ok.key === cur) return;
  try {
    await editJSON('tools/daily_places.json', o => { if (ok.place) o.places[ok.key] = ok.place; o.videos[id] = ok.key; }, `Travel map: move ${id} to ${ok.key || '(off the map)'}`);
    if (ok.place) places.places[ok.key] = ok.place;
    places.videos[id] = ok.key;
    toast('已儲存。地圖約幾分鐘後更新。', 6000);
  } catch (err) { alert('儲存失敗：' + err.message); }
}

// ---------- bar ----------
let barEl = null;
function bar(state) {
  if (!barEl) {
    barEl = document.createElement('div'); barEl.className = 'gz-bar'; document.body.appendChild(barEl);
    barEl.addEventListener('click', e => {
      const a = e.target.closest('[data-a]')?.dataset.a;
      if (a === 'save') saveText();
      if (a === 'quit') { if (ops.length + dirty.size && !confirm('還有沒儲存的文字修改，確定離開？')) return; sessionStorage.removeItem(TOKEN_SESSION); location.href = location.pathname; }
    });
  }
  const tip = PAGE === 'gallery.html' ? '點卡片編輯相簿' : PAGE === 'life.html' ? '點文字直接改 · 地圖影片旁的 📍 可移動' : '點文字直接改';
  barEl.innerHTML = `<b>✎ 編輯模式</b><span class="muted" style="opacity:.75">${state || tip}</span>
    <button class="gz-btn primary" data-a="save" ${ops.length + dirty.size ? '' : 'disabled'}>儲存文字${ops.length + dirty.size ? `（${ops.length + dirty.size}）` : ''}</button>
    <button class="gz-btn" data-a="quit">離開</button>`;
}

async function start() {
  css();
  if (!(await unlock())) { history.replaceState(null, '', location.pathname); window.__gzEdit = false; return; }
  document.body.classList.add('gz-editing');
  nextId = Math.max(0, ...$$('[data-x]').map(e => +e.dataset.x || 0)) + 1000;   // room for ids added in the source meanwhile
  makeEditable(document);
  // links inside editable text should not navigate while editing
  document.addEventListener('click', e => { if (e.target.closest('[contenteditable="true"]') && e.target.closest('a')) e.preventDefault(); }, true);
  addEventListener('beforeunload', e => { if (ops.length + dirty.size) { e.preventDefault(); e.returnValue = ''; } });
  // the mode follows you to the other pages of the site until "離開" (the unlocked key stays for this tab only)
  galleryEditor(); travelEditor(); bar();
}

if (!window.__gzEdit) { window.__gzEdit = true; start(); }
