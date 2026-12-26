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
const tag=r=>el('span','mq-tag mq-'+r.state,states[r.state]);
const actionFor=r=>r.state==='returned'?(direct(r)?'补充检查':'重新导出'):actions[r.state]||'查看';
const decision=r=>({yes:'缺陷病历',no:'非缺陷病历'})[r.defect];
const record=r=>r.ref+(r.event?' · '+r.event:'');

export function create(loading){
 const host=block('mq-stack');
 host.id='quality-workspace';
 host.tabIndex=-1;
 loading.replaceWith(host);
 let month=today().slice(0,7),data,dirty=false,busy=false;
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
  data=await call('list',{month:period});month=period;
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
 function metrics(){
  const strip=block('panel mq-metrics');
  for(const [key,label] of Object.entries(queues)){
   const b=button('',()=>ledger({queue:key}),'mq-metric');
   b.append(el('span','',label),strong(data.queues[key].length));strip.append(b);
  }
  return strip;
 }
 // A redraw replaces the opener. Restore only the same record and the same action.
 function recordButton(row,slot,label,back){
  const key=slot+'-'+row.id;
  const trigger=button(label,()=>{
   const top=trigger.getBoundingClientRect().top;
   return detail(row.id,()=>{
    back();
    const target=host.querySelector('[data-mq-origin="'+CSS.escape(key)+'"]');
    if(!target||!active())return;
    target.focus({preventScroll:true});
    target.scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'});
    window.scrollBy(0,target.getBoundingClientRect().top-top);
    revealWorkspaceFocus(target,null,target.closest('tr'));
   });
  },slot==='todo'?'mq-todo':'link');
  trigger.dataset.mqOrigin=key;
  return trigger;
 }
 function dashboard(){
  const period=input('month',month);period.setAttribute('aria-label','检查月份');
  period.onchange=async()=>{try{if(period.value)await home(period.value);else period.value=month}catch(e){period.value=month;toast(e.message)}};
  const plans=data.tasks.filter(t=>t.mode==='monthly');
  const extras=data.tasks.filter(t=>t.mode!=='monthly');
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
    job?button('明细',()=>ledger({task:job.id}),'link'):button('派发',()=>arrange('monthly',key),'link')];
  });
  const schedule=panel(head('月度检查',note('已安排 '+plans.length+' / '+projects.length+' 项')),
   table(['检查项目','范围','送审 / 应查明细','截止','操作'],projects),
   note('临床路径专项待补院内检查表。月度全查以本次核对的名单为准。'));
  const extra=panel(head('临时专项与直抽',button('追加专项',()=>arrange('special'),'link')),
   extras.length?table(['检查任务','类型','送审 / 应查明细','操作'],extras.map(t=>[t.title,modes[t.mode],progress(t),
    button('明细',()=>ledger({task:t.id}),'link')])):note('临时专项、医务科直抽单独安排，不占用月度计划。'));
  const rows=[...data.other,...data.rows];
  const inbox=new Set(['verify','review','check'].flatMap(k=>[...data.queues[k],...data.otherQueues[k]]));
  const current=rows.filter(r=>inbox.has(r.id)).sort((a,b)=>due(a).localeCompare(due(b))||a.id-b.id);
  const todos=panel(head('医务科待办',button('全部 '+current.length,()=>ledger({queue:'todo'}),'link')),
   note('直抽、审阅和复核，含其他月份。'));
  for(const r of current.slice(0,5)){
   const b=recordButton(r,'todo','',dashboard);
   b.append(block('mq-caption',strong(titles[r.kind]+' · '+r.ref),note(r.dept+' · '+due(r)+' 前')),tag(r));
   todos.append(b);
  }
  if(!current.length)todos.append(note('暂无待办。可安排月度检查，或直接抽检。'));
  if(data.other.length)todos.append(button('其他月份未结 · '+data.other.length+' 条',()=>ledger({queue:'other'}),'link'));
  const transfer=panel(head('线下交接'),note('派发后按人导出，回收时逐项核对。系统不会自动发送。'),
   line(button('导出派发表',()=>ledger({queue:'pending'})),button('回收 Excel',()=>receive(dashboard))));
  show(metrics(),block('mq-split-page',stack(schedule,extra),stack(todos,transfer)));
  $('#actions').append(period,button('检查台账',()=>ledger()),button('导出月报',async()=>download(await call('summary',{month}),month+'病历质控月报')),
   button('直接抽检',()=>arrange('direct')),button('派发检查',()=>arrange(),'primary'));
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
 function ledger(opts={}){
  const {queue='',task='',text='',kind='',who='',offset=0}=opts;
  const all=[...data.rows,...data.other];
  const queueOptions={'':'本月全部',...queues,other:'其他月份未结',todo:'医务科待办（含跨月）'};
  const filter=select(queueOptions,queue,'办理进度');
  const tasks=select({'':'全部任务',...Object.fromEntries(all.map(r=>[r.task,'#'+r.task+' '+r.title]))},task,'所属任务');
  const project=select({'':'全部项目',...titles},kind,'检查项目');
  const worker=select({'':'全部人员',...Object.fromEntries(all.filter(r=>r.inspector).map(r=>[r.inspector,r.worker]))},who,'受派人员');
  const query=input('search',text,'代号、科室、事件');query.setAttribute('aria-label','筛选明细');
  const result=stack();
  let start=offset;
  const curr=()=>({queue:filter.value,task:tasks.value,kind:project.value,who:worker.value,text:query.value,offset:start});
  const back=()=>ledger(curr());
  function draw(){
   const opts=curr();
   let source=data.rows;
   if(opts.queue==='other')source=data.other;
   else if(opts.queue==='todo'){
    const ids=new Set(['check','review','verify'].flatMap(k=>[...data.queues[k],...data.otherQueues[k]]));
    source=all.filter(r=>ids.has(r.id));
   }else if(opts.queue){
    const ids=new Set(data.queues[opts.queue]);source=source.filter(r=>ids.has(r.id));
   }
   const list=source.filter(r=>(!opts.task||String(r.task)===opts.task)&&(!opts.kind||r.kind===opts.kind)&&
    (!opts.who||r.inspector===opts.who)&&[r.ref,r.dept,r.event,r.title,r.worker].join(' ').toLowerCase().includes(opts.text.trim().toLowerCase()))
    .sort((a,b)=>b.task-a.task||a.id-b.id);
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
   if(start>=list.length)start=0;
   const items=list.slice(start,start+40).map(r=>[
    recordButton(r,'ref',r.ref,back),block('mq-caption',strong(titles[r.kind]),note(r.stage+' · '+(r.event||modes[r.mode]))),
    r.dept,r.worker||'—',line(tag(r),r.grade?r.grade+'级':ready(r)?null:decision(r)),due(r),
    recordButton(r,'action',actionFor(r),back)]);
   result.replaceChildren(...(out.length?[stack(strong('按人导出派发表'),note('包含同份病历的全部待回收事件，每表最多 100 条明细。'),line(...out))]:[]),
    items.length?table(['病历代号','项目 / 事件','科室','检查人','进度','期限','操作'],items):note('没有符合条件的明细。'),
    split(note('共 '+list.length+' 条明细'),line(start?button('上一页',()=>{start-=40;draw()}):null,
     start+40<list.length?button('下一页',()=>{start+=40;draw()}):null)));
  }
  for(const ctl of [filter,tasks,project,worker,query])ctl.oninput=()=>{start=0;draw()};
  const current=data.tasks.find(t=>String(t.id)===String(task));
  show(split(button('‹ 返回检查安排',dashboard,'link'),button('回收 Excel',()=>receive(back),'primary')),
   panel(head('检查台账',note(month)),current&&!current.population?note(current.title+' · 零申报'):null,
    line(filter,tasks,project,worker,query,button('重置',()=>ledger(),'quiet')),result));
  draw();
 }
 const sourceForTask=r=>(r.month===month?data.rows:data.other).filter(x=>x.task===r.task);
 async function exportBook(r,ids){
  download(await call('export',{ids}),r.month+'-病历质控-任务'+r.task+'-明细'+ids[0]);
 }

 async function detail(id,back){
  const item=await call('detail',{id});
  const group=sourceForTask(item).filter(ready).sort((a,b)=>a.id-b.id);
  const events=group.filter(r=>r.ref===item.ref);
  const editable=ready(item)&&direct(item);
  const leave=()=>{if(canLeave())back()};
  const top=split(button('‹ 返回',leave,'link'),line(note(item.month+' · '+modes[item.mode]+' #'+item.task),tag(item)));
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
  if(item.feedback)facts.append(warning('处理意见　'+item.feedback));
  if(item.request)facts.append(warning('整改要求　'+item.request));
  if(item.response){
   const rep=JSON.parse(item.response);
   facts.append(strong('科室回报 · 医务科登记'),note('原因　'+rep.cause),note('措施　'+rep.measures),note('落实及佐证　'+rep.proof));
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
     await detail(target.id,back);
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
     await detail(target.id,back);toast('上一份已送审，已进入 '+target.ref);
    }else{
     show(panel(head('本批已全部送审'),note('可逐份审阅，按需要下发整改。'),
      line(button('返回检查安排',dashboard),button('审阅本批',async()=>{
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
   await load();
   if(['rectify','reply','redo'].includes(action))await detail(id,back);
   else back();
   toast(verbs[action]+'已保存');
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
   controls.append(panel(head('复核科室回报'),field('复核意见',opinion),line(
    button('退回重新整改',()=>run('redo',{note:opinion.value})),
    button('复核通过并销号',()=>run('verify',{note:opinion.value}),'primary'))));
  }
  show(top,facts,controls.children.length?controls:null,checks);
 }
 return {
  start:async()=>{
   $('#breadcrumb').textContent='医疗质量与安全 / 医务科';
   await home();
  },
  state:stateOfVisit,
 };
}
