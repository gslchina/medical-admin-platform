/* Office ledger: the former prototype's five workflows, on the shared local API. */
function officeDateShift(value,days){
 const shifted=new Date(value+'T12:00:00Z');
 shifted.setUTCDate(shifted.getUTCDate()+days);
 return shifted.toISOString().slice(0,10);
}

function selectOfficeMetrics(items,today,completedMonths){
 const open=items.filter(row=>row.status!=='已完成');
 const collections=items.filter(row=>row.kind==='collections');
 const tasks=open.filter(row=>row.kind==='tasks');
 const openCollections=open.filter(row=>row.kind==='collections');
 const nodes=open.filter(row=>['tasks','collections','meetings'].includes(row.kind));
 const monday=officeDateShift(today,-((new Date(today+'T12:00:00Z').getUTCDay()+6)%7));
 const sunday=officeDateShift(monday,6);
 const recentEnd=officeDateShift(today,6);
 const month=today.slice(0,7);
 const select=rows=>({rows,ids:rows.map(row=>row.id),count:rows.length});
 return {
  today,collections,
  tasks:select(tasks),
  openCollections:select(openCollections),
  week:select(nodes.filter(row=>row.date>=monday&&row.date<=sunday)),
  completed:select(items.filter(row=>row.status==='已完成'&&completedMonths[row.id]===month)),
  nodes:select(nodes),
  overdue:select(tasks.filter(row=>row.date<today)),
  recent:select(nodes.filter(row=>row.date>=today&&row.date<=recentEnd)),
 };
}

const OfficeUI=(()=>{
 const labels={home:'办公概览',tasks:'任务与待办',docs:'文稿模板',meetings:'活动与会议',records:'数据记录与统计',collab:'科室协同',collections:'材料催收专项'};
 const templates=[
 ['工作通知','关于开展【工作事项】的通知\n\n各相关科室：\n为做好【工作目标】，现将有关事项通知如下：\n一、工作内容\n【具体内容】\n二、时间安排\n【起止时间】\n三、工作要求\n请各科室明确负责人，按时报送相关材料。\n\n医务科\n【日期】'],
 ['会议纪要','【会议名称】会议纪要\n\n会议时间：【时间】\n会议地点：【地点】\n参会科室：【科室】\n一、会议议题\n【议题】\n二、议定事项\n【决议内容】\n三、落实安排\n【责任科室、完成时限】'],
 ['工作总结','【工作名称】工作总结\n\n一、工作开展情况\n【重点工作与完成情况】\n二、存在问题\n【问题及原因】\n三、下一步工作计划\n【改进举措、责任分工与时限】'],
 ['科室协同函','关于协助做好【事项】的函\n\n【相关科室】：\n因【工作背景】，请协助完成以下工作：\n一、协作事项：【内容】\n二、反馈要求：【材料及格式】\n三、反馈时限：【日期】\n\n医务科\n【日期】']];
 let attachmentContext=null,uploading=false;
 let officeView={data:{departments:[],people:[],contacts:[]}},data={items:[],revision:0},tab='home',q='',status='',department='',month='',owner='',selectedDate='',calendarMonth='',activeCollection='',undoReceipt=null,busy=false,sequence=0,draft='',original='',focusReturn=null;
 const all=()=>data.items;
 const selection=()=>selectOfficeMetrics(all(),today(),data.completed_months||{});
 const visible=()=>all().filter(r=>(tab==='home'?r.kind==='tasks':r.kind===tab)&&(!q||[r.title,r.content,r.dept,r.id].join(' ').toLowerCase().includes(q.toLowerCase()))&&(!status||r.status===status)&&(!department||(r.department||r.dept)===department)&&(!month||r.date.startsWith(month))).sort((a,b)=>a.date.localeCompare(b.date)||a.title.localeCompare(b.title,'zh-CN'));
 const findItem=id=>all().find(r=>r.id===id);
 const blank=kind=>({id:'',kind,title:'',department:'',dept:'',date:today(),status:'待处理',priority:'中',content:'',parent:'',value:kind==='records'?'0':'',metric:'',unit:''});
 const options=(values,value)=>values.map(([id,label])=>`<option value="${esc(id)}" ${id===value?'selected':''}>${esc(label)}</option>`).join('');
 const rowBadge=r=>badge(r.status,r.status==='已完成'?'green':r.status==='待反馈'?'amber':r.status==='进行中'?'blue':'gray');
 function download(name,text,type='text/plain;charset=utf-8'){
  const a=document.createElement('a'),url=URL.createObjectURL(new Blob([text],{type}));a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 }
 async function render(){
  const version=++sequence;tab=location.hash.split('/')[1]||'home';if(!['home','collections','calendar'].includes(tab))tab='home';
  $('#actions').innerHTML='<button data-office="backup">导出备份</button><button class="primary" data-office="new">＋ 新建事项</button>';
  $('#content').innerHTML='<section class="panel"><div class="panel-body" role="status">正在读取办公事项…</div></section>';
  try{const next=await api('/api/office');officeView=await api('/api/state?date='+today());if(version!==sequence||page!=='office')return;data=next;layout();}catch(e){if(version===sequence&&page==='office')$('#content').innerHTML=empty('读取办公事项失败',e.message,'<button data-office="reload">重试</button>');}
 }

 const deptName=id=>officeView.data.departments.find(d=>d.id===id)?.name||'原科室';
 function head(title,actions=''){return `<div class="panel-head office-card-head"><h3>${title}</h3>${actions}</div>`;}
 function layout(){
  const selected=selection();
  const counts=[selected.tasks.count,selected.openCollections.count,selected.week.count,selected.completed.count];
  const metrics=[['待办督办','项','需要跟进的未办结事项'],['进行中催收','批','正在跟进的材料专项'],['本周节点','项','本周截止的督办、催收及会议'],['本月已办结','项','按实际办结时间统计']];
  $('#content').innerHTML=`<div id="office-workspace"><nav class="tabs office-tabs" aria-label="日常办公分区">${[['home','办公总览'],['collections','材料催收台账'],['calendar','完整日程历']].map(([k,v])=>`<button data-office-tab="${k}" class="${tab===k?'active':''}" aria-pressed="${tab===k}">${v}</button>`).join('')}</nav><div class="office-kpis">${metrics.map(([label,unit,note],i)=>`<section class="panel office-kpi"><div><span>${label}</span><span class="office-kpi-icon office-tone-${i}" aria-hidden="true">${navigationIcon(i===0?'office':i===1?'contacts':i===2?'rotations':'data')}</span></div><strong class="${counts[i]===0?'is-zero':''}">${counts[i]}<small>${unit}</small></strong><p>${note}</p></section>`).join('')}</div><div class="office-grid ${tab==='calendar'?'office-calendar-full':''}"><div class="office-left">${tab==='home'?`<section class="panel">${head('重点督办清单','<button class="quiet small" data-office="library">全部记录与文稿</button>')}<div class="toolbar"><input id="office-search" class="search" aria-label="搜索督办事项" placeholder="搜索事项、科室或正文…" value="${esc(q)}"><select id="office-owner" aria-label="按经办人筛选"><option value="">全部经办人</option>${options([...new Set(all().map(r=>r.owner).filter(Boolean))].map(x=>[x,x]),owner)}</select><select id="office-status" aria-label="督办状态"><option value="">全部在办状态</option>${options(['待处理','进行中','待反馈'].map(x=>[x,x]),status)}</select></div><div id="office-list"></div></section>`:''}${tab!=='calendar'?`<section class="panel">${head(tab==='collections'?'材料催收台账':'科室材料催收进度','<button class="quiet small" data-office-create="collections">＋ 新建专项</button>')}<div id="office-collections"></div></section>`:''}</div><section class="panel office-calendar-card">${head('联动日历与日程')}<div id="office-calendar"></div></section></div></div>`;
  const search=$('#office-search');if(search){search.oninput=e=>{if(!e.isComposing){q=e.target.value;drawTasks();}};search.oncompositionend=e=>{q=e.target.value;drawTasks();};$('#office-owner').onchange=e=>{owner=e.target.value;drawTasks();};$('#office-status').onchange=e=>{status=e.target.value;drawTasks();};drawTasks(selected);}
  if(tab!=='calendar')drawCollections(selected);drawCalendar(selected);
 }
 function drawTasks(selected=selection()){
  const overdue=new Set(selected.overdue.ids);
  const lookup=q.trim().toLowerCase();
  const filesByItem=new Map();
  if(lookup){
   for(const file of data.files||[]){
    if(!filesByItem.has(file.item))filesByItem.set(file.item,[]);
    filesByItem.get(file.item).push(file.name);
   }
  }
  const matchesSearch=r=>{
   if(!lookup)return true;
   const departments=[r.department,...(r.targets||[])].filter(Boolean).map(deptName);
   const notes=(r.notes||[]).map(note=>note.text);
   const files=filesByItem.get(r.id)||[];
   return [r.title,r.content,r.owner,r.dept,...departments,...notes,...files].join(' ').toLowerCase().includes(lookup);
  };
  const rows=selected.tasks.rows.filter(r=>(!owner||r.owner===owner)&&(!status||r.status===status)&&matchesSearch(r)).sort(
   (a,b)=>Number(overdue.has(b.id))-Number(overdue.has(a.id))||
    (['高','中','低'].indexOf(a.priority)-['高','中','低'].indexOf(b.priority))||a.date.localeCompare(b.date));
  $('#office-list').innerHTML=rows.map(r=>`<details class="office-task"><summary><span class="office-task-title">${esc(r.title)}<small>${r.parent?'有关联工作 · ':''}${esc(r.dept||'')}</small></span><span class="badge gray">${esc(r.owner||'未指定经办人')}</span><time class="${overdue.has(r.id)?'office-overdue':''}">${esc(r.date)}</time>${badge(r.priority,r.priority==='高'?'amber':'gray')}<span>${esc(r.status)}</span></summary><div class="office-task-body"><div class="row-actions"><button class="link" data-office-edit="${esc(r.id)}">详情／编辑</button><button class="quiet small" data-office-toggle="${esc(r.id)}">标记办结</button><button class="quiet small" data-office-files="${esc(r.id)}">任务依据与附件 (${(data.files||[]).filter(f=>f.item===r.id).length})</button></div><p class="office-content">${esc(r.content||'暂无工作说明')}</p><ol class="office-timeline">${(r.notes||[]).map(n=>`<li><time>${esc(n.at.replace('T',' '))}</time><p>${esc(n.text)}</p></li>`).join('')||'<li>暂无推进备注</li>'}</ol><form class="office-note-form" data-office-note="${esc(r.id)}"><label><span class="sr-only">阶段性推进备注</span><textarea name="note" rows="2" maxlength="2000" required placeholder="追加阶段性推进备注…"></textarea></label><button class="primary" type="submit">追加备注</button><span role="status"></span></form></div></details>`).join('')||'<p class="office-empty">暂无匹配的在办督办事项。</p>';
  for(const form of $$('.office-note-form'))form.onsubmit=async e=>{e.preventDefault();if(busy)return;const text=form.elements.note.value;try{if(await mutate({action:'note',id:form.dataset.officeNote,text})){const id=form.dataset.officeNote;drawTasks();const detail=$$('[data-office-note]').find(f=>f.dataset.officeNote===id)?.closest('details');if(detail)detail.open=true;toast('推进备注已追加');}}catch(error){form.querySelector('[role=status]').textContent=error.message;}};
 }
 function numbers(id){return resolvedContacts(officeView).filter(c=>c.department===id&&c.status==='启用').flatMap(c=>[c.short_phone,c.phone]).filter(Boolean);}
 function drawCollections(selected=selection()){
  const rows=selected.collections;
  if(!rows.some(r=>r.id===activeCollection))activeCollection=selected.openCollections.ids[0]||rows[0]?.id||'';
  const row=findItem(activeCollection),el=$('#office-collections');if(!el)return;
  el.innerHTML=`<div class="office-collection-body">${rows.length?`<label class="office-project-picker">专项<select id="office-project">${options(rows.map(r=>[r.id,r.title+(r.status==='已完成'?'（已办结）':'')]),activeCollection)}</select></label>`:''}${row?`<div class="office-project-meta"><span>截稿 ${esc(row.date)} · 经办 ${esc(row.owner||'未指定')}</span><button class="link" data-office-edit="${esc(row.id)}">维护专项</button></div><div class="office-progress"><span>已收 <b>${Object.keys(row.received||{}).length}</b> / ${(row.targets||[]).length} 科</span><progress max="${Math.max(1,(row.targets||[]).length)}" value="${Object.keys(row.received||{}).length}"></progress></div><div class="office-chips">${(row.targets||[]).map(id=>{const received=row.received?.[id],phones=numbers(id);return `<div class="office-chip"><button class="office-receipt ${received?'received':row.date<today()?'late':''}" data-office-receive="${esc(id)}" data-project="${esc(row.id)}" aria-pressed="${!!received}" ${row.status==='已完成'?'disabled':''} title="${esc(deptName(id)+(received?' · 收件 '+received:' · 未交')+(phones.length?' · 电话 '+phones.join(' / '):' · 未登记电话'))}">${esc(deptName(id))}${received?' ✓':' · 未交'}</button><button class="office-phone" data-office-phone="${esc(id)}" aria-label="查看${esc(deptName(id))}催办电话">☎</button><button class="office-materials" data-office-files="${esc(row.id)}" data-files-department="${esc(id)}" aria-label="管理${esc(deptName(id))}报送材料">材料 ${(data.files||[]).filter(f=>f.item===row.id&&f.department===id).length}</button></div>`;}).join('')||'<p>尚未选择应报科室，请维护专项名单。</p>'}</div>${undoReceipt&&undoReceipt.project===row.id?'<button class="link office-undo" data-office="undo-receipt">撤销上次收件切换</button>':''}`:'<p class="office-empty">暂无材料催收专项，新建专项后选择应报科室。</p>'}</div>`;
  if($('#office-project'))$('#office-project').onchange=e=>{activeCollection=e.target.value;drawCollections();};
 }
 function drawCalendar(selected=selection()){
  if(!calendarMonth)calendarMonth=selected.today.slice(0,7);
  const [y,m]=calendarMonth.split('-').map(Number),first=`${calendarMonth}-01`,offset=(new Date(first+'T12:00:00').getDay()+6)%7,total=new Date(y,m,0).getDate();
  const events=selected.nodes.rows;
  const upcoming=(selectedDate?events.filter(r=>r.date===selectedDate):selected.recent.rows.slice()).sort((a,b)=>a.date.localeCompare(b.date));
  $('#office-calendar').innerHTML=`<div class="office-month-head"><button class="quiet" data-office-month="-1" aria-label="上个月">‹</button><strong>${y}年${m}月</strong><button class="quiet" data-office-month="1" aria-label="下个月">›</button></div><div class="office-calendar-grid">${['一','二','三','四','五','六','日'].map(x=>`<span class="office-weekday">${x}</span>`).join('')}${Array.from({length:offset},()=>'<span aria-hidden="true"></span>').join('')}${Array.from({length:total},(_,i)=>{const day=calendarMonth+'-'+String(i+1).padStart(2,'0'),dayEvents=events.filter(r=>r.date===day);return `<button class="office-day ${day===selected.today?'today':''} ${day===selectedDate?'selected':''}" data-office-day="${day}" aria-pressed="${day===selectedDate}" aria-label="${day}，${dayEvents.length}项节点">${i+1}<span class="office-dots">${dayEvents.some(r=>r.kind==='tasks')?'<i class="task-dot"></i>':''}${dayEvents.some(r=>r.kind==='collections')?'<i class="collection-dot"></i>':''}${dayEvents.some(r=>r.kind==='meetings')?'<i class="meeting-dot"></i>':''}</span></button>`;}).join('')}</div><p class="office-calendar-key"><i class="task-dot"></i>督办 <i class="collection-dot"></i>催收 <i class="meeting-dot"></i>会议</p><div class="office-agenda-head"><h4>${selectedDate?esc(selectedDate):'近期7天'}</h4><button class="link" data-office="recent">返回近期7天</button></div><div class="office-agenda">${upcoming.map(r=>`<button class="link" data-office-edit="${esc(r.id)}"><time>${esc(r.date.slice(5))}</time><i class="${r.kind==='collections'?'collection':r.kind==='meetings'?'meeting':'task'}-dot"></i><span>${esc(r.title)}</span></button>`).join('')||'<p class="small">该范围暂无截止节点或会议备忘。</p>'}</div><button class="office-add-schedule" data-office-create="meetings">＋ 添加日程</button>`;
 }
 function draw(){layout();}
 function library(){utility('全部办公记录与文稿',`<div class="office-library-tools">${templates.map(([name],i)=>`<button data-office-template="${i}">${name}模板</button>`).join('')}<button data-office="csv">导出筛选列表</button></div><label>搜索<input id="office-library-search" placeholder="标题、类型、经办人或正文…"></label><div id="office-library-list"></div>`);const update=()=>{const term=$('#office-library-search').value.toLowerCase();$('#office-library-list').innerHTML=all().filter(r=>[r.title,r.content,r.owner,labels[r.kind]].join(' ').toLowerCase().includes(term)).map(r=>`<p><button class="link" data-office-edit="${esc(r.id)}">${esc(r.title)}</button> · ${esc(labels[r.kind])} · ${esc(r.status)}</p>`).join('')||'<p>暂无记录</p>';};$('#office-library-search').oninput=e=>{e.stopPropagation();update();};$('#office-library-search').onchange=e=>e.stopPropagation();update();}
 function readForm(){const form=$('#office-form');if(!form)return null;const row=Object.fromEntries(new FormData(form));row.targets=[...form.querySelectorAll('[name=targets]:checked')].map(e=>e.value);return {...findItem(row.id),...row};}
 function dirty(){return !!$('#utility')?.open&&!!$('#office-form')&&JSON.stringify(readForm())!==original;}
 function discard(){return !dirty()||confirm('有未保存的办公内容，确认放弃？');}
 function edit(row){
  if(!discard())return;focusReturn=document.activeElement;draft=row.id||'';
  const deps=officeView.data.departments.filter(d=>d.status==='启用'||d.id===row.department);
  utility(row.id?'办公事项 · 详情与编辑':'新建'+labels[row.kind],`<form id="office-form"><div class="form-grid"><input type="hidden" name="id" value="${esc(row.id)}"><label class="field"><span>模块</span><select name="kind">${options(Object.entries(labels).filter(([k])=>k!=='home'),row.kind)}</select></label><label class="field"><span>标题 *</span><input name="title" required maxlength="120" value="${esc(row.title)}"></label><label class="field"><span>医务科经办人</span><input name="owner" list="office-owners" maxlength="80" value="${esc(row.owner||'')}" placeholder="选择或填写内部经办人"><datalist id="office-owners">${[...new Set([...all().map(r=>r.owner).filter(Boolean),...officeView.data.people.filter(p=>officeView.data.departments.find(d=>d.id===(p.department||p.current_department))?.name==='医务科').map(p=>p.name)])].map(n=>`<option value="${esc(n)}">`).join('')}</datalist></label><fieldset class="full office-targets" ${row.kind==='collections'?'':'hidden'}><legend>应报科室名单</legend><div>${officeView.data.departments.filter(d=>d.status==='启用'||row.targets?.includes(d.id)).map(d=>`<label><input type="checkbox" name="targets" value="${esc(d.id)}" ${row.targets?.includes(d.id)?'checked':''}>${esc(d.name)}</label>`).join('')}</div></fieldset><label class="field"><span>负责科室</span><select name="department"><option value="">其他／暂不关联</option>${options(deps.map(d=>[d.id,d.name]),row.department)}</select></label><label class="field"><span>其他部门名称</span><input name="dept" value="${esc(row.dept)}"></label><label class="field"><span>截止／活动／记录日期 *</span><input name="date" type="date" required value="${esc(row.date)}"></label><label class="field"><span>状态</span><select name="status">${options(['待处理','进行中','待反馈','已完成'].map(x=>[x,x]),row.status)}</select></label><label class="field"><span>优先级</span><select name="priority">${options(['高','中','低'].map(x=>[x,x]),row.priority)}</select></label><label class="field"><span>关联工作</span><select name="parent"><option value="">无关联</option>${options(all().filter(r=>r.id!==row.id).map(r=>[r.id,labels[r.kind]+' · '+r.title]),row.parent)}</select></label><div class="full office-record-fields" ${row.kind==='records'?'':'hidden'}><label class="field"><span>指标名称（同口径）</span><input name="metric" value="${esc(row.metric||'')}"></label><label class="field"><span>数值 *</span><input type="number" name="value" min="0" step="any" value="${esc(row.value)}" ${row.kind==='records'?'required':''}></label><label class="field"><span>单位</span><input name="unit" value="${esc(row.unit||'')}"></label></div><label class="field full"><span>正文／工作进展／会议决议／反馈记录</span><textarea name="content" rows="10" maxlength="10000">${esc(row.content)}</textarea></label></div><p id="office-error" role="alert"></p><div class="dialog-foot"><button type="button" data-office="txt">导出正文</button>${row.id?`<button type="button" data-office-files="${esc(row.id)}">附件管理</button><button type="button" class="danger" data-office="delete">删除事项</button>`:''}<button type="submit" class="primary">保存记录</button></div>${row.id?`<section class="office-related"><h3>关联工作流</h3><div class="office-quick">${['tasks','docs','meetings','collab'].map(k=>`<button type="button" data-office-related="${k}">＋ ${labels[k]}</button>`).join('')}</div>${row.parent?`<p>来源：<button type="button" class="link" data-office-edit="${esc(row.parent)}">${esc(findItem(row.parent)?.title||row.parent)}</button></p>`:''}${all().filter(r=>r.parent===row.id).map(r=>`<p><button type="button" class="link" data-office-edit="${esc(r.id)}">${esc(r.title)}</button> ${rowBadge(r)}</p>`).join('')}</section>`:''}</form>`);
  const form=$('#office-form');original=JSON.stringify(readForm());
  form.elements.kind.onchange=()=>{const on=form.elements.kind.value==='records';$('.office-record-fields').hidden=!on;$('.office-targets').hidden=form.elements.kind.value!=='collections';form.elements.value.required=on;};
  form.elements.department.onchange=()=>{if(form.elements.department.value)form.elements.dept.value=officeView.data.departments.find(d=>d.id===form.elements.department.value)?.name||'';};
  form.onsubmit=async e=>{e.preventDefault();await save();};
 }
 async function mutate(body,path='/api/office'){if(busy)return null;busy=true;const buttons=$$('#utility button,#utility input,#utility textarea,#utility select,#office-workspace button,#office-workspace input,#office-workspace textarea,#office-workspace select');const disabled=buttons.map(b=>b.disabled);buttons.forEach(b=>b.disabled=true);try{data=await api(path,{...body,revision:data.revision});state=await api('/api/state?date='+encodeURIComponent(state.date));return data;}finally{busy=false;buttons.forEach((b,i)=>b.disabled=disabled[i]);}}
 async function save(close=true){
  const form=$('#office-form');if(!form.reportValidity())return false;
  try{const item=readForm();if(item.kind!=='collections')item.targets=[];if(!await mutate({action:'save',item}))return false;original=JSON.stringify(readForm());$('#utility').appDirty=false;if(close){$('#utility').close();layout();toast('办公记录已保存');}return true;}catch(e){if(!workstationLocked)$('#office-error').textContent=e.message;return false;}
 }
 async function attachmentDialog(id,department=''){
  utility('附件管理','<p role="status">正在读取归档附件…</p>');
  try{data=await api('/api/office');officeView=await api('/api/state?date='+today());const row=findItem(id);if(!row)throw Error('事项不存在，请刷新');attachmentContext={id,department};
   utility(department?deptName(department)+' · 报送材料':row.title+' · 任务依据与附件',`<section class="office-attachments"><p class="small">文件复制进工作台统一保管。同名文件不覆盖；完整SQLite备份包含附件。</p><form id="office-upload-form"><label class="field"><span>选择附件（可多选，每个不超过10MB） *</span><input id="office-upload-file" type="file" multiple required accept=".pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.png,.jpg,.jpeg,.webp,.gif,.txt,.csv,.zip,.7z,.rar"></label><div class="office-upload-meta"><label class="field"><span>${department?'科室报送日期':'收到文件日期'} *</span><input id="office-file-date" type="date" required value="${today()}"></label><label class="field"><span>文件说明／版本备注</span><input id="office-file-note" maxlength="1000" placeholder="如上级通知、首次报送、修订稿…"></label></div>${department&&row.status!=='已完成'?'<label class="office-received-check"><input id="office-file-received" type="checkbox">上传成功后，同时标记该科室已收</label>':''}<button class="primary" type="submit">上传并归档</button><p id="office-upload-status" role="status"></p></form><h3>已归档附件</h3><div id="office-file-list"></div></section>`);
   paintAttachments();$('#office-upload-form').onsubmit=uploadAttachments;
  }catch(e){toast(e.message);}
 }
 function paintAttachments(){
  if(!attachmentContext||!$('#office-file-list'))return;const {id,department}=attachmentContext;
  const files=(data.files||[]).filter(f=>f.item===id&&f.department===department).sort((a,b)=>b.uploaded.localeCompare(a.uploaded));
  $('#office-file-list').innerHTML=files.map(f=>`<article class="office-file-row"><div><strong>${esc(f.name)}</strong><p>${esc(f.note||'未填写备注')}</p><small>${department?'报送':'收到'} ${esc(f.reported)} · 上传 ${esc(f.uploaded.replace('T',' '))} · ${f.size<1024?f.size+' B':(f.size/1024).toFixed(1)+' KB'}</small></div><div class="row-actions"><a class="link" href="/api/office/file?id=${encodeURIComponent(f.id)}&view=1" target="_blank" rel="noopener">打开</a><a class="link" href="/api/office/file?id=${encodeURIComponent(f.id)}" download>另存</a><button type="button" class="quiet small" data-office-file-delete="${esc(f.id)}">删除</button></div></article>`).join('')||'<p class="small">暂无附件。上传任务通知或科室材料后，会保存在这里。</p>';
 }
 async function uploadAttachments(e){
  e.preventDefault();if(busy||uploading)return;
  const files=[...$('#office-upload-file').files],reported=$('#office-file-date').value,note=$('#office-file-note').value,received=$('#office-file-received')?.checked||false,context={...attachmentContext};
  if(!files.length)return;let saved=0,controls=[],wasDisabled=[];
  try{
   for(const file of files){if(file.size===0||file.size>10*1024*1024)throw Error(file.name+'：文件为空或超过10MB');}
   uploading=true;controls=$$('#utility button,#utility input,#utility select');wasDisabled=controls.map(c=>c.disabled);controls.forEach(c=>c.disabled=true);
   // Lock the dialog for the whole batch, including file reads and per-file saves.
   $('#utility').appPending=(Number($('#utility').appPending)||0)+1;
   for(const file of files){
    $('#office-upload-status').textContent=`正在归档 ${saved+1}/${files.length}：${file.name}`;
    const raw=await fileBase64(file);
    if(!await mutate({action:'upload',id:context.id,department:context.department,name:file.name,note,reported,received,file:raw}))throw Error('操作正在进行，请稍后重试');
    saved++;paintAttachments();
   }
   $('#office-upload-file').value='';$('#office-file-note').value='';$('#utility').appDirty=false;
   $('#office-upload-status').textContent=`已归档 ${saved} 份附件。`;
  }catch(error){if(!workstationLocked)$('#office-upload-status').textContent=`已归档 ${saved} 份；${error.message}。请核对列表，选择未成功的文件重试。`;}
  finally{if($('#utility').appPending)$('#utility').appPending--;if(!$('#utility').appPending)$('#utility').removeAttribute('aria-busy');uploading=false;controls.forEach((c,i)=>c.disabled=wasDisabled[i]);if(!workstationLocked&&page==='office'){if(tab==='home')drawTasks();if(tab!=='calendar')drawCollections();}}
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
      const done=await mutate({...candidate,preview_token:result.preview_token},'/api/office/import/confirm');
      if(output.isConnected)output.innerHTML=summary(done.report);
      if(page==='office')layout();
      toast('迁入完成');
     }catch(e){output.textContent=e.message;}
    };
   }catch(e){if(attempt===generation)output.textContent=e.message;}
   finally{button.disabled=false;}
  };
 }
 document.addEventListener('click',async e=>{
  const b=e.target.closest('[data-office],[data-office-tab],[data-office-create],[data-office-template],[data-office-edit],[data-office-toggle],[data-office-related],[data-office-receive],[data-office-phone],[data-office-month],[data-office-day],[data-office-files],[data-office-file-delete]');if(!b||busy||uploading)return;
  try{
   if(b.dataset.officeFiles){if(!discard())return;await attachmentDialog(b.dataset.officeFiles,b.dataset.filesDepartment||'');return;}
   if(b.dataset.officeFileDelete){if(confirm('确认删除此附件？文件将从工作台移除，请先确认已有留存。')){await mutate({action:'file-delete',file_id:b.dataset.officeFileDelete});paintAttachments();if(page==='office'){if(tab==='home')drawTasks();if(tab!=='calendar')drawCollections();}}return;}
   if(b.dataset.officeReceive){
    const project=b.dataset.project,id=b.dataset.officeReceive;
    const previous=findItem(project)?.received?.[id]??null;
    const next=await mutate({action:'receive',id:project,department:id,expected_received_at:previous});
    if(next){
     const expected=next.items.find(row=>row.id===project)?.received?.[id]??null;
     undoReceipt={project,id,expected};
     drawCollections();
    }
    return;
   }
   if(b.dataset.officePhone){const id=b.dataset.officePhone,phones=numbers(id);utility(deptName(id)+' · 催办电话',`<p>${phones.length?phones.map(n=>`<button class="link contact-number" data-search-copy="${esc(n)}">${esc(n)}</button>`).join(' ／ '):'暂无启用电话，请在院内通讯录维护。'}</p>`);return;}
   if(b.dataset.officeMonth){const [year,monthIndex]=calendarMonth.split('-').map(Number);const target=new Date(year,monthIndex-1+Number(b.dataset.officeMonth),1,12);calendarMonth=`${target.getFullYear()}-${String(target.getMonth()+1).padStart(2,'0')}`;drawCalendar();return;}
   if(b.dataset.officeDay){selectedDate=b.dataset.officeDay;drawCalendar();return;}
   if(b.dataset.officeTab){q='';status='';owner='';department='';month='';go('office/'+b.dataset.officeTab);return;}
   if(b.dataset.officeCreate){edit(blank(b.dataset.officeCreate));return;}
   if(b.dataset.officeTemplate!==undefined){const [name,text]=templates[Number(b.dataset.officeTemplate)];edit({...blank('docs'),title:name+'（草稿）',content:text});return;}
   if(b.dataset.officeEdit){const row=findItem(b.dataset.officeEdit);if(row)edit(row);return;}
   if(b.dataset.officeToggle){const row=findItem(b.dataset.officeToggle);if(await mutate({action:'save',item:{...row,status:row.status==='已完成'?'待处理':'已完成'}}))layout();return;}
   if(b.dataset.officeRelated){if(dirty()&&!await save(false))return;const source=findItem(draft);if(source){const kind=b.dataset.officeRelated;edit({...blank(kind),parent:source.id,title:(kind==='tasks'?'落实：':'关联：')+source.title,department:source.department,dept:source.dept,date:source.date,content:kind==='docs'?templates[0][1]:source.content});}return;}
   switch(b.dataset.office){
    case 'library':library();break;
    case 'recent':selectedDate='';calendarMonth=today().slice(0,7);drawCalendar();break;
    case 'undo-receipt':
     if(undoReceipt&&await mutate({action:'receive',id:undoReceipt.project,department:undoReceipt.id,
                                  expected_received_at:undoReceipt.expected})){
      undoReceipt=null;
      drawCollections();
     }
     break;
    case 'reload':render();break;
    case 'new':edit(blank(tab==='collections'?'collections':tab==='calendar'?'meetings':'tasks'));break;
    case 'clear':q='';status='';department='';month='';layout();break;
    case 'backup':{const result=await api('/api/backup',{});const a=document.createElement('a');a.href='/api/backup/download?name='+encodeURIComponent(result.name);a.download=result.name;a.click();toast('完整备份包含医院资料、办公记录和附件');break;}
    case 'import':importDialog();break;
    case 'txt':{const r=readForm();download((r.title||'文稿')+'.txt',r.content||r.title);break;}
    case 'csv':{const quote=s=>'"'+String(s??'').replace(/^[=+@\-]/,"'$&").replaceAll('"','""')+'"';download('办公清单-'+today()+'.csv','\ufeff'+[['编号','模块','标题','科室','日期','状态','优先级','内容','关联编号','数值','指标','单位'],...all().filter(r=>!$('#office-library-search')||[r.title,r.content,r.owner,labels[r.kind]].join(' ').toLowerCase().includes($('#office-library-search').value.toLowerCase())).map(r=>[r.id,labels[r.kind],r.title,r.dept,r.date,r.status,r.priority,r.content,r.parent,r.value,r.metric,r.unit])].map(r=>r.map(quote).join(',')).join('\r\n'),'text/csv;charset=utf-8');break;}
    case 'delete':if(confirm('确认删除此办公事项？关联事项将保留并解除来源关联。')){if(await mutate({action:'delete',id:draft})){original=JSON.stringify(readForm());$('#utility').close();layout();toast('办公事项已删除');}}break;
   }
  }catch(error){toast(error.message);}
 });
 document.addEventListener('click',e=>{if(!$('#office-form'))return;if(e.target.closest('#nav a')){if(busy||!discard()){e.preventDefault();e.stopImmediatePropagation();}}},true);
 window.addEventListener('beforeunload',e=>{if(!workstationLocked&&(dirty()||uploading||($('#office-upload-form')&&$('#utility').open&&$('#utility').appDirty))){e.preventDefault();e.returnValue='';}});
 document.addEventListener('DOMContentLoaded',()=>{$('#utility').addEventListener('close',()=>{if(page==='office'&&focusReturn?.isConnected)focusReturn.focus();});});
 function clearSession(){
  ++sequence;
  data={items:[],revision:0};
  officeView={data:{departments:[],people:[],contacts:[]}};
  attachmentContext=undoReceipt=focusReturn=null;
  draft=original='';
  uploading=false;
 }
 return {render,importDialog,clearSession};
})();
