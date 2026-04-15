/* ══ THEMES ══ */
const THEMES={
  dark:{bg0:'#181c2a',bg1:'#1e2235',bg2:'#252a3d',bg3:'#2e3450',bg4:'#363d5c',border:'rgba(255,255,255,0.07)',border2:'rgba(255,255,255,0.13)',text:'#dde2f0',text2:'#7a80a0',text3:'#454d6a'},
  amoled:{bg0:'#000',bg1:'#0a0a0a',bg2:'#111',bg3:'#1a1a1a',bg4:'#222',border:'rgba(255,255,255,0.05)',border2:'rgba(255,255,255,0.09)',text:'#e8e6f0',text2:'#6a6880',text3:'#3a3858'},
  light:{bg0:'#eef0f5',bg1:'#fff',bg2:'#f4f4f9',bg3:'#e8e8f0',bg4:'#d8d8e8',border:'rgba(0,0,0,0.07)',border2:'rgba(0,0,0,0.13)',text:'#1a1a2e',text2:'#555570',text3:'#aaaabc'},
  forest:{bg0:'#0c1a12',bg1:'#111f18',bg2:'#182a1e',bg3:'#1e3426',bg4:'#243e2d',border:'rgba(255,255,255,0.05)',border2:'rgba(255,255,255,0.09)',text:'#cce8d8',text2:'#5a8c6e',text3:'#2e5040'},
  rose:{bg0:'#1e1520',bg1:'#261a28',bg2:'#2e2035',bg3:'#38273f',bg4:'#42304a',border:'rgba(255,255,255,0.06)',border2:'rgba(255,255,255,0.11)',text:'#ead8f0',text2:'#8a6898',text3:'#4e3a58'},
  ocean:{bg0:'#0d1b2a',bg1:'#112236',bg2:'#162c45',bg3:'#1c3655',bg4:'#224064',border:'rgba(255,255,255,0.06)',border2:'rgba(255,255,255,0.11)',text:'#cce0f8',text2:'#5882a8',text3:'#2e4e6a'},
};
let cfg={theme:'dark',accent:'#3b8dff',radius:14};

let snippetsCache = null;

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

function loadSettings(){
  try{Object.assign(cfg,JSON.parse(localStorage.getItem('lua_cfg')||'{}'));}catch(e){}
  applyTheme(cfg.theme,false);applyAccent(cfg.accent,false);applyRadius(cfg.radius,false);
  document.querySelectorAll('.theme-card').forEach(c=>c.classList.toggle('active',c.dataset.theme===cfg.theme));
  document.querySelectorAll('.ac').forEach(s=>s.classList.toggle('active',s.dataset.color===cfg.accent));
  const rs=document.getElementById('radiusSlider');if(rs)rs.value=cfg.radius;
}
function save(){localStorage.setItem('lua_cfg',JSON.stringify(cfg));}

function applyTheme(name,sv=true){
  const t=THEMES[name];if(!t)return;
  Object.entries(t).forEach(([k,v])=>document.documentElement.style.setProperty('--'+k,v));
  cfg.theme=name;if(sv)save();
}
function applyAccent(color,sv=true){
  const r=parseInt(color.slice(1,3),16),g=parseInt(color.slice(3,5),16),b=parseInt(color.slice(5,7),16);
  const d=(f)=>'#'+[r,g,b].map(c=>Math.max(0,Math.round(c*f)).toString(16).padStart(2,'0')).join('');
  document.documentElement.style.setProperty('--accent',color);
  document.documentElement.style.setProperty('--accent2',d(.78));
  cfg.accent=color;if(sv)save();
}
function applyRadius(val,sv=true){
  document.documentElement.style.setProperty('--radius',val+'px');
  cfg.radius=+val;if(sv)save();
}
function setTheme(name){applyTheme(name);document.querySelectorAll('.theme-card').forEach(c=>c.classList.toggle('active',c.dataset.theme===name));}
function setAccent(color,el){applyAccent(color);document.querySelectorAll('.ac').forEach(s=>s.classList.remove('active'));if(el)el.classList.add('active');const ci=document.getElementById('acCustom');if(ci)ci.value=color;}
function setRadius(val){applyRadius(val);}

/* ══ SIDEBAR ══ */
document.getElementById('settingsToggle').addEventListener('click',()=>document.getElementById('sidebar').classList.toggle('open'));
document.getElementById('sidebarClose').addEventListener('click',()=>document.getElementById('sidebar').classList.remove('open'));

/* ══ SPLIT PANELS ══ */
function applySplitEditor(){
  const on=document.getElementById('chkSplitEditor').checked;
  document.getElementById('editorTabs').style.display=on?'none':'flex';
  document.getElementById('editorTabs').style.flexDirection=on?'':'column';
  document.getElementById('editorTabs').style.height=on?'':'100%';
  document.getElementById('editorSplit').style.display=on?'flex':'none';
  if(on){
    const v=document.getElementById('editorTextarea').value;
    document.getElementById('editorTextarea2').value=v;
  }
}
function applySplitOutput(){
  const on=document.getElementById('chkSplitOutput').checked;
  document.getElementById('outputTabs').style.display=on?'none':'flex';
  document.getElementById('outputSplit').style.display=on?'block':'none';
  if(on){
    document.getElementById('outputContent2').innerHTML=document.getElementById('outputContent').innerHTML;
  }
}
function applySplitChat(){
  const chk = document.getElementById('chkSplitChat');
  if (!chk) return;
  const on=chk.checked;
  document.getElementById('chatTabs').style.display=on?'none':'flex';
  document.getElementById('chatSplit').style.display=on?'block':'none';
}

/* sync split editors */
document.addEventListener('input',e=>{
  if(e.target.id==='editorTextarea')document.getElementById('editorTextarea2').value=e.target.value;
  if(e.target.id==='editorTextarea2')document.getElementById('editorTextarea').value=e.target.value;
  if(e.target.id==='ctxEditor')document.getElementById('ctxEditor2').value=e.target.value;
  if(e.target.id==='ctxEditor2')document.getElementById('ctxEditor').value=e.target.value;
});

/* ══ TABS ══ */
function switchEditorTab(tab){
  const isLua=tab==='lua';
  document.getElementById('tabLua').classList.toggle('active',isLua);
  document.getElementById('tabJson').classList.toggle('active',!isLua);
  document.getElementById('luaTabPane').style.display=isLua?'flex':'none';
  document.getElementById('jsonTabPane').style.display=isLua?'none':'flex';
}
function switchOutputTab(tab){
  const isOut=tab==='output';
  document.getElementById('tabOutput').classList.toggle('active',isOut);
  document.getElementById('tabDeep').classList.toggle('active',!isOut);
  document.getElementById('outputPane').style.display=isOut?'flex':'none';
  document.getElementById('deepPane').style.display=isOut?'none':'flex';
}
function switchChatTab(tab){
  const isChat=tab==='chat';
  document.getElementById('ctabChat').classList.toggle('active',isChat);
  document.getElementById('ctabCtx').classList.toggle('active',!isChat);
  document.getElementById('chatView').style.display=isChat?'flex':'none';
  document.getElementById('ctxView').style.display=isChat?'none':'flex';
}

/* ══ RESIZE H ══ */
(function(){
  const dh=document.getElementById('divH');
  const ep=document.getElementById('editorZone');
  const op=document.getElementById('outputZone');
  dh.addEventListener('mousedown',e=>{
    e.preventDefault();
    dh.querySelector('.pdivider-inner').style.background='var(--accent)';
    const sy=e.clientY,seh=ep.getBoundingClientRect().height,soh=op.getBoundingClientRect().height,tot=seh+soh;
    const mv=e=>{const dy=e.clientY-sy,eh=Math.max(80,Math.min(tot-60,seh+dy));ep.style.flex='none';ep.style.height=eh+'px';op.style.flex='none';op.style.height=(tot-eh)+'px';};
    const up=()=>{dh.querySelector('.pdivider-inner').style.background='';document.removeEventListener('mousemove',mv);document.removeEventListener('mouseup',up);};
    document.addEventListener('mousemove',mv);document.addEventListener('mouseup',up);
  });
})();

/* ══ RESIZE V ══ */
(function(){
  const dv=document.getElementById('divV');
  const pl=document.getElementById('panelsLeft');
  const cz=document.getElementById('chatZone');
  dv.addEventListener('mousedown',e=>{
    e.preventDefault();
    dv.classList.add('active');
    const sx=e.clientX,slw=pl.getBoundingClientRect().width,scw=cz.getBoundingClientRect().width,tot=slw+scw;
    const mv=e=>{
      const dx=e.clientX-sx;
      const lw=Math.max(300,Math.min(tot-220,slw+dx));
      pl.style.flex='none';pl.style.width=lw+'px';
      cz.style.width=(tot-lw)+'px';
    };
    const up=()=>{dv.classList.remove('active');document.removeEventListener('mousemove',mv);document.removeEventListener('mouseup',up);};
    document.addEventListener('mousemove',mv);document.addEventListener('mouseup',up);
  });
})();

/* ══ FENGARI ══ */
let fengariReady=false;
(function waitF(n){
  const s=document.getElementById('luaStatus');
  if(typeof fengari!=='undefined'&&fengari.lauxlib&&fengari.lauxlib.luaL_newstate){
    fengariReady=true;s.textContent='интерпретатор готов';s.style.color='#34d399';
    setTimeout(()=>{s.style.opacity='0';s.style.transition='opacity .5s';},2000);
  } else if(n>0){setTimeout(()=>waitF(n-1),300);}
  else{s.textContent='интерпретатор не загрузился';s.style.color='#f87171';}
})(40);

/* ══ RUN CODE ══ */
function esc(s){return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');}

function getCode(){
  return document.getElementById('chkSplitEditor').checked
    ?document.getElementById('editorTextarea2').value.trim()
    :document.getElementById('editorTextarea').value.trim();
}
function getCtx(){
  const ctxEditor = document.getElementById('ctxEditor');
  const ctxEditor2 = document.getElementById('ctxEditor2');
  let raw = '';
  if (ctxEditor && ctxEditor.offsetParent !== null) {
    raw = ctxEditor.value;
  } else if (ctxEditor2 && ctxEditor2.offsetParent !== null) {
    raw = ctxEditor2.value;
  } else {
    raw = ctxEditor ? ctxEditor.value : (ctxEditor2 ? ctxEditor2.value : '{}');
  }
  try{return JSON.parse(raw||'{}');}catch(e){return{};}
}
function setOutput(html){
  document.getElementById('outputContent').innerHTML=html;
  document.getElementById('outputContent2').innerHTML=html;
}
function setJsonOutput(html){
  document.getElementById('jsonArea').innerHTML=html;
  document.getElementById('jsonArea2').innerHTML=html;
}

function runCode(){
  const code=getCode();if(!code)return;
  const btns=[document.getElementById('runBtn'),document.getElementById('runBtn2')];
  const spin='<span style="display:inline-block;width:8px;height:8px;border:1.5px solid currentColor;border-top-color:transparent;border-radius:50%;animation:spin .6s linear infinite"></span> Запуск';
  btns.forEach(b=>{if(b){b.classList.add('running');b.innerHTML=spin;}});
  setOutput('<span class="out-dim">▶ Запуск...</span>');

  // Рекурсивный сериализатор JS -> Lua
  const jsToLua = (val) => {
    if (val === null || val === undefined) return 'nil';
    if (typeof val === 'number' || typeof val === 'boolean') return String(val);
    if (typeof val === 'string') {
      return `"${val.replace(/\\/g, '\\\\').replace(/"/g, '\\"').replace(/\n/g, '\\n').replace(/\r/g, '\\r')}"`;
    }
    if (Array.isArray(val)) {
      return '{' + val.map(jsToLua).join(',') + '}';
    }
    if (typeof val === 'object') {
      const entries = Object.entries(val).map(([k, v]) => `["${k}"] = ${jsToLua(v)}`);
      return '{' + entries.join(',') + '}';
    }
    return 'nil';
  };

  setTimeout(()=>{
    const prints=[];let retVal,err=false;
    try{
      if(!fengariReady)throw new Error('Интерпретатор ещё не готов');
      const{lua,lauxlib,lualib,to_luastring,to_jsstring}=fengari;
      const L=lauxlib.luaL_newstate();lualib.luaL_openlibs(L);
      
      const ctx=getCtx();
      const wf = ctx.wf || {};
      const vars = wf.vars || {};
      const init = wf.initVariables || {};
      const state = wf.state || {};

      const setup = [
        'wf = { vars = {}, initVariables = {}, state = {} }',
        `wf.vars = ${jsToLua(vars)}`,
        `wf.initVariables = ${jsToLua(init)}`,
        `wf.state = ${jsToLua(state)}`,
        '_utils = { array = { new = function() return {} end, markAsArray = function(t) return t end } }'
      ].join('\n');

      lua.lua_pushcfunction(L,(L)=>{
        const n=lua.lua_gettop(L);const parts=[];
        for(let i=1;i<=n;i++){const t=lua.lua_type(L,i);if(t===lua.LUA_TSTRING)parts.push(to_jsstring(lua.lua_tostring(L,i)));else if(t===lua.LUA_TNUMBER)parts.push(String(lua.lua_tonumber(L,i)));else if(t===lua.LUA_TBOOLEAN)parts.push(lua.lua_toboolean(L,i)?'true':'false');else parts.push('nil');}
        prints.push(parts.join('\t'));return 0;
      });
      lua.lua_setglobal(L,to_luastring('print'));
      const st=lauxlib.luaL_dostring(L,to_luastring(setup+'\n'+code));
      if(st!==lua.LUA_OK)throw new Error(to_jsstring(lua.lua_tostring(L,-1)));
      const top=lua.lua_gettop(L);
      if(top>0){const t=lua.lua_type(L,-1);if(t===lua.LUA_TSTRING)retVal=to_jsstring(lua.lua_tostring(L,-1));else if(t===lua.LUA_TNUMBER)retVal=lua.lua_tonumber(L,-1);else if(t===lua.LUA_TBOOLEAN)retVal=lua.lua_toboolean(L,-1);else if(t===lua.LUA_TTABLE)retVal='[table]';else retVal='nil';}
    }catch(e){err=true;setOutput(`<span class="out-err">✕ Ошибка</span><br><br><span style="color:#f87171">${esc(String(e.message))}</span>`);}
    if(!err){
      let html=prints.map(l=>`<span class="out-ok">▶</span> <span style="color:var(--text)">${esc(l)}</span>`).join('<br>');
      if(retVal!==undefined)html+=(prints.length?'<br><br>':'')+'<span class="out-dim">return</span> <span style="color:#34d399">'+esc(String(retVal))+'</span>';
      if(!html)html='<span class="out-dim">-- выполнено, нет вывода</span>';
      setOutput(html);
      const lb=code.replace(/\n/g,'\\n').replace(/"/g,'\\"');
      setJsonOutput(`<span style="color:var(--text2)">{</span><br>&nbsp;&nbsp;<span class="jk">"result"</span><span style="color:var(--text2)">: </span><span class="jl">"lua{${esc(lb)}}lua"</span><br><span style="color:var(--text2)">}</span>`);
    }
    btns.forEach(b=>{if(b){b.classList.remove('running');b.innerHTML='<svg viewBox="0 0 10 10" fill="currentColor" style="width:8px;height:8px"><polygon points="1,0 10,5 1,10"/></svg> Запустить';}});
  },30);
}

function copyCode(){navigator.clipboard.writeText(getCode()).catch(()=>{});}
function copyJson(){
  const t=document.getElementById('jsonArea').textContent;
  navigator.clipboard.writeText(t).catch(()=>{});
  const b=document.getElementById('copyJsonBtn');
  b.textContent='скопировано';b.classList.add('ok');
  setTimeout(()=>{b.textContent='Копировать';b.classList.remove('ok');},1500);
}
async function addComments(){
  const code = getCode();
  if(!code){
    setOutput('<span class="out-err">✕ Нет кода для обработки</span>');
    return;
  }

  const btn = document.getElementById('commentBtn') || document.getElementById('commentBtn2');
  const originalText = btn ? btn.textContent : '';
  if(btn){
    btn.textContent = '...';
    btn.disabled = true;
  }

  setOutput('<span class="out-dim">▶ Отправка к бэкенду...</span>');

  try{
    const res = await fetch(`${API_BASE}/add-comments`,{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({code:code})
    });

    if(!res.ok){
      const errData = await res.json().catch(()=>({}));
      throw new Error(errData.detail || 'HTTP '+res.status);
    }
    const data = await res.json();

    // Update both editors with commented code
    const commentedCode = data.code || '';
    document.getElementById('editorTextarea').value = commentedCode;
    document.getElementById('editorTextarea2').value = commentedCode;

    setOutput('<span class="out-ok">✓ Комментарии добавлены</span>');
  }catch(e){
    setOutput(`<span class="out-err">✕ Ошибка: ${esc(e.message)}</span>`);
    console.error('Add comments error:', e);
  }finally{
    if(btn){
      btn.textContent = originalText;
      btn.disabled = false;
    }
  }
}

/* ══ LO-FI RADIO ══ */
// Радиостанции с проверенными потоками
const LOFI_STATIONS = [
  {
    name: 'Lofi Girl',
    sub: 'Live Radio',
    url: 'https://play.streamafrica.net/lofiradio',
    cover: '☕'
  },
  {
    name: 'Chill Radio',
    sub: '24/7 Stream',
    url: 'https://stream-150.zeno.fm/77zm5cm5fsbtv?zt=',
    cover: '🎧'
  },
  {
    name: 'Slowed Radio',
    sub: 'Lofi Radio',
    url: 'https://slowed.reality.com/audio/stream.mp3',
    cover: '🌙'
  },
  {
    name: 'Relax FM',
    sub: 'Chill Music',
    url: 'https://stream.relaxfm.ru/chill-256.mp3',
    cover: '♪'
  }
];

let lofiAudio = null;
let lofiPlaying = false;
let lofiStationIdx = 0;
let lofiErrorCount = 0;
let lofiSwitching = false;

function lofiInit() {
  if (lofiAudio) return;

  lofiAudio = new Audio();
  lofiAudio.volume = (document.getElementById('lofiVol').value || 40) / 100;

  lofiAudio.addEventListener('canplay', () => {
    lofiSwitching = false;
    if (lofiPlaying) {
      lofiAudio.play().catch(() => {});
    }
  });

  lofiAudio.addEventListener('playing', () => {
    lofiPlaying = true;
    lofiSwitching = false;
    lofiUpdateUI();
  });

  lofiAudio.addEventListener('pause', () => {
    lofiPlaying = false;
    updateLofiBtn();
  });

  lofiAudio.addEventListener('error', (e) => {
    console.warn('Radio stream error:', e.target.error);
    if (lofiSwitching) return;
    lofiErrorCount++;
    if (lofiErrorCount >= LOFI_STATIONS.length) {
      const sub = document.querySelector('.tb-lofi-sub');
      if (sub) sub.textContent = 'все станции недоступны';
      lofiSwitching = false;
      return;
    }
    setTimeout(() => {
      lofiStationIdx = (lofiStationIdx + 1) % LOFI_STATIONS.length;
      lofiLoadCurrentStation();
    }, 800);
  });
}

function lofiLoadCurrentStation() {
  if (!lofiAudio || lofiSwitching) return;
  lofiSwitching = true;
  const station = LOFI_STATIONS[lofiStationIdx];
  lofiAudio.src = station.url;
  lofiUpdateUI();
  lofiAudio.load();
}

function lofiUpdateUI() {
  const station = LOFI_STATIONS[lofiStationIdx];
  const titleEl = document.querySelector('.tb-lofi-title');
  const subEl = document.querySelector('.tb-lofi-sub');
  const coverEl = document.querySelector('.tb-lofi-cover');
  if (titleEl) titleEl.textContent = station.name.toUpperCase();
  if (subEl) subEl.textContent = station.sub + ' · ' + (lofiStationIdx + 1) + '/' + LOFI_STATIONS.length;
  if (coverEl) coverEl.textContent = station.cover;
  updateLofiBtn();
}

function toggleLofi() {
  const on = document.getElementById('chkLofi').checked;
  const tbLofi = document.getElementById('tbLofi');
  if (tbLofi) tbLofi.classList.toggle('visible', on);

  if (on) {
    lofiErrorCount = 0;
    lofiSwitching = false;
    lofiInit();
    lofiLoadCurrentStation();
  } else {
    lofiStop();
  }
}

function lofiStop() {
  if (lofiAudio) {
    lofiAudio.pause();
    lofiAudio.src = '';
    lofiPlaying = false;
  }
  updateLofiBtn();
}

function lofiToggle() {
  if (!lofiAudio) {
    lofiInit();
    lofiLoadCurrentStation();
    return;
  }

  if (lofiPlaying) {
    lofiAudio.pause();
  } else {
    lofiErrorCount = 0;
    if (!lofiAudio.src) {
      lofiLoadCurrentStation();
    } else {
      lofiAudio.play().catch(() => {});
    }
  }
}

function lofiPrev() {
  if (!lofiAudio || lofiSwitching) return;
  lofiErrorCount = 0;
  lofiStationIdx = (lofiStationIdx - 1 + LOFI_STATIONS.length) % LOFI_STATIONS.length;
  lofiLoadCurrentStation();
}

function lofiNext() {
  if (!lofiAudio || lofiSwitching) return;
  lofiErrorCount = 0;
  lofiStationIdx = (lofiStationIdx + 1) % LOFI_STATIONS.length;
  lofiLoadCurrentStation();
}

function setVol(v) {
  document.getElementById('lofiVol').value = v;
  if (lofiAudio) lofiAudio.volume = v / 100;
}

function updateLofiBtn() {
  const btn = document.getElementById('lofiPlay');
  if (!btn) return;
  btn.textContent = lofiPlaying ? '⏸' : '▶';
  btn.classList.toggle('play', lofiPlaying);
}

document.getElementById('lofiVol').addEventListener('input', e => {
  if (lofiAudio) lofiAudio.volume = e.target.value / 100;
});
document.getElementById('volSlider').addEventListener('input', e => {
  document.getElementById('lofiVol').value = e.target.value;
  if (lofiAudio) lofiAudio.volume = e.target.value / 100;
});

/* ══ CHAT ══ */
window.abortCtrl=null;
window.activeJobId=null;
window.pollingInterval=null;
window._advancedMode=true;
const API_BASE="http://localhost:8000";

function syncAdvancedMode(on){
  window._advancedMode=!!on;
  const chk=document.getElementById('chkAdvancedMode');
  if(chk)chk.checked=on;
  const accent=getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()||'#818cf8';
  ['advToggle','advToggle2'].forEach(id=>{
    const el=document.getElementById(id);
    if(el)el.style.background=on?accent:'var(--border)';
  });
  ['advThumb','advThumb2'].forEach(id=>{
    const el=document.getElementById(id);
    if(el)el.style.left=on?'15px':'2px';
  });
}
document.getElementById('chkAdvancedMode')?.addEventListener('change',e=>syncAdvancedMode(e.target.checked));
document.getElementById('chatInput').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();sendMsg();}});
document.getElementById('chatInput2').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();sendMsg2();}});

function appendMsg(containerId,role,text,streaming){
  const msgs=document.getElementById(containerId);
  const d=document.createElement('div');
  d.className='msg '+(role==='user'?'user':'ai');
  if(streaming)d.id='stream-msg';
  if(role==='user')d.textContent=text;else d.innerHTML=text;
  msgs.appendChild(d);msgs.scrollTop=msgs.scrollHeight;return d;
}
function renderAi(text){
  return esc(text)
    .replace(/```(?:lua)?\n?([\s\S]*?)```/g,(_,c)=>`<div class="msg-code">${c.trim()}</div>`)
    .replace(/`([^`]+)`/g,(_,c)=>`<span style="font-family:var(--font);color:#818cf8;font-size:10px">${c}</span>`)
    .replace(/(lua\{[\s\S]*?\}lua)/g,m=>`<div class="msg-json">${m}</div>`)
    .replace(/\n/g,'<br>');
}

// Получить runtime_payload из поля контекст
function getRuntimePayload(){
  const ctxEditor = document.getElementById('ctxEditor');
  const ctxEditor2 = document.getElementById('ctxEditor2');
  // Берем значение из видимого редактора или из обоих
  let raw = '';
  if (ctxEditor && ctxEditor.offsetParent !== null) {
    raw = ctxEditor.value;
  } else if (ctxEditor2 && ctxEditor2.offsetParent !== null) {
    raw = ctxEditor2.value;
  } else {
    // Fallback: берем из любого доступного
    raw = ctxEditor ? ctxEditor.value : (ctxEditor2 ? ctxEditor2.value : '{}');
  }
  try{return JSON.parse(raw||'{}');}catch(e){return{};}
}

// Обновить JSON поле с кодом в JSON обертке
function updateJsonOutput(code){
  if(!code)return;
  const jsonWrapper={
    result:code,
    timestamp:new Date().toISOString()
  };
  const html=`<span style="color:var(--text2)">${esc(JSON.stringify(jsonWrapper, null, 2))}</span>`;
  setJsonOutput(html);
}

// Обновить Lua поле с кодом без обертки
function updateLuaOutput(code){
  if(!code)return;
  document.getElementById('editorTextarea').value=code;
  document.getElementById('editorTextarea2').value=code;
}

// Применить код из пайплайна: JSON-поле = binding JSON с lua{} обёрткой, Lua-поле = чистое тело скрипта
function applyPipelineCode(rawCode){
  if(!rawCode)return;
  let luaBody=rawCode;
  let parsedOk=false;
  try{
    const parsed=JSON.parse(rawCode);
    if(parsed&&typeof parsed==='object'&&!Array.isArray(parsed)){
      // JSON-поле: показываем binding-JSON с lua{} обёртками как есть
      setJsonOutput(`<span style="color:var(--text2)">${esc(JSON.stringify(parsed,null,2))}</span>`);
      parsedOk=true;
      // Lua-поле: берём первое значение и снимаем lua{...}lua
      const vals=Object.values(parsed);
      if(vals.length>0){
        luaBody=String(vals[0]).trim();
      }
    }
  }catch(e){}

  // Очистка кода от маркёров markdown и lua
  luaBody = luaBody
    .replace(/^```(?:lua)?\n?/i, '')  // Удалить ```lua в начале
    .replace(/\n?```$/i, '')          // Удалить ``` в конце
    .trim();
  
  // Дополнительная очистка если LLM выдала "lua\nlocal..."
  if (luaBody.toLowerCase().startsWith('lua\n')) {
    luaBody = luaBody.substring(4).trim();
  } else if (luaBody.toLowerCase().startsWith('lua ')) {
    luaBody = luaBody.substring(4).trim();
  }

  // Снятие обёртки lua{...}lua если она осталась
  if (luaBody.startsWith('lua{') && luaBody.endsWith('}lua')) {
    luaBody = luaBody.slice(4, -4).trim();
  }

  if(!parsedOk){
    // Если не JSON — fallback: wrap в lua{} для JSON-поля
    const lb=luaBody.replace(/\n/g,'\\n').replace(/"/g,'\\"');
    setJsonOutput(`<span style="color:var(--text2)">{</span><br>&nbsp;&nbsp;<span class="jk">"result"</span><span style="color:var(--text2)">: </span><span class="jl">"lua{${esc(lb)}}lua"</span><br><span style="color:var(--text2)">}</span>`);
  }
  document.getElementById('editorTextarea').value=luaBody;
  document.getElementById('editorTextarea2').value=luaBody;
}

// Поллинг events для "Действия агента" через /jobs/{job_id}/history
async function pollJobEvents(jobId){
  try{
    const res=await fetch(`${API_BASE}/jobs/${jobId}/history`);
    if(!res.ok){
      console.warn('Poll HTTP error:',res.status);
      return;
    }
    const data=await res.json();
    console.log('Poll data:',data);
    if(data.events&&data.events.length>0){
      updateAgentActions(data.events);
    }else if(data.events){
      // Показываем что поллинг работает, но events пока нет
      const container=document.getElementById('deepPane');
      if(container){
        const contentArea=container.querySelector('.output-area');
        if(contentArea&&contentArea.innerHTML.includes('ожидание')){
          contentArea.innerHTML='<span class="out-dim">-- ожидание действий агента (polling active)...</span>';
        }
      }
    }
  }catch(e){
    console.warn('Poll events error:',e);
  }
}

// Обновить поле "Действия агента"
function updateAgentActions(events){
  console.log('updateAgentActions called with',events.length,'events');
  const deepPane=document.getElementById('deepPane');
  const deepContent2=document.getElementById('deepContent2');
  
  const contentArea = deepPane ? deepPane.querySelector('.output-area') : null;

  const html=events.map(e=>{
    const stage=e.stage||'unknown';
    const status=e.status||'unknown';
    const summary=e.summary||'';
    const time=e.created_at?new Date(e.created_at).toLocaleTimeString():'';
    const statusColor=status==='completed'?'#34d399':status==='failed'?'#f87171':'#818cf8';
    return `<div style="margin-bottom:8px;padding:8px;background:var(--bg2);border-radius:var(--radius);font-size:12px;">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
        <span style="color:var(--accent);font-weight:600;">${esc(stage)}</span>
        <span style="color:${statusColor};font-size:11px;">${esc(status)}</span>
      </div>
      <div style="color:var(--text);margin-bottom:4px;">${esc(summary)}</div>
      <div style="color:var(--text3);font-size:10px;">${esc(time)}</div>
    </div>`;
  }).join('');

  if(contentArea) contentArea.innerHTML=html||'<span class="out-dim">-- ожидание действий агента...</span>';
  if(deepContent2) deepContent2.innerHTML=html||'<span class="out-dim">-- ожидание действий агента...</span>';
}

// Получить результат job через /jobs/{job_id}/history
async function fetchJobResult(jobId){
  try{
    const res=await fetch(`${API_BASE}/jobs/${jobId}/history`);
    if(!res.ok)return null;
    const data=await res.json();
    // Извлекаем код и suggestions из артефактов
    let code=null;
    let suggestions=[];
    if(data.artifacts){
      for(const artifact of data.artifacts){
        if(artifact.artifact_type==='code_candidate'&&artifact.payload_json){
          code=artifact.payload_json.code||null;
        }
        if(artifact.artifact_type==='user_suggestions'&&artifact.payload_json){
          const s = artifact.payload_json;
          suggestions = (s.suggestions || []).concat(s.questions || []);
        }
      }
    }
    const status=data.job?.status;
    // Определяем завершение по статусу job
    const completed=data.job&&['completed','failed','stopped','aborted'].includes(status);
    // Проверяем lint_warn в последнем событии
    let lint_warn=false;
    if(completed&&data.events&&data.events.length>0){
      const lastEvt=data.events[data.events.length-1];
      if(lastEvt?.payload?.lint_warn)lint_warn=true;
    }
    // Если ждем уточнений — подгружаем вопросы
    let clarifications=[];
    if(status==='waiting_user_clarification'){
      try{
        const clarRes=await fetch(`${API_BASE}/jobs/${jobId}/clarifications`);
        if(clarRes.ok) clarifications=await clarRes.json();
      }catch(e){console.warn('Clarifications fetch error:',e);}
    }
    return{
      job_id:jobId,
      status:status,
      current_stage:data.job?.current_stage,
      code:code,
      suggestions:suggestions,
      completed:completed,
      lint_warn:lint_warn,
      waiting_clarification:status==='waiting_user_clarification',
      clarifications:clarifications,
    };
  }catch(e){
    console.warn('Fetch result error:',e);
    return null;
  }
}

// Показать UI с вопросами уточнения в чате
function showClarificationUI(aiDiv,clarifications,jobId,containerId){
  const pending=clarifications[clarifications.length-1];
  if(!pending||!pending.questions||!pending.questions.length)return;
  const qHtml=pending.questions.map((q,i)=>`
    <div style="margin-bottom:10px">
      <div style="color:var(--text);margin-bottom:4px;font-size:12px">${esc(q)}</div>
      <input id="clar-inp-${i}" class="chat-input" style="width:100%;box-sizing:border-box;font-size:12px;margin:0" placeholder="Ваш ответ...">
    </div>`).join('');
  aiDiv.innerHTML=`<div style="color:var(--accent);font-weight:600;margin-bottom:10px">Нужны уточнения:</div>${qHtml}<button class="chat-send" style="margin-top:6px;width:100%;justify-content:center" onclick="submitClarification('${jobId}','${pending.clarification_id}',${pending.questions.length},'${containerId}')">Отправить</button>`;
  aiDiv.removeAttribute('id');
}

// Отправить ответы на уточнения и возобновить пайплайн
async function submitClarification(jobId,clarId,count,containerId){
  const answers=[];
  for(let i=0;i<count;i++){
    const inp=document.getElementById('clar-inp-'+i);
    answers.push(inp?inp.value.trim():'');
  }
  const processingDiv=appendMsg(containerId,'ai','<span class="out-dim">Отправляю ответы...</span>',true);
  try{
    const res=await fetch(`${API_BASE}/jobs/${jobId}/clarifications/${clarId}/answers`,{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({answers}),
    });
    if(!res.ok)throw new Error('HTTP '+res.status);
    processingDiv.innerHTML='<span class="out-dim">Ответы отправлены, продолжаю...</span>';
    window.activeJobId=jobId;
    window.pollingInterval=setInterval(()=>pollJobEvents(jobId),1000);
    const check=async()=>{
      const result=await fetchJobResult(jobId);
      if(result&&result.completed){
        stopPolling();
        if(result.code){
          processingDiv.innerHTML=`<span style="color:#34d399">Задача завершена</span>`;
          applyPipelineCode(result.code);
        }else{
          processingDiv.innerHTML=`<span style="color:#f87171">Завершено без кода</span><br><span class="out-dim">${esc(result.status)}</span>`;
        }
        processingDiv.removeAttribute('id');
      }else if(result&&result.waiting_clarification&&result.clarifications.length>0){
        stopPolling();
        processingDiv.innerHTML='';
        showClarificationUI(processingDiv,result.clarifications,jobId,containerId);
      }else if(window.activeJobId===jobId){
        setTimeout(check,2000);
      }
    };
    setTimeout(check,2000);
  }catch(e){
    processingDiv.innerHTML=`<span style="color:#f87171">Ошибка отправки: ${esc(e.message)}</span>`;
    processingDiv.removeAttribute('id');
  }
}

// Остановить поллинг
function stopPolling(){
  if(window.pollingInterval){
    clearInterval(window.pollingInterval);
    window.pollingInterval=null;
  }
  window.activeJobId=null;
}

function applySuggestion(text) {
  const inp = document.getElementById('chatInput');
  const chatView = document.getElementById('chatView');
  const isSecondChat = chatView && chatView.offsetParent === null;
  
  const targetInp = isSecondChat ? document.getElementById('chatInput2') : document.getElementById('chatInput');
  if (targetInp) {
    targetInp.value = "Примени улучшение: " + text;
    if (isSecondChat) sendMsg2(); else sendMsg();
  }
}

function renderSuggestions(suggestions) {
  if (!suggestions || suggestions.length === 0) return '';
  return `<div class="suggestions-block" style="margin-top:12px;padding:10px;background:var(--bg3);border-radius:var(--radius);border-left:3px solid var(--accent);">
    <div style="font-weight:600;font-size:11px;color:var(--accent);margin-bottom:8px;text-transform:uppercase;letter-spacing:0.5px;">Меры по улучшению (кликните для применения):</div>
    <div style="display:flex;flex-direction:column;gap:6px;">
      ${suggestions.map(s => {
        const safeText = esc(s).replace(/'/g, "\\'");
        return `<div class="suggestion-item" 
             onclick="applySuggestion('${safeText}')" 
             style="font-size:12px;color:var(--text);background:var(--bg2);padding:8px 10px;border-radius:10px;cursor:pointer;border:1px solid var(--border);transition:all 0.2s;line-height:1.4;"
             onmouseover="this.style.borderColor='var(--accent)';this.style.background='var(--bg4)'"
             onmouseout="this.style.borderColor='var(--border)';this.style.background='var(--bg2)'">
          ${esc(s)}
        </div>`;
      }).join('')}
    </div>
  </div>`;
}

async function sendMsg(){
  const inp=document.getElementById('chatInput');
  const val=inp.value.trim();if(!val)return;
  inp.value='';inp.disabled=true;
  appendMsg('chatMessages','user',val);
  const aiDiv=appendMsg('chatMessages','ai','<span class="out-dim">Запуск задачи...</span>',true);
  const stop=document.getElementById('stopBtn');

  // Останавливаем предыдущий поллинг
  stopPolling();

  try{
    window.abortCtrl=new AbortController();stop.style.display='';

    // Получаем runtime_payload из поля контекст
    const runtimePayload=getRuntimePayload();

    const res=await fetch(API_BASE+'/api/chat',{
      method:'POST',
      signal:window.abortCtrl.signal,
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({
        message:val,
        code:getCode(),
        wf_context:getCtx(),
        runtime_payload:runtimePayload,
        fast_mode:!window._advancedMode,
      })
    });

    if(!res.ok)throw new Error('HTTP '+res.status);
    const data=await res.json();
    console.log('Chat response:',data);

    if(data.job_id){
      window.activeJobId=data.job_id;

      // Если код сразу есть в ответе - показываем сразу
      if(data.code){
        const suggestionHtml = renderSuggestions(data.suggestions);
        aiDiv.innerHTML=`<span style="color:#34d399">Задача завершена</span>${suggestionHtml}`;
        applyPipelineCode(data.code);
        aiDiv.removeAttribute('id');inp.disabled=false;inp.focus();window.abortCtrl=null;stop.style.display='none';
        return;
      }

      aiDiv.innerHTML=`<span style="color:var(--accent)">Задача запущена</span><br><span class="out-dim">Job ID: ${esc(data.job_id)}</span>`;

      // Переключаемся на вкладку "Действия агента" и показываем сообщение
      switchOutputTab('deep');
      const deepPane=document.getElementById('deepPane');
      const deepContent2=document.getElementById('deepContent2');
      if(deepPane){
        const contentArea=deepPane.querySelector('.output-area');
        if(contentArea) contentArea.innerHTML=`<span class="out-dim">-- запущена задача ${esc(data.job_id)}, ожидание events...</span>`;
      }
      if(deepContent2){
        deepContent2.innerHTML=`<span class="out-dim">-- запущена задача ${esc(data.job_id)}, ожидание events...</span>`;
      }

      // Запускаем поллинг events через /jobs/{job_id}/history
      window.pollingInterval=setInterval(()=>pollJobEvents(data.job_id),1000);

      // Ждем завершения и получаем результат
      const checkCompletion=async()=>{
        const result=await fetchJobResult(data.job_id);
        if(result&&result.completed){
          stopPolling();
          const suggestionHtml = renderSuggestions(result.suggestions);

          if(result.code){
            const lintMsg=result.lint_warn?'<br><span style="color:#fbbf24;font-size:10px">⚠ линтер не прошёл, код возвращён как есть</span>':'';
            aiDiv.innerHTML=`<span style="color:#34d399">Задача завершена</span>${lintMsg}${suggestionHtml}`;
            applyPipelineCode(result.code);
          }else{
            aiDiv.innerHTML=`<span style="color:#f87171">Задача завершена без кода</span><br><span class="out-dim">${esc(result.status)}</span>${suggestionHtml}`;
          }
          aiDiv.removeAttribute('id');inp.disabled=false;inp.focus();window.abortCtrl=null;stop.style.display='none';
        }else if(result&&result.waiting_clarification&&result.clarifications.length>0){
          stopPolling();
          showClarificationUI(aiDiv,result.clarifications,data.job_id,'chatMessages');
          inp.disabled=false;inp.focus();window.abortCtrl=null;stop.style.display='none';
        }else if(window.activeJobId===data.job_id){
          // Продолжаем проверять
          setTimeout(checkCompletion,2000);
        }
      };
      setTimeout(checkCompletion,2000);
    }else{
      aiDiv.innerHTML=renderAi(data.content??data.message??JSON.stringify(data));
      aiDiv.removeAttribute('id');inp.disabled=false;inp.focus();window.abortCtrl=null;stop.style.display='none';
    }
  }catch(e){
    stopPolling();
    if(e.name==='AbortError')aiDiv.innerHTML+='<br><span class="out-dim">-- остановлено</span>';
    else aiDiv.innerHTML=`<span style="color:#f87171">Ошибка: ${esc(e.message)}</span>`;
    aiDiv.removeAttribute('id');inp.disabled=false;inp.focus();window.abortCtrl=null;stop.style.display='none';
  }
}

async function sendMsg2(){
  const inp=document.getElementById('chatInput2');
  const val=inp.value.trim();if(!val)return;
  inp.value='';inp.disabled=true;
  appendMsg('chatMessages2','user',val);
  const aiDiv=appendMsg('chatMessages2','ai','<span class="out-dim">Запуск задачи...</span>',true);

  // Останавливаем предыдущий поллинг
  stopPolling();

  try{
    window.abortCtrl=new AbortController();

    // Получаем runtime_payload из поля контекст
    const runtimePayload=getRuntimePayload();

    const res=await fetch(API_BASE+'/api/chat',{
      method:'POST',
      signal:window.abortCtrl.signal,
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({
        message:val,
        code:getCode(),
        wf_context:getCtx(),
        runtime_payload:runtimePayload,
        fast_mode:!window._advancedMode,
      })
    });

    if(!res.ok)throw new Error('HTTP '+res.status);
    const data=await res.json();
    console.log('Chat response:',data);

    if(data.job_id){
      window.activeJobId=data.job_id;

      // Если код сразу есть в ответе - показываем сразу
      if(data.code){
        const suggestionHtml = renderSuggestions(data.suggestions);
        aiDiv.innerHTML=`<span style="color:#34d399">Задача завершена</span>${suggestionHtml}`;
        applyPipelineCode(data.code);
        aiDiv.removeAttribute('id');inp.disabled=false;inp.focus();window.abortCtrl=null;stop.style.display='none';
        return;
      }

      aiDiv.innerHTML=`<span style="color:var(--accent)">Задача запущена</span><br><span class="out-dim">Job ID: ${esc(data.job_id)}</span>`;

      // Переключаемся на вкладку "Действия агента" и показываем сообщение
      switchOutputTab('deep');
      const deepPane=document.getElementById('deepPane');
      const deepContent2=document.getElementById('deepContent2');
      if(deepPane){
        const contentArea=deepPane.querySelector('.output-area');
        if(contentArea) contentArea.innerHTML=`<span class="out-dim">-- запущена задача ${esc(data.job_id)}, ожидание events...</span>`;
      }
      if(deepContent2){
        deepContent2.innerHTML=`<span class="out-dim">-- запущена задача ${esc(data.job_id)}, ожидание events...</span>`;
      }

      // Запускаем поллинг events через /jobs/{job_id}/history
      window.pollingInterval=setInterval(()=>pollJobEvents(data.job_id),1000);

      // Ждем завершения и получаем результат
      const checkCompletion=async()=>{
        const result=await fetchJobResult(data.job_id);
        if(result&&result.completed){
          stopPolling();
          const suggestionHtml = renderSuggestions(result.suggestions);

          if(result.code){
            const lintMsg=result.lint_warn?'<br><span style="color:#fbbf24;font-size:10px">⚠ линтер не прошёл, код возвращён как есть</span>':'';
            aiDiv.innerHTML=`<span style="color:#34d399">Задача завершена</span>${lintMsg}${suggestionHtml}`;
            applyPipelineCode(result.code);
          }else{
            aiDiv.innerHTML=`<span style="color:#f87171">Задача завершена без кода</span><br><span class="out-dim">${esc(result.status)}</span>${suggestionHtml}`;
          }
          aiDiv.removeAttribute('id');inp.disabled=false;inp.focus();window.abortCtrl=null;
        }else if(result&&result.waiting_clarification&&result.clarifications.length>0){
          stopPolling();
          showClarificationUI(aiDiv,result.clarifications,data.job_id,'chatMessages2');
          inp.disabled=false;inp.focus();window.abortCtrl=null;
        }else if(window.activeJobId===data.job_id){
          // Продолжаем проверять
          setTimeout(checkCompletion,2000);
        }
      };
      setTimeout(checkCompletion,2000);
    }else{
      aiDiv.innerHTML=renderAi(data.content??data.message??JSON.stringify(data));
      aiDiv.removeAttribute('id');inp.disabled=false;inp.focus();window.abortCtrl=null;
    }
  }catch(e){
    stopPolling();
    if(e.name==='AbortError')aiDiv.innerHTML+='<br><span class="out-dim">-- остановлено</span>';
    else aiDiv.innerHTML=`<span style="color:#f87171">Ошибка: ${esc(e.message)}</span>`;
    aiDiv.removeAttribute('id');inp.disabled=false;inp.focus();window.abortCtrl=null;
  }
}

document.addEventListener('keydown',e=>{if(e.key==='Escape'&&window.abortCtrl)window.abortCtrl.abort();});

/* ══ INIT ══ */
loadSettings();
loadSnippets();
syncAdvancedMode(true);
document.getElementById('editorTabs').style.display='flex';
document.getElementById('editorTabs').style.flexDirection='column';
document.getElementById('editorTabs').style.height='100%';

/* ══ GLOBAL EXPORTS (required for onclick= in HTML) ══ */
window.setTheme=setTheme;
window.setAccent=setAccent;
window.setRadius=setRadius;
window.switchEditorTab=switchEditorTab;
window.switchOutputTab=switchOutputTab;
window.switchChatTab=switchChatTab;
window.applySplitEditor=applySplitEditor;
window.applySplitOutput=applySplitOutput;
window.applySplitChat=applySplitChat;
window.runCode=runCode;
window.copyCode=copyCode;
window.copyJson=copyJson;
window.addComments=addComments;
window.applySuggestion=applySuggestion;
window.sendMsg=sendMsg;
window.sendMsg2=sendMsg2;
window.submitClarification=submitClarification;
window.syncAdvancedMode=syncAdvancedMode;
window.toggleLofi=toggleLofi;
window.lofiToggle=lofiToggle;
window.lofiPrev=lofiPrev;
window.lofiNext=lofiNext;
window.setVol=setVol;
window.loadSnippets = loadSnippets;
