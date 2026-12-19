/* Local office work items, attachments, and calendar. */
function officeDateShift(value,days){
 const shifted=new Date(value+'T12:00:00Z');
 shifted.setUTCDate(shifted.getUTCDate()+days);
 return shifted.toISOString().slice(0,10);
}

const OfficeUI=(()=>{
 const tabs=[['home','工作台账'],['calendar','完整日程历'],['brief','工作汇总与简报']];
 const stages=[['active','在办'],['all','全部'],['done','已办结'],['memos','备忘']];
 const itemStatuses=['待处理','进行中','待反馈','已完成'];
 const statusBadges=new Map([['进行中','blue'],['待反馈','amber'],['已完成','']]);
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
 let tab='home',term='',owner='',department='',tag='',focusMode='',status='active',kpi='',selectedDate='',calendarMonth='';
 let attachmentContext=null,focusReturn=null,busy=false,uploading=false,sequence=0,briefDraft=null;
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
  const version=++sequence,route=location.hash.split('/')[1];
  tab=tabs.some(([id])=>id===route)?route:'home';
  $('#actions').innerHTML=`<div class="office-backup"><button data-office="backup" aria-describedby="office-backup-scope">下载完整业务备份</button>
   <small id="office-backup-scope">含人员、通讯录、历史和附件原文</small></div><button class="primary" data-office="new">+ 新建工作事项</button>`;
  $('#content').innerHTML='<section class="panel"><div class="panel-body" role="status">正在读取办公事项…</div></section>';
  try{
   const [next,context]=await Promise.all([api(officePath),api(contextPath)]);
   if(version!==sequence||page!=='office')return;
   data=next;officeContext=context;layout();
  }catch(error){
   if(version===sequence&&page==='office')$('#content').innerHTML=empty('读取办公事项失败',error.message,'<button data-office="reload">重试</button>');
  }
 }

 const head=(title,actions='')=>`<div class="panel-head office-card-head"><h3>${title}</h3>${actions}</div>`;
 function kpiHTML(){
  return `<div class="office-kpis">${kpiCards.map(([key,label,icon],index)=>{
   const count=data.kpis?.[key]?.count??0;
   return `<section class="panel office-kpi"><button type="button" class="office-kpi-action" data-office-kpi="${key}" aria-pressed="${kpi===key}"><span class="office-kpi-label"><span class="office-kpi-icon office-tone-${index}" aria-hidden="true">${navigationIcon(icon)}</span>${label}</span><strong class="${count===0?'is-zero':''}">${count}<small>项</small></strong></button></section>`;
  }).join('')}</div>`;
 }
 function layout(){
  const ownerNames=ownerOptions();
  const deptChoices=new Map(departments().map(dep=>[dep.id,dep.name]));
  for(const row of all())if(!row.department&&row.dept)deptChoices.set('name:'+row.dept,row.dept);
  const filters=`<div class="office-filters"><div class="office-status-switch" role="group" aria-label="事项状态">${stages.map(([key,label])=>`<button type="button" class="quiet" data-office-status="${key}" aria-pressed="${status===key}">${label}</button>`).join('')}</div><div class="toolbar"><input id="office-search" class="search" aria-label="搜索工作事项" placeholder="搜索标题、经办人、科室、子项、备注或附件" value="${esc(term)}"><select id="office-owner" aria-label="按经办人筛选"><option value="">全部经办人</option>${options(ownerNames,owner)}</select><select id="office-department" aria-label="按科室筛选"><option value="">全部科室</option>${options([...deptChoices],department)}</select>
   <select id="office-tag" aria-label="按标签筛选"><option value="">全部标签</option>${options(tagOptions(),tag)}</select>
   <select id="office-focus" aria-label="工作范围">${options([['','全部标记'],['important','重点工作'],['highlight','有亮点'],['follow','已到跟进日']],focusMode)}</select></div><div id="office-list-filter" class="office-list-filter"></div></div>`;
  const calendar=`<section class="panel office-calendar-card">${head(tab==='calendar'?'完整日程历':'联动日历与日程')}<div id="office-calendar"></div></section>`;
  const ledger=`<section class="panel office-left" aria-label="统一工作台账">${head('统一工作台账','<button type="button" data-office="memo-new" class="quiet small">记备忘</button>')}${filters}<div id="office-list"></div></section>`;
  const content=tab==='brief'?'<section id="office-report" aria-label="工作汇总与简报"></section>':tab==='calendar'?`${kpiHTML()}<div class="office-calendar-full">${calendar}</div>`:`${kpiHTML()}<div class="office-grid">${ledger}${calendar}</div>`;
  $('#content').innerHTML=`<div id="office-workspace"><nav class="tabs office-tabs" aria-label="日常办公分区">${tabs.map(([id,label])=>`<button type="button" data-office-tab="${id}" class="${tab===id?'active':''}" aria-pressed="${tab===id}">${label}</button>`).join('')}</nav><div class="office-tab-content">${content}</div></div>`;
  const search=$('#office-search');
  if(search){
   const update=e=>{if(!e.isComposing){term=e.target.value;drawLedger();}};
   search.oninput=search.oncompositionend=update;
   $('#office-owner').onchange=e=>{owner=e.target.value;drawLedger();};
   $('#office-department').onchange=e=>{department=e.target.value;drawLedger();};
   $('#office-tag').onchange=e=>{tag=e.target.value;drawLedger();};
   $('#office-focus').onchange=e=>{focusMode=e.target.value;drawLedger();};
   drawLedger();
  }
  if($('#office-calendar'))drawCalendar();
  if(tab==='brief')initReport(ownerNames);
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
 function detailsHTML(row,files){
  const attachmentId=esc(row.id),history=row.notes||[],draft=notes.get(row.id)||{},memo=isMemo(row);
  const versions=new Map(files.map(file=>[file.id,file]));
  const noteFiles=note=>(note.file_ids||[]).map(id=>versions.get(id)).filter(Boolean).map(file=>
   `<a class="link" href="${fileLink(file,true)}" target="_blank" rel="noopener" title="${esc([file.reported,file.note].filter(Boolean).join(' · '))}">${esc(file.name)}</a>`).join(' ');
  const original=row.memo_source&&!memo?`<details class="office-origin"><summary>原备忘 · ${esc(row.memo_source.title)} · ${esc(row.memo_source.at.replace('T',' '))}</summary><p class="office-content">${esc(row.memo_source.content)}</p></details>`:'';

  const fields=row.kind==='records'&&row.metric?`<p>${esc(row.metric)} · ${esc(row.value)} ${esc(row.unit)}</p>`:'';
  return `<div class="office-task-body"><p class="office-content">${esc(row.content||'暂无背景说明')}</p>${fields}${original}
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
  for(const field of $$('.office-filters .toolbar input,.office-filters .toolbar select'))field.value='';
 }
 function drawLedger(){
  const list=$('#office-list');if(!list)return;
  const scope=kpi?new Set(data.kpis?.[kpi]?.ids||[]):null;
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
  const rows=all().filter(matches).sort((a,b)=>Number(overdue(b))-Number(overdue(a))||
   (isMemo(a)?b.memo_source.at.localeCompare(a.memo_source.at):priorities.indexOf(a.priority)-priorities.indexOf(b.priority)||
   (a.date||'9999-12-31').localeCompare(b.date||'9999-12-31')));
  list.innerHTML=rows.map(row=>{
   const files=fileCache.get(row.id)||[],open=expanded.has(row.id),checklist=row.checklist||[];
   const finished=checklist.filter(item=>item.done).length;
   const memo=isMemo(row),priority=memo?'':esc(row.priority||''),late=overdue(row),follow=followUps(row)[0];
   const date=memo?row.memo_source.at.slice(0,10):row.date;
   return `<article class="office-task" data-office-item="${esc(row.id)}" data-priority="${priority}" ${open?'open':''}><details class="office-task-detail" ${open?'open':''}><summary>
    <span class="office-task-title">${esc(row.title)}<span class="office-task-meta">${row.important?'<b>重点</b>':''}${priority?`<span>${priority}优先级</span>`:''}<small>${esc(workDepts(row))}</small>${memo?'':`<data class="office-checklist-progress" value="${finished}/${checklist.length}">子项 ${finished} / ${checklist.length}</data>`}${(row.tags||[]).map(value=>`<small>#${esc(value)}</small>`).join('')}</span></span>
    <span class="office-owner">${esc(workOwners(row)||(memo?'':'未指定经办人'))}</span>
    <span class="office-dates"><time class="${late?'office-overdue':''}" ${date?`datetime="${esc(date)}"`:''}>${date?(memo?'记录 ':category(row)==='meeting'?'会议 ':'截止 ')+esc(date):'无截止日'}${late?'<span class="office-due-caption">已逾期</span>':''}</time>${follow?`<small>跟进 ${esc(follow.date)}</small>`:''}</span>
    <span class="office-row-status badge ${statusBadges.get(row.status)??'gray'}">${memo?'备忘':esc(row.status)}</span>
    <span class="office-attachment-count" aria-label="${files.length} 份附件">📎 ${files.length}</span>
   </summary>${rowActions(row)}</details></article>`;
  }).join('')||'<p class="office-empty">暂无匹配的工作事项</p>';
  const indicators=$('#office-list-filter');
  indicators.innerHTML=selectedDate||kpi?`<span>${esc(selectedDate||kpiCards.find(([key])=>key===kpi)?.[1])}</span><button type="button" class="link" data-office="clear-scope">清除范围</button>`:'';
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
  for(const row of all()){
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
  const monthTitle=`<strong>${year}年${monthIndex}月</strong>`;
  const days=Array.from({length:total},(_,index)=>{
   const day=calendarMonth+'-'+String(index+1).padStart(2,'0');
   return calendarDay(day,byDay.get(day)||[],current,full);
  }).join('');
  const month=`<div class="office-month-head">${full?`${monthTitle}<div class="row-actions">${prev}${next}</div>`:prev+monthTitle+next}</div>
   <div class="office-calendar-grid">${['一','二','三','四','五','六','日'].map(day=>`<span class="office-weekday">${day}</span>`).join('')}${blank.repeat(offset)}${days}${full?blank.repeat((7-(offset+total)%7)%7):''}</div>
   <p class="office-calendar-key"><i class="task-dot"></i>事项 <i class="meeting-dot"></i>会议</p>`;
  const pending=missed.length&&!selectedDate?`<div class="office-missed"><h4>待跟进（${missed.length}）</h4>
   ${missed.sort((a,b)=>a.date.localeCompare(b.date)).map(row=>`<button type="button" class="link" data-office-edit="${esc(row.id)}" data-from-agenda="${esc(row.date)}">${esc(row.date+' · '+row.title)}</button>`).join('')}</div>`:'';
  const agenda=`${pending}<div class="office-agenda-head"><h4>${selectedDate||'近期 7 天'}</h4><button type="button" class="link" data-office="recent">返回近期 7 天</button></div>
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
    return `<label class="office-report-row"><input type="checkbox" data-report-item="${esc(row.id)}" ${selected.has(row.id)?'checked':''}><span><strong>${row.important?'重点 · ':''}${esc(row.title)}</strong><small>${esc(workOwners(row)||'未指定经办人')} · ${esc(row.date||'无截止日')}${fact?' · '+esc(fact):''}${progressOnly.has(row.id)?' · 仅本期进展':''}</small></span><span class="office-row-status badge ${statusBadges.get(row.status)??'gray'}">${esc(row.status)}</span></label>${choices}`;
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
   output.innerHTML=`<div class="office-report-metrics" aria-label="期间指标">${metrics.map(m=>`<button type="button" class="panel office-report-metric" data-report-metric="${m.key}" aria-pressed="false"><span>${esc(m.label)}</span><strong>${esc(m.value)}<small>${esc(m.unit)}</small></strong><small>${esc(m.hint)}</small></button>`).join('')}</div>
    ${snapshot.missing_creation_count?`<p class="office-report-missing">${esc(snapshot.missing_creation_count)} 项历史记录缺少立项时间，未纳入立项总数。</p>`:''}
    <div class="office-report-columns"><section class="panel">${head('期间明细','<span class="office-report-scope"></span>')}<div class="office-report-list-head"><label><input type="checkbox" data-report-all> 全选当前明细</label><button type="button" class="link" data-report-clear hidden>查看全部明细</button></div><div class="office-report-list"></div></section>
     <section class="panel">${head('本地简报样稿','<span class="office-report-selected" aria-live="polite"></span>')}<label class="office-report-template">模板 <select data-report-template><option value="month">月度工作总结</option><option value="week">科务会周会通报</option></select></label>
      <p class="office-report-tip">指标按全部筛选结果统计，正文只写勾选事项。仅有本期进展的事项默认不选。</p>
      <div class="toolbar office-brief-tools"><button type="button" data-brief="edit">编辑正文</button><button type="button" data-brief="copy">复制</button><button type="button" data-brief="md">Markdown</button><button type="button" data-brief="docx">Word</button></div>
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
    const reply=await apiResponse('/api/office/brief.docx',{text});
    if(!reply.ok)throw Error((await reply.json()).error||'Word 导出失败');
    const file=await reply.blob();
    if(!workstationLocked)download(name+'.docx',file);
   }
  }
  output.onclick=e=>{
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

 function showCreatedItem(date,memo){
  if(page!=='office')return;
  status=memo?'memos':'active';term=owner=department=tag=focusMode=kpi=selectedDate='';
  calendarMonth=(date||today()).slice(0,7);
  layout();
 }
 function edit(row=null,mode=''){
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
   ${statusField}${recordFields}${showTeam(row)}`}
   <label class="field full"><span>${memo?'备忘内容':'背景说明'}</span><textarea name="content" rows="4" maxlength="10000">${esc(row?.content)}</textarea></label>
   ${row?'':`<div class="full office-attachments"><label class="field"><span>依据附件（可多选，每份不超过 10 MB）</span><input id="office-new-files" name="files" type="file" multiple accept="${fileTypes}"></label><div class="office-file-metadata"></div></div>`}
   </div><p id="office-error" role="alert"></p><div class="dialog-foot">${row&&!converting?`<button type="button" data-office-export="${esc(row.id)}">导出正文</button><button type="button" data-office-files="${esc(row.id)}">附件管理</button><button type="button" class="danger" data-office-delete="${esc(row.id)}">删除事项</button>`:''}<button type="submit" class="primary">${converting?'确认转为工作事项':row?'保存记录':memo?'保存备忘':'创建工作事项'}</button></div></form>`);
  const form=$('#office-form');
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
    toast(converting?'已转为工作事项':row?'办公事项已保存':memo?'备忘已保存':'工作事项已创建');
   }catch(error){
    if(workstationLocked||!form.isConnected)return;
    if(committedId){
     retainFiles(form,'new',queue);
     showCreatedItem(form.elements.date?.value,memo);
     for(const field of form.querySelectorAll('.form-grid > :not(.office-attachments) :is(input,select,textarea)'))field.disabled=true;
     form.querySelector('button[type="submit"]').textContent='重试附件';
     report.textContent=`${memo?'备忘已保存':'工作事项已创建'}。已归档 ${initial-queue.length} 份。${error.message}`;
    }else report.textContent=error.message;
   }finally{busy=false;}
  };
 }

 async function attachmentDialog(id){
  focusReturn=document.activeElement;
  utility('附件管理','<p role="status">正在读取归档附件…</p>');
  try{
   await refresh();const row=findItem(id);
   if(!row)throw Error('事项不存在，请刷新');
   attachmentContext={id};
   utility(row.title+' · 任务依据与附件',`<section class="office-attachments"><form id="office-upload-form"><label class="field"><span>选择附件（可多选，每份不超过 10 MB）</span><input id="office-upload-file" type="file" multiple required accept="${fileTypes}"></label><div class="office-upload-meta"><label class="field"><span>收到日期</span><input id="office-file-date" type="date" required value="${today()}"></label><label class="field"><span>版本备注</span><input id="office-file-note" maxlength="1000"></label></div><button class="primary" type="submit">上传并归档</button><p id="office-upload-status" role="status"></p></form><h3>已归档附件</h3><div id="office-file-list"></div></section>`);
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
  try{data=await api('/api/office');officeContext=await api(contextPath);}catch(e){toast(e.message);return;}
  utility('迁入旧工作台记录','<div class="utility-body"><p>选择旧站“设置 → 导出备份”的 JSON 文件。相同编号、相同内容会跳过；内容冲突会拦截，保留当前记录。JSON只迁办公记录，附件请使用完整SQLite备份恢复。</p><label>JSON 备份文件<input id="office-import-file" type="file" accept=".json,application/json"></label><button id="office-import-preview">预览迁入</button><div id="office-import-result" role="status"></div></div>');
  const input=$('#office-import-file'),button=$('#office-import-preview'),output=$('#office-import-result');
  const summary=r=>`<p>来源：旧办公 JSON（v1）。新增 ${esc(r.added)} 项，跳过 ${esc(r.skipped)} 项，冲突 ${esc(r.conflicts)} 项，待匹配 ${esc(r.pending)} 项。JSON 不含附件。${r.imported_at?'迁入时间：'+esc(r.imported_at)+'。':''}</p>`;
  const actions={add:'新增',skip:'跳过',invalid:'阻断',conflict:'冲突'};
  let generation=0;
  input.onchange=()=>{generation++;output.textContent='';};
  button.onclick=async()=>{
   const attempt=++generation;
   output.textContent='';
   button.disabled=true;
   try{
    const file=input.files[0];
    if(!file)throw Error('请先选择JSON备份');
    if(file.size>12*1024*1024)throw Error('文件超过12MB');
    const candidate={backup:JSON.parse(await file.text()),revision:data.revision};
    const result=await api('/api/office/import/preview',candidate);
    if(attempt!==generation||!output.isConnected)return;
    const items=new Map(result.items.map(row=>[row.id,row])),r=result.report;
    const rows=r.rows.map(line=>{
     const item=items.get(line.id);
     const label=item?' · '+esc(item.title)+' · '+esc(item.dept||'未指定'):'';
     return `<li>第 ${esc(line.row)} 行 · ${esc(line.id||'缺编号')}${label} · ${esc(actions[line.action])}${line.reason?' · '+esc(line.reason):''}</li>`;
    }).join('');
    output.innerHTML=summary(r)+`<ul>${rows}</ul>`+(r.blocked?`<p>迁入已阻断。请修正来源记录或科室映射后重新预览。${esc(r.graph_error||'')}</p>`:'<button id="office-import-confirm" class="primary">确认迁入</button>');
    if(r.blocked)return;
    output.querySelector('#office-import-confirm').onclick=async()=>{
     if(busy)return;
     try{
      if(candidate.revision!==data.revision)throw Error('数据已变化，请重新预览');
      const done=await post({...candidate,preview_token:result.preview_token},'/api/office/import/confirm');
      await refresh(true);
      if(output.isConnected)output.innerHTML=summary(done.report);
      if(page==='office')layout();
      toast('迁入完成');
     }catch(e){output.textContent=e.message;}
    };
   }catch(e){if(attempt===generation)output.textContent=e.message;}
   finally{button.disabled=false;}
  };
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
  }else{focusReturn=trigger;utility('办结提醒',content);}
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
     $('#office-calendar [data-office="recent"]')?.focus();break;
    case 'clear-scope':
     selectedDate=kpi='';status='active';drawLedger();drawCalendar();
     $('#office-search')?.focus();break;
    case 'reload':render();break;
    case 'new':if(canLeave())edit();break;
    case 'memo-new':if(canLeave())edit(null,'memo');break;
    case 'convert':if(canLeave())edit(findItem(b.dataset.id),'convert');break;
    case 'backup':await downloadBackup(b);break;
    case 'import':importDialog();break;
   }
  }catch(error){if(!workstationLocked)toast(error.message);}
 });
 document.addEventListener('click',event=>{
  if(page==='office'&&event.target.closest('#nav a')&&!canLeave()){
   event.preventDefault();event.stopImmediatePropagation();
  }
 },true);
 window.addEventListener('beforeunload',event=>{
  if(!workstationLocked&&(busy||uploading||briefDraft!==null||notes.size||checklistDrafts.size||inlineFiles.size||$('#utility')?.open&&$('#utility').appDirty)){
   event.preventDefault();event.returnValue='';
  }
 });
 document.addEventListener('DOMContentLoaded',()=>{$('#utility').addEventListener('close',()=>{
  if(page==='office'&&focusReturn?.isConnected)focusReturn.focus();
  focusReturn=null;attachmentContext=null;
 });});
 function clearSession(){
  ++sequence;data={items:[],files:[],revision:0,kpis:{}};
  officeContext={departments:[],owners:[]};
  attachmentContext=focusReturn=briefDraft=null;busy=uploading=false;
  term=owner=department=tag=focusMode=kpi=selectedDate=calendarMonth='';status='active';expanded.clear();notes.clear();checklistDrafts.clear();inlineFiles.clear();
 }
 return {render,importDialog,clearSession};
})();
