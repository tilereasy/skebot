const overlay       = document.getElementById('overlay');
const settingsBtn   = document.getElementById('settingsBtn');
const closeSettings = document.getElementById('closeSettings');
const dotsBtn       = document.getElementById('dotsBtn');
const dropdown      = document.getElementById('dropdown');
const outputPanel   = document.getElementById('outputPanel');
const outputToggle  = document.getElementById('outputToggle');
const divH          = document.getElementById('divH');
const divV          = document.getElementById('divV');
const divCtxEditor  = document.getElementById('divCtxEditor');
const leftCol       = document.getElementById('leftCol');
const rightCol      = document.getElementById('rightCol');
const editorPanel   = document.getElementById('editorPanel');
const ctxPanel      = document.getElementById('ctxPanel');
let outputVisible   = true;
let fengariReady    = false;
let snippetsCache = null;
/* ══════════════════════════════
   SETTINGS ENGINE
══════════════════════════════ */
const THEMES = {
  dark:   { bg0:'#1a1d2e', bg1:'#222537', bg2:'#2a2e45', bg3:'#323752', bg4:'#3a3f5c', border:'rgba(255,255,255,0.06)', border2:'rgba(255,255,255,0.11)', text:'#e4e2f0', text2:'#8e8baa', text3:'#555270' },
  amoled: { bg0:'#000000', bg1:'#0a0a0a', bg2:'#111111', bg3:'#1a1a1a', bg4:'#222222', border:'rgba(255,255,255,0.05)', border2:'rgba(255,255,255,0.09)', text:'#e8e6f0', text2:'#7a7890', text3:'#444260' },
  light:  { bg0:'#eeeef4', bg1:'#ffffff', bg2:'#f4f4f9', bg3:'#e8e8f0', bg4:'#d8d8e8', border:'rgba(0,0,0,0.07)', border2:'rgba(0,0,0,0.12)', text:'#1a1a2e', text2:'#666680', text3:'#aaaabc' },
  forest: { bg0:'#0d1a14', bg1:'#122019', bg2:'#1a2e22', bg3:'#1f3828', bg4:'#254530', border:'rgba(255,255,255,0.05)', border2:'rgba(255,255,255,0.09)', text:'#d4ede0', text2:'#6a9e82', text3:'#3a5e4a' },
};

let cfg = {
  theme: 'dark',
  accent: '#5b6aee',
  radius: 14,
  editorSize: 12,
};

async function loadSnippets() {
  try {
    const cats = await (await fetch(API_BASE + '/lua/library/categories')).json();
    const all = {};
    for (const cat of cats.categories) {
      const items = await (await fetch(API_BASE + '/lua/library/category/' + cat)).json();
      for (const s of items) {
        all[cat + '/' + s.name] = s.code;  // ключ "arrays/filter"
        all[s.name] = s.code;              // короткий ключ "filter"
      }
    }
    snippetsCache = all;
  } catch(e) {
    console.warn('snippets not loaded:', e);
    snippetsCache = {};
  }
}

function loadSettings() {
  try {
    const saved = JSON.parse(localStorage.getItem('luaagent_settings') || '{}');
    cfg = { ...cfg, ...saved };
  } catch(e) {}
  applyTheme(cfg.theme, false);
  applyAccent(cfg.accent, false);
  applyRadius(cfg.radius, false);
  applyEditorSize(cfg.editorSize, false);
  /* sync UI */
  document.querySelectorAll('.theme-card').forEach(c => c.classList.toggle('active', c.dataset.theme === cfg.theme));
  document.querySelectorAll('.ac-swatch').forEach(s => s.classList.toggle('active', s.dataset.color === cfg.accent));
  const rs = document.getElementById('radiusSlider');
  if (rs) { rs.value = cfg.radius; document.getElementById('radiusVal').textContent = cfg.radius + 'px'; updateRadiusPreviews(cfg.radius); }
  const sv = document.getElementById('sizeVal');
  if (sv) sv.textContent = cfg.editorSize + 'px';
}

function saveSettings() {
  localStorage.setItem('luaagent_settings', JSON.stringify(cfg));
}

function applyTheme(name, save = true) {
  const t = THEMES[name];
  if (!t) return;
  const r = document.documentElement.style;
  Object.entries(t).forEach(([k, v]) => r.setProperty('--' + k, v));
  cfg.theme = name;
  if (save) saveSettings();
}

function applyAccent(color, save = true) {
  const r = parseInt(color.slice(1,3),16), g = parseInt(color.slice(3,5),16), b = parseInt(color.slice(5,7),16);
  const darken = (f) => `#${[r,g,b].map(c=>Math.max(0,Math.round(c*f)).toString(16).padStart(2,'0')).join('')}`;
  document.documentElement.style.setProperty('--accent', color);
  document.documentElement.style.setProperty('--accent2', darken(.78));
  cfg.accent = color;
  if (save) saveSettings();
}

function applyRadius(val, save = true) {
  document.documentElement.style.setProperty('--radius', val + 'px');
  document.querySelectorAll('.panel').forEach(p => p.style.borderRadius = val + 'px');
  cfg.radius = +val;
  if (save) saveSettings();
}

function applyEditorSize(sz, save = true) {
  document.documentElement.style.setProperty('--editor-size', sz + 'px');
  cfg.editorSize = +sz;
  if (save) saveSettings();
}

function setTheme(name) {
  applyTheme(name);
  document.querySelectorAll('.theme-card').forEach(c => c.classList.toggle('active', c.dataset.theme === name));
}

function setAccent(color, el) {
  applyAccent(color);
  document.querySelectorAll('.ac-swatch').forEach(s => s.classList.remove('active'));
  if (el) el.classList.add('active');
  document.getElementById('accentCustom').value = color;
}

function setRadius(val) {
  applyRadius(val);
  document.getElementById('radiusVal').textContent = val + 'px';
  updateRadiusPreviews(val);
}

function updateRadiusPreviews(val) {
  ['rpBox1','rpBox2','rpBox3'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.style.borderRadius = val + 'px';
  });
}

function changeSize(delta) {
  const next = Math.max(10, Math.min(18, cfg.editorSize + delta));
  applyEditorSize(next);
  const sv = document.getElementById('sizeVal');
  if (sv) sv.textContent = next + 'px';
}

/* ── wait for Fengari with diagnostics ── */
(function waitFengari(attempts) {
  const s = document.getElementById('luaStatus');
  const out = document.getElementById('outputContent');

  function log(msg, color) {
    const line = document.createElement('div');
    line.style.color = color || 'var(--text2)';
    line.style.fontFamily = 'var(--font)';
    line.style.fontSize = '11px';
    line.style.lineHeight = '1.8';
    line.textContent = msg;
    out.appendChild(line);
  }

  if (attempts === 30) {
    out.innerHTML = '';
    log('[init] Проверка Fengari...', 'var(--text3)');
  }

  if (typeof fengari !== 'undefined' && fengari.lauxlib && fengari.lauxlib.luaL_newstate) {
    fengariReady = true;
    s.textContent = '· интерпретатор готов';
    s.style.color = '#34d399';
    setTimeout(() => { s.style.opacity = '0'; s.style.transition = 'opacity .5s'; }, 2000);
    out.innerHTML = '';
    log('[ok] Fengari загружен', '#34d399');
    log('[ok] API: fengari.lauxlib / fengari.lua / fengari.lualib', '#34d399');
    log('-- готов к запуску', 'var(--text3)');
  } else if (attempts > 0) {
    setTimeout(() => waitFengari(attempts - 1), 300);
  } else {
    s.textContent = '· ошибка загрузки';
    s.style.color = '#f87171';
    log('[error] lauxlib недоступен', '#f87171');
    if (typeof fengari !== 'undefined') {
      log('[debug] keys: ' + Object.keys(fengari).join(', '), '#fbbf24');
    }
  }
})(30);

/* settings */
settingsBtn.addEventListener('click', () => { loadSettings(); overlay.classList.remove('hidden'); });
closeSettings.addEventListener('click', () => overlay.classList.add('hidden'));
overlay.addEventListener('click', e => { if (e.target === overlay) overlay.classList.add('hidden'); });

/* dots */
dotsBtn.addEventListener('click', e => { dropdown.classList.toggle('hidden'); e.stopPropagation(); });
document.addEventListener('click', () => dropdown.classList.add('hidden'));
dropdown.addEventListener('click', e => e.stopPropagation());

/* ── TABS ── */
function switchTab(tab) {
  const isLua = tab === 'lua';
  document.getElementById('tabLua').classList.toggle('active', isLua);
  document.getElementById('tabJson').classList.toggle('active', !isLua);
  document.getElementById('luaContent').style.display = isLua ? '' : 'none';
  document.getElementById('jsonContent').style.display = isLua ? 'none' : '';
}

/* ── COPY JSON ── */
function copyJson() {
  const text = document.getElementById('jsonOutput').textContent;
  const full = '{"lastEmail":"lua{' + text.replace(/[""]/g,'"') + '}lua"}';
  navigator.clipboard.writeText(document.getElementById('jsonOutput').textContent).catch(()=>{});
  const btn = document.getElementById('copyBtn');
  btn.textContent = 'скопировано';
  btn.classList.add('copied');
  setTimeout(() => { btn.textContent = 'копировать'; btn.classList.remove('copied'); }, 1500);
}

/* ── RESIZE: ctx / editor ── */
divCtxEditor.addEventListener('mousedown', e => {
  e.preventDefault();
  divCtxEditor.classList.add('active');
  const startY   = e.clientY;
  const startCtx = ctxPanel.getBoundingClientRect().height;
  const onMove = e => {
    const dy = e.clientY - startY;
    const h = Math.max(60, Math.min(300, startCtx + dy));
    ctxPanel.style.height = h + 'px';
  };
  const onUp = () => {
    divCtxEditor.classList.remove('active');
    document.removeEventListener('mousemove', onMove);
    document.removeEventListener('mouseup', onUp);
  };
  document.addEventListener('mousemove', onMove);
  document.addEventListener('mouseup', onUp);
});

/* ── RESIZE: editor / output ── */
divH.addEventListener('mousedown', e => {
  e.preventDefault();
  divH.classList.add('active');
  const startY   = e.clientY;
  const startEd  = editorPanel.getBoundingClientRect().height;
  const startOut = outputPanel.getBoundingClientRect().height;
  const total    = startEd + startOut;
  const onMove = e => {
    const dy  = e.clientY - startY;
    const edH = Math.max(80, Math.min(total - 60, startEd + dy));
    editorPanel.style.flex = 'none';
    editorPanel.style.height = edH + 'px';
    outputPanel.style.flex = 'none';
    outputPanel.style.height = (total - edH) + 'px';
  };
  const onUp = () => {
    divH.classList.remove('active');
    document.removeEventListener('mousemove', onMove);
    document.removeEventListener('mouseup', onUp);
  };
  document.addEventListener('mousemove', onMove);
  document.addEventListener('mouseup', onUp);
});

/* ── RESIZE: left / right ── */
divV.addEventListener('mousedown', e => {
  e.preventDefault();
  divV.classList.add('active');
  const startX  = e.clientX;
  const startLW = leftCol.getBoundingClientRect().width;
  const startRW = rightCol.getBoundingClientRect().width;
  const total   = startLW + startRW;
  const onMove = e => {
    const dx = e.clientX - startX;
    const lW = Math.max(300, Math.min(total - 200, startLW + dx));
    leftCol.style.flex = 'none';
    leftCol.style.width = lW + 'px';
    rightCol.style.flex = 'none';
    rightCol.style.width = (total - lW) + 'px';
  };
  const onUp = () => {
    divV.classList.remove('active');
    document.removeEventListener('mousemove', onMove);
    document.removeEventListener('mouseup', onUp);
  };
  document.addEventListener('mousemove', onMove);
  document.addEventListener('mouseup', onUp);
});

/* ── TOGGLE OUTPUT ── */
function toggleOutput() {
  outputVisible = !outputVisible;
  outputToggle.classList.toggle('on', outputVisible);
  if (outputVisible) {
    outputPanel.style.display = '';
    divH.style.display = '';
    outputPanel.style.flex = '';
    outputPanel.style.height = '';
    editorPanel.style.flex = '';
    editorPanel.style.height = '';
  } else {
    outputPanel.style.display = 'none';
    divH.style.display = 'none';
  }
}

/* ── EDITOR ACTIONS ── */
function toggleLines(e) { e && e.stopPropagation(); }
function toggleWrap(e) { e && e.stopPropagation(); }
function toggleAutorun(e) {
  e.stopPropagation();
  document.getElementById('autorunToggle').classList.toggle('on');
}
function clearEditor() {
  document.getElementById('editorTextarea').value = '';
  document.getElementById('outputContent').innerHTML = '<span class="out-dim">-- редактор очищен</span>';
  document.getElementById('jsonOutput').innerHTML = '<span class="out-dim">-- напиши код и нажми Запустить</span>';
  dropdown.classList.add('hidden');
}

/* ── RUN CODE with Fengari ── */
function runCode() {
  dropdown.classList.add('hidden');

  const code = document.getElementById('editorTextarea').value.trim();
  if (!code) return;

  const out = document.getElementById('outputContent');
  const runBtn = document.getElementById('runBtn');
  const t0 = performance.now();

  out.innerHTML = '<span class="out-dim">▶ Запуск...</span>';
  runBtn.classList.add('running');
  runBtn.innerHTML = '<span style="display:inline-block;width:9px;height:9px;border:1.5px solid currentColor;border-top-color:transparent;border-radius:50%;animation:spin .6s linear infinite"></span> &nbsp;Запуск';

  if (!document.getElementById('spin-style')) {
    const s = document.createElement('style');
    s.id = 'spin-style';
    s.textContent = '@keyframes spin{to{transform:rotate(360deg)}}';
    document.head.appendChild(s);
  }

  setTimeout(() => {
    const printLines = [];
    let returnVal = undefined;
    let hasError = false;

    try {
      if (!fengariReady || typeof fengari === 'undefined' || !fengari.lauxlib) {
        throw new Error('Интерпретатор Lua ещё не готов, подожди секунду');
      }

      let ctxJson = {};
      try { ctxJson = JSON.parse(document.getElementById('ctxEditor').value); } catch(e) {}

      const { lua, lauxlib, lualib, to_luastring, to_jsstring } = fengari;
      const L = lauxlib.luaL_newstate();
      lualib.luaL_openlibs(L);

      const wf = ctxJson.wf || {};
      const vars = wf.vars || {};
      const initVars = wf.initVariables || {};

      const injectVars = (obj, prefix) => {
        return Object.entries(obj).map(([k, v]) => {
          const fullKey = prefix + '["' + k + '"]';
          if (Array.isArray(v)) {
            const items = v.map(i => typeof i === 'string' ? `"${i.replace(/\\/g,'\\\\').replace(/"/g,'\\"')}"` : (i === null ? 'nil' : String(i))).join(',');
            return `${fullKey} = {${items}}`;
          } else if (v !== null && typeof v === 'object') {
            const lines = [`${fullKey} = {}`];
            Object.entries(v).forEach(([k2, v2]) => {
              if (typeof v2 === 'string') lines.push(`${fullKey}["${k2}"] = "${v2.replace(/\\/g,'\\\\').replace(/"/g,'\\"')}"`);
              else if (typeof v2 === 'number') lines.push(`${fullKey}["${k2}"] = ${v2}`);
              else if (typeof v2 === 'boolean') lines.push(`${fullKey}["${k2}"] = ${v2}`);
            });
            return lines.join('\n');
          } else if (v === null) {
            return `${fullKey} = nil`;
          } else if (typeof v === 'string') {
            return `${fullKey} = "${v.replace(/\\/g,'\\\\').replace(/"/g,'\\"')}"`;
          } else {
            return `${fullKey} = ${v}`;
          }
        }).join('\n');
      };
      if (snippetsCache) {
        for (const [modName, modCode] of Object.entries(snippetsCache)) {
          const preloadScript = `package.preload["${modName}"] = (function() ${modCode} end)`;
          lauxlib.luaL_dostring(L, to_luastring(preloadScript));
        }
      }

      const setupScript =
        `wf = {}\n` +
        `wf.vars = {}\n` +
        `wf.initVariables = {}\n` +
        injectVars(vars, 'wf.vars') + '\n' +
        injectVars(initVars, 'wf.initVariables') + '\n' +
        `_utils = {array = {new = function() return {} end, markAsArray = function(t) return t end}}\n`;

      /* override print */
      lua.lua_pushcfunction(L, (L) => {
        const n = lua.lua_gettop(L);
        const parts = [];
        for (let i = 1; i <= n; i++) {
          const t = lua.lua_type(L, i);
          if (t === lua.LUA_TSTRING)       parts.push(to_jsstring(lua.lua_tostring(L, i)));
          else if (t === lua.LUA_TNUMBER)  parts.push(String(lua.lua_tonumber(L, i)));
          else if (t === lua.LUA_TBOOLEAN) parts.push(lua.lua_toboolean(L, i) ? 'true' : 'false');
          else if (t === lua.LUA_TNIL)     parts.push('nil');
          else parts.push(to_jsstring(lua.lua_typename(L, t)));
        }
        printLines.push(parts.join('\t'));
        return 0;
      });
      lua.lua_setglobal(L, to_luastring('print'));

      const fullScript = setupScript + '\n' + code;
      const status = lauxlib.luaL_dostring(L, to_luastring(fullScript));

      if (status !== lua.LUA_OK) {
        const errRaw = lua.lua_tostring(L, -1);
        throw new Error(errRaw ? to_jsstring(errRaw) : 'Lua error');
      }

      /* grab return value */
      const top = lua.lua_gettop(L);
      if (top > 0) {
        const t = lua.lua_type(L, -1);
        if (t === lua.LUA_TSTRING)       returnVal = to_jsstring(lua.lua_tostring(L, -1));
        else if (t === lua.LUA_TNUMBER)  returnVal = lua.lua_tonumber(L, -1);
        else if (t === lua.LUA_TBOOLEAN) returnVal = lua.lua_toboolean(L, -1);
        else if (t === lua.LUA_TTABLE)   returnVal = '[table]';
        else if (t === lua.LUA_TNIL)     returnVal = 'nil';
      }

    } catch(e) {
      hasError = true;
      const elapsed = ((performance.now() - t0) / 1000).toFixed(3);
      out.innerHTML =
        `<span class="out-err">✕ Ошибка</span><br><br>` +
        `<span style="color:#f87171">${escHtml(String(e.message || e))}</span><br><br>` +
        `<span class="out-dim">-- ${elapsed}s</span>`;
    }

    if (!hasError) {
      const elapsed = ((performance.now() - t0) / 1000).toFixed(3);
      let html = '';

      if (printLines.length > 0) {
        html += printLines.map(l => `<span class="out-ok">▶</span> <span style="color:var(--text)">${escHtml(l)}</span>`).join('<br>');
        if (returnVal !== undefined) html += '<br><br>';
      }
      if (returnVal !== undefined) {
        html += `<span class="out-dim">return</span> <span style="color:#34d399">${escHtml(String(returnVal))}</span>`;
      }
      if (!html) html = `<span class="out-dim">-- выполнено, нет вывода</span>`;
      html += `<br><br><span class="out-dim">-- ${elapsed}s | exit 0</span>`;
      out.innerHTML = html;

      /* update json tab */
      const jsonKey = 'result';
      const luaBody = code.replace(/\n/g, '\\n').replace(/"/g, '\\"');
      document.getElementById('jsonOutput').innerHTML =
        `<span style="color:var(--text2)">{</span><br>` +
        `&nbsp;&nbsp;<span class="jk">"${jsonKey}"</span><span style="color:var(--text2)">: </span><span class="jl">"lua{${escHtml(luaBody)}}lua"</span><br>` +
        `<span style="color:var(--text2)">}</span>`;
    }

    runBtn.classList.remove('running');
    runBtn.innerHTML = '<svg viewBox="0 0 10 10" fill="currentColor" style="width:9px;height:9px"><polygon points="1,0 10,5 1,10"/></svg> Запустить';
  }, 30);
}

function escHtml(s) {
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}

/* ── CONFIG ── */
const API_BASE = "http://localhost:8000"; /* http://localhost:PORT */
let abortController = null;

/* ── CHAT ── */
const chatInput = document.getElementById('chatInput');
chatInput.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMsg(); } });

function buildContext() {
  const code = document.getElementById('editorTextarea').value;
  let ctx = {};
  try { ctx = JSON.parse(document.getElementById('ctxEditor').value); } catch(e) {}
  return { code, wf_context: ctx };
}

function appendMsg(role, html, streaming) {
  const msgs = document.getElementById('chatMessages');
  const div = document.createElement('div');
  div.className = 'msg ' + (role === 'user' ? 'user' : 'ai');
  if (streaming) div.id = 'streaming-msg';
  if (role === 'user') div.textContent = html;
  else div.innerHTML = html;
  msgs.appendChild(div);
  msgs.scrollTop = msgs.scrollHeight;
  return div;
}

async function sendMsg() {
  const val = chatInput.value.trim();
  if (!val) return;
  chatInput.value = '';
  chatInput.disabled = true;

  appendMsg('user', val);

  /* streaming placeholder */
  const aiDiv = appendMsg('ai', '<span class="out-dim">...</span>', true);

  try {
    abortController = new AbortController();
    document.getElementById('stopBtn').style.display = '';

    const res = await fetch(API_BASE + '/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      signal: abortController.signal,
      body: JSON.stringify({
        message: val,
        ...buildContext()
      })
    });

    if (!res.ok) throw new Error('HTTP ' + res.status + ' ' + res.statusText);

    const ct = res.headers.get('content-type') || '';

    if (ct.includes('text/event-stream') || ct.includes('text/plain')) {
      /* streaming SSE / plain text */
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let full = '';
      aiDiv.innerHTML = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        const chunk = decoder.decode(value, { stream: true });
        /* handle SSE data: lines */
        const lines = chunk.split('\n');
        for (const line of lines) {
          if (line.startsWith('data: ')) {
            const data = line.slice(6);
            if (data === '[DONE]') break;
            try { full += JSON.parse(data).content ?? data; }
            catch { full += data; }
          } else if (!line.startsWith(':') && line.trim()) {
            full += chunk; break;
          }
        }
        aiDiv.innerHTML = renderAiMsg(full);
        document.getElementById('chatMessages').scrollTop = 99999;
      }
      aiDiv.innerHTML = renderAiMsg(full);
    } else {
      /* plain JSON */
      const data = await res.json();
      const text = data.content ?? data.message ?? data.response ?? JSON.stringify(data);
      aiDiv.innerHTML = renderAiMsg(text);
    }

  } catch(e) {
    if (e.name === 'AbortError') {
      aiDiv.innerHTML += '<br><span class="out-dim">-- остановлено</span>';
    } else {
      aiDiv.innerHTML =
        `<span style="color:#f87171">Ошибка: ${escHtml(e.message)}</span><br>` +
        `<span class="out-dim">Убедись что бэкенд запущен на ${escHtml(API_BASE)}</span>`;
    }
  }

  aiDiv.removeAttribute('id');
  chatInput.disabled = false;
  chatInput.focus();
  abortController = null;
  document.getElementById('stopBtn').style.display = 'none';
}

function renderAiMsg(text) {
  /* detect code blocks ```lua ... ``` */
  let html = escHtml(text)
    .replace(/```(?:lua)?\n?([\s\S]*?)```/g, (_, code) =>
      `<div class="msg-code">${code.trim()}</div>`)
    .replace(/`([^`]+)`/g, (_, c) =>
      `<span style="font-family:var(--font);color:#818cf8;font-size:11px">${c}</span>`)
    .replace(/\n/g, '<br>');

  /* detect lua{...}lua pattern — render as json wrap */
  html = html.replace(/(lua\{[\s\S]*?\}lua)/g,
    m => `<div class="msg-json-wrap">${m}</div>`);

  return html;
}

/* stop button in sysbar */
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && abortController) abortController.abort();
});

/* init */
loadSettings();
loadSnippets();