// Office-only workbench. Each visit owns its filters, drafts and pending requests.
import './quality-forms.js';
import {confirmLeave} from './workspaces.js';
import {el,block,stack,line,split,panel,note,warning,strong,head,field,input,select,button,table,download,upload,modes,titles,full,version,mountVTE,mountRunning} from './quality-ui.js';
import {dispatch} from './quality-dispatch.js';

const states={assigned:'待回收',accepted:'待检查',draft:'暂存',returned:'退回补充',submitted:'待审阅',rectify:'待科室回报',replied:'待复核',verified:'已销号',closed:'已审结',excluded:'未抽中'};
const actions={assigned:'派发表',accepted:'开始检查',draft:'继续检查',submitted:'审阅',rectify:'登记回报',replied:'复核'};
const queues={check:'待直抽',pending:'待回收',review:'待审阅',rectify:'待回报',verify:'待复核',closed:'已办结'};
const verbs={publish:'安排分派',excluded:'未抽中',direct:'开始直抽',draft:'暂存',submit:'直抽送审',excel:'回收送审',
 review:'审结',return:'退回补充',rectify:'下发整改登记',reply:'登记科室回报',redo:'退回整改',verify:'核验销号'};
const ready=r=>['assigned','accepted','draft','returned'].includes(r.state);
const direct=r=>r.mode==='direct';
const due=r=>r.deadline||r.due;
const byDue=(a,b)=>due(a).localeCompare(due(b))||a.id-b.id;
const actionsNow=['check','review','verify'];
const across={todo:actionsNow,checks:['check'],reviews:['review'],verifications:['verify'],
 collections:['pending'],responses:['rectify']};
const inboxFilters={todo:'全部行动',checks:'待直抽',reviews:'待审阅',verifications:'待复核'};
const pageSize=40;
const tag=r=>el('span','mq-tag mq-'+r.state,states[r.state]);
const actionFor=r=>r.state==='returned'?(direct(r)?'补充检查':'重新导出'):actions[r.state]||'查看';
const decision=r=>({yes:'缺陷病历',no:'非缺陷病历'})[r.defect];
const record=r=>r.ref+(r.event?' · '+r.event:'');

function reviewHint(comparison){
 const fields={cause:'原因分析',measures:'整改措施',proof:'落实及佐证位置'};
 let message='无法与上次回报比较';
 if(comparison?.status==='first')message='首次回报';
 if(comparison?.status==='compared'&&Array.isArray(comparison.changed)&&
    comparison.changed.every(key=>Object.hasOwn(fields,key))){
  const labels=comparison.changed.map(key=>fields[key]);
  message=labels.length===0?'三项回报内容与上次相同':
   labels.length===1?'较上次仅“'+labels[0]+'”有变化':'较上次有变化的项目为'+labels.join('、');
 }
 const hint=note(message+'。仍需医务科复核。');
 hint.dataset.replyComparison='';
 return hint;
}

export function create(loading){
 const host=block('mq-stack');
 host.id='quality-workspace';
 host.tabIndex=-1;
 host.addEventListener('focusin',({target})=>{
  // Moving the row on pointer-down would make pointer-up miss the button.
  if(target.matches('[data-mq-origin]:focus-visible'))revealWorkspaceFocus(target,null,target.closest('tr'));
 });
 loading.replaceWith(host);
 let month=today().slice(0,7),data,dirty=false,busy=false;
 let view='inbox',inbox={queue:'todo'},crossMonth;
 const active=()=>host.isConnected&&!workstationLocked&&page==='quality';
 const stateOfVisit=()=>({dirty,busy});
 const canLeave=()=>confirmLeave(stateOfVisit(),toast);
 async function call(action,body={}){
  if(!active())throw new DOMException('','AbortError');
  if(busy)throw Error('正在处理，请稍候');
  busy=true;host.setAttribute('aria-busy','true');
  const editing=host.contains(document.activeElement)?document.activeElement:null;
  host.inert=true;
  try{
   const response=await api('/api/quality',{action,...body});
   if(!active())throw new DOMException('','AbortError');
   // Never advance a stale personnel snapshot past someone else's write.
   if(response.storeRevision===state.revision+1)state.revision=response.storeRevision;
   return response;
  }finally{
   busy=false;host.inert=false;host.removeAttribute('aria-busy');
   if(active()&&editing?.isConnected)editing.focus({preventScroll:true});
  }
 }
 function show(...nodes){
  dirty=false;
  $('#actions').replaceChildren();
  host.replaceChildren(...nodes);
  host.focus({preventScroll:true});
  window.scrollTo(0,0);
 }
 const markDirty=()=>{dirty=true};
 async function load(period=month){
  const result=await call('list',{month:period});
  // Membership comes from the service, including the two different return paths.
  const index=new Map();
  for(const key of [...actionsNow,'pending','rectify']){
   for(const id of [...result.queues[key],...result.otherQueues[key]])index.set(id,key);
  }
  const ordered=[...result.rows,...result.other].filter(r=>index.has(r.id)).sort(byDue);
  crossMonth=Object.fromEntries(Object.entries(across).map(([key,groups])=>
   [key,ordered.filter(r=>groups.includes(index.get(r.id)))]));
  data=result;month=period;
 }
 async function home(period=month){
  if(!canLeave())return;
  await load(period);
  dashboard();
 }
 function arrange(mode='monthly',kind){
  dispatch({month,data,show,call,markDirty,exit:()=>{if(canLeave())dashboard()},published:async(task,directMode)=>{
   dirty=false;await load();
   const rows=data.rows.filter(r=>r.task===task&&ready(r)).sort((a,b)=>a.id-b.id);
   if(!rows.length){dashboard();toast('已确认零申报');return}
   if(directMode)await detail(rows[0].id,()=>ledger({task}));
   else{ledger({task});toast('已分派，请按人导出派发表并线下交接')}
  }},mode,kind);
 }
 function ledgerButton(key,label,opts,cls='link'){
  const trigger=button(label,()=>{
   const top=trigger.getBoundingClientRect().top;
   ledger(typeof opts==='function'?opts():opts,()=>{
    dashboard();
    focusAt(document.getElementById(trigger.id)||host.querySelector('.mq-views .active'),top);
   });
  },cls);
  trigger.id='mq-ledger-'+key;
  return trigger;
 }
 function metrics(){
  const strip=block(view==='month'?'panel mq-metrics':'mq-metrics');
  strip.classList.add('metric-strip');
  for(const [key,label] of Object.entries(queues)){
   const b=ledgerButton(key,'',{queue:key},'mq-metric');
   const count=strong(data.queues[key].length);
   if(!data.queues[key].length)count.classList.add('is-zero');
   b.append(el('span','',label),count);strip.append(b);
  }
  return strip;
 }
 function records(key){
  if(crossMonth[key])return crossMonth[key];
  if(key==='other')return data.other.slice().sort(byDue);
  if(!key)return data.rows;
  const ids=new Set(data.queues[key]);
  const rows=data.rows.filter(r=>ids.has(r.id));
  return key==='closed'?rows:rows.sort(byDue);
 }
 function focusAt(target,top){
  if(!target||!active())return;
  target.focus({preventScroll:true});
  target.scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'});
  if(top!=null)window.scrollBy(0,target.getBoundingClientRect().top-top);
  const row=target.closest('tr');
  revealWorkspaceFocus(target,null,row);
  const notice=$('#toast:not(.hidden)')?.getBoundingClientRect();
  if(!notice)return;
  const ceiling=$('.topbar').getBoundingClientRect().bottom+8;
  const group=row?.getBoundingClientRect();
  const box=group&&group.height<=notice.top-ceiling-8?group:target.getBoundingClientRect();
  if(box.left<notice.right&&box.right>notice.left&&box.top<notice.bottom&&box.bottom>notice.top-8){
   const shift=Math.min(box.bottom-notice.top+8,box.top-ceiling);
   if(shift>0)window.scrollBy(0,shift);
  }
 }
 // Keep the original control if possible. A completed row can leave this scope.
 function recordButton(row,slot,label,back,position){
  const key=slot+'-'+row.id;
  const peers=()=>[...host.querySelectorAll('[data-mq-origin^="'+slot+'-"]')];
  const trigger=button(label,async()=>{
   const top=trigger.getBoundingClientRect().top;
   const restore=()=>{
    back();
    const buttons=peers();
    const target=buttons.find(b=>b.dataset.mqOrigin===key)||
     buttons.find(b=>Number(b.dataset.mqPosition)>=position)||buttons.at(-1);
    focusAt(target||host.querySelector('input[type=search]')||host.querySelector('.mq-all'),top);
   };
   show(panel(note('正在打开病历明细…')));
   try{await detail(row.id,restore,slot)}
   catch(error){if(active())restore();throw error}
  },slot==='todo'?'mq-entry':'link');
  trigger.dataset.mqOrigin=key;trigger.dataset.mqPosition=String(position);
  return trigger;
 }
 function filters(opts,choices,source,change){
  const {queue='',task='',text='',kind='',who=''}=opts;
  const filter=select(choices,queue,'办理进度');
  const tasks={'':'全部任务'},people={'':'全部人员'};
  // A prior-month task can disappear when its last open record is closed.
  if(task)tasks[task]=opts.taskLabel||'#'+task;
  if(who)people[who]=opts.workerLabel||who;
  for(const r of source){
   tasks[r.task]='#'+r.task+' '+r.title;
   if(r.inspector)people[r.inspector]=r.worker;
  }
  const job=select(tasks,task,'所属任务'),project=select({'':'全部项目',...titles},kind,'检查项目');
  const worker=select(people,who,'受派人员');
  const query=input('search',text,'代号、科室、事件');query.setAttribute('aria-label','筛选明细');
  const fields=[filter,job,project,worker,query];
  const read=()=>({queue:filter.value,task:job.value,taskLabel:tasks[job.value],kind:project.value,
   who:worker.value,workerLabel:people[worker.value],text:query.value});
  const matches=()=>{
   const selected=read(),needle=selected.text.trim().toLowerCase();
   return records(selected.queue).filter(r=>(!selected.task||String(r.task)===selected.task)&&
    (!selected.kind||r.kind===selected.kind)&&(!selected.who||r.inspector===selected.who)&&
    (!needle||[r.ref,r.dept,r.event,r.title,r.worker].join(' ').toLowerCase().includes(needle)));
  };
  for(const ctl of fields)ctl.oninput=()=>change(read());
  const reset=button('重置',()=>{
   filter.selectedIndex=0;
   job.value=project.value=worker.value=query.value='';
   change(read());focusAt(query);
  },'quiet');
  return {bar:block('mq-filters',...fields,reset),read,matches};
 }
 function paging(start,length,go){
  if(length<=pageSize)return null;
  return split(note('第 '+(start+1)+'–'+Math.min(start+pageSize,length)+' 条，共 '+length+' 条'),
   line(start?button('上一页',()=>go(start-pageSize)):null,
    start+pageSize<length?button('下一页',()=>go(start+pageSize)):null));
 }
 function entry(r,rank){
  const b=recordButton(r,'todo','',dashboard,rank);
  if(rank<=5)b.classList.add('mq-todo');
  const date=due(r),late=date<data.today,now=date===data.today;
  const caption=(main,sub,cls='')=>el('span','mq-caption '+cls,main,sub?el('span','mq-note',sub):null);
  b.append(el('span','mq-rank',String(rank)),caption(strong(r.ref),r.month+' · #'+r.task,'mq-case'),
   caption(titles[r.kind],r.stage+(r.event?' · '+r.event:''),'mq-project'),
   caption(r.dept,r.worker,'mq-dept'),tag(r),
   caption(date,late?'已逾期':now?'今日到期':'','mq-date'+(late?' mq-late':now?' mq-today':'')),
   el('span','mq-open',actionFor(r)));
  return b;
 }
 function inboxPage(current){
  const choices=Object.fromEntries(Object.entries(inboxFilters).map(([scope,name])=>
   [scope,name+' '+crossMonth[scope].length]));
  const result=stack(),count=note('');count.setAttribute('role','status');
  const pick=filters(inbox,choices,current,values=>{inbox={...values,offset:0};draw()});
  const first=button('只看前五',()=>{
   inbox.first=!inbox.first;inbox.offset=0;draw();
  });
  const all=ledgerButton('all','',()=>inbox,'link mq-all');
  all.title='在检查台账中查看本次筛选的全部待办';
  const content=panel(head('跨月待办',count,current.length>5||inbox.first?first:null,all),pick.bar,result);
  function draw(){
   const list=pick.matches();
   const length=list.length,limit=inbox.first?5:pageSize;
   inbox.offset=Math.min(inbox.offset||0,Math.max(0,Math.ceil(length/limit)-1)*limit);
   const start=inbox.offset;
   const other=(inbox.first?list.slice(0,5):list).filter(r=>r.month!==month).length;
   const scope=length<current.length?'当前 '+length+' 条，共 '+current.length+' 条':'共 '+length+' 条';
   count.textContent=(inbox.first?'前 '+Math.min(5,length)+' 条 · ':'')+scope+(other?' · 含其他月份 '+other+' 条':'');
   first.disabled=!inbox.first&&length<=5;
   first.setAttribute('aria-pressed',String(!!inbox.first));
   first.textContent=inbox.first?'显示全部':'只看前五';
   all.textContent='全部 '+length;
   if(!length){
    result.replaceChildren(note(current.length?'没有符合条件的待办，请调整筛选或重置。':'暂无待办。可安排月度检查，或直接抽检。'));
    return;
   }
   const heading=block('mq-labels',...['序号','代号 / 任务月','项目 / 事件','科室 / 检查人','进度','截止日 ↑','操作'].map(t=>el('span','',t)));
   const rows=block('mq-entries',heading,...list.slice(start,start+limit).map((r,i)=>entry(r,start+i+1)));
   result.replaceChildren(rows);
   if(!inbox.first&&length>pageSize)result.append(paging(start,length,next=>{
    inbox.offset=next;draw();focusAt(result.querySelector('.mq-entry'));
   }));
  }
  draw();
  return content;
 }
 function dashboard(){
  const current=crossMonth.todo,tabs=block('tabs mq-views');
  tabs.setAttribute('role','group');tabs.setAttribute('aria-label','质控视图');
  for(const [key,label] of [['inbox','医务科待办'],['month','月度管理']]){
   const tab=button(label,()=>{
    if(key===view)return;
    view=key;dashboard();focusAt(host.querySelector('.mq-views .active'));
   },key===view?'active':'');
   if(key==='inbox'){
    tab.append(' ',strong(String(current.length)));
    tab.setAttribute('aria-label',label);
    tab.setAttribute('aria-description','跨月共 '+current.length+' 条');
   }
   tab.setAttribute('aria-pressed',String(view===key));tabs.append(tab);
  }
  const waiting=line(note('跨月等待'),...['collections','responses'].map((queue,i)=>
   ledgerButton(queue,(i?'待科室回报 ':'待回收 ')+crossMonth[queue].length,{queue})));
  const switcher=split(tabs,waiting);
  switcher.classList.add('mq-switch');
  const previous=data.other.length?ledgerButton('other','其他月份未结 · '+data.other.length+' 条',{queue:'other'}):null;
  const period=input('month',month);period.setAttribute('aria-label','检查月份');
  period.onchange=async()=>{try{if(period.value)await home(period.value);else period.value=month}catch(e){period.value=month;toast(e.message)}};
  const plans=data.tasks.filter(t=>t.mode==='monthly');
  const extras=data.tasks.filter(t=>t.mode!=='monthly');
  const planned='已安排 '+plans.length+' / '+Object.keys(titles).length+' 项';
  const add=button('追加专项',()=>arrange('special'),'link');
  const transfer=panel(head('线下交接'),note('按任务月和人员导出，跨月请从待回收进入。回收时逐项核对，系统不会自动发送。'),
   line(ledgerButton('export','导出派发表',{queue:'pending'},''),button('回收 Excel',()=>receive(dashboard))));
  if(view==='inbox'){
   const unplanned=Object.entries(titles).filter(([key])=>!plans.some(t=>t.kind===key));
   const summary=panel(head(month+' 月度进度',previous),metrics(),
    split(note('月度检查'+planned+' · 临时专项与直抽 '+extras.length+' 项'),add),
    unplanned.length?table(['待安排月检','范围','操作'],unplanned.map(([key,label])=>[
     strong(label),full.has(key)?'全查':'抽查',button('派发',()=>arrange('monthly',key),'link')])):null);
   show(switcher,inboxPage(current),block('mq-split-page',summary,transfer));
  }else{
   show(switcher,metrics(),block('mq-split-page',monthPlan(plans,extras,planned,add),
    stack(preview(current,previous),transfer)));
  }
  $('#actions').append(el('label','mq-period',el('span','mq-note','任务月'),period),
   ledgerButton('monthly','检查台账',{},''),button('导出月报',async()=>download(await call('summary',{month}),month+'病历质控月报')),
   button('直接抽检',()=>arrange('direct')),button('派发检查',()=>arrange(),'primary'));
 }
 function monthPlan(plans,extras,planned,add){
  const progress=t=>{
   if(!t)return note('未安排');
   if(!t.population)return note('零申报');
   const rows=data.rows.filter(r=>r.task===t.id&&r.state!=='excluded');
   const checked=rows.filter(r=>!ready(r)).length;
   const bar=el('progress');bar.max=rows.length||1;bar.value=checked;
   bar.setAttribute('aria-label','已送审明细');
   return line(bar,checked+' / '+rows.length);
  };
  const projects=Object.entries(titles).map(([key,label])=>{
   const job=plans.find(t=>t.kind===key);
   return [strong(label),full.has(key)?'全查':'抽查',progress(job),job?job.due.slice(5):'—',
    job?ledgerButton('task-'+job.id,'明细',{task:job.id}):button('派发',()=>arrange('monthly',key),'link')];
  });
  const schedule=panel(head('月度检查',note(planned)),
   table(['检查项目','范围','送审 / 应查明细','截止','操作'],projects),
   note('临床路径专项待补院内检查表。月度全查以本次核对的名单为准。'));
  const extra=panel(head('临时专项与直抽',add),
   extras.length?table(['检查任务','类型','送审 / 应查明细','操作'],extras.map(t=>[t.title,modes[t.mode],progress(t),
    ledgerButton('task-'+t.id,'明细',{task:t.id})])):note('临时专项、医务科直抽单独安排，不占用月度计划。'));
  return stack(schedule,extra);
 }
 function preview(current,previous){
  const todos=panel(head('跨月待办 · 前五',ledgerButton('all','全部 '+current.length,{queue:'todo'},'link mq-all')));
  for(const [i,r] of current.slice(0,5).entries()){
   const b=recordButton(r,'todo','',dashboard,i+1);
   b.classList.add('mq-todo');
   b.append(el('span','mq-caption',strong(titles[r.kind]+' · '+record(r)),el('span','mq-note',r.dept+' · 截止 '+due(r))),tag(r));
   todos.append(b);
  }
  if(!current.length)todos.append(note('暂无待办。可安排月度检查，或直接抽检。'));
  if(previous)todos.append(previous);
  return todos;
 }
 function receive(back){
  upload(async(file,filename)=>{
   const {preview}=await call('preview_excel',{file});
   const ok=preview.every(r=>['ready','same'].includes(r.status))&&preview.some(r=>r.status==='ready');
   const publish=button('确认回收送审',async()=>{
    const result=await call('import_excel',{file,preview});
    await load();
    const received=new Set(preview.filter(r=>r.status==='ready').map(r=>r.id));
    const target=[...data.rows,...data.other].find(r=>received.has(r.id));
    if(target&&target.month!==month)await load(target.month);
    ledger({queue:'review'});toast('已回收 '+result.count+' 条，等待医务科审阅');
   },'primary');
   publish.disabled=!ok;
   show(split(button('‹ 返回',back,'link'),publish),panel(head('回收核对',note(filename)),
    ok?note('确认后转入待审阅，已经回收的相同内容自动跳过。'):warning('请核对重复、缺项或版本冲突。当前没有可整批送审的结果。'),
    table(['明细号','病历代号','事件','核对结果'],preview.map(i=>[i.id,i.ref,i.event||'—',i.message]))));
  });
 }
 function ledger(opts={},exit=dashboard){
  const choices={'':'本月全部',...queues,other:'其他月份未结',todo:'医务科待办（含跨月）',
   checks:'跨月待直抽',reviews:'跨月待审阅',verifications:'跨月待复核',collections:'跨月待回收',responses:'跨月待科室回报'};
  const pick=filters(opts,choices,[...data.rows,...data.other],()=>{start=0;draw()});
  const result=stack();
  let start=opts.offset||0;
  const back=()=>ledger({...pick.read(),offset:start},exit);
  function draw(){
   const list=pick.matches();
   const current=data.tasks.find(t=>String(t.id)===pick.read().task);
   const outbound=new Map();
   for(const r of list.filter(r=>ready(r)&&!direct(r))){
    const key=r.task+'/'+r.inspector;
    if(!outbound.has(key))outbound.set(key,[]);
    outbound.get(key).push(r);
   }
   const exports=[];
   for(const rows of outbound.values()){
    // Never split events for one admission, including when a filter matched just one event.
    const sample=rows[0],refs=new Set(rows.map(r=>r.ref)),groups=new Map();
    for(const r of sourceForTask(sample)){
     if(r.inspector!==sample.inspector||!refs.has(r.ref)||!ready(r))continue;
     if(!groups.has(r.ref))groups.set(r.ref,[]);
     groups.get(r.ref).push(r.id);
    }
    let ids=[];
    for(const group of groups.values()){
     if(ids.length&&ids.length+group.length>100){exports.push([sample,ids]);ids=[]}
     ids.push(...group);
    }
    if(ids.length)exports.push([sample,ids]);
   }
   const out=exports.map(([r,ids])=>button('#'+r.task+' '+r.worker+' · '+ids.length+' 条',()=>exportBook(r,ids),'small'));
   start=Math.min(start,Math.max(0,Math.ceil(list.length/pageSize)-1)*pageSize);
   const items=list.slice(start,start+pageSize).map((r,i)=>[
    block('mq-caption',recordButton(r,'ref',r.ref,back,start+i+1),note(r.month+' · #'+r.task)),
    block('mq-caption',strong(titles[r.kind]),note(r.stage+' · '+(r.event||modes[r.mode]))),
    r.dept,r.worker||'—',line(tag(r),r.grade?r.grade+'级':ready(r)?null:decision(r)),due(r),
    recordButton(r,'action',actionFor(r),back,start+i+1)]);
   const headers=['病历代号 / 任务月','项目 / 事件','科室','检查人','进度','期限','操作'];
   const grid=table(headers,items);
   grid.classList.add('record-ledger');
   for(const row of grid.querySelectorAll('tbody tr')){
    for(const col of [2,3,5])row.cells[col].dataset.label=headers[col];
   }
   result.replaceChildren(...(current&&!current.population?[note(current.title+' · 零申报')]:[]),
    ...(out.length?[stack(strong('按人导出派发表'),note('包含同份病历的全部待回收事件，每表最多 100 条明细。'),line(...out))]:[]),
    items.length?grid:note('没有符合条件的明细。'),
    paging(start,list.length,next=>{
     start=next;draw();focusAt(result.querySelector('[data-mq-origin]'));
    })||note('共 '+list.length+' 条明细'));
  }
  show(split(button('‹ 返回检查安排',exit,'link'),button('回收 Excel',()=>receive(back),'primary')),
   panel(head('检查台账',note('任务月 '+month)),pick.bar,result));
  draw();
 }
 const sourceForTask=r=>(r.month===month?data.rows:data.other).filter(x=>x.task===r.task);
 async function exportBook(r,ids){
  download(await call('export',{ids}),r.month+'-病历质控-任务'+r.task+'-明细'+ids[0]);
 }

 async function detail(id,back,slot,receipt=null){
  const item=await call('detail',{id});
  const group=sourceForTask(item).filter(ready).sort((a,b)=>a.id-b.id);
  const events=group.filter(r=>r.ref===item.ref);
  const editable=ready(item)&&direct(item);
  const leave=()=>{if(canLeave())back()};
  const top=split(button('‹ 返回',leave,'link'),line(note(item.month+' · '+modes[item.mode]+' #'+item.task),receipt,tag(item)));
  const audit=el('details','',el('summary','','办理记录 · '+item.history.length),
   table(['时间','医务科操作','说明'],item.history.map(h=>[h.at.slice(0,16).replace('T',' '),verbs[h.action],h.note||'—'])));
  const facts=panel(head(titles[item.kind]+' · '+item.ref,audit),
   line(strong(item.dept),item.stage+'病历',item.event||null,item.worker,'截止 '+due(item)),
   note(item.title+' · 来源 '+item.source+(item.basis?' · '+item.basis:'')));
  const running=item.kind==='running';
  if(running){
   facts.classList.add('mq-run-facts');
   if(!item.running80)facts.append(note('旧版任务 · 沿用原六项表。新建运行病历检查使用 80 条和时限核查。'));
  }
  if(item.kind==='vte'){
   facts.append(line('主治医师工号 '+(item.physician_no||'未提供'),
    !editable&&decision(item)?strong('人工判定 · '+decision(item)):null));
  }
  const comparing=item.state==='replied'&&item.replyComparison?.status==='compared';
  const feedback=item.feedback&&warning((comparing?'上次退回意见　':'处理意见　')+item.feedback);
  const request=item.request&&warning('整改要求　'+item.request);
  if(comparing&&feedback&&request)facts.append(line(feedback,request));
  else{
   if(feedback)facts.append(feedback);
   if(request)facts.append(request);
  }
  if(item.response){
   const rep=JSON.parse(item.response);
   const title=strong(item.state==='rectify'?'上次回报 · 医务科登记':'科室回报 · 医务科登记');
   const hint=item.state==='replied'?reviewHint(item.replyComparison):null;
   facts.append(block('mq-caption',title,hint,note('原因　'+rep.cause),note('措施　'+rep.measures),note('落实及佐证　'+rep.proof)));
  }
  const result=item.result,checks=stack();
  if(!editable&&result.grade)facts.append(line(strong(result.grade+'级'),'扣分 '+result.deduction,
   '重度缺陷 '+result.heavy.length+' 项',result.heavy.length?'条号 '+result.heavy.join('、'):null));
  if(!editable&&result.issues?.length)facts.append(el('ul','mq-warning',result.issues.map(v=>el('li','',v))));
  if(ready(item)&&!direct(item)){
   const ids=events.filter(r=>r.inspector===item.inspector).map(r=>r.id);
   show(top,facts,panel(head('线下交接'),note('导出本份病历的所有待回收明细，交给受派质控员。收到填好的派发表后再回收。'),
    line(button('导出本份派发表',()=>exportBook(item,ids)),button('回收 Excel',()=>receive(back),'primary'))));
   return;
  }
  if(item.state==='excluded'){show(top,facts);return}
  const forms=running&&!item.running80&&data.catalog.running.legacy?{running:data.catalog.running.legacy}:data.catalog;
  const collect=item.running80?mountRunning(checks,forms.running,result.answers||{},!editable):
   item.kind==='vte'?mountVTE(checks,forms.vte,result.answers||{},!editable):
   window.QCForm.mount(checks,item.kind,forms,result.answers||{},!editable);
  const controls=stack();
  controls.addEventListener('input',markDirty);
  if(editable){
   const here=events.find(r=>r.id===id);
   if(!here||here.revision!==item.revision){
    await load();throw Error('该份检查已更新，请重新打开核对');
   }
   checks.addEventListener('input',e=>{if(!e.target.closest('.mq-advice'))markDirty()});
   const refs=[...new Set(group.map(r=>r.ref))],idx=refs.indexOf(item.ref);
   const next=refs.length>1?group.find(r=>r.ref===refs[(idx+1)%refs.length]):null;
   function values(final=false){
    const unsaved=[...checks.querySelectorAll('.qcf-times input')].find(f=>f.value);
    if(unsaved){
     unsaved.closest('.qcf-section').open=true;unsaved.closest('details').open=true;unsaved.focus();
     throw Error('请先把辅助核对时间写入说明，或清空时间再继续');
    }
    return collect(final);
   }
   async function save(target){
    const res=await call('draft',{...version(item),answers:values()});
    dirty=false;
    here.revision=item.revision=res.revision;
    here.state='draft';
    if(target){
     await load();
     await detail(target.id,back,slot);
    }else{
     await load();
     const fresh=sourceForTask(item).find(r=>r.id===id);
     if(fresh?.revision===res.revision)Object.assign(here,fresh);
     top.querySelector('.mq-tag')?.replaceWith(tag(here));
     toast('本次检查已暂存');
    }
   }
   const other=events.find(r=>r.id!==id&&(!r.complete||r.state==='returned'));
   const primaryLabel=other?'暂存，检查下一次':next?'提交本份，进入下一份':'提交本份送审';
   async function submit(){
    const incomplete=checks.querySelector('.qcf-tools button');
    if(incomplete&&!incomplete.disabled){
     incomplete.click();throw Error('本次检查还有未核项或缺陷说明未填，请逐项确认');
    }
    const answers=values(true);
    if(other){
     await save(other);toast('已暂存，打开本份病历下一条待查事件');return;
    }
    await call('submit_case',{...version(item),answers,items:events.map(version)});
    dirty=false;
    await load();
    const remaining=sourceForTask(item).filter(ready).sort((a,b)=>a.id-b.id);
    if(remaining.length){
     const target=remaining.find(r=>r.ref===next?.ref)||remaining[0];
     await detail(target.id,back,slot);toast('上一份已送审，已进入 '+target.ref);
    }else{
     show(panel(head('本批已全部送审'),note('可逐份审阅，按需要下发整改。'),
      line(button('返回检查安排',slot==='todo'?back:dashboard),
       slot&&slot!=='todo'?button('返回原台账',back):null,button('审阅本批',async()=>{
       if(month!==item.month)await load(item.month);ledger({task:item.task,queue:'review'});
      },'primary'))));
    }
   }
   if(events.length>1){
    const choices=events.map((r,i)=>{
     const b=button((r.event||'明细 '+(i+1))+(r.id===id?' · 当前':r.state==='returned'?' · 待补充':r.complete?' · 已核':' · 待查'),()=>save(r),'small');
     b.disabled=r.id===id;return b;
    });
    facts.append(line(strong('逐次检查'),...choices),note('切换事件会暂存当前填写。核完本份全部事件后一起送审。'));
   }
   const change=next?button('暂存并换份',()=>save(next)):null;
   const bar=split(strong(item.ref+' · 本批待查 '+refs.length+' 份'),
    line(button('暂存本份',()=>save()),change,button(primaryLabel,submit,'primary')));
   bar.classList.add('mq-bar');
   checks.addEventListener('focusin',event=>revealWorkspaceFocus(event.target,bar));
   show(top,facts,bar,checks);return;
  }
  async function run(action,body){
   await call(action,{...version(item),...body});dirty=false;
   const stay=['rectify','reply','redo'].includes(action);
   const receipt=stay?el('span','mq-note'):null;
   if(receipt)receipt.setAttribute('role','status');
   const message=verbs[action]+'已保存';
   try{
    await load();
    if(stay)await detail(id,back,slot,receipt);
   }catch(error){
    if(!active()||error.name==='AbortError')throw error;
    // The mutation succeeded. Discard stale controls and only retry the read.
    show(panel(head(message),warning('刷新失败，请重新读取，勿重复提交。'),
     button('重新读取',async()=>{await load();if(stay)await detail(id,back,slot);else back()})));
    return;
   }
   if(receipt){
    // The previous step's floating notice can still cover the last line of proof.
    $('#toast').classList.add('hidden');
    receipt.textContent=message;
   }else toast(message);
   if(!stay)back();
  }
  if(item.state==='submitted'){
   const opinion=input('textarea','','有缺陷时请写明处理意见或整改要求');
   const future=new Date();future.setDate(future.getDate()+7);
   const dueDate=input('date',future.getFullYear()+'-'+String(future.getMonth()+1).padStart(2,'0')+'-'+String(future.getDate()).padStart(2,'0'));
   controls.append(panel(head('审阅检查结果',note(item.channel==='excel'?'线下回收':'医务科直抽')),
    field('审阅意见或整改要求',opinion),split(field('整改期限',dueDate),line(
     button('退回补充',()=>run('return',{note:opinion.value})),
     button('审结，无需整改',()=>run('review',{note:opinion.value})),
     button('登记下发整改',()=>run('rectify',{note:opinion.value,deadline:dueDate.value}),'primary'))),
    note('系统仅登记下发情况。整改通知由医务科通过院内渠道交接。')));
  }
  if(item.state==='rectify'){
   const cause=input('textarea'),measures=input('textarea'),proof=input('textarea');
   const notice=button('下载整改通知',()=>{
    const text=['病历质控整改通知',item.dept,record(item),titles[item.kind],...(result.issues||[]),
     '整改要求　'+item.request,'整改期限　'+item.deadline,item.feedback?'复核意见　'+item.feedback:''].join('\n');
    const link=el('a');link.download='整改通知-'+item.id+'.txt';
    link.href=URL.createObjectURL(new Blob(['\ufeff',text],{type:'text/plain;charset=utf-8'}));link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),15000);
   });
   controls.append(panel(head('登记科室线下回报',notice),note('收到科室回报后填写。只记录依据位置，不上传原档。'),
    block('mq-grid',field('原因分析',cause),field('整改措施',measures),field('落实及佐证位置',proof)),
    line(button('登记回报，进入复核',()=>run('reply',{cause:cause.value,measures:measures.value,proof:proof.value}),'primary'))));
  }
  if(item.state==='replied'){
   const opinion=input('textarea');
   const error=el('p','mq-warning');
   error.id='mq-review-error';error.hidden=true;error.setAttribute('role','alert');
   opinion.setAttribute('aria-describedby',error.id);
   opinion.addEventListener('input',()=>{
    error.hidden=true;opinion.removeAttribute('aria-invalid');
   });
   async function review(action){
    const value=opinion.value.trim();
    if(value&&Array.from(value).length<=1200){
     try{await run(action,{note:opinion.value});return;}
     catch(e){
      if(e.name==='AbortError'||!opinion.isConnected)throw e;
      error.textContent=e.message;
     }
    }else{
     opinion.setAttribute('aria-invalid','true');
     error.textContent=value?'复核意见不能超过 1200 字':'请填写复核意见';
    }
    error.hidden=false;opinion.focus();error.scrollIntoView({block:'nearest'});
   }
   controls.append(panel(head('复核科室回报'),field('复核意见',opinion),error,line(
    button('退回重新整改',()=>review('redo')),
    button('复核通过并销号',()=>review('verify'),'primary'))));
  }
  show(top,facts,controls.children.length?controls:null,checks);
 }
 return {
  start:async()=>{
   await home();
  },
  state:stateOfVisit,
 };
}
