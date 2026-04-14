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

  setTimeout(()=>{
    const prints=[];let retVal,err=false;
    try{
      if(!fengariReady)throw new Error('Интерпретатор ещё не готов');
      const{lua,lauxlib,lualib,to_luastring,to_jsstring}=fengari;
      const L=lauxlib.luaL_newstate();lualib.luaL_openlibs(L);
      const ctx=getCtx(),wf=ctx.wf||{},vars=wf.vars||{},init=wf.initVariables||{};
      const inj=(obj,pf)=>Object.entries(obj).map(([k,v])=>{
        const key=`${pf}["${k}"]`;
        if(Array.isArray(v))return`${key}={${v.map(i=>typeof i==='string'?`"${i.replace(/\\/g,'\\\\').replace(/"/g,'\\"')}"`:i===null?'nil':String(i)).join(',')}}`;
        if(v!==null&&typeof v==='object')return`${key}={}`;
        if(v===null)return`${key}=nil`;
        if(typeof v==='string')return`${key}="${v.replace(/\\/g,'\\\\').replace(/"/g,'\\"')}"`;
        return`${key}=${v}`;
      }).join('\n');
      const setup=`wf={}\nwf.vars={}\nwf.initVariables={}\n${inj(vars,'wf.vars')}\n${inj(init,'wf.initVariables')}\n_utils={array={new=function()return{}end,markAsArray=function(t)return t end}}\n`;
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
function generateMd(){
  const md='```lua\n'+getCode()+'\n```';
  navigator.clipboard.writeText(md).catch(()=>{});
}

/* ══ LO-FI PLAYER ══ */
const TRACKS = [
  {
    title: 'Lofi Study Beat',
    sub: 'Lo-Fi · Focus',
    url: 'https://cdn.pixabay.com/download/audio/2022/05/27/audio_1808fbf07a.mp3'
  },
  {
    title: 'Chill Hip Hop',
    sub: 'Lo-Fi · Relax',
    url: 'https://cdn.pixabay.com/download/audio/2022/03/15/audio_8cb749d92c.mp3'
  },
  {
    title: 'Late Night Vibes',
    sub: 'Lo-Fi · Ambient',
    url: 'https://cdn.pixabay.com/download/audio/2021/11/13/audio_cb3530fcb7.mp3'
  },
];

let lofiAudio = null;
let lofiPlaying = false;
let lofiTrackIdx = 0;
let lofiErrorCount = 0;

function lofiInit() {
  if (!lofiAudio) {
    lofiAudio = new Audio();
    lofiAudio.loop = false;
    lofiAudio.volume = (document.getElementById('lofiVol').value || 40) / 100;
    lofiAudio.addEventListener('ended', () => {
      lofiErrorCount = 0;
      lofiTrackIdx = (lofiTrackIdx + 1) % TRACKS.length;
      lofiLoadTrack();
      lofiAudio.play().catch(()=>{});
    });
    lofiAudio.addEventListener('error', () => {
      lofiErrorCount++;
      /* stop cycling if all tracks fail */
      if (lofiErrorCount >= TRACKS.length) {
        lofiPlaying = false;
        updateLofiBtn();
        const sub = document.querySelector('.tb-lofi-sub');
        if (sub) sub.textContent = 'ошибка загрузки';
        return;
      }
      lofiTrackIdx = (lofiTrackIdx + 1) % TRACKS.length;
      lofiLoadTrack();
      if (lofiPlaying) lofiAudio.play().catch(()=>{});
    });
  }
}

function lofiLoadTrack() {
  const t = TRACKS[lofiTrackIdx];
  lofiAudio.src = t.url;
  lofiAudio.load();
  const titleEl = document.querySelector('.tb-lofi-title');
  const subEl = document.querySelector('.tb-lofi-sub');
  if (titleEl) titleEl.textContent = t.title.toUpperCase();
  if (subEl) subEl.textContent = t.sub;
}

function toggleLofi() {
  const on = document.getElementById('chkLofi').checked;
  document.getElementById('tbLofi').classList.toggle('visible', on);
  if (on) {
    lofiInit();
    lofiLoadTrack();
    lofiAudio.play().then(() => {
      lofiPlaying = true;
      updateLofiBtn();
    }).catch(() => {
      /* autoplay blocked — user clicks play manually */
    });
  } else {
    if (lofiAudio) { lofiAudio.pause(); lofiAudio.src = ''; lofiPlaying = false; updateLofiBtn(); }
  }
}

function lofiToggle() {
  lofiInit();
  if (lofiPlaying) {
    lofiAudio.pause();
    lofiPlaying = false;
  } else {
    if (!lofiAudio.src) lofiLoadTrack();
    lofiErrorCount = 0;
    lofiAudio.play().catch(()=>{});
    lofiPlaying = true;
  }
  updateLofiBtn();
}

function lofiPrev() {
  lofiInit();
  lofiErrorCount = 0;
  lofiTrackIdx = (lofiTrackIdx - 1 + TRACKS.length) % TRACKS.length;
  lofiLoadTrack();
  if (lofiPlaying) lofiAudio.play().catch(()=>{});
}

function lofiNext() {
  lofiInit();
  lofiErrorCount = 0;
  lofiTrackIdx = (lofiTrackIdx + 1) % TRACKS.length;
  lofiLoadTrack();
  if (lofiPlaying) lofiAudio.play().catch(()=>{});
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
const API_BASE="http://localhost:8000";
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
  // Устанавливаем код в оба редактора
  document.getElementById('editorTextarea').value=code;
  document.getElementById('editorTextarea2').value=code;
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
  const container=document.getElementById('deepPane');
  if(!container){
    console.warn('deepPane not found');
    return;
  }
  const contentArea=container.querySelector('.output-area');
  if(!contentArea){
    console.warn('output-area not found in deepPane');
    return;
  }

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

  contentArea.innerHTML=html||'<span class="out-dim">-- ожидание действий агента...</span>';
}

// Получить результат job через /jobs/{job_id}/history
async function fetchJobResult(jobId){
  try{
    const res=await fetch(`${API_BASE}/jobs/${jobId}/history`);
    if(!res.ok)return null;
    const data=await res.json();
    // Извлекаем код из артефактов
    let code=null;
    if(data.artifacts){
      for(const artifact of data.artifacts){
        if(artifact.artifact_type==='code_candidate'&&artifact.payload_json){
          code=artifact.payload_json.code||null;
          break;
        }
      }
    }
    // Определяем завершение по статусу job
    const completed=data.job&&['completed','failed','stopped'].includes(data.job.status);
    return{
      job_id:jobId,
      status:data.job?.status,
      current_stage:data.job?.current_stage,
      code:code,
      completed:completed
    };
  }catch(e){
    console.warn('Fetch result error:',e);
    return null;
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
        runtime_payload:runtimePayload
      })
    });

    if(!res.ok)throw new Error('HTTP '+res.status);
    const data=await res.json();
    console.log('Chat response:',data);

    if(data.job_id){
      window.activeJobId=data.job_id;

      // Если код сразу есть в ответе - показываем сразу
      if(data.code){
        aiDiv.innerHTML=`<span style="color:#34d399">Задача завершена</span><br><span class="out-dim">${esc(data.status)}</span>`;
        updateJsonOutput(data.code);
        updateLuaOutput(data.code);
        aiDiv.removeAttribute('id');inp.disabled=false;inp.focus();window.abortCtrl=null;stop.style.display='none';
        return;
      }

      aiDiv.innerHTML=`<span style="color:var(--accent)">Задача запущена</span><br><span class="out-dim">Job ID: ${esc(data.job_id)}</span>`;

      // Переключаемся на вкладку "Действия агента" и показываем сообщение
      switchOutputTab('deep');
      const deepPane=document.getElementById('deepPane');
      if(deepPane){
        const contentArea=deepPane.querySelector('.output-area');
        if(contentArea){
          contentArea.innerHTML=`<span class="out-dim">-- запущена задача ${esc(data.job_id)}, ожидание events...</span>`;
        }
      }

      // Запускаем поллинг events через /jobs/{job_id}/history
      window.pollingInterval=setInterval(()=>pollJobEvents(data.job_id),1000);

      // Ждем завершения и получаем результат
      const checkCompletion=async()=>{
        const result=await fetchJobResult(data.job_id);
        if(result&&result.completed){
          stopPolling();
          if(result.code){
            aiDiv.innerHTML=`<span style="color:#34d399">Задача завершена</span><br><span class="out-dim">${esc(result.status)}</span>`;
            // Обновляем JSON поле (код в JSON обертке)
            updateJsonOutput(result.code);
            // Обновляем Lua поле (код без обертки)
            updateLuaOutput(result.code);
          }else{
            aiDiv.innerHTML=`<span style="color:#f87171">Задача завершена без кода</span><br><span class="out-dim">${esc(result.stop_reason||result.status)}</span>`;
          }
        }else if(window.activeJobId===data.job_id){
          // Продолжаем проверять
          setTimeout(checkCompletion,2000);
        }
      };
      setTimeout(checkCompletion,2000);
    }else{
      aiDiv.innerHTML=renderAi(data.content??data.message??JSON.stringify(data));
    }
  }catch(e){
    stopPolling();
    if(e.name==='AbortError')aiDiv.innerHTML+='<br><span class="out-dim">-- остановлено</span>';
    else aiDiv.innerHTML=`<span style="color:#f87171">Ошибка: ${esc(e.message)}</span>`;
  }
  aiDiv.removeAttribute('id');inp.disabled=false;inp.focus();window.abortCtrl=null;stop.style.display='none';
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
        runtime_payload:runtimePayload
      })
    });

    if(!res.ok)throw new Error('HTTP '+res.status);
    const data=await res.json();
    console.log('Chat response:',data);

    if(data.job_id){
      window.activeJobId=data.job_id;

      // Если код сразу есть в ответе - показываем сразу
      if(data.code){
        aiDiv.innerHTML=`<span style="color:#34d399">Задача завершена</span><br><span class="out-dim">${esc(data.status)}</span>`;
        updateJsonOutput(data.code);
        updateLuaOutput(data.code);
        aiDiv.removeAttribute('id');inp.disabled=false;inp.focus();window.abortCtrl=null;stop.style.display='none';
        return;
      }

      aiDiv.innerHTML=`<span style="color:var(--accent)">Задача запущена</span><br><span class="out-dim">Job ID: ${esc(data.job_id)}</span>`;

      // Переключаемся на вкладку "Действия агента" и показываем сообщение
      switchOutputTab('deep');
      const deepPane=document.getElementById('deepPane');
      if(deepPane){
        const contentArea=deepPane.querySelector('.output-area');
        if(contentArea){
          contentArea.innerHTML=`<span class="out-dim">-- запущена задача ${esc(data.job_id)}, ожидание events...</span>`;
        }
      }

      // Запускаем поллинг events через /jobs/{job_id}/history
      window.pollingInterval=setInterval(()=>pollJobEvents(data.job_id),1000);

      // Ждем завершения и получаем результат
      const checkCompletion=async()=>{
        const result=await fetchJobResult(data.job_id);
        if(result&&result.completed){
          stopPolling();
          if(result.code){
            aiDiv.innerHTML=`<span style="color:#34d399">Задача завершена</span><br><span class="out-dim">${esc(result.status)}</span>`;
            // Обновляем JSON поле (код в JSON обертке)
            updateJsonOutput(result.code);
            // Обновляем Lua поле (код без обертки)
            updateLuaOutput(result.code);
          }else{
            aiDiv.innerHTML=`<span style="color:#f87171">Задача завершена без кода</span><br><span class="out-dim">${esc(result.stop_reason||result.status)}</span>`;
          }
        }else if(window.activeJobId===data.job_id){
          // Продолжаем проверять
          setTimeout(checkCompletion,2000);
        }
      };
      setTimeout(checkCompletion,2000);
    }else{
      aiDiv.innerHTML=renderAi(data.content??data.message??JSON.stringify(data));
    }
  }catch(e){
    stopPolling();
    if(e.name==='AbortError')aiDiv.innerHTML+='<br><span class="out-dim">-- остановлено</span>';
    else aiDiv.innerHTML=`<span style="color:#f87171">Ошибка: ${esc(e.message)}</span>`;
  }
  aiDiv.removeAttribute('id');inp.disabled=false;inp.focus();window.abortCtrl=null;
}

document.addEventListener('keydown',e=>{if(e.key==='Escape'&&window.abortCtrl)window.abortCtrl.abort();});

/* ══ INIT ══ */
loadSettings();
loadSnippets();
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
window.generateMd=generateMd;
window.sendMsg=sendMsg;
window.sendMsg2=sendMsg2;
window.toggleLofi=toggleLofi;
window.lofiToggle=lofiToggle;
window.lofiPrev=lofiPrev;
window.lofiNext=lofiNext;
window.setVol=setVol;
window.loadSnippets = loadSnippets;
