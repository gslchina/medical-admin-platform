/* Local office work items, attachments, and calendar. */
function officeDateShift(value,days){
 const shifted=new Date(value+'T12:00:00Z');
 shifted.setUTCDate(shifted.getUTCDate()+days);
 return shifted.toISOString().slice(0,10);
}

// The source and all draft state live in this authenticated page only.
const OfficeTrip=(()=>{
 const destinations={consultations:'#consultations',training:'#people/training',ward:'#beds/workspace'};
 let trip=null;
 function open(row){
  if(!row?.related||!Object.hasOwn(destinations,row.related.kind))return;
  const {kind,key}=row.related;
  trip={id:row.id,kind,key,source:location.hash,target:destinations[kind],scroll:window.scrollY,arrived:false};
  go(trip.target.slice(1));
 }
 function guard(route){
  if(!trip||route===trip.target)return true;
  const dialog=topAppDialog();
  if(dialog){
   requestDialogDismiss(dialog);
   if(dialog.open){history.replaceState(null,'',trip.target);return false;}
  }
  if(route!==trip.source)trip=null;
  return true;
 }
 function destination(kind){
  return trip&&!trip.arrived&&trip.kind===kind&&trip.target===location.hash?trip.key:'';
 }
 function arrive(){if(trip)trip.arrived=true;}
 function back(){
  if(!trip||workstationLocked)return;
  const dialog=topAppDialog();
  if(dialog)requestDialogDismiss(dialog);
  if(!dialog?.open)go(trip.source.slice(1));
 }
 function link(){
  if(!trip||trip.target!==location.hash)return;
  const button=document.createElement('button');
  button.type='button';button.className='link return-office';button.textContent='← 返回办理';
  button.onclick=back;
  $('#breadcrumb').replaceChildren(button);
 }
 function inDrawer(){
  const dialog=$('#utility');
  if(!trip||!dialog.open||trip.target!==location.hash)return;
  const button=document.createElement('button');
  button.type='button';button.className='link return-office';button.textContent='← 返回办理';
  button.onclick=back;
  $('#utility-content .utility-body')?.prepend(button);
 }
 function restore(){
  if(!trip||trip.source!==location.hash)return;
  const {id,scroll}=trip;
  trip=null;
  requestAnimationFrame(()=>{
   if(workstationLocked||page!=='office')return;
   const button=$('[data-office="related"][data-id="'+CSS.escape(id)+'"]');
   if(!button){toast('原事项已变更或不在当前筛选中');$('#office-search')?.focus();return;}
   button.focus({preventScroll:true});
   window.scrollTo(0,scroll);
   const rect=button.getBoundingClientRect();
   if(rect.top<0||rect.bottom>innerHeight)button.scrollIntoView({block:'center'});
  });
 }
 return {open,guard,destination,arrive,link,inDrawer,restore,clear:()=>{trip=null;}};
})();

// 筛选可能隐藏另一条同号任务。按全部可关联任务判重，保存和跳转仍用原编号。
function trainingTaskNumbers(tasks){
 const counts=new Map();
 for(const {id} of tasks){
  const suffix=id.slice(-6).toLowerCase();
  counts.set(suffix,(counts.get(suffix)||0)+1);
 }
 return new Map(tasks.map(({id})=>{
  const suffix=id.slice(-6);
  return [id,counts.get(suffix.toLowerCase())>1?id:suffix];
 }));
}

// 浏览器先尝试返回原按钮。列表重绘后才按对象和动作补找，不能抢回已经移走的焦点。
function restoreLedgerAction(trigger,selector,fallback){
 const active=document.activeElement;
 if(workstationLocked||active!==document.body&&!$('#utility').contains(active))return;
 const target=trigger?.isConnected?trigger:(selector?$(selector):null);
 const next=target?.getClientRects().length?target:$(fallback);
 next?.focus();
 const row=next?.closest('tr');
 if(row)revealWorkspaceFocus(next,null,row);
}

const OfficeUI=(()=>{
 const tabs=[['home','工作台账'],['calendar','完整日程历'],['brief','工作汇总与简报']];
 const stages=[['active','在办'],['all','全部'],['done','已办结'],['memos','备忘']];
 const itemStatuses=['待处理','进行中','待反馈','已完成'];
 const priorities=['高','中','低'];
 const kpiCards=[
  ['pending','待办推进中','office'],
  ['due_this_week','本周到期节点','rotations'],
  ['overdue','已逾期','office'],
  ['completed_this_month','本月已办结','data'],
 ];
 const kinds={tasks:'督办',docs:'文稿',meetings:'会议',records:'数据记录',collab:'协同',collections:'材料催收'};
 const fileTypes='.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.png,.jpg,.jpeg,.webp,.gif,.txt,.csv,.zip,.7z,.rar';
 const fileLimit=10*1024*1024;
 const officePath='/api/office/work-items',contextPath='/api/office/context';
 let data={items:[],files:[],revision:0,kpis:{}},officeContext={departments:[],owners:[]};
 let moreOpen=false;
 let tab='home',term='',owner='',department='',tag='',focusMode='',status='active',kpi='',selectedDate='',calendarMonth='';
 let attachmentContext=null,focusReturn=null,busy=false,uploading=false,sequence=0,briefDraft=null;
 let lastField=null,interruption=null;
 const expanded=new Set(),notes=new Map(),checklistDrafts=new Map(),inlineFiles=new Map();
 const all=()=>data.items;
 const findItem=id=>all().find(row=>row.id===id);
 const departments=()=>officeContext.departments;
 const deptName=id=>departments().find(dep=>dep.id===id)?.name||'原科室';
 const options=(choices,value)=>choices.map(([id,label])=>`<option value="${esc(id)}" ${id===value?'selected':''}>${esc(label)}</option>`).join('');
 const isDone=row=>row.status==='已完成';
 const isMemo=row=>row?.kind==='memos';
 const staff=()=>officeContext.owner_choices||[];
 const ownerLabel=person=>person.name+' · '+person.employee_no;
 const staffName=id=>{const person=staff().find(p=>p.id===id);return person?ownerLabel(person):'原经办人';};
 const workOwners=row=>[row.owner,...(row.owner_ids||[]).map(staffName)].filter(Boolean).join('、');
 const workDepts=row=>[...new Set([row.dept,...(row.responsible_dept_ids||[]).map(deptName)].filter(Boolean))].join('、');
 const tags=()=>[...new Set(all().flatMap(row=>row.tags||[]))].sort((a,b)=>a.localeCompare(b,'zh-CN'));
 const ownerOptions=()=>[...new Set(all().map(row=>row.owner).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'zh-CN'))
  .map(name=>[name,name]).concat(staff().map(person=>['person:'+person.id,ownerLabel(person)]));
 const ownerMatches=(row,value)=>!value||row.owner===value||value.startsWith('person:')&&
  ((row.owner_ids||[]).includes(value.slice(7))||(row.checklist||[]).some(entry=>entry.owner_id===value.slice(7)));
 function followUps(row){
  if(isMemo(row)||isDone(row))return [];
  const dates=row.follow_up?[{date:row.follow_up}]:[];
  for(const child of row.checklist||[])if(!child.done&&child.follow_up)dates.push({date:child.follow_up,label:child.text});
  return dates.sort((a,b)=>a.date.localeCompare(b.date));
 }
 const tagOptions=()=>tags().map(tag=>[tag,tag]);
 function showTeam(row){
  const assigned=row?.owner_ids||[],related=row?.responsible_dept_ids||[];
  const people=staff().filter(p=>!p.inactive||assigned.includes(p.id));
  const deps=departments().filter(d=>d.status==='启用'||related.includes(d.id));
  const boxes=(rows,name,values,label)=>rows.map(r=>`<label><input type="checkbox" name="${name}" value="${esc(r.id)}" ${values.includes(r.id)?'checked':''}>${esc(label(r))}</label>`).join('');
  return `<details class="office-team full"><summary>多人及多科室分工<small>${assigned.length?' · '+assigned.length+' 人':''}${related.length?' · '+related.length+' 科':''}</small></summary>
   <fieldset><legend>医务科人员</legend><div>${boxes(people,'owner_ids',assigned,ownerLabel)||'暂无在职医务科人员，可在经办人栏填写姓名。'}</div></fieldset>
   <fieldset><legend>配合科室</legend><div>${boxes(deps,'responsible_dept_ids',related,d=>d.name+' · '+d.category)||'暂无启用科室'}</div></fieldset></details>`;
 }
 function tagInput(row){
  return `<label class="field"><span>标签</span><input name="tags" list="office-tag-choices" value="${esc((row?.tags||[]).join('，'))}" placeholder="可选已有标签，多项用逗号隔开"><datalist id="office-tag-choices">${tags().map(t=>`<option value="${esc(t)}"></option>`).join('')}</datalist></label>`;
 }
 const isDated=row=>typeof row.date==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(row.date);
 const overdue=(row,at=today())=>row.deadline!==false&&!isDone(row)&&isDated(row)&&row.date<at;
 const fileRows=id=>(data.files||[]).filter(file=>file.item===id)
  .sort((a,b)=>b.uploaded.localeCompare(a.uploaded)||b.id.localeCompare(a.id));
 const fileLink=(file,view=false)=>'/api/office/file?id='+encodeURIComponent(file.id)+(view?'&view=1':'');
 const category=row=>row.kind==='meetings'?'meeting':'task';
 const categoryNames={task:'事项',meeting:'会议'};

 function download(name,text){
  const link=document.createElement('a'),url=URL.createObjectURL(text instanceof Blob?text:new Blob([text],{type:'text/plain;charset=utf-8'}));
  link.href=url;link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 }

 async function render(){
  lastField=interruption=null;
  const version=++sequence,route=location.hash.split('/')[1];
  tab=tabs.some(([id])=>id===route)?route:'home';
  $('#actions').innerHTML=`<button class="primary" data-office="new">+ 新建工作事项</button>`;
  $('#content').innerHTML='<section class="panel"><div class="panel-body" role="status">正在读取办公事项…</div></section>';
  try{
   const [next,context]=await Promise.all([api(officePath),api(contextPath)]);
   if(version!==sequence||page!=='office')return;
   data=next;setContext(context);layout();OfficeTrip.restore();
  }catch(error){
   if(version===sequence&&page==='office')$('#content').innerHTML=empty('读取办公事项失败',error.message,'<button data-office="reload">重试</button>');
  }
 }

 const head=(title,actions='')=>`<div class="panel-head office-card-head"><h3>${title}</h3>${actions}</div>`;
 function kpiHTML(){
  return `<div class="panel metric-strip office-kpis">${kpiCards.map(([key,label,icon])=>{
   const count=data.kpis?.[key]?.count??0;
   return `<section class="office-kpi"><button type="button" class="office-kpi-action" data-office-kpi="${key}" aria-pressed="${kpi===key}"><span class="office-kpi-label"><span class="office-kpi-icon" aria-hidden="true">${navigationIcon(icon)}</span>${label}</span><strong class="${count===0?'is-zero':''}">${count}<small>项</small></strong></button></section>`;
  }).join('')}</div>`;
 }
 function layout(){
  const ownerNames=ownerOptions();
  const deptChoices=new Map(departments().map(dep=>[dep.id,dep.name]));
  for(const row of all())if(!row.department&&row.dept)deptChoices.set('name:'+row.dept,row.dept);
  const filters=`<div class="office-filters"><div class="office-status-switch" role="group" aria-label="事项状态">${stages.map(([key,label])=>`<button type="button" class="quiet" data-office-status="${key}" aria-pressed="${status===key}">${label}</button>`).join('')}</div><div class="office-main-filters"><label class="office-search-wrap"><svg width="16" height="16" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg><input id="office-search" class="search" aria-label="搜索工作事项" placeholder="查事项、经办人或备注" title="搜索标题、经办人、科室、子项、备注或附件" value="${esc(term)}"></label><select id="office-owner" aria-label="按经办人筛选"><option value="">全部经办人</option>${options(ownerNames,owner)}</select><select id="office-department" aria-label="按科室筛选"><option value="">全部科室</option>${options([...deptChoices],department)}</select></div>
   <div id="office-extra"${moreOpen?'':' hidden'}><select id="office-tag" aria-label="按标签筛选"><option value="">全部标签</option>${options(tagOptions(),tag)}</select>
   <select id="office-focus" aria-label="工作范围">${options([['','全部标记'],['important','重点工作'],['highlight','有亮点'],['follow','已到跟进日']],focusMode)}</select></div><div id="office-list-filter" class="office-list-filter"></div></div>`;
  const calendar=`<section class="panel office-calendar-card">${head(tab==='calendar'?'完整日程历':'联动日历与日程')}<div id="office-calendar"></div></section>`;
  const current=today(),date=new Date(current+'T12:00:00');
  const ledger=`<section class="panel office-left" aria-label="统一工作台账"><div class="office-tools">${head('统一工作台账','<div class="actions"><button id="office-collection" class="link small" type="button" data-office-kpi="collection_overdue" aria-label="催收逾期" hidden>催收逾期 <strong></strong> 项</button><button type="button" data-office="memo-new" class="small">记备忘</button><button id="office-more" class="link" type="button" aria-controls="office-extra">更多筛选</button></div>')}${filters}</div><div id="office-list"></div></section>`;
  const content=tab==='brief'?'<section id="office-report" aria-label="工作汇总与简报"></section>':tab==='calendar'?`${kpiHTML()}<div class="office-calendar-full">${calendar}</div>`:`${kpiHTML()}<div class="office-grid">${ledger}${calendar}</div>`;
  $('#content').innerHTML=`<div id="office-workspace"><div class="office-sections"><nav class="tabs office-tabs" aria-label="日常办公分区">${tabs.map(([id,label])=>`<button type="button" data-office-tab="${id}" class="${tab===id?'active':''}" aria-pressed="${tab===id}">${label}</button>`).join('')}</nav>
   <time datetime="${current}">今天 ${current} 周${'日一二三四五六'[date.getDay()]}</time></div><div class="office-tab-content">${content}</div></div>`;
  const search=$('#office-search');
  if(search){
   $('#office-list').addEventListener('focusin',event=>{
    const field=event.target;
    const row=field.closest('[data-office-item]');
    if(!row)return;
    lastField={id:row.dataset.officeItem,field};
   });
   const update=e=>{if(!e.isComposing){term=e.target.value;drawLedger();}};
   search.oninput=search.oncompositionend=update;
   $('#office-owner').onchange=e=>{owner=e.target.value;drawLedger();};
   $('#office-department').onchange=e=>{department=e.target.value;drawLedger();};
   $('#office-more').onclick=()=>{
    moreOpen=!moreOpen;
    $('#office-extra').hidden=!moreOpen;
    $('#office-more').setAttribute('aria-expanded',String(moreOpen));
   };
   $('#office-tag').onchange=e=>{tag=e.target.value;drawLedger();};
   $('#office-focus').onchange=e=>{focusMode=e.target.value;drawLedger();};
   drawLedger();
  }
  if($('#office-calendar'))drawCalendar();
  if(tab==='brief')initReport(ownerNames);
  if(tab==='home')backupUI.backupReminder($('#office-workspace'));
 }

 function attachmentRows(files,includeDelete=false){
  return files.map(file=>`<article class="${includeDelete?'office-file-row':'office-inline-file'}"><div><strong>${esc(file.name)}</strong><p>${esc(file.note||'未填写备注')}</p><small>${file.department?esc(deptName(file.department))+' · ':''}收到 ${esc(file.reported)} · 上传 ${esc(file.uploaded.replace('T',' '))} · ${file.size<1024?file.size+' B':(file.size/1024).toFixed(1)+' KB'}</small></div><div class="row-actions"><a class="link" href="${fileLink(file,true)}" target="_blank" rel="noopener">${includeDelete?'打开':'预览'}</a><a class="link" href="${fileLink(file)}" download>${includeDelete?'另存':'下载'}</a>${includeDelete?`<button type="button" class="quiet small" data-office-file-delete="${esc(file.id)}">删除</button>`:''}</div></article>`).join('')||'<p class="small">暂无附件</p>';
 }
 function rowActions(row){
  const attachmentId=esc(row.id),memo=isMemo(row);
  const action=memo?`<button type="button" class="primary small" data-office="convert" data-id="${attachmentId}">转为工作事项</button>`:
   `<button type="button" class="quiet small" data-office-toggle="${attachmentId}">${isDone(row)?'重新打开':'标记办结'}</button>`;
  return `<div class="row-actions"><button type="button" class="link" data-office-edit="${attachmentId}">详情／编辑</button><button type="button" class="link" data-office-export="${attachmentId}">导出正文</button>${action}</div>`;
 }
 const relatedTypes=[['','不关联'],['consultations','会诊月报'],['training','培训任务'],['ward','病区复核']];
 function setContext(context){
  officeContext=context;
  const tasks=context.training||[],numbers=trainingTaskNumbers(tasks);
  const names=new Map(context.departments.map(d=>[d.id,d.name]));
  officeContext.trainingLabels=new Map(tasks.map(t=>{
   const date=t.date_source==='start'?'计划开始 '+t.date:'未填计划开始日，创建于 '+t.date;
   return [t.id,['编号 '+numbers.get(t.id),names.get(t.department)||'原科室',t.title,date].join(' · ')];
  }));
 }
 function choicesFor(kind){
  if(kind==='training')return [...officeContext.trainingLabels];
  if(kind==='ward')return items('wards').map(w=>[w.id,[w.building,w.name].filter(Boolean).join(' · ')]);
  return [];
 }
 function relatedLabel(ref){
  if(ref.kind==='consultations')return ref.key+' 会诊月报';
  const training=ref.kind==='training';
  const label=training?officeContext.trainingLabels.get(ref.key):choicesFor(ref.kind).find(([id])=>id===ref.key)?.[1];
  return (training?'培训任务':'病区复核')+' · '+(label||'关联记录不可用');
 }
 function configureRelated(form,ref){
  const selector=form.elements.related_kind;
  if(!selector)return;
  const draw=()=>{
   const kind=selector.value,key=kind===ref?.kind?ref.key:'',box=form.querySelector('[data-related-target]');
   const summary=form.querySelector('#office-training-choice');
   summary.hidden=true;summary.textContent='';
   box.hidden=!kind;
   if(!kind){box.replaceChildren();return;}
   if(kind==='consultations'){
    box.innerHTML=`<span>会诊月份</span><input name="related_key" type="month" required min="0001-01" max="9999-12" value="${esc(key)}">`;
    return;
   }
   const choices=choicesFor(kind);
   if(key&&!choices.some(([id])=>id===key))choices.push([key,'原关联暂不可用 · 保留原标识']);
   box.innerHTML=`<span>${kind==='training'?'选择培训任务':'选择查看日病区'}</span>
    <select name="related_key" required>${options([['',choices.length?'请选择':'暂无可选记录'],...choices],key)}</select>`;
   if(kind==='training'){
    const field=form.elements.related_key;
    field.onchange=()=>{
     summary.hidden=!field.value;
     summary.textContent=field.value?field.selectedOptions[0].textContent:'';
    };
    field.onchange();
   }
  };
  selector.onchange=draw;
  draw();
 }
 function detailsHTML(row,files){
  const attachmentId=esc(row.id),history=row.notes||[],draft=notes.get(row.id)||{},memo=isMemo(row);
  const versions=new Map(files.map(file=>[file.id,file]));
  const noteFiles=note=>(note.file_ids||[]).map(id=>versions.get(id)).filter(Boolean).map(file=>
   `<a class="link" href="${fileLink(file,true)}" target="_blank" rel="noopener" title="${esc([file.reported,file.note].filter(Boolean).join(' · '))}">${esc(file.name)}</a>`).join(' ');
  const original=row.memo_source&&!memo?`<details class="office-origin"><summary>原备忘 · ${esc(row.memo_source.title)} · ${esc(row.memo_source.at.replace('T',' '))}</summary><p class="office-content">${esc(row.memo_source.content)}</p></details>`:'';

  const fields=row.kind==='records'&&row.metric?`<p>${esc(row.metric)} · ${esc(row.value)} ${esc(row.unit)}</p>`:'';
  return `<div class="office-task-body"><p class="office-content">${esc(row.content||'暂无背景说明')}</p>${fields}${original}
   ${row.related?`<p><button type="button" class="link" data-office="related" data-id="${attachmentId}">办理　${esc(relatedLabel(row.related))} →</button></p>`:''}
   ${memo?'':'<section class="office-checklist" aria-label="子项清单"></section>'}
   <ol class="office-timeline">${history.map(note=>`<li><time>${esc(note.at.replace('T',' '))}</time><div>${note.highlight?'<strong>亮点 · </strong>':''}<small>${esc(note.kind||'进展')}</small><p>${esc(note.text)}</p>${noteFiles(note)}</div></li>`).join('')||'<li>暂无推进备注</li>'}</ol>
   <form class="office-note-form" data-office-note="${attachmentId}">
    <label class="field"><span>推进备注</span><textarea name="note" rows="2" maxlength="2000" required>${esc(draft.text)}</textarea></label>
    <div class="toolbar"><select name="note_kind" aria-label="记录类型">${options(['进展','要求','备忘'].map(n=>[n,n]),draft.note_kind||(memo?'备忘':'进展'))}</select>
     ${memo?'':`<label class="office-tick"><input name="highlight" type="checkbox" ${draft.highlight?'checked':''}>亮点</label><label>下次跟进 <input name="follow_up" type="date" value="${esc(draft.follow_up)}"></label>`}
     <button class="primary" type="submit">追加备注</button></div><span role="status"></span></form>
   <section class="office-inline-attachments"><div class="office-inline-head"><h4>附件与版本</h4><button type="button" class="link" data-office-files="${attachmentId}">管理附件 (${files.length})</button></div><div>${attachmentRows(files)}</div><form class="office-inline-upload" data-upload-item="${attachmentId}"><label class="field"><span>追加附件版本</span><input type="file" name="files" multiple accept="${fileTypes}" required></label><div class="office-file-metadata"></div><button type="submit" class="quiet">上传并归档</button><p role="status"></p></form></section></div>`;
 }
 function clearFilterControls(){
  for(const field of $$('.office-filters input,.office-filters select'))field.value='';
 }
 function drawLedger(){
  const list=$('#office-list');if(!list)return;
  const collection=$('#office-collection');
  collection.hidden=!all().some(row=>row.kind==='collections');
  collection.querySelector('strong').textContent=String(data.collection_overdue?.count??0);
  const {matches,fileCache}=ledgerFilter(data,{kpi,term,status,selectedDate,owner,tag,focusMode,department});
  const lookup=term.trim().toLowerCase();
  const rows=all().filter(matches).sort((a,b)=>Number(overdue(b))-Number(overdue(a))||
   (isMemo(a)?b.memo_source.at.localeCompare(a.memo_source.at):priorities.indexOf(a.priority)-priorities.indexOf(b.priority)||
   (a.date||'9999-12-31').localeCompare(b.date||'9999-12-31')));
  paintRows(list,rows,fileCache,lookup);
 }
 function ledgerFilter(data,{kpi,term,status,selectedDate,owner,tag,focusMode,department}){
  const metric=kpi==='collection_overdue'?data.collection_overdue:data.kpis?.[kpi];
  const scope=kpi?new Set(metric?.ids||[]):null;
  const lookup=term.trim().toLowerCase(),fileCache=new Map();
  for(const file of data.files||[]){
   if(!fileCache.has(file.item))fileCache.set(file.item,[]);
   fileCache.get(file.item).push(file);
  }
  const matches=row=>{
   if(scope&&!scope.has(row.id))return false;
   if(isMemo(row)!==(status==='memos')||status==='active'&&isDone(row)||status==='done'&&!isDone(row))return false;
   if(selectedDate&&row.date!==selectedDate&&!followUps(row).some(item=>item.date===selectedDate))return false;
   if(!ownerMatches(row,owner)||tag&&!(row.tags||[]).includes(tag))return false;
   if(focusMode==='important'&&!row.important||focusMode==='highlight'&&!(row.notes||[]).some(note=>note.highlight)||
      focusMode==='follow'&&!followUps(row).some(item=>item.date<=today()))return false;
   const children=row.checklist||[];
   const involved=[row.department,...(row.responsible_dept_ids||[]),...(row.targets||[]),...children.map(entry=>entry.department)].filter(Boolean);
   if(department&&!involved.includes(department)&&'name:'+row.dept!==department)return false;
   if(!lookup)return true;
   return [row.title,row.content,workOwners(row),row.dept,...involved.map(deptName),...(row.tags||[]),
    row.memo_source?.title,row.memo_source?.content,...(row.notes||[]).map(note=>note.text),
    ...children.flatMap(item=>[item.text,item.owner_id?staffName(item.owner_id):'']),
    ...(fileCache.get(row.id)||[]).flatMap(file=>[file.name,file.note])].join(' ').toLowerCase().includes(lookup);
  };
  return {matches,fileCache};
 }
 function paintRows(list,rows,fileCache,lookup){
  list.innerHTML=rows.map(row=>{
   const files=fileCache.get(row.id)||[],open=expanded.has(row.id),checklist=row.checklist||[];
   const finished=checklist.filter(item=>item.done).length;
   const memo=isMemo(row),priority=memo?'':esc(row.priority||''),late=overdue(row),follow=followUps(row)[0];
   const date=memo?row.memo_source.at.slice(0,10):row.date;
   return `<article class="office-task" data-office-item="${esc(row.id)}" data-priority="${priority}" ${open?'open':''}><details class="office-task-detail" ${open?'open':''}><summary>
    <span class="office-task-title">${esc(row.title)}<span class="office-task-meta">${row.important?'<b>重点</b>':''}${priority&&priority!=='中'?`<span>${priority}优先级</span>`:''}<small>${esc(workDepts(row))}</small>${memo||!checklist.length?'':`<data class="office-checklist-progress" value="${finished}/${checklist.length}">子项 ${finished} / ${checklist.length}</data>`}${(row.tags||[]).map(value=>`<small>#${esc(value)}</small>`).join('')}</span></span>
    <span class="office-owner">${esc(workOwners(row)||(memo?'':'未指定经办人'))}</span>
    <span class="office-dates"><time class="${late?'office-overdue':''}" ${date?`datetime="${esc(date)}"`:''}>${date?(memo?'记录 ':category(row)==='meeting'?'会议 ':'截止 ')+esc(date):'无截止日'}${late?'<span class="office-due-caption">已逾期</span>':''}</time>${follow?`<small>跟进 ${esc(follow.date)}</small>`:''}</span>
    <span class="office-row-status">${memo?'备忘':esc(row.status)}</span>
    ${files.length?`<span class="office-attachment-count" aria-label="${files.length} 份附件">📎 ${files.length}</span>`:''}
   </summary>${rowActions(row)}</details></article>`;
  }).join('')||'<p class="office-empty">暂无匹配的工作事项</p>';
  const more=$('#office-more'),count=Number(!!tag)+Number(!!focusMode);
  more.textContent=count?'更多筛选 ('+count+')':'更多筛选';
  more.classList.toggle('active',count>0);
  more.setAttribute('aria-expanded',String(moreOpen));
  $('[data-office="memo-new"]').hidden=status!=='memos';
  const indicators=$('#office-list-filter');
  const range=selectedDate||(kpi==='collection_overdue'?'催收逾期':kpiCards.find(([key])=>key===kpi)?.[1]);
  const mark=focusMode?$('#office-focus').selectedOptions[0].textContent:'';
  const scopeLabels=[range,mark].filter(Boolean);
  const filters=['#office-owner','#office-department','#office-tag'].map(id=>$(id))
   .filter(field=>field.value).map(field=>field.selectedOptions[0].textContent);
  if(lookup)filters.push('搜索“'+term.trim()+'”');
  const label=[scopeLabels.join('且'),...filters].filter(Boolean).join(' · ');
  indicators.innerHTML=label?`<span role="status">${esc(label)} · 当前 ${rows.length} 项</span>
   ${range?`<button type="button" class="link" data-office="clear-scope">清除${esc(range)}</button>`:''}
   ${tag?`<button type="button" class="link" data-office="clear-tag">清除标签「${esc(tag)}」</button>`:''}
   ${mark?`<button type="button" class="link" data-office="clear-mark">清除${esc(mark)}</button>`:''}`:'';
  for(const details of list.querySelectorAll('.office-task-detail')){
   const article=details.closest('.office-task'),id=article.dataset.officeItem;
   const mount=()=>{
    if(details.querySelector('.office-task-body'))return;
    const row=findItem(id);
    details.insertAdjacentHTML('beforeend',detailsHTML(row,fileRows(id)));
    if(!isMemo(row))mountChecklist(details.querySelector('.office-checklist'),row);
    const note=details.querySelector('.office-note-form');
    note.oninput=()=>{
     const draft=noteFields(note);
     if(draft.text||draft.highlight||draft.follow_up||draft.note_kind!==(isMemo(row)?'备忘':'进展'))notes.set(id,draft);
     else notes.delete(id);
    };
    note.onsubmit=saveNote;
    const upload=details.querySelector('.office-inline-upload');
    configureFiles(upload,'inline');
    const draft=inlineFiles.get(id);
    if(draft)retainFiles(upload,'inline',draft);
    upload.onchange=event=>{if(event.target===upload.elements.files)rememberInlineFiles(upload);};
    upload.oninput=event=>{if(event.target!==upload.elements.files)rememberInlineFiles(upload);};
    upload.onsubmit=saveInlineUploads;
   };
   if(details.open)mount();
   details.ontoggle=()=>{
    if(!details.isConnected||workstationLocked)return;
    article.toggleAttribute('open',details.open);
    if(details.open){expanded.add(id);mount();}
    else{expanded.delete(id);details.querySelector('.office-task-body')?.remove();}
   };
  }
  for(const button of $$('[data-office-status]'))button.setAttribute('aria-pressed',button.dataset.officeStatus===status);
  for(const button of $$('[data-office-kpi]'))button.setAttribute('aria-pressed',button.dataset.officeKpi===kpi);
 }

 function calendarDay(day,events,current,full){
  const number=Number(day.slice(-2)),isToday=day===current;
  const lateCount=full?events.filter(row=>overdue(row,current)).length:0;
  const dots=[...new Set(events.map(category))].map(type=>`<i class="${type}-dot"></i>`).join('');
  let content=`${number}<span class="office-dots" aria-hidden="true">${dots}</span>`;
  if(full){
   const lines=events.slice(0,2).map(row=>{
    const type=category(row),late=overdue(row,current);
    return `<span class="office-day-event ${type}${late?' late':''}" title="${esc(row.title)}"><i class="${type}-dot"></i>${late?'逾期 · ':type==='meeting'?'会议 · ':''}${esc(row.title)}</span>`;
   }).join('');
   content=`<span class="office-day-top"><span class="office-day-number">${number}</span>${isToday?'<small>今天</small>':''}</span>
    <span class="office-day-lines" aria-hidden="true">${lines}${events.length>2?`<small>另有 ${events.length-2} 项</small>`:''}</span>
    ${events.length?`<span class="office-day-count${lateCount?' late':''}" aria-hidden="true">${events.length}项</span>`:''}`;
  }
  return `<button type="button" class="office-day ${isToday?'today':''} ${day===selectedDate?'selected':''}" data-office-day="${day}" aria-pressed="${day===selectedDate}" ${isToday?'aria-current="date"':''} aria-label="${day}，${events.length}项节点${lateCount?'，其中'+lateCount+'项逾期':''}">${content}</button>`;
 }

 function drawCalendar(){
  const current=today();
  if(!calendarMonth)calendarMonth=current.slice(0,7);
  const [year,monthIndex]=calendarMonth.split('-').map(Number);
  const offset=(new Date(calendarMonth+'-01T12:00:00').getDay()+6)%7,total=new Date(year,monthIndex,0).getDate();
  const byDay=new Map(),missed=[];
  const collectionScope=kpi==='collection_overdue'&&tab==='home'?new Set(data.collection_overdue?.ids||[]):null;
  for(const row of all()){
   if(collectionScope&&!collectionScope.has(row.id))continue;
   const dates=new Map();
   if(isDated(row))dates.set(row.date,[]);
   for(const follow of followUps(row)){
    if(!dates.has(follow.date))dates.set(follow.date,[]);
    dates.get(follow.date).push(follow.label);
   }
   for(const [date,labels] of dates){
    if(!byDay.has(date))byDay.set(date,[]);
    const deadline=date===row.date;
    const children=labels.filter(Boolean);
    const marker=labels.length?(deadline?'截止、':'')+'跟进'+(children.length?`（${children.join('、')}）`:'')+' · ':'';
    const event={...row,date,deadline,title:marker+row.title};
    byDay.get(date).push(event);
    if(labels.length&&date<current)missed.push(event);
   }
  }
  const upcoming=selectedDate?(byDay.get(selectedDate)||[]):[...byDay].filter(([day])=>day>=current&&day<=officeDateShift(current,6)).sort(([a],[b])=>a.localeCompare(b)).flatMap(([,rows])=>rows);
  const full=tab==='calendar',blank='<span class="office-day-blank" aria-hidden="true"></span>';
  const prev='<button type="button" class="quiet" data-office-month="-1" aria-label="上个月">‹</button>',next='<button type="button" class="quiet" data-office-month="1" aria-label="下个月">›</button>';
  const back=!selectedDate&&calendarMonth!==current.slice(0,7)?'<button type="button" class="link" data-office="recent">回本月</button>':'';
  const monthTitle=`<strong>${year}年${monthIndex}月</strong>${back}`;
  const days=Array.from({length:total},(_,index)=>{
   const day=calendarMonth+'-'+String(index+1).padStart(2,'0');
   return calendarDay(day,byDay.get(day)||[],current,full);
  }).join('');
  const month=`<div class="office-month-head">${full?`${monthTitle}<div class="row-actions">${prev}${next}</div>`:prev+monthTitle+next}</div>
   <div class="office-calendar-grid">${['一','二','三','四','五','六','日'].map(day=>`<span class="office-weekday">${day}</span>`).join('')}${blank.repeat(offset)}${days}${full?blank.repeat((7-(offset+total)%7)%7):''}</div>
   <p class="office-calendar-key">${collectionScope?'仅看催收逾期　':''}<i class="task-dot"></i>事项 <i class="meeting-dot"></i>会议</p>`;
  const pending=missed.length&&!selectedDate?`<div class="office-missed"><h4>待跟进（${new Set(missed.map(row=>row.id)).size} 件 · ${missed.length} 条）</h4>
   ${missed.sort((a,b)=>a.date.localeCompare(b.date)).map(row=>`<button type="button" class="link" data-office-edit="${esc(row.id)}" data-from-agenda="${esc(row.date)}">${esc(row.date+' · '+row.title)}</button>`).join('')}</div>`:'';
  const agenda=`${pending}<div class="office-agenda-head"><h4>${selectedDate||'近期 7 天'}</h4>${selectedDate?'<button type="button" class="link" data-office="recent">返回近期 7 天</button>':''}</div>
   <div class="office-agenda">${upcoming.map(row=>{
    const type=category(row),label=categoryNames[type],late=overdue(row,current);
    const name=full?`<span class="office-agenda-entry"><strong>${esc(row.title)}</strong><small>${label} · ${esc(workOwners(row)||'未指定经办人')} · <span${late?' class="office-agenda-late"':''}>${late?'已逾期':esc(row.status)}</span></small></span>`:`<span>${esc(row.title)}</span>`;
    return `<button type="button" class="link" data-office-edit="${esc(row.id)}" data-from-agenda="${esc(row.date)}" aria-label="${esc(row.date.slice(5)+' · '+label+' · '+row.title)}"><time datetime="${esc(row.date)}">${esc(row.date.slice(5))}</time><i class="${type}-dot" aria-hidden="true"></i>${name}</button>`;
   }).join('')||'<p class="small">该范围暂无安排</p>'}</div>`;
  $('#office-calendar').innerHTML=full?`<div class="office-month-view">${month}</div><section class="office-agenda-panel" aria-label="日程清单">${agenda}</section>`:month+agenda;
 }

 function reportPeriod(preset){
  if(['week','previousWeek'].includes(preset)){
   const day=new Date(today()+'T12:00:00').getDay()||7;
   const first=officeDateShift(today(),1-day-(preset==='week'?0:7));
   return [first,officeDateShift(first,6)];
  }
  const [year,month]=today().split('-').map(Number),index=month-1;
  const periods={month:[index,1],last:[index-1,1],quarter:[index-index%3,3],year:[0,12]};
  const [first,length]=periods[preset];
  const monthStart=i=>new Date(Date.UTC(year,i,1,12)).toISOString().slice(0,10);
  return [monthStart(first),officeDateShift(monthStart(first+length),-1)];
 }

 function reportIndicators({started,completed,on_time_rate:onTime,response_rate:response}){
  const percent=rate=>rate==null?'—':String(Math.round(rate*1000)/10);
  return [
   {key:'started',label:'立项总数',value:started.count,unit:'项',hint:'按立项日期',ids:started.ids},
   {key:'completed',label:'已办结数',value:completed.count,unit:'项',hint:'按有效办结日期',ids:completed.ids},
   {key:'onTime',label:'按期办结率',value:percent(onTime.rate),unit:onTime.rate==null?'':'%',hint:onTime.rate==null?'暂无可核对的办结事项':`${onTime.on_time_ids.length} / ${onTime.eligible_ids.length} 项按期`,ids:onTime.eligible_ids},
   {key:'response',label:'多科室催收平均响应率',value:percent(response.rate),unit:response.rate==null?'':'%',hint:response.rate==null?'期间无多科室催收事项':`${response.collections.length} 项催收，按事项平均`,ids:response.collections.map(row=>row.id)}
  ];
 }

 function periodNotes(row){
  return (row.period_note_indexes||[]).map(index=>({index,...row.notes[index]}))
   .sort((a,b)=>new Date(a.at)-new Date(b.at)||a.index-b.index);
 }
 const noteText=note=>(note.highlight?'亮点 · ':'')+(note.kind||'进展')+' · '+note.text;
 function draftText(draft){
  return Array.from(draft.querySelectorAll('h4,h5,header p,article > p,li'),node=>{
   if(node.tagName==='LI')return '- '+Array.from(node.children,child=>child.textContent).join(' · ');
   return (node.tagName==='H5'?'\n':'')+node.textContent;
  }).join('\n');
 }
 function initReport(ownerNames){
  const host=$('#office-report');
  // Keep the rendered selection, reporting period and edited text together until lock.
  if(briefDraft){host.replaceWith(briefDraft.host);return;}
  host.innerHTML=`<section class="panel">${head('工作汇总与简报')}<form class="office-report-filters">
   <label class="field"><span>统计期间</span><select name="period"><option value="month">本月</option><option value="week">本周</option><option value="previousWeek">上周</option><option value="last">上月</option><option value="quarter">本季度</option><option value="year">本年度</option><option value="custom">自定义</option></select></label>
   <label class="field"><span>经办人</span><select name="owner"><option value="">全部经办人</option>${options(ownerNames,'')}</select></label>
   <label class="field"><span>科室</span><select name="department"><option value="">全部科室</option>${options(departments().map(d=>[d.id,d.name]),'')}</select></label>
   <label class="field"><span>标签</span><select name="tag"><option value="">全部标签</option>${options(tagOptions(),'')}</select></label>
   <div class="office-report-dates" hidden><label class="field"><span>开始日期</span><input type="date" name="start"></label><label class="field"><span>结束日期</span><input type="date" name="end"></label></div>
   <span class="office-report-range"></span></form></section><div class="office-report-results"></div>`;
  const form=host.querySelector('form'),fields=form.elements,output=host.querySelector('.office-report-results');
  let request=0,snapshot=null,metrics=[],active='',selected=new Set(),progressOnly=new Set();
  const pickedNotes=new Map();
  const visibleRows=()=>{
   if(!active)return snapshot.items;
   const ids=new Set(metrics.find(m=>m.key===active).ids);
   return snapshot.items.filter(row=>ids.has(row.id));
  };
  function updateSelection(){
   const shown=visibleRows(),allBox=output.querySelector('[data-report-all]'),checked=shown.filter(row=>selected.has(row.id)).length;
   allBox.disabled=!shown.length;allBox.checked=!!shown.length&&checked===shown.length;allBox.indeterminate=checked>0&&checked<shown.length;
   output.querySelector('.office-report-selected').textContent=`已选 ${selected.size} 项`;
  }
  function drawDetails(){
   const shown=visibleRows(),metric=metrics.find(m=>m.key===active),ind=snapshot.indicators;
   output.querySelector('.office-report-scope').textContent=`${metric?metric.label:'全部明细'} · ${shown.length} 项`;
   output.querySelector('[data-report-clear]').hidden=!metric;
   for(const b of output.querySelectorAll('[data-report-metric]'))b.setAttribute('aria-pressed',String(b.dataset.reportMetric===active));
   const receipts=new Map(ind.response_rate.collections.map(r=>[r.id,r])),onTime=new Set(ind.on_time_rate.on_time_ids);
   output.querySelector('.office-report-list').innerHTML=shown.map(row=>{
    const receipt=receipts.get(row.id);
    const fact=active==='onTime'?(onTime.has(row.id)?'按期办结':'逾期办结'):receipt?`已收 ${receipt.received} / ${receipt.expected} 个科室`:'';
    const notes=periodNotes(row);
    const choices=notes.length?`<details class="office-report-notes"><summary>${progressOnly.has(row.id)?'仅有本期进展 · ':''}选择记录（${notes.length}）</summary>
     ${notes.map(note=>`<label><input type="checkbox" data-report-note="${note.index}" data-report-id="${esc(row.id)}" ${pickedNotes.get(row.id).has(note.index)?'checked':''}>
      <span>${esc(note.at.replace('T',' '))} · ${esc(noteText(note))}</span></label>`).join('')}</details>`:'';
    return `<label class="office-report-row"><input type="checkbox" data-report-item="${esc(row.id)}" ${selected.has(row.id)?'checked':''}><span><strong>${row.important?'重点 · ':''}${esc(row.title)}</strong><small>${esc(workOwners(row)||'未指定经办人')} · ${esc(row.date||'无截止日')}${fact?' · '+esc(fact):''}${progressOnly.has(row.id)?' · 仅本期进展':''}</small></span><span class="office-row-status">${esc(row.status)}</span></label>${choices}`;
   }).join('')||'<p class="office-empty">此范围没有匹配事项。</p>';
   updateSelection();
  }
  function drawDraft(){
   const draft=output.querySelector('.office-report-draft'),weekly=output.querySelector('[data-report-template]').value==='week';
   const rows=snapshot.items.filter(row=>selected.has(row.id)),{start,end,owner}=fields;
   for(const button of output.querySelectorAll('[data-brief]'))button.disabled=!rows.length;
   if(!rows.length){draft.innerHTML=`<p class="office-empty">${snapshot.items.length?'勾选期间明细中的事项后，这里会显示本地简报样稿。':'所选期间没有可用于简报的事项。'}</p>`;return;}
   const [started,done,onTime,response]=metrics;
   const {eligible_ids,on_time_ids}=snapshot.indicators.on_time_rate;
   const timeliness=eligible_ids.length?`${eligible_ids.length} 项可核对时限，其中 ${on_time_ids.length} 项按期办结（${onTime.value}%）。`:'期间暂无可核对办结时限的事项。';
   const responseText=response.unit?`多科室催收平均响应率为 ${response.value}%。`:'期间无多科室催收事项。';
   const facts=`本期立项 ${started.value} 项，办结 ${done.value} 项。${timeliness}${responseText}`;
   function section(label,items){
    if(!items.length)return '';
    const lines=items.map(row=>{
     const notes=periodNotes(row).filter(note=>pickedNotes.get(row.id).has(note.index));
     const follow=followUps(row)[0];
     const detail=weekly?[workOwners(row)||'未指定经办人',workDepts(row),row.date&&'截止 '+row.date,
      follow&&'跟进 '+follow.date,overdue(row)?'已逾期':row.status].filter(Boolean).join(' · '):row.status;
     return `<li><strong>${row.important?'重点 · ':''}${esc(row.title)}</strong><span>${esc(detail)}</span>${notes.map(note=>`<p>${esc(noteText(note))}</p>`).join('')}</li>`;
    }).join('');
    return `<h5>${label}</h5><ul>${lines}</ul>`;
   }
   const open=section(weekly?'会上跟进':'在办事项进展',rows.filter(row=>!isDone(row))),closed=section('已办结事项',rows.filter(isDone));
   draft.innerHTML=`<header><h4>${weekly?'科务会周会通报':'医务科月度工作总结'}</h4><p>${esc(start.value)} 至 ${esc(end.value)} · ${esc([owner,fields.department,fields.tag].filter(f=>f.value).map(f=>f.selectedOptions[0].textContent).join(' · ')||'全部经办人')}</p></header><h5>期间概况</h5><p>${esc(facts)}</p>${weekly?open+closed:closed+open}`;
  }
  function draw(){
   output.innerHTML=`<div class="panel metric-strip office-report-metrics" aria-label="期间指标">${metrics.map(m=>`<button type="button" class="office-report-metric" data-report-metric="${m.key}" aria-pressed="false"><span>${esc(m.label)}</span><strong class="${m.value===0||m.value==='0'?'is-zero':''}">${esc(m.value)}<small>${esc(m.unit)}</small></strong><small>${esc(m.hint)}</small></button>`).join('')}</div>
    ${snapshot.missing_creation_count?`<p class="office-report-missing">${esc(snapshot.missing_creation_count)} 项历史记录缺少立项时间，未纳入立项总数。</p>`:''}
    <div class="office-report-columns"><section class="panel">${head('期间明细','<span class="office-report-scope"></span>')}<div class="office-report-list-head"><label><input type="checkbox" data-report-all> 全选当前明细</label><button type="button" class="link" data-report-clear hidden>查看全部明细</button></div><div class="office-report-list"></div></section>
     <section class="panel">${head('本地简报样稿','<span class="office-report-selected" aria-live="polite"></span>')}<label class="office-report-template">模板 <select data-report-template><option value="month">月度工作总结</option><option value="week">科务会周会通报</option></select></label>
      <p class="office-report-tip">指标按全部筛选结果统计，正文只写勾选事项。仅有本期进展的事项默认不选。</p>
      <div class="toolbar office-brief-tools"><button type="button" class="primary" data-local-outline>生成本地大纲</button>
       <button type="button" data-ai-preview>AI 生成总结</button><button type="button" data-brief="edit">编辑正文</button><button type="button" data-brief="copy">复制</button><button type="button" data-brief="md">Markdown</button><button type="button" data-brief="docx">Word</button></div>
      <p class="office-report-tip" data-ai-message role="status">本地大纲可离线编辑。AI 生成先预览脱敏内容，确认后才发送。</p>
      <article class="office-report-draft"></article></section></div>`;
   drawDetails();drawDraft();
  }
  async function load(){
   const ticket=++request,custom=fields.period.value==='custom';
   if(!custom)[fields.start.value,fields.end.value]=reportPeriod(fields.period.value);
   form.querySelector('.office-report-dates').hidden=!custom;
   const start=fields.start.value,end=fields.end.value;
   form.querySelector('.office-report-range').textContent=custom?'':`${start} 至 ${end}`;
   snapshot=null;active='';selected.clear();
   if(!start||!end||start>end){output.innerHTML='<p class="office-empty" role="status">请填写完整日期，结束日期应不早于开始日期。</p>';return;}
   output.innerHTML='<p class="office-empty" role="status">正在读取期间汇总…</p>';
   const params=new URLSearchParams({start,end});
   const owner=fields.owner.value;
   if(owner.startsWith('person:'))params.set('person',owner.slice(7));
   else if(owner)params.set('owner',owner);
   for(const key of ['department','tag'])if(fields[key].value)params.set(key,fields[key].value);
   try{
    const result=await api(officePath+'/summary?'+params);
    if(ticket!==request||!host.isConnected||workstationLocked)return;
    snapshot=result;metrics=reportIndicators(result.indicators);progressOnly=new Set(result.progress_only_ids);
    selected=new Set(result.detail_ids.filter(id=>!progressOnly.has(id)));
    pickedNotes.clear();
    for(const row of result.items){
     const latest=periodNotes(row).at(-1);
     pickedNotes.set(row.id,new Set(latest?[latest.index]:[]));
    }
    draw();
   }catch(error){if(ticket===request&&host.isConnected&&!workstationLocked)output.innerHTML=`<p class="office-empty" role="alert">${esc(error.message)} <button type="button" class="link" data-report-retry>重试</button></p>`;}
  }
  form.onchange=load;form.onsubmit=e=>{e.preventDefault();load();};
  function editBrief(value){
   briefDraft={host,text:value,revision:data.revision};
   for(const el of host.querySelectorAll('input,select,button:not([data-brief])'))el.disabled=true;
   for(const el of host.querySelectorAll('[data-brief]'))el.disabled=false;
   output.querySelector('[data-brief=edit]').textContent='返回选材';
   const draft=output.querySelector('.office-report-draft');
   draft.innerHTML='<p class="small">选材和指标按开始编辑时的资料显示。锁屏会清除编辑稿，请先复制或导出。</p><textarea aria-label="编辑简报正文" id="brief-editor" rows="18"></textarea>';
   const editor=draft.querySelector('textarea');
   editor.value=value;editor.oninput=()=>{briefDraft.text=editor.value;};editor.focus();
  }
  async function useBrief(action){
   const text=briefDraft?.text??draftText(output.querySelector('.office-report-draft'));
   if(action==='edit'){
    if(briefDraft===null)editBrief(text);
    else if(confirm('确认放弃编辑稿，按勾选素材重新生成？')){
     const changed=briefDraft.revision!==data.revision;
     briefDraft=null;
     for(const el of host.querySelectorAll('input,select,button'))el.disabled=false;
     if(changed){toast('办公资料有更新，已按原筛选重新读取选材');load();return;}
     output.querySelector('[data-brief=edit]').textContent='编辑正文';
     updateSelection();drawDraft();
    }
    return;
   }
   if(!text.trim())throw Error('请先填写正文');
   const name='医务工作简报-'+fields.start.value+'至'+fields.end.value;
   if(action==='copy'){
    try{await navigator.clipboard.writeText(text);toast('已复制简报正文');}
    catch{if(workstationLocked||!host.isConnected)return;if(briefDraft===null)editBrief(text);$('#brief-editor')?.select();toast('请手动复制已选中的正文');}
   }else if(action==='md')download(name+'.md',text);
   else if(action==='docx'){
    await word(name,text);
   }
  }
  async function previewAI(button){
   if(!snapshot||briefDraft||button.disabled)return;
   const notice=output.querySelector('[data-ai-message]');
   if(!selected.size){notice.textContent='请先勾选需要汇总的事项。';return;}
   const report=snapshot,template=output.querySelector('[data-report-template]').value;
   const request={start:fields.start.value,end:fields.end.value,revision:report.revision,template,
    items:[...selected].map(id=>({id,notes:[...(pickedNotes.get(id)||[])]}))};
   const enabled=[...host.querySelectorAll('input,select,button')].filter(n=>!n.disabled);
   enabled.forEach(n=>n.disabled=true);
   notice.textContent='正在本机整理脱敏预览…';
   try{
    const tools=await workspaces.load('data');
    if(!button.isConnected||report!==snapshot||workstationLocked)return;
    await tools.previewBrief(request,host,text=>{if(report===snapshot&&host.isConnected)editBrief(text);});
    notice.textContent='本地大纲可离线编辑。AI 草稿须核对后再使用。';
   }catch(error){if(!workstationLocked)notice.textContent=error.message;}
   finally{if(!briefDraft)enabled.forEach(n=>n.disabled=false);}
  }
  output.onclick=e=>{
   const preview=e.target.closest('[data-ai-preview]');
   if(preview){previewAI(preview);return;}
   if(e.target.closest('[data-local-outline]')){
    if(selected.size){drawDraft();editBrief(draftText(output.querySelector('.office-report-draft')));}
    else toast('请先勾选事项');
    return;
   }
   const tool=e.target.closest('[data-brief]');
   if(tool){useBrief(tool.dataset.brief).catch(error=>{if(!workstationLocked)toast(error.message);});return;}
   if(e.target.closest('[data-report-retry]')){load();return;}
   const button=e.target.closest('[data-report-metric],[data-report-clear]');if(!button||!snapshot)return;
   active=active===button.dataset.reportMetric?'':button.dataset.reportMetric||'';drawDetails();
   if(button.hasAttribute('data-report-clear'))output.querySelector('[data-report-all]').focus();
  };
  output.onchange=e=>{
   if(!snapshot||briefDraft!==null)return;
   const input=e.target;
   if(input.hasAttribute('data-report-note')){
    const indexes=pickedNotes.get(input.dataset.reportId),index=Number(input.dataset.reportNote);
    if(input.checked)indexes.add(index);else indexes.delete(index);
   }
   if(input.hasAttribute('data-report-all')){
    for(const row of visibleRows())if(input.checked)selected.add(row.id);else selected.delete(row.id);
    drawDetails();
   }else if(input.hasAttribute('data-report-item')){
    if(input.checked)selected.add(input.dataset.reportItem);else selected.delete(input.dataset.reportItem);
    updateSelection();
   }
   drawDraft();
  };
  load();
 }

 function configureFiles(form,prefix){
  const input=form.querySelector('input[type="file"]'),holder=form.querySelector('.office-file-metadata');
  input.onchange=()=>{
   const history=findItem(form.dataset.uploadItem)?.notes||[];
   const labels=history.map((note,index)=>[String(index),note.at.replace('T',' ')+' · '+note.text.slice(0,48)]).reverse();
   holder.innerHTML=[...input.files].map((file,index)=>`<fieldset><legend>${esc(file.name)}</legend>
    <label class="field"><span>收到日期</span><input type="date" value="${today()}" required data-${prefix}-file-date="${index}"></label>
    <label class="field"><span>版本备注</span><input type="text" maxlength="1000" data-${prefix}-file-note="${index}"></label>
    ${labels.length?`<label class="field"><span>关联记录</span><select data-inline-note-index="${index}"><option value="">只归入本事项</option>${options(labels,'')}</select></label>`:''}</fieldset>`).join('');
  };
 }
 function collectFiles(form,prefix){
  return [...form.querySelector('input[type="file"]').files].map((file,index)=>{
   const record=form.querySelector('[data-inline-note-index="'+index+'"]')?.value;
   return {file,note_index:record?Number(record):undefined, reported:form.querySelector('[data-'+prefix+'-file-date="'+index+'"]').value,
           note:form.querySelector('[data-'+prefix+'-file-note="'+index+'"]').value};
  });
 }
 function retainFiles(form,prefix,queue){
  const input=form.querySelector('input[type="file"]'),pending=new DataTransfer();
  for(const row of queue)pending.items.add(row.file);
  input.files=pending.files;
  input.onchange();
  queue.forEach((row,index)=>{
   form.querySelector('[data-'+prefix+'-file-date="'+index+'"]').value=row.reported;
   form.querySelector('[data-'+prefix+'-file-note="'+index+'"]').value=row.note;
   const record=form.querySelector('[data-inline-note-index="'+index+'"]');
   if(record&&row.note_index!==undefined)record.value=String(row.note_index);
  });
 }
 function rememberInlineFiles(form,queue=collectFiles(form,'inline')){
  const id=form.dataset.uploadItem;
  if(queue.length)inlineFiles.set(id,queue);
  else inlineFiles.delete(id);
 }
 async function uploads(queue,id,report){
  const failures=[];
  let attempt=0;
  while(queue.length){
   const entry=queue.shift();
   const {file,reported,note}=entry;
   report.textContent=`正在归档 ${++attempt}：${file.name}`;
   if(file.size===0||file.size>fileLimit){
    failures.push({entry,message:'文件为空或超过 10 MB'});
    continue;
   }
   try{
    const raw=await fileBase64(file);
    if(workstationLocked)throw Error('请重新登录');
    await post({action:'upload',id,name:file.name,note,reported,file:raw,note_index:entry.note_index});
   }catch(error){
    if(workstationLocked)throw error;
    failures.push({entry,message:error.message});
    if(error.status!==400)break;
   }
  }
  queue.unshift(...failures.map(failure=>failure.entry));
  return failures.map(({entry,message})=>entry.file.name+'：'+message).join('；');
 }

 async function post(body,path='/api/office',revision=data.revision){
  const result=await api(path,{...body,revision});
  data={...data,...result};
  // An office-only write can advance an equally current medical snapshot.
  if(state.revision===revision&&Number.isSafeInteger(result.revision))state.revision=result.revision;
  return result;
 }
 async function refresh(syncMedical=false){
  data=await api(officePath);
  if(syncMedical)state=await api('/api/state?date='+encodeURIComponent(state.date));
 }
 async function controlled(elements,callback,dialog=null){
  const states=elements.map(element=>element.disabled);
  if(dialog){dialog.appPending=(dialog.appPending||0)+1;dialog.setAttribute('aria-busy','true');}
  elements.forEach(element=>element.disabled=true);
  try{return await callback();}
  finally{
   if(dialog&&dialog.appPending){dialog.appPending--;if(!dialog.appPending)dialog.removeAttribute('aria-busy');}
   elements.forEach((element,index)=>element.disabled=states[index]);
  }
 }
 const controls= root=>[...root.querySelectorAll('button,input,textarea,select')];

 function mountChecklist(section,row){
  const id=row.id,entries=row.checklist||[],draft=checklistDrafts.get(id)||{};
  const editing=draft.sub_id,full=!editing&&entries.length>=50;
  const lines=entries.map(item=>{
   const who=[item.owner_id&&staffName(item.owner_id),item.department&&deptName(item.department),
    item.follow_up&&'跟进 '+item.follow_up].filter(Boolean).join(' · ');
   return `<li><label><input type="checkbox" data-check-done="${esc(item.id)}" ${item.done?'checked':''}><span>${esc(item.text)}</span></label>
    <small>${esc(who)}</small><button type="button" class="link" data-check-assign="${esc(item.id)}">调整分工</button>
    <button type="button" class="link" data-check-remove="${esc(item.id)}" aria-label="删除子项 ${esc(item.text)}">删除</button></li>`;
  }).join('');
  const open=!!(editing||draft.owner_id||draft.department||draft.follow_up);
  const people=staff().filter(p=>!p.inactive||p.id===draft.owner_id).map(p=>[p.id,ownerLabel(p)]);
  const deps=departments().filter(d=>d.status==='启用'||d.id===draft.department).map(d=>[d.id,d.name]);
  section.innerHTML=`<div class="office-inline-head"><h4>子项清单</h4></div>
   ${lines?`<ul>${lines}</ul>`:'<p class="small">暂无子项</p>'}
   <form><input type="text" name="text" required aria-label="子项内容" placeholder="${full?'已达 50 项上限':'输入子项内容（最多 120 字）'}" value="${esc(draft.text)}" ${editing?'readonly':full?'disabled':''}>
    <button type="button" class="link" data-check-fields aria-expanded="${open}" ${full?'disabled':''}>分工与跟进</button>
    <button type="submit" class="quiet" ${full?'disabled':''}>${editing?'保存分工':'添加子项'}</button>
    ${editing?'<button type="button" class="link" data-check-cancel>取消</button>':''}
    <div class="office-assignment" ${open?'':'hidden'}>
     <select name="owner_id" aria-label="子项经办人"><option value="">由整件工作经办人负责</option>${options(people,draft.owner_id)}</select>
     <select name="department" aria-label="子项配合科室"><option value="">不另分科室</option>${options(deps,draft.department)}</select>
     <label>跟进 <input name="follow_up" type="date" value="${esc(draft.follow_up)}"></label>
    </div></form><p class="small" role="status"></p>`;
  const form=section.querySelector('form'),report=section.querySelector('[role="status"]');
  const values=()=>Object.fromEntries(new FormData(form));
  form.oninput=()=>{
   const fields=values();
   if(editing||Object.values(fields).some(Boolean))checklistDrafts.set(id,{...fields,sub_id:editing});
   else checklistDrafts.delete(id);
  };
  async function save(action,values,box=null){
   if(busy||uploading){if(box)box.checked=!values.done;return;}
   busy=true;report.textContent='';
   const redraw=message=>{
    const returnFocus=section.isConnected;
    drawLedger();drawCalendar();
    const current=$('#office-list [data-office-item="'+CSS.escape(id)+'"] .office-checklist');
    if(message){
     if(current)current.querySelector('[role="status"]').textContent=message;
     else toast(message);
    }
    if(returnFocus){
     const toggled=box&&current?.querySelector('[data-check-done="'+CSS.escape(values.sub_id)+'"]');
     (toggled||current?.querySelector('[name="text"]:enabled')||current?.querySelector('[data-check-done]')||$('#office-search'))?.focus();
    }
   };
   try{
    await controlled(controls(section),()=>post({action,id,...values}));
    if(action==='checklist-add'||action==='checklist-assign'||action==='checklist-delete'&&editing===values.sub_id)checklistDrafts.delete(id);
    if(!workstationLocked&&page==='office'&&tab==='home')redraw();
   }catch(error){
    if(box)box.checked=!values.done;
    if(workstationLocked||page!=='office'||tab!=='home')return;
    if(error.status===409){
     try{
      await refresh();
     }catch(readError){
      if(!workstationLocked)report.textContent=error.message+' '+readError.message;
      return;
     }
     if(!workstationLocked&&page==='office'&&tab==='home')redraw('数据已变化，已读取最新记录，请核对后重试。');
    }else report.textContent=error.message;
   }finally{busy=false;}
  }
  form.onsubmit=event=>{
   event.preventDefault();
   save(editing?'checklist-assign':'checklist-add',{...values(),sub_id:editing});
  };
  section.onchange=event=>{
   const box=event.target;
   if(box.hasAttribute('data-check-done'))save('checklist-set',{sub_id:box.dataset.checkDone,done:box.checked},box);
  };
  section.onclick=event=>{
   const toggle=event.target.closest('[data-check-fields]');
   if(toggle){
    const group=form.querySelector('.office-assignment');
    group.hidden=!group.hidden;toggle.setAttribute('aria-expanded',String(!group.hidden));
   }
   const assign=event.target.closest('[data-check-assign]');
   if(assign){
    if(checklistDrafts.has(id)){report.textContent='请先保存或清空当前子项草稿。';return;}
    const item=entries.find(entry=>entry.id===assign.dataset.checkAssign);
    checklistDrafts.set(id,{...item,sub_id:item.id});mountChecklist(section,row);
    section.querySelector('[name=owner_id]').focus();
   }
   if(event.target.closest('[data-check-cancel]')){checklistDrafts.delete(id);mountChecklist(section,row);}
   const button=event.target.closest('[data-check-remove]');
   if(button)save('checklist-delete',{sub_id:button.dataset.checkRemove});
  };
 }

 function noteFields(form){
  const fields=form.elements,result={text:fields.note.value,note_kind:fields.note_kind.value,highlight:!!fields.highlight?.checked};
  if(fields.follow_up?.value)result.follow_up=fields.follow_up.value;
  return result;
 }
 async function saveNote(event){
  event.preventDefault();if(busy||uploading)return;
  const form=event.currentTarget,id=form.dataset.officeNote,report=form.querySelector('[role="status"]');
  busy=true;
  try{
   await controlled(controls(form),async()=>{await post({action:'note',id,...noteFields(form)});await refresh(true);});
   notes.delete(id);expanded.add(id);
   if(page==='office'){drawLedger();drawCalendar();$('#office-list [data-office-item="'+CSS.escape(id)+'"] textarea')?.focus();}
   toast('推进备注已追加');
  }catch(error){if(!workstationLocked)report.textContent=error.message;}
  finally{busy=false;}
 }
 async function saveInlineUploads(event){
  event.preventDefault();if(busy||uploading)return;
  const form=event.currentTarget,report=form.querySelector('[role="status"]'),id=form.dataset.uploadItem;
  const queue=collectFiles(form,'inline'),initial=queue.length;
  let message='';
  uploading=true;
  try{
   await controlled(controls(form),async()=>{
    message=await uploads(queue,id,report);
    await refresh(true);
   });
  }catch(error){
   message=error.message;
  }finally{uploading=false;}
  if(workstationLocked)return;
  rememberInlineFiles(form,queue);
  if(page==='office'){
   drawLedger();
   const updated=$('#office-list [data-upload-item="'+CSS.escape(id)+'"] [role="status"]');
   if(updated&&message)updated.textContent=`已归档 ${initial-queue.length} 份。${message}`;
  }
  if(!message)toast('附件已归档');
 }

 // Drafts stay in their existing ID-keyed maps. Only remember how to reach them.
 function captureOrigin(){
  if(tab!=='home'||!lastField)return null;
  const {id,field}=lastField;
  if(!field.isConnected||!field.closest('details')?.open)return null;
  const group=field.closest('.office-checklist,.office-note-form');
  const section=group?.matches('.office-checklist')?'.office-checklist':'.office-note-form';
  const selector=group&&field.name?section+' [name="'+CSS.escape(field.name)+'"]':'summary';
  return {id,selector,scroll:window.scrollY,start:field.selectionStart,end:field.selectionEnd,
   filters:{status,term,owner,department,tag,focusMode,kpi,selectedDate,calendarMonth}};
 }
 function creationNotice(origin){
  if(page!=='office'||workstationLocked)return;
  interruption=origin;lastField=null;
  const notice=document.createElement('div');
  notice.id='office-interruption';notice.setAttribute('role','status');
  notice.append('工作事项已创建');
  if(origin){
   const back=document.createElement('button');
   back.type='button';back.className='link';back.dataset.office='resume';
   back.textContent='返回原事项';notice.append(back);
  }
  $('#office-workspace').prepend(notice);
  if(origin){
   const back=notice.querySelector('button');
   back.focus();revealWorkspaceFocus(back);
  }else notice.scrollIntoView({block:'nearest'});
 }
 async function resumeOrigin(button){
  const origin=interruption;
  if(!origin||!canLeave())return;
  const notice=button.parentElement;
  busy=true;button.disabled=true;
  try{
   const latest=await api(officePath);
   if(interruption!==origin||!button.isConnected||workstationLocked||page!=='office')return;
   const row=latest.items.find(item=>item.id===origin.id);
   interruption=null;
   if(!row||!ledgerFilter(latest,origin.filters).matches(row)){
    expanded.delete(origin.id);
    data=latest;drawLedger();drawCalendar();refreshCards();
    notice.textContent='原事项已失效或不在原筛选范围内，请重新核对。';
    notice.tabIndex=-1;notice.focus();return;
   }
   data=latest;
   ({status,term,owner,department,tag,focusMode,kpi,selectedDate,calendarMonth}=origin.filters);
   expanded.add(origin.id);layout();
   const article=$('#office-list [data-office-item="'+CSS.escape(origin.id)+'"]');
   const field=article.querySelector(origin.selector);
   if(field?.closest('.office-assignment')?.hidden)article.querySelector('[data-check-fields]').click();
   const target=field&&!field.disabled?field:article.querySelector('summary');
   window.scrollTo(0,origin.scroll);
   target.focus({preventScroll:true});
   if(origin.start!=null&&target.matches('input,textarea'))target.setSelectionRange(origin.start,origin.end);
   revealWorkspaceFocus(target);
  }finally{busy=false;button.disabled=false;}
 }
 function showCreatedItem(date,memo){
  if(page!=='office')return;
  status=memo?'memos':'active';term=owner=department=tag=focusMode=kpi=selectedDate='';
  calendarMonth=(date||today()).slice(0,7);
  layout();
 }
 function edit(row=null,mode=''){
  const origin=!row&&mode===''?captureOrigin():null;
  const converting=mode==='convert',memo=mode==='memo'||isMemo(row)&&!converting;
  const requiredDate=row&&!converting&&!memo&&row.kind!=='tasks';
  const title=converting?'备忘转为工作事项':memo?(row?'编辑备忘':'记备忘'):row?'办公事项 · 详情与编辑':'新建工作事项';
  focusReturn=document.activeElement;
  const active=departments().filter(dep=>dep.status==='启用');
  const names=[...new Set([...all().map(item=>item.owner),
   ...officeContext.owners
  ].filter(Boolean))];
  const selectedName=row?.dept||(row?.department?deptName(row.department):'');
  const statusField=row&&!converting&&!memo?`<label class="field"><span>状态</span><select name="status">${options(itemStatuses.map(value=>[value,value]),row.status)}</select></label>`:'';
  const recordFields=row?.kind==='records'?`<div class="full office-record-fields"><label class="field"><span>指标名称</span><input name="metric" value="${esc(row.metric)}"></label>
   <label class="field"><span>数值 *</span><input type="number" name="value" min="0" step="any" required value="${esc(row.value)}"></label>
   <label class="field"><span>单位</span><input name="unit" value="${esc(row.unit)}"></label></div>`:'';
  utility(title,`<form id="office-form"><div class="form-grid">
   <label class="field"><span>${memo?'备忘标题':'事项标题 *'}</span><input name="title" ${memo?'placeholder="留空时取正文首行或文件名"':'required'} maxlength="120" value="${esc(row?.title)}"></label>
   ${tagInput(row)}
   ${memo?'':`<label class="field"><span>截止／安排日期${requiredDate?' *':'（选填）'}</span><input name="date" type="date" ${requiredDate?'required':''} value="${esc(row?row.date:selectedDate)}"></label>
   <label class="field"><span>下次跟进日</span><input name="follow_up" type="date" value="${esc(row?.follow_up)}"></label>
   <label class="field"><span>医务科经办人</span><input name="owner" list="office-owners" maxlength="80" value="${esc(row?.owner)}"><datalist id="office-owners">${names.map(name=>`<option value="${esc(name)}">`).join('')}</datalist></label><label class="field"><span>配合部门</span><input name="dept" list="office-cooperation" maxlength="120" value="${esc(selectedName)}"><datalist id="office-cooperation">${active.map(dep=>`<option value="${esc(dep.name)}">`).join('')}</datalist></label>
   <label class="field"><span>优先级</span><select name="priority">${options(priorities.map(value=>[value,value]),row?.priority||'中')}</select></label>
   <label class="office-tick"><input name="important" type="checkbox" ${row?.important?'checked':''}>重点工作</label>
   ${statusField}${recordFields}
   <label class="field"><span>关联业务</span><select name="related_kind">${options(relatedTypes,row?.related?.kind||'')}</select></label>
   <label class="field" data-related-target hidden></label>
   <p class="full small" id="office-training-choice" hidden></p>
   ${showTeam(row)}`}
   <label class="field full"><span>${memo?'备忘内容':'背景说明'}</span><textarea name="content" rows="4" maxlength="10000">${esc(row?.content)}</textarea></label>
   ${row?'':`<div class="full office-attachments"><label class="field"><span>依据附件（可多选，每份不超过 10 MB）</span><input id="office-new-files" name="files" type="file" multiple accept="${fileTypes}"></label><div class="office-file-metadata"></div></div>`}
   </div><p id="office-error" role="alert"></p><div class="dialog-foot">${row&&!converting?`<button type="button" data-office-export="${esc(row.id)}">导出正文</button><button type="button" data-office-files="${esc(row.id)}">附件管理</button><button type="button" class="danger" data-office-delete="${esc(row.id)}">删除事项</button>`:''}<button type="submit" class="primary">${converting?'确认转为工作事项':row?'保存记录':memo?'保存备忘':'创建工作事项'}</button></div></form>`,closeOffice);
  const form=$('#office-form');
  configureRelated(form,row?.related);
  let committedId=null;
  if(!row)configureFiles(form,'new');
  form.onsubmit=async event=>{
   event.preventDefault();if(busy||uploading||!form.reportValidity())return;
   const dialog=$('#utility'),report=$('#office-error');
   let queue=[],initial=0;
   busy=true;
   try{
    if(row&&!isDone(row)&&form.elements.status?.value==='已完成'){
     const unchecked=(row.checklist||[]).filter(item=>!item.done);
     if(unchecked.length&&!await confirmCompletion(unchecked,event.submitter,true))return;
     if(workstationLocked||!form.isConnected)return;
    }
    if(!row){queue=collectFiles(form,'new');initial=queue.length;}
    const input=new FormData(form),content=form.elements.content.value;
    const fields={title:form.elements.title.value.trim(),content,
                  tags:form.elements.tags.value.split(/[,，、]/).map(t=>t.trim()).filter(Boolean)};
    if(memo){
     if(!fields.title)fields.title=(content.trim().split('\n')[0]||queue[0]?.file.name||'').slice(0,120);
     if(!fields.title&&!committedId)throw Error('请填写标题、记录内容或选择附件');
    }else{
     const value=form.elements.dept.value.trim(),matched=active.filter(dep=>dep.name===value);
     const linked=row&&value===selectedName?row.department||'':matched.length===1?matched[0].id:'';
     const kind=form.elements.related_kind.value;
     fields.related=kind?{kind,key:form.elements.related_key.value}:null;
     Object.assign(fields,{date:form.elements.date.value,follow_up:form.elements.follow_up.value,
      owner:form.elements.owner.value.trim(),priority:form.elements.priority.value,department:linked,dept:value,
      important:form.elements.important.checked,owner_ids:input.getAll('owner_ids'),
      responsible_dept_ids:input.getAll('responsible_dept_ids')});
    }
    await controlled(controls(form),async()=>{
     if(row&&!converting){
      if(!memo)fields.status=form.elements.status.value;
      if(row.kind==='records')for(const key of ['metric','value','unit'])fields[key]=form.elements[key].value;
      await post({action:'save',item:{...row,...fields}});
     }
     else if(!committedId){
      if(data.requires_migration){
       await post({},officePath+'/migrate');
       data.requires_migration=false;
      }
      const saved=await post({action:converting?'memo-convert':memo?'memo-save':'work-save',id:row?.id,item:fields});
      committedId=saved.item_id;
     }
     const uploadError=queue.length?await uploads(queue,committedId,report):'';
     await refresh(true);
     if(uploadError)throw Error(uploadError);
    },dialog);
    dialog.appDirty=false;dialog.close();
    if(row&&!converting){if(page==='office')layout();}
    else showCreatedItem(fields.date,memo);
    if(!row&&!memo)creationNotice(origin);
    else toast(converting?'已转为工作事项':row?'办公事项已保存':'备忘已保存');
   }catch(error){
    if(workstationLocked||!form.isConnected)return;
    if(committedId){
     retainFiles(form,'new',queue);
     showCreatedItem(form.elements.date?.value,memo);
     if(!memo)creationNotice(origin);
     for(const field of form.querySelectorAll('.form-grid > :not(.office-attachments) :is(input,select,textarea)'))field.disabled=true;
     form.querySelector('button[type="submit"]').textContent='重试附件';
     report.textContent=`${memo?'备忘已保存':'工作事项已创建'}。已归档 ${initial-queue.length} 份。${error.message}`;
    }else report.textContent=error.message;
   }finally{busy=false;}
  };
 }

 async function attachmentDialog(id){
  if(!$('#utility').open)focusReturn=document.activeElement;
  utility('附件管理','<p role="status">正在读取归档附件…</p>',closeOffice);
  try{
   await refresh();const row=findItem(id);
   if(!row)throw Error('事项不存在，请刷新');
   attachmentContext={id};
   utility(row.title+' · 任务依据与附件',`<section class="office-attachments"><form id="office-upload-form"><label class="field"><span>选择附件（可多选，每份不超过 10 MB）</span><input id="office-upload-file" type="file" multiple required accept="${fileTypes}"></label><div class="office-upload-meta"><label class="field"><span>收到日期</span><input id="office-file-date" type="date" required value="${today()}"></label><label class="field"><span>版本备注</span><input id="office-file-note" maxlength="1000"></label></div><button class="primary" type="submit">上传并归档</button><p id="office-upload-status" role="status"></p></form><h3>已归档附件</h3><div id="office-file-list"></div></section>`,closeOffice);
   paintAttachments();$('#office-upload-form').onsubmit=uploadAttachments;
  }catch(error){if(!workstationLocked)toast(error.message);}
 }
 function paintAttachments(){
  const list=$('#office-file-list');
  if(list&&attachmentContext)list.innerHTML=attachmentRows(fileRows(attachmentContext.id),true);
 }
 async function uploadAttachments(event){
  event.preventDefault();if(busy||uploading)return;
  const form=event.currentTarget,dialog=$('#utility'),report=$('#office-upload-status'),input=$('#office-upload-file');
  const queue=[...input.files].map(file=>({file,reported:$('#office-file-date').value,note:$('#office-file-note').value}));
  const initial=queue.length;
  uploading=true;
  try{
   await controlled(controls(dialog),async()=>{
    const uploadError=await uploads(queue,attachmentContext.id,report);
    await refresh(true);
    if(uploadError)throw Error(uploadError);
   },dialog);
   input.value='';$('#office-file-note').value='';dialog.appDirty=false;
   report.textContent=`已归档 ${initial} 份附件。`;
  }catch(error){
   if(!workstationLocked){
    const pending=new DataTransfer();for(const row of queue)pending.items.add(row.file);input.files=pending.files;
    report.textContent=`已归档 ${initial-queue.length} 份；${error.message}。请核对后重试。`;
   }
  }finally{
   uploading=false;
   if(!workstationLocked){paintAttachments();if(page==='office')drawLedger();}
  }
 }
 async function importDialog(){
  const route=location.hash;
  try{
   const [current,context,tools]=await Promise.all([api('/api/office'),api(contextPath),workspaces.load('data')]);
   if(workstationLocked||location.hash!==route)return;
   data=current;setContext(context);
   tools.importOffice(current,context.departments,async candidate=>{
    if(busy||candidate.revision!==data.revision)throw Error('数据已变化，请重新预览');
    busy=true;
    try{
     const done=await post(candidate,'/api/office/import/confirm');
     data=done;
     if(page==='office')await render();
     return done;
    }finally{busy=false;}
   });
  }catch(error){toast(error.message);}
 }
 function canLeave(){
  if(busy||uploading)return false;
  const dialog=$('#utility');
  return !dialog?.open||!dialog.appDirty||confirm('有未保存的办公内容，确认放弃？');
 }
 function confirmCompletion(unchecked,trigger,editing=false){
  const dialog=editing?document.createElement('dialog'):$('#utility');
  const list=unchecked.map(item=>`<li>${esc(item.text)}</li>`).join('');
  dialog.returnValue='';
  const content=`<form class="office-completion-reminder" method="dialog">
   <p>还有 ${unchecked.length} 个子项未勾选。</p>
   <ul class="checklist" aria-label="未勾选子项" tabindex="0">${list}</ul>
   <div class="row-actions">
    <button type="submit" class="quiet" value="cancel" autofocus>取消</button>
    <button type="submit" class="primary" value="complete">仍然办结</button>
   </div>
  </form>`;
  if(editing){
   dialog.setAttribute('aria-label','办结提醒');
   dialog.innerHTML='<div class="dialog-head"><h2>办结提醒</h2></div><div class="utility-body">'+content+'</div>';
   document.body.append(dialog);showAppDialog(dialog);
  }else{focusReturn=trigger;utility('办结提醒',content,closeOffice);}
  return new Promise(resolve=>{
   dialog.addEventListener('close',()=>{
    if(editing){dialog.remove();trigger?.focus();}
    resolve(dialog.returnValue==='complete');
   },{once:true});
  });
 }
 async function changed(body,after){
  if(busy||uploading)return;
  busy=true;
  try{
   const result=await post(body);
   await refresh(true);
   if(after)after(result);
   if(page==='office'){drawLedger();if($('#office-calendar'))drawCalendar();refreshCards();}
  }finally{busy=false;}
 }
 function refreshCards(){
  const cards=$('.office-kpis');if(!cards)return;
  for(const [key] of kpiCards){
   const button=cards.querySelector('[data-office-kpi="'+key+'"]'),count=data.kpis?.[key]?.count??0;
   const value=button.querySelector('strong');
   value.firstChild.textContent=String(count);value.classList.toggle('is-zero',count===0);
  }
 }
 function openFromAgenda(row,date){
  if(!row)return;
  status='all';term=owner=department=tag=focusMode=kpi='';selectedDate=date;calendarMonth=date.slice(0,7);
  expanded.add(row.id);
  if(tab!=='home'){go('office/home');return;}
  layout();
  const summary=$('#office-list [data-office-item="'+CSS.escape(row.id)+'"] summary');
  summary?.focus();summary?.scrollIntoView({block:'nearest'});
 }
 document.addEventListener('click',async event=>{
  const b=event.target.closest('[data-office],[data-office-tab],[data-office-status],[data-office-kpi],[data-office-edit],[data-office-toggle],[data-office-export],[data-office-delete],[data-office-month],[data-office-day],[data-office-files],[data-office-file-delete]');
  if(!b||busy||uploading)return;
  try{
   if(b.dataset.officeFiles){
    if(canLeave())await attachmentDialog(b.dataset.officeFiles);
    return;
   }
   if(b.dataset.officeFileDelete){
    if(confirm('确认删除此附件？文件将从工作台移除，请先确认已有留存。')){
     await changed({action:'file-delete',file_id:b.dataset.officeFileDelete},paintAttachments);
    }
    return;
   }
   if(b.dataset.officeMonth){
    const [year,monthIndex]=calendarMonth.split('-').map(Number);
    const target=new Date(year,monthIndex-1+Number(b.dataset.officeMonth),1,12);
    calendarMonth=`${target.getFullYear()}-${String(target.getMonth()+1).padStart(2,'0')}`;
    drawCalendar();
    $('#office-calendar [data-office-month="'+b.dataset.officeMonth+'"]')?.focus();
    return;
   }
   if(b.dataset.officeDay){
    selectedDate=b.dataset.officeDay;status='all';kpi='';
    term=owner=department=tag=focusMode='';
    if(tab==='home')clearFilterControls();
    drawCalendar();drawLedger();
    $('#office-calendar [data-office-day="'+selectedDate+'"]')?.focus();
    return;
   }
   if(b.dataset.officeTab){go('office/'+b.dataset.officeTab);return;}
   if(b.dataset.officeStatus){status=b.dataset.officeStatus;kpi='';
    if(status==='memos'){selectedDate=focusMode='';$('#office-focus').value='';drawCalendar();}
    drawLedger();return;}
   if(b.dataset.officeKpi){
    kpi=kpi===b.dataset.officeKpi?'':b.dataset.officeKpi;
    status=kpi?'all':'active';term=owner=department=tag=focusMode=selectedDate='';
    if(tab!=='home'){go('office/home');return;}
    clearFilterControls();
    drawLedger();drawCalendar();return;
   }
   if(b.dataset.officeEdit){
    const row=findItem(b.dataset.officeEdit);
    if(b.dataset.fromAgenda)openFromAgenda(row,b.dataset.fromAgenda);
    else if(row&&canLeave())edit(row);
    return;
   }
   if(b.dataset.officeToggle){
    const row=findItem(b.dataset.officeToggle);
    if(!row)return;
    const reopening=isDone(row);
    if(!reopening){
     const unchecked=(row.checklist||[]).filter(item=>item.done===false);
     if(unchecked.length&&!(await confirmCompletion(unchecked,b)))return;
    }
    await changed({action:'save',item:{...row,status:reopening?'待处理':'已完成'}});
    return;
   }
   if(b.dataset.officeExport){
    const row=findItem(b.dataset.officeExport);
    if(row)download((row.title||'工作事项')+'.txt',row.content||row.title);
    return;
   }
   if(b.dataset.officeDelete){
    if(confirm('确认删除此办公事项？关联事项将保留并解除来源关联。')){
     await changed({action:'delete',id:b.dataset.officeDelete},()=>{
      const dialog=$('#utility');dialog.appDirty=false;dialog.close();
     expanded.delete(b.dataset.officeDelete);notes.delete(b.dataset.officeDelete);checklistDrafts.delete(b.dataset.officeDelete);inlineFiles.delete(b.dataset.officeDelete);
     });
     toast('办公事项已删除');
    }
    return;
   }
   switch(b.dataset.office){
    case 'recent':
     selectedDate='';calendarMonth=today().slice(0,7);drawCalendar();drawLedger();
     $('#office-calendar .office-day.today')?.focus();break;
    case 'clear-tag':
     tag='';$('#office-tag').value='';drawLedger();$(moreOpen?'#office-tag':'#office-more').focus();break;
    case 'clear-mark':
     focusMode='';$('#office-focus').value='';drawLedger();$(moreOpen?'#office-focus':'#office-more').focus();break;
    case 'clear-scope':
     selectedDate=kpi='';status='active';drawLedger();drawCalendar();
     $('#office-search')?.focus();break;
    case 'reload':render();break;
    case 'related':if(canLeave()){expanded.add(b.dataset.id);OfficeTrip.open(findItem(b.dataset.id));}break;
    case 'resume':await resumeOrigin(b);break;
    case 'new':if(canLeave())edit();break;
    case 'memo-new':if(canLeave())edit(null,'memo');break;
    case 'convert':if(canLeave())edit(findItem(b.dataset.id),'convert');break;
    case 'import':importDialog();break;
   }
  }catch(error){if(!workstationLocked)toast(error.message);}
 });
 document.addEventListener('click',event=>{
  if(page==='office'&&event.target.closest('#sidebar a,[data-cockpit-go-contacts]')&&!canLeave()){
   event.preventDefault();event.stopImmediatePropagation();
  }
 },true);
 function exitState(){
  return {busy:busy||uploading,dirty:Boolean(briefDraft!==null||notes.size||checklistDrafts.size||inlineFiles.size)};
 }
 function closeOffice(){
  const trigger=focusReturn,id=trigger?.dataset.officeEdit;
  focusReturn=null;attachmentContext=null;
  if(page==='office')restoreLedgerAction(trigger,id&&`#office-list [data-office-edit="${CSS.escape(id)}"]`,'#office-search');
 }
 function clearSession(){
  OfficeTrip.clear();
  ++sequence;data={items:[],files:[],revision:0,kpis:{}};
  officeContext={departments:[],owners:[]};
  lastField=interruption=null;
  attachmentContext=focusReturn=briefDraft=null;busy=uploading=false;
  moreOpen=false;term=owner=department=tag=focusMode=kpi=selectedDate=calendarMonth='';status='active';expanded.clear();notes.clear();checklistDrafts.clear();inlineFiles.clear();
 }
 async function word(name,text){
  const reply=await apiResponse('/api/office/brief.docx',{text});
  if(!reply.ok)throw Error((await reply.json()).error||'Word 导出失败');
  const file=await reply.blob();
  if(!workstationLocked)download(name+'.docx',file);
 }
 return {render,importDialog,clearSession,fileTypes,word,exitState};
})();

/* Training uses its own dated sessions, independent of the medical snapshot and office totals. */
const TrainingUI=(()=>{
 let data=null,sequence=0,busy=false,returnFocus=null;
 let people=new Map(),departments=new Map();
 const byId=id=>data.items.find(item=>item.id===id);
 const dept=id=>departments.get(id)?.name||'未找到科室';
 const person=id=>{const r=people.get(id);return r?`${r.name} · ${r.employee_no}${['退休','离职'].includes(r.status)?' · '+r.status:''}`:'未找到人员';};
 const options=(pairs,current)=>pairs.map(([value,text])=>`<option value="${esc(value)}" ${value===current?'selected':''}>${esc(text)}</option>`).join('');
 const choices=(names,value)=>options(names.map(s=>[s,s]),value);
 const departmentOptions=(current,all=false)=>options([['',all?'全部科室':'请选择组织科室'],...data.departments.filter(d=>all||d.status==='启用'||d.id===current).map(d=>[d.id,d.name+(d.status==='启用'?'':'（停用）')])],current);
 const action=(key,text,id='',kind='')=>`<button type="button" class="${kind}" data-tr="${key}" data-key="${esc(id)}">${esc(text)}</button>`;
 const listText=names=>names.join('、');
 const split=text=>text.split(/[、,，\n]/).map(x=>x.trim()).filter(Boolean);
 const times=s=>`${s.events} 场 · ${s.visits} 人次`;
 const known=s=>!s.events?'暂无实到记录':!s.attendees.length&&s.incomplete?'未录个人名单（'+s.incomplete+' 场）':
  `名单可核实 ${s.attendees.length} 人${s.incomplete?' · '+s.incomplete+' 场名单不全':''}`;
 const dayText=value=>esc(value).replace(/\d{4}-\d{2}-\d{2}/g,date=>`<time>${date}</time>`);
 const sortPerson=(a,b)=>person(a).localeCompare(person(b),'zh-CN',{numeric:true});
 const heading=s=>s.label||s.date||s.planned;
 const describe=s=>`${s.date||s.planned}${s.label?' · '+s.label:''}${s.makeup?' · 补训':''}`;
 const filtered=(text,q)=>text.toLowerCase().includes(q.trim().toLowerCase());
 const flags=r=>{
  const s=r.stats,tags=[];
  if(s.report_pending)tags.push(r.report_due&&r.report_due<data.today?'报送逾期':'待报送');
  if(s.missing.length)tags.push('缺材料 '+s.missing.length);
  if(s.pending.length)tags.push('归属待核 '+s.pending.length);
  if(s.check.length)tags.push('签到待核 '+s.check.length);
  if(s.makeup.length)tags.push('待补训 '+s.makeup.length);
  if(s.untested.length)tags.push('未考 '+s.untested.length);
  if(s.retake.length)tags.push('待补考 '+s.retake.length);
  return tags;
 };
 function setData(next){
  data=next;people=new Map(next.people.map(p=>[p.id,p]));departments=new Map(next.departments.map(d=>[d.id,d]));
  data.taskNumbers=trainingTaskNumbers(next.items.filter(r=>r.kind==='task'));
 }
 function taskNumber(r){
  if(r.kind!=='task')return '';
  return ' · 编号 '+esc(data.taskNumbers.get(r.id));
 }
 function clearSession(){
  ++sequence;data=returnFocus=null;people.clear();departments.clear();busy=false;
 }
 async function render(){
  const version=++sequence;
  $('#page-title').ariaDescription='按任务登记场次与考核，科室自办学习按期收台账。';
  $('#content').innerHTML='<div id="training-home" aria-live="polite">正在读取培训台账…</div>';
  const home=$('#training-home');
  try{
   const next=await api('/api/training');
   if(version!==sequence||!home.isConnected)return;
   setData(next);
   $('#actions').innerHTML=action('period','期间总结')+action('department','登记科室汇总')+action('new','＋ 新建培训','','primary');
   home.removeAttribute('aria-live');
   home.innerHTML=`<section class="panel"><div class="toolbar training-filters">
    <input type="search" class="search" id="training-query" aria-label="搜索培训主题、编号、来源或承办人" placeholder="主题、编号、来源或承办人">
    <select id="training-department" aria-label="组织科室">${departmentOptions('',true)}</select>
    <select id="training-state" aria-label="台账范围">${choices(['全部记录','医务科组织','科室汇总','待跟进','待报送','待补考'],'全部记录')}</select>
    <input id="training-person" type="search" aria-label="按姓名或工号查培训" placeholder="按姓名或工号查培训">
    <span id="training-count" class="count" role="status"></span></div>
    <div id="training-list"></div></section>`;
   home.addEventListener('input',draw);
   draw();
   const key=OfficeTrip.destination('training');
   if(key){
    OfficeTrip.arrive();
    const r=byId(key);
    if(!r){home.innerHTML=empty('原培训任务已不可用','返回办公事项，重新选择关联或解除关联。');return;}
    if(r.stats.subjects.some(s=>s.retake.length))assess(r,true);else detail(r);
    OfficeTrip.inDrawer();
   }
  }catch(error){if(version===sequence&&home.isConnected)home.innerHTML=empty('暂时无法读取培训台账',error.message,action('reload','重试'));}
 }
 function draw(){
  if(!$('#training-list'))return;
  const q=$('#training-query').value,department=$('#training-department').value,stage=$('#training-state').value;
  const term=$('#training-person').value.trim(),number=q.trim().toLowerCase();
  const rows=[];
  for(const r of data.items){
   const byNumber=r.kind==='task'&&(number===r.id.toLowerCase()||number===r.id.slice(-6).toLowerCase());
   if(department&&r.department!==department)continue;
   if(!byNumber&&!filtered([r.title,r.source,r.owner,r.period].join(' '),q))continue;
   const s=r.stats,aggregate=r.kind==='department',tags=flags(r);
   if(stage==='医务科组织'&&aggregate||stage==='科室汇总'&&!aggregate||stage==='待跟进'&&!tags.length||
      stage==='待报送'&&!s.report_pending||stage==='待补考'&&!s.retake.length)continue;
   const found=term?[...new Set([...r.expected,...r.sessions.flatMap(t=>t.people)])].filter(id=>filtered(person(id),term)):[];
   if(term&&!found.length)continue;
   const persons=found.map(id=>{
    const dates=r.sessions.filter(t=>t.people.includes(id)).map(t=>t.date+(t.coverage==='待核'?'（归属待核）':''));
    const status=s.retake.includes(id)?'待补考':s.untested.includes(id)?'未考':s.completed.includes(id)?'完成':s.guests.includes(id)?'旁听':r.reviews[id]||'待核';
    return `<span class="subtext">${esc(person(id))} · ${dayText(dates.join('、')||'应到')} · <span class="training-status">${esc(status)}</span></span>`;
   }).join('');
   const range=aggregate?[r.start,r.end].join(' 至 '):r.finished?'完成于 '+r.finished:r.start||r.end?[r.start,r.end].filter(Boolean).join(' 至 '):r.sessions.map(t=>t.date||t.planned).sort().at(-1)||'日期待定';
   rows.push(`<tr><td>${action('detail',r.title,r.id,'link')}<span class="subtext">${esc(dept(r.department))} · ${esc(r.source)}${taskNumber(r)}${r.owner?' · '+esc(r.owner):''}</span>${persons}</td>
    <td>${aggregate?'科室汇总':r.finished?'已完成':s.events?'已开展':'待开展'}<span class="subtext">${dayText(range)}</span></td>
    <td>${times(s)}<span class="subtext">${known(s)}</span></td>
    <td><div class="row-actions">${tags.map(t=>badge(t,'amber')).join('')||'—'}</div></td>
    <td><div class="row-actions">${action('session',aggregate?'补录明细':'登记场次',r.id,'small')}${action('detail','详情',r.id,'link')}</div></td></tr>`);
  }
  $('#training-count').textContent=rows.length+' 项';
  $('#training-list').innerHTML=(term?'<p class="training-help">只检索已录姓名或工号的名单。仅有汇总或部分签到的场次，不能据此判断个人缺席。</p>':'')+
   (rows.length?`<div class="table-wrap"><table class="training-table"><thead><tr><th>培训主题与科室</th><th>进度与日期</th><th>场次与实到</th><th>待跟进</th><th>操作</th></tr></thead><tbody>${rows.join('')}</tbody></table></div>`:
    data.items.length?empty('未找到匹配的培训','可清除筛选，或核对该场是否已录入名单。',action('reset','清除筛选')):
     empty('还没有培训记录','院级培训按任务登记，科室自办学习按期间汇总。'));
  prepareLedger($('#training-list .training-table'));
 }
 function drawer(title,content,id=''){
  utility(title,`<div class="training-drawer ledger-drawer" data-training-id="${esc(id)}">${content}<p id="training-error" role="alert"></p></div>`,closeTraining);
  const dialog=$('#utility');
  $('#utility-content').scrollTop=0;
  const heading=$('#utility-title');
  heading.tabIndex=-1;heading.focus({preventScroll:true});
 }
 function showError(error){
  if(workstationLocked)return;
  const box=$('#training-error');
  if(!box||!$('#utility').open){toast(error.message);return;}
  box.textContent=error.message;
  box.scrollIntoView({block:'nearest'});
 }
 function detail(r){
  const s=r.stats,summary=r.kind==='department',notice=data.notices.find(n=>n.id===r.notice_id);
  const sessions=r.sessions.map(t=>`<li><div>${esc(describe(t))}<span class="subtext">${t.date?`实到 ${t.count} 人 · 名单 ${t.people.length} 人`:'待开展'}${t.coverage?' · 汇总'+esc(t.coverage):''}${t.planned&&t.date?' · 原计划 '+esc(t.planned):''}</span></div>
   ${action('edit-session',t.date?'查看与修改':'登记实到',t.id,'link')}</li>`).join('');
  const groups=[['待核',s.check],['请假',s.leave],['待补训',s.makeup],['旁听',s.guests],['未考',s.untested],['待补考',s.retake],['完成',s.completed]];
  const missing=s.missing.map(m=>esc((m.session?heading(r.sessions.find(t=>t.id===m.session))+' · ':'')+m.slot));
  const materialCount=data.files.filter(f=>f.item===r.id).length;
  drawer(r.title,`<section id="training-detail">
   <div class="row-actions">${action('edit','修改资料')}${action('copy','沿用到下期')}${action('report','撰写总结')}</div>
   <p>${esc(dept(r.department))} · ${esc(r.source)}${taskNumber(r)} ${r.period?esc(r.period):''} ${r.owner?' · 承办人 '+esc(r.owner):''}</p>
   ${r.audience?`<p>培训对象　${esc(r.audience)}</p>`:''}
   ${notice?`<details class="training-fold"><summary>关联事项　${esc(notice.title)} · 附件 ${notice.files.length} 份</summary>
    ${notice.owners.length?`<p>经办人　${notice.owners.map(id=>esc(person(id))).join('、')}</p>`:''}
    ${notice.departments.length?`<p>配合科室　${notice.departments.map(id=>esc(dept(id))).join('、')}</p>`:''}
    <ul class="training-lines">${notice.files.map(f=>`<li><div>${esc(f.name)} · ${esc(f.reported)}</div>
     <a href="/api/office/file?id=${encodeURIComponent(f.id)}&amp;view=1" rel="noopener" target="_blank">调阅原件</a></li>`).join('')}</ul></details>`:
    r.notice_id?'<p>原关联事项已移除</p>':''}
   ${r.start||r.end?`<p>${summary?'汇总期间':'计划日期'}　${esc(r.start||'待定')} 至 ${esc(r.end||'待定')}</p>`:''}
   ${r.finished?`<p>培训完成　${esc(r.finished)}</p>`:''}
   ${r.report_required?`<p>总结报送　${s.report_pending?badge(r.report_due&&r.report_due<data.today?'报送逾期':'待报送','amber'):'已报送 '+esc(r.reported)} ${r.report_due?' · 期限 '+esc(r.report_due):''}</p>`:''}
   <section class="training-section"><div class="training-line"><h3>${times(s)}</h3>${action('session',summary?'补录明细':'登记场次','','primary')}</div>
   <p>${known(s)}</p>${summary?`<p class="small">原汇总 ${r.events} 场 · ${r.visits} 人次。仅追加明确未含的场次。${s.pending.length?'另有 '+s.pending.length+' 场归属待核。':''}</p>`:''}
   <ul class="training-lines">${sessions||`<li>${summary?'暂未补录逐场明细':'还没有场次，可先登记计划日期。'}</li>`}</ul></section>
   <section class="training-section"><div class="training-line"><h3>应到与考核</h3>${action('roster','核对应到名单')}</div>
   <p>${r.expected.length?`应到 ${r.expected.length} 人 · 已匹配 ${s.covered.length} 人`:'未指定应到范围，按已录签到名单核对。'}</p>
   <div class="training-groups">${groups.map(([label,ids])=>ids.length?`<details><summary>${label} ${ids.length}</summary><p>${[...ids].sort(sortPerson).map(p=>esc(person(p))).join('、')}</p></details>`:'').join('')}</div>
   ${s.incomplete?'<p class="small">有场次名单不全，未匹配人员需核实后再安排补训。</p>':''}
   ${s.subjects.map(g=>`<p>${esc(g.subject)}　合格 ${g.passed.length} · 未考 ${g.untested.length} · 待补考 ${g.retake.length}</p>`).join('')||'<p class="small">需要考核时，在“修改资料”中填写考核项目。</p>'}
   <div class="row-actions">${r.expected.length?action('review','核实请假与补训'):''}${r.subjects.length&&s.covered.length?action('assess','成绩与补考'):''}</div></section>
   <section class="training-section"><div class="training-line"><h3>培训资料 · ${materialCount} 份</h3>${action('files','归档与调阅')}</div>
   ${missing.length?`<p>待补　${missing.join('、')}</p>`:''}</section></section>`,r.id);
 }

 const field=(name,label,value='',attrs='',type='text')=>`<label class="field"><span>${esc(label)}</span><input name="${name}" type="${type}" value="${esc(value)}" ${attrs}></label>`;
 const choose=(name,label,html,attrs='')=>`<label class="field"><span>${esc(label)}</span><select name="${name}" ${attrs}>${html}</select></label>`;
 const area=(name,label,value='',rows=3,max=2000)=>`<label class="field"><span>${esc(label)}</span><textarea name="${name}" rows="${rows}" maxlength="${max}">${esc(value)}</textarea></label>`;
 const dateInput=(name,label,value,required=false)=>field(name,label,value,required?'required':'','date');
 const countInput=(name,label,value='',attrs='')=>field(name,label,value,'min="0" max="10000000" step="1" '+attrs,'number');
 const check=(name,label,on)=>`<label class="training-check"><input type="checkbox" name="${name}" ${on?'checked':''}>${esc(label)}</label>`;
 const back=()=>action('back','返回详情','','link');
 function form(title,r,body,label,collect){
  drawer(title,`<form id="training-form">
   ${r?back():''}${body}
   <div id="training-preview" hidden></div>
   <div class="dialog-foot"><button type="button" class="quiet" data-close="utility">关闭</button><button class="primary" type="submit">${esc(label)}</button></div></form>`,r?.id||'');
  const node=$('#training-form'),dialog=$('#utility'),preview=$('#training-preview');
  node.oninput=e=>{if(!e.target.hasAttribute('data-tr-filter'))preview.hidden=true;};
  node.addEventListener('invalid',event=>{for(let fold=event.target.closest('details');fold;fold=fold.parentElement.closest('details'))fold.open=true;},true);
  node.onsubmit=async event=>{
   event.preventDefault();
   if(busy||workstationLocked)return;
   busy=true;$('#training-error').textContent='';
   const values=new FormData(node);
   node.inert=true;
   let written=false;
   try{
    const draft=await collect(Object.fromEntries(values),node);
    if(!draft||!node.isConnected||workstationLocked)return;
    const {proposal,...payload}=draft;
    if(proposal&&event.submitter?.id!=='training-confirm'){
     preview.hidden=false;
     preview.innerHTML=`<h3>保存前核对</h3><p>${esc(proposal)}</p><button type="submit" id="training-confirm" class="primary">确认保存</button>`;
     return;
    }
    const revision=data.revision;
    const saved=await api('/api/training',{revision,id:r?.id||'',...payload});
    written=true;
    dialog.appDirty=false;
    if(state.revision===revision)state.revision=saved.revision;
    const next=await api('/api/training');
    if(!node.isConnected||workstationLocked||!dialog.open)return;
    setData(next);
    draw();
    const item=byId(saved.id);
    if(payload.action==='upload')files(item,payload.session);
    else detail(item);
    saveReceipt($('#utility .training-drawer'),'afterbegin',saved.before_migration?'已完成首次备份并保存培训记录':'培训记录已保存');
   }catch(error){
    if(written&&!workstationLocked){dialog.close();toast('已保存，刷新失败。请重新打开台账核对。');}
    else showError(error);
   }finally{
    busy=false;node.inert=false;
    if(node.isConnected&&!preview.hidden)$('#training-confirm')?.focus();
   }
  };
  return node;
 }
 function taskForm(existing,kind='task',copy=false){
  const r=copy?null:existing,base=existing||{},aggregate=(base.kind||kind)==='department';
  const source=base.source||(aggregate?'业务学习':'常规培训');
  const first=!r&&!aggregate;
  const noticePairs=[['','不关联办公事项'],...data.notices.map(n=>[n.id,n.title])];
  if(r?.notice_id&&!data.notices.some(n=>n.id===r.notice_id))noticePairs.push([r.notice_id,'原事项已移除']);
  const range=`<div class="training-grid">${dateInput('start',aggregate?'统计开始':'计划开始',r?.start,aggregate)}${dateInput('end',aggregate?'统计结束':'计划结束',r?.end,aggregate)}</div>`;
  const title=copy?'沿用到下期':r?'修改培训资料':aggregate?'登记科室汇总':'新建培训';
  const node=form(title,r,`
   ${copy?'<p class="training-help">沿用培训要求，重新核对日期和人员。原签到、成绩、总结及附件留在上期。</p>':''}
   ${field('title',aggregate?'汇总主题':'培训主题',base.title||(aggregate?'科室业务学习':''),'required maxlength="160"')}
   <div class="training-grid">${choose('department','组织科室',departmentOptions(base.department),'required')}
   ${aggregate?choose('source','学习类别',choices(['专科培训','业务学习','其他'],source)):field('owner','承办人（可选）',base.owner,'maxlength="160"')}</div>
   ${aggregate?range+`<div class="training-grid">${countInput('events','原汇总场次',r?.events,'required')}${countInput('visits','原汇总人次',r?.visits,'required')}</div><p class="small">按科室上报的原数录入。重点场次可在保存后补录，再核对是否已含。</p>`:''}
   ${first?`<div class="training-grid">${dateInput('first_date','首场实际日期',data.today)}${countInput('first_count','首场实到人数','','placeholder="留空只建任务"')}</div>`:''}
   <details class="training-fold" ${r?'open':''}><summary id="training-options">任务来源、考核项目与材料要求</summary>
    <div class="training-grid">${aggregate?field('owner','承办人',base.owner):choose('source','任务来源',choices(data.sources,source))}${field('period','周期（可选）',base.period,'placeholder="例如每年夏季"')}</div>
    ${aggregate?'':range}
    ${field('audience','培训对象',base.audience)}
    ${choose('notice_id','关联已有办公事项',options(noticePairs,r?.notice_id))}
    ${field('subjects','考核项目（用顿号分隔）',listText(base.subjects||[]),'placeholder="心肺复苏、除颤"')}
    <div class="training-grid">${field('materials','整项所需材料',listText(base.materials||(aggregate?['科室台账']:[])),'placeholder="通知、方案、课件"')}
     ${field('session_materials','每场所需材料',listText(base.session_materials||[]),'placeholder="签到表、照片"')}</div>
    <p class="small">材料名称用顿号分隔，只提示已列出的缺项。应到名单与个人应考项目在保存后核对。</p>
    ${dateInput('finished','培训实际完成日',r?.finished)}
    ${check('report_required','需要总结报送',base.report_required)}
    <div class="training-grid" id="training-report-dates">${dateInput('report_due','报送期限',r?.report_due)}${dateInput('reported','实际报送日',r?.reported)}</div>
   </details>
   ${!data.enabled?'<p class="training-help">首次保存会先完整备份本机数据库，再启用培训台账。</p>':''}`,
   data.enabled?'保存':'备份并保存',values=>{
    const entry={kind:aggregate?'department':'task',title:values.title.trim(),department:values.department,
     source:values.source,owner:values.owner,period:values.period,audience:values.audience,notice_id:values.notice_id,
     start:values.start,end:values.end,finished:values.finished,report_required:!!values.report_required,
     report_due:values.report_required?values.report_due:'',reported:values.report_required?values.reported:'',
     subjects:split(values.subjects),materials:split(values.materials),session_materials:split(values.session_materials)};
    if(aggregate)Object.assign(entry,{events:Number(values.events),visits:Number(values.visits)});
    const body={action:'task',entry};
    if(first&&values.first_count!=='')body.first_session={date:values.first_date,count:Number(values.first_count)};
    return body;
   });
  const report=node.elements.report_required;
  const toggle=()=>{$('#training-report-dates').hidden=!report.checked;};
  report.onchange=toggle;toggle();
  node.elements.title.focus();
 }

 function picker(r,initial,requirements=false){
  const host=$('#training-picker');
  const picked=new Set(initial),exceptions=new Map(Object.entries(r.exceptions));
  host.innerHTML=`<div class="training-grid">
   <input type="search" data-tr-filter placeholder="姓名或工号" aria-label="筛选人员">
   <select data-tr-filter aria-label="按所属科室筛选">${departmentOptions('',true)}</select>
  </div>
  <div class="row-actions"><label class="training-check"><input type="checkbox" data-tr-filter>含退休、离职</label>
   ${action('select-visible','全选筛选结果','','link')}${action('clear-visible','取消筛选结果','','link')}
   <span class="count" role="status"></span></div>
  <div class="training-picks"></div>`;
  const [search,department,inactive]=host.querySelectorAll('[data-tr-filter]');
  const list=host.querySelector('.training-picks'),message=host.querySelector('[role=status]');
  let visible=[];
  const status=()=>{message.textContent=`匹配 ${visible.length} 人 · 共选 ${picked.size} 人`;};
  function drawPeople(){
   visible=data.people.filter(p=>(inactive.checked||isEmployed(p)||picked.has(p.id))&&
    (!department.value||department.value===p.department)&&filtered(person(p.id),search.value));
   list.innerHTML=visible.map(p=>{
    const enabled=picked.has(p.id);
    const needs=exceptions.get(p.id)||r.subjects;
    return `<div class="training-pick">
     <label class="training-check"><input type="checkbox" data-person-id="${esc(p.id)}" ${enabled?'checked':''}>
     <span>${esc(person(p.id))}<small>${esc(departments.get(p.department)?.name||'未定科')} · ${esc(p.category)}</small></span></label>
     ${requirements&&r.subjects.length?`<div class="row-actions" ${enabled?'':'hidden'}>${r.subjects.map(s=>`<label class="training-check"><input type="checkbox" data-subject="${esc(s)}" ${needs.includes(s)?'checked':''}>${esc(s)}</label>`).join('')}</div>`:''}
     </div>`;
   }).join('')||'<p class="small">没有匹配的人员。请核对工号和筛选条件。</p>';
   status();
  }
  for(const input of [search,department,inactive])input.oninput=drawPeople;
  list.onchange=event=>{
   const row=event.target.closest('.training-pick'),box=row.querySelector('[data-person-id]'),id=box.dataset.personId;
   if(event.target===box){
    if(box.checked)picked.add(id);else picked.delete(id);
    const needs=row.querySelector('.row-actions');if(needs)needs.hidden=!box.checked;
   }else exceptions.set(id,[...row.querySelectorAll('[data-subject]:checked')].map(n=>n.dataset.subject));
   status();
  };
  for(const button of host.querySelectorAll('button'))button.onclick=()=>{
   for(const p of visible)if(button.dataset.tr==='select-visible')picked.add(p.id);else picked.delete(p.id);
   $('#utility').appDirty=true;$('#training-preview').hidden=true;drawPeople();
  };
  drawPeople();
  return ()=>({ids:[...picked],exceptions:Object.fromEntries([...exceptions].filter(([id,names])=>picked.has(id)&&names.length!==r.subjects.length))});
 }
 function roster(r){
  const preview=()=>{
   const {ids,exceptions}=selection();
   const remaining=new Set(ids);
   const removed=r.expected.filter(id=>!remaining.has(id));
   const target=ids.map(id=>person(id)+(exceptions[id]?'（'+(listText(exceptions[id])||'免考')+'）':''));
   return {action:'task',entry:{expected:ids,exceptions},
    proposal:`应到 ${ids.length} 人\n${target.join('、')||'不指定应到范围'}${removed.length?'\n移出名单并清除相应请假或补训标记　'+removed.map(person).join('、'):''}`};
  };
  form('核对应到名单',r,`<p>同一任务参加任一批次即可匹配应到。未指定时只统计实到。</p>
   ${r.subjects.length?'<p class="small">勾选人员后，可逐人调整应考项目。取消全部项目表示该人只需参加培训。</p>':''}<div id="training-picker"></div>`,
   '预览应到名单',preview);
  const selection=picker(r,r.expected,true);
 }
 function sessionForm(r,entry){
  const t=entry||{},aggregate=r.kind==='department';
  const roster=t.people||[];
  const count=roster.length&&t.count===roster.length||!t.date?'':t.count;
  form(entry?'查看与修改场次':aggregate?'补录重点场次':'登记培训场次',r,`
   <p>${esc(r.title)}${aggregate?' · '+esc(r.start)+' 至 '+esc(r.end):''}</p>
   ${field('label','场次或批次（同日多场时区分）',t.label,'maxlength="160" placeholder="例如第 1 批 · 上午"')}
   <div class="training-grid">${dateInput('planned','计划日期',t.planned)}${dateInput('date','实际日期',t.date??data.today)}
   ${countInput('count','实到人数',count,'placeholder="留空按签到名单计算"')}${check('makeup','本场为补训',t.makeup)}</div>
   <p class="small">只排计划时请留空实际日期及人数。名单不完整时，请填实到总人数。单独补考在“成绩与补考”登记。</p>
   ${aggregate?choose('coverage','科室原汇总是否已含本场',options([['待核','待核 · 暂不追加'],['已含','已含 · 不重复计入'],['未含','未含 · 另计场次和人次']],t.coverage||'待核')):''}
   <details class="training-fold" ${roster.length?'open':''}><summary id="training-signin">签到名单（可选）</summary><div id="training-picker"></div></details>`,
   '核对并保存',v=>{
    const {ids}=selection(),next={id:t.id||'',label:v.label.trim(),date:v.date,planned:v.planned,makeup:!!v.makeup,
     coverage:v.coverage||'',count:v.count!==''?Number(v.count):ids.length||null,people:ids};
    const body={action:'session',entry:next};
    if(ids.length||roster.length){
     const removed=roster.filter(id=>!ids.includes(id));
     body.proposal=`${describe(next)}　实到 ${next.count||0} 人，名单 ${ids.length} 人\n${ids.map(person).join('、')}${removed.length?'\n移出名单　'+removed.map(person).join('、'):''}`;
    }
    return body;
   });
  const selection=picker(r,roster);
 }
 function reviews(r){
  const absent=[...r.stats.check,...r.stats.leave,...r.stats.makeup];
  form('核实请假与补训',r,`<p>先核实未匹配人员，补签或参加其他批次后自动从待跟进名单移出。</p>
   ${absent.map((id,i)=>choose('review'+i,person(id),options([['','待核'],['请假','请假'],['需补训','需补训']],r.reviews[id]))).join('')||'<p>当前应到人员都已匹配。</p>'}`,
   '核对并保存',v=>{
    const updates=Object.fromEntries(absent.map((id,i)=>[id,v['review'+i]]).filter(([,value])=>value));
    return {action:'review',reviews:updates,proposal:absent.map(id=>person(id)+' · '+(updates[id]||'待核')).join('\n')};
   });
 }
 function assess(r,retakesOnly=false){
  const rows=[];
  for(const item of r.stats.subjects)for(const [key,status] of [['retake','待补考'],['untested','未考'],['passed','已合格']]){
   for(const id of [...item[key]].sort(sortPerson))rows.push({id,subject:item.subject,status});
  }
  if(!rows.length){toast('已签到人员没有应考项目。');return;}
  const attempts=r.attempts.slice().reverse().map(a=>`<li><div>${esc(person(a.person))} · ${esc(a.subject)}
   <span class="subtext">考核日 ${esc(a.date)} · 登记于 ${esc(a.created)}</span></div><span>${esc(a.result)} ${esc(a.score)}</span></li>`).join('');
  const node=form('成绩与补考',r,`<p>只填本次结果。每次保存追加记录，同一项目以最近考核日期为准，同日取最后一次。单独补考不增加场次。</p>
   ${dateInput('date','考核或补考日期',data.today,true)}
   <div class="training-grade-filter">
    <input type="search" aria-label="按人员筛选成绩" placeholder="姓名或工号" data-tr-filter>
    <select aria-label="筛选项目" data-tr-filter>${options([['','全部项目'],...r.subjects.map(s=>[s,s])],'')}</select>
    <select aria-label="筛选考核状态" data-tr-filter>${choices(['全部状态','未考','待补考','已合格'],'全部状态')}</select>
   </div>
   <div class="row-actions">${action('pass-visible','将筛选中未考者填为合格','','link')}<span role="status" id="training-entered" class="count"></span></div>
   <div class="training-picks" id="training-grades">${rows.map(({id,subject,status})=>{
    const label=esc(person(id)+' · '+subject);
    return `<div class="training-grade"><div>${esc(person(id))}<span class="subtext">${esc(subject)} · ${status}</span></div>
     <select data-result aria-label="${label} 考核结果">${options([['','暂不录入'],['合格','合格'],['未合格','未合格']],'')}</select>
     <input data-score inputmode="decimal" maxlength="20" aria-label="${label} 分数" placeholder="分数可选"></div>`;
   }).join('')}</div>
   <details class="training-fold"><summary>考核与补考历史 · ${r.attempts.length} 条</summary>
    <ul class="training-lines" id="training-attempts">${attempts||'<li>暂无记录</li>'}</ul></details>`,
   '预览成绩',v=>{
    const attempts=[];
    for(const [i,line] of lines.entries()){
     const result=line.querySelector('[data-result]').value,score=line.querySelector('[data-score]').value.trim();
     if(!result&&score)throw Error(person(rows[i].id)+' · '+rows[i].subject+' 已填分数，请同时选择考核结果');
     if(result)attempts.push({person:rows[i].id,subject:rows[i].subject,result,score,date:v.date});
    }
    if(!attempts.length)throw Error('请至少填写一项考核结果');
    return {action:'assess',attempts,proposal:`${v.date}　共 ${attempts.length} 项，包含已填写后被筛选隐藏的结果。\n`+
     attempts.map(x=>[person(x.person),x.subject,x.result,x.score].filter(Boolean).join(' · ')).join('\n')};
   });
  const lines=[...node.querySelectorAll('.training-grade')];
  const [q,subject,status]=node.querySelectorAll('[data-tr-filter]');
  if(retakesOnly)status.value='待补考';
  const paint=()=>{
   let count=0;
   for(const [i,line] of lines.entries()){
    const row=rows[i];
    line.hidden=!filtered(person(row.id),q.value)||!!subject.value&&subject.value!==row.subject||status.value!=='全部状态'&&row.status!==status.value;
    if(line.querySelector('[data-result]').value)count++;
   }
   $('#training-entered').textContent='已填 '+count+' 项';
  };
  node.addEventListener('input',paint);
  node.querySelector('[data-tr="pass-visible"]').onclick=()=>{
   for(const [i,line] of lines.entries())if(!line.hidden&&rows[i].status==='未考'&&!line.querySelector('[data-result]').value)line.querySelector('[data-result]').value='合格';
   $('#utility').appDirty=true;$('#training-preview').hidden=true;paint();
  };
  paint();
 }

 function files(r,session=''){
  const records=data.files.filter(f=>f.item===r.id),counts=new Map();
  const list=records.map(f=>{
   const label=f.session?describe(r.sessions.find(s=>s.id===f.session)):'整项资料';
   const path='/api/training/file?id='+encodeURIComponent(f.id);
   const key=JSON.stringify([f.session,f.slot,f.name]),version=(counts.get(key)||0)+1;counts.set(key,version);
   return `<li data-training-file><div><strong>${esc(f.name)}</strong> · 第 ${version} 版
    <span class="subtext">${esc(label)} · ${esc(f.slot)} · 收到 ${esc(f.reported)}</span>
    <span class="subtext">${esc(f.uploaded)} · ${Math.ceil(f.size/1024)} KB ${esc(f.note)}</span></div>
    <span class="row-actions"><a href="${path}&amp;view=1" target="_blank" rel="noopener">调阅</a>
     <a href="${path}" download="${esc(f.name)}">下载</a></span></li>`;
  }).reverse().join('');
  const node=form('归档与调阅',r,`<p>同一份通知、方案或课件按整项保存。签到和照片可归到具体场次，同名资料保留各版。</p>
   ${choose('session','资料归属',options([['','整项资料'],...r.sessions.map(s=>[s.id,describe(s)])],session))}
   <div class="training-grid">${field('slot','资料类别','','list="training-slots" placeholder="例如通知、签到表" required maxlength="60"')}
   <datalist id="training-slots"></datalist>${dateInput('reported','收到日期',data.today,true)}</div>
   <div class="training-slot-hints small"></div>
   <label class="field"><span>选择文件（每份不超过 10 MB）</span><input name="file" type="file" required accept="${OfficeUI.fileTypes}"></label>
   ${field('note','版本说明（可选）','','maxlength="1000"')}
   <ul class="training-lines">${list||'<li>暂无已归档资料</li>'}</ul>`,'归档文件',async v=>({
    action:'upload',name:v.file.name,slot:v.slot.trim(),reported:v.reported,note:v.note,session:v.session,file:await fileBase64(v.file)
   }));
  const change=()=>{
   const session=node.elements.session.value,required=session?r.session_materials:r.materials;
   const names=[...new Set([...required,...(session?['签到表','照片','考核资料']:['通知','方案','课件','科室台账','总结','报送回执'])])];
   $('#training-slots').innerHTML=options(names,'');
   const missing=r.stats.missing.filter(m=>m.session===session).map(m=>m.slot);
   node.querySelector('.training-slot-hints').textContent=missing.length?'待补　'+listText(missing):'';
   node.elements.slot.value=missing[0]||'';
  };
  node.elements.session.onchange=change;change();
 }
 function taskText(r,issues,follow){
  const s=r.stats;
  return [r.title+' · 培训总结',dept(r.department)+' · '+r.source,r.audience?'培训对象　'+r.audience:'',
   [r.start,r.end].filter(Boolean).join(' 至 '),times(s)+'，'+known(s)+'。',
   ...(s.pending.length?['另有 '+s.pending.length+' 场需核对是否已含在科室汇总中。']:[]),
   r.expected.length?`应到 ${r.expected.length} 人，已匹配 ${s.covered.length} 人，旁听 ${s.guests.length} 人，待核 ${s.check.length} 人，待补训 ${s.makeup.length} 人，请假 ${s.leave.length} 人。`:'',
   ...s.subjects.map(g=>`${g.subject}　合格 ${g.passed.length} 人，未考 ${g.untested.length} 人，待补考 ${g.retake.length} 人。`),
   r.subjects.length?`按个人要求完成 ${s.completed.length} 人。`:'',
   s.missing.length?'待补材料　'+s.missing.map(m=>m.slot).join('、'):'',
   '存在问题　'+issues,'后续安排　'+follow].filter(Boolean).join('\n');
 }
 function report(r){
  const node=form('培训总结',r,`
   ${area('issues','存在问题',r.issues,2)}${area('follow_up','后续安排',r.follow_up,2)}
   <div class="row-actions">${action('regenerate','按当前台账重新生成')}${action('word','导出 Word')}</div>
   <p class="small">保存后保留本次正文，台账变化后可重新生成。报送期限与实际报送日请在“修改资料”中登记。</p>
   ${area('report','本地总结正文',r.report||taskText(r,r.issues,r.follow_up),12,50000)}`,'保存总结',
   v=>({action:'task',entry:{report:v.report,issues:v.issues,follow_up:v.follow_up}}));
  node.querySelector('[data-tr="regenerate"]').onclick=()=>{
   const {report,issues,follow_up}=node.elements;
   if(report.value&&report.value!==taskText(r,r.issues,r.follow_up)&&!confirm('重新生成将替换当前正文，是否继续？'))return;
   report.value=taskText(r,issues.value,follow_up.value);$('#utility').appDirty=true;
  };
 }
 function period(){
  const department=$('#training-department').value;
  drawer('期间培训总结',`<form id="training-period">
   <div class="training-grid">${dateInput('start','开始日期',data.today.slice(0,8)+'01',true)}${dateInput('end','结束日期',data.today,true)}</div>
   ${choose('department','组织科室',departmentOptions(department,true))}
   ${action('generate','生成本地总结','','primary')}
   <div id="training-period-draft"></div></form>`);
  const node=$('#training-period'),draft=$('#training-period-draft');
  let changed=false;
  node.onsubmit=event=>event.preventDefault();
  for(const control of node.querySelectorAll('input,select')){
   control.setAttribute('data-tr-filter','');
   control.oninput=()=>{draft.querySelector('[data-tr="word"]')?.setAttribute('disabled','');};
  }
  node.querySelector('[data-tr="generate"]').onclick=async()=>{
   if(!node.reportValidity()||busy)return;
   if(changed&&!confirm('重新生成将替换编辑的期间总结，是否继续？'))return;
   busy=true;node.inert=true;$('#training-error').textContent='';
   let body=null;
   try{
    const params=new URLSearchParams(new FormData(node)),d=params.get('department');
    const s=await api('/api/training/summary?'+params);
    if(!node.isConnected||workstationLocked)return;
    if(data.revision!==s.revision)throw Error('培训资料已变化，请刷新台账后重新生成。');
    const title=t=>data.taskNumbers.has(t.id)?t.title+' · 编号 '+data.taskNumbers.get(t.id):t.title;
    const text=[(d?dept(d):'全院')+'培训总结',s.start+' 至 '+s.end,times(s)+'，'+known(s)+'。',
     s.partial.length?'另有 '+s.partial.length+' 份科室汇总跨越统计边界，未拆入本期。':'',
     s.pending.length?'另有 '+s.pending.length+' 场需核对是否已计入汇总，暂未叠加。':'',
     '培训明细',...s.items.map(t=>dept(t.department)+' · '+title(t)+'　'+times(t)+(t.partial?'（跨期汇总待核）':'')),
     s.subjects.length?'考核情况（按考核日期，每项任务内取个人各项本期最后一次结果）':'',
     ...s.subjects.map(g=>`${g.subject}　合格 ${g.passed} 人次，未合格 ${g.failed} 人次。`),
     '存在问题',...s.items.filter(t=>t.issues).map(t=>title(t)+'　'+t.issues),
     '后续安排',...s.items.filter(t=>t.follow_up).map(t=>title(t)+'　'+t.follow_up)].filter(Boolean).join('\n');
    draft.innerHTML=`<label class="field"><span>期间总结（编辑后导出留存）</span><textarea rows="14" id="training-period-text">${esc(text)}</textarea></label>${action('word','导出 Word')}`;
    body=draft.querySelector('textarea');
    body.oninput=()=>{changed=true;};
    changed=false;$('#utility').appDirty=false;
   }catch(error){showError(error);}finally{node.inert=false;busy=false;}
   if(body?.isConnected&&!workstationLocked&&$('#utility').open){
    body.focus({preventScroll:true});body.setSelectionRange(0,0);
    body.scrollIntoView({block:'start'});
   }
  };
 }
 async function word(){
  const text=$('#training-period-text')?.value??$('#training-form [name=report]').value;
  busy=true;
  try{await keepUtilityOpen(()=>OfficeUI.word('业务培训总结',text));}finally{busy=false;}
 }
 document.addEventListener('click',async event=>{
  const b=event.target.closest('[data-tr]');
  if(!b||busy||workstationLocked)return;
  if(!b.closest('.training-drawer')&&personnelTab!=='training')return;
  const taskId=b.closest('.training-drawer')?.dataset.trainingId||b.dataset.key;
  const r=data&&byId(taskId);
  if(!b.closest('#utility'))returnFocus=b;
  try{
   switch(b.dataset.tr){
    case 'reload':go('people/training');break;
    case 'reset':
     for(const input of $$('.training-filters input'))input.value='';
     for(const select of $$('.training-filters select'))select.selectedIndex=0;
     draw();$('#training-query').focus();break;
    case 'new':taskForm(null);break;
    case 'department':taskForm(null,'department');break;
    case 'detail':detail(r);break;
    case 'back':
     if(!$('#utility').appDirty||confirm('有未保存的内容，确定放弃？'))detail(r);
     break;
    case 'edit':taskForm(r);break;
    case 'copy':taskForm(r,r.kind,true);break;
    case 'session':sessionForm(r);break;
    case 'edit-session':sessionForm(r,r.sessions.find(t=>t.id===b.dataset.key));break;
    case 'roster':roster(r);break;
    case 'assess':assess(r);break;
    case 'review':reviews(r);break;
    case 'files':files(r);break;
    case 'report':report(r);break;
    case 'period':period();break;
    case 'word':await word();break;
   }
  }catch(error){showError(error);}
 });
 function closeTraining(){
  const trigger=returnFocus;
  returnFocus=null;
  if(personnelTab!=='training')return;
  const {tr,key}=trigger?.dataset||{};
  // 同一任务的标题和行尾“详情”是两个不同的键盘位置。
  const actions=trigger?.closest('.row-actions')?'.row-actions ':'';
  const same=key&&`#training-list ${actions}[data-tr="${CSS.escape(tr)}"][data-key="${CSS.escape(key)}"]`;
  restoreLedgerAction(trigger,same,'#training-query');
 }
 return {render,clearSession,busy:()=>busy};
})();


/* 医政管理 · one consultation per event, even when several hospitals are invited. */
const ConsultationUI=(()=>{
 const path='/api/consultations';
 const kinds=['MDT','外请来院','本院外出'];
 const labels={MDT:'院内 MDT',外请来院:'外请来院',本院外出:'本院外出'};
 const metrics={held:'已举行',mdt:'院内 MDT',cases:'讨论例次',incoming:'含外请',outgoing:'本院外出',missing:'材料待补'};
 const filters=['待确认','已举行','已取消','材料待补','返院待核'];
 const action=(key,label,style='',id='')=>`<button type="button" data-consult="${key}" data-key="${esc(id)}" class="${style}">${esc(label)}</button>`;
 const choices=(values,current='',names={})=>values.map(v=>`<option value="${esc(v)}" ${v===current?'selected':''}>${esc(names[v]??v)}</option>`).join('');
 const check=(key,value,yes,label)=>`<label class="consult-check"><input type="checkbox" name="${key}" value="${esc(value)}" ${yes?'checked':''}>${esc(label)}</label>`;
 const text=(key,label,value='',type='text',extra='')=>`<label class="field">${esc(label)}<input name="${key}" type="${type}" value="${esc(value)}" ${extra}></label>`;
 const pick=(key,label,content,extra='')=>`<label class="field">${esc(label)}<select name="${key}" ${extra}>${content}</select></label>`;
 const selected=(node,name)=>[...node.querySelectorAll(`input[name="${name}"]:checked`)].map(n=>n.value);
 const val=(node,name)=>node.querySelector(`[name="${name}"]`).value.trim();
 const dept=id=>departments.get(id)?.name||'原科室';
 const doctor=id=>{const p=staff.get(id);return p?p.name+' · '+p.employee_no:'原医师';};
 const record=id=>data.items.find(r=>r.id===id);
 let data,staff,departments,month='',metric='',query='',kind='',status='',sequence=0,origin=null,previewURL='',busy=false;
 function setData(next){
  data=next;month=next.summary.month;
  staff=new Map(data.people.map(r=>[r.id,r]));departments=new Map(data.departments.map(r=>[r.id,r]));
 }
 function resetFilters(){metric=query=kind=status='';}
 function clearSession(){
  releaseInlineToast();
  ++sequence;clearPreview();data=staff=departments=origin=null;month='';resetFilters();busy=false;
 }
 async function render(value=month){
  releaseInlineToast();
  const target=OfficeTrip.destination('consultations');
  if(target){value=target;resetFilters();}
  const turn=++sequence;
  $('#actions').innerHTML='';
  $('#content').innerHTML='<p class="panel-body" role="status">正在读取会诊台账…</p>';
  try{
   const next=await api(path+(value?'?month='+encodeURIComponent(value):''));
   if(page!=='consultations'||turn!==sequence||workstationLocked)return;
   setData(next);layout();OfficeTrip.link();
   if(target){OfficeTrip.arrive();report();OfficeTrip.inDrawer();}
  }catch(error){
   if(page==='consultations'&&turn===sequence&&!workstationLocked)$('#content').innerHTML=empty('会诊台账暂未载入',error.message,action('reload','重新加载'));
  }
 }
 function layout(){
  const feedback=$('.consult-ledger > #toast');
  $('#actions').innerHTML=action('report','查看月报')+action('new','＋ 登记会诊','primary');
  $('#content').innerHTML=`<section class="panel metric-strip consult-summary" aria-label="按月统计">
   <label class="field">统计月份<input id="consult-month" type="month" value="${esc(month)}"></label>
   ${Object.entries(metrics).map(([key,label])=>`<button type="button" data-consult-metric="${key}" aria-pressed="${metric===key}">
    <span>${label}</span><strong class="${data.summary.counts[key]===0?'is-zero':''}">${data.summary.counts[key]}</strong></button>`).join('')}</section>
   <section class="panel consult-ledger"><div class="panel-head"><h2>会诊台账</h2><span id="consult-result" role="status"></span></div>
   <div class="toolbar">
    <input type="search" class="search" id="consult-query" aria-label="搜索会诊" placeholder="申请单编号、科室、医院、医师或工号" value="${esc(query)}">
    <select id="consult-kind" aria-label="会诊类型"><option value="">全部类型</option>${choices(kinds,kind,labels)}</select>
    <select id="consult-status" aria-label="会诊进度"><option value="">全部进度</option>${choices(filters,status)}</select>
    ${action('reset','清除筛选','quiet')}</div>
    <div id="consult-list"></div></section>`;
  if(feedback)$('#consult-list').before(feedback);
  $('#consult-month').onchange=e=>{if(e.target.value){resetFilters();render(e.target.value);}};
  $('#consult-query').oninput=e=>{query=e.target.value;drawList();};
  $('#consult-kind').onchange=e=>{kind=e.target.value;drawList();};
  $('#consult-status').onchange=e=>{status=e.target.value;drawList();};
  drawList();
 }
 function drawList(){
  const ids=metric?new Set(data.summary.ids[metric]):null;
  const perCase=metric==='cases';
  const source=perCase?data.items.flatMap(r=>(data.summary.case_indices[r.id]||[])
   .map(i=>({...r,cases:[r.cases[i]]}))):data.items;
  const term=query.toLowerCase().trim();
  const rows=source.filter(r=>{
   if(ids&&!ids.has(r.id))return false;
   if(kind&&(kind==='外请来院'?r.kind==='本院外出'||!r.partners.length:kind!==r.kind))return false;
   if(status&&(status==='材料待补'?!r.missing.length:status==='返院待核'?!r.reports_due.length:r.status!==status))return false;
   return !term||[r.serial,r.location,r.planned,r.actual,dept(r.department),...r.invited.map(dept),...r.attended.map(dept),
    ...r.people.map(doctor),...r.doctors.map(d=>doctor(d.person)),...r.cases.map(c=>c.number),
    ...r.partners.flatMap(p=>[p.hospital,p.experts,p.reference])].some(s=>s.toLowerCase().includes(term));
  });
  $('#consult-result').textContent=(metric?month+' · '+metrics[metric]:'全部月份')+'　'+rows.length+(perCase?' 例次':' 条');
  $('#consult-list').innerHTML=rows.length?`<div class="table-wrap"><table class="consult-table">
   <thead><tr><th>日期与类型</th><th>本院科室</th><th>${perCase?'实际讨论申请单':'申请单或对方医院'}</th><th>进度</th><th>材料与跟进</th><th>操作</th></tr></thead>
   <tbody>${rows.map(r=>{
    const hospitals=r.partners.map(p=>p.hospital).join('、');
    const numbers=r.cases.map(c=>c.number).join('、');
    const attendance=r.kind==='本院外出'?r.doctors.map(d=>doctor(d.person)).join('、'):r.status==='已举行'?
      '实到 '+r.attended.length+' 科 · '+r.people.length+' 人':'通知 '+r.notified.length+' / '+r.invited.length+' 科';
    return `<tr data-consult-row="${esc(r.id)}">
     <td><strong>${esc(r.actual||r.planned)}</strong><span class="subtext">${labels[r.kind]}${r.kind==='MDT'&&hospitals?' · 外请':''}</span></td>
     <td>${esc(dept(r.department))}<span class="subtext">${esc(r.location||r.time)}</span></td>
     <td>${esc(numbers||hospitals||r.serial||'待补充')}<span class="subtext">${esc(numbers?hospitals:hospitals?r.serial:'')}</span></td>
     <td>${badge(r.status,r.status==='已举行'?'blue':r.status==='待确认'?'amber':'gray')}<span class="subtext">${esc(attendance)}</span></td>
     <td>${r.missing.length?badge('待补 '+r.missing.length+' 项','amber'):r.archived?'已归档':r.partners.length?'材料已齐':'—'}
     ${r.reports_due.length?`<span class="subtext">${r.reports_due.length} 人待核报告</span>`:''}</td>
     <td>${action('detail','查看','link',r.id)}</td></tr>`;
   }).join('')}</tbody></table></div>`:
   data.items.length?empty('没有匹配的会诊','可清除筛选，按申请单编号跨月查找。',action('reset','查看全部')):empty('还没有会诊记录','登记一次协调，举行后再补充实到名单和归档资料。');
  prepareLedger($('#consult-list .consult-table'),0);
 }
 function drawer(title,html,id=''){
  clearPreview();
  utility(title,`<div class="ledger-drawer consult-drawer" data-event="${esc(id)}">${html}<p id="consult-error" class="form-error" role="alert"></p></div>`,closeConsultation);
  $('#utility-content').scrollTop=0;
  $('#utility .close').focus({preventScroll:true});
 }
 function fail(error){
  if(workstationLocked)return;
  const output=$('#consult-error');
  if(!output){toast(error.message);return;}
  output.textContent=error.message;
  if(error.status===409)output.insertAdjacentHTML('beforeend',action('refresh','核对最新记录','quiet'));
  output.scrollIntoView({block:'nearest'});
 }
 function reportRows(){
  const summary=data.summary;
  const values=r=>[r.held,r.mdt,r.cases,r.incoming,r.outgoing];
  return [['科室','场次','MDT','例次','含外请','外出'],['全院',...values(summary.counts)],
   ...Object.entries(summary.departments).map(([id,row])=>[dept(id),...values(row)])];
 }
 function report(){
  const s=data.summary.counts;
  drawer(month+' 会诊月报',`<div id="consult-report"><p>实际举行 ${s.held} 场，其中 MDT ${s.mdt} 场，讨论 ${s.cases} 例次。</p>
   <div class="table-wrap"><table>${reportRows().map((row,i)=>`<tr>${row.map(t=>i?`<td>${esc(t)}</td>`:`<th>${esc(t)}</th>`).join('')}</tr>`).join('')}</table></div>
   <p>按计划日期另列待确认 ${s.pending} 场、已取消 ${s.cancelled} 场。当前材料待补 ${s.missing} 场。</p>
   <p class="small">已举行按实际日期统计。MDT 同场外请计入两个分项，全院只计一场。讨论例次不代表去重人数。</p>
   <div class="dialog-foot">${action('export','导出月报 CSV','primary')}</div></div>`);
 }
 function exportReport(){
  const safe=x=>'"'+String(x).replace(/^\s*[=+@-]/,"'$&").replaceAll('"','""')+'"';
  const rows=reportRows(),s=data.summary.counts;
  rows.unshift([month+' 会诊月报']);
  rows.push([],['计划待确认',s.pending],['已取消',s.cancelled],['材料待补',s.missing],['MDT 与外请可重叠，全院按实际举行场次去重。']);
  const file=new Blob(['\ufeff'+rows.map(row=>row.map(safe).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'});
  const a=document.createElement('a');a.href=URL.createObjectURL(file);a.download=month+'-会诊月报.csv';a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);
 }

 function caseRow(c={}){
  return `<div class="consult-case">${text('case-number','申请单编号',c.number||'','text','maxlength="64"')}
   ${check('discussed','yes',c.discussed,'已讨论')}${action('remove','移除','quiet')}</div>`;
 }
 function hospitalRow(p={},bound=false){
  return `<fieldset class="consult-partner" data-id="${esc(p.id||'')}"><legend>院际协作</legend><div class="consult-grid">
   ${text('hospital','对方医院',p.hospital||'','text','list="consult-hospitals" maxlength="100" required '+(bound?'readonly':''))}
   <div data-inbound>${text('experts','来院医师',p.experts||'','text','maxlength="200"')}</div>
   ${pick('approval','审批进度',choices(['待审批','已通过','未通过'],p.approval))}
   ${pick('method','审批途径',choices(['','纸质','钉钉'],p.method,{'':'待核对'}))}
   ${text('reference','纸质存放位置或钉钉流程编号',p.reference||'','text','maxlength="100"')}
   ${text('notice','会后通报日期',p.notice||'','date')}
   </div>${bound?'<p class="small">已有原档，保留医院归属。</p>':action('remove','移除医院','quiet')}</fieldset>`;
 }
 function doctorRow(d={}){
  const options=data.people.filter(p=>p.category==='医生'||p.id===d.person).map(p=>`<option value="${esc(p.id)}" ${p.id===d.person?'selected':''}>${esc(doctor(p.id))} · ${esc(dept(p.department))}</option>`).join('');
  return `<fieldset class="consult-doctor"><legend>派出与返院报告</legend><div class="consult-grid">
   ${pick('doctor','派出医师','<option value="">请选择医师</option>'+options,'required')}
   ${text('returned','实际返院日期',d.returned||'','date')}
   ${text('department_report','向科室报告日期',d.department_report||'','date')}
   ${text('office_report','向医务管理部门报告日期',d.office_report||'','date')}
   </div>${action('remove','移除医师','quiet')}</fieldset>`;
 }
 function edit(r){
  const x=r||{kind:'MDT',planned:data.today,status:'待确认',cases:[],partners:[],doctors:[],invited:[],notified:[],attended:[],people:[]};
  const hospitals=[...new Set(data.items.flatMap(row=>row.partners.map(p=>p.hospital)))];
  const list=data.departments.filter(d=>d.status==='启用'||[x.department,...x.invited,...x.attended].includes(d.id));
  const depOptions=list.map(d=>`<option value="${esc(d.id)}" ${x.department===d.id?'selected':''}>${esc(d.name)}</option>`).join('');
  drawer(r?'更新会诊':'登记会诊',`<form id="consult-form" autocomplete="off">
   <div class="consult-grid">
   ${pick('kind','会诊类型',choices(kinds,x.kind,labels),r?'disabled':'')}
   ${pick('department','本院科室','<option value="">请选择科室</option>'+depOptions,'required')}
   ${text('planned','计划日期',x.planned,'date','required') }${text('time','计划时间',x.time,'time')}
   ${text('location','地点',x.location,'text','maxlength="100"') }${text('serial','经办编号',x.serial,'text','maxlength="64"')}
   ${pick('status','举行情况',choices(['待确认','已举行','已取消'],x.status))}
   <div data-held>${text('actual','实际举行日期',x.actual,'date')}</div>
   </div>
   <section class="consult-block" data-mdt><div class="consult-line"><h3>讨论病例</h3>${action('add-case','＋ 添加申请单','link')}</div>
    <p class="small">只填申请单编号，保留前导零。请勿录入姓名、诊断或病历。</p>
    <div id="consult-cases">${(x.cases.length?x.cases:[{}]).map(caseRow).join('')}</div>
   </section>
   <section class="consult-block" data-inbound>
    <details id="consult-depts"><summary>拟邀与实到科室</summary><div class="consult-picks">
     ${list.map(d=>`<div class="consult-line"><span>${esc(d.name)}</span>
      ${check('invited',d.id,x.invited.includes(d.id),'拟邀') }${check('notified',d.id,x.notified.includes(d.id),'已通知')}
      ${check('attended',d.id,x.attended.includes(d.id),'实到')}</div>`).join('')}</div></details>
    <details id="consult-people" data-held><summary>实到人员</summary>
     <input type="search" id="consult-person-query" aria-label="检索实到人员" placeholder="姓名或工号">
     <div class="consult-picks">${data.people.map(p=>check('people',p.id,x.people.includes(p.id),doctor(p.id)+' · '+dept(p.department))).join('')}</div></details>
   </section>
   <section class="consult-block"><div class="consult-line"><h3 id="consult-partner-title">外请来院</h3>${action('add-hospital','＋ 添加医院','link')}</div>
    <datalist id="consult-hospitals">${hospitals.map(h=>`<option value="${esc(h)}"></option>`).join('')}</datalist>
    <div id="consult-hospital-rows">${x.partners.map(p=>hospitalRow(p,x.files.some(f=>f.partner===p.id))).join('')}</div>
   </section>
   <section class="consult-block" data-outbound><div class="consult-line"><h3>外出医师</h3>${action('add-doctor','＋ 添加医师','link')}</div>
    <div id="consult-doctors">${x.doctors.map(doctorRow).join('')}</div>
   </section>
   <div class="consult-block">${text('archived','资料归档日期',x.archived,'date')}</div>
   <div id="consult-preview" hidden></div>
   <div class="dialog-foot">${r?action('back','返回详情','quiet'):'<button type="button" data-close="utility">取消</button>'}
    <button type="submit" class="primary">核对并保存</button></div></form>`,r?.id);
  const form=$('#consult-form'),preview=$('#consult-preview');
  const blocks=(selector,visible)=>form.querySelectorAll(selector).forEach(node=>node.hidden=!visible);
  const type=()=>val(form,'kind');
  function adjust(){
   const out=type()==='本院外出',held=val(form,'status')==='已举行';
   if(type()!=='MDT'&&!$('.consult-partner'))$('#consult-hospital-rows').insertAdjacentHTML('beforeend',hospitalRow());
   if(out&&!$('.consult-doctor'))$('#consult-doctors').insertAdjacentHTML('beforeend',doctorRow());
   blocks('[data-mdt]',type()==='MDT');blocks('[data-held]',held);blocks('[data-inbound]',!out);blocks('[data-outbound]',out);
   $('#consult-partner-title').textContent=out?'邀请医院':'外请来院';
   blocks('[data-consult="add-hospital"]',!out);
   form.querySelectorAll('[name=discussed],[name=attended]').forEach(n=>n.disabled=!held);
   form.querySelectorAll('[name=doctor]').forEach(n=>n.disabled=!out);
   form.elements.actual.required=held;
  }
  adjust();
  form.addEventListener('invalid',e=>{const parent=e.target.closest('details');if(parent)parent.open=true;},true);
  function invalidate(){
   preview.hidden=true;preview.replaceChildren();$('#consult-error').replaceChildren();
   form.querySelector('button[type=submit]').hidden=false;$('#utility').appDirty=true;
  }
  form.oninput=e=>{
   if(e.target.id==='consult-person-query'){
    const term=e.target.value.trim().toLowerCase();
    form.querySelectorAll('#consult-people label').forEach(el=>el.hidden=!el.textContent.toLowerCase().includes(term));
   }else invalidate();
  };
  form.onchange=e=>{
   const input=e.target;
   if(input.name==='kind'||input.name==='status')adjust();
   if(input.name==='notified'&&input.checked)input.closest('.consult-line').querySelector('[name=invited]').checked=true;
   if(input.name==='invited'&&!input.checked)input.closest('.consult-line').querySelector('[name=notified]').checked=false;
  };
  form.addEventListener('click',event=>{
   const b=event.target.closest('[data-consult]');
   if(!b||busy)return;
   const key=b.dataset.consult;
   if(key==='remove'){
    const row=b.closest('.consult-partner,.consult-case,.consult-doctor');
    if(row.matches('.consult-partner')&&type()!=='MDT'&&form.querySelectorAll('.consult-partner').length===1){fail(Error('请保留一家对方医院'));return;}
    row.remove();invalidate();return;
   }
   const add={'add-case':['#consult-cases',caseRow],'add-hospital':['#consult-hospital-rows',hospitalRow],'add-doctor':['#consult-doctors',doctorRow]}[key];
   if(add){
    const area=$(add[0]);area.insertAdjacentHTML('beforeend',add[1]());adjust();invalidate();
    area.lastElementChild.querySelector('input,select').focus();
   }
  });
  const fields=(node,keys)=>Object.fromEntries(keys.map(k=>[k,val(node,k)]));
  function payload(){
   const entry=fields(form,['kind','department','planned','time','status','location','serial','archived']);
   const held=entry.status==='已举行',out=entry.kind==='本院外出';
   entry.actual=held?val(form,'actual'):'';
   for(const key of ['invited','notified','attended','people'])entry[key]=!out&&(held||['invited','notified'].includes(key))?selected(form,key):[];
   entry.cases=entry.kind==='MDT'?[...form.querySelectorAll('.consult-case')].map(node=>({
    number:val(node,'case-number'),discussed:held&&node.querySelector('[name=discussed]').checked
   })).filter(c=>c.number||c.discussed):[];
   entry.partners=[...form.querySelectorAll('.consult-partner')].map(node=>({
    id:node.dataset.id,...fields(node,['hospital','approval','method','reference','notice']),experts:out?'':val(node,'experts')
   }));
   entry.doctors=out?[...form.querySelectorAll('.consult-doctor')].map(node=>({
    person:val(node,'doctor'),...fields(node,['returned','department_report','office_report'])
   })):[];
   return entry;
  }
  form.onsubmit=event=>{
   event.preventDefault();
   if(busy)return;
   const entry=payload();
   const reset=r?.status==='已举行'&&entry.status!=='已举行';
   preview.innerHTML=`<strong>${labels[entry.kind]} · ${esc(dept(entry.department))}</strong>
    <p>${esc(entry.actual||entry.planned)} · ${esc(entry.status)} · ${entry.partners.length} 家医院</p>
    ${entry.kind==='MDT'?`<p>申请 ${entry.cases.length} 例，实际讨论 ${entry.cases.filter(c=>c.discussed).length} 例次。</p>`:''}
    ${reset?'<p>此次将清除原实际日期、实到名单和讨论勾选，并从已举行统计移出。</p>':''}
    ${!data.enabled?'<p>首次保存会在本机先做整库备份。</p>':''}
    <button type="button" class="primary" id="consult-confirm">确认保存</button>`;
   preview.hidden=false;form.querySelector('button[type=submit]').hidden=true;
   const confirm=$('#consult-confirm');
   confirm.focus();
   confirm.onclick=()=>{
    if(JSON.stringify(payload())!==JSON.stringify(entry)){invalidate();return;}
    save({action:'save',id:r?.id||'',entry});
   };
  };
 }

 const names=(ids,lookup)=>esc(ids.map(lookup).join('、')||'未登记');
 function detail(r){
  const out=r.kind==='本院外出',held=r.status==='已举行';
  drawer(labels[r.kind]+' · '+dept(r.department),`<div id="consult-detail">
   <div class="consult-line"><strong>${badge(r.status,held?'blue':r.status==='已取消'?'gray':'amber')}　${esc(r.actual||r.planned)}</strong>
    ${action('edit','编辑会诊')}</div>
   <p>计划　${esc(r.planned)} ${esc(r.time)}　${esc(r.location)} ${r.serial?' · '+esc(r.serial):''}</p>
   ${r.changes.length?`<details><summary>改期记录（${r.changes.length}）</summary>
    ${r.changes.map(c=>`<p>${esc(c.changed.slice(0,10))} 调整，原安排 ${esc(c.planned)} ${esc(c.time)}</p>`).join('')}</details>`:''}
   ${r.kind==='MDT'?`<section class="consult-block"><h3>申请单</h3>
    ${r.cases.map(c=>`<div class="consult-line"><span>${esc(c.number)}</span>${held?(c.discussed?'已讨论':'未讨论'):'待核'}</div>`).join('')||'未登记'}</section>`:''}
   ${out?'':`<section class="consult-block"><h3>协调与参会</h3>
    <p>拟邀　${names(r.invited,dept)}</p><p>已通知　${names(r.notified,dept)}</p>
    ${held?`<p>实到科室　${names(r.attended,dept)}</p><p>实到人员　${names(r.people,doctor)}</p>`:''}</section>`}
   ${r.doctors.map(d=>`<section class="consult-block"><h3>${esc(doctor(d.person))}</h3>
    <p>返院　${esc(d.returned||'待核返院')}</p><p>科室报告　${esc(d.department_report||'待核')}　医务管理报告　${esc(d.office_report||'待核')}</p></section>`).join('')}
   <section class="consult-block"><h3>资料归档</h3><p>${r.archived?'归档日期　'+esc(r.archived):'未登记归档日期'}</p>
    ${r.missing.length?`<div class="consult-missing">材料待补<ul>${r.missing.map(v=>`<li>${esc(v)}</li>`).join('')}</ul></div>`:''}</section>
   ${r.partners.map(p=>`<section class="consult-block">
    <div class="consult-line"><h3>${esc(p.hospital)}</h3>${data.archive.available?action('attach','留存原档','',p.id):'本机缺少原档保护组件'}</div>
    ${p.experts?`<p>来院医师　${esc(p.experts)}</p>`:''}
    <p>${esc(p.method||'途径待核')} · ${esc(p.approval)}　${esc(p.reference)}</p>
    <p>${out?'收到对方通报':'向对方通报'}　${esc(p.notice||'待核')}</p>
    ${r.files.filter(f=>f.partner===p.id).reverse().map(f=>`<div class="consult-file">
     <div class="consult-line"><strong>${esc(f.slot)} · ${esc(f.extension.slice(1).toUpperCase())}</strong>
      <span class="row-actions">${/\.(pdf|png|jpe?g|webp|gif|txt)$/.test(f.extension)?action('preview','预览','link',f.id):''}${action('download','下载','link',f.id)}</span></div>
     <span class="subtext">${esc(f.uploaded.slice(0,19).replace('T',' '))} 留存 · ${Math.ceil(f.size/1024)} KB</span>
     ${f.access.length?`<details><summary>调阅记录（${f.access.length}）</summary>
      ${f.access.map(a=>`<p>${esc(a.at.slice(0,19).replace('T',' '))} · ${esc(a.action)}</p>`).join('')}</details>`:''}</div>`).join('')}
   </section>`).join('')}</div>`,r.id);
 }
 async function save(body){
  if(busy)return;
  busy=true;
  const target=$('#utility'),form=target.querySelector('form');
  let written=false;
  try{
   await keepUtilityOpen(async()=>{
    form.inert=true;
    const request={...body,revision:data.revision};
    if(body.action==='upload'){
     const input=form.elements.original.files[0];
     request.name=input.name;request.file=await fileBase64(input);
    }
    const result=await api(path,request);
    written=true;target.appDirty=false;
    const next=await api(path+'?month='+encodeURIComponent(month));
    if(workstationLocked||page!=='consultations'||!target.open)return;
    setData(next);layout();detail(record(result.id));
    if(body.action==='upload'){
     saveReceipt($('#consult-detail .consult-line strong'),'afterend',
      result.before_migration?'已完成首次备份并保存会诊':'原档已加密留存');
    }else toast(result.before_migration?'已完成首次备份并保存会诊':'会诊已保存');
   });
  }catch(error){
   if(written&&!workstationLocked){
    target.close();resetFilters();render();toast('保存已成功，请刷新核对最新记录。');
   }else if(!workstationLocked)fail(error);
  }finally{form.inert=false;busy=false;}
 }
 function attach(r,id){
  const p=r.partners.find(v=>v.id===id);
  const slots=['邀请证明',...(p.method?[p.method+'审批原档']:[]),'随附材料','联系凭证','审批截图'];
  const missing=['邀请证明',p.method+'审批原档'].filter(slot=>r.missing.includes(p.hospital+' · '+slot));
  const initial=!data.archive.configured;
  drawer('留存原档 · '+p.hospital,`<form id="consult-upload" autocomplete="off">
   <p>审批截图和联系凭证只作补充。相同材料再次上传会保留旧版。</p>
   <label class="field"><span><span id="consult-slot-label">材料类别</span>${missing.length?`　<small id="consult-slot-hint">该院尚缺${esc(missing.join('、'))}</small>`:''}</span>
    <select name="slot" aria-labelledby="consult-slot-label"${missing.length?' aria-describedby="consult-slot-hint"':''}>${choices(slots)}</select></label>
   ${!p.method?'<p class="small">留存审批原档前，请先在会诊记录中选择纸质或钉钉。</p>':''}
   ${text('original','选择文件（单个不超过 10 MB）','','file','required')}
   ${initial?'<p class="consult-missing">首次留存请设置独立原档密码。以后调阅或换机恢复都需要它，请另行妥善保管。忘记后无法找回。</p>':''}
   ${passwordField(initial?'设置独立原档密码（12 至 128 字）':'独立原档密码')}
   ${initial?passwordField('再次输入原档密码','confirm'):''}
   <div class="dialog-foot">${action('back','返回详情','quiet')}<button type="submit" class="primary">加密留存</button></div>
   </form>`,r.id);
  const node=$('#consult-upload');
  node.onsubmit=e=>{
   e.preventDefault();
   if(busy)return;
   const body={id:r.id,action:'upload',partner:id,slot:node.elements.slot.value,password:node.elements.password.value};
   if(initial)body.confirm=node.elements.confirm.value;
   node.elements.password.value='';if(initial)node.elements.confirm.value='';
   save(body);
  };
 }
 function passwordField(label,key='password'){
  return text(key,label,'','password','autocomplete="new-password" required minlength="12" maxlength="128"');
 }
 function clearPreview(){
  if(previewURL)URL.revokeObjectURL(previewURL);
  previewURL='';
  const area=$('#consult-preview-file');
  if(area)area.replaceChildren();
 }
 function viewFile(r,id,mode){
  const f=r.files.find(v=>v.id===id),down=mode==='download';
  drawer((down?'下载':'预览')+' · '+f.slot,`<form id="consult-open" autocomplete="off">
   <p>${esc(r.partners.find(p=>p.id===f.partner).hospital)} · ${esc(f.uploaded.slice(0,10))}</p>
   ${down?'<p class="consult-missing">下载后文件为未加密原件，工作台锁屏不会清除已下载的副本。</p>':''}
   ${passwordField('独立原档密码')}
   <div id="consult-preview-file"></div>
   <div class="dialog-foot">${action('back','返回详情','quiet')}<button type="submit" class="primary">${down?'下载原件':'打开预览'}</button></div>
   </form>`,r.id);
  const form=$('#consult-open'),area=$('#consult-preview-file');
  form.elements.password.focus();
  async function open(password,number){
   if(busy)return;
   busy=true;
   form.inert=true;
   clearPreview();$('#consult-error').replaceChildren();
   try{
    await keepUtilityOpen(async()=>{
     const reply=await apiResponse(path+'/file',{id:r.id,file:id,mode,password,page:number});
     if(!reply.ok)throw Error((await reply.json()).error||'原档调阅失败');
     const mime=reply.headers.get('Content-Type')||'';
     const pdf=!down&&mime.includes('application/json');
     const payload=pdf?await reply.json():await reply.blob();
     if(workstationLocked||!area.isConnected||!$('#utility').open)return;
     if(down){
      const a=document.createElement('a');
      a.href=URL.createObjectURL(payload);
      a.download=decodeURIComponent(reply.headers.get('Content-Disposition')?.split("filename*=UTF-8''")[1]||'原档'+f.extension);
      a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
      area.textContent='已发起下载。';
     }else{
      if(pdf){
       area.innerHTML=`<div class="consult-line"><button type="button" id="consult-prev" ${payload.page===1?'disabled':''}>上一页</button>
        <span>第 ${payload.page} / ${payload.pages} 页</span><button type="button" id="consult-next" ${payload.page===payload.pages?'disabled':''}>下一页</button></div>`;
       $('#consult-prev').onclick=()=>open(password,payload.page-1);
       $('#consult-next').onclick=()=>open(password,payload.page+1);
      }
      if(mime.startsWith('text/')){
       const pre=document.createElement('pre');pre.textContent=await payload.text();area.append(pre);
      }else{
       const img=document.createElement('img');img.alt=f.slot+'预览';
       img.src=pdf?'data:image/png;base64,'+payload.png:(previewURL=URL.createObjectURL(payload));
       area.append(img);
      }
     }
     form.elements.password.closest('label').hidden=true;
     form.elements.password.disabled=true;
     form.querySelector('button[type=submit]').hidden=true;
     const next=await api(path+'?month='+encodeURIComponent(month));
     if(!workstationLocked&&area.isConnected&&page==='consultations'){
      setData(next);layout();
     }
    });
   }catch(error){
    if(!workstationLocked){
     form.elements.password.closest('label').hidden=false;
     form.elements.password.disabled=false;
     form.querySelector('button[type=submit]').hidden=false;
     fail(error);
    }
   }
   finally{form.inert=false;busy=false;}
  }
  form.onsubmit=e=>{
   e.preventDefault();
   const password=form.elements.password.value;
   form.elements.password.value='';$('#utility').appDirty=false;open(password,1);
  };
 }

 document.addEventListener('click',event=>{
  const button=event.target.closest('[data-consult],[data-consult-metric]');
  if(!button||page!=='consultations'||busy||workstationLocked)return;
  const current=button.closest('.consult-drawer');
  if(!current)origin=button;
  const key=button.dataset.consult,id=button.dataset.key;
  if(button.dataset.consultMetric){
   const next=metric===button.dataset.consultMetric?'':button.dataset.consultMetric;
   resetFilters();metric=next;layout();
   $(`[data-consult-metric="${button.dataset.consultMetric}"]`).focus();
   return;
  }
  const r=current?record(current.dataset.event):null;
  switch(key){
   case 'new':edit();break;
   case 'detail':detail(record(id));break;
   case 'edit':edit(r);break;
   case 'attach':attach(r,id);break;
   case 'preview':case 'download':viewFile(r,id,key);break;
   case 'report':report();break;
   case 'export':exportReport();break;
   case 'reset':resetFilters();layout();$('#consult-query').focus();break;
   case 'reload':render();break;
   case 'refresh':requestDialogDismiss($('#utility'));if(!$('#utility').open)render();break;
   case 'back':
    if(!$('#utility').appDirty||confirm('放弃未保存的修改并返回详情？'))detail(r);
    break;
  }
 });
 function closeConsultation(){
  const trigger=origin,id=trigger?.dataset.key;
  // 补齐材料后若列表已空，在本页保留短提示和“查看全部”。切换页面时一并收起。
  const saved=$('#consult-detail .consult-line [role=status]');
  if(saved&&location.hash==='#consultations'&&$('#consult-list [data-consult=reset]'))toast(saved.textContent,$('#consult-list'));
  origin=null;
  clearPreview();$('#utility-content').replaceChildren();
  if(page==='consultations')restoreLedgerAction(trigger,
   id&&`#consult-list [data-consult="detail"][data-key="${CSS.escape(id)}"]`,'#consult-query');
  const feedback=$('.consult-ledger > #toast'),search=$('#consult-query');
  if(feedback&&search===document.activeElement){
   const spare=search.getBoundingClientRect().top-$('.topbar').getBoundingClientRect().bottom-8;
   const cut=feedback.getBoundingClientRect().bottom-innerHeight+8;
   if(cut>0&&spare>=cut)window.scrollBy(0,cut);
  }
 }
 return {render,clearSession,busy:()=>busy};
})();
