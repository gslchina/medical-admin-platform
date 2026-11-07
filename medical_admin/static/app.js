'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const today=()=>{const d=new Date();return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;};
let schemas={},token='',state={data:{}},page='dashboard',query='',filter='',editorDirty=false,editEntity='',editId='',visibleRows=[],selected=new Set();
const pages={dashboard:['全院总览','◫','把科室、人员与床位信息连接在一起。'],departments:['科室管理','▦','查看各科人员、轮转、床位与联系方式。'],beds:['病区与床位','▤','按床号管理开放床位，让分配调整有据可查。'],rotations:['新员工轮转','⇄','从分段安排到正式定科，清晰掌握每个人的去向。'],contacts:['院内通讯录','☏','全院联系方式，一处维护，随时查找。'],data:['数据管理','⚙','先维护科室，再建立人员档案；集中管理资料和备份。']};
const UNASSIGNED='__unassigned__';
let bedTab='beds',dataTab='departments',activityMode='',activityKind='',activityState='',statusFilter='',gradeFilter='',sortKey='',sortAsc=true;
const entity=()=>page==='beds'?bedTab:page==='data'?dataTab:page;
function toast(msg){$('#toast').textContent=msg;$('#toast').classList.remove('hidden');setTimeout(()=>$('#toast').classList.add('hidden'),4000);}
async function api(path,body){
 const r=await fetch(path,body?{method:'POST',headers:{'Content-Type':'application/json','X-App-Token':token},body:JSON.stringify(body)}:{});
 if(r.status===401){editorDirty=false;location.replace('/');throw Error('请重新登录');}
 let data;try{data=JSON.parse(await r.text());}catch(e){throw Error(body?'未收到完整操作结果，请先刷新核对，避免重复提交。':'未收到完整资料，请点击 Reload 后重试。');}
 if(!r.ok)throw Error(data.error||'请求失败');return data;
}
const items=k=>state.data[k]||[];
const find=(k,id)=>items(k).find(r=>r.id===id);
function name(k,id){if(k==='departments'&&id===UNASSIGNED)return '未定科';const r=find(k,id);return r?(r.name||r.number):'—';}
function ref(k,id){if(k==='departments'&&id===UNASSIGNED)return badge('未定科','amber');return id&&find(k,id)?`<button class="link" data-detail="${k}" data-id="${esc(id)}">${esc(name(k,id))}</button>`:'—';}
function badge(text,kind=''){return `<span class="badge ${kind}">${esc(text)}</span>`;}
function statusBadge(r){return badge(r.rotation_label||r.status,r.rotation_label?'amber':(['停用','离职','退休','取消'].includes(r.status)?'gray':''));}
function empty(title,desc,action=''){return `<div class="empty"><div class="empty-icon">▧</div><h3>${esc(title)}</h3><p>${esc(desc)}</p>${action}</div>`;}
function buttonNew(k,label){return `<button class="primary" data-new="${k}">＋ ${label||'新增'+schemas[k].label}</button>`;}
async function refresh(){state=await api('/api/state?date='+$('#asof').value);render();const d=$('#detail');if(d.open&&d.dataset.entity){if(find(d.dataset.entity,d.dataset.id))await detail(d.dataset.entity,d.dataset.id);else d.close();}}
function go(k){location.hash=k==='people'?'data/people':k;}
function render(){
 if(!schemas.departments||!state.stats)return;
 const route=location.hash.slice(1).split('/');
 page=route[0]==='people'?'data':pages[route[0]]?route[0]:'dashboard';
 if(page==='data')dataTab=route[0]==='people'?'people':(['people','departments','activities','exchange','backups'].includes(route[1])?route[1]:'departments');
 $('#nav').innerHTML=Object.entries(pages).map(([k,v])=>`<a href="#${k}" class="${page===k?'active':''}"><span class="nav-icon">${v[1]}</span>${v[0]}</a>`).join('');
 $('#page-title').textContent=pages[page][0];$('#page-subtitle').textContent=pages[page][2];$('#breadcrumb').textContent='工作空间 / '+pages[page][0];$('#footer-date').textContent='数据日期 '+state.date;
 const hist=state.date!==today();$('#historical').classList.toggle('hidden',!hist&&!state.earliest);
 $('#historical').textContent=hist?`正在查看 ${state.date} 的资料。新增和修改请确认生效日期；轮转计划按本次查看日期计算。${state.earliest&&state.date<state.earliest?' 此日期早于建档基准，无历史记录。':''}`:(!state.earliest?'开始建立你的医院档案：建议先新增科室与病区，再录入人员和床位。':'');
 if(!hist&&state.earliest)$('#historical').classList.add('hidden');
 $('#actions').innerHTML='';
 if(page==='dashboard')renderDashboard();else if(page==='data')renderData();else renderList();
}
function renderDashboard(){
 const s=state.stats;
 $('#actions').innerHTML=`<button data-action="refresh">↻ 刷新数据</button>${buttonNew('people','新增人员')}`;
 $('#content').innerHTML=`<div class="stats">${[
 ['在职人员',s.people,`医生 ${s.doctors} · 医技 ${s.technicians}`,'people','♧'],['临床 / 医技科室',s.departments,'启用科室 · 关联人员与床位','departments','▦'],['开放床位',s.beds,`核定床位 ${s.approved} · 按病区口径汇总`,'beds','▤'],['当前轮转人员',s.rotating,`待安排 / 到期待处理 ${s.pending}`,'rotations','⇄']
 ].map(([label,n,desc,k,icon])=>`<button class="stat" data-go="${k}"><span class="stat-label">${label}<span class="stat-icon">${icon}</span></span><strong>${n}<small> ${k==='beds'?'张':k==='departments'?'个':'人'}</small></strong><small>${desc}</small></button>`).join('')}</div><div class="columns"><div><section class="panel"><div class="panel-head"><div><h3>科室概况</h3><small>人员、轮转与开放床位一览</small></div><button class="quiet" data-go="departments">全部科室 →</button></div>${items('departments').length?`<div class="table-wrap"><table><thead><tr><th>科室名称</th><th>主任</th><th>当前科室人数</th><th>其中轮转</th><th>开放床位</th></tr></thead><tbody>${items('departments').filter(d=>d.status==='启用').map(d=>`<tr><td>${ref('departments',d.id)}<span class="subtext">${esc(d.category)}</span></td><td>${ref('people',d.director)}</td><td>${d.people_count} 人</td><td>${d.rotation_count?badge(d.rotation_count+' 人','amber'):'—'}</td><td>${d.bed_count} 张</td></tr>`).join('')}</tbody></table></div>`:empty('建立你的第一个科室','科室建立后，人员和床位会自动关联汇总。',buttonNew('departments'))}</section><section class="panel"><div class="panel-head"><h3>快速查找</h3><small>人员 · 科室 · 电话 · 床号</small></div><div class="panel-body"><input class="search" id="global-search" placeholder="输入姓名、工号、科室、电话或床号…" aria-label="全局搜索"><div id="global-results"></div></div></section></div><div><section class="panel"><div class="panel-head"><h3>职称结构</h3><small>在职医生 / 医技</small></div><div class="panel-body">${['正高','副高','中级','初级','未定级','待补充'].map(g=>{const n=items('people').filter(p=>p.status==='在职'&&(p.grade||'待补充')===g).length;return `<div class="distribution"><span>${g}</span><span class="bar"><progress max="${Math.max(1,s.people)}" value="${n}"></progress></span><span>${n}</span></div>`;}).join('')}</div></section><section class="panel"><div class="panel-head"><h3>近期维护</h3><small>最近操作</small></div><div class="panel-body" id="recent">正在读取…</div></section></div></div>`;
 // Keep search prominent and history independent from the summary column height.
 const content=$('#content'),layout=content.querySelector('.columns');
 const quick=layout.children[0].children[1],recent=layout.children[1].children[1];
 quick.classList.add('quick-search');recent.classList.add('recent-panel');
 content.insertBefore(quick,content.querySelector('.stats'));content.append(recent);
 api('/api/history').then(rows=>{if(!$('#recent'))return;$('#recent').innerHTML=rows.slice(0,6).map(r=>`<div class="activity"><span class="activity-dot"></span><div><strong>${esc(schemas[r.entity].label)} · ${esc(r.payload.name||r.payload.number||(r.entity==='activities'?name('people',r.payload.person)+' · '+r.payload.kind:'轮转安排'))}</strong><small>生效 ${r.effective} · ${esc(r.reason)}</small></div></div>`).join('')||'<p class="small">尚无维护记录。保存资料后会显示在这里。</p>';}).catch(e=>toast(e.message));
 $('#global-search').addEventListener('input',e=>{const q=e.target.value.trim();$('#global-results').innerHTML=q?searchRecords(q).map(r=>`<div class="activity search-result"><span>${badge(schemas[r.entity].label)}</span><div>${ref(r.entity,r.id)} <span class="small">${esc(r.context)}</span><div class="phone">${esc(r.phone)} ${r.short_phone?'短号 '+esc(r.short_phone):''}</div>${r.extra?`<small>${esc(r.extra)}</small>`:''}</div></div>`).join('')||'<p>没有匹配结果</p>':'';});
}
const columns={departments:[['科室','name'],['类别','category'],['主任','director'],['位置','locations'],['人数','people_count'],['开放床位','bed_count'],['状态','status']],people:[['工号','employee_no'],['姓名','name'],['类别','category'],['当前科室','current_department'],['职称','title'],['职务','position'],['状态／安排','status']],activities:[['人员','person'],['类型','kind'],['事项及去向','destination'],['开始','start'],['预计结束','end'],['实际返回','returned'],['脱岗','off_duty'],['当前状态','current_status']],allocations:[['病区','ward'],['科室','department'],['开放床位','count']],wards:[['病区','name'],['楼幢','building'],['楼层','floor'],['统计依据','count_mode'],['状态','status']],beds:[['床号','number'],['病区','ward'],['房间','room'],['科室','department']],rotations:[['人员','person'],['轮转科室','department'],['开始','start'],['结束','end'],['状态','status']],contacts:[['名称','name'],['类型','kind'],['科室／部门','department'],['电话','phone'],['短号','short_phone'],['状态','status']]};
function resolvedContacts(view=state){const data=view.data,people=data.people||[],contacts=data.contacts||[],linked=new Set(contacts.filter(c=>c.person).map(c=>c.person));return [...contacts.map(c=>{const p=people.find(p=>p.id===c.person);return p?{...c,name:p.name,phone:p.phone,short_phone:p.short_phone,department:p.current_department}:c;}),...people.filter(p=>!linked.has(p.id)&&(p.phone||p.short_phone)).map(p=>({id:p.id,name:p.name,kind:'个人',person:p.id,department:p.current_department,phone:p.phone,short_phone:p.short_phone,status:p.status==='在职'?'启用':'停用',_person:true}))];}
function viewName(k,id,view=state){if(id===UNASSIGNED)return '未定科';const r=(view.data[k]||[]).find(r=>r.id===id);return r?.name||r?.number||'';}
function contactSearchText(c,view=state){const p=(view.data.people||[]).find(p=>p.id===c.person);return [c.name,p?.employee_no,viewName('departments',c.department,view),c.group,c.phone,c.short_phone,c.extra,c.notes,c.status].filter(Boolean).join(' ').toLowerCase();}
function searchRecords(query,view=state){
 const q=query.trim().toLowerCase();if(!q)return [];
 const results=new Map();
 const add=r=>{const key=r.entity+':'+r.id,old=results.get(key);if(old){old.extra=[...new Set([old.extra,r.extra].filter(Boolean))].join('；');}else results.set(key,r);};
 for(const c of resolvedContacts(view))if(contactSearchText(c,view).includes(q))add({entity:c.person?'people':'contacts',id:c.person||c.id,label:c.name,context:[viewName('departments',c.department,view)||c.group,c.status==='停用'?'停用':''].filter(Boolean).join(' · '),phone:c.phone||'',short_phone:c.short_phone||'',extra:c.extra||''});
 for(const k of ['people','departments','beds'])for(const r of view.data[k]||[]){
  const context=k==='people'?[r.employee_no,viewName('departments',r.current_department,view),r.status]:k==='beds'?[viewName('departments',r.department,view),viewName('wards',r.ward,view),r.room]:[r.category,r.locations,r.status];
  if([...Object.values(r),...context].join(' ').toLowerCase().includes(q))add({entity:k,id:r.id,label:r.name||r.number,context:context.filter(Boolean).join(' · '),phone:r.phone||'',short_phone:r.short_phone||'',extra:''});
 }
 return [...results.values()].slice(0,40);
}
function personActivityBadges(person){return (person.activity_labels||[]).map(label=>badge(label,'amber')).join(' ');}
function activityRows(personId){return items('activities').filter(a=>a.person===personId).sort((a,b)=>b.start.localeCompare(a.start));}
function activityCard(a){
 return `<div class="activity-record"><div>${badge(a.kind)} ${badge(a.current_status,a.current_status==='到期未确认'?'amber':'')} ${badge(a.off_duty,a.off_duty==='脱岗'?'amber':'gray')} <strong>${esc(a.destination)}</strong></div><p class="small">${a.start} 至 ${a.end}（预计）${a.returned?' · 实际返回 '+a.returned:''}</p><div class="row-actions"><button class="quiet small" data-detail="activities" data-id="${a.id}">详情与历史</button><button class="quiet small" data-edit="activities" data-id="${a.id}">延期／调整</button>${!a.returned&&a.status==='有效'?`<button class="quiet small" data-return="${a.id}">登记返回／提前结束</button>`:''}</div></div>`;
}
function activityMatches(a,q){
 const p=find('people',a.person),active=['进行中','到期未确认'].includes(a.current_status);
 const text=[a.kind,a.destination,a.notes,p?.name,p?.employee_no,name('departments',p?.current_department)].join(' ').toLowerCase();
 const d=new Date(state.date+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+30);const soon=d.toISOString().slice(0,10);
 return (!q||text.includes(q))&&(!filter||(p?.current_department||UNASSIGNED)===filter)&&(!activityKind||a.kind===activityKind)&&(!activityState||a.current_status===activityState)&&(!activityMode||(p?.status==='在职'&&a.off_duty==='脱岗'&&(activityMode==='off_duty'?active:activityMode==='overdue'?a.current_status==='到期未确认':active&&p.return_expected>=state.date&&p.return_expected<=soon)));
}
function installActivityFilters(){
 $('#filter').insertAdjacentHTML('beforeend',`<option value="${UNASSIGNED}">未定科／待安排</option>`);$('#filter').value=filter;
 const selects=[['activity-kind','类型',['请假','进修','培训','外派','其他'],activityKind],['activity-state','状态',['待开始','进行中','到期未确认','已返回','已取消'],activityState]];
 $('#filter').insertAdjacentHTML('afterend',selects.map(([id,label,options,value])=>`<select id="${id}" aria-label="安排${label}筛选"><option value="">全部${label}</option>${options.map(v=>`<option ${v===value?'selected':''}>${v}</option>`).join('')}</select>`).join('')+`<select id="activity-mode" aria-label="安排范围"><option value="">全部安排</option><option value="off_duty">当前脱岗</option><option value="returning">未来30天预计返回</option><option value="overdue">到期未确认</option></select>`);
 $('#activity-mode').value=activityMode;
 $('#activity-kind').onchange=e=>{activityKind=e.target.value;drawTable();};$('#activity-state').onchange=e=>{activityState=e.target.value;drawTable();};$('#activity-mode').onchange=e=>{activityMode=e.target.value;drawTable();};
 $('#content .panel').insertAdjacentHTML('beforebegin',`<div class="notice">查看日期：${state.date}。在职人数包含外出人员；脱岗人数按人去重。不脱岗培训仅展示安排，不计入脱岗人数。</div>`);
}
function renderData(){
 const tabs=`<div class="tabs data-tabs">${[['departments','科室维护'],['people','人员维护'],['activities','请假／进修／培训'],['exchange','导入导出'],['backups','备份恢复']].map(([key,label])=>`<button data-go="data/${key}" class="${dataTab===key?'active':''}">${label}</button>`).join('')}</div>`;
 if(['departments','people','activities'].includes(dataTab))renderList();
 else{
  renderDataTools();
  const panels=[...$('#content .settings-grid').children];
  (dataTab==='backups'?[panels[0],panels[1]]:[panels[2]]).forEach(panel=>panel.remove());
  if(dataTab==='exchange')panels[1].querySelector('.panel-body').insertAdjacentHTML('beforeend',`<h4>导出当前查看日期的资料</h4><div class="calendar-row">${Object.keys(schemas).filter(k=>k!=='settings').map(k=>`<a href="/api/export?entity=${k}&date=${state.date}">${esc(schemas[k].label)} Excel</a>`).join('')}</div>`);
 }
 $('#content').insertAdjacentHTML('afterbegin',tabs);
 if(dataTab==='departments')$('#content .data-tabs').insertAdjacentHTML('afterend','<div class="notice">先建立科室名称，再录入或导入人员。主任、位置等资料可在“更多资料”中维护；科室综合情况请从左侧“科室管理”查看。</div>');
}
function listRows(k){let rows=k==='contacts'?resolvedContacts():items(k);const q=query.toLowerCase();return rows.filter(r=>{let vals=k==='contacts'?contactSearchText(r):Object.values(r).join(' ');for(const f of schemas[k].fields)if(f.kind==='ref')vals+=' '+name(f.options,r[f.key]);if(k==='people')vals+=' '+name('departments',r.current_department);if(k==='activities')return activityMatches(r,q);return (!bedContext||page!=='beds'||(r.department===bedContext.department&&r.ward===bedContext.ward))&&(!statusFilter||r.status===statusFilter)&&(!gradeFilter||r.grade===gradeFilter)&&(!q||vals.toLowerCase().includes(q))&&(!filter||(k==='departments'?r.category===filter:k==='wards'?r.building===filter:k==='contacts'?(r.department||r.group||'其他')===filter:k==='beds'?r.ward===filter:(r.current_department||r.department||UNASSIGNED)===filter));});}
function renderList(){
 const k=entity();$('#actions').innerHTML=`<button data-action="export">↓ 导出 Excel</button><button data-import="${k}">↑ 导入</button>${buttonNew(k)}`;
 if(k==='people')$('#actions').insertAdjacentHTML('beforeend','<button data-go="data/departments">维护科室 →</button>');
 if(k==='departments'&&page==='departments')$('#actions').innerHTML='<button data-go="data/departments">维护科室</button>';
 let options=[];if(k==='departments')options=[['临床','临床'],['医技','医技']];else if(k==='wards')options=[...new Set(items('wards').map(w=>w.building))].map(x=>[x,x]);else if(k==='beds')options=items('wards').map(w=>[w.id,w.name]);else if(k==='contacts')options=[...items('departments').map(d=>[d.id,d.name]),...[...new Set(items('contacts').filter(c=>!c.department).map(c=>c.group||'其他'))].map(x=>[x,x])];else options=items('departments').map(d=>[d.id,d.name]);
 $('#content').innerHTML=(page==='beds'?`<div class="tabs"><button data-tab="beds" class="${bedTab==='beds'?'active':''}">床位明细</button><button data-tab="wards" class="${bedTab==='wards'?'active':''}">病区管理</button><button data-tab="allocations" class="${bedTab==='allocations'?'active':''}">初始数量台账</button><button data-action="bed-summary">分配汇总</button>${bedTab==='beds'?'<button data-action="generate-beds">批量建立床位</button>':''}</div>`:'')+`<section class="panel"><div class="toolbar"><input id="search" class="search" placeholder="搜索${schemas[k].label}、名称或号码…" value="${esc(query)}" aria-label="搜索"><select id="filter" aria-label="分类筛选"><option value="">全部${k==='beds'?'病区':k==='departments'?'类别':'分组'}</option>${options.map(([v,t])=>`<option value="${esc(v)}" ${v===filter?'selected':''}>${esc(t)}</option>`).join('')}</select>${['people','beds'].includes(k)?'<button data-action="bulk">批量调科</button>':''}${k==='rotations'?'<button data-action="copy-rotations">复制轮转计划</button><button data-action="rotation-month">科室接收安排</button>':''}${['people','contacts','departments','wards','rotations'].includes(k)?`<select id="status-filter" aria-label="状态筛选"><option value="">全部状态</option>${(schemas[k].fields.find(f=>f.key==='status')?.options||[]).map(v=>`<option ${statusFilter===v?'selected':''}>${v}</option>`).join('')}</select>`:''}${k==='people'?`<select id="grade-filter" aria-label="职称筛选"><option value="">全部职称</option>${['正高','副高','中级','初级','未定级'].map(v=>`<option ${gradeFilter===v?'selected':''}>${v}</option>`).join('')}</select>`:''}<span class="count" id="row-count"></span></div><div id="list-table"></div></section>`;
 if(page==='beds'&&bedContext)$('#list-table').insertAdjacentHTML('beforebegin',`<div class="notice">${esc(name('departments',bedContext.department))} · ${esc(name('wards',bedContext.ward))} <button class="quiet small" data-action="clear-bed-context">查看全部</button></div>`);drawTable();if($('#status-filter'))$('#status-filter').onchange=e=>{statusFilter=e.target.value;drawTable();};if($('#grade-filter'))$('#grade-filter').onchange=e=>{gradeFilter=e.target.value;drawTable();};$('#search').addEventListener('input',e=>{query=e.target.value;drawTable();});$('#filter').addEventListener('change',e=>{filter=e.target.value;selected.clear();drawTable();});
 if(k==='people')$('#filter').insertAdjacentHTML('beforeend',`<option value="${UNASSIGNED}" ${filter===UNASSIGNED?'selected':''}>未定科／待补充</option>`);
 if(k==='activities')installActivityFilters();
}
function drawTable(){const k=entity();visibleRows=listRows(k);if(sortKey)visibleRows.sort((a,b)=>String(a[sortKey]??'').localeCompare(String(b[sortKey]??''),'zh-CN',{numeric:true})*(sortAsc?1:-1));$('#row-count').textContent=`${visibleRows.length} 条记录`;
 const displayColumns=k==='departments'&&page==='data'?[['科室名称','name'],['类别','category'],['状态','status']]:columns[k];
 if(!visibleRows.length){$('#list-table').innerHTML=empty(query||filter?'没有匹配的记录':'还没有'+schemas[k].label+'资料','可以手动新增，或下载模板填写后导入。',buttonNew(k));return;}
 $('#list-table').innerHTML=`<div class="table-wrap"><table><thead><tr>${['beds','people'].includes(k)?'<th><input type="checkbox" id="select-all" aria-label="选择全部"></th>':''}${displayColumns.map(([h,key])=>`<th><button class="quiet small" data-sort="${key}">${h}${sortKey===key?(sortAsc?' ↑':' ↓'):''}</button></th>`).join('')}<th>操作</th></tr></thead><tbody>${visibleRows.map(r=>`<tr>${['beds','people'].includes(k)?`<td><input type="checkbox" class="selection" data-select="${r.id}" ${selected.has(r.id)?'checked':''} aria-label="选择 ${esc(r.name||r.number)}"></td>`:''}${displayColumns.map(([,key])=>`<td>${cell(k,r,key)}</td>`).join('')}<td><div class="row-actions"><button class="link" data-detail="${r._person?'people':k}" data-id="${r.id}">详情</button><button class="quiet small" data-edit="${r._person?'people':k}" data-id="${r.id}">编辑</button></div></td></tr>`).join('')}</tbody></table></div>`;
 if($('#select-all'))$('#select-all').addEventListener('change',e=>{visibleRows.forEach(r=>e.target.checked?selected.add(r.id):selected.delete(r.id));drawTable();});
}
function cell(k,r,key){if(k==='contacts'&&key==='phone')return esc(r.phone||'—')+(r.extra?`<span class="subtext phone-purpose">${esc(r.extra)}</span>`:'');if(['name','number'].includes(key))return `<button class="link" data-detail="${r._person?'people':k}" data-id="${r.id}">${esc(r[key])}</button>`;if(key==='status')return statusBadge(r)+(k==='people'?personActivityBadges(r)+(r.needs_completion?badge('资料待补充','amber'):''):'');if(key==='current_status')return badge(r[key],r[key]==='到期未确认'?'amber':'');if(key==='current_department')return ref('departments',r[key])+(r.rotation_label?' '+badge(r.rotation_label,'amber'):'');if(key==='department')return ref('departments',r[key])+(k==='contacts'&&!r[key]?esc(r.group||''): '');if(key==='director'||key==='person')return ref('people',r[key]);if(key==='ward')return ref('wards',r[key]);return esc(r[key]||'—');}
function fieldInput(f,value,view=state){let control='';if(f.kind==='select'||f.kind==='ref'){let opts=f.kind==='select'?f.options.map(x=>[x,x]):(view.data[f.options]||[]).map(x=>[x.id,(x.employee_no?x.employee_no+' · ':'')+(x.name||x.number)+(x.status==='停用'?'（停用）':'')]);control=`<select name="${f.key}" ${f.required?'required':''}><option value="">请选择</option>${opts.map(([v,t])=>`<option value="${esc(v)}" ${String(value)===v?'selected':''}>${esc(t)}</option>`).join('')}</select>`;}else if(f.kind==='textarea')control=`<textarea name="${f.key}">${esc(value)}</textarea>`;else control=`<input name="${f.key}" type="${f.kind==='date'?'date':f.kind==='number'?'number':'text'}" value="${esc(value)}" ${f.required?'required':''} ${f.kind==='number'?'min="0" step="1"':''}>`;
 return `<label class="field ${f.kind==='textarea'?'full':''}"><span>${f.label}${f.required?' *':''}</span>${control}</label>`;}
function editorFields(k,initial,view=state){
 const fields=schemas[k].fields,draw=f=>fieldInput(f,initial[f.key]??'',view);
 if(k==='people'){
  const basic=['employee_no','name','category','department','position','status'];
  return '<h3 class="field full">基本资料</h3>'+fields.filter(f=>basic.includes(f.key)).map(draw).join('')+'<h3 class="field full">专业、联系与轮转资料</h3>'+fields.filter(f=>!basic.includes(f.key)).map(draw).join('');
 }
 if(k==='departments')return fields.filter(f=>['name','category','status'].includes(f.key)).map(draw).join('')+'<details class="field full advanced-department"><summary>更多资料：主任、位置、别名和备注</summary><div class="form-grid">'+fields.filter(f=>!['name','category','status'].includes(f.key)).map(draw).join('')+'</div></details>';
 return fields.map(draw).join('');
}
let editorContext=null,editorSequence=0;
function editorDiff(baseline,data,fields){return fields.filter(f=>String(baseline[f.key]??'').trim()!==String(data[f.key]??'').trim()).map(f=>({key:f.key,label:f.label,before:baseline[f.key]??'',after:data[f.key]??''}));}
function editorData(){return Object.fromEntries(schemas[editEntity].fields.map(f=>[f.key,$('#editor [name="'+f.key+'"]').value]));}
async function loadEditorBaseline(entity,id,effective){const view=await api('/api/state?date='+encodeURIComponent(effective));return {view,row:id?(view.data[entity]||[]).find(r=>r.id===id):null};}
function clearEditorPreview(){if(!editorContext)return;editorContext.fingerprint='';const preview=$('#edit-preview');if(preview){preview.hidden=true;preview.innerHTML='';}$('#editor button[type=submit]').textContent='核对并保存';}
function renderEditorFields(initial,reason=''){
 const c=editorContext,k=c.entity,rows=key=>c.view.data[key]||[];
 $('#form-fields').innerHTML=editorFields(k,initial,c.view)+`<label class="field"><span>本次生效／基准日期 *</span><input type="date" name="_effective" value="${esc(c.effective)}" required><small>正在查看 ${esc(state.date)}；本次修改于所选日期生效。</small></label><label class="field"><span>修改原因</span><input name="_reason" value="${esc(reason)}" placeholder="如首次建档、调科、资料纠错"></label><div class="field full small">未来已有安排不会自动重写；历史记录保留。${k==='people'?'未定科请选择“未定科”，无职务填写“无”。轮转换科请调整轮转计划。':''}${k==='activities'?'预计结束日包含当天；返回日期是已回岗的第一天。':''}</div>`;
 if(k==='people'){$('#editor [name=department]').insertAdjacentHTML('beforeend',`<option value="${UNASSIGNED}" ${initial.department===UNASSIGNED?'selected':''}>未定科</option>`);}
 if(k==='departments'){
  if(c.id&&(page!=='data'||c.advanced))$('#editor .advanced-department').open=true;
  const locations=[...new Set([...rows('wards').map(w=>w.building+' / '+w.floor),...rows('departments').flatMap(d=>(d.locations||'').split('\n').filter(Boolean))])];
  $('#editor [name=locations]').insertAdjacentHTML('afterend',`<div class="calendar-row">${locations.map(l=>`<label><input type="checkbox" data-location="${esc(l)}" ${(initial.locations||'').split('\n').includes(l)?'checked':''}> ${esc(l)}</label>`).join('')}</div>`);
 }
 $('#editor [name=_effective]').onchange=e=>reloadEditorDate(e.target.value);
 if(k==='activities')$('#editor [name=returned]').onchange=e=>{if(e.target.value)reloadEditorDate(e.target.value,true);};
 clearEditorPreview();
}
async function reloadEditorDate(effective,keepChoice){
 const c=editorContext;if(!c)return;
 const before=editorData(),patch=Object.fromEntries(editorDiff(c.baseline,before,schemas[c.entity].fields).map(d=>[d.key,d.after]));
 const keep=c.correction||!Object.keys(patch).length|| (keepChoice??confirm('生效日期已改变。保留刚才修改的字段吗？取消将读取该日期的原资料。'));
 const reason=$('#editor [name=_reason]').value,sequence=++editorSequence;c.loading=true;c.effective=effective;clearEditorPreview();
 $('#editor [name=_effective]').value=effective;
 $('#editor button[type=submit]').disabled=true;
 for(const field of $$('#form-fields input:not([name=_effective]),#form-fields select,#form-fields textarea'))field.disabled=true;
 try{
  if(!effective)throw Error('请选择本次生效日期');
  const {view,row}=await loadEditorBaseline(c.entity,c.id,effective);if(sequence!==editorSequence||editorContext!==c)return;
  if(c.id&&!row&&!c.correction)throw Error('该日期尚无此记录，请选择已建档日期；补入早期版本请使用历史纠错入口。');
  c.view=view;c.row=row;c.baseline=row||{};c.revision=view.revision;c.loading=false;
  const initial={...c.defaults,...c.baseline,...(c.correction?c.correction.payload:{}),...(keep?patch:{})};
  renderEditorFields(initial,reason);$('#form-error').textContent='';$('#editor button[type=submit]').disabled=false;
 }catch(error){if(sequence===editorSequence&&editorContext===c){c.loading=true;$('#form-error').textContent=error.message;}}
}
async function openEditor(k,id=null,preset={},options={}){
 const sequence=++editorSequence,effective=preset._effective||today();
 const loaded=await loadEditorBaseline(k,id,effective);if(sequence!==editorSequence)return;
 if(id&&!loaded.row&&!options.correction)throw Error('该日期尚无此记录，请核对生效日期。');
 editEntity=k;editId=id;editorDirty=false;
 const defaults={count_mode:'床位明细',status:k==='people'?'在职':['rotations','activities'].includes(k)?'有效':'启用',kind:k==='activities'?'请假':'个人',off_duty:'脱岗',category:k==='people'?'医生':'临床'};
 editorContext={entity:k,id,effective,view:loaded.view,row:loaded.row,baseline:loaded.row||{},revision:loaded.view.revision,correction:options.correction||null,advanced:preset._advanced,defaults,loading:false,fingerprint:''};
 $('#edit-title').textContent=options.correction?'依据历史版本纠错':(id?'维护':'新增')+schemas[k].label;$('#form-error').textContent='';
 if(!$('#edit-preview'))$('#form-error').insertAdjacentHTML('beforebegin','<section id="edit-preview" class="edit-preview" hidden></section>');
 renderEditorFields({...defaults,...editorContext.baseline,...(options.correction?.payload||{}),...preset},options.correction?'依据历史版本纠错':'');
 $('#editor button[type=submit]').disabled=false;$('#editor').showModal();
 if(options.correction)editorDirty=true;
}
$('#edit-form').addEventListener('input',()=>{editorDirty=true;clearEditorPreview();});
$('#edit-form').addEventListener('submit',async e=>{
 e.preventDefault();const c=editorContext;if(!c||c.loading)return;
 const data=editorData(),effective=c.effective,reason=$('#editor [name=_reason]').value||'手动维护',btn=e.submitter;
 btn.disabled=true;
 try{
  if(c.entity==='people'&&c.id){const p=c.row||{};if(p.rotation_label&&data.department!==p.department&&!data.completed_date)throw Error('正在轮转的人员请通过轮转计划换科，正式定科请填写实际完成日期');if(data.completed_date&&data.completed_date!==c.baseline.completed_date&&data.completed_date!==effective)throw Error('正式定科的生效日期应与实际完成日期一致');}
  const payload={changes:[{entity:c.entity,id:c.id,data,effective}],revision:c.revision,reason};
  const fingerprint=JSON.stringify(payload);
  if(c.fingerprint!==fingerprint){
   await api('/api/save',{...payload,preview:true});
   if(editorContext!==c)return;
   const label=(key,value)=>{const f=schemas[c.entity].fields.find(f=>f.key===key);if(f.kind!=='ref')return esc(value||'—');if(value===UNASSIGNED)return '未定科';const r=(c.view.data[f.options]||[]).find(r=>r.id===value);return esc(r?.name||r?.employee_no||value||'—');};
   const diff=editorDiff(c.baseline,data,schemas[c.entity].fields);
   $('#edit-preview').innerHTML=`<h3>核对本次修改</h3><p>生效日期：${esc(effective)}${c.correction?' · 历史来源：'+esc(c.correction.effective):''}</p>${c.id&&!c.row?'<p>此纠错将补入该日期尚不存在的早期版本。</p>':''}<div class="table-wrap"><table><thead><tr><th>字段</th><th>原资料</th><th>本次资料</th></tr></thead><tbody>${diff.map(d=>`<tr><td>${esc(d.label)}</td><td>${label(d.key,d.before)}</td><td>${label(d.key,d.after)}</td></tr>`).join('')||'<tr><td colspan="3">资料没有变化</td></tr>'}</tbody></table></div><p class="small">确认后保存；未来已有版本不会自动重写。</p>`;
   $('#edit-preview').hidden=false;c.fingerprint=fingerprint;btn.textContent='确认保存';$('#form-error').textContent='';return;
  }
  await api('/api/save',payload);editorDirty=false;$('#editor').close();++editorSequence;await refresh();toast('资料已保存，生效日期 '+effective);
 }catch(error){if(editorContext===c){clearEditorPreview();$('#form-error').textContent=error.message;}}finally{if(editorContext===c)btn.disabled=c.loading;}
});
let departmentScope='all',bedContext=null,pendingBedContext=null,detailSequence=0;
const departmentMembers=(departmentId,scope='all',view=state)=>(view.data.people||[]).filter(p=>p.status==='在职'&&p.current_department===departmentId&&(scope==='all'||(scope==='off_duty'?p.off_duty:!p.off_duty)));
const gradeCounts=rows=>Object.fromEntries(['正高','副高','中级','初级','未定级','待补充'].map(g=>[g,rows.filter(p=>(p.grade||'待补充')===g).length]));
function departmentBedGroups(departmentId,view=state){return view.bed_summary.filter(g=>g.department===departmentId).map(g=>({...g,ward:(view.data.wards||[]).find(w=>w.id===g.ward),beds:(view.data.beds||[]).filter(b=>b.ward===g.ward&&b.department===departmentId)}));}
function departmentMemberHTML(id){const rows=departmentMembers(id,departmentScope),counts=gradeCounts(rows);return `<div id="department-grades" class="grade-summary">${Object.entries(counts).map(([g,n])=>`<span data-grade="${g}">${g} <strong>${n}</strong></span>`).join('')}</div><div id="department-members">${rows.map(p=>`<div class="activity member-record"><div>${ref('people',p.id)} <span class="small">${esc(p.title||p.grade||'职称待补充')} · ${esc(p.position)}</span> ${p.rotation_label?badge(p.rotation_label,'amber'):''} ${personActivityBadges(p)}</div><button class="quiet small" data-edit="people" data-id="${p.id}">维护人员</button></div>`).join('')||'<p class="small">该范围暂无人员</p>'}</div>`;}
function departmentOverview(r){
 const contacts=resolvedContacts().filter(c=>c.department===r.id&&c.status==='启用'),director=find('people',r.director),groups=departmentBedGroups(r.id);
 const other=items('people').filter(p=>p.status==='在职'&&p.department===r.id&&p.current_department!==r.id);
 return `<div class="department-header"><p>查看日期：${state.date} · ${esc(r.category)}</p><p>主任：${ref('people',r.director)} ${esc(director?.phone||'')} ${esc(director?.short_phone||'')}</p><div class="actions"><button data-department-jump="beds">开放床位 ${r.bed_count} 张 · 查看病区床号</button><button data-edit="departments" data-id="${r.id}">维护科室及主任</button></div></div><section class="department-section"><div class="section-title"><strong>人员概况</strong><button class="quiet" data-new="people" data-department="${r.id}">＋ 新增人员</button></div><div class="panel-body"><div class="member-summary">${[['all','当前科室人数',r.people_count],['off_duty','其中脱岗',r.off_duty_count],['on_duty','目前在岗',r.on_duty_count]].map(([scope,label,n])=>`<button data-member-scope="${scope}" class="${departmentScope===scope?'active':''}"><span>${label}</span><strong>${n} <small>人</small></strong></button>`).join('')}</div><p class="small">在岗指当前科室人员中未登记脱岗的人；不代表当天考勤。当前轮转 ${r.rotation_count} 人 · 到期待处理 ${r.pending_rotation_count} 人。</p><div id="department-personnel">${departmentMemberHTML(r.id)}</div></div></section><section id="department-beds" class="department-section"><div class="section-title"><strong>开放床位 · ${r.bed_count} 张</strong><span class="small">按病区统计依据汇总</span></div><div class="panel-body">${groups.map(g=>`<section class="bed-ward" data-bed-ward="${g.ward.id}"><div class="bed-ward-heading"><div>${ref('wards',g.ward.id)} <strong>${g.count} 张</strong><small>${esc(g.ward.building)} / ${esc(g.ward.floor)} · ${esc(g.mode)} · 已录床号 ${g.detail} 张</small></div><button class="quiet small" data-bed-maintain="${g.mode==='数量台账'?'allocations':'beds'}" data-ward="${g.ward.id}" data-department="${r.id}">调整分配</button></div>${g.mode==='数量台账'&&g.count!==g.detail?`<p class="notice small">${g.count>g.detail?'床号待补齐 '+(g.count-g.detail)+' 张':'明细多于数量台账 '+(g.detail-g.count)+' 张，请核对'}；开放床位仍按数量台账统计。</p>`:''}<div class="calendar-row">${g.beds.map(b=>`<span class="bed-number">${ref('beds',b.id)}<small>${esc(b.room)}</small></span>`).join('')||'<p class="small">尚未录入具体床号</p>'}</div></section>`).join('')||'<p class="small">暂无床位分配 · 0 张</p>'}</div></section><section class="department-section"><div class="section-title"><strong>科室联系方式</strong></div><div class="panel-body">${contacts.map(c=>`<div class="contact-line"><strong>${esc(c.name)}</strong> <span>${esc(c.phone)} ${c.short_phone?'短号 '+esc(c.short_phone):''}</span><small>${esc(c.extra||'')}</small></div>`).join('')||'<p class="small">暂无联系方式，可在人员档案或院内通讯录维护。</p>'}</div></section>${other.length?`<details class="detail-section"><summary>正式归属本科、当前在其他科室工作的人员 · ${other.length} 人</summary><div class="panel-body">${other.map(p=>`<div>${ref('people',p.id)} 当前在 ${ref('departments',p.current_department)}</div>`).join('')}</div></details>`:''}`;
}
async function detail(k,id){
 const r=find(k,id);if(!r)return;const sequence=++detailSequence;
 if($('#detail').dataset.entity!==k||$('#detail').dataset.id!==id)departmentScope='all';
 $('#detail').dataset.entity=k;$('#detail').dataset.id=id;$('#detail-title').textContent=r.name||r.number||(k==='activities'?name('people',r.person)+' · '+r.kind:'轮转阶段');
 const fields=`<dl class="details">${schemas[k].fields.map(f=>`<div><dt>${f.label}</dt><dd>${f.kind==='ref'?ref(f.options,r[f.key]):esc(r[f.key]||'—')}</dd></div>`).join('')}</dl>`;
 let html=k==='departments'?departmentOverview(r):fields+`<div class="dialog-foot"><button data-edit="${k}" data-id="${id}">${k==='activities'?'延期／调整':'编辑资料'}</button>${k==='people'?`<button data-new="activities" data-person="${id}">登记请假／进修／培训</button><button data-new="rotations" data-person="${id}">安排轮转</button><button data-settle="${id}">正式定科</button>`:''}${k==='activities'&&!r.returned&&r.status==='有效'?`<button data-return="${id}">登记返回／提前结束</button>`:''}</div>`;
 if(k==='departments')html+=`<details class="detail-section"><summary>科室基本资料</summary>${fields}</details>`;
 if(k==='people')html+=rotationWarnings(r)+`<div class="section-title">轮转计划</div><div class="panel-body">${items('rotations').filter(x=>x.person===id).sort((a,b)=>a.start.localeCompare(b.start)).map(x=>`<div class="stage">${ref('departments',x.department)} ${badge(x.status)}<small>${x.start} 至 ${x.end}</small><button class="quiet" data-edit="rotations" data-id="${x.id}">调整阶段</button></div>`).join('')||'<p>暂无轮转安排</p>'}</div>`;
 if(k==='people')html+=`<div class="section-title">请假、进修、培训 · 当前安排与完整记录</div><div class="panel-body">${personActivityBadges(r)}${activityRows(id).map(activityCard).join('')||'<p>尚无记录</p>'}</div>`;
 html+=k==='departments'?'<details class="detail-section"><summary>生效历史与修改记录</summary><div id="record-history">读取中…</div></details>':'<div class="section-title">生效历史与修改记录</div><div id="record-history">读取中…</div>';$('#detail-content').innerHTML=html;if(!$('#detail').open)$('#detail').showModal();
 try{const history=await api(`/api/history?entity=${k}&id=${id}`);if(sequence!==detailSequence)return;$('#record-history').innerHTML=history.map(h=>`<details class="history-item"><summary>${h.effective} 生效 · ${esc(h.reason)} <span class="subtext">保存于 ${esc(h.created)}</span></summary>${schemas[k].fields.map(f=>`<p>${f.label}：${f.kind==='ref'?esc(name(f.options,h.payload[f.key])):esc(h.payload[f.key]||'—')}</p>`).join('')}<button class="quiet" data-revert="${k}" data-id="${id}" data-seq="${h.seq}">以此版本填写纠错</button> <button class="quiet danger" data-undo="${h.batch}">撤销此批次</button></details>`).join('');}catch(e){toast(e.message);}
}
function rotationWarnings(p){const stages=items('rotations').filter(r=>r.person===p.id&&r.status==='有效').sort((a,b)=>a.start.localeCompare(b.start));const warnings=[];const dayAfter=d=>{const a=new Date(d+'T12:00:00Z');a.setUTCDate(a.getUTCDate()+1);return a.toISOString().slice(0,10);};for(let i=1;i<stages.length;i++)if(dayAfter(stages[i-1].end)<stages[i].start)warnings.push(`${stages[i-1].end} 至 ${stages[i].start} 之间有未安排时间`);if(stages.length&&p.rotation_start&&stages[0].start!==p.rotation_start)warnings.push('首段轮转日期与指定起算日期不同');if(stages.length&&p.rotation_end&&stages[stages.length-1].end!==p.rotation_end&&!p.completed_date)warnings.push('最后一段结束日期与总计划结束日期不同，请核对是否为有意调整');return warnings.length?`<div class="panel-body"><div class="notice">${warnings.map(esc).join('<br>')}</div></div>`:'';}
function utility(title,html){$('#utility-title').textContent=title;$('#utility-content').innerHTML=`<div class="utility-body">${html}</div>`;if(!$('#utility').open)$('#utility').showModal();}
function selectHTML(k,id,required=true){return `<select id="${id}" ${required?'required':''}><option value="">请选择${schemas[k].label}</option>${items(k).map(r=>`<option value="${r.id}">${esc(r.name||r.number)}</option>`).join('')}</select>`;}
async function bulk(){const k=entity();const ids=[...selected].filter(id=>visibleRows.some(r=>r.id===id));if(!ids.length)return toast('请先勾选需要调整的记录');utility('批量调科',`<p>已选择 ${ids.length} 条${schemas[k].label}记录。保存前请确认目标科室和生效日期。</p><label>目标科室 ${selectHTML('departments','bulk-dept')}</label><label>生效日期 <input type="date" id="bulk-date" value="${today()}"></label><label>调整原因 <input id="bulk-reason"></label><div id="bulk-preview"></div><button class="primary" id="bulk-save">预检查并保存</button>`);
 $('#bulk-save').onclick=async()=>{try{const dept=$('#bulk-dept').value;if(!dept)throw Error('请选择目标科室');const effective=$('#bulk-date').value,view=await api('/api/state?date='+encodeURIComponent(effective));const changes=ids.map(id=>{const r=(view.data[k]||[]).find(r=>r.id===id);if(!r)throw Error('部分记录在该日期尚不存在，请核对生效日期');if(k==='people'&&r.rotation_label)throw Error('轮转人员请在轮转模块调整');return {entity:k,id,effective:$('#bulk-date').value,data:{...r,department:dept}};});await api('/api/save',{changes,revision:view.revision,preview:true});if(!confirm(`将 ${ids.length} 条记录调至 ${name('departments',dept)}，生效日期 ${$('#bulk-date').value}。确认保存？`))return;await api('/api/save',{changes,revision:view.revision,reason:$('#bulk-reason').value||'批量调科'});$('#utility').close();selected.clear();await refresh();toast('批量调整完成');}catch(e){toast(e.message);}};
}
function importDialog(k){utility('导入'+schemas[k].label,`<p>使用标准模板，第一行为表头。工号、床号及电话号码按文本填写。空白值不覆盖已有信息。</p><a href="/api/export?entity=${k}&template=1&date=${state.date}">↓ 下载 Excel 模板</a><label>数据基准／生效日期 <input type="date" id="import-date" value="${state.date}"></label><label>工作表名称（留空取第一张） <input id="import-sheet"></label><label>选择 .xlsx 文件 <input id="import-file" type="file" accept=".xlsx"></label><button class="primary" id="import-preview">预检查</button><div id="import-result"></div>`);
 $('#import-preview').onclick=async()=>{try{const file=$('#import-file').files[0];if(!file)throw Error('请选择文件');const raw=await fileBase64(file);const p=await api('/api/import/preview',{entity:k,file:raw,date:$('#import-date').value,sheet:$('#import-sheet').value||null});$('#import-result').innerHTML=`<div class="notice">识别 ${p.items.length} 条；待保存 ${p.changes.length} 条；错误 ${p.errors.length} 条。</div>${p.errors.map(e=>`<p class="danger">第 ${esc(e.row)} 行：${esc(e.message)}</p>`).join('')}<div class="checklist">${p.items.map(r=>`<div>${r.row} · ${esc(r.name)} ${badge(r.status)}</div>`).join('')}</div>${!p.errors.length&&p.changes.length?'<button class="primary" id="import-commit">确认导入</button>':''}`;if($('#import-commit'))$('#import-commit').onclick=async()=>{try{await api('/api/save',{changes:p.changes,revision:p.revision,reason:'Excel 导入：'+file.name});$('#utility').close();await refresh();toast('导入完成');}catch(e){toast(e.message);}};}catch(e){toast(e.message);}};
}
async function fileBase64(file){if(file.size>10*1024*1024)throw Error('文件不能超过 10 MB');return new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result.split(',')[1]);r.onerror=()=>reject(Error('文件读取失败'));r.readAsDataURL(file);});}
function renderDataTools(){const setting=items('settings')[0];$('#content').innerHTML=`<div class="settings-grid"><section class="panel"><div class="panel-head"><h3>全院核定床位</h3></div><div class="panel-body"><h1>${state.stats.approved} <small>张</small></h1><p>核定床位作为规模参考，开放床位按明细独立统计。</p><button ${setting?`data-edit="settings" data-id="${setting.id}"`:'data-new="settings"'}>维护核定床位</button></div></section><section class="panel"><div class="panel-head"><h3>Excel 数据交换</h3></div><div class="panel-body"><p>首次建档可先维护科室与病区，再导入人员和床位；之后以手动维护为主。</p><div class="calendar-row">${['departments','people','wards','allocations','beds','rotations','contacts','activities'].map(k=>`<button data-import="${k}">${schemas[k].label}导入</button>`).join('')}</div></div></section><section class="panel"><div class="panel-head"><h3>备份与恢复</h3></div><div class="panel-body"><p>每天首次使用自动备份，保留最近 30 份每日备份。手动备份不会自动清理。</p><div class="actions"><button class="primary" data-action="backup">立即备份并下载</button><button data-action="restore">从备份恢复</button></div><div id="backup-list"></div></div></section><section class="panel"><div class="panel-head"><h3>本地工作空间</h3></div><div class="panel-body"><p>资料保存在当前运行方式对应的资料目录。迁移时使用完整业务备份，登录密码独立保存。Excel 导出不包含全部历史，不能代替备份。</p><div class="actions"><a href="/api/report?kind=departments&date=${state.date}">导出科室人员汇总</a><a href="/api/report?kind=beds&date=${state.date}">导出床位分配汇总</a></div><p>首次建档日期：${state.earliest||'尚未建档'}<br>当前数据版本：${state.revision}<br>日常运行不需要网络连接。</p></div></section></div>`;api('/api/backups').then(rows=>{if($('#backup-list'))$('#backup-list').innerHTML=rows.slice(0,8).map(r=>`<div class="activity"><a href="/api/backup/download?name=${encodeURIComponent(r.name)}">${esc(r.name)}</a><small>${Math.round(r.size/1024)} KB</small></div>`).join('');}).catch(e=>toast(e.message));}
function generateBeds(){utility('批量建立床位',`<p>按连续数字生成全院唯一床号，重复时整批拒绝。可分房间逐批创建。</p><label>床号前缀 <input id="bed-prefix" placeholder="例如 A-"></label><label>起始编号 <input id="bed-first" type="number" min="0" value="1"></label><label>数量（最多 500） <input id="bed-count" type="number" min="1" max="500" value="10"></label><label>数字位数 <input id="bed-width" type="number" min="1" max="8" value="3"></label><label>病区 ${selectHTML('wards','bed-ward')}</label><label>科室 ${selectHTML('departments','bed-dept')}</label><label>房间 <input id="bed-room"></label><label>生效日期 <input id="bed-date" type="date" value="${state.date}"></label><button class="primary" id="bed-generate">生成并保存</button>`);$('#bed-generate').onclick=async()=>{try{const n=Number($('#bed-count').value),first=Number($('#bed-first').value),width=Number($('#bed-width').value);if(!Number.isInteger(n)||n<1||n>500||!Number.isInteger(first)||first<0||width<1||width>8)throw Error('编号、数量或位数不正确');const changes=Array.from({length:n},(_,i)=>({entity:'beds',effective:$('#bed-date').value,data:{number:$('#bed-prefix').value+String(first+i).padStart(width,'0'),ward:$('#bed-ward').value,department:$('#bed-dept').value,room:$('#bed-room').value,notes:''}}));await api('/api/save',{changes,revision:state.revision,reason:'批量建立床位'});$('#utility').close();await refresh();toast('床位已建立');}catch(e){toast(e.message);}};}
function copyRotations(){utility('复制轮转计划',`<p>复制一名人员的有效阶段给其他人员。默认保留原日期，可整体平移若干天；保存前检查时间冲突。</p><label>计划来源 ${selectHTML('people','copy-source')}</label><label>日期平移天数 <input id="copy-days" type="number" value="0"></label><label>目标人员（复选）</label><div class="checklist">${items('people').filter(p=>p.status==='在职').map(p=>`<label><input type="checkbox" name="copy-target" value="${p.id}">${esc(p.employee_no+' '+p.name)}</label>`).join('')}</div><button id="copy-save" class="primary">复制并保存</button>`);$('#copy-save').onclick=async()=>{try{const source=$('#copy-source').value,days=Number($('#copy-days').value),targets=$$('[name="copy-target"]:checked').map(x=>x.value);if(!Number.isInteger(days)||!targets.length||targets.includes(source))throw Error('请选择不同的目标人员并填写整数天数');const stages=items('rotations').filter(r=>r.person===source&&r.status==='有效');if(!stages.length)throw Error('来源人员没有有效计划');const shift=d=>{const a=new Date(d+'T12:00:00Z');a.setUTCDate(a.getUTCDate()+days);return a.toISOString().slice(0,10);};const changes=targets.flatMap(id=>stages.map(r=>({entity:'rotations',effective:state.date,data:{...r,person:id,start:shift(r.start),end:shift(r.end)}})));await api('/api/save',{changes,revision:state.revision,reason:'复制轮转计划'});$('#utility').close();await refresh();toast('计划已复制；请检查各人员的轮转总期限');}catch(e){toast(e.message);}};}
function rotationMonth(){utility('按月查看科室接收安排',`<p>按当前查看日期已登记的计划展示，阶段日期含起止当天。</p><label>月份 <input type="month" id="rotation-month" value="${state.date.slice(0,7)}"></label><div id="month-list"></div>`);const draw=()=>{const month=$('#rotation-month').value;if(!month)return;const start=month+'-01';const [y,m]=month.split('-').map(Number);const end=month+'-'+new Date(y,m,0).getDate();$('#month-list').innerHTML=items('departments').map(d=>{const stages=items('rotations').filter(r=>r.department===d.id&&r.status==='有效'&&r.start<=end&&r.end>=start);return stages.length?`<div class="section-title">${esc(d.name)} · ${new Set(stages.map(r=>r.person)).size} 人</div>${stages.map(r=>`<div class="stage">${ref('people',r.person)}<small>${r.start} 至 ${r.end}</small></div>`).join('')}`:'';}).join('')||'<p>本月暂无安排</p>';};$('#rotation-month').onchange=draw;draw();}
function bedSummary(){utility('开放床位分配汇总',`<p>统计日期：${state.date} · 共 ${state.stats.beds} 张</p><a href="/api/report?kind=beds&date=${state.date}">↓ 导出汇总 Excel</a><div class="notice">尚未盘点床号时，可将病区统计依据设为“数量台账”。核对明细后，手动切换为“床位明细”；两种口径不会相加。</div><div class="table-wrap"><table><thead><tr><th>病区</th><th>科室</th><th>开放床位</th><th>已登记明细</th><th>差额</th><th>依据</th></tr></thead><tbody>${state.bed_summary.map(r=>`<tr><td>${esc(name('wards',r.ward))}</td><td>${esc(name('departments',r.department))}</td><td>${r.count}</td><td>${r.detail}</td><td>${r.mode==='数量台账'?r.count-r.detail:'—'}</td><td>${r.mode}</td></tr>`).join('')}</tbody></table></div>`);}
window.addEventListener('hashchange',()=>{bedContext=pendingBedContext;pendingBedContext=null;query='';filter='';statusFilter='';gradeFilter='';sortKey='';selected.clear();render();});
$('#asof').value=today();$('#asof').addEventListener('change',()=>refresh().catch(e=>toast(e.message)));$('#today').onclick=()=>{$('#asof').value=today();refresh().catch(e=>toast(e.message));};
for(const dialog of $$('dialog'))dialog.addEventListener('cancel',e=>{if(dialog.id==='editor'&&editorDirty&&!confirm('有未保存的内容，确定放弃？'))e.preventDefault();});
window.addEventListener('beforeunload',e=>{if(editorDirty){e.preventDefault();e.returnValue='';}});
document.addEventListener('change',e=>{if(e.target.dataset.select)e.target.checked?selected.add(e.target.dataset.select):selected.delete(e.target.dataset.select);if(e.target.dataset.location){const t=$('[name="locations"]');const lines=new Set(t.value.split('\n').map(x=>x.trim()).filter(Boolean));e.target.checked?lines.add(e.target.dataset.location):lines.delete(e.target.dataset.location);t.value=[...lines].join('\n');editorDirty=true;}});
document.addEventListener('click',async e=>{const b=e.target.closest('button,[data-go]');if(!b)return;try{
 if(b.dataset.departmentJump){$('#department-beds').scrollIntoView({block:'start'});}
 else if(b.dataset.memberScope){departmentScope=b.dataset.memberScope;$('#department-personnel').innerHTML=departmentMemberHTML($('#detail').dataset.id);for(const button of $$('[data-member-scope]'))button.classList.toggle('active',button.dataset.memberScope===departmentScope);}
 else if(b.dataset.bedMaintain){bedTab=b.dataset.bedMaintain;pendingBedContext={department:b.dataset.department,ward:b.dataset.ward};$('#detail').close();if(page==='beds'){bedContext=pendingBedContext;pendingBedContext=null;query='';filter='';selected.clear();render();}else go('beds');}
 else if(b.dataset.close){if(b.dataset.close==='editor'&&editorDirty&&!confirm('有未保存的内容，确定放弃？'))return;$('#'+b.dataset.close).close();if(b.dataset.close==='editor'){editorDirty=false;++editorSequence;}}
 else if(b.dataset.return){await openEditor('activities',b.dataset.return,{returned:today(),_effective:today()});$('#edit-title').textContent='登记返回／提前结束';$('[name="_reason"]').value='登记实际返回';}
 else if(b.dataset.new){const preset={};if(bedContext&&['beds','allocations'].includes(b.dataset.new))Object.assign(preset,bedContext);if(b.dataset.person)preset.person=b.dataset.person;if(b.dataset.department)preset.department=b.dataset.department;if(b.dataset.new==='settings')preset.name='全院核定床位';await openEditor(b.dataset.new,null,preset);}
 else if(b.dataset.edit){await openEditor(b.dataset.edit,b.dataset.id,{_advanced:!!b.closest('#detail')});}
 else if(b.dataset.detail){await detail(b.dataset.detail,b.dataset.id);}
 else if(b.dataset.settle){await openEditor('people',b.dataset.settle,{completed_date:today()});toast('请选择定科科室，并确认实际完成日期和生效日期');}
 else if(b.dataset.undo){if(!confirm('仅可撤销最后一次维护批次；同批所有记录将一起撤销。确认？'))return;await api('/api/undo',{batch:b.dataset.undo,revision:state.revision});$('#detail').close();await refresh();toast('批次已撤销，保留撤销审计记录');}
 else if(b.dataset.revert){const rows=await api(`/api/history?entity=${b.dataset.revert}&id=${b.dataset.id}`);const h=rows.find(x=>String(x.seq)===b.dataset.seq);if(!h)throw Error('未找到历史版本，请刷新后重试');await openEditor(b.dataset.revert,b.dataset.id,{_effective:h.effective},{correction:h});}
 else if(b.dataset.go){activityMode='';activityKind='';activityState='';go(b.dataset.go);}
 else if(b.dataset.import)importDialog(b.dataset.import);
 else if(b.dataset.sort){sortAsc=sortKey===b.dataset.sort?!sortAsc:true;sortKey=b.dataset.sort;drawTable();}
 else if(b.dataset.tab){bedTab=b.dataset.tab;bedContext=null;query='';filter='';statusFilter='';gradeFilter='';sortKey='';selected.clear();render();}
 else switch(b.dataset.action){case 'clear-bed-context':bedContext=null;query='';filter='';selected.clear();render();break;case 'refresh':await refresh();break;case 'export':{const k=entity();location.href=`/api/export?entity=${k}&date=${state.date}&ids=${visibleRows.map(r=>r.id).join(',')}`;break;}case 'bulk':await bulk();break;case 'generate-beds':generateBeds();break;case 'copy-rotations':copyRotations();break;case 'rotation-month':rotationMonth();break;case 'bed-summary':bedSummary();break;case 'backup':{const r=await api('/api/backup',{});location.href='/api/backup/download?name='+encodeURIComponent(r.name);toast('已建立完整备份');renderData();break;}case 'restore':utility('恢复完整备份','<p>恢复将替换当前资料；操作前会自动建立当前数据的备份。</p><input type="file" id="restore-file" accept=".sqlite3"><button id="restore-confirm" class="danger">选择备份并恢复</button>');$('#restore-confirm').onclick=async()=>{try{const f=$('#restore-file').files[0];if(!f)throw Error('请选择备份文件');if(!confirm('确认使用此备份替换当前资料？'))return;await api('/api/restore',{file:await fileBase64(f)});location.reload();}catch(e){toast(e.message);}};break;}
 }catch(err){toast(err.message);}});
$('#shutdown').onclick=async()=>{if(!confirm('确定退出本地服务？下次双击程序即可重新打开。'))return;try{await api('/api/shutdown',{});document.body.innerHTML='<main><h1>程序已退出</h1><p>数据已保存，可以关闭此网页。下次双击启动程序即可继续使用。</p></main>';}catch(e){toast(e.message);}};
$('#logout').onclick=async()=>{
 if(editorDirty&&!confirm('有未保存的内容，确定退出登录？'))return;
 try{await api('/api/auth/logout',{});editorDirty=false;location.replace('/');}catch(e){toast(e.message);}
};
$('#change-password').onclick=()=>{
 utility('修改管理员密码',`<form id="password-form"><label class="field"><span>当前密码</span><input id="old-password" type="password" autocomplete="current-password" required maxlength="256"></label><label class="field"><span>新密码（至少 10 个字符）</span><input id="new-password" type="password" autocomplete="new-password" required minlength="10" maxlength="256"></label><label class="field"><span>确认新密码</span><input id="repeat-password" type="password" autocomplete="new-password" required maxlength="256"></label><p id="password-error" class="form-error" role="alert"></p><p class="small">修改后，其他已登录窗口需要重新登录。</p><button type="submit" class="primary">保存新密码</button></form>`);
 $('#password-form').onsubmit=async event=>{
  event.preventDefault();const error=$('#password-error'),button=event.target.querySelector('button');error.textContent='';
  if($('#new-password').value!==$('#repeat-password').value){error.textContent='两次输入的新密码不一致';return;}
  button.disabled=true;
  try{await api('/api/auth/password',{old_password:$('#old-password').value,password:$('#new-password').value});event.target.reset();editorDirty=false;location.reload();}catch(e){error.textContent=e.message;}finally{button.disabled=false;}
 };
};
async function checkSession(){
 try{const response=await fetch('/api/auth/status');if(!response.ok)return;const status=await response.json();if(status.authenticated===false){editorDirty=false;location.replace('/');}}catch(e){/* A temporary network failure does not discard unsaved work. */}
}
// Status polling never extends the server's idle timeout.
setInterval(checkSession,30000);
window.addEventListener('pageshow',event=>{if(event.persisted)checkSession();});
document.addEventListener('visibilitychange',()=>{if(!document.hidden)checkSession();});
(async()=>{try{const b=await api('/api/bootstrap');schemas=b.schemas;token=b.token;await refresh();}catch(e){$('#content').innerHTML=empty('连接本地服务失败',e.message);}})();
