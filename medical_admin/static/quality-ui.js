// Small, text-only DOM helpers shared by the ledger and the dispatch editor.
export const modes={monthly:'月度检查',special:'临时专项',direct:'医务科直抽'};
export const titles={running:'运行病历',archive:'归档常规',blood:'输血病历',implant:'植入性高值耗材',surgery:'三级及以上手术',critical:'住院危急值',vte:'VTE 病历'};
export const full=new Set(['blood','implant','surgery']);
export const version=({id,revision})=>({id,revision});
export function el(tag,cls,...nodes){
 const e=document.createElement(tag);
 if(cls)e.className=cls;
 e.append(...nodes.flat().filter(n=>n!=null&&n!==false));
 return e;
}
export const block=(cls,...nodes)=>el('div',cls,...nodes);
export const stack=(...nodes)=>block('mq-stack',...nodes);
export const line=(...nodes)=>block('mq-line',...nodes.map(n=>typeof n==='string'?el('span','',n):n));
export const split=(...nodes)=>block('mq-split',...nodes);
export const panel=(...nodes)=>el('section','panel mq-panel',...nodes);
export const note=msg=>el('p','mq-note',msg);
export const strong=msg=>el('strong','',msg);
export const head=(heading,...tools)=>split(el('h2','',heading),line(...tools));
export const warning=msg=>el('p','mq-warning',msg);
export function button(text,fn,cls=''){
 const b=el('button',cls,text);
 b.type='button';
 b.onclick=async()=>{
  if(b.dataset.working)return;
  b.dataset.working='1';
  try{await fn(b)}catch(e){if(e.name!=='AbortError')toast(e.message)}
  finally{delete b.dataset.working}
 };
 return b;
}
export function field(name,control){
 control.setAttribute('aria-label',name);
 return el('label','mq-field',el('span','',name),control);
}
export function input(type,value='',placeholder=''){
 const i=el(type==='textarea'?'textarea':'input');
 if(type!=='textarea')i.type=type;
 i.value=value;i.placeholder=placeholder;
 return i;
}
export function select(items,value,label){
 const s=el('select');
 for(const [key,caption] of Object.entries(items))s.add(new Option(caption,key));
 if(value!=null)s.value=String(value);
 if(label)s.setAttribute('aria-label',label);
 return s;
}
export function table(labels,rows){
 const header=el('tr','',labels.map(a=>el('th','',a)));
 const body=rows.map(r=>el('tr','',r.map(v=>el('td','',v))));
 const wrap=block('table-wrap',el('table','mq-table',el('thead','',header),el('tbody','',body)));
 wrap.tabIndex=0;
 return wrap;
}
// Risk groups belong to a single checklist. Keep hidden controls in memory while
// switching groups, but only send rows for the selected stages.
export function mountVTE(container,form,answers,readonly){
 const status=note('');
 status.setAttribute('aria-live','polite');
 const root=block('qcf-root mq-vte');
 const notice=warning('风险阶段已调整。暂存或送审时只保留当前显示的项目，切回原阶段可核对刚才的填写。');
 const groups=new Map();
 const rows=form.fields.map(f=>{
  const saved=answers[f.key]||{};
  const choice=select(f.choices,saved.status||'pending',f.label);
  choice.className='qcf-status';
  const detail=input('textarea',saved.note||'');
  detail.maxLength=500;
  detail.rows=2;
  const explanation=field(f.key==='conclusion'?'说明':f.label+'说明',detail);
  const label=block('qcf-label',el('span','',f.label),f.text&&!readonly?note(f.text):null);
  // Reasons belong to the chosen response. Changing the response must never
  // reuse another reason to pass the required-note check.
  if(!readonly&&f.key!=='conclusion'){
   const notes=new Map();
   let previous=choice.value;
   choice.addEventListener('input',()=>{
    if(choice.value===previous)return;
    notes.set(previous,detail.value);
    previous=choice.value;
    detail.value=notes.get(previous)||'';
   });
  }
  const row=block('qcf-item',block('qcf-line',label,readonly?strong(f.choices[choice.value]):choice));
  if(readonly){
   if(saved.note)row.append(note(saved.note));
  }else row.append(explanation);
  if(!groups.has(f.group)){
   const section=el('section','qcf-section',strong(f.group));
   groups.set(f.group,section);root.append(section);
  }
  groups.get(f.group).append(row);
  return {f,choice,detail,explanation,row,section:groups.get(f.group)};
 });
 const risk=rows.find(r=>r.f.key==='risk').choice;
 function update(){
  let total=0,done=0;
  notice.hidden=true;
  for(const r of rows){
   const {f,choice,detail,explanation,row,section}=r;
   const selected=choice.value;
   section.hidden=f.risks.length>0&&!f.risks.includes(risk.value);
   if(section.hidden){
    if(selected!=='pending'||detail.value.trim())notice.hidden=false;
    continue;
   }
   total++;
   row.dataset.status=selected;
   const reason=selected==='fail'||f.reasons.includes(selected);
   detail.required=reason;
   explanation.hidden=!reason&&f.key!=='conclusion'&&!detail.value;
   if(reason)explanation.firstChild.textContent=({unknown:'风险未明确的原因',na:'送检不适用的原因',fail:'不符合说明'})[selected]+'（必填）';
   detail.placeholder=reason?'必填，请写明原因或核查依据':'可补充判定依据，不填患者姓名或原始病案号';
   r.missing=selected==='pending'?choice:reason&&!detail.value.trim()?detail:null;
   if(!r.missing)done++;
  }
  status.textContent='已填 '+done+' / '+total+' 项';
 }
 root.addEventListener('input',update);
 root.addEventListener('change',update);
 update();
 container.append(panel(head('VTE 专项检查',status),notice,root));
 return (final=false)=>{
  const values={};
  for(const r of rows){
   if(r.section.hidden)continue;
   if(final&&r.missing){
    r.missing.focus();
    r.missing.scrollIntoView({block:'center'});
    throw Error(r.f.label+(r.missing===r.detail?'请填写说明或原因':'尚未核完，请选择'));
   }
   values[r.f.key]={status:r.choice.value,note:r.detail.value.trim()};
  }
  return values;
 };
}

export function download(data,name){
 const bytes=Uint8Array.from(atob(data.file),c=>c.charCodeAt(0));
 const url=URL.createObjectURL(new Blob([bytes],{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}));
 const a=el('a');
 a.href=url;a.download=name+'.xlsx';a.click();
 setTimeout(()=>URL.revokeObjectURL(url),15000);
}
export function upload(callback){
 const f=input('file');f.accept='.xlsx';
 f.onchange=async()=>{
  try{
   const file=f.files[0];
   if(!file)return;
   if(file.size>5*1024*1024)throw Error('文件超过 5 MiB，请分批上传');
   const bytes=new Uint8Array(await file.arrayBuffer());
   let raw='';
   for(let n=0;n<bytes.length;n+=16384)raw+=String.fromCharCode(...bytes.subarray(n,n+16384));
   await callback(btoa(raw),file.name);
  }catch(e){if(e.name!=='AbortError')toast(e.message)}
 };
 f.click();
}

// Keep the suggestion separate from the form. Only an explicit, checked
// confirmation changes a row. Raw input never becomes a saved answer.
function runningAssistant(rules,record){
 const phrase=input('textarea','','例如　两次医患沟通记录过于简单');
 phrase.maxLength=240;phrase.rows=2;
 const output=stack();
 const help=note('本机匹配江苏省表，最多 4 行，每行一个问题。勿填身份信息或病历原文。');
 function search(){
  const lines=phrase.value.split(/\n/).map(s=>s.trim()).filter(Boolean);
  output.replaceChildren();
  if(!lines.length||lines.length>4||lines.some(s=>s.length>100)){
   output.append(warning('请填写 1 至 4 行，每行不超过 100 字。'));return;
  }
  const grouped=new Map();
  for(const [i,text] of lines.entries()){
   const {matches,message}=window.QCForm.runningAdvice(text,rules.map(r=>r.f));
   if(!matches.length)output.append(note('第 '+(i+1)+' 行 · '+message));
   for(const match of matches){
    const key=match.field.key;
    if(!grouped.has(key))grouped.set(key,{...match,lines:[]});
    grouped.get(key).lines.push(i+1);
   }
  }
  for(const m of grouped.values()){
   const f=m.field,r=rules.find(v=>v.f===f);
   const info=stack(),preview=strong(''),check=input('checkbox');
   const reason=input('textarea',m.reason);reason.maxLength=500;
   const quantity=input('number',String(m.count));quantity.min='1';quantity.max='999';quantity.step='1';
   const used=r.status.value||r.note.value.trim();
   const apply=button('确认记录',()=>{
    if(!check.checked||!reason.value.trim()||!quantity.checkValidity()||!quantity.value)return;
    record(r,reason.value.trim(),Number(quantity.value));
    clear();
   },'primary');
   function update(){
    check.checked=false;apply.disabled=true;
    preview.textContent=f.kind==='heavy'?'重度候选 · 单独复核':
     quantity.value&&quantity.checkValidity()?'试算扣 '+f.value*Number(quantity.value)+' 分':'请核对数量';
   }
   quantity.oninput=reason.oninput=update;
   check.onchange=()=>{
    apply.disabled=!(check.checked&&reason.value.trim()&&quantity.value&&quantity.checkValidity());
   };
   update();
   const box=panel(split(strong('第 '+f.key+' 条 · '+f.label),note('来自第 '+m.lines.join('、')+' 行')),
    note(f.text),split(line(f.tag,preview),button('核对建议',()=>{
     info.replaceChildren(field('建议理由',reason));
     if(f.kind==='count')info.append(field('建议数量（'+f.unit+'）',quantity));
     if(used)info.append(warning('本条已有记录，确认会替换原结论和说明。原说明　'+(r.note.value||'无')));
     info.append(el('label','mq-check',check,used?'已复核原件，确认替换本条':'已核对原件、适用条件及数量'),line(apply,button('取消',()=>{
      reason.value=m.reason;quantity.value=m.count;update();info.replaceChildren();
     })));
     reason.focus();
    })),note('建议理由 · '+m.reason),info);
   if(m.lines.length>1)box.append(warning('多行指向同一条款，请合并核实理由和数量。'));
   output.append(box);
  }
 }
 function clear(){phrase.value='';output.replaceChildren()}
 phrase.addEventListener('input',()=>output.replaceChildren());
 const page=panel(head('AI 辅助判定',note('离线条款匹配 · 人工确认后写入')),help,
  field('简述检查发现',phrase),line(button('生成建议',search,'primary'),button('清空',clear)),output);
 page.classList.add('mq-advice');
 return {page,clear,phrase};
}

const finding=s=>['fail','late','missing'].includes(s);
function unfinished(r){
 const value=r.status.value;
 return !value||value==='pending'||(finding(value)&&
  (!r.note.value.trim()||r.qty&&(!r.qty.value||!r.qty.validity.valid)));
}

// One set of controls backs the chapter list, number map and time review.
// Hidden rows stay mounted, so navigation cannot discard an unfinished note.
export function mountRunning(container,form,answers,readonly){
 const root=block('qcf-root mq-running'),views=block('mq-run-tabs');
 const progress=strong(''),details=note(''),sidebar=block('mq-run-groups');
 const body=block('mq-run-body'),editor=block('mq-run-editor');
 const map=panel(),grid=block('qcf-grid');
 const groups=new Map(),rows=new Map(),rules=[],times=[];
 let current,mode='rules',lastRule,lastTime,filter='all';
 const firstPending=()=>[...rows.values()].find(unfinished);
 const next=button('下一项待核',()=>jump((mode==='time'?times:rules).find(unfinished)||firstPending()),'small');
 const stats=split(block('mq-caption',progress,details),readonly?null:next);
 progress.setAttribute('role','status');
 const labels={rules:'逐项检查',map:'80 条导航',time:'时限检查'};
 if(!readonly)labels.ai='AI 辅助判定';
 for(const [key,label] of Object.entries(labels)){
  const b=button(label,()=>show(key),'quiet');b.dataset.view=key;
  views.append(b);
 }
 const filters=line();
 for(const [key,label] of Object.entries({all:'全部',left:'未完',bad:'已见缺陷',heavy:'重度条款',due:'未到期'})){
  const b=button(label,()=>{filter=key;filterMap()},'small');
  b.dataset.filter=key;filters.append(b);
 }
 map.append(split(strong('按条号定位'),filters),grid);
 const empty=note('这一筛选下没有条款。');map.append(empty);
 function filterMap(){
  for(const b of filters.children)b.setAttribute('aria-pressed',String(b.dataset.filter===filter));
  let shown=0;
  for(const r of rules){
   const visible=filter==='all'||filter==='left'&&unfinished(r)||filter==='bad'&&finding(r.status.value)||
    filter==='heavy'&&r.f.kind==='heavy'||filter==='due'&&r.status.value==='due';
   r.tile.hidden=!visible;
   if(visible)shown++;
  }
  empty.hidden=shown>0;
 }
 const assistant=readonly?null:runningAssistant(rules,(r,reason,count)=>{
  if(r.qty)r.qty.value=String(count);
  setStatus(r,'fail');
  r.note.value=reason;
  r.note.dispatchEvent(new Event('input',{bubbles:true}));
  jump(r);
  toast('已人工确认第 '+r.f.key+' 条，可修改或撤回');
 });
 function show(view){
  if(mode==='ai'&&view!=='ai')assistant.clear();
  mode=view;
  for(const b of views.children)b.setAttribute('aria-pressed',String(b.dataset.view===mode));
  body.hidden=!['rules','time'].includes(mode);
  map.hidden=mode!=='map';
  if(assistant)assistant.page.hidden=mode!=='ai';
  if(mode==='map')filterMap();
  else if(mode==='ai')assistant.phrase.focus({preventScroll:true});
  else activate(mode==='rules'?lastRule:lastTime);
 }
 function activate(r){
  if(current)current.item.hidden=true;
  current=r;r.item.hidden=false;
  if(r.time)lastTime=r;else lastRule=r;
  for(const g of groups.values()){
   g.node.hidden=g.time!==r.time;
   const chosen=r.group===g;
   g.node.classList.toggle('is-current',chosen);
   g.list.hidden=!chosen;
   g.toggle.setAttribute('aria-expanded',String(chosen));
  }
  for(const entry of rows.values()){
   entry.jump.setAttribute('aria-current',String(entry===r));
   entry.tile?.setAttribute('aria-current',String(entry===lastRule));
  }
  updateRefs(r);
 }
 function jump(r){
  if(!r)return;
  if(r.time)lastTime=r;else lastRule=r;
  show(r.time?'time':'rules');
  const target=readonly?r.item:r.status;
  target.focus();
  if(readonly)revealWorkspaceFocus(target);
 }
 function setStatus(r,value){
  r.status.value=value;
  r.status.dispatchEvent(new Event('change',{bubbles:true}));
  r.status.dispatchEvent(new Event('input',{bubbles:true}));
 }
 function mark(r,value){
  setStatus(r,value);
  if(unfinished(r)){r.note.focus();return}
  advance(r);
 }
 function advance(r){
  const list=[...rows.values()],index=list.indexOf(r);
  const following=list.slice(index+1).concat(list.slice(0,index)).find(unfinished);
  if(following)jump(following);
  else toast('已核完本份病历，请核对后送审');
 }
 function relate(t,r){
  t.link=t.link===r.f.key?'':r.f.key;
  t.item.dispatchEvent(new Event('input',{bubbles:true}));
  refresh();updateRefs(current);
 }
 function updateRefs(r){
  r.refs.replaceChildren();
  const refs=r.time?r.f.refs.map(k=>rows.get(k)):times.filter(t=>t.f.refs.includes(r.f.key));
  for(const other of refs){
   const t=r.time?r:other,rule=r.time?other:r;
   const linked=t.link===rule.f.key;
   if(!r.time&&!linked&&!finding(t.status.value)&&!finding(rule.status.value))continue;
   const label=r.time?'第 '+rule.f.key+' 条':t.f.label;
   const link=button(label+' · '+(other.f.choices[other.status.value]||'未查'),()=>jump(other),'link');
   const box=line(link);
   if(linked)box.append(strong('已关联'));
   if(!readonly&&finding(t.status.value)&&rule.status.value==='fail'&&rule.note.value.trim()&&(!t.link||linked)){
    box.append(button(linked?'取消关联':'关联第 '+rule.f.key+' 条',()=>relate(t,rule),'small'));
   }
   r.refs.append(box);
  }
  if(r.time&&!readonly&&finding(r.status.value)){
   r.refs.prepend(note('同一问题已在省表登记时，关联对应条款可避免重复计入整改。'));
  }
 }
 function addGroup(f,time){
  const list=block(time?'mq-time-list':'qcf-grid'),n=el('span'),title=el('span','',f.group);
  const open=()=>activate(current?.group===g?current:g.rows.find(unfinished)||g.rows[0]);
  const tab=button('',open,'mq-group-title');
  tab.append(title,n);
  const toggle=button('',()=>{
   if(list.hidden){open();return}
   list.hidden=true;toggle.setAttribute('aria-expanded','false');
  },'mq-group-toggle');
  toggle.setAttribute('aria-label','展开或收起'+f.group);
  const g={toggle,n,list,time,rows:[],node:block('mq-run-group',block('mq-run-heading',tab,toggle),list)};
  groups.set(f.group,g);sidebar.append(g.node);
  return g;
 }
 function addRow(f){
  const time=f.kind==='deadline',list=time?times:rules;
  const group=groups.get(f.group)||addGroup(f,time);
  const saved=answers[f.key]||{};
  const num=time?f.key.slice(1):f.key.padStart(2,'0');
  const title=(time?'时限 '+num:'第 '+f.key+' 条')+' · '+f.label;
  const status=select({'':'未查',...f.choices},saved.status||'',title+'检查结论');
  status.className='qcf-status';status.disabled=readonly;
  const detail=input('textarea',saved.note||'','写明核查事实或依据位置，勿填身份信息或病历原文');
  detail.rows=2;detail.className='qcf-note';detail.maxLength=500;detail.disabled=readonly;
  const notes=el('details','qcf-evidence',el('summary'),detail);
  notes.open=!!saved.note||finding(saved.status);
  detail.setAttribute('aria-label',title+'核查说明');
  const item=el('section','mq-run-row '+(time?'mq-run-time':'mq-run-rule'));
  item.tabIndex=-1;item.hidden=true;item.dataset.key=f.key;
  const r={f,status,note:detail,item,time,group,notes,refs:block('mq-caption'),link:saved.link||''};
  const index=list.length;
  list.push(r);group.rows.push(r);rows.set(f.key,r);
  r.jump=button(time?num+'　'+f.label:num,()=>jump(r));
  group.list.append(r.jump);
  if(!time){r.tile=button(num,()=>jump(r));grid.append(r.tile)}
  const code=el('span','mq-run-number',time?'时限 '+num:'第 '+f.key+' 条');
  const badge=time?null:el('span',f.kind==='heavy'?'qcf-severe':'qcf-rate',f.tag);
  item.append(split(line(code,strong(f.label),badge),status),el('p','mq-run-text',f.text));
  if(time)item.append(note('依据　'+f.source));
  if(['count','judge'].includes(f.kind)){
   const manual=f.kind==='judge';
   r.qty=input('number',saved.count??(manual?'':1));r.qty.min='1';r.qty.max=manual?'5':'999';r.qty.step='1';
   r.qty.disabled=readonly;
   r.qty.oninput=()=>refresh(r);
   r.amount=line(field(manual?'酌扣分值（1–5 分）':'缺陷数量（'+f.unit+'）',r.qty));
   item.append(r.amount);
  }
  if(!readonly){
   if(f.reasons?.length){
    const reasons=line();
    for(const reason of f.reasons)reasons.append(button(reason,()=>{
     if(!detail.value.split('。').includes(reason)){
      const s=detail.value?detail.value+'。'+reason:reason;
      if(s.length>500)throw Error('说明超过 500 字，请精简后再添加');
      detail.value=s;detail.dispatchEvent(new Event('input',{bubbles:true}));
     }
     detail.focus();
    },'small'));
    notes.append(reasons);
   }
   const ok=button(time?'符合并继续':'未见缺陷并继续',()=>mark(r,'pass'),'primary');
   const outcomes=time?['late','missing','fail']:['fail'];
   const bad=outcomes.map(v=>button(time?f.choices[v]:'发现缺陷',()=>{setStatus(r,v);detail.focus()}));
   item.append(line(ok,...bad,button('不适用',()=>mark(r,'na')),button('未到期',()=>mark(r,'due')),button('待核',()=>mark(r,'pending'))));
  }
  const prev=button('上一项',()=>jump(list[index-1]),'link');
  prev.disabled=index===0;
  r.forward=button('下一项',()=>jump(list[index+1]),'link');
  const footer=line(prev,r.forward);
  if(!readonly){
   const reset=button('撤回本条结论',()=>{
    priorNotes.clear();
    detail.value='';if(r.qty)r.qty.value=f.kind==='judge'?'':1;
    setStatus(r,'');notes.open=false;
   },'link');
   r.reset=reset;
   const save=button('记录并继续',()=>{
    if(unfinished(r)){detail.focus();throw Error('请先核对结论、数量及必要说明')}
    advance(r);
   });
   r.save=save;footer.prepend(reset,save);
  }
  item.append(notes,r.refs,split(note(f.group),footer));
  editor.append(item);
  let previous=status.value;
  const priorNotes=new Map();
  status.onchange=()=>{
   if(previous&&previous!==status.value&&finding(previous)!==finding(status.value)){
    priorNotes.set(previous,detail.value);
    detail.value=priorNotes.get(status.value)||'';
   }
   previous=status.value;
   if(finding(status.value)||status.value==='pending')notes.open=true;
   if(!finding(status.value)){
    r.link='';
    if(!time)for(const t of times)if(t.link===f.key)t.link='';
   }
   refresh(r);updateRefs(r);
  };
  detail.oninput=()=>{
   if(!detail.value.trim()&&!time)for(const t of times)if(t.link===f.key)t.link='';
   refresh(r);updateRefs(r);
  };
 }
 function refresh(changed){
  let pts=0,heavy=0,bad=0,waiting=0;
  for(const r of rows.values()){
   const {f,status,notes}=r,v=status.value,problem=finding(v);
   const text=f.choices[v]||'未查';
   if(v==='due')waiting++;
   if(problem&&!r.link)bad++;
   if(!r.time&&problem){
    if(f.kind==='heavy')heavy++;
    else if(!r.qty||r.qty.value&&r.qty.validity.valid)pts+=f.kind==='judge'?Number(r.qty.value):f.value*Number(r.qty?.value||1);
   }
   if(changed&&r!==changed)continue;
   if(r.amount)r.amount.hidden=!problem;
   if(r.reset)r.reset.hidden=!v&&!r.note.value;
   if(r.save)r.save.hidden=!v||v==='pending';
   notes.firstChild.textContent=problem?'事实及依据（必填）':'核查说明';
   for(const b of [r.jump,r.tile]){
    if(!b)continue;
    b.dataset.status=problem?'fail':v;
    b.title=f.label+' · '+text;
    b.setAttribute('aria-label',(r.time?'时限 '+f.key.slice(1):f.key)+' · '+b.title);
   }
  }
  const done=list=>list.filter(r=>!unfinished(r)).length;
  for(const g of groups.values())g.n.textContent=done(g.rows)+' / '+g.rows.length;
  progress.textContent='省表 '+done(rules)+' / '+rules.length+'　时限 '+done(times)+' / '+times.length;
  details.textContent='问题 '+bad+'　未到期 '+waiting+'　试算扣 '+pts+' 分　重度 '+heavy+' 项 · 运行不判级';
  next.disabled=done(rules)+done(times)===rows.size;
 }
 form.fields.forEach(addRow);
 for(const list of [rules,times])list.at(-1).forward.disabled=true;
 lastRule=rules[0];lastTime=times[0];
 body.append(sidebar,editor);
 root.append(split(views,stats),body,map);
 if(assistant)root.append(assistant.page);
 container.replaceChildren(root);
 refresh();show('rules');
 return final=>{
  if(final&&!next.disabled){
   jump(firstPending());
   throw Error('本次检查还有未核项或缺陷说明未填，请逐项确认');
  }
  const values={};
  for(const [key,r] of rows){
   if(!r.status.value&&!r.note.value.trim())continue;
   const status=r.status.value||'pending';
   if(status==='fail'&&r.qty&&(!r.qty.value&&r.f.kind==='count'||!r.qty.validity.valid)){
    jump(r);r.qty.focus();throw Error('请按条款填写有效的数量或分值');
   }
   const item={status,note:r.note.value.trim()};
   if(r.link)item.link=r.link;
   if(r.qty&&status==='fail'&&r.qty.value)item.count=Number(r.qty.value);
   values[key]=item;
  }
  return values;
 };
}
