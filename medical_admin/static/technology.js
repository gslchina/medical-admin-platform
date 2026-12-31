// Medical administration only. Module state belongs to one page visit and is cleared on lock.
const labels={catalog:'全院目录',project:'分科开展',evaluation:'跟踪评价',achievement:'成果申报',
 authorization:'逐项授权',annual:'年度汇总'};
const captions={catalog:'登记技术',project:'登记申报',evaluation:'登记评价',achievement:'登记成果',authorization:'登记授权'};
const columns={
 catalog:['编号','技术名称','类别','目录状态','开展科室','操作'],
 project:['技术及科室','负责人','技术 / 伦理','开展状态','下一步','下次评价','操作'],
 evaluation:['技术及科室','评价日期','结果','下次评价','依据文号','操作'],
 achievement:['申报成果','技术及科室','申报日期','结果','操作'],
 authorization:['授权人员','技术及科室','范围及级别','决定','生效及截止','回看日状态','操作'],
};
const annual=[
 ['catalog','申报技术','catalog','同一技术跨科只计一次'],
 ['projects','分科申报','project','按申报日期'],
 ['admitted','准入','project','按准入决定日期'],
 ['first','首次开展','project','按首例日期'],
 ['filed','完成备案','project','按备案日期'],
 ['evaluations','跟踪评价','evaluation','按评价日期'],
 ['achievements','成果申报','achievement','按成果申报日期'],
 ['authorizations','授权及变更','authorization','含复核和终止，按生效日期'],
];
const metrics=[['pending','待办项目','project','项'],['catalog','全院技术','catalog','项'],
 ['project','分科项目','project','项'],['active','有效授权','authorization','条']];
const formFields={
 catalog:[['目录信息','code','name','category','status']],
 project:[['申报资料','technology','department','owner','applied','status','reference','office','training'],
  ['两项审查','technical','technical_on','ethics','ethics_on'],
  ['准入与开展','admission','admitted','first','due','filing','filed']],
 evaluation:[['跟踪评价','project','date','result','due','reference']],
 achievement:[['成果申报','project','name','date','result','reference']],
 authorization:[['逐项授权','project','person','decision','grade','scope','reference','effective','until','training']],
};
const names={name:'名称',code:'目录编号',category:'类别',status:'状态',technology:'目录技术',department:'申报科室',
 owner:'负责人',applied:'申报日期',reference:'依据文号',technical:'技术审查',technical_on:'技术审查日期',
 ethics:'伦理审查',ethics_on:'伦理审查日期',admission:'准入决定',admitted:'决定日期',first:'首例日期',
 filing:'备案状态',filed:'备案日期',due:'下次评价日期',training:'关联培训任务',office:'关联办公事项',
 project:'分科项目',date:'登记日期',result:'结果',person:'人员',decision:'授权决定',grade:'手术级别',
 scope:'授权范围',effective:'生效日期',until:'有效期至'};
const dates=new Set(['applied','technical_on','ethics_on','admitted','first','due','filed','date','effective','until']);
const required=new Set(['name','code','technology','department','owner','applied','project','person','date','scope','effective']);
const identity=new Set(['code','category','technology','department','project']);
const opts=(pairs,value)=>pairs.map(([key,title])=>`<option value="${esc(key)}" ${key===value?'selected':''}>${esc(title)}</option>`).join('');
const btn=(cmd,title,id='',style='link',label='')=>
 `<button type="button" class="${style}" data-mt="${cmd}" data-key="${esc(id)}"${label?' aria-label="'+esc(label)+'"':''}>${esc(title)}</button>`;
const cell=value=>`<td>${value}</td>`;
const sub=(main,detail)=>`<strong>${esc(main||'—')}</strong><span class="subtext">${esc(detail||'')}</span>`;
const lookup=(rows,id)=>rows.find(row=>row.id===id);
const statusTone=s=>['待审','待定','待补正','补正','待复核','暂停','整改'].includes(s)?'amber':
 ['通过','在用','开展中','准入','获批','有效','继续开展'].includes(s)?'':s==='筹备'||s==='已申报'?'blue':'gray';
function table(headings, rows){
 return `<div class="table-wrap" tabindex="0" aria-label="台账明细"><table class="mt-table"><thead><tr>${headings.map(h=>`<th scope="col">${esc(h)}</th>`).join('')}</tr></thead>
 <tbody>${rows.map(row=>`<tr>${row.map(cell).join('')}</tr>`).join('')}</tbody></table></div>`;
}
function exportAnnual(data){
 const safe=value=>'"'+String(value).replace(/^\s*[=+@-]/,"'$&").replaceAll('"','""')+'"';
 const rows=[['年度','统计项','数量','说明'],...annual.map(([key,label,,note])=>[data.year,label,data.annual[key].count,note])];
 const csv=rows.map(row=>row.map(safe).join(',')).join('\r\n');
 const a=document.createElement('a');
 a.download=data.year+'-医疗技术年度汇总.csv';
 a.href=URL.createObjectURL(new Blob(['\ufeff'+csv],{type:'text/csv;charset=utf-8'}));
 a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}

export async function render(){
 const host=document.createElement('div');
 host.id='technology-workspace';
 $('#content').replaceChildren(host);
 $('#breadcrumb').textContent='医政管理 / 医疗技术管理';
 let data,sequence=0,tab='project',metric='',annualKey='',query='',department='',status='',busy=false;
 const off=()=>!host.isConnected||workstationLocked||page!=='technology';
 const projectOf=r=>r.project?lookup(data.project,r.project):r;
 const techOf=r=>lookup(data.catalog,projectOf(r)?.technology||r.id);
 const dep=id=>lookup(data.departments,id)?.name||'原科室';
 const person=id=>lookup(data.people,id);
 function repeated(rows,key){
  const seen=new Set(),duplicates=new Set();
  for(const row of rows){
   const value=key(row);
   if(seen.has(value))duplicates.add(value);
   seen.add(value);
  }
  return duplicates;
 }
 const who=id=>person(id)?person(id).name+' · '+person(id).number:'原人员';
 const projectTitle=p=>techOf(p).name+' · '+dep(p.department);
 const projectLabel=r=>sub(techOf(r).name,dep(projectOf(r).department));
 const active=r=>data.kpis.active.ids.includes(r.id);
 const authStatus=r=>active(r)?'有效':r.effective>data.on?'未生效':r.decision==='终止'?'终止':r.until&&r.until<data.on?'已到期':'已变更';
 function clearFilters(){
  query=department=status=annualKey=metric='';
 }
 function switchTab(target,kpi='',yearKey=''){
  clearFilters();tab=target;metric=kpi;annualKey=yearKey;layout();
 }
 async function load(on='',year=''){
  const turn=++sequence;
  host.setAttribute('aria-busy','true');
  try{
   const next=await api('/api/technology?'+new URLSearchParams({on,year}));
   if(off()||turn!==sequence)return;
   data=next;
   data.sameNames=repeated(data.people,p=>p.name);
   data.taskNumbers=trainingTaskNumbers(data.training);
   layout();
  }catch(error){
   if(off()||turn!==sequence)return;
   $('#actions').replaceChildren();
   host.innerHTML=empty('医疗技术台账暂未载入',error.message,btn('retry','重新加载'));
  }finally{if(turn===sequence)host.removeAttribute('aria-busy');}
 }
 function layout(){
  const scopeHint=tab==='authorization'?' aria-describedby="mt-auth-scope"':'';
  const historyDate=`<label>授权回看日 <input type="date" id="mt-on" value="${esc(data.on)}"></label>`;
  $('#actions').innerHTML=btn('new-catalog','登记技术','','quiet')+btn('new-project','＋ 登记申报','','primary');
  $('#actions').querySelectorAll('[data-mt]').forEach(b=>{b.onclick=event=>{if(!off())handle(event);};});
  const panels=metrics.map(([key,label,,unit])=>`<button type="button" data-mt="metric" data-key="${key}" aria-pressed="${metric===key}">
   <span>${label}</span><span><strong>${data.kpis[key].count}</strong> ${unit}</span>
   <small>${key==='pending'?`评价逾期 ${data.kpis.overdue.count} 项`:key==='active'?esc(data.on):key==='catalog'?'跨科去重':'按技术与科室'}</small></button>`).join('');
  const tabs=Object.entries(labels).sort(([a],[b])=>Number(b==='project')-Number(a==='project')).map(([key,label])=>
   `<button type="button" class="${tab===key?'active':''}" aria-pressed="${tab===key}" data-mt="tab" data-key="${key}">${label}</button>`).join('');
  host.innerHTML=`<section class="panel mt-metrics" aria-label="医疗技术概况">${panels}</section>
   <section class="panel mt-ledger">
    <nav class="tabs mt-tabs" aria-label="医疗技术台账">${tabs}</nav>
    ${tab==='annual'?`<div class="toolbar"><label>汇总年度 <input type="number" min="1" max="9999" id="mt-year" value="${esc(data.year)}"></label>
     ${btn('export','导出年度汇总','','quiet')}</div>`:`<div class="toolbar mt-filters">
     <input type="search" class="search" id="mt-query"${scopeHint} aria-label="搜索技术、编号、科室或人员" placeholder="技术、编号、科室或人员" value="${esc(query)}">
     <select id="mt-department"${scopeHint} aria-label="按科室筛选">${opts([['','全部科室'],...data.departments.map(d=>[d.id,d.name])],department)}</select>
     <select id="mt-status" aria-label="按状态筛选">${opts([['','全部状态'],...statusOptions().map(s=>[s,s])],status)}</select>
     ${tab==='authorization'?historyDate:''}
     ${['evaluation','achievement','authorization'].includes(tab)?btn('new-'+tab,captions[tab],'','quiet'):''}</div>`}
    <div id="mt-summary" role="status"></div><div id="mt-content"></div>
   </section>`;
  if(tab==='annual'){
   $('#mt-year').onchange=e=>{if(e.target.value&&e.target.reportValidity())load(data.on,e.target.value.padStart(4,'0'));};
  }else{
   $('#mt-query').oninput=e=>{query=e.target.value;draw();};
   $('#mt-department').onchange=e=>{department=e.target.value;draw();};
   $('#mt-status').onchange=e=>{status=e.target.value;draw();};
   if($('#mt-on'))$('#mt-on').onchange=e=>{if(e.target.value)load(e.target.value,data.year);};
  }
  draw();
 }
 function statusOptions(){
  if(tab==='authorization')return ['有效','未生效','终止','已到期','已变更'];
  const c=data.choices[tab];
  return tab==='project'?[...c.status,'有待办','评价逾期',...c.admission]:c.status||c.result;
 }
 function matching(){
  const scope=annualKey?data.annual[annualKey]:metric?data.kpis[metric]:null;
  const ids=scope?new Set(scope.ids):null;
  const rows=data[tab].filter(r=>{
   if(ids&&!ids.has(r.id))return false;
   const p=projectOf(r),tech=techOf(r);
   if(department&&(tab==='catalog'?!data.project.some(pr=>pr.technology===r.id&&pr.department===department):p.department!==department))return false;
   const states=tab==='authorization'?[authStatus(r)]:[r.status,r.result,r.admission,...(r.issues||[]),r.issues?.length?'有待办':''];
   if(status&&!states.includes(status))return false;
   const haystack=[r.name,tech.name,tech.code,r.reference,r.scope,r.person&&who(r.person),p.owner&&who(p.owner),p.department&&dep(p.department)];
   return haystack.join(' ').toLowerCase().includes(query.trim().toLowerCase());
  });
  if(tab==='project')rows.sort((a,b)=>Number(b.issues.length>0)-Number(a.issues.length>0)||
    (a.next_due||'9999-12-31').localeCompare(b.next_due||'9999-12-31'));
  if(['authorization','achievement','evaluation'].includes(tab))rows.sort((a,b)=>(b.date||b.effective).localeCompare(a.date||a.effective));
  return rows;
 }
 function rowCells(r){
  const label=tab==='authorization'?'查看 '+who(r.person)+' · '+projectTitle(projectOf(r)):'';
  const view=btn('view-'+tab,'查看',r.id,'link',label);
  if(tab==='catalog')return [esc(r.code),esc(r.name),esc(r.category),badge(r.status,statusTone(r.status)),
   String(data.project.filter(p=>p.technology===r.id).length),view];
  if(tab==='project'){
   const issues=r.issues;
   const next=issues.length?`<span class="mt-attention">${esc(issues[0])}${issues.length>1?' 等 '+issues.length+' 项':''}</span>`:'暂无待办';
   const owner=person(r.owner);
   const sameName=owner?.number&&data.sameNames.has(owner.name);
   return [projectLabel(r),sameName?sub(owner.name,owner.number):esc(owner?.name||'原人员'),esc(r.technical)+' / '+esc(r.ethics),
    badge(r.status,statusTone(r.status)),next,esc(r.next_due||'—'),view];
  }
  if(tab==='authorization'){
   const state=authStatus(r);
   return [sub(person(r.person)?.name,person(r.person)?.number),projectLabel(r),sub(r.scope,r.grade),
    esc(r.decision),sub(r.effective,r.until||'未设截止'),badge(state,statusTone(state)),view];
  }
  if(tab==='evaluation')return [projectLabel(r),esc(r.date),badge(r.result,statusTone(r.result)),esc(r.due||'—'),esc(r.reference||'—'),view];
  return [esc(r.name),projectLabel(r),esc(r.date),badge(r.result,statusTone(r.result)),view];
 }
 function draw(){
  const summary=$('#mt-summary'),content=$('#mt-content');
  if(tab==='annual'){
   summary.textContent=data.year+' 年 · 按各项业务日期归入年度，点击数字查看明细';
   content.innerHTML=table(['统计项','数量','日期与计数规则'],annual.map(([key,label,,note])=>
    [label,btn('annual',String(data.annual[key].count),key),note]));
   return;
  }
  const rows=matching(),prefix=annualKey?data.year+' 年 · '+annual.find(a=>a[0]===annualKey)[1]:metrics.find(m=>m[0]===metric)?.[1]||'';
  summary.innerHTML=`<span>${esc(prefix||labels[tab])}　${rows.length} 条</span>
   ${prefix||query||department||status?btn('reset','清除筛选'):''}${annualKey?btn('tab','返回年度汇总','annual'):''}
   ${tab==='project'&&data.kpis.overdue.count?btn('overdue','仅看评价逾期'):''}
   ${tab==='authorization'?'<span id="mt-auth-scope">可搜索被授权人和项目负责人，按项目科室筛选。</span>':''}`;
  const first=!data.catalog.length?'catalog':!data.project.length&&tab!=='catalog'?'project':tab;
  content.innerHTML=rows.length?table(columns[tab],rows.map(rowCells)):
   data[tab].length?empty('没有匹配的记录','可更换查找条件或查看全部。',btn('reset','查看全部')):
   empty('还没有'+labels[tab]+'记录',first==='catalog'?'先在全院目录登记技术，再按科室登记申报。':'只登记院内管理节点，不录入患者或诊疗资料。',btn('new-'+first,captions[first],'','primary'));
  const ledger=content.querySelector('.mt-table');
  if(ledger&&(tab==='project'||tab==='authorization')){
   const grant=tab==='authorization';
   ledger.classList.add(grant?'mt-grants':'mt-projects');
   prepareLedger(ledger,grant?2:1);
  }
 }

 function choices(kind,key,entry){
  const blank=['','请选择'];
  let options;
  if(key==='technology')options=data.catalog.map(r=>[r.id,r.code+' · '+r.name]);
  if(key==='department')options=data.departments.map(r=>[r.id,r.name+(r.status==='启用'?'':' · '+r.status)]);
  if(key==='owner'||key==='person')options=data.people.map(r=>[r.id,who(r.id)+' · '+dep(r.department)]);
  if(key==='office')options=data.office.map(r=>[r.id,r.title+' · '+r.id.slice(-6)]);
  if(key==='training')options=data.training.map(({id,title})=>[id,title+' · '+data.taskNumbers.get(id)]);
  if(key==='project')options=data.project.map(r=>[r.id,projectTitle(r)]);
  if(options){
   if(entry[key]&&!options.some(([id])=>id===entry[key]))options.unshift([entry[key],'原记录不可用 · 保留原关联']);
   return [blank,...options];
  }
  return data.choices[kind][key]?.map(v=>[v,v||'不适用']);
 }
 const fieldLabel=(kind,k)=>k==='date'?(kind==='achievement'?'成果申报日期':'评价日期'):
  k==='due'&&kind==='project'?'项目预定评价日':
  k==='name'?(kind==='catalog'?'技术名称':'成果名称'):names[k];
 function display(kind,key,value,entry){
  if(!value)return '—';
  return choices(kind,key,entry)?.find(([v])=>v===value)?.[1]||value;
 }
 function field(kind,key,entry,editing){
  const options=choices(kind,key,entry);
  const attrs=`name="${key}" ${required.has(key)?'required':''} ${editing&&identity.has(key)?'disabled':''}`;
  const label=fieldLabel(kind,key);
  const control=options?`<select ${attrs}>${opts(options,entry[key])}</select>`:
   `<input ${attrs} type="${dates.has(key)?'date':'text'}" maxlength="160" value="${esc(entry[key])}">`;
  return `<label class="field"><span>${label}${required.has(key)?' *':''}</span>${control}</label>`;
 }
 function drawer(title,html){
  utility(title,`<div class="ledger-drawer mt-drawer">${html}</div>`);
  $('#utility-content').scrollTop=0;
  $('#utility-title').tabIndex=-1;
  $('#utility-title').focus({preventScroll:true});
  $('.mt-drawer').onclick=handle;
 }
 function details(kind,entry){
  const pair=(label,value)=>`<dt>${label}</dt><dd>${esc(value)}</dd>`;
  const keys=formFields[kind].flatMap(([, ...fields])=>fields);
  return `<dl class="mt-details">${keys.map(key=>{
   const recorded=pair(fieldLabel(kind,key),display(kind,key,entry[key],entry));
   // Only the live project has next_due. Revision snapshots keep the dates as entered.
   if(kind!=='project'||key!=='due'||!('next_due' in entry))return recorded;
   const current=pair(names.due,entry.next_due||'—');
   return entry.due && entry.due!==entry.next_due ? current+recorded : current;
  }).join('')}</dl>`;
 }
 function show(kind,key){
  const r=lookup(data[kind],key),title=kind==='catalog'?r.name:projectTitle(projectOf(r));
  const history=data.history[key];
  let related='',actions='';
  const links=(type,records,label)=>records.map(item=>btn('view-'+type,label(item),item.id)).join('');
  const group=(heading,body)=>body?`<section class="mt-related"><h4>${heading}</h4>${body}</section>`:'';
  if(kind==='catalog'){
   related=group('分科开展',links('project',data.project.filter(p=>p.technology===key),p=>dep(p.department)+' · '+p.status));
   actions=btn('for-project','新增分科申报',key,'quiet');
  }else if(kind==='project'){
   if(r.issues.length)related=`<p class="mt-attention">${r.issues.map(esc).join('　')}</p>`;
   for(const type of ['evaluation','achievement','authorization']){
    const rows=data[type].filter(item=>item.project===key).reverse();
    related+=group(labels[type],links(type,rows,item=>type==='authorization'?
      who(item.person)+' · '+item.effective+' '+item.decision+' '+item.scope:(item.name||'')+' '+item.date+' · '+item.result));
    actions+=btn('for-'+type,captions[type],key,'quiet');
   }
  }else{
   related=group('分科项目',btn('view-project',title,r.project));
  }
  if(kind==='authorization'){
   const list=data.authorization.filter(a=>a.person===r.person&&a.project===r.project);
   related+=group('本项目授权历史',links('authorization',list,a=>
    [a.effective,a.decision,a.scope,a.grade,authStatus(a)].filter(Boolean).join(' · ')));
   if(list.at(-1).id===r.id)actions=btn('renew',r.decision==='终止'?'重新授权':'追加授权决定',key,'primary');
  }else actions+=btn('edit-'+kind,'修改记录',key,'primary');
  const revisions=history.length>1?`<details><summary>历次登记（${history.length}）</summary>${history.slice().reverse().map(h=>
   `<h4>${esc(h.created)}</h4>${details(kind,h.entry)}`).join('')}</details>`:'';
  drawer(title,`<h3>${labels[kind]}</h3>${details(kind,r)}${related}${revisions}
   <p class="small">登记时间　${esc(r.updated)}</p><div class="dialog-foot">${actions}</div>`);
 }
 function edit(kind,key='',defaults={}){
  if(kind!=='catalog'&&!data.catalog.length){toast('请先登记全院技术');kind='catalog';key='';}
  if(!['catalog','project'].includes(kind)&&!data.project.length){toast('请先登记分科项目');kind='project';key='';}
  const old=key?lookup(data[kind],key):null;
  const entry=old||{applied:data.today,date:data.today,effective:data.today,...defaults};
  drawer(old?'修改'+labels[kind]:captions[kind],`<form id="mt-form" autocomplete="off">
    <p class="small">仅登记已作出的管理决定。请勿填写患者信息、病历或敏感原档。</p>
    ${kind==='project'?'<p class="small">已有跟踪评价时，台账和提醒取截至今天最近一次评价填写的下次日期。留空时不沿用项目预定评价日。</p>':''}
    ${formFields[kind].map(([title,...keys])=>`<fieldset><legend>${title}</legend>
     <div class="training-grid">${keys.map(k=>field(kind,k,entry,!!old)).join('')}</div></fieldset>`).join('')}
    ${kind==='authorization'?'<p class="small">每人、每项、每个生效日登记一条。变更与终止均保留原记录。</p>':''}
    ${!data.enabled?'<p class="small">首次保存前将在本机自动创建完整备份。</p>':''}
    <p role="alert" class="form-error" id="mt-error"></p>
    <section id="mt-preview" hidden></section>
    <div class="dialog-foot"><button type="button" data-mt="cancel">取消</button>
     <button type="submit" class="primary" id="mt-submit">核对内容</button></div></form>`);
  const form=$('#mt-form'),preview=$('#mt-preview'),submit=$('#mt-submit'),error=$('#mt-error');
  let staged='';
  function adjust(){
   const controls=form.elements;
   if(kind==='authorization'){
    const project=lookup(data.project,controls.project.value);
    const surgery=project&&techOf(project).category==='分级手术';
    controls.grade.required=!!surgery;
    controls.grade.disabled=!surgery;
    if(!surgery)controls.grade.value='';
   }
  }
  function reset(){
   adjust();staged='';preview.hidden=true;preview.replaceChildren();
   submit.textContent='核对内容';error.textContent='';
  }
  adjust();
  form.oninput=reset;
  form.onchange=reset;
  form.onsubmit=async event=>{
   event.preventDefault();
   if(busy||off()||!form.reportValidity())return;
   const payload=Object.fromEntries(formFields[kind].flatMap(([, ...keys])=>keys).map(k=>[k,form.elements[k].value.trim()]));
   const version=JSON.stringify(payload);
   if(staged!==version){
    staged=version;
    const changed=Object.keys(payload).filter(k=>!old||payload[k]!==old[k]);
    if(!changed.length){error.textContent='未修改任何字段';staged='';return;}
    preview.hidden=false;
    preview.innerHTML=`<h4>保存前核对</h4><dl class="mt-details">${changed.map(k=>
     `<dt>${fieldLabel(kind,k)}</dt><dd>${old?esc(display(kind,k,old[k],old))+' → ':''}${esc(display(kind,k,payload[k],payload))}</dd>`).join('')}</dl>`;
    submit.textContent='确认保存';preview.scrollIntoView({block:'start'});submit.focus({preventScroll:true});return;
   }
   busy=true;submit.disabled=true;
   try{
    const saved=await api('/api/technology',{revision:data.revision,action:kind,id:key,entry:payload});
    if(off()||!form.isConnected)return;
    $('#utility').appDirty=false;$('#utility').close();
    tab=kind;clearFilters();await load(data.on,data.year);
    if(off())return;
    toast(saved.before_migration?'已保存，首次登记前已备份':'登记已保存');
    const button=host.querySelector('[data-key="'+CSS.escape(saved.id)+'"]');
    if(button){button.focus();button.scrollIntoView({block:'nearest'});}
   }catch(e){
    if(!off()&&form.isConnected){
     error.textContent=e.message;
     error.scrollIntoView({block:'nearest'});
     if(e.status===409||!e.status){error.insertAdjacentHTML('beforeend',btn('reload','重新载入并核对'));staged='';}
    }
   }finally{submit.disabled=false;busy=false;}
  };
 }
 function handle(event){
  const b=event.target.closest('[data-mt]');
  if(!b||busy||off())return;
  const {mt:cmd,key}=b.dataset;
  if(cmd==='cancel'||cmd==='reload'){
   requestDialogDismiss($('#utility'));
   if(cmd==='reload'&&!$('#utility').open)load(data.on,data.year);
   return;
  }
  if(cmd==='retry'){load();return;}
  if(cmd==='metric'){
   const target=metrics.find(([k])=>k===key)[2];
   switchTab(target,metric===key?'':key);
   host.querySelector('[data-key="'+key+'"]').focus({preventScroll:true});
   return;
  }
  if(cmd==='overdue'){switchTab('project','overdue');return;}
  if(cmd==='tab'){switchTab(key);host.querySelector('[data-mt=tab][data-key="'+key+'"]').focus({preventScroll:true});return;}
  if(cmd==='annual'){switchTab(annual.find(a=>a[0]===key)[2],'',key);return;}
  if(cmd==='reset'){switchTab(tab);$('#mt-query')?.focus();return;}
  if(cmd==='export'){exportAnnual(data);return;}
  if(cmd==='renew'){
   const a=lookup(data.authorization,key);
   edit('authorization','',{project:a.project,person:a.person,scope:a.scope,grade:a.grade,
    decision:a.decision==='终止'?'授权':'复核',training:a.training});
   return;
  }
  const [op,kind]=cmd.split('-');
  if(op==='new')edit(kind);
  else if(op==='view')show(kind,key);
  else if(op==='edit')edit(kind,key);
  else if(op==='for')edit(kind,'',kind==='project'?{technology:key}:{project:key});
 }
 host.onclick=handle;
 workstationRequests.signal.addEventListener('abort',()=>{data=null;query=department=status='';sequence++;},{once:true});
 await load();
}
