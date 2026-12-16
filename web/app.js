const $ = id => document.getElementById(id);
let register = false, selected = null, poll;
async function request(path, data) {
  const response = await fetch('/api/' + path, data ? {method:'POST',body:JSON.stringify(data)} : {});
  const result = await response.json();
  if (!response.ok) throw Error(result.error || '请求失败');
  return result;
}
$('mode').onclick = () => {
  register = !register;
  $('authTitle').textContent = register ? '创建账号' : '登录工作台';
  $('submit').textContent = register ? '注册并登录' : '登录';
  $('password').autocomplete = register ? 'new-password' : 'current-password';
  $('mode').textContent = register ? '已有账号，去登录' : '创建新账号';
  $('error').textContent = '';
};
$('credentials').onsubmit = async event => {
  event.preventDefault();
  $('submit').disabled = true;
  try {
    await request(register ? 'register' : 'login',{email:$('email').value,password:$('password').value});
    $('password').value = '';
    await refresh();
  } catch (error) { $('error').textContent = error.message; }
  finally { $('submit').disabled = false; }
};
function element(tag,text,parent) {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}
const folded = new Set();
let libraryOpen = false;
async function openEpisode(id) {
  if (!await flushEditor()) return;
  libraryOpen = false;
  selected = id;
  comparison = false;
  await refresh();
}
function renderLibrary(rows) {
  const list = $('libraryList');
  list.replaceChildren();
  const groups = new Map();
  for (const ep of rows) {
    if (!ep.work) continue;
    const key = ep.group || ep.project;
    if (!groups.has(key)) {
      const card = element('article','',list);
      element('h2',ep.project,card);
      const delivery=element('button','导出交稿包',card);
      delivery.onclick=()=>openDelivery(rows.filter(row=>row.group===ep.group && row.work));
      groups.set(key,card);
    }
    const button = element('button',ep.title+' · '+(ep.final?.version===ep.work.version?'已定稿':ep.final?'定稿后有修改':'工作稿'),groups.get(key));
    button.onclick = () => openEpisode(ep.id);
  }
  if (!groups.size) element('p','还没有已保存的剧本。应用一份候选稿后，即可在这里继续编辑。',list);
}
function openDelivery(episodes) {
  const project=episodes[0];
  $('deliveryProject').textContent=project.project;
  const list=$('deliveryEpisodes');
  list.replaceChildren();
  const fields=episodes.map(ep=>{
    const row=element('div','',list);
    const label=element('label','',row);
    const checkbox=element('input','',label);
    checkbox.type='checkbox';checkbox.checked=true;
    label.append(ep.title);
    const select=element('select','',row);
    select.setAttribute('aria-label',ep.title+'交稿版本');
    if(ep.final)select.add(new Option(ep.final.version===ep.work.version?'定稿':'上次定稿','final'));
    select.add(new Option('当前工作稿','work'));
    return {ep,checkbox,select};
  });
  const all=$('allDelivery');
  const download=$('downloadDelivery');
  let pending=false;
  function updateSelection() {
    const chosen=fields.filter(field=>field.checkbox.checked);
    const finals=chosen.filter(field=>field.select.value==='final').length;
    all.checked=chosen.length===fields.length;
    all.indeterminate=chosen.length>0 && !all.checked;
    for(const field of fields) field.select.disabled=!field.checkbox.checked;
    $('deliveryCount').textContent='已选 '+chosen.length+' 集 · 定稿 '+finals+' · 工作稿 '+(chosen.length-finals);
    download.disabled=pending || chosen.length===0;
  }
  list.onchange=()=>{updateSelection();$('deliveryStatus').textContent='';};
  all.onchange=()=>{
    for(const field of fields) field.checkbox.checked=all.checked;
    list.onchange();
  };
  list.inert=false;
  all.disabled=false;
  updateSelection();
  $('deliveryStatus').textContent='';
  $('deliveryDialog').showModal();
  $('downloadDelivery').onclick=async()=>{
    const choices={};
    for(const {ep,checkbox,select} of fields)if(checkbox.checked) {
      const type=select.value;
      choices[ep.id]=[type,ep[type].version];
    }
    if(!Object.keys(choices).length){$('deliveryStatus').textContent='请至少选择一集';return;}
    pending=true;
    all.disabled=true;
    list.inert=true;
    updateSelection();
    $('deliveryStatus').textContent='正在生成交稿包…';
    try {
      const response=await fetch('/api/delivery',{method:'POST',body:JSON.stringify({group:project.group,episodes:choices})});
      if(!response.ok)throw Error((await response.json()).error);
      const url=URL.createObjectURL(await response.blob());
      const link=document.createElement('a');link.href=url;link.download=project.project+'-交稿包.docx';link.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
      if(list.contains(fields[0].checkbox)) $('deliveryStatus').textContent='交稿包已生成';
    }catch(error){if(list.contains(fields[0].checkbox)) $('deliveryStatus').textContent=error.message;}
    finally{
      if(list.contains(fields[0].checkbox)){
        pending=false;
        list.inert=false;
        all.disabled=false;
        updateSelection();
      }
    }
  };
}
$('closeDelivery').onclick=()=>$('deliveryDialog').close();
$('libraryButton').onclick = async () => {
  if (!await flushEditor()) return;
  libraryOpen = !libraryOpen;
  await refresh();
};
$('backToWork').onclick = () => { libraryOpen = false; refresh(); };
let candidateKey = '';
let linkedParagraphs = [];

function renderParagraphs(container, body) {
  let scene = '';
  const paragraphs = [];
  container.replaceChildren();
  for (const line of body.split(/(\n)/)) {
    if (!line.trim()) { container.append(line); continue; }
    const heading = line.match(/^\s*#*\s*(\d+[-－—]\d+|第[零〇一二三四五六七八九十百\d]+场)/);
    if (heading) scene = heading[1].replace(/[－—]/g,'-');
    const speaker = line.replace(/^\s*▲\s*/, '').match(/^\s*([^：:（(]{1,12})(?:[（(][^）)]*[）)])?[：:]/)?.[1]?.trim();
    const kind = heading ? 'heading' : speaker || (line.trimStart().startsWith('▲') ? 'action' : '');
    const node = element('span',line,container);
    node.className = 'script-paragraph';
    const words = line.replace(/[^\p{L}\p{N}]/gu,'');
    const grams = new Set(Array.from(words,(c,i)=>words.slice(i,i+2)));
    paragraphs.push({node,scene,kind,grams,words});
    if (heading || /^\s*(?:#{1,6}\s+|场景|场次)/.test(line)) node.classList.add('scene-label');
  }
  return paragraphs;
}

function pairParagraphs(source, target) {
  return source.map((p,i)=>{
    let match = null, best = -Infinity;
    for (const [j,q] of target.entries()) {
      let shared = 0;
      for (const gram of p.grams) if (q.grams.has(gram)) shared++;
      const similarity = 2 * shared / Math.max(1,p.grams.size + q.grams.size);
      const distance = Math.abs(i/Math.max(1,source.length-1) - j/Math.max(1,target.length-1));
      const score = 3*similarity - distance + (p.kind && p.kind===q.kind ? 1 : 0)
        + (p.scene && p.scene===q.scene ? 1.5 : 0) + (p.words && p.words===q.words ? 4 : 0);
      if (score > best) { best=score; match=q.node; }
    }
    return match;
  });
}
function alignPeer(source, peer) {
  const from = source.closest('.candidate-body');
  const to = peer.closest('.candidate-body');
  const offset = source.getBoundingClientRect().top - from.getBoundingClientRect().top;
  // Keep the same reading position even when the match is the first or last paragraph.
  to.style.removeProperty('--align-before');
  to.style.removeProperty('--align-after');
  let target = to.scrollTop + peer.getBoundingClientRect().top - to.getBoundingClientRect().top - offset;
  if (target < 0) {
    to.style.setProperty('--align-before', Math.ceil(-target) + 'px');
    target = 0;
  } else {
    const extra = target - (to.scrollHeight - to.clientHeight);
    if (extra > 0) to.style.setProperty('--align-after', Math.ceil(extra) + 'px');
  }
  to.scrollTop = target;
}
function highlightParagraphs(nodes, anchor = nodes[0]) {
  const selected = new Set(nodes);
  const highlighted = new Set(nodes);
  for (const [node,peer] of linkedParagraphs) {
    if (!peer || !selected.has(node)) continue;
    highlighted.add(peer);
    if (node === anchor) alignPeer(node,peer);
  }
  for (const [node] of linkedParagraphs) node.classList.toggle('linked-highlight',highlighted.has(node));
}
function highlightSelection() {
  const selection = window.getSelection();
  if (!selection.rangeCount || selection.isCollapsed) return false;
  const source = selection.anchorNode?.parentElement?.closest('.candidate-body');
  if (!source) return false;
  const range = selection.getRangeAt(0);
  const paragraphs = [...source.querySelectorAll('.script-paragraph')].filter(node=>range.intersectsNode(node));
  const focus = selection.focusNode?.parentElement?.closest('.script-paragraph');
  highlightParagraphs(paragraphs, paragraphs.includes(focus) ? focus : paragraphs[0]);
  return true;
}
document.addEventListener('selectionchange',highlightSelection);
$('drafts').addEventListener('click',event=>{
  const paragraph = event.target.closest('.script-paragraph');
  if (paragraph && !highlightSelection()) highlightParagraphs([paragraph]);
});

let openingCheckout=false;
$('walletButton').onclick=async()=>{
  $('walletStatus').textContent='';
  $('walletDialog').showModal();
  try{await refresh();}catch{$('walletStatus').textContent='暂时无法刷新余额';}
};
$('closeWallet').onclick=()=>$('walletDialog').close();
$('buyCredits').onclick=async()=>{
  if(openingCheckout || !await flushEditor())return;
  openingCheckout=true;
  $('buyCredits').disabled=true;
  try{location.assign((await request('checkout',{})).url);}
  catch(error){openingCheckout=false;$('walletStatus').textContent=error.message;$('buyCredits').disabled=false;}
};
let refreshVersion = 0;
async function refresh() {
  const version = ++refreshVersion;
  clearTimeout(poll);
  const state = await request('state');
  if (version !== refreshVersion) return;
  $('auth').hidden = !!state.user;
  $('studio').hidden = !state.user;
  if (!state.user) return;
  $('account').textContent = state.user;
  $('accountLabel').textContent=state.nickname || state.user.split('@')[0];
  $('openAccount').dataset.nickname=state.nickname;
  const funds=state.wallet;
  $('walletButtonLabel').textContent=funds.balance+' 冻干';
  $('walletButton').setAttribute('aria-label','冻干钱包，余额 '+funds.balance+' 冻干，查看余额与充值');
  $('walletBalance').textContent=funds.balance+' 冻干';
  $('buyCredits').disabled=!funds.enabled || openingCheckout;
  $('buyCredits').textContent=funds.enabled?'购买 '+funds.pack+' 冻干 · ¥'+(funds.price/100).toFixed(2):(funds.price?funds.pack+' 冻干 · ¥'+(funds.price/100).toFixed(2)+'（充值暂未开放）':'充值暂未开放');
  $('walletHistory').replaceChildren();
  for(const [reason,amount] of funds.history)element('li',reason+'　'+(amount>0?'+':'')+amount,$('walletHistory'));
  if(new URLSearchParams(location.search).get('wallet')==='1'){
    const params=new URLSearchParams(location.search);
    history.replaceState(null,'',location.pathname);
    $('walletDialog').showModal();
    if(params.has('session')){
      $('walletStatus').textContent='正在核对支付结果…';
      request('payment-status',{session:params.get('session')}).then(async result=>{
        $('walletStatus').textContent=result.paid?'充值已到账':'支付尚未确认，可稍后刷新余额';
        await refresh();
      }).catch(error=>{$('walletStatus').textContent=error.message;});
    }else $('walletStatus').textContent=params.has('cancelled')?'已返回钱包，请在最近收支中查看到账记录。':'';
  }
  const rows = state.episodes;
  const resumeKey='scriptcat.resume.'+state.user;
  if(selected===null) {
    try {selected=Number(localStorage.getItem(resumeKey));} catch {}
  }
  const active = rows.find(e => e.id === selected) || rows[0];
  if(active){selected=active.id;try {localStorage.setItem(resumeKey,String(selected));}catch{}}

  $('library').hidden = !libraryOpen;
  $('libraryButton').setAttribute('aria-pressed',String(libraryOpen));
  if (libraryOpen) renderLibrary(rows);
  $('empty').hidden = libraryOpen || !!active;
  $('work').hidden = libraryOpen || !active;
  $('episodes').replaceChildren();
  let groupKey, directory;
  for (const ep of rows) {
    const key = ep.group || ep.project;
    if (groupKey !== key) {
      const section = element('section','',$('episodes'));
      const row = element('div','',section);
      row.className = 'project-row';
      const toggle = element('button','',row);
      element('span',ep.project,toggle);
      toggle.title = ep.project;
      toggle.className = 'project-toggle';
      const remove = element('button','',row);
      remove.className = 'project-delete';
      remove.title = '删除《'+ep.project+'》';
      remove.setAttribute('aria-label',remove.title);
      element('span','',remove).className = 'bin';
      const list = element('ul','',section);
      directory = list;
      list.id = 'episodes-'+ep.id;
      toggle.setAttribute('aria-controls',list.id);
      function setFolded(value) {
        list.hidden = value;
        toggle.setAttribute('aria-expanded',String(!value));
      }
      setFolded(folded.has(key));
      toggle.onclick = () => {
        const collapse = !list.hidden;
        if (collapse) folded.add(key); else folded.delete(key);
        setFolded(collapse);
      };
      remove.onclick = async () => {
        if (!await flushEditor()) return;
        if (!confirm('删除《'+ep.project+'》？全部 '+list.children.length+' 集的大纲和备选稿都将永久删除。')) return;
        remove.disabled = true;
        try {
          await request('delete-project',{group:ep.group});
          folded.delete(key);
          await refresh();
        } catch (error) {
          alert(error.message);
          remove.disabled = false;
        }
      };
    }
    groupKey = key;
    const button = element('button',ep.title,element('li','',directory));
    button.title = ep.title;
    button.classList.toggle('active',ep.id === active.id);
    button.onclick = () => openEpisode(ep.id);
  }
  scheduleGuide(state.user,rows,active);
  if (!active) {editing=null;comparison=false;return;}
  const heading = $('title');
  const number = active.title.match(/^(?:第\s*[零〇一二两三四五六七八九十百\d]+\s*[集章回]|(?:episode|ep)\.?\s*\d+|\d+\s*集)/i)?.[0] || '';
  heading.textContent = number;
  element('span',active.title.slice(number.length),heading);
  $('project').textContent = active.project;
  $('outline').textContent = active.outline;
  const intentKey = id=>'scriptcat.intent.'+state.user+'.'+id;
  function intentFor(ep) {
    try {return localStorage.getItem(intentKey(ep.id)) ?? ep.intent ?? '';} catch {return ep.intent || '';}
  }
  if ($('intentInput').dataset.episode!==String(active.id)) {
    $('intentInput').dataset.episode=String(active.id);
    $('intentInput').value=intentFor(active);
  }
  $('intentInput').oninput=()=>{try{localStorage.setItem(intentKey(active.id),$('intentInput').value);}catch{}};
  const intentPayload=ids=>Object.fromEntries(rows.filter(ep=>ids.includes(ep.id)).map(ep=>[ep.id,ep.id===active.id?$('intentInput').value:intentFor(ep)]));
  $('intentUsed').hidden=active.drafts.some(d=>d.state!=='待生成');
  $('newRound').hidden=!active.drafts.every(d=>d.state==='完成');
  $('newRound').onclick=async()=>{
    if(!confirm('保存本轮候选稿和责编意见，花费 2 冻干生成两份新稿？'))return;
    $('newRound').disabled=true;
    try {await request('generate',{episodes:[active.id],group:active.group,intents:intentPayload([active.id]),replaceDraft:active.drafts[0].id});await refresh();}
    catch(e){alert(e.message);}finally{$('newRound').disabled=false;}
  };
  renderEditor(active);
  renderAdvice(active);
  const waiting = rows.filter(ep=>ep.group===active.group && ep.drafts.some(d=>d.state==='待生成'));
  $('generationBar').hidden = !waiting.length || !$('editor').hidden;
  $('generateOne').disabled = !waiting.some(ep=>ep.id===active.id);
  $('generateOne').onclick = async () => {
    $('generateOne').disabled=true;
    try {await request('generate',{episodes:[active.id],group:active.group,intents:intentPayload([active.id])});await refresh();}
    catch(error){alert(error.message);$('generateOne').disabled=false;}
  };
  $('chooseEpisodes').onclick = () => {
    $('batchList').replaceChildren();
    for (const ep of waiting) {
      const label=element('label','',$('batchList'));
      const input=element('input','',label);
      input.type='checkbox';input.value=ep.id;input.checked=ep.id===active.id;
      label.append(ep.title);
    }
    const boxes=[...$('batchList').querySelectorAll('input')];
    const all=$('batchAll');
    const updateCost=()=>{
      const count=boxes.filter(box=>box.checked).length;
      all.checked=count>0 && count===boxes.length;
      all.indeterminate=count>0 && count<boxes.length;
      $('batchCount').textContent='已选 '+count+' / '+boxes.length+' 集';
      $('batchStatus').textContent=count>60?'每次最多生成 60 集，请分批选择。':'';
      $('batchSubmit').disabled=count===0 || count>60;
      $('batchSubmit').textContent='生成所选双稿 · '+(count*2)+' 冻干';
    };
    all.onchange=()=>{
      for(const box of boxes)box.checked=all.checked;
      updateCost();
    };
    $('batchList').onchange=updateCost;
    updateCost();
    $('batchStatus').textContent='';
    $('batch').showModal();
    $('batchSubmit').onclick=async()=>{
      const ids=[...$('batchList').querySelectorAll(':checked')].map(el=>Number(el.value));
      if (!ids.length) {$('batchStatus').textContent='请至少选择一集';return;}
      $('batchSubmit').disabled=true;
      try {await request('generate',{episodes:ids,group:active.group,intents:intentPayload(ids)});$('batch').close();await refresh();}
      catch(error){$('batchStatus').textContent=error.message;}
      finally {$('batchSubmit').disabled=false;}
    };
  };
  const pending = rows.some(ep => ep.editorState==='审读中' || ep.drafts.some(d => d.state === '生成中' || d.scoreState === '评分中'));
  if (pending) poll = setTimeout(refresh,2000);
  function updateProgress(card,draft){
    const track=card?.querySelector('.draft-track');
    if(!track)return;
    const percent=draft.progress ?? 0;
    track.setAttribute('aria-valuenow',percent);
    track.style.setProperty('--draft-progress',percent+'%');
    card.querySelector('.draft-percent').textContent=percent+'%';
  }
  const nextKey = JSON.stringify([active.id,active.applied,active.work?.version,active.drafts],(key,value)=>key==='progress'?undefined:value);
  if(nextKey===candidateKey){
    for(const draft of active.drafts)updateProgress($('drafts').querySelector('[data-method="'+draft.method+'"]'),draft);
  }
  if (nextKey === candidateKey) return;
  candidateKey = nextKey;
  const sides = [];
  $('drafts').replaceChildren();
  for (const d of active.drafts) {
    const card = element('div','',$('drafts'));
    card.className = 'draft';
    card.dataset.method=d.method;
    const label = d.method === 'open' ? '备选一' : '备选二';
    const header = element('div','',card);
    header.className = 'candidate-heading';
    element('h2',label,header);
    const historyButton = element('button','',header);
    historyButton.append($('openHistory').querySelector('svg').cloneNode(true));
    historyButton.title = label+'生成历史';
    historyButton.setAttribute('aria-label',historyButton.title);
    historyButton.setAttribute('aria-haspopup','dialog');
    historyButton.onclick = () => showCandidateHistory(active,d.method,label);
    if (!d.body && d.state==='生成中') {
      const progress=$('runningCat').content.cloneNode(true);
      progress.querySelector('[role="progressbar"]').setAttribute('aria-label',label+'生成中');
      card.append(progress);
      updateProgress(card,d);
    } else if (!d.body && d.state==='待生成') {
      element('p','点击上方「生成本集双稿」，即可生成本集的两份备选稿。',card).className='draft-prompt';
    } else if (!d.body) {
      element('pre',d.state,card);
    } else {
      element('small','已生成 · 100%',header);
      const text=element('pre','',card);
      text.className = 'candidate-body';
      text.tabIndex = 0;
      text.setAttribute('aria-label',d.method === 'open' ? '备选一正文' : '备选二正文');
      sides.push(renderParagraphs(text,d.body));
    }
    if (!d.body && !['待生成','生成中'].includes(d.state)) {
      const retry = element('button','重新生成 · 1 冻干',card);
      retry.onclick = async () => {retry.disabled=true; try {await request('retry',{id:d.id});await refresh();} catch(e){retry.textContent=e.message;retry.disabled=false;}};
    }
    const chosen = active.applied === d.id;
    card.classList.toggle('chosen',chosen);
    const apply = element('button',chosen ? '已应用' : '应用',card);
    apply.className = 'apply';
    apply.disabled = chosen || !d.body || d.state !== '完成';
    apply.onclick = async () => {
      if (active.work && !confirm('将当前工作稿存入历史，并用这份备选稿开始新版本？')) return;
      apply.disabled = true;
      try { await request('apply',{id:d.id,version:active.work?.version || 0}); editing=null; comparison=false; await refresh(); }
      catch(e){element('p',e.message,card);apply.disabled=false;}
    };
  }
  linkedParagraphs = sides.flatMap((side,i)=>{
    const peers = pairParagraphs(side,sides[1-i] || []);
    return side.map((p,j)=>[p.node,peers[j]]);
  });
}
$('logout').onclick = async () => {if (!await flushEditor()) return; await request('logout',{});location.reload();};
$('start').onclick = $('new').onclick = async () => {if (!await flushEditor()) return;$('message').textContent='';$('progress').hidden=true;$('dialog').showModal();};
$('close').onclick = () => $('dialog').close();
$('upload').onclick = () => $('file').click();
$('file').onchange = () => {
  const file = $('file').files[0];
  if (!file) return;
  $('file').value='';
  if (!file.size || file.size > 300000 || !/\.(md|markdown|txt)$/i.test(file.name)) {
    $('message').textContent='请选择 300 KB 以内的非空 TXT 或 Markdown 文件';return;
  }
  const xhr = new XMLHttpRequest();
  const progress = $('progress');
  progress.hidden=false;progress.value=0;
  $('upload').disabled=$('close').disabled=true;
  $('dialog').oncancel=e=>e.preventDefault();
  $('message').textContent='上传中 0%';
  xhr.open('POST','/api/preview');
  xhr.setRequestHeader('X-Title',encodeURIComponent(file.name.replace(/\.[^.]+$/,'')));
  xhr.upload.onprogress=e=>{if(e.lengthComputable){progress.value=Math.round(e.loaded/e.total*100);$('message').textContent='上传中 '+progress.value+'%';}};
  xhr.onload=async()=>{
    try {
      const result=JSON.parse(xhr.responseText);
      if(xhr.status!==200) throw Error(result.error);
      pendingFile=file;
      $('recognized').textContent=result.mode+'，共 '+result.titles.length+' 集';
      $('titles').replaceChildren();
      result.titles.forEach(title=>element('li',title,$('titles')));
      $('scriptName').value=file.name.replace(/\.[^.]+$/,'').slice(0,100);
      $('nameError').textContent='';
      $('dialog').close();$('naming').showModal();$('scriptName').select();
    } catch(e){$('message').textContent=e.message;}
  };
  xhr.onerror=()=>{$('message').textContent='上传中断，请重试';};
  xhr.onloadend=()=>{$('upload').disabled=$('close').disabled=false;$('dialog').oncancel=null;};
  xhr.send(file);
};
let editing = null, comparison = false, saveTimer, saving;
$('batchCancel').onclick=()=>$('batch').close();

const metricNames = ['不可拍摄动作行（行）','刺激表达（次）','冲突密度（次／千词）','硬切结尾','开场冲突','关键道具使用'];
let adviceOpen = window.innerWidth >= 1150;
function positionAdvice(available) {
  $('advice').hidden = !available || !adviceOpen;
  $('adviceTab').hidden = !available || adviceOpen;
  if (!$('adviceTab').hidden) placeAdviceTab();
  $('adviceTab').setAttribute('aria-expanded',String(available && adviceOpen));
  $('work').classList.toggle('with-advice',available && adviceOpen);
}
const adviceTab = $('adviceTab');
const tabPositionKey = 'scriptcat.adviceTab.position';
let tabPosition = 0.32;
try {
  const stored = localStorage.getItem(tabPositionKey);
  if (stored !== null && Number.isFinite(Number(stored))) tabPosition = Math.max(0,Math.min(1,Number(stored)));
} catch {}
let tabDrag = null;
let suppressTabClick = false;
function placeAdviceTab() {
  const travel = Math.max(0,innerHeight-adviceTab.offsetHeight);
  adviceTab.style.top = Math.round(tabPosition*travel)+'px';
}
function rememberTabPosition() {
  try {localStorage.setItem(tabPositionKey,String(tabPosition));} catch {}
}
adviceTab.title = '点击展开，沿右侧上下拖动';
adviceTab.onpointerdown = event => {
  if (event.button!==0 || !event.isPrimary) return;
  tabDrag = {id:event.pointerId,start:event.clientY,offset:event.clientY-adviceTab.getBoundingClientRect().top,moved:false};
  suppressTabClick=false;
  event.preventDefault();
  adviceTab.focus({preventScroll:true});
};
window.addEventListener('pointermove',event => {
  if (event.pointerId!==tabDrag?.id) return;
  if (!tabDrag.moved && Math.abs(event.clientY-tabDrag.start)<4) return;
  tabDrag.moved=true;
  tabPosition=Math.max(0,Math.min(1,(event.clientY-tabDrag.offset)/Math.max(1,innerHeight-adviceTab.offsetHeight)));
  placeAdviceTab();
});
function finishTabDrag(event) {
  if (event.pointerId!==tabDrag?.id) return;
  if (tabDrag?.moved) {suppressTabClick=true;rememberTabPosition();}
  tabDrag=null;
}
window.addEventListener('pointerup',finishTabDrag);
window.addEventListener('pointercancel',finishTabDrag);
adviceTab.onkeydown = event => {
  if (!['ArrowUp','ArrowDown','Home','End'].includes(event.key)) return;
  event.preventDefault();
  const step=20/Math.max(1,innerHeight-adviceTab.offsetHeight);
  if (event.key==='Home') tabPosition=0;
  else if (event.key==='End') tabPosition=1;
  else tabPosition=Math.max(0,Math.min(1,tabPosition+(event.key==='ArrowUp'?-step:step)));
  placeAdviceTab();rememberTabPosition();
};
window.addEventListener('resize',()=>{if(!adviceTab.hidden)placeAdviceTab();});
adviceTab.onclick=event=>{if(event.detail && (suppressTabClick || tabDrag?.moved)) return;adviceOpen=true;positionAdvice(true);$('closeAdvice').focus();};
$('closeAdvice').onclick=()=>{adviceOpen=false;positionAdvice(true);$('adviceTab').focus();};

function drawRadar(pair) {
  const svg=$('radar');
  svg.replaceChildren();
  function shape(tag,attributes) {
    const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
    for (const [key,value] of Object.entries(attributes)) node.setAttribute(key,value);
    svg.append(node);
    return node;
  }
  function point(i,r) {
    const angle=i*Math.PI/3-Math.PI/2;
    return [155+85*r*Math.cos(angle),118+85*r*Math.sin(angle)];
  }
  const labels=['动作可拍性','刺激表达','冲突密度','硬切结尾','开场冲突','关键道具'];
  for (const r of [.25,.5,.75,1]) shape('polygon',{points:labels.map((_,i)=>point(i,r).join(',')).join(' '),class:'web-ring'});
  labels.forEach((name,i)=>{
    const [x,y]=point(i,1);
    shape('line',{x1:155,y1:118,x2:x,y2:y,class:'web-ring'});
    const [lx,ly]=point(i,1.13);
    shape('text',{x:lx,y:ly+4,'text-anchor':i===0||i===3?'middle':i<3?'start':'end'}).textContent=name;
  });
  pair.forEach((draft,j)=>{
    const points=draft.score.map(([value],i)=>{
      if(value===null)return null;
      const max=Math.max(0,...pair.map(d=>d.score[i][0]??0));
      const radius=i===0?1/(1+value):i>=3?value:max?value/max:0;
      return point(i,radius);
    });
    const color=j?'var(--series-two)':'var(--series-one)';
    let path='';
    points.forEach((p,i)=>{
      const next=points[(i+1)%points.length];
      if(p && next)path+='M'+p.join(' ')+'L'+next.join(' ');
    });
    shape('path',{d:path,fill:'none',stroke:color,'stroke-width':j?2:3.5,'stroke-dasharray':j?'5 3':'none'});
    for(const p of points)if(p)shape('circle',{cx:p[0],cy:p[1],r:j?2:3.8,fill:color});
  });
}
function renderAdvice(ep) {
  const pair = ['open','trained'].map(method=>ep.drafts.find(d=>d.method===method));
  const ready = pair.every(d=>d?.state==='完成');
  const available=ready && $('editor').hidden;
  positionAdvice(available);
  if (!available) return;
  const done = pair.every(d=>d.score);
  $('radarBox').hidden=!done;
  $('scoreDetails').hidden=!pair.some(d=>d.score);
  if(done)drawRadar(pair);
  const busy = pair.some(d=>d.scoreState==='评分中');
  $('assess').hidden = Boolean(done && ep.review);
  $('assess').disabled = busy || ep.editorState==='审读中';
  $('assess').textContent = done ? (ep.editorState==='审读中'?'责编审读中…':ep.editorState?'重试责编审读':'生成责编意见') : busy ? '评分中…' : pair.some(d=>d.scoreState) ? '重试未完成的评分' : '评估两份候选稿';
  $('assess').onclick = async()=>{
    $('assess').disabled=true;
    try {await request('assess',{ep:ep.id});await refresh();}
    catch(error){$('assessmentNote').textContent=error.message;$('assess').disabled=false;}
  };
  const container=$('scoreTable');
  container.replaceChildren();
  if (!done) {
    const status=pair.map((d,i)=>'备选'+(i===0?'一':'二')+'：'+(d.scoreState || '待评估')).join('；');
    $('assessmentNote').textContent=pair.some(d=>d.scoreState) ? status : '点击后将评估双稿，再结合本集大纲生成责编意见。';
    const completed=pair.find(d=>d.score);
    if (completed) {
      const table=element('table','',container);
      for (const [i,name] of metricNames.entries()) {
        const row=element('tr','',table);
        element('th',name,row);
        element('td',String(completed.score[i][0] ?? '不适用'),row);
      }
    }
    return;
  }
  const table=element('table','',container);
  const header=element('tr','',table);
  for (const name of ['评价指标','备选一','备选二']) element('th',name,header);
  metricNames.forEach((name,i)=>{
    const row=element('tr','',table);
    element('th',name,row);
    const [a,b]=pair.map(d=>d.score[i][0]);
    const winner=a===null || b===null || a===b ? -1 : ((i===0 ? a<b : a>b) ? 0 : 1);
    pair.forEach((d,j)=>{
      const [value,quotes]=d.score[i];
      const cell=element('td','',row);
      const label=value===null?'不适用':i>=3?(value?'1 · 是':'0 · 否'):String(value);
      if (quotes.length) {
        const detail=element('details','',cell);
        element('summary',label,detail);element('pre',quotes.join('\n'),detail);
      } else element('span',label,cell);
      if (winner===j) cell.className='metric-win';
    });
  });
  const note=$('assessmentNote');
  note.replaceChildren();
  if (!ep.review) {
    note.textContent=ep.editorState || '两稿评分已保存。生成责编意见后，可查看底稿推荐和两稿的具体取舍。';
    return;
  }
  const {pick,quotes,comments}=ep.review;
  const names=['备选一','备选二'];
  element('strong','这集我选'+names[pick-1]+'做底稿。',note);
  for (const i of [pick-1,2-pick]) {
    const paragraph=element('p','',note);
    const jump=element('button',names[i]+'：“'+quotes[i]+'”',paragraph);
    jump.className='quote-link';
    jump.title='定位到候选稿原文';
    jump.onclick=()=>{
      const pane=$('drafts').querySelector('[data-method="'+pair[i].method+'"] .candidate-body');
      const nodes=[...pane.querySelectorAll('.script-paragraph')];
      const target=nodes.find(n=>n.textContent.trim()===quotes[i].trim()) || nodes.find(n=>n.textContent.includes(quotes[i]));
      if(!target)return;
      if(innerWidth<1150){adviceOpen=false;positionAdvice(true);}
      target.scrollIntoView({block:'center',inline:'nearest'});
      pane.focus({preventScroll:true});
      highlightParagraphs([target]);
    };
    paragraph.append(' '+comments[i]);
  }

}
function showCandidateHistory(ep,method,label) {
  $('candidateHistoryTitle').textContent=label+'生成历史';
  const list=$('candidateVersions');
  list.replaceChildren();
  const rounds=ep.rounds || [];
  const side=method==='open'?0:1;
  if (!rounds.length) element('p','暂无历史版本。重新生成后，上一次的稿件会保存在这里。',list);
  rounds.forEach((round,i)=>{
    const version=element('details','',list);
    version.open=i===0;
    element('summary','第 '+(rounds.length-i)+' 轮',version);
    if (round.intent) element('p','创作意图：'+round.intent,version);
    element('pre',round.bodies[side],version);
    if (round.review) {
      element('strong',round.review.pick===side+1?'责编推荐本稿':'责编推荐另一稿',version);
      element('p','“'+round.review.quotes[side]+'” '+round.review.comments[side],version);
    }
  });
  $('candidateHistory').showModal();
}
$('closeCandidateHistory').onclick=()=>$('candidateHistory').close();
$('openHistory').onclick = () => $('historyDialog').showModal();
$('closeHistory').onclick = () => $('historyDialog').close();

function renderEditor(ep) {
  const visible = Boolean(ep.work && !comparison);
  $('editor').hidden = !visible;
  $('drafts').hidden = visible;
  $('readingTools').hidden = visible;
  $('resumeDraft').hidden = !ep.work || visible;
  if (!visible) return;
  $('finalCopy').hidden=!ep.final;
  if (ep.final) {
    $('finalLabel').textContent=ep.final.version===ep.work.version?'已确认定稿':'上次定稿（当前工作稿已有修改）';
    $('finalBody').textContent=ep.final.body;
  }
  $('reviewFinal').onclick=async()=>{
    if (!await flushEditor()) return;
    $('reviewFinal').disabled=true;
    try {
      await request('finalize',{ep:ep.id,version:editing.version});
      await refresh();
    } catch(error){alert(error.message);}
    finally {$('reviewFinal').disabled=false;}
  };
  if (editing?.id !== ep.id || (editing.clean && !saving && ep.work.version > editing.version)) {
    editing = {id:ep.id,version:ep.work.version,clean:true,name:ep.project+' '+ep.title};
    $('manuscript').value = ep.work.body;
    $('rewriteHint').hidden=true;
    clearRewriteUndo();
    try {
      const pos=JSON.parse(localStorage.getItem(cursorKey(ep.id)));
      if(pos && pos.version===ep.work.version){
        $('manuscript').setSelectionRange(pos.offset,pos.offset);
        $('manuscript').scrollTop=pos.scroll;
      }
    }catch{}
    $('saved').textContent = '已保存到平台';
  }
  $('archive').hidden = !ep.history.length;
  $('emptyHistory').hidden = Boolean(ep.final || ep.history.length);
  $('history').replaceChildren();
  for (const revision of ep.history) {
    const item = element('details','',$('history'));
    element('summary','历史稿 '+revision.id,item);
    element('pre',revision.body,item);
  }
}
function cursorKey(id){return 'scriptcat.cursor.'+$('account').textContent+'.'+id;}
function rememberCursor(){
  if(!editing || $('editor').hidden)return;
  const area=$('manuscript');
  try{localStorage.setItem(cursorKey(editing.id),JSON.stringify({version:editing.version,offset:area.selectionEnd,scroll:area.scrollTop}));}catch{}
}
for(const event of ['keyup','pointerup','scroll','blur'])$('manuscript').addEventListener(event,rememberCursor);
async function flushEditor() {
  clearTimeout(saveTimer);
  if (saving) return await saving && flushEditor();
  if (!editing || editing.clean) return true;
  const entry = editing, body = $('manuscript').value;
  $('saved').textContent = '保存中…';
  saving = request('save',{ep:entry.id,version:entry.version,body}).then(result=>{
    entry.version=result.version;
    rememberCursor();
    entry.clean=body === $('manuscript').value;
    $('saved').textContent=entry.clean?'已保存到平台':'待保存';
    return true;
  }).catch(error=>{$('saved').textContent=error.message;return false;});
  const success=await saving;
  saving=null;
  return success && flushEditor();
}
$('manuscript').oninput=()=>{
  clearRewriteUndo();
  editing.clean=false;
  if (!$('finalCopy').hidden) $('finalLabel').textContent='上次定稿（当前工作稿已有修改）';
  $('saved').textContent='待保存';
  clearTimeout(saveTimer);
  saveTimer=setTimeout(flushEditor,350);
};
window.addEventListener('beforeunload',event=>{
  if (editing && !editing.clean) {event.preventDefault();event.returnValue='';}
});
$('compare').onclick=async()=>{if(await flushEditor()){comparison=true;await refresh();}};
$('resumeDraft').onclick=()=>{comparison=false;refresh();};
$('saveDraft').onclick = async () => {
  const entry = editing;
  $('saveDraft').disabled = true;
  try {
    if (await flushEditor() && editing === entry && entry.clean) {
      $('saved').textContent = '已保存到平台 · 可从分集目录重新打开';
    }
  } finally {
    $('saveDraft').disabled = false;
  }
};
$('exportDraft').onclick=()=>{
  const url=URL.createObjectURL(new Blob(['# '+editing.name+'\n\n'+$('manuscript').value+'\n'],{type:'text/markdown;charset=utf-8'}));
  const link=document.createElement('a');
  link.href=url;link.download=editing.name+'.md';link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
};
if(location.protocol==='file:') location.replace('http://127.0.0.1:8765/');
else refresh().catch(e=>{$('error').textContent=e.message;});

let pendingFile;
$('toggle').onclick = () => {
  const collapsed = $('studio').classList.toggle('collapsed');
  $('toggle').title = collapsed ? '展开侧栏' : '收起侧栏';
  $('toggle').setAttribute('aria-label',$('toggle').title);
  $('toggle').setAttribute('aria-expanded',String(!collapsed));
};
$('cancel').onclick = () => $('naming').close();
$('nameForm').onsubmit = async event => {
  event.preventDefault();
  const title = $('scriptName').value.trim();
  if (!title) { $('nameError').textContent='请输入剧本名称'; return; }
  $('create').disabled=$('cancel').disabled=true;
  $('naming').oncancel=e=>e.preventDefault();
  try {
    const response = await fetch('/api/upload',{method:'POST',body:pendingFile,headers:{'X-Title':encodeURIComponent(title)}});
    const result = await response.json();
    if(!response.ok) throw Error(result.error);
    comparison=false;
    libraryOpen=false;
    selected=result.first;
    if (innerWidth>720 && $('studio').classList.contains('collapsed')) $('toggle').click();
    await refresh();
    $('naming').close();
  } catch(e){$('nameError').textContent=e.message;}
  finally {$('create').disabled=$('cancel').disabled=false;$('naming').oncancel=null;}
};

const grip = $('sidebarGrip');
const widthKey = 'mujian.sidebar.width';
let preferredWidth = 0;
try { preferredWidth = Number(localStorage.getItem(widthKey)); } catch {}
function sizeSidebar(width, remember = false) {
  const minimum = innerWidth <= 720 ? 110 : 180;
  const maximum = Math.max(minimum, Math.min(640, Math.floor(innerWidth * 0.55)));
  const actual = Math.round(Math.max(minimum, Math.min(maximum, width || (innerWidth <= 720 ? 150 : 260))));
  $('studio').style.setProperty('--sidebar-width', actual + 'px');
  grip.setAttribute('aria-valuemin',minimum);
  grip.setAttribute('aria-valuemax',maximum);
  grip.setAttribute('aria-valuenow',actual);
  if (remember) {
    preferredWidth = actual;
    try { localStorage.setItem(widthKey,actual); } catch {}
  }
}
grip.onpointerdown = event => {
  if (event.button !== 0) return;
  grip.setPointerCapture(event.pointerId);
  grip.classList.add('dragging');
};
grip.onpointermove = event => {
  if (grip.hasPointerCapture(event.pointerId)) sizeSidebar(event.clientX - $('sidebar').getBoundingClientRect().left);
};
grip.onlostpointercapture = () => {
  grip.classList.remove('dragging');
  sizeSidebar(Number(grip.getAttribute('aria-valuenow')),true);
};
grip.onkeydown = event => {
  if (!['ArrowLeft','ArrowRight'].includes(event.key)) return;
  event.preventDefault();
  const width = Number(grip.getAttribute('aria-valuenow'));
  sizeSidebar(width + (event.key === 'ArrowLeft' ? -16 : 16),true);
};
window.addEventListener('resize', () => sizeSidebar(preferredWidth));
sizeSidebar(preferredWidth);
if(innerWidth<=600 && !$('studio').classList.contains('collapsed')) $('toggle').click();

const sizeControl = $('draftSize');
const weightControl = $('draftWeight');
const swatches = [...document.querySelectorAll('input[name="draftHighlight"]')];
function applyReadingSettings() {
  const color = swatches.find(input => input.checked).value;
  $('drafts').style.setProperty('--candidate-size', sizeControl.value + 'px');
  $('drafts').style.setProperty('--candidate-highlight', color);
  $('drafts').dataset.weight = weightControl.value;
}
try {
  const weight = localStorage.getItem('scriptcat.reading.draftWeight');
  if (['400','600','700'].includes(weight)) weightControl.value = weight;
  const savedSize = localStorage.getItem('scriptcat.reading.draftSize');
  if (['14','16','18','20'].includes(savedSize)) sizeControl.value = savedSize === '20' ? '18' : savedSize;
  const savedColor = localStorage.getItem('scriptcat.reading.draftHighlight');
  const swatch = swatches.find(input => input.value === savedColor);
  if (swatch) swatch.checked = true;
} catch {}
applyReadingSettings();
$('readingTools').addEventListener('change', event => {
  const input = event.target;
  applyReadingSettings();
  try { localStorage.setItem('scriptcat.reading.' + (input.id || input.name), input.value); } catch {}
});

const adviceGrip = $('adviceResize');
const adviceSizeKey = 'scriptcat.adviceSize';
function sizeAdvice(width,height) {
  const maxWidth = Math.max(1,window.innerWidth-24);
  const maxHeight = Math.max(1,window.innerHeight-90);
  const w = Math.min(maxWidth,Math.max(260,width));
  const h = Math.min(maxHeight,Math.max(190,height));
  $('work').style.setProperty('--advice-width',w+'px');
  $('advice').style.setProperty('--advice-height',h+'px');
}
function rememberAdviceSize() {
  const {width,height} = $('advice').getBoundingClientRect();
  try {localStorage.setItem(adviceSizeKey,JSON.stringify([width,height]));} catch {}
}
function restoreAdviceSize() {
  try {
    const size = JSON.parse(localStorage.getItem(adviceSizeKey));
    if (Array.isArray(size) && size.length===2 && size.every(Number.isFinite)) sizeAdvice(...size);
  } catch {}
}
let adviceDrag;
adviceGrip.onpointerdown = event => {
  if (event.button!==0) return;
  const rect = $('advice').getBoundingClientRect();
  adviceDrag = {x:event.clientX,y:event.clientY,width:rect.width,height:rect.height};
  adviceGrip.setPointerCapture(event.pointerId);
};
adviceGrip.onpointermove = event => {
  if (adviceDrag && adviceGrip.hasPointerCapture(event.pointerId)) {
    sizeAdvice(adviceDrag.width+adviceDrag.x-event.clientX,adviceDrag.height+event.clientY-adviceDrag.y);
  }
};
adviceGrip.onlostpointercapture = () => {adviceDrag=null;rememberAdviceSize();};
adviceGrip.onkeydown = event => {
  const steps = {ArrowLeft:[16,0],ArrowRight:[-16,0],ArrowUp:[0,-16],ArrowDown:[0,16]};
  const step = steps[event.key];
  if (!step) return;
  event.preventDefault();
  const rect = $('advice').getBoundingClientRect();
  sizeAdvice(rect.width+step[0],rect.height+step[1]);
  rememberAdviceSize();
};
restoreAdviceSize();
window.addEventListener('resize',restoreAdviceSize);

async function refreshRankings(){
  const dialog=$('rankDialog');
  try{
    const data=await request('rankings');
    if(!data.rows || dialog.dataset.date===data.date)return;
    const body=document.createElement('tbody');
    data.rows.forEach((item,index)=>{
      const row=element('tr','',body);
      element('td',String(index+1).padStart(2,'0'),row);
      const cell=element('th','',row);
      cell.scope='row';
      const work=element('div','',cell);
      work.className='rank-work';
      const image=element('img','',work);
      image.src=item.cover;image.alt='';image.width=52;image.height=74;
      const copy=element('div','',work);
      copy.className='rank-copy';
      element('span',item.title,copy);
      const details=element('details','',copy);
      details.className='rank-intro';
      const summary=element('summary','剧情简介',details);
      summary.setAttribute('aria-label','《'+item.title+'》剧情简介');
      element('p',item.intro,details);
      const link=element('a','查看来源 ↗',details);
      link.href='https://duanjuradar.com/boards/dramas/'+item.id;
      link.target='_blank';link.rel='noopener noreferrer';
      element('td',item.genre,row);
      element('td',item.heat,row);
    });
    dialog.querySelector('tbody').replaceWith(body);
    dialog.querySelector('.rank-meta').textContent='红果热播前十 · 榜单日期 '+data.date+' · 每日同步';
    dialog.dataset.date=data.date;
  }catch(error){console.warn('暂时无法更新榜单',error);}
}
$('rankButton').onclick = () => {$('rankDialog').showModal();refreshRankings();};
setInterval(()=>{if($('rankDialog').open && !document.hidden)refreshRankings();},60000);
$('closeRank').onclick = () => $('rankDialog').close();

const rewriteArea=$('manuscript');
let rewriteSession=null, rewriteUndo=null;
function clearRewriteUndo(){
  rewriteUndo=null;
  $('undoRewrite').hidden=true;
}
function updateRewriteButton(){
  const selectedText=rewriteArea.value.slice(rewriteArea.selectionStart,rewriteArea.selectionEnd);
  if(selectedText.trim()) $('rewriteHint').hidden=true;
}
for(const event of ['select','keyup','pointerup','input','selectionchange']){
  rewriteArea.addEventListener(event,updateRewriteButton);
}
$('startRewrite').onclick=async()=>{
  const entry=editing, body=rewriteArea.value;
  const start=rewriteArea.selectionStart,end=rewriteArea.selectionEnd;
  if(!body.slice(start,end).trim()){
    $('rewriteHint').hidden=false;
    rewriteArea.focus();
    return;
  }
  if(!await flushEditor() || entry!==editing || body!==rewriteArea.value)return;
  rewriteSession={entry,body,start,end,version:entry.version};
  $('rewriteOriginal').textContent=body.slice(start,end);
  $('rewriteIntent').value='';
  $('rewritePreview').hidden=$('acceptRewrite').hidden=true;
  $('generateRewrite').disabled=false;
  $('rewriteIntent').disabled=false;
  $('rewriteStatus').textContent='';
  $('rewriteDialog').showModal();
  $('rewriteIntent').focus();
};
$('cancelRewrite').onclick=()=>$('rewriteDialog').close();
$('rewriteDialog').onclose=()=>{rewriteSession=null;};
$('generateRewrite').onclick=async()=>{
  const session=rewriteSession, intent=$('rewriteIntent').value.trim();
  if(!intent){$('rewriteStatus').textContent='请填写修改要求';$('rewriteIntent').focus();return;}
  $('rewriteIntent').disabled=$('generateRewrite').disabled=true;
  $('rewritePreview').hidden=$('acceptRewrite').hidden=true;
  $('rewriteStatus').textContent='正在改写…';
  try{
    // The API indexes Unicode code points. Textarea selections use UTF-16 offsets.
    const offset=i=>Array.from(session.body.slice(0,i)).length;
    const result=await request('rewrite',{ep:session.entry.id,version:session.version,start:offset(session.start),end:offset(session.end),intent});
    if(session!==rewriteSession)return;
    session.result=result.replacement;
    $('rewriteResult').textContent=session.result;
    $('rewritePreview').hidden=$('acceptRewrite').hidden=false;
    $('rewriteStatus').textContent='';
  }catch(error){if(session===rewriteSession)$('rewriteStatus').textContent=error.message;}
  finally{if(session===rewriteSession)$('rewriteIntent').disabled=$('generateRewrite').disabled=false;}
};
$('rewriteIntent').oninput=()=>{$('acceptRewrite').hidden=$('rewritePreview').hidden=true;};
$('acceptRewrite').onclick=async()=>{
  const s=rewriteSession;
  if(!s || editing!==s.entry || editing.version!==s.version || rewriteArea.value!==s.body){
    $('rewriteStatus').textContent='工作稿已更新，请重新选段';return;
  }
  rewriteArea.setRangeText(s.result,s.start,s.end,'select');
  rewriteArea.dispatchEvent(new Event('input'));
  rewriteUndo={entry:editing,start:s.start,end:s.start+s.result.length,original:s.body.slice(s.start,s.end)};
  $('undoRewrite').hidden=false;
  $('rewriteDialog').close();
  rewriteArea.focus();
  await flushEditor();
};
$('undoRewrite').onclick=async()=>{
  const undo=rewriteUndo;
  if(!undo || undo.entry!==editing)return;
  rewriteArea.setRangeText(undo.original,undo.start,undo.end,'select');
  rewriteArea.dispatchEvent(new Event('input'));
  rewriteArea.focus();
  await flushEditor();
};

$('walletRefresh').onclick=async()=>{
  try{await refresh();$('walletStatus').textContent='余额已刷新';}
  catch(error){$('walletStatus').textContent=error.message;}
};
$('openAccount').onclick=()=>{
  $('nickname').value=$('openAccount').dataset.nickname || $('accountLabel').textContent;
  $('profileStatus').textContent=$('passwordStatus').textContent='';
  $('accountDialog').showModal();
};
$('closeAccount').onclick=()=>$('accountDialog').close();
$('accountDialog').onclose=()=>$('passwordForm').reset();
$('profileForm').onsubmit=async event=>{
  event.preventDefault();
  try{
    await request('profile',{nickname:$('nickname').value});
    await refresh();
    $('profileStatus').textContent='昵称已保存';
  }catch(error){$('profileStatus').textContent=error.message;}
};
$('passwordForm').onsubmit=async event=>{
  event.preventDefault();
  if(!await flushEditor())return;
  try{
    await request('password',{current:$('oldPassword').value,password:$('newPassword').value});
    location.reload();
  }catch(error){$('passwordStatus').textContent=error.message;}
};
function renderTickets(tickets){
  const list=$('myTickets');
  list.replaceChildren();
  if(!tickets.length)element('p','暂无工单',list);
  for(const [id,message,answer] of tickets){
    const item=element('details','',list);
    element('summary','工单 #'+id+' · '+(answer?'已回复':'待回复'),item);
    element('p',message,item);
    if(answer)element('p','客服回复：'+answer,item);
  }
}
$('openSupport').onclick=async()=>{
  $('myTickets').replaceChildren();
  $('supportStatus').textContent='';
  $('supportDialog').showModal();
  try{renderTickets((await request('support-list',{})).tickets);}
  catch(error){$('supportStatus').textContent=error.message;}
};
$('closeSupport').onclick=()=>$('supportDialog').close();
$('supportForm').onsubmit=async event=>{
  event.preventDefault();
  const submit=$('supportForm').querySelector('button');
  submit.disabled=true;
  try{
    renderTickets((await request('support',{message:$('supportMessage').value})).tickets);
    $('supportForm').reset();
    $('supportStatus').textContent='工单已提交，回复会显示在这里。';
  }catch(error){$('supportStatus').textContent=error.message;}
  finally{submit.disabled=false;}
};

$('openSettings').onclick=()=>{
  applyAppearance(document.documentElement.dataset.appearance);
  $('settingsDialog').showModal();
};
$('closeSettings').onclick=()=>$('settingsDialog').close();
$('appearanceModes').onchange=event=>{
  const mode=event.target.value;
  applyAppearance(mode);
  try{localStorage.setItem(appearanceKey,mode);}catch{}
};

let guideAccount='', guideState=null, guideFrame=0, guideTarget=null;
const guideMessages=[
  '从你的大纲开始。点击「开始创作」或「新建创作」，上传大纲，再核对分集和剧名。',
  '先试写一集。点击下方「生成本集双稿」，两份备选稿共消耗 2 冻干。',
  '比较同一场戏。点击正文段落可以同步对照。需要建议时打开「选稿建议」，选好后点击稿件下方的「应用」。',
  '现在可以编辑这份工作稿了。看到「已保存到平台」后，下次就能从「我的剧本库」继续写。'
];
function saveGuide(state){
  guideState=state;
  try{localStorage.setItem('scriptcat.guide.v1.'+guideAccount,JSON.stringify(state));}catch{}
}
function hideGuide(){
  $('guideTip').hidden=true;
  guideTarget?.classList.remove('guide-focus');
  guideTarget=null;
}
function scheduleGuide(user,rows,active){
  if(guideAccount!==user){
    guideAccount=user;
    try{guideState=JSON.parse(localStorage.getItem('scriptcat.guide.v1.'+user));}catch{guideState=null;}
    if(!guideState)saveGuide({step:rows.length?4:0,existing:[]});
  }
  cancelAnimationFrame(guideFrame);
  guideFrame=requestAnimationFrame(()=>{
    const step=guideState.step;
    if(step===4 || libraryOpen){hideGuide();return;}
    const inEpisode=active && !guideState.existing.includes(active.id);
    let next=step;
    if(inEpisode){
      if(active.work && !$('editor').hidden)next=3;
      else if(active.drafts.every(d=>d.state==='完成'))next=Math.max(2,step);
      else next=Math.max(1,step);
    }
    if(next!==step)saveGuide({...guideState,step:next});
    let target;
    if(next===0)target=rows.length ? ($('studio').classList.contains('collapsed')?$('toggle'):$('new')) : $('start');
    else if(inEpisode && next===1 && !$('generateOne').disabled)target=$('generateOne');
    else if(inEpisode && next===2 && active.drafts.every(d=>d.state==='完成'))target=$('drafts');
    else if(inEpisode && next===3 && active.work)target=$('manuscript');
    if(!target || !target.getClientRects().length){hideGuide();return;}
    const anchor=next===0?(rows.length?$('studio').querySelector('main>header'):$('start')):next===1?$('readingTools'):target;
    if(guideTarget!==target){hideGuide();guideTarget=target;target.classList.add('guide-focus');}
    if(next===0 && rows.length)anchor.after($('guideTip'));
    else anchor.before($('guideTip'));
    $('guideStep').textContent='新手引导 '+(next+1)+' / 4';
    $('guideText').textContent=guideMessages[next];
    $('dismissGuide').textContent=next===3?'完成引导':'跳过引导';
    $('guideTip').hidden=false;
  });
}
$('dismissGuide').onclick=()=>{saveGuide({step:4,existing:[]});hideGuide();};
const reader=$('guideReader');
const chapters=[...reader.querySelectorAll('section')];
const contentsToggle=$('guideContentsToggle');
const chapterLinks=chapters.map((chapter,index)=>{
  const heading=chapter.querySelector('h3');
  heading.id='guide-chapter-'+(index+1);
  heading.tabIndex=-1;
  const link=element('a',heading.textContent,$('guideContents'));
  const number=document.createElement('span');
  number.className='guide-index-number';
  number.textContent=String(index+1).padStart(2,'0');
  number.setAttribute('aria-hidden','true');
  link.prepend(number);
  link.href='#'+heading.id;
  link.onclick=event=>{
    event.preventDefault();
    contentsToggle.setAttribute('aria-expanded','false');
    reader.scrollTop+=chapter.getBoundingClientRect().top-reader.getBoundingClientRect().top-12;
    heading.focus({preventScroll:true});
    markGuideChapter();
  };
  return link;
});
function markGuideChapter(){
  const threshold=reader.getBoundingClientRect().top+16;
  let current=0;
  chapters.forEach((chapter,i)=>{if(chapter.getBoundingClientRect().top<=threshold)current=i;});
  chapterLinks.forEach((link,i)=>{
    if(i===current)link.setAttribute('aria-current','location');
    else link.removeAttribute('aria-current');
  });
}
reader.addEventListener('scroll',markGuideChapter,{passive:true});
contentsToggle.onclick=()=>contentsToggle.setAttribute('aria-expanded',String(contentsToggle.getAttribute('aria-expanded')!=='true'));
$('openGuide').onclick=()=>{
  contentsToggle.setAttribute('aria-expanded','false');
  $('guideDialog').showModal();
  reader.scrollTop=0;
  markGuideChapter();
};
$('closeGuide').onclick=()=>$('guideDialog').close();
$('replayGuide').onclick=async()=>{
  if(!await flushEditor())return;
  const state=await request('state');
  saveGuide({step:0,existing:state.episodes.map(ep=>ep.id)});
  libraryOpen=false;
  if(state.episodes.length && $('studio').classList.contains('collapsed'))$('toggle').click();
  $('guideDialog').close();
  await refresh();
};

// A fixed descendant stays in its modal's native top layer and focus scope.
function positionDismiss(dialog){
  if(!dialog.open)return;
  const bounds=dialog.getBoundingClientRect();
  dialog.style.setProperty('--dismiss-left',(bounds.right-4)+'px');
  dialog.style.setProperty('--dismiss-top',(bounds.top-36)+'px');
}
const modalSizes=new ResizeObserver(entries=>{
  for(const entry of entries)positionDismiss(entry.target);
});
const modalVisibility=new MutationObserver(records=>{
  for(const record of records)positionDismiss(record.target);
});
for(const dialog of document.querySelectorAll('dialog')){
  modalSizes.observe(dialog);
  modalVisibility.observe(dialog,{attributes:true,attributeFilter:['open']});
}
window.addEventListener('resize',()=>{
  for(const dialog of document.querySelectorAll('dialog[open]'))positionDismiss(dialog);
});


// Storyboards are keyed by the saved text, including edits to the working copy.
{
  const dialog = $('boardDialog'), source = $('boardSource'), run = $('boardRun');
  const status = $('boardStatus'), output = $('boardOutput');
  let choices = [], revision = 0, timer;
  async function showBoard(generate = false) {
    const current = ++revision;
    clearTimeout(timer);
    run.disabled = true;
    source.disabled = generate;
    output.textContent = '';
    status.textContent = generate ? '正在拆解镜头，完成后将自动保存…' : '正在读取分镜…';
    try {
      const result = await request('storyboard', {...choices[source.selectedIndex], generate});
      if (current !== revision) return;
      source.disabled = false;
      if (result.rows.length) {
        const table = document.createElement('table');
        table.setAttribute('aria-label','标准分镜脚本');
        const head = table.createTHead().insertRow();
        for (const label of result.headers) element('th',label,head);
        const body = table.createTBody();
        for (const values of result.rows) {
          const row = body.insertRow();
          for (const value of values) row.insertCell().textContent = value;
        }
        output.replaceChildren(table);
        const seconds = result.rows.reduce((total,row)=>total+parseFloat(row[5]),0);
        status.textContent = '已保存 · '+result.rows.length+' 镜 · '+Number(seconds.toFixed(2))+' 秒';
        run.textContent = '下载 Excel';
      } else if (result.pending) {
        status.textContent = '有分镜正在生成，稍后自动刷新…';
        timer = setTimeout(() => showBoard(), 4000);
        return;
      } else {
        status.textContent = '将根据所选剧本生成镜号、时长、机位、运镜、画面和台词。';
      }
      run.disabled = false;
    } catch (error) {
      if (current !== revision) return;
      status.textContent = error.message;
      source.disabled = run.disabled = false;
    }
  }
  dialog.onclose = () => {revision++; clearTimeout(timer);};
  $('boardClose').onclick = () => dialog.close();
  $('boardButton').onclick = async () => {
    if (!await flushEditor()) return;
    const current = ++revision;
    dialog.showModal();
    output.textContent = '';
    source.replaceChildren();
    choices = [];
    run.hidden = source.hidden = true;
    status.textContent = '正在读取剧本…';
    try {
      const {episodes} = await request('state');
      if (current !== revision) return;
      episodes.sort((a,b) => Number(b.id===selected)-Number(a.id===selected));
      for (const ep of episodes) {
        if (!ep.final?.body.trim()) continue;
        choices.push({ep:ep.id, body:ep.final.body});
        const label = ep.work && ep.work.version!==ep.final.version ? '上次定稿' : '已定稿';
        source.add(new Option([ep.project,ep.title,label].filter(Boolean).join(' · ')));
      }
      if (!choices.length) {
        status.textContent = '暂无已确认的剧本。请先在工作台点击「保存定稿」。';
        return;
      }
      run.hidden = source.hidden = false;
      source.onchange();
    } catch (error) {if (current===revision) status.textContent = error.message;}
  };
  source.onchange = () => {run.textContent = '生成分镜'; showBoard();};
  run.onclick = async () => {
    if (!output.textContent) return showBoard(true);
    const current = revision;
    run.disabled = true;
    try {
      const response = await fetch('/api/storyboard.xlsx', {
        method:'POST',body:JSON.stringify(choices[source.selectedIndex])
      });
      if (!response.ok) throw Error((await response.json()).error);
      const file = await response.blob();
      if (revision !== current) return;
      const a = document.createElement('a');
      a.href = URL.createObjectURL(file);
      a.download = source.selectedOptions[0].text + ' · 分镜.xlsx';
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 10000);
    } catch (error) {
      if (current===revision) status.textContent=error.message;
    } finally {
      if (current===revision) run.disabled=false;
    }
  };
}
