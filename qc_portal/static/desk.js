'use strict';
const workable=['assigned','accepted','draft','returned'];
const done=['closed','verified','replied','rectify'];
const received=[...done,'submitted'];
const duty={office:['submitted','replied','returned','accepted','draft','rectify'],inspector:workable,department:['rectify']};
const labelFor=r=>r.title===kinds[r.kind]?r.title:r.title+' · '+kinds[r.kind];
const tag=r=>el('span','q-tag qs-'+r.state,states[r.state]);
function monthPicker(view){
  const period=input('month',month);period.setAttribute('aria-label','所属月份');
  period.onchange=guard(async()=>{
    if(!period.value)return;
    month=period.value;await go(view);
  });
  return period;
}
function linkItem(r,options={}){
  return btn(r.ref,()=>showItem(r.id,options),'link');
}
function roleQueue(rows){
  return rows.filter(r=>duty[access()].includes(r.state)&&
    (!office()||!['accepted','draft','returned'].includes(r.state)||r.inspector===session.user.id))
    .sort((a,b)=>duty[access()].indexOf(a.state)-duty[access()].indexOf(b.state)||a.due.localeCompare(b.due));
}
function renderHome(){
  const rows=listing.rows.filter(r=>r.state!=='excluded'),pending=roleQueue(rows),elsewhere=roleQueue(listing.other);
  const isOffice=office();
  const headingText={office:'病历质控工作台',inspector:'我的质控任务',department:'科室整改'}[access()];
  const actions=line(monthPicker('home'),btn('刷新',()=>go()));
  if(isOffice)actions.append(btn('新增任务',()=>go('dispatch'),'primary'));
  const stats={office:[['待审阅',['submitted']],['待核验',['replied']],['待整改',['rectify']],['已办结',['closed','verified']]],
    inspector:[['待接收',['assigned']],['检查中',['accepted','draft']],['退回补充',['returned']],['已提交',received]],
    department:[['待整改',['rectify']],['待核验',['replied']],['已销号',['verified']]]}[access()];
  const totals=block('q-totals',stats.map(([title,group])=>{
    const count=rows.filter(r=>group.includes(r.state)).length;
    const b=btn('',()=>go('cases',{group}),'q-stat');
    b.append(el('span','',title),el('strong','',String(count)));return b;
  }));
  const tasks=section(heading('本月待办',btn('查看全部',()=>go('cases'),'link')));
  if(!pending.length)tasks.append(block('q-empty','本月暂无待处理明细'));
  for(const r of pending.slice(0,7)){
    const task=btn('',()=>showItem(r.id),'q-todo');
    task.append(block('q-stack-sm',el('strong','',labelFor(r)),note(r.dept+' · '+r.ref+(r.event?' · '+r.event:''))),tag(r));
    tasks.append(task);
  }
  if(elsewhere.length)tasks.append(btn('查看其他月份待办（'+elsewhere.length+'）',()=>go('cases',{other:true}),'q-full'));
  const head=block('q-head',el('h1','',headingText),actions);
  if(!isOffice){
    present(headingText,head,totals,section(heading('本月明细',btn('检查台账',()=>go('cases'),'link')),
      caseTable([...pending,...rows.filter(r=>!duty[access()].includes(r.state))].slice(0,40),{})),
      elsewhere.length?btn('其他月份待办（'+elsewhere.length+'）',()=>go('cases',{other:true})):nullContent());return;
  }
  const planRows=Object.entries(kinds).map(([k,title])=>{
    const t=listing.tasks.find(x=>x.kind===k&&x.mode==='monthly');
    const list=t?rows.filter(x=>x.task===t.id):[];
    const submitted=list.filter(x=>received.includes(x.state)).length;
    const progress=el('progress','');progress.value=submitted;progress.max=list.length||1;
    return [el('strong','',title),el('span','q-plan-kind',allKinds.includes(k)?'全查':'比例抽查'),
      !t?note('待安排'):!list.length?'无应查对象':block('q-progress',progress,el('span','',submitted+' / '+list.length)),
      t?t.due.slice(5):'—',t?btn('明细',()=>go('cases',{task:t.id}),'link'):btn('派发',()=>go('dispatch',{kind:k}),'link')];
  });
  const count=listing.tasks.filter(t=>t.mode==='monthly').length;
  const schedule=section(heading('月度检查计划',el('span','q-muted','已安排 '+count+' / 8 项')),
    table(['检查项目','范围','已提交 / 应查明细','截止','操作'],planRows));
  const extras=listing.tasks.filter(t=>t.mode!=='monthly');
  const side=section(heading('其他检查'),line(btn('追加专项',()=>go('dispatch',{mode:'special'})),
    btn('直接抽检',()=>go('dispatch',{mode:'direct'}))),
    ...extras.map(t=>btn(t.title+' · '+modes[t.mode]+' · '+t.due,()=>go('cases',{task:t.id}),'link')));
  const monthly=section(heading('本月汇总',btn('导出月报',async()=>download((await api('summary',{month})).file,'质控月报-'+month),'link')),
    note('按实际入选的明细统计，月度、专项和直接抽检分别列示。'));
  present(headingText,head,totals,block('q-split',block('q-stack',schedule,monthly),block('q-stack',tasks,side)));
}
const nullContent=()=>document.createTextNode('');
function caseTable(rows,opts,selection){
  const department=access()==='department';
  const titles=['住院代号','项目 / 事件','科室','进度','截止日','办理'];
  if(!department)titles.splice(3,0,'质控员');
  if(selection)titles.unshift('选择');
  return table(titles,rows.map(r=>{
    const action=({assigned:access()==='inspector'?'接收':'查看',accepted:'检查',draft:'续填',returned:'补充',
      submitted:office()?'审阅':'查看',rectify:department?'回报':'查看',replied:office()?'核验':'查看'})[r.state]||'查看';
    const row=[linkItem(r,opts),block('q-detail-title',labelFor(r),note(r.stage+' · '+(r.event?r.event+' · ':'')+modes[r.mode]+' · '+r.month)),
      r.dept,line(tag(r),r.grade?el('strong','',r.grade+'级'):null),r.deadline||r.due,btn(action,()=>showItem(r.id,opts),'link')];
    if(!department)row.splice(3,0,r.worker||'—');
    if(selection){
      const c=input('checkbox');c.setAttribute('aria-label','选择 '+r.ref+' '+r.event);
      c.checked=selection.has(r.id);c.disabled=!workable.includes(r.state);
      c.onchange=()=>{if(c.checked)selection.add(r.id);else selection.delete(r.id)};
      row.unshift(c);
    }
    return row;
  }));
}
function renderCases(opts={}){
  const all=opts.other?roleQueue(listing.other):listing.rows;
  const selection=access()==='department'?null:new Set();
  const kind=select({'':'全部项目',...kinds},opts.kind||'');
  const stage=select({'':'全部阶段','运行':'运行','归档':'归档'},opts.stage||'');
  stage.setAttribute('aria-label','病历阶段');
  const state=select({'':opts.group?'当前进度':'全部进度',...states},opts.state||'');
  const worker=select({'':'全部质控员',...Object.fromEntries(all.filter(x=>x.inspector).map(x=>[x.inspector,x.worker]))},opts.worker||'');
  const job=select({'':'全部任务',...Object.fromEntries(all.map(r=>[r.task,'#'+r.task+' '+r.title+' · '+modes[r.mode]]))},opts.task||'');
  const query=input('search',opts.query||'','搜索代号、科室或事件');
  const filters=line(kind,stage,state,job,office()?worker:null,query,btn('重置',()=>go('cases')));
  const output=block('q-stack'),bulk=line();
  let offset=opts.offset||0,results=[];
  function draw(){
    const group=state.value?[state.value]:opts.group;
    results=all.filter(r=>(group?group.includes(r.state):r.state!=='excluded')&&
      (!kind.value||kind.value===r.kind)&&(!job.value||job.value===String(r.task))&&
      (!stage.value||stage.value===r.stage)&&(!worker.value||worker.value===String(r.inspector))&&
      [r.ref,r.dept,r.event,r.title].join(' ').toLowerCase().includes(query.value.trim().toLowerCase()));
    if(offset>=results.length)offset=0;
    const options={other:opts.other,group:opts.group,kind:kind.value,stage:stage.value,state:state.value,task:job.value,worker:worker.value,query:query.value,offset};
    const footer=line(note('共 '+results.length+' 条明细'),
      offset?btn('上一页',()=>{offset-=40;draw()}):null,
      results.length>40?note('第 '+(offset/40+1)+' 页'):null,
      results.length>offset+40?btn('下一页',()=>{offset+=40;draw()}):null);
    output.replaceChildren(caseTable(results.slice(offset,offset+40),options,selection),footer);
  }
  for(const ctl of [kind,stage,state,job,query,worker])ctl.oninput=()=>{
    if(ctl===state)opts.group=null;
    if(selection)selection.clear();offset=0;draw();
  };
  if(access()==='inspector')bulk.append(btn('接收所选',async()=>{
    const items=results.filter(r=>selection.has(r.id)&&r.state==='assigned').map(({id,revision})=>({id,revision}));
    if(!items.length)throw Error('请勾选待接收明细');
    await api('accept_batch',{items});await go('cases',{other:opts.other});say('已接收 '+items.length+' 条明细');
  }));
  if(selection)bulk.append(btn('选本页待查项',()=>{
    selection.clear();for(const r of results.slice(offset,offset+40))if(workable.includes(r.state))selection.add(r.id);draw();
  }),btn('导出派发表',async()=>{
    if(!selection.size)throw Error('请先勾选同一质控员的检查明细');
    download((await api('export',{ids:[...selection]})).file,'病历质控-'+month);
  }),btn('回收 Excel',()=>chooseXlsx(importReview),'primary'));
  const title=opts.other?'其他月份待办':access()==='department'?'整改台账':'检查台账';
  const t=listing.tasks?.find(x=>x.id===Number(job.value));
  const info=t?note(t.title+' · 来源 '+t.settings.source+' · 入选 '+t.selected+' / '+t.population+(t.settings.unit==='case'?' 份病历':' 条明细')):null;
  job.addEventListener('change',()=>{if(info)info.remove()});
  present(title,heading(title,line(opts.other?null:monthPicker('cases'),btn('返回工作台',()=>go()))),
    section(filters,info,bulk,output));
  draw();
}
async function importReview(file,name){
  const preview=await api('preview_excel',{file});
  const ok=preview.every(i=>['ready','same'].includes(i.status))&&preview.some(i=>i.status==='ready');
  const confirmImport=btn('确认送审',async()=>{
    await api('import_excel',{file,preview});
    await go('cases');say('已回收并送审');
  },'primary');
  confirmImport.disabled=!ok;
  present('回收核对',heading('回收核对',btn('返回台账',()=>go('cases'))),section(
    note(name+' · 重复内容跳过，有冲突或缺项时整批不写入。请核对后重新导出。'),
    table(['明细','住院代号','阶段','事件','核对结果'],preview.map(i=>[i.id,i.ref,i.stage,i.event,i.message])),confirmImport));
}
async function showItem(id,opts){
  if(!leave())return;
  const item=await api('detail',{id});
  const owner=session.user.id===item.inspector;
  const editable=owner&&['accepted','draft','returned'].includes(item.state);
  const back=()=>go(opts?'cases':'home',opts);
  const run=async(action,body={})=>{
    await api(action,{...body,id,revision:item.revision});dirty=false;
    if(action==='accept'||action==='draft')await showItem(id,opts);
    else await back();
    say(action==='draft'?'草稿已保存':'已更新');
  };
  const top=block('q-head',line(btn('返回',back),el('h2','',labelFor(item)),tag(item)),note('明细 #'+id+' · 版本 '+item.revision));
  const facts=section(line(el('strong','',item.ref),item.dept,item.stage+'病历',item.event||'',item.worker||'',modes[item.mode],
    '截止 '+(item.deadline||item.due)),item.basis?note('检查依据　'+item.basis):null,
    item.channel?note('来源　'+(item.channel==='excel'?'Excel 回收':'在线检查')):null,
    item.request?el('p','q-callout','整改要求　'+item.request):null,
    item.feedback?el('p','q-callout','医务科意见　'+item.feedback):null);
  const panel=section(heading('办理')),checks=block('q-stack'),layout=block('q-stack',top,facts);
  const review=item.result||{};
  if(review.grade)facts.append(line(el('strong','',review.grade+'级'), '扣分 '+review.deduction,
    '重度缺陷 '+review.heavy.length+' 项', review.heavy.length?'条号 '+review.heavy.join('、'):''));
  if(review.issues?.length)facts.append(el('ul','q-findings',review.issues.map(s=>el('li','',s))));
  layout.append(panel);
  let collect;
  if(access()!=='department'){
    layout.append(checks);
    collect=window.QCForm.mount(checks,item.kind,catalog,review.answers||{},!editable);
  }
  if(editable){
    panel.classList.add('q-actionbar');
    panel.replaceChildren(line(btn('保存草稿',()=>run('draft',{answers:collect()})),
      btn('提交医务科审阅',()=>run('submit',{answers:collect()}),'primary')));
  }else if(item.state==='assigned'&&owner){
    panel.append(btn('接收任务',()=>run('accept'),'primary'));
  }
  if(item.response){
    const reply=JSON.parse(item.response);
    facts.append(heading('科室回报'),...['cause','measures','proof'].map((key,i)=>note(['原因','措施','落实及佐证'][i]+'　'+reply[key])));
  }
  if(office()&&item.mode!=='direct'&&workable.includes(item.state)){
    const candidates=users.filter(u=>u.active&&u.role==='inspector'&&u.id!==item.inspector);
    if(candidates.length){
      const person=select(Object.fromEntries(candidates.map(u=>[u.id,u.name+' · '+u.username])));
      const reason=input('text','','填写改派原因');
      panel.append(line(person,reason,btn('改派',()=>run('reassign',{note:reason.value,inspector:Number(person.value)}))));
    }
  }
  if(office()&&item.state==='submitted'){
    const comments=input('textarea','','退回、下发整改或有缺陷时直接审结，请填写意见');
    const due=input('date',localDay(new Date(Date.now()+7*86400000)));
    panel.append(field('审阅意见或整改要求',comments),line(field('整改期限',due),
      btn('退回质控员补充',()=>run('return',{note:comments.value})),
      btn('审结，无需整改',()=>run('review',{note:comments.value})),
      btn('下发'+item.dept+'整改',()=>run('rectify',{note:comments.value,deadline:due.value}),'primary')));
  }
  if(access()==='department'&&item.state==='rectify'){
    const reply=JSON.parse(item.response||'{}');
    const cause=input('textarea',reply.cause),measures=input('textarea',reply.measures),proof=input('textarea',reply.proof);
    panel.append(field('原因分析',cause),field('整改措施',measures),field('落实情况及佐证位置',proof),
      btn('提交整改回报',()=>run('reply',{cause:cause.value,measures:measures.value,proof:proof.value}),'primary'));
  }
  if(office()&&item.state==='replied'){
    const comments=input('textarea','','填写效果核验意见');
    panel.append(field('复核意见',comments),line(btn('退回重新整改',()=>run('redo',{note:comments.value})),
      btn('核验通过并销号',()=>run('verify',{note:comments.value}),'primary')));
  }
  if(panel.children.length===1&&!editable)panel.remove();
  if(office()){
    const audit=await api('audit',{id}), verbs={publish:'派发',excluded:'未抽中',direct:'直接抽检',accept:'接收',draft:'保存草稿',
      submit:'提交',return:'退回补充',excel:'Excel 回收',review:'审结',rectify:'下发整改',reply:'科室回报',verify:'销号',redo:'退回整改',reassign:'改派'};
    facts.append(el('details','',el('summary','','办理记录 · '+audit.length),
      table(['时间','操作人','操作','备注'],audit.map(a=>[a.at.slice(0,16).replace('T',' '),a.name,verbs[a.action],a.note]))));
  }
  layout.addEventListener('input',()=>{dirty=true});
  present(labelFor(item),layout);
}
