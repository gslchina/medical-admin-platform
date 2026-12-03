/* Local office work items, attachments, and calendar. */
function officeDateShift(value,days){
 const shifted=new Date(value+'T12:00:00Z');
 shifted.setUTCDate(shifted.getUTCDate()+days);
 return shifted.toISOString().slice(0,10);
}

const OfficeUI=(()=>{
 const tabs=[['home','工作台账'],['calendar','完整日程历'],['brief','工作汇总与简报']];
 const stages=[['active','在办'],['all','全部'],['done','已办结']];
 const itemStatuses=['待处理','进行中','待反馈','已完成'];
 const priorities=['高','中','低'];
 const kpiCards=[
  ['pending','待办推进中','office'],
  ['due_this_week','本周到期节点','rotations'],
  ['collection_in_progress','科室落实中','contacts'],
  ['completed_this_month','本月已办结','data'],
 ];
 const kinds={tasks:'督办',docs:'文稿',meetings:'会议',records:'数据记录',collab:'协同',collections:'材料催收'};
 const fileTypes='.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.png,.jpg,.jpeg,.webp,.gif,.txt,.csv,.zip,.7z,.rar';
 const fileLimit=10*1024*1024;
 const officePath='/api/office/work-items';
 let data={items:[],files:[],revision:0,kpis:{}},officeView={data:{departments:[],people:[],contacts:[]}};
 let tab='home',term='',owner='',department='',status='active',kpi='',selectedDate='',calendarMonth='';
 let undoReceipt=null,attachmentContext=null,focusReturn=null,busy=false,uploading=false,sequence=0;
 const expanded=new Set(),notes=new Map(),inlineFiles=new Map();
 const all=()=>data.items;
 const findItem=id=>all().find(row=>row.id===id);
 const departments=()=>officeView.data.departments||[];
 const deptName=id=>departments().find(dep=>dep.id===id)?.name||'原科室';
 const options=(choices,value)=>choices.map(([id,label])=>`<option value="${esc(id)}" ${id===value?'selected':''}>${esc(label)}</option>`).join('');
 const isDone=row=>row.status==='已完成';
 const isDated=row=>typeof row.date==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(row.date);
 const fileRows=(id,dept)=> (data.files||[]).filter(file=>file.item===id&&(dept===undefined||file.department===dept))
  .sort((a,b)=>b.uploaded.localeCompare(a.uploaded)||b.id.localeCompare(a.id));
 const fileLink=(file,view=false)=>'/api/office/file?id='+encodeURIComponent(file.id)+(view?'&view=1':'');
 const category=row=>row.targets?.length?'collection':row.kind==='meetings'?'meeting':'task';
 const categoryNames={task:'事项',collection:'科室落实',meeting:'会议'};

 function download(name,text){
  const link=document.createElement('a'),url=URL.createObjectURL(new Blob([text],{type:'text/plain;charset=utf-8'}));
  link.href=url;link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 }

 async function render(){
  const version=++sequence,route=location.hash.split('/')[1];
  tab=tabs.some(([id])=>id===route)?route:'home';
  $('#actions').innerHTML='<button data-office="backup">导出备份</button><button class="primary" data-office="new">+ 新建工作事项</button>';
  $('#content').innerHTML='<section class="panel"><div class="panel-body" role="status">正在读取办公事项…</div></section>';
  try{
   const [next,view]=await Promise.all([api(officePath),api('/api/state?date='+today())]);
   if(version!==sequence||page!=='office')return;
   data=next;officeView=view;layout();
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
  const ownerNames=[...new Set(all().map(row=>row.owner).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'zh-CN'));
  const deptChoices=new Map(departments().map(dep=>[dep.id,dep.name]));
  for(const row of all())if(!row.department&&row.dept)deptChoices.set('name:'+row.dept,row.dept);
  const filters=`<div class="office-filters"><div class="office-status-switch" role="group" aria-label="事项状态">${stages.map(([key,label])=>`<button type="button" class="quiet" data-office-status="${key}" aria-pressed="${status===key}">${label}</button>`).join('')}</div><div class="toolbar"><input id="office-search" class="search" aria-label="搜索工作事项" placeholder="搜索标题、经办人、科室、备注或附件" value="${esc(term)}"><select id="office-owner" aria-label="按经办人筛选"><option value="">全部经办人</option>${options(ownerNames.map(name=>[name,name]),owner)}</select><select id="office-department" aria-label="按科室筛选"><option value="">全部科室</option>${options([...deptChoices],department)}</select></div><div id="office-list-filter" class="office-list-filter"></div></div>`;
  const calendar=`<section class="panel office-calendar-card">${head(tab==='calendar'?'完整日程历':'联动日历与日程')}<div id="office-calendar"></div></section>`;
  const ledger=`<section class="panel office-left" aria-label="统一工作台账">${head('统一工作台账')}${filters}<div id="office-list"></div></section>`;
  const content=tab==='brief'?`<section class="panel office-brief">${head('工作汇总与简报')}<p>期间汇总与简报功能将在第三阶段开放。</p></section>`:tab==='calendar'?`${kpiHTML()}<div class="office-calendar-full">${calendar}</div>`:`${kpiHTML()}<div class="office-grid">${ledger}${calendar}</div>`;
  $('#content').innerHTML=`<div id="office-workspace"><nav class="tabs office-tabs" aria-label="日常办公分区">${tabs.map(([id,label])=>`<button type="button" data-office-tab="${id}" class="${tab===id?'active':''}" aria-pressed="${tab===id}">${label}</button>`).join('')}</nav><div class="office-tab-content">${content}</div></div>`;
  const search=$('#office-search');
  if(search){
   const update=e=>{if(!e.isComposing){term=e.target.value;drawLedger();}};
   search.oninput=search.oncompositionend=update;
   $('#office-owner').onchange=e=>{owner=e.target.value;drawLedger();};
   $('#office-department').onchange=e=>{department=e.target.value;drawLedger();};
   drawLedger();
  }
  if($('#office-calendar'))drawCalendar();
 }

 function numbers(id){
  const live=(officeView.data.people||[]).filter(isEmployed);
  return [...new Set(resolvedContacts(officeView)
   .filter(contact=>contact.department===id&&contact.status==='启用'&&(!contact.person||live.some(person=>person.id===contact.person)))
   .sort((a,b)=>Number(b.kind==='公用')-Number(a.kind==='公用'))
   .flatMap(contact=>[contact.short_phone,contact.phone]).filter(Boolean))];
 }
 function collectionHTML(row,files){
  const targetIds=[...new Set((row.targets||[]).filter(Boolean))];
  if(!targetIds.length)return '';
  const receivedAt=id=>row.received?.[id];
  const hasReceipt=id=>typeof receivedAt(id)==='string'&&Number.isFinite(Date.parse(receivedAt(id)));
  const receiptCount=targetIds.filter(hasReceipt).length;
  const fileCount=new Map();
  for(const file of files)fileCount.set(file.department,(fileCount.get(file.department)||0)+1);
  return `<div class="office-row-collections"><div class="office-progress"><span>已收 <b>${receiptCount}</b> / ${targetIds.length} 科</span><progress max="${targetIds.length}" value="${receiptCount}" aria-label="科室收件进度"></progress></div><div class="office-chips">${targetIds.map(id=>{
   const received=hasReceipt(id)?receivedAt(id):null,name=deptName(id);
   return `<div class="office-chip"><button type="button" class="office-receipt ${received?'received':row.date<today()?'late':''}" data-office-receive="${esc(id)}" data-project="${esc(row.id)}" aria-pressed="${!!received}" ${isDone(row)?'disabled':''} title="${esc(received?'收件 '+received:'未交')}">${esc(name)}${received?' ✓':' · 未交'}</button><button type="button" class="office-phone" data-office-phone="${esc(id)}" aria-label="查看${esc(name)}分机号">☎</button>${row.kind==='collections'?`<button type="button" class="office-materials" data-office-files="${esc(row.id)}" data-files-department="${esc(id)}" aria-label="管理${esc(name)}报送材料">材料 ${fileCount.get(id)||0}</button>`:''}</div>`;
  }).join('')}</div>${undoReceipt?.id===row.id?'<button type="button" class="link office-undo" data-office="undo-receipt">撤销上次收件切换</button>':''}</div>`;
 }
 function attachmentRows(files,includeDelete=false){
  return files.map(file=>`<article class="${includeDelete?'office-file-row':'office-inline-file'}"><div><strong>${esc(file.name)}</strong><p>${esc(file.note||'未填写备注')}</p><small>${file.department?esc(deptName(file.department))+' · ':''}收到 ${esc(file.reported)} · 上传 ${esc(file.uploaded.replace('T',' '))} · ${file.size<1024?file.size+' B':(file.size/1024).toFixed(1)+' KB'}</small></div><div class="row-actions"><a class="link" href="${fileLink(file,true)}" target="_blank" rel="noopener">${includeDelete?'打开':'预览'}</a><a class="link" href="${fileLink(file)}" download>${includeDelete?'另存':'下载'}</a>${includeDelete?`<button type="button" class="quiet small" data-office-file-delete="${esc(file.id)}">删除</button>`:''}</div></article>`).join('')||'<p class="small">暂无附件</p>';
 }
 function detailsHTML(row,files){
  const attachmentId=esc(row.id),history=row.notes||[];
  const fields=row.kind==='records'&&row.metric?`<p>${esc(row.metric)} · ${esc(row.value)} ${esc(row.unit)}</p>`:'';
  return `<div class="office-task-body"><div class="row-actions"><button type="button" class="link" data-office-edit="${attachmentId}">详情／编辑</button><button type="button" class="link" data-office-export="${attachmentId}">导出正文</button><button type="button" class="quiet small" data-office-toggle="${attachmentId}">${isDone(row)?'重新打开':'标记办结'}</button></div><p class="office-content">${esc(row.content||'暂无背景说明')}</p>${fields}<ol class="office-timeline">${history.map(note=>`<li><time>${esc(note.at.replace('T',' '))}</time><p>${esc(note.text)}</p></li>`).join('')||'<li>暂无推进备注</li>'}</ol><form class="office-note-form" data-office-note="${attachmentId}"><label class="field"><span>推进备注</span><textarea name="note" rows="2" maxlength="2000" required>${esc(notes.get(row.id)||'')}</textarea></label><button class="primary" type="submit">追加备注</button><span role="status"></span></form><section class="office-inline-attachments"><div class="office-inline-head"><h4>附件与版本</h4><button type="button" class="link" data-office-files="${attachmentId}">管理附件 (${files.length})</button></div><div>${attachmentRows(files)}</div><form class="office-inline-upload" data-upload-item="${attachmentId}"><label class="field"><span>追加附件版本</span><input type="file" name="files" multiple accept="${fileTypes}" required></label><div class="office-file-metadata"></div><button type="submit" class="quiet">上传并归档</button><p role="status"></p></form></section></div>`;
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
   if(status==='active'&&isDone(row)||status==='done'&&!isDone(row))return false;
   if(selectedDate&&row.date!==selectedDate||owner&&row.owner!==owner)return false;
   const involved=[row.department,...(row.targets||[])].filter(Boolean);
   if(department&&!involved.includes(department)&&'name:'+row.dept!==department)return false;
   if(!lookup)return true;
   return [row.title,row.content,row.owner,row.dept,...involved.map(deptName),
    ...(row.notes||[]).map(note=>note.text),...(fileCache.get(row.id)||[]).map(file=>file.name)].join(' ').toLowerCase().includes(lookup);
  };
  const overdue=row=>!isDone(row)&&isDated(row)&&row.date<today();
  const rows=all().filter(matches).sort((a,b)=>Number(overdue(b))-Number(overdue(a))||
   priorities.indexOf(a.priority)-priorities.indexOf(b.priority)||String(a.date||'').localeCompare(String(b.date||'')));
  list.innerHTML=rows.map(row=>{
   const files=fileCache.get(row.id)||[],open=expanded.has(row.id);
   return `<article class="office-task" data-office-item="${esc(row.id)}" ${open?'open':''}><details class="office-task-detail" ${open?'open':''}><summary><span class="office-task-title">${esc(row.title)}<small>${esc(row.dept||'')}</small></span><span class="badge gray">${esc(row.owner||'未指定经办人')}</span><time class="${overdue(row)?'office-overdue':''}">${esc(row.date||'暂无日期')}</time><span class="office-row-status">${esc(row.status)}</span><span class="office-attachment-count" aria-label="${files.length} 份附件">📎 ${files.length}</span></summary>${detailsHTML(row,files)}</details>${collectionHTML(row,files)}</article>`;
  }).join('')||'<p class="office-empty">暂无匹配的工作事项</p>';
  const indicators=$('#office-list-filter');
  indicators.innerHTML=selectedDate||kpi?`<span>${esc(selectedDate||kpiCards.find(([key])=>key===kpi)?.[1])}</span><button type="button" class="link" data-office="clear-scope">清除范围</button>`:'';
  for(const details of list.querySelectorAll('.office-task-detail')){
   details.ontoggle=()=>{
    if(!details.isConnected||workstationLocked)return;
    const article=details.closest('.office-task');
    const id=article.dataset.officeItem;
    article.toggleAttribute('open',details.open);
    if(details.open)expanded.add(id);else expanded.delete(id);
   };
   const note=details.querySelector('.office-note-form');
   note.elements.note.oninput=()=>{if(note.elements.note.value)notes.set(note.dataset.officeNote,note.elements.note.value);else notes.delete(note.dataset.officeNote);};
   note.onsubmit=saveNote;
   const upload=details.querySelector('.office-inline-upload');
   configureFiles(upload,'inline');
   const draft=inlineFiles.get(upload.dataset.uploadItem);
   if(draft)retainFiles(upload,'inline',draft);
   upload.onchange=event=>{if(event.target===upload.elements.files)rememberInlineFiles(upload);};
   upload.oninput=event=>{if(event.target!==upload.elements.files)rememberInlineFiles(upload);};
   upload.onsubmit=saveInlineUploads;
  }
  for(const button of $$('[data-office-status]'))button.setAttribute('aria-pressed',button.dataset.officeStatus===status);
  for(const button of $$('[data-office-kpi]'))button.setAttribute('aria-pressed',button.dataset.officeKpi===kpi);
 }

 function drawCalendar(){
  const current=today();
  if(!calendarMonth)calendarMonth=current.slice(0,7);
  const [year,monthIndex]=calendarMonth.split('-').map(Number);
  const offset=(new Date(calendarMonth+'-01T12:00:00').getDay()+6)%7,total=new Date(year,monthIndex,0).getDate();
  const byDay=new Map();
  for(const row of all().filter(isDated)){
   if(!byDay.has(row.date))byDay.set(row.date,[]);
   byDay.get(row.date).push(row);
  }
  const upcoming=selectedDate?(byDay.get(selectedDate)||[]):[...byDay].filter(([day])=>day>=current&&day<=officeDateShift(current,6)).sort(([a],[b])=>a.localeCompare(b)).flatMap(([,rows])=>rows);
  $('#office-calendar').innerHTML=`<div class="office-month-head"><button type="button" class="quiet" data-office-month="-1" aria-label="上个月">‹</button><strong>${year}年${monthIndex}月</strong><button type="button" class="quiet" data-office-month="1" aria-label="下个月">›</button></div><div class="office-calendar-grid">${['一','二','三','四','五','六','日'].map(day=>`<span class="office-weekday">${day}</span>`).join('')}${'<span aria-hidden="true"></span>'.repeat(offset)}${Array.from({length:total},(_,index)=>{
   const day=calendarMonth+'-'+String(index+1).padStart(2,'0'),events=byDay.get(day)||[],types=[...new Set(events.map(category))];
   return `<button type="button" class="office-day ${day===current?'today':''} ${day===selectedDate?'selected':''}" data-office-day="${day}" aria-pressed="${day===selectedDate}" aria-label="${day}，${events.length}项节点">${index+1}<span class="office-dots" aria-hidden="true">${types.map(type=>`<i class="${type}-dot"></i>`).join('')}</span></button>`;
  }).join('')}</div><p class="office-calendar-key"><i class="task-dot"></i>事项 <i class="collection-dot"></i>科室落实 <i class="meeting-dot"></i>会议</p><div class="office-agenda-head"><h4>${selectedDate||'近期 7 天'}</h4><button type="button" class="link" data-office="recent">返回近期 7 天</button></div><div class="office-agenda">${upcoming.map(row=>`<button type="button" class="link" data-office-edit="${esc(row.id)}" data-from-agenda="true" aria-label="${esc(row.date.slice(5)+' · '+categoryNames[category(row)]+' · '+row.title)}"><time>${esc(row.date.slice(5))}</time><i class="${category(row)}-dot" aria-hidden="true"></i><span>${esc(row.title)}</span></button>`).join('')||'<p class="small">该范围暂无安排</p>'}</div>`;
 }

 function configureFiles(form,prefix){
  const input=form.querySelector('input[type="file"]'),holder=form.querySelector('.office-file-metadata');
  input.onchange=()=>{
   holder.innerHTML=[...input.files].map((file,index)=>`<fieldset><legend>${esc(file.name)}</legend><label class="field"><span>收到日期</span><input type="date" value="${today()}" required data-${prefix}-file-date="${index}"></label><label class="field"><span>版本备注</span><input type="text" maxlength="1000" data-${prefix}-file-note="${index}"></label></fieldset>`).join('');
  };
 }
 function collectFiles(form,prefix){
  return [...form.querySelector('input[type="file"]').files].map((file,index)=>{
   return {file, reported:form.querySelector('[data-'+prefix+'-file-date="'+index+'"]').value,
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
  });
 }
 function rememberInlineFiles(form,queue=collectFiles(form,'inline')){
  const id=form.dataset.uploadItem;
  if(queue.length)inlineFiles.set(id,queue);
  else inlineFiles.delete(id);
 }
 async function uploads(queue,id,report,extra={}){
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
    await post({action:'upload',id,name:file.name,note,reported,file:raw,...extra});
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

 async function saveNote(event){
  event.preventDefault();if(busy||uploading)return;
  const form=event.currentTarget,id=form.dataset.officeNote,report=form.querySelector('[role="status"]');
  busy=true;
  try{
   await controlled(controls(form),async()=>{await post({action:'note',id,text:form.elements.note.value});await refresh(true);});
   notes.delete(id);expanded.add(id);
   if(page==='office'){drawLedger();$('#office-list [data-office-item="'+CSS.escape(id)+'"] textarea')?.focus();}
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

 function showCreatedItem(date){
  if(page!=='office')return;
  status='active';term=owner=department=kpi=selectedDate='';
  calendarMonth=date.slice(0,7);
  layout();
 }
 function edit(row=null){
  focusReturn=document.activeElement;
  const active=departments().filter(dep=>dep.status==='启用');
  const names=[...new Set([...all().map(item=>item.owner),
   ...(officeView.data.people||[]).filter(person=>isEmployed(person)&&deptName(person.current_department||person.department)==='医务科').map(person=>person.name)
  ].filter(Boolean))];
  const oldTargets=row?.targets||[],legacyCollection=row?.kind==='collections'||oldTargets.length>0;
  const targetOptions=departments().filter(dep=>dep.status==='启用'||oldTargets.includes(dep.id));
  const selectedName=row?.dept||(row?.department?deptName(row.department):'');
  const editFields=row?`<label class="field"><span>状态</span><select name="status">${options(itemStatuses.map(value=>[value,value]),row.status)}</select></label>
   <label class="field"><span>优先级</span><select name="priority">${options(priorities.map(value=>[value,value]),row.priority)}</select></label>`:'';
  const recordFields=row?.kind==='records'?`<div class="full office-record-fields"><label class="field"><span>指标名称</span><input name="metric" value="${esc(row.metric)}"></label>
   <label class="field"><span>数值 *</span><input type="number" name="value" min="0" step="any" required value="${esc(row.value)}"></label>
   <label class="field"><span>单位</span><input name="unit" value="${esc(row.unit)}"></label></div>`:'';
  utility(row?'办公事项 · 详情与编辑':'新建工作事项',`<form id="office-form"><div class="form-grid"><label class="field"><span>事项标题 *</span><input name="title" required maxlength="120" value="${esc(row?.title)}"></label><label class="field"><span>截止／安排日期 *</span><input name="date" type="date" required value="${esc(row?.date||selectedDate||today())}"></label>
   ${row?'':`<fieldset class="full office-create-modes"><legend>执行方式 *</legend><label><input type="checkbox" name="internal" checked>科内专人／内部安排</label><label><input type="checkbox" name="collection">多科室落实／材料催收</label></fieldset>`}
   <div class="full office-form-internal"><label class="field"><span>医务科经办人</span><input name="owner" list="office-owners" maxlength="80" value="${esc(row?.owner)}"><datalist id="office-owners">${names.map(name=>`<option value="${esc(name)}">`).join('')}</datalist></label><label class="field"><span>配合部门</span><input name="dept" list="office-cooperation" maxlength="120" value="${esc(selectedName)}"><datalist id="office-cooperation">${active.map(dep=>`<option value="${esc(dep.name)}">`).join('')}</datalist></label></div>
   <fieldset class="full office-targets" ${legacyCollection?'':'hidden'}><legend>应报科室名单</legend><div>${targetOptions.map(dep=>`<label><input type="checkbox" name="targets" value="${esc(dep.id)}" ${oldTargets.includes(dep.id)?'checked':''}>${esc(dep.name)}${dep.status==='启用'?'':'（已停用）'}</label>`).join('')||'<p>暂无可选科室</p>'}</div></fieldset>
   ${editFields}${recordFields}
   <label class="field full"><span>背景说明</span><textarea name="content" rows="4" maxlength="10000">${esc(row?.content)}</textarea></label>
   ${row?'':`<div class="full office-attachments"><label class="field"><span>依据附件（可多选，每份不超过 10 MB）</span><input id="office-new-files" name="files" type="file" multiple accept="${fileTypes}"></label><div class="office-file-metadata"></div></div>`}
   </div><p id="office-error" role="alert"></p><div class="dialog-foot">${row?`<button type="button" data-office-export="${esc(row.id)}">导出正文</button><button type="button" data-office-files="${esc(row.id)}">附件管理</button><button type="button" class="danger" data-office-delete="${esc(row.id)}">删除事项</button>`:''}<button type="submit" class="primary">${row?'保存记录':'创建工作事项'}</button></div></form>`);
  const form=$('#office-form');
  let committedId=null;
  if(!row){
   configureFiles(form,'new');
   const sync=()=>{
    const internal=form.elements.internal.checked,collection=form.elements.collection.checked;
    form.querySelector('.office-form-internal').hidden=!internal;
    form.elements.owner.required=internal;
    form.elements.owner.disabled=!internal;form.elements.dept.disabled=!internal;
    form.querySelector('.office-targets').hidden=!collection;
   };
   form.elements.internal.onchange=form.elements.collection.onchange=sync;
   sync();
  }
  form.onsubmit=async event=>{
   event.preventDefault();if(busy||uploading||!form.reportValidity())return;
   const dialog=$('#utility'),report=$('#office-error');
   let queue=[],initial=0;
   busy=true;
   try{
    if(!row){queue=collectFiles(form,'new');initial=queue.length;}
    const value=form.elements.dept.value.trim(),matched=active.filter(dep=>dep.name===value);
    const linked=row&&value===selectedName?row.department||'':matched.length===1?matched[0].id:'';
    const targets=[...form.querySelectorAll('[name="targets"]:checked')].map(input=>input.value);
    const fields={title:form.elements.title.value,date:form.elements.date.value,content:form.elements.content.value,
                  owner:form.elements.owner.value.trim(),department:linked,dept:value,targets};
    if(!row&&!committedId){
     fields.internal=form.elements.internal.checked;
     const collecting=form.elements.collection.checked;
     if(!fields.internal&&!collecting)throw Error('请至少选择一种执行方式');
     if(fields.internal&&!fields.owner)throw Error('请填写医务科经办人');
     if(collecting&&targets.length<2)throw Error('多科室落实请至少选择两个应报科室');
     if(!collecting)fields.targets=[];
    }
    await controlled(controls(form),async()=>{
     if(row){
      Object.assign(fields,{status:form.elements.status.value,priority:form.elements.priority.value});
      if(row.kind==='records')for(const key of ['metric','value','unit'])fields[key]=form.elements[key].value;
      await post({action:'save',item:{...row,...fields}});
     }
     else if(!committedId){
      if(data.requires_migration){
       await post({},officePath+'/migrate');
       data.requires_migration=false;
      }
      const saved=await post({action:'work-save',item:fields});
      committedId=saved.item_id;
     }
     const uploadError=queue.length?await uploads(queue,committedId,report):'';
     await refresh(true);
     if(uploadError)throw Error(uploadError);
    },dialog);
    dialog.appDirty=false;dialog.close();
    if(row){if(page==='office')layout();}
    else showCreatedItem(fields.date);
    toast(row?'办公事项已保存':'工作事项已创建');
   }catch(error){
    if(workstationLocked||!form.isConnected)return;
    if(committedId){
     retainFiles(form,'new',queue);
     showCreatedItem(form.elements.date.value);
     for(const field of form.querySelectorAll('.form-grid > :not(.office-attachments) input,.form-grid textarea'))field.disabled=true;
     form.querySelector('button[type="submit"]').textContent='重试附件';
     report.textContent=`工作事项已创建。已归档 ${initial-queue.length} 份。${error.message}`;
    }else report.textContent=error.message;
   }finally{busy=false;}
  };
 }

 async function attachmentDialog(id,departmentId=''){
  focusReturn=document.activeElement;
  utility('附件管理','<p role="status">正在读取归档附件…</p>');
  try{
   await refresh();const row=findItem(id);
   if(!row)throw Error('事项不存在，请刷新');
   attachmentContext={id,department:departmentId};
   utility(departmentId?deptName(departmentId)+' · 报送材料':row.title+' · 任务依据与附件',`<section class="office-attachments"><form id="office-upload-form"><label class="field"><span>选择附件（可多选，每份不超过 10 MB）</span><input id="office-upload-file" type="file" multiple required accept="${fileTypes}"></label><div class="office-upload-meta"><label class="field"><span>收到日期</span><input id="office-file-date" type="date" required value="${today()}"></label><label class="field"><span>版本备注</span><input id="office-file-note" maxlength="1000"></label></div>${departmentId&&!isDone(row)?'<label class="office-received-check"><input id="office-file-received" type="checkbox">上传成功后，同时标记该科室已收</label>':''}<button class="primary" type="submit">上传并归档</button><p id="office-upload-status" role="status"></p></form><h3>已归档附件</h3><div id="office-file-list"></div></section>`);
   paintAttachments();$('#office-upload-form').onsubmit=uploadAttachments;
  }catch(error){if(!workstationLocked)toast(error.message);}
 }
 function paintAttachments(){
  const list=$('#office-file-list');
  if(list&&attachmentContext)list.innerHTML=attachmentRows(fileRows(attachmentContext.id,attachmentContext.department),true);
 }
 async function uploadAttachments(event){
  event.preventDefault();if(busy||uploading)return;
  const form=event.currentTarget,dialog=$('#utility'),report=$('#office-upload-status'),input=$('#office-upload-file');
  const additional={department:attachmentContext.department,received:$('#office-file-received')?.checked||false};
  const queue=[...input.files].map(file=>({file,reported:$('#office-file-date').value,note:$('#office-file-note').value}));
  const initial=queue.length;
  uploading=true;
  try{
   await controlled(controls(dialog),async()=>{
    const uploadError=await uploads(queue,attachmentContext.id,report,additional);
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
  try{data=await api('/api/office');officeView=await api('/api/state?date='+today());}catch(e){toast(e.message);return;}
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
 async function changed(body,after,revision=data.revision){
  if(busy||uploading)return;
  busy=true;
  try{
   const result=await post(body,'/api/office',revision);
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
 function openFromAgenda(row){
  if(!row)return;
  status='all';term=owner=department=kpi='';selectedDate=row.date;
  expanded.add(row.id);
  if(tab!=='home'){go('office/home');return;}
  layout();
  const summary=$('#office-list [data-office-item="'+CSS.escape(row.id)+'"] summary');
  summary?.focus();summary?.scrollIntoView({block:'nearest'});
 }
 document.addEventListener('click',async event=>{
  const b=event.target.closest('[data-office],[data-office-tab],[data-office-status],[data-office-kpi],[data-office-edit],[data-office-toggle],[data-office-export],[data-office-delete],[data-office-receive],[data-office-phone],[data-office-month],[data-office-day],[data-office-files],[data-office-file-delete]');
  if(!b||busy||uploading)return;
  try{
   if(b.dataset.officeFiles){
    if(canLeave())await attachmentDialog(b.dataset.officeFiles,b.dataset.filesDepartment||'');
    return;
   }
   if(b.dataset.officeFileDelete){
    if(confirm('确认删除此附件？文件将从工作台移除，请先确认已有留存。')){
     await changed({action:'file-delete',file_id:b.dataset.officeFileDelete},paintAttachments);
    }
    return;
   }
   if(b.dataset.officeReceive){
    const id=b.dataset.project,departmentId=b.dataset.officeReceive;
    await changed({action:'receive',id,department:departmentId,expected_received_at:findItem(id)?.received?.[departmentId]??null},result=>{
     const received=result.items.find(row=>row.id===id).received?.[departmentId]??null;
     undoReceipt={id,department:departmentId,expected:received,revision:result.revision};
     toast('收件状态已更新');
    });
    $('#office-list [data-project="'+CSS.escape(id)+'"][data-office-receive="'+CSS.escape(departmentId)+'"]')?.focus();
    return;
   }
   if(b.dataset.officePhone){
    focusReturn=b;
    const id=b.dataset.officePhone,phones=numbers(id);
    utility(deptName(id)+' · 催办电话',`<p>${phones.length?phones.map(number=>`<button class="link contact-number" data-search-copy="${esc(number)}">${esc(number)}</button>`).join(' ／ '):'暂无启用电话，请在院内通讯录维护。'}</p>`);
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
    term=owner=department='';
    if(tab==='home'){
     $('#office-search').value='';$('#office-owner').value='';$('#office-department').value='';
    }
    drawCalendar();drawLedger();
    $('#office-calendar [data-office-day="'+selectedDate+'"]')?.focus();
    return;
   }
   if(b.dataset.officeTab){go('office/'+b.dataset.officeTab);return;}
   if(b.dataset.officeStatus){status=b.dataset.officeStatus;kpi='';drawLedger();return;}
   if(b.dataset.officeKpi){
    kpi=kpi===b.dataset.officeKpi?'':b.dataset.officeKpi;
    status=kpi?'all':'active';term=owner=department=selectedDate='';
    if(tab!=='home'){go('office/home');return;}
    $('#office-search').value='';$('#office-owner').value='';$('#office-department').value='';
    drawLedger();drawCalendar();return;
   }
   if(b.dataset.officeEdit){
    const row=findItem(b.dataset.officeEdit);
    if(b.dataset.fromAgenda)openFromAgenda(row);
    else if(row&&canLeave())edit(row);
    return;
   }
   if(b.dataset.officeToggle){
    const row=findItem(b.dataset.officeToggle);
    if(row)await changed({action:'save',item:{...row,status:isDone(row)?'待处理':'已完成'}});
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
      expanded.delete(b.dataset.officeDelete);notes.delete(b.dataset.officeDelete);inlineFiles.delete(b.dataset.officeDelete);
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
    case 'undo-receipt':
     if(undoReceipt){
      const {id,department:departmentId,expected,revision}=undoReceipt;
      await changed({action:'receive-undo',id,department:departmentId,expected_received_at:expected},()=>{
       undoReceipt=null;
       toast('已撤销上次收件切换');
      },revision);
      $('#office-list [data-project="'+CSS.escape(id)+'"][data-office-receive="'+CSS.escape(departmentId)+'"]')?.focus();
     }
     break;
    case 'reload':render();break;
    case 'new':if(canLeave())edit();break;
    case 'backup':{
     const result=await api('/api/backup',{}),link=document.createElement('a');
     link.href='/api/backup/download?name='+encodeURIComponent(result.name);link.download=result.name;link.click();break;
    }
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
  if(!workstationLocked&&(busy||uploading||notes.size||inlineFiles.size||$('#utility')?.open&&$('#utility').appDirty)){
   event.preventDefault();event.returnValue='';
  }
 });
 document.addEventListener('DOMContentLoaded',()=>{$('#utility').addEventListener('close',()=>{
  if(page==='office'&&focusReturn?.isConnected)focusReturn.focus();
  focusReturn=null;attachmentContext=null;
 });});
 function clearSession(){
  ++sequence;data={items:[],files:[],revision:0,kpis:{}};
  officeView={data:{departments:[],people:[],contacts:[]}};
  undoReceipt=attachmentContext=focusReturn=null;busy=uploading=false;
  term=owner=department=kpi=selectedDate=calendarMonth='';status='active';expanded.clear();notes.clear();inlineFiles.clear();
 }
 return {render,importDialog,clearSession};
})();
