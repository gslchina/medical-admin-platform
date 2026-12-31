'use strict';
const isEmployed=person=>['在职','退休返聘'].includes(person?.status);
const gradeLevels=['正高','副高','中级','初级','未定级'];

function gradeBucket(value){
 return gradeLevels.includes(value)?value:'待补充';
}

function gradeCounts(rows){
 const counts=Object.fromEntries([...gradeLevels,'待补充'].map(grade=>[grade,0]));
 for(const person of rows)counts[gradeBucket(person.grade)]++;
 return counts;
}

// Home directory, inline department view and quick contacts share the dated API projection.
const departmentWorkspace=(()=>{
 let selectedDepartment='',tab='beds',scope='all',directoryQuery='',contactQuery='',globalQuery='',renderSequence=0;
 let relatedPosition=null,returnPosition=null;
 const enabledDepartments=()=>items('departments').filter(d=>d.status==='启用'&&isBusinessDepartment(d));
 const expandedOverview=new Set();
 let cockpitMode='staff',cockpitSelected='',cockpitSorted=true,cockpitCategory='';
 let searchCounts={},contactLimit=10,searchDate='',searchResultsOpen=false,searchReturn=null;
 const cockpitRoots=()=>enabledDepartments().filter(d=>!d.parent&&(!cockpitCategory||d.category===cockpitCategory));
 const cockpitGradeTotal=d=>gradeLevels.reduce((sum,g)=>sum+state.medical_metrics.departments.by_id[d.id].grades[g].count,0);
 let expandedDirectory=null;
 const department=()=>enabledDepartments().find(d=>d.id===selectedDepartment);
 const activeContacts=()=>resolvedContacts().filter(c=>c.status==='启用');
 const sortContacts=rows=>rows.sort((a,b)=>Number(Boolean(a.department))-Number(Boolean(b.department))||[a.group||viewName('departments',a.department),a.name].join(' ').localeCompare([b.group||viewName('departments',b.department),b.name].join(' '),'zh-CN'));
 function directoryItem(d,child=false){
   return `<button type="button" data-workspace-department="${esc(d.id)}" class="workspace-directory-item ${child?'is-child ':''}${d.id===selectedDepartment?'active':''}" aria-pressed="${d.id===selectedDepartment}"><span><strong>${esc(d.name)}</strong><small>${d.people_count} 人 · ${d.bed_count} 张床${d.child_department_count?' · <span class="workspace-directory-scope">含下级</span>':''}</small></span></button>`;
 }
 const directoryMatch=d=>[d.name,d.aliases,d.category].join(' ').toLowerCase().includes(directoryQuery.toLowerCase());
 function directoryHTML(){
  const all=enabledDepartments(),q=directoryQuery,matches=directoryMatch;
  return all.filter(d=>!d.parent).map(root=>{
   const children=all.filter(d=>d.parent===root.id),rootMatch=matches(root),shown=q&&!rootMatch?children.filter(matches):children;
   if(q&&!rootMatch&&!shown.length)return '';
   const open=q?shown.length>0:expandedDirectory===root.id;
   return `<div class="workspace-directory-branch"><div class="workspace-directory-root">${directoryItem(root)}${children.length?`<button type="button" class="quiet directory-toggle" data-directory-toggle="${esc(root.id)}" aria-expanded="${open}" aria-controls="directory-children-${esc(root.id)}" aria-label="${open?'收起':'展开'}${esc(root.name)}二级科室">${open?'收起':'展开'}</button>`:''}</div>${open?`<div class="workspace-directory-children" id="directory-children-${esc(root.id)}">${shown.map(d=>directoryItem(d,true)).join('')}</div>`:''}</div>`;
  }).join('')||'<p class="workspace-empty">没有匹配科室。这里只查启用的业务科室，职能和停用科室可到“维护科室”查找。</p>';
 }
 function directoryPicker(rows){return rows.filter(d=>!d.parent).map(root=>`<optgroup label="${esc(root.name)}"><option value="${esc(root.id)}" ${selectedDepartment===root.id?'selected':''}>${esc(root.name)}（一级汇总）</option>${rows.filter(d=>d.parent===root.id).map(d=>`<option value="${esc(d.id)}" ${selectedDepartment===d.id?'selected':''}>　${esc(d.name)}（二级）</option>`).join('')}</optgroup>`).join('');}
 function setDirectoryExpanded(open){
  const toggle=$('[data-workspace-directory-toggle]');
  toggle.setAttribute('aria-expanded',String(open));
  toggle.textContent=open?'收起目录':'展开目录';
  $('#department-directory-body').classList.toggle('is-expanded',open);
 }
 document.addEventListener('click',event=>{
   const compactToggle=event.target.closest('[data-workspace-directory-toggle]');
   if(compactToggle){
    setDirectoryExpanded(compactToggle.getAttribute('aria-expanded')!=='true');
    return;
   }
  const b=event.target.closest('[data-directory-toggle]');if(!b)return;
  expandedDirectory=expandedDirectory===b.dataset.directoryToggle?'':b.dataset.directoryToggle;
  if(directoryQuery){directoryQuery='';$('#department-search').value='';markDirectoryContext();}
  $('#department-directory-list').innerHTML=directoryHTML();
  document.querySelector(`[data-directory-toggle="${CSS.escape(b.dataset.directoryToggle)}"]`)?.focus({preventScroll:true});
 });
 function dashboardCount(number,unit,label=''){return `<span class="dashboard-count"${label?` aria-label="${esc(label)}"`: ''}><strong>${number}</strong><small>${esc(unit)}</small></span>`;}
 function statHTML(){
  const s=state.stats;
  const metricIcons={
   '在职人员':'<circle cx="9" cy="7" r="3"/><path d="M3 21v-3a6 6 0 0 1 12 0v3M16 4a3 3 0 0 1 0 6m2 4a5 5 0 0 1 3 4v3"/>',
   '目前在岗':'<circle cx="9" cy="7" r="3"/><path d="M3 21v-3a6 6 0 0 1 10-4m2 4 3 3 5-7"/>',
   '当前脱岗':'<circle cx="9" cy="7" r="3"/><path d="M3 21v-3a6 6 0 0 1 10-4m3 2 6 6m0-6-6 6"/>',
   '开放床位':'<path d="M3 21V5m18 16V11H3m0 6h18M7 11V7h4v4m2 0V7h5v4"/>',
   '启用科室':'<path d="M4 21V3h16v18M2 21h20M9 21v-6h6v6M8 7h1m6 0h1M8 11h1m6 0h1"/>'
  };
  const metricIcon=label=>`<svg class="metric-icon" viewBox="0 0 24 24" aria-hidden="true">${metricIcons[label]}</svg>`;
  const people=datedRoster(),{beds}=state.medical_metrics;
  const metric=(label,n,unit)=>`<span class="stat-label">${metricIcon(label)}${label}</span><strong>${n}<small> ${unit}</small></strong>`;
  return `<div class="stats workspace-stats" role="group" aria-label="全院指标">
   <button class="stat" data-go="data/people/active"><span class="metric-layout metric-content">${metric('在职人员',people.employed.count,'人')}</span></button>
   <div class="stat duty-stat stat-split">
    <button class="stat-main metric-layout metric-content" data-go="data/people/on-duty">${metric('目前在岗',people.on_duty.count,'人')}</button>
    <button class="metric-aside duty-breakdown" data-show-on-duty-rotations aria-label="查看在岗轮转人员">
     <span><span class="metric-prefix">在岗</span>轮转</span>
     <span class="metric-secondary-value"><b>${people.on_duty_rotating.count}</b><small>人</small></span>
    </button>
   </div>
   <button class="stat away-stat" data-show-off-duty aria-label="查看脱岗人员，${people.off_duty.count} 人"><span class="metric-layout metric-content">${metric('当前脱岗',people.off_duty.count,'人')}</span></button>
   <button class="stat stat-split bed-stat" data-go="beds/summary">
    <span class="metric-layout metric-content">${metric('开放床位',beds.open.count,'张')}</span>
    <span class="metric-aside approved-beds"><span>核定<span class="sr-only">床位</span></span><span class="approved-value">${approvedBedValue()}</span></span>
   </button>
   <button class="stat" data-go="departments/active"><span class="metric-layout metric-content">${metric('启用科室',s.departments,'个')}</span></button>
  </div>`;
 }
 function contactHTML(c){
  const place=c.department?departmentPath(c.department):c.group;
  return `<div class="workspace-phone-record"><div class="workspace-phone-heading">${ref(c.person?'people':'contacts',c.person||c.id)}${place?`<span>${esc(place)}</span>`:''}</div>${contactPersonHTML(c)}<div class="workspace-phone-numbers">${c.phone?`<strong class="phone">${esc(c.phone)}</strong>`:''}${c.short_phone?`<span>短号 <strong class="phone">${esc(c.short_phone)}</strong></span>`:''}</div>${c.extra?`<p class="workspace-phone-extra">${esc(c.extra)}</p>`:''}</div>`;
 }
 function quickContactHTML(c){
  const channels=c.channels||[c],extras=[...new Set(channels.map(c=>String(c.extra||'').trim()).filter(Boolean))];
  const numericExtra=extra=>/^\+?[\d()（）\-－\s]+$/.test(extra)&&/\d/.test(extra)&&MedicalSearch.extraNumbers(extra).length===1;
  const numbers=[...new Set(channels.flatMap(c=>[c.phone,c.short_phone,numericExtra(c.extra||'')?c.extra:'']).filter(Boolean))];
  const place=c.department?departmentPath(c.department):c.group;
  return `<div class="quick-contact-row ${numbers.some(n=>n.length>6)?'has-long-number':''}"><div class="quick-contact-identity"><button class="link quick-contact-name" data-detail="${c.person?'people':'contacts'}" data-id="${esc(c.person||c.id)}" title="${esc(place||c.name)}">${esc(c.name)}</button>${place?`<small class="quick-contact-place">${esc(place)}</small>`:''}</div><div class="quick-contact-numbers">${numbers.map(n=>`<button class="quick-contact-number" data-quick-copy="${esc(n)}" aria-label="复制${esc(c.name)}的号码${esc(n)}">${esc(n)}</button>`).join('')}${extras.filter(e=>!numericExtra(e)).map(e=>`<span class="quick-contact-extra">${esc(e)}</span>`).join('')}</div><span class="quick-contact-person">${esc(c.contact_name||'—')}</span></div>`;
 }
 function renderContacts(){
  if(!$('#quick-contact-list'))return;
  const q=contactQuery.trim(),rows=getSearchSession().quickContacts(q),limit=q?contactLimit:rows.length;
  if($('#quick-contact-list'))$('#quick-contact-list').innerHTML=rows.slice(0,limit).map(quickContactHTML).join('')||`<p class="workspace-empty">${q?'没有匹配的启用联系人，请检查关键词。':'尚未登记启用的公用电话，可在院内通讯录维护。'}</p>`;
  if($('#quick-contact-count'))$('#quick-contact-count').textContent=rows.length>limit?`共 ${rows.length} 项，显示前 ${limit} 项`:`${rows.length} 项${q?'匹配':'公用电话'}`;
  if($('#quick-contact-more'))$('#quick-contact-more').innerHTML=rows.length>limit?'<button class="quiet small" data-quick-more>显示更多联系方式</button>':'';
 }
 function overviewRowsHTML(){
  const all=enabledDepartments(),rows=cockpitRoots().flatMap(d=>expandedOverview.has(d.id)?[d,...all.filter(c=>c.parent===d.id)]:[d]);
  return rows.map(d=>`<tr><td><button class="link" data-overview-department="${esc(d.id)}">${d.parent?'二级 · ':''}${esc(d.name)}</button>${!d.parent&&all.some(c=>c.parent===d.id)?` <button class="quiet small" data-overview-expand="${esc(d.id)}" aria-expanded="${expandedOverview.has(d.id)}" aria-label="${expandedOverview.has(d.id)?'收起':'展开'}${esc(d.name)}二级科室">${expandedOverview.has(d.id)?'收起二级':'展开二级'}</button>`:''}${d.child_department_count?`<span class="subtext">含下级 · 直属 ${d.direct_people_count} 人</span>`:''}</td><td><button class="link" data-overview-people="all" data-department="${esc(d.id)}" aria-label="${esc(d.name)}当前科室人数${d.people_count}人">${d.people_count} 人</button></td><td><button class="link" data-overview-people="on_duty" data-department="${esc(d.id)}" aria-label="${esc(d.name)}目前在岗${d.on_duty_count}人">${d.on_duty_count} 人</button></td><td><button class="link" data-overview-people="off_duty" data-department="${esc(d.id)}" aria-label="${esc(d.name)}当前脱岗${d.off_duty_count}人">${d.off_duty_count} 人</button>${offDutySummary(d)}</td><td><button class="link" data-overview-people="rotation" data-department="${esc(d.id)}" aria-label="${esc(d.name)}当前轮转${d.rotation_count}人">${d.rotation_count} 人</button></td><td><button class="link" data-overview-people="beds" data-department="${esc(d.id)}" aria-label="${esc(d.name)}开放床位${d.bed_count}张">${d.bed_count} 张</button></td></tr>`).join('');
 }
 document.addEventListener('click',event=>{
  const b=event.target.closest('[data-overview-expand]');if(!b)return;
  const id=b.dataset.overviewExpand;
  if(expandedOverview.has(id))expandedOverview.delete(id);else expandedOverview.add(id);
  renderCockpit();
  document.querySelector(`[data-overview-expand="${CSS.escape(id)}"]`)?.focus({preventScroll:true});
 });
 function searchControlHTML(id,value,label,example){
  return `<div class="search-input-row"><input id="${esc(id)}" name="${esc(id)}" autocomplete="off" spellcheck="false" aria-label="${label}" aria-describedby="${esc(id)}-help" ${id==='global-search'?'role="combobox" aria-autocomplete="list" aria-haspopup="dialog" aria-controls="global-search-popover" aria-expanded="false"':''} placeholder="${label}…" value="${esc(value)}"><button type="button" class="quiet search-clear" data-clear-search="${esc(id)}" aria-label="清空${label}" ${value?'':'hidden'}>清空</button></div>${id==='global-search'?'':`<p class="search-help" id="${esc(id)}-help">${example}</p>`}`;
 }
 function searchCopyHTML(number,label='号码'){
  return `<button type="button" class="link phone search-copy-number" data-search-copy="${esc(number)}" aria-label="复制${label}${esc(number)}" title="点击复制">${label==='短号'?'短号 ':''}${esc(number)}</button>`;
 }
 function searchResultHTML(r){
  const seen=new Set();
  const channels=r.channels.map(c=>{const row={...c};for(const k of ['phone','short_phone']){if(!c[k])continue;const key=String(c.active)+':'+c[k];if(seen.has(key))row[k]='';else seen.add(key);}return row;}).filter(c=>c.phone||c.short_phone||c.extra);
  return `<div class="activity search-result"><div class="search-result-body"><div class="search-result-heading">${ref(r.entity,r.id)}${r.status?`<span class="small">${esc(r.status)}</span>`:''}</div><div class="small">${esc(r.context)}</div>${channels.map(c=>`<div class="search-result-channel">${!c.active?'<span class="search-source-inactive">停用联系方式</span>':''}${c.phone?searchCopyHTML(c.phone):''}${c.short_phone?searchCopyHTML(c.short_phone,'短号'):''}${c.extra?`<small>${esc(c.extra)}</small>`:''}</div>`).join('')}<small class="search-match-reason">${esc(r.reason)}</small></div></div>`;
 }
 function sizeSearchResults(){
  const popup=$('#global-search-popover'),input=$('#global-search');if(!popup||popup.hidden||!input)return;
  const viewport=window.visualViewport,viewTop=viewport?.offsetTop||0,viewLeft=viewport?.offsetLeft||0,viewBottom=viewTop+(viewport?.height||innerHeight),viewWidth=viewport?.width||innerWidth;
  const control=input.getBoundingClientRect(),above=Math.max(0,control.top-viewTop-14),below=Math.max(0,viewBottom-control.bottom-14),up=below<160&&above>below;
  const height=Math.min(360,Math.max(60,up?above:below)),width=Math.min(control.width,viewWidth-16);
  popup.classList.toggle('is-constrained',height<240);
  Object.assign(popup.style,{position:'fixed',top:(up?control.top-6:control.bottom+6)+'px',left:Math.max(viewLeft+8,Math.min(control.left,viewLeft+viewWidth-width-8))+'px',right:'auto',width:width+'px',maxHeight:height+'px',transform:up?'translateY(-100%)':'none'});
 }
 function setSearchResultsOpen(open){
  searchResultsOpen=Boolean(open&&globalQuery.trim());
  const popup=$('#global-search-popover');if(popup)popup.hidden=!searchResultsOpen;
  $('#global-search')?.setAttribute('aria-expanded',String(searchResultsOpen));
  if(searchResultsOpen)sizeSearchResults();
 }
 function closeSearchResults(restoreFocus=false){
  if(restoreFocus)$('#global-search')?.focus({preventScroll:true});
  setSearchResultsOpen(false);
 }
 function renderSearch(){
  const q=globalQuery.trim(),target=$('#global-results');if(!target)return;
  const status=$('#global-search-count');
  if(!q){target.innerHTML='';if(status)status.textContent='';setSearchResultsOpen(false);return;}
  const rows=searchRecords(q),keys=['people','departments','contacts','beds'],labels={people:'人员',departments:'科室',contacts:'联系方式',beds:'床号'};
  const groups=keys.map(k=>({key:k,rows:rows.filter(r=>r.entity===k)})).filter(g=>g.rows.length);
  groups.sort((a,b)=>{for(let i=0;i<3;i++){const difference=a.rows[0].score[i]-b.rows[0].score[i];if(difference)return difference;}return keys.indexOf(a.key)-keys.indexOf(b.key);});
  if(status)status.textContent=`共 ${rows.length} 项匹配`;
  target.innerHTML=groups.map(g=>{
   const count=searchCounts[g.key]||5;
   return `<section class="search-result-group" data-search-group="${g.key}" aria-labelledby="search-group-${g.key}"><h4 id="search-group-${g.key}" tabindex="-1">${labels[g.key]} <span>${g.rows.length} 项</span></h4>${g.rows.slice(0,count).map(searchResultHTML).join('')}${g.rows.length>count?`<button class="quiet small" data-search-more="${g.key}">显示更多${labels[g.key]}（已显示 ${count}/${g.rows.length}）</button>`:''}</section>`;
  }).join('')||'<p class="workspace-empty">没有匹配结果，请检查关键词，或勾选包含停用、退休及离职记录。</p>';
  contactsUI?.enhanceSearch(target,rows);
  setSearchResultsOpen(searchResultsOpen);
 }
 function cockpitRows(){
  const all=enabledDepartments(),roots=cockpitRoots();
  const value=cockpitValue;
  if(cockpitSorted)roots.sort((a,b)=>value(b)-value(a)||a.name.localeCompare(b.name,'zh-CN'));
  return roots.flatMap(d=>expandedOverview.has(d.id)?[d,...all.filter(c=>c.parent===d.id)]:[d]);
 }
 function cockpitLegend(){
  const pairs=cockpitMode==='grades'?gradeLevels.map((g,i)=>[g,'grade-'+i]):cockpitMode==='beds'?[['开放床位','on-duty']]:[['在岗','on-duty'],['脱岗','off-duty']];
  return pairs.map(([label,cls])=>`<span><i class="${cls}" aria-hidden="true"></i>${label}</span>`).join('');
 }
 function cockpitValue(department){
  if(cockpitMode==='grades')return cockpitGradeTotal(department);
  return cockpitMode==='beds'?department.bed_count:department.people_count;
 }
 function cockpitChartHTML(){
  const rows=cockpitRows(),isBeds=cockpitMode==='beds',isGrades=cockpitMode==='grades';
  const unit=isBeds?'张':'人',value=cockpitValue;
  const maximum=Math.max(1,...rows.map(value));
  const scale=maximum>200?10**(Math.floor(Math.log10(maximum))-1):maximum>40?5:1;
  const step=Math.ceil(maximum/4/scale)*scale,limit=step*4;
  const byId=state.medical_metrics.departments.by_id;
  const lines=rows.map((d,index)=>{
   const total=value(d),grades=byId[d.id].grades;
   const parts=isGrades?gradeLevels.map((g,i)=>[grades[g].count,'grade-'+i,g]):
    isBeds?[[total,'on-duty','开放床位']]:[[d.on_duty_count,'on-duty','在岗'],[d.off_duty_count,'off-duty','脱岗']];
   const missing=isGrades?grades['待补充'].count:0;
   const summary=parts.map(([n,,label])=>`${label} ${n} ${unit}`).join('，')+(missing?`；另 ${missing} 人未录入职称`:'');
   const expanded=expandedOverview.has(d.id);
   const toggle=d.child_department_count?`<button type="button" class="cockpit-expand" data-cockpit-expand="${esc(d.id)}" aria-expanded="${expanded}" aria-label="${expanded?'收起':'展开'}${esc(d.name)}二级科室"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg></button>`:'';
   return `<div class="cockpit-chart-line ${d.parent?'is-child':''}">
    ${toggle}
    <button type="button" class="cockpit-chart-row" data-cockpit-select="${esc(d.id)}" aria-pressed="${cockpitSelected===d.id}" aria-label="${esc(d.name)}${d.child_department_count?'（含下级）':''}，${total} ${unit}${missing?`，另 ${missing} 人未录入职称`:''}，查看科室明细" aria-describedby="chart-parts-${index}" title="${esc(summary)}">
     <span class="cockpit-chart-name" title="${esc(d.name)}">${esc(d.name)}</span>
     <span class="cockpit-track" id="chart-parts-${index}"><span class="cockpit-stack" data-bar-width="${total/limit*100}">
      ${parts.map(([n,cls,label])=>`<span class="cockpit-segment ${cls}" data-bar-width="${total?n/total*100:0}"><span class="sr-only">${label} ${n}</span></span>`).join(' ')}
     </span></span>
     <span class="cockpit-chart-value">${cockpitMode==='staff'?`<span>${d.on_duty_count}</span><span>${d.off_duty_count}</span>`:''}<b>${total}<small>${unit}</small></b></span>
    </button>
   </div>`;
  }).join('');
  const empty=`<div class="panel-body"><p class="workspace-empty">本查看日期暂无匹配的启用科室</p><button data-go="data/departments">维护科室</button></div>`;
  const chartLabel=isBeds?'科室开放床位分布':isGrades?'科室职称结构':'科室在岗及脱岗人数';
  return `<div class="cockpit-bars" aria-label="${chartLabel}，可上下滚动" role="region" tabindex="0">${lines||empty}</div>
   <div class="cockpit-axis">
    <span class="chart-range">
     <button type="button" data-chart-page="-1" aria-label="上一页科室">‹</button>
     <span id="chart-range" role="status"></span>
     <button type="button" data-chart-page="1" aria-label="下一页科室">›</button>
    </span>
    <div aria-hidden="true">${[0,1,2,3,4].map(n=>`<span>${n*step}</span>`).join('')}</div>
   </div>`;
 }
 function chartToolbar(){
  const count=cockpitRoots().length;
  const category=`<label class="cockpit-filter">
   <select id="cockpit-category" aria-label="科室类别" aria-describedby="cockpit-dept-count">
    ${['','临床','医技'].map(value=>`<option value="${value}" ${cockpitCategory===value?'selected':''}>${value||'全部'}科室${cockpitCategory===value?' '+count:''}</option>`).join('')}
   </select>
   <small id="cockpit-dept-count" class="sr-only">${count} 个一级科室，含下级汇总</small>
  </label>`;
  if(cockpitMode==='table')return `<div class="cockpit-chart-toolbar">${category}<span>含下级汇总</span></div>`;
  const label=cockpitMode==='beds'?'床位':'人数';
  return `<div class="cockpit-chart-toolbar">
   ${category}
   <div class="cockpit-legend">${cockpitLegend()}</div>
   <button type="button" class="quiet small" data-cockpit-sort aria-pressed="${cockpitSorted}" aria-label="按${label}排序">
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 5h10M3 10h7M3 15h4m10-9v14l-4-4m4 4 4-4"/></svg>
    ${cockpitSorted?label+'降序':'默认顺序'}
   </button>
   <span class="chart-columns" aria-hidden="true">${cockpitMode==='staff'?'<span>在岗</span><span>脱岗</span>':''}<span>总数</span></span>
  </div>`;
 }
 function updateChartRange(){
  const list=$('.cockpit-bars');
  if(!list)return;
  list.parentElement.style.setProperty('--chart-scrollbar',(list.offsetWidth-list.clientWidth)+'px');
  const count=list.querySelectorAll('.cockpit-chart-line').length;
  const height=list.querySelector('.cockpit-chart-line')?.getBoundingClientRect().height||1;
  const start=Math.round(list.scrollTop/height);
  const step=Math.max(1,Math.round(list.clientHeight/height));
  $('#chart-range').textContent=count?`${start+1}–${Math.min(start+step,count)} / ${count}`:'0 / 0';
  $('[data-chart-page="-1"]').disabled=start===0;
  $('[data-chart-page="1"]').disabled=start+step>=count;
 }
 const chartObserver=new ResizeObserver(updateChartRange);
 function detachChart(){chartObserver.disconnect();}
 document.addEventListener('click',event=>{
  const page=event.target.closest('[data-chart-page]');
  if(!page)return;
  const list=$('.cockpit-bars');
  list.scrollTop+=Number(page.dataset.chartPage)*list.clientHeight;
  updateChartRange();
  if(page.disabled)$('[data-chart-page]:not(:disabled)')?.focus({preventScroll:true});
 });
 function cockpitSelectionHTML(){
  const d=enabledDepartments().find(d=>d.id===cockpitSelected);
  const people=datedRoster();
  const subset=d?state.medical_metrics.departments.by_id[d.id]:null;
  const employees=subset?subset.members:people.employed;
  const duty=subset?subset.on_duty:people.on_duty;
  const present=new Set(duty.ids);
  const members=subset?new Set(employees.ids):null;
  const composition=subset||people;
  const doctors=composition.doctors.count;
  const technicians=composition.technicians.count;
  // Keep the existing complement before rounding, even at half-tenths.
  const total=doctors+technicians,ratio=total?doctors/total*100:0;
  const active=group=>resourcePercentage(group.ids.filter(id=>present.has(id)).length,duty.count);
  const mix=[
   {key:'doctors',label:'医生',count:doctors,share:ratio.toFixed(1)+'%',active:active(people.doctors)},
   {key:'technicians',label:'医技',count:technicians,share:(total?100-ratio:0).toFixed(1)+'%',active:active(people.technicians)}
  ];
  const description=mix.map(({label,count,share})=>`${label} ${count} 人，占 ${share}`).join('；');
  const dutyText=duty.count?mix.map(({label,active})=>`${label} ${active}`).join('，'):'暂无在岗人员';
  const title=d?d.name:'全院人员构成';
  const target=(mode,route)=>d?`data-overview-people="${mode}" data-department="${esc(d.id)}"`:`data-go="data/people/${route}"`;
  const action=d?'<button type="button" class="link small" data-cockpit-clear>返回全院</button>':
   `<button type="button" class="quiet composition-rehired" data-cockpit-rehired><span class="sr-only">其中</span>退休返聘 <strong>${people.rehired.count}</strong> 人</button>`;
  return `<div class="composition-card">
   <header class="composition-header dashboard-card-header">
    <h3 title="${esc(title)}">${esc(title)}</h3>${action}
   </header>
   <div class="composition-bar" role="group" aria-label="${esc(description)}" aria-description="在职及返聘人员总数 ${employees.count} 人；在岗人员构成 · ${duty.count} 人，${esc(dutyText)}">
    <div class="composition-breakdown">
     <button type="button" class="composition-ring${employees.count?'':' is-empty'}" data-composition-share="${ratio}"
      ${target('all','active')} aria-label="查看${d?esc(d.name):'全院'}在职人员名单，共 ${employees.count} 人">
      <span class="composition-center"><small>在职人员</small><span class="composition-total">${dashboardCount(employees.count,'人')}</span><span class="ring-link">查看名单</span></span>
     </button>
     <div class="composition-values">${mix.map(({key,label,count,share})=>`
      <span class="composition-stat">
       <button type="button" class="composition-readout" data-cockpit-category-list="${key}" aria-label="${label}" title="查看${label}名单">
        <span class="composition-label">${label}</span>
        <span class="composition-headcount"><strong>${count}</strong><small> 人</small></span>
        <span class="composition-percentage">${share}</span>
       </button>
      </span>`).join('')}
     </div>
    </div>
    ${d?departmentShortcuts(d,members):'<div class="composition-portraits"><img src="/personnel-portraits.png" width="1774" height="887" decoding="async" alt=""></div>'}
    <div class="composition-duty-chart">
     <button type="button" ${target('on_duty','on-duty')}><span>在岗人员构成</span><span><b>${duty.count}</b> 人</span></button>
     <div class="composition-duty-track" aria-hidden="true">${mix.map(({active})=>`<span data-bar-width="${active.slice(0,-1)}"></span>`).join('')}</div>
     ${duty.count?mix.map(({label,active})=>`<span>${label} ${active}</span>`).join(''):'<span>暂无在岗人员</span>'}
    </div>
   </div>
  </div>`;
 }
 function departmentShortcuts(d,members){
  const id=esc(d.id);
  const preview=items('people').filter(person=>members.has(person.id)).slice(0,5);
  return `<div class="composition-links">
   <button type="button" class="link" data-overview-department="${id}">科室概况 →</button>
   <details><summary>更多明细</summary>
    <div class="department-quick-info">
     <p>${d.child_department_count?'一级 · 含下级汇总':d.parent?'二级科室':'本科室'} · ${esc(state.date)}</p>
     <div class="row-actions">${[['off_duty','当前脱岗',d.off_duty_count,'人'],['rotation','当前轮转',d.rotation_count,'人'],['beds','开放床位',d.bed_count,'张']].map(([mode,label,n,unit])=>`<button type="button" class="link" data-overview-people="${mode}" data-department="${id}">${label} ${n} ${unit}</button>`).join('')}</div>
     ${preview.map(person=>`<div>${ref('people',person.id)}<small>${esc(person.title||person.grade||'职称待补充')}${person.status==='退休返聘'?' · 退休返聘':''}</small></div>`).join('')||'<p>本范围暂无在职人员</p>'}
    </div>
   </details>
  </div>`;
 }
 document.addEventListener('keydown',event=>{
  if(event.key!=='Escape'||document.querySelector('dialog[open]'))return;
  const more=document.querySelector('.composition-links details[open]');
  if(more){more.open=false;more.querySelector('summary').focus();}
 });
 document.addEventListener('click',event=>{
  const more=document.querySelector('.composition-links details[open]');
  if(more&&!more.contains(event.target)&&!event.target.closest('dialog'))more.open=false;
 });
 const resourcePercentage=(count,total)=>(total?count/total*100:0).toFixed(1)+'%';
 function bedResourceRows(all=true){
  const rows=enabledDepartments().filter(d=>!d.parent&&d.bed_count>0).map(d=>({id:d.id,name:d.name,count:d.bed_count,kind:'department'})).sort((a,b)=>b.count-a.count||a.name.localeCompare(b.name,'zh-CN'));
  if(all){
   const mobile=state.bed_summary.filter(b=>b.department===MOBILE).reduce((n,b)=>n+b.count,0),other=Math.max(0,state.stats.beds-rows.reduce((n,r)=>n+r.count,0)-mobile);
   if(mobile)rows.push({name:'机动床位',count:mobile,kind:'summary'});
   if(other)rows.push({name:'其他归属',count:other,kind:'summary'});
  }
  return rows;
 }
 function bedResourceTable(rows,full=false){
  if(!rows.length)return `<p class="workspace-empty">${full?'暂无开放床位':'暂无正式科室床位分配'}</p>`;
  return `<table class="bed-resource-table ${full?'is-full':''}"><caption class="sr-only">${full?'全部科室及其他归属':'床位最多的前五个科室'}，占比以全院开放床位计算</caption><colgroup><col class="bed-resource-dept"><col class="bed-resource-number"><col class="bed-resource-share"></colgroup><thead><tr><th scope="col">科室</th><th scope="col">床位数</th><th scope="col">占比</th></tr></thead><tbody>${rows.map(r=>{
   const action=r.kind==='department'?`data-overview-people="beds" data-department="${esc(r.id)}"`:'data-cockpit-bed-summary';
   return `<tr><td><button type="button" class="link bed-resource-name" ${action} title="${esc(r.name)}" aria-label="查看${esc(r.name)}床位明细">${esc(r.name)}</button></td><td><button type="button" class="link bed-resource-count" ${action} data-bed-resource-count aria-label="查看${esc(r.name)}${r.count}张床位">${r.count}</button></td><td>${resourcePercentage(r.count,state.stats.beds)}</td></tr>`;
  }).join('')}</tbody></table>`;
 }
 function bedResourceColumns(){
  const rows=bedResourceRows(),middle=Math.ceil(rows.length/2);
  return `<div class="bed-resource-columns">${bedResourceTable(rows.slice(0,middle),true)}${middle<rows.length?bedResourceTable(rows.slice(middle),true):''}</div>`;
 }
 function cockpitSecondaryHTML(){
  const {people,plans,beds}=state.medical_metrics;
  const grades=people.grades,registered=gradeLevels.reduce((sum,key)=>sum+grades[key].count,0);
  const soon=new Date(state.date+'T12:00:00');
  soon.setDate(soon.getDate()+30);
  const short=date=>`${date.getMonth()+1}月${date.getDate()}日`;
  const start=short(new Date(state.date+'T12:00:00')),period=`${start}至${short(soon)}`;
  const most=Math.max(1,...gradeLevels.map(label=>grades[label].count));
  const gradeRows=gradeLevels.map(label=>{
   const count=grades[label].count,share=resourcePercentage(count,registered);
   return `<button type="button" class="cockpit-grade-stat" data-cockpit-grade="${label}" aria-label="${label} ${count} 人，占已登记职称人数${share}，查看名单">
    <span class="grade-name">${label}</span><span class="grade-track" aria-hidden="true"><span data-bar-width="${count/most*100}"></span></span>
    ${dashboardCount(count,'人')}<span class="grade-percentage">${share}</span>
   </button>`;
  }).join('');
  const plan=(attr,label,caption,count)=>`<button type="button" class="quiet" ${attr}>
   <span>${label}<small>${caption}</small></span>${dashboardCount(count,'人')}
  </button>`;
  return `<div class="cockpit-secondary">
   <section class="panel cockpit-summary-card cockpit-grade-card">
    <div class="panel-head dashboard-card-header"><h3>职称结构</h3>${dashboardCount(registered,'人','已登记职称人数')}</div>
    <div class="panel-body cockpit-grade-body">
     <div class="cockpit-grade-grid">${gradeRows}</div>
     ${grades['待补充'].count?`<p class="small grade-missing">另 ${grades['待补充'].count} 人未录入职称。</p>`:''}
    </div>
   </section>
   <section class="panel cockpit-summary-card cockpit-bed-card">
    <div class="panel-head dashboard-card-header"><h3>床位资源</h3><button type="button" class="quiet" data-cockpit-bed-summary aria-label="查看全院开放床位分配汇总，共 ${beds.open.count} 张">${dashboardCount(beds.open.count,'张','全院开放床位')}</button></div>
    <div class="panel-body">${bedResourceColumns()}</div>
   </section>
   <section class="panel cockpit-plan-card">
    <div class="panel-head dashboard-card-header"><h3>近期人员安排</h3>${state.date===today()?'<button type="button" class="link small" data-plan-list hidden>今日提醒</button>':`<small>查看日 ${start}</small>`}</div>
    <div class="panel-body cockpit-plans">
     ${plan('data-cockpit-activity="returning"','预计返回',period,plans.returning.count)}
     ${plan('data-cockpit-activity="overdue"','到期未确认',start+' 前应返回',plans.overdue.count)}
     ${plan('data-cockpit-ending','轮转阶段将结束',period,plans.rotation_ending.count)}
     <p class="small">未来 30 天安排可能重叠，不相加。</p>
    </div>
   </section>
  </div>`;
 }
 function renderCockpit(resetScroll=false){
  const chart=$('#cockpit-chart');
  if(!chart)return;
  const scrollTop=resetScroll?0:chart.querySelector('.cockpit-bars,.table-wrap')?.scrollTop||0;
  const table=cockpitMode==='table'?`<div class="table-wrap" role="region" tabindex="0" aria-label="科室数据表"><table><thead><tr><th>科室名称</th><th>当前科室人数</th><th>目前在岗</th><th>脱岗</th><th>当前轮转</th><th>开放床位</th></tr></thead><tbody>${overviewRowsHTML()}</tbody></table></div>`:'';
  chart.dataset.mode=cockpitMode;
  chart.innerHTML=chartToolbar()+(cockpitMode==='table'?table:cockpitChartHTML());
  $('#cockpit-selection').innerHTML=cockpitSelectionHTML();
  $$('[data-cockpit-mode]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.cockpitMode===cockpitMode)));
  $$('#content [data-bar-width]').forEach(bar=>{bar.style.width=Math.max(0,Math.min(100,Number(bar.dataset.barWidth)||0))+'%';});
  const ring=$('#cockpit-selection .composition-ring');
  ring.style.setProperty('--composition-share',ring.dataset.compositionShare+'%');
  const scroll=chart.querySelector('.cockpit-bars,.table-wrap');
  scroll.scrollTop=scrollTop;
  detachChart();
  if(cockpitMode!=='table'){
   scroll.addEventListener('scroll',updateChartRange,{passive:true});
   chartObserver.observe(scroll);
   updateChartRange();
  }
 }
 function openQuickContacts(){
  let dialog=$('#quick-contacts-dialog');
  if(!dialog){dialog=document.createElement('dialog');dialog.id='quick-contacts-dialog';dialog.setAttribute('aria-labelledby','quick-contacts-title');dialog.innerHTML=`<div class="dialog-head"><h2 id="quick-contacts-title">快速联系</h2><button class="close" data-close="quick-contacts-dialog" aria-label="关闭">×</button></div><aside id="quick-contacts" class="workspace-quick-contacts"><div class="panel-body"><p class="small"><span id="quick-date"></span>搜索公用电话及有联系方式的在职、返聘人员</p>${searchControlHTML('quick-contact-search',contactQuery,'搜索部门、人名、用途或号码','支持全拼和首字母；例如“内科 夜间”“nk zs”或“zhangsan”。')}<div id="quick-contact-list"></div><div class="workspace-contact-footer"><small id="quick-contact-count" role="status"></small><span id="quick-contact-more"></span><button class="quiet small" data-cockpit-go-contacts>全院通讯录</button></div></div></aside>`;document.body.append(dialog);}
  $('#quick-date').textContent=state.date===today()?'':'查看日期 '+state.date+' · ';
  $('#quick-contact-search').value=contactQuery;renderContacts();showAppDialog(dialog);$('#quick-contact-search').focus();
 }
 document.addEventListener('click',event=>{
  const b=event.target.closest('[data-cockpit-mode],[data-cockpit-select],[data-cockpit-expand],[data-cockpit-sort],[data-cockpit-clear],[data-cockpit-contacts],[data-cockpit-grade],[data-cockpit-activity],[data-cockpit-ending],[data-cockpit-go-contacts],[data-cockpit-menu],[data-cockpit-menu-close],[data-cockpit-rehired],[data-cockpit-category-list],[data-cockpit-bed-summary]');if(!b)return;
  if(b.dataset.cockpitMode){cockpitMode=b.dataset.cockpitMode;renderCockpit(true);}
  else if(b.dataset.cockpitSelect){cockpitSelected=b.dataset.cockpitSelect;renderCockpit();document.querySelector(`[data-cockpit-select="${CSS.escape(cockpitSelected)}"]`)?.focus({preventScroll:true});}
  else if(b.dataset.cockpitExpand){const id=b.dataset.cockpitExpand;if(expandedOverview.has(id))expandedOverview.delete(id);else expandedOverview.add(id);renderCockpit();document.querySelector(`[data-cockpit-expand="${CSS.escape(id)}"]`)?.focus({preventScroll:true});}
  else if(b.hasAttribute('data-cockpit-sort')){cockpitSorted=!cockpitSorted;renderCockpit(true);$('[data-cockpit-sort]')?.focus({preventScroll:true});}
  else if(b.hasAttribute('data-cockpit-clear')){
   const id=cockpitSelected;cockpitSelected='';renderCockpit();
   ($(`[data-cockpit-select="${CSS.escape(id)}"]`)||$('[data-cockpit-mode][aria-pressed="true"]'))?.focus({preventScroll:true});
  }
  else if(b.dataset.cockpitCategoryList){
   const d=enabledDepartments().find(dept=>dept.id===cockpitSelected);
   const metric=d?state.medical_metrics.departments.by_id[d.id]:datedRoster();
   const category=b.dataset.cockpitCategoryList,rows=selectedPeople(metric[category]);
   utility((d?.name||'全院')+' · '+(category==='doctors'?'医生':'医技'),
    personnelSummaryIntro(rows.length,'按查看日的在职人员统计，包含退休返聘。')+
    (rows.map(p=>personnelSummaryRow(p,'','',true)).join('')||'<p class="small">暂无人员</p>'));
  }
  else if(b.hasAttribute('data-cockpit-rehired')){const rows=selectedPeople(datedRoster().rehired);utility('退休返聘人员',personnelSummaryIntro(rows.length,'包含在在职总数及医生、医技分类中。')+(rows.map(p=>personnelSummaryRow(p,'')).join('')||'<p class="small">暂无退休返聘人员</p>'));}
  else if(b.hasAttribute('data-cockpit-contacts'))openQuickContacts();
  else if(b.hasAttribute('data-cockpit-bed-summary')){$('#utility').close();go('beds/summary');}
  else if(b.dataset.cockpitGrade){const rows=selectedPeople(state.medical_metrics.people.grades[b.dataset.cockpitGrade]);utility('全院 · '+b.dataset.cockpitGrade,personnelSummaryIntro(rows.length,'按聘任职称级别统计，包含退休返聘。')+rows.map(p=>personnelSummaryRow(p,'')).join(''));}
  else if(b.dataset.cockpitActivity){activityMode=b.dataset.cockpitActivity;activityKind='';activityState='';go('data/activities');}
  else if(b.hasAttribute('data-cockpit-ending'))showEndingRotations();
  else if(b.hasAttribute('data-cockpit-go-contacts')){$('#quick-contacts-dialog').close();go('contacts');}
  else if(b.hasAttribute('data-cockpit-menu'))setNavigationOpen(true);
  else if(b.hasAttribute('data-cockpit-menu-close'))setNavigationOpen(false,true);
 });
 document.addEventListener('change',event=>{
  if(event.target.id!=='cockpit-category')return;
  cockpitCategory=event.target.value;
  if(!cockpitRows().some(d=>d.id===cockpitSelected))cockpitSelected='';
  renderCockpit(true);
  $('#cockpit-category').focus({preventScroll:true});
 });
 const workspacePersonLabels={all:'当前科室人员',on_duty:'目前在岗',off_duty:'其中脱岗'};
 function peopleHTML(d,selection){
   const ids=new Set(selection.ids),rows=items('people').filter(p=>ids.has(p.id)),grades=gradeCounts(rows);
  const elsewhere=items('people').filter(p=>isEmployed(p)&&departmentContains(d.id,p.department)&&!departmentContains(d.id,p.current_department));
   return `<div class="workspace-section-heading"><div><h3>${workspacePersonLabels[scope]} · ${selection.count} 人</h3><p>在岗按脱岗登记统计。</p></div><div class="row-actions"><button class="quiet small" data-workspace-related="flow">本科人员流向</button><button class="quiet small" data-workspace-related="people">＋ 新增人员</button></div></div><div class="grade-summary">${Object.entries(grades).map(([g,n])=>`<span>${g} <strong>${n}</strong></span>`).join('')}</div><div id="workspace-members">${rows.map(p=>`<div class="activity member-record"><div>${ref('people',p.id)} <span class="small">${esc(p.title||p.grade||'职称待补充')} · ${esc(p.position)}</span> ${p.status==='退休返聘'?badge('退休返聘'):''} ${p.rotation_label?badge(p.rotation_label,'amber'):''} ${personActivityBadges(p)}</div><button class="quiet small" data-workspace-related="people" data-id="${esc(p.id)}">在人员档案维护</button></div>`).join('')||'<p class="workspace-empty">该范围暂无人员</p>'}</div>${elsewhere.length?`<details class="workspace-elsewhere"><summary>正式归属本科、当前在其他科室 · ${elsewhere.length} 人</summary>${elsewhere.map(p=>`<p>${ref('people',p.id)} 当前在 ${ref('departments',p.current_department)}</p>`).join('')}</details>`:''}`;
 }
 function bedsHTML(d,selection){
   const groups=departmentBedGroups(d.id,state,selection.group_keys);
   return `<div class="workspace-section-heading"><h3>开放床位分布</h3><strong id="workspace-bed-total">${selection.count} 张</strong></div>${groups.map(g=>{
    const quantityMode=g.mode==='数量台账';
    const difference=g.count-g.detail;
    const reconciliation=quantityMode&&difference?badge(difference>0?`床号待补齐 ${difference} 张`:`明细多于数量台账 ${-difference} 张`,'amber'):'';
    return `<section class="workspace-ward">
     <div class="workspace-ward-heading">
      <div class="workspace-ward-main">
       <div class="workspace-ward-title">${ref('wards',g.ward.id)} <span class="ward-owner">床位归属：${esc(departmentPath(g.department))}</span><strong>${g.count} 张</strong> ${badge(g.mode,'gray')} ${reconciliation}</div>
       <p>${esc(g.ward.building)} / ${esc(g.ward.floor)}</p>
      </div>
      <button class="quiet small" data-bed-maintain="${quantityMode?'allocations':'beds'}" data-ward="${esc(g.ward.id)}" data-department="${esc(g.department)}" data-return-scope="${esc(d.id)}">调整分配</button>
     </div>
     <details class="workspace-ward-details"${g.beds.length?' data-has-beds':''}>
      <summary>床号明细 <small>已录 ${g.detail} 张</small></summary>
      <div class="calendar-row workspace-bed-numbers">${g.beds.map(b=>`<span class="bed-number">${ref('beds',b.id)}<small>${esc(b.room)}</small></span>`).join('')||'<p class="workspace-empty">尚未录入具体床号</p>'}</div>
     </details>
    </section>`;
   }).join('')||'<p class="workspace-empty">暂无床位分配 · 0 张</p>'}`;
 }
 const workspaceLocations=d=>[...(d.inpatient_locations||[]),d.locations].filter(Boolean).join('；')||'尚未填写';
 function paneHTML(d,personSelections,bedSelection){
   if(tab==='people')return peopleHTML(d,personSelections[scope]);
   if(tab==='beds')return bedsHTML(d,bedSelection);
  if(tab==='contacts'){
   const rows=sortContacts(activeContacts().filter(c=>departmentContains(d.id,c.department)));
    return `<div class="workspace-section-heading"><h3>科室联系方式</h3><button class="quiet small" data-workspace-related="contacts">在院内通讯录打开</button></div>${rows.map(contactHTML).join('')||'<p class="workspace-empty">暂无启用的联系方式。</p>'}`;
  }
   return `<div class="workspace-section-heading"><h3>科室资料与历史</h3><button class="quiet small" data-workspace-history>打开资料与历史</button></div><dl class="workspace-basic"><div><dt>类别</dt><dd>${esc(d.category)}</dd></div><div><dt>负责人</dt><dd>${ref('people',d.director)}</dd></div><div><dt>位置</dt><dd>${esc(workspaceLocations(d))}</dd></div><div><dt>备注</dt><dd>${esc(d.notes||'—')}</dd></div></dl>`;
 }
 function selectedHTML(){
  const d=department();
  if(!d)return `<section class="panel"><div class="panel-body">${empty('暂无启用科室','本日期尚无启用科室。可切换查看日期，或先在科室管理中维护科室。','<button data-go="data/departments">维护科室</button>')}</div></section>`;
   const metrics=state.medical_metrics.departments.by_id[d.id];
   const personSelections={all:metrics.members,on_duty:metrics.on_duty,off_duty:metrics.off_duty};
   const hierarchy=d.parent?`二级科室 · 上级 ${esc(name('departments',d.parent))}`:d.child_department_count?`一级科室 · 含下级汇总 · 直属 ${metrics.direct_members.count} 人`:'一级科室';
   return `<section class="panel workspace-department-card" aria-labelledby="workspace-title">
    <header class="workspace-department-heading">
     <div class="workspace-department-title"><h2 id="workspace-title">${esc(d.name)}</h2>${badge(d.category)}<small id="directory-context" role="status" hidden></small></div>
     <button class="small" data-edit="departments" data-id="${esc(d.id)}">维护 ${esc(d.name)} 资料</button>
     <div class="workspace-department-facts"><p>${departmentLeaderHTML(d)}</p><p>位置：${esc(workspaceLocations(d))}</p></div>
     <div class="workspace-department-context"><span>${hierarchy}</span><span>查看日期 <time datetime="${esc(state.date)}">${esc(state.date)}</time></span><span>当前轮转 ${metrics.rotating.count} 人</span><span>到期待处理 ${metrics.pending_rotation.count} 人</span></div>
    </header>
    <div class="workspace-member-summary metric-strip" role="group" aria-label="科室统计，打开明细">${Object.entries(workspacePersonLabels).map(([key,label])=>`<button data-workspace-scope="${key}" aria-controls="workspace-pane" aria-pressed="${tab==='people'&&scope===key}"><span>${label}</span><strong class="${personSelections[key].count===0?'is-zero':''}">${personSelections[key].count}<small> 人</small></strong></button>`).join('')}<button data-workspace-tab="beds" aria-controls="workspace-pane" aria-pressed="${tab==='beds'}"><span>开放床位</span><strong class="${metrics.beds.count===0?'is-zero':''}">${metrics.beds.count}<small> 张</small></strong></button></div>
    <nav class="workspace-tabs" aria-label="科室资料分区">${[['people','人员概况'],['beds','病区与床位'],['contacts','联系方式'],['archive','资料与历史']].map(([key,label])=>`<button data-workspace-tab="${key}" aria-controls="workspace-pane" aria-pressed="${tab===key}" class="${tab===key?'active':''}">${label}</button>`).join('')}</nav>
    <div id="workspace-pane" class="panel-body workspace-pane">${paneHTML(d,personSelections,metrics.beds)}</div>
   </section>`;
 }
 function markDirectoryContext(){
  const hint=$('#directory-context'),row=department();
  if(!hint||!row)return;
  hint.hidden=!directoryQuery||directoryMatch(row);
  hint.textContent=hint.hidden?'':'仍在查看 '+row.name;
 }
 function renderSelected(focusSelector){
  $('#workspace-department').innerHTML=selectedHTML();markDirectoryContext();
  for(const b of $$('[data-workspace-department]')){const active=b.dataset.workspaceDepartment===selectedDepartment;b.classList.toggle('active',active);b.setAttribute('aria-pressed',String(active));}
  $('#department-picker').value=selectedDepartment;
  if(focusSelector)$(focusSelector)?.focus({preventScroll:true});
 }
 function renderDepartments(){
   const rows=enabledDepartments();
   if(!rows.some(d=>d.id===selectedDepartment)){
    selectedDepartment=rows.find(d=>!d.parent)?.id||'';
    expandedDirectory=null;
    scope='all';
   }
   if(expandedDirectory===null)expandedDirectory=rows.find(d=>d.id===selectedDepartment)?.parent||selectedDepartment;
  $('#actions').innerHTML='';
   $('#content').innerHTML=`<div class="workspace-layout">
    <aside id="department-directory" class="workspace-directory panel">
     <div class="workspace-directory-heading"><h2>业务科室目录</h2><span>${rows.filter(d=>!d.parent).length} 个一级 · ${rows.filter(d=>d.parent).length} 个二级</span></div>
     <div class="workspace-directory-compact">
      <label class="workspace-mobile-picker"><span class="sr-only">选择科室</span><select id="department-picker">${directoryPicker(rows)}</select></label>
      <button type="button" class="quiet small" data-workspace-directory-toggle aria-expanded="false" aria-controls="department-directory-body">展开目录</button>
     </div>
     <div id="department-directory-body" class="workspace-directory-body">
      <label class="workspace-directory-search"><span class="sr-only">搜索科室目录</span><input id="department-search" placeholder="搜索科室名称或别名" value="${esc(directoryQuery)}"></label>
      <div id="department-directory-list">${directoryHTML()}</div>
      <div class="workspace-directory-footer"><button class="quiet small" data-go="departments/list">业务科室列表</button><button class="quiet small" data-go="data/departments">维护科室</button></div>
     </div>
    </aside>
    <div class="workspace-main"><div id="workspace-department" aria-live="polite">${selectedHTML()}</div><div class="workspace-recent"><details class="panel"><summary>全院近期维护</summary><div class="panel-body" id="recent">正在读取…</div></details><button class="quiet small" data-review-leaders>负责人核对</button></div></div>
   </div>`;

  markDirectoryContext();
  $('#department-search').onkeydown=event=>{
   if(event.key!=='Enter'||event.isComposing||event.keyCode===229||!directoryQuery)return;
   const filtered=enabledDepartments().filter(directoryMatch);
   const first=filtered.find(d=>d.name===directoryQuery)||filtered[0];
   if(first)$$('[data-workspace-department]').find(b=>b.dataset.workspaceDepartment===first.id)?.click();
  };
  const sequence=++renderSequence,at=state.date;
  api('/api/history').then(history=>{
   if(sequence!==renderSequence||page!=='departments'||state.date!==at||!$('#recent'))return;
   $('#recent').innerHTML=history.filter(h=>h.effective<=at).slice(0,6).map(r=>`<div class="activity"><span class="activity-dot"></span><div><strong>${esc(schemas[r.entity].label)} · ${esc(r.payload.name||r.payload.number||name('people',r.payload.person)||'维护记录')}</strong><small>生效 ${r.effective} · ${esc(r.reason)}</small></div></div>`).join('')||'<p class="small">本查看日期尚无维护记录。</p>';
  }).catch(e=>{if(sequence===renderSequence&&page==='departments')toast(e.message);});
 }
 function renderTools(){
  const search=$('.quick-search');
  if(!$('#global-search')){
   $('#global-control').innerHTML=searchControlHTML('global-search',globalQuery,'搜索科室、人员、床号或联系方式','');
   $('#global-search').setAttribute('aria-keyshortcuts','/');
  }
  search.hidden=false;
  $('[data-cockpit-contacts]').hidden=false;
  if(searchDate!==state.date){searchDate=state.date;searchCounts={};contactLimit=10;}
  const historic=state.date!==today();
  $('#global-search').placeholder=(historic?state.date+' · ':'')+'查人员、科室、床号或联系方式…';
  $('.search-results-title').textContent=historic?'搜索结果 · '+state.date:'搜索结果';
  renderSearch();
  renderContacts();
 }
 function clearTools(){
  globalQuery=contactQuery=directoryQuery=searchDate='';
  searchCounts={};searchResultsOpen=false;
  for(const selector of ['#global-results','#global-control','#quick-contacts-dialog'])$(selector)?.replaceChildren();
 }
 function render(){
  $('#page-title').ariaDescription='';$('#breadcrumb').textContent='';
  const modes=[['staff','人员状态'],['grades','职称结构'],['beds','床位分布'],['table','表格']];
  $('#content').innerHTML=`${statHTML()}
   <div class="overview-columns cockpit-principal">
    <section class="panel overview-departments">
     <div class="panel-head dashboard-card-header">
      <h3>科室概况</h3>
      <div class="cockpit-modes" role="group" aria-label="科室概况展示方式">
       ${modes.map(([mode,label])=>`<button type="button" class="quiet small" data-cockpit-mode="${mode}" aria-pressed="${cockpitMode===mode}" aria-controls="cockpit-chart">${label}</button>`).join('')}
      </div>
     </div>
     <div id="cockpit-chart"></div>
    </section>
    <aside id="cockpit-selection" class="panel" aria-live="polite"></aside>
   </div>${cockpitSecondaryHTML()}`;
  // Reserve the same digit width for every rank, including after a personnel change.
  const digits=String(items('people').length).length;
  for(const button of $$('.cockpit-grade-stat'))button.style.setProperty('--grade-digits',String(digits));
  renderCockpit();
  showPlanNotice();
 }
 document.addEventListener('click',event=>{
  const b=event.target.closest('[data-overview-people]');if(!b)return;
  const d=find('departments',b.dataset.department);if(!d)return;
  const mode=b.dataset.overviewPeople;
  if(mode==='off_duty'){showOffDuty(d.id);return;}
  const labels={all:'当前科室人数',on_duty:'目前在岗',study:'外出进修',rotation:'当前轮转',beds:'开放床位'};
  if(mode==='beds'){
   const groups=departmentBedGroups(d.id);
   utility(d.name+' · 开放床位',`<p>查看日期：${esc(state.date)} · ${d.bed_count} 张</p><p class="small">按病区统计依据汇总，数量台账与明细不重复相加。</p>${groups.map(g=>`<section class="bed-ward"><h3>${esc(g.ward.building)} · ${esc(g.ward.floor)} · ${esc(g.ward.name)}</h3><p class="small">床位归属：${esc(departmentPath(g.department))}</p><p>${g.count} 张 · ${esc(g.mode)} · 已录床号 ${g.detail} 张</p>${g.mode==='数量台账'&&g.count!==g.detail?'<p class="small">床号明细尚未与数量台账一致，以下仅列已登记床号。</p>':''}<div class="calendar-row">${g.beds.map(b=>`<span class="bed-number">${ref('beds',b.id)}</span>`).join('')||'<p>暂无床号明细</p>'}</div></section>`).join('')||'<p>暂无开放床位</p>'}`);
   return;
  }
  const scope=state.medical_metrics.departments.by_id[d.id];
  const rows=selectedPeople(scope[{all:'members',on_duty:'on_duty',study:'study',rotation:'rotating'}[mode]]);
  const notes={all:'当前在本科室的在职人员，包含当前轮转人员。',on_duty:'当前科室人员扣除已登记脱岗人员，不代表当天考勤。',study:'正式归属本科、登记进修且脱岗，包含到期尚未确认返回的人员；按人去重。',rotation:'当前有效轮转阶段在本科，不含到期待处理。'};
  utility(d.name+' · '+labels[mode],`<p>查看日期：${esc(state.date)} · ${rows.length} 人</p><p class="small">${notes[mode]}</p>${rows.map(p=>`<div class="activity"><strong>${esc(p.name)}</strong><span>${esc(p.employee_no)}</span><span>${esc(p.title||p.grade||'')} ${esc(p.position||'')}</span><button class="link" data-detail="people" data-id="${esc(p.id)}">人员详情</button></div>`).join('')||'<p>暂无人员</p>'}`);
 });
 document.addEventListener('click',event=>{const b=event.target.closest('[data-overview-department]');if(b){selectedDepartment=b.dataset.overviewDepartment;expandedDirectory=find('departments',selectedDepartment)?.parent||selectedDepartment;scope='all';go('departments');}});
 document.addEventListener('click',async event=>{
  const b=event.target.closest('[data-workspace-department],[data-workspace-tab],[data-workspace-scope],[data-workspace-history]');if(!b)return;
  try{
   if(b.dataset.workspaceDepartment){selectedDepartment=b.dataset.workspaceDepartment;expandedDirectory=find('departments',selectedDepartment)?.parent||selectedDepartment;scope='all';$('#department-directory-list').innerHTML=directoryHTML();renderSelected();$$('[data-workspace-department]').find(node=>node.dataset.workspaceDepartment===selectedDepartment)?.focus();}
    else if(b.dataset.workspaceTab){
     tab=b.dataset.workspaceTab;
     const group=b.closest('.workspace-member-summary')?'.workspace-member-summary':'.workspace-tabs';
     renderSelected(`${group} [data-workspace-tab="${tab}"]`);
     if(tab==='beds'){
      const firstWard=$('#workspace-pane .workspace-ward-details[data-has-beds]');
      if(firstWard)firstWard.open=true;
     }
    }
   else if(b.dataset.workspaceScope){scope=b.dataset.workspaceScope;tab='people';renderSelected(`[data-workspace-scope="${scope}"]`);}
   else if(b.hasAttribute('data-workspace-history'))await detail('departments',selectedDepartment,{initialTab:'archive'});
  }catch(e){toast(e.message);}
 });
 function updateSearchInput(target){
  if(['global-search','quick-contact-search'].includes(target.id)){const clear=$(`[data-clear-search="${target.id}"]`);if(clear)clear.hidden=!target.value;}
  if(target.id==='quick-contact-search'){contactQuery=target.value.trim();contactLimit=10;renderContacts();}
  if(target.id==='global-search'){globalQuery=target.value;searchCounts={};searchResultsOpen=Boolean(globalQuery.trim());renderSearch();$('#global-results').scrollTop=0;}
 }
 document.addEventListener('compositionstart',event=>{if(['quick-contact-search','global-search'].includes(event.target.id))event.target.dataset.composing='true';});
 document.addEventListener('compositionend',event=>{delete event.target.dataset.composing;updateSearchInput(event.target);});
 document.addEventListener('input',event=>{
  if(event.target.id==='department-search'){directoryQuery=event.target.value.trim();$('#department-directory-list').innerHTML=directoryHTML();markDirectoryContext();}
  if(!event.isComposing&&!event.target.dataset.composing)updateSearchInput(event.target);
 });
 document.addEventListener('change',event=>{if(event.target.id==='search-include-inactive'){searchCounts={};renderSearch();$('#global-results').scrollTop=0;}});
 document.addEventListener('click',event=>{
  const clear=event.target.closest('[data-clear-search]');
  if(clear){const input=$('#'+clear.dataset.clearSearch);input.value='';delete input.dataset.composing;updateSearchInput(input);input.focus();return;}
  const more=event.target.closest('[data-search-more],[data-quick-more]');if(!more)return;
  if(more.hasAttribute('data-search-more')){const key=more.dataset.searchMore,firstNew=searchCounts[key]||5;searchCounts[key]=firstNew+10;renderSearch();const group=$(`[data-search-group="${key}"]`);(group.querySelectorAll('.search-result')[firstNew]?.querySelector('[data-detail]')||group.querySelector('h4')).focus();}
  else{const firstNew=contactLimit;contactLimit+=10;renderContacts();$('#quick-contact-list').querySelectorAll('.quick-contact-name')[firstNew]?.focus();}
 });
 document.addEventListener('pointerdown',event=>{if(searchResultsOpen&&!event.target.closest('.quick-search'))closeSearchResults();});
 document.addEventListener('focusin',event=>{if(event.target.id==='global-search')setSearchResultsOpen(true);else if(searchResultsOpen&&!event.target.closest('.quick-search'))closeSearchResults();});
 document.addEventListener('click',event=>{
  if(event.target.id==='global-search')setSearchResultsOpen(true);
  const chosen=event.target.closest('#global-results [data-detail]');
  if(chosen){searchReturn=chosen;closeSearchResults();}
  if(event.target.closest('[data-search-results-close]'))closeSearchResults(true);
 });
 document.addEventListener('keydown',event=>{
  if(event.isComposing||event.defaultPrevented||event.metaKey||event.altKey||event.ctrlKey||
     document.querySelector('dialog[open]')||document.body.classList.contains('cockpit-menu-open'))return;
  const input=$('#global-search');
  if(!input)return;
  if(event.key==='/'&&!event.target.closest('input,select,textarea,[contenteditable]')){
   event.preventDefault();input.focus();input.select();return;
  }
  if(event.key==='Escape'&&searchResultsOpen){event.preventDefault();closeSearchResults(true);return;}
  if(!event.target.closest('.quick-search')||!globalQuery.trim())return;
  const results=$$('#global-results .search-result [data-detail]');
  if(event.target===input&&event.key==='Enter'&&results.length){
   event.preventDefault();results[0].click();return;
  }
  if(!['ArrowDown','ArrowUp'].includes(event.key))return;
  if(event.target!==input&&!results.includes(event.target))return;
  event.preventDefault();
  setSearchResultsOpen(true);
  const i=results.indexOf(event.target);
  const index=event.key==='ArrowDown'?i+1:i<0?results.length-1:i-1;
  (results[index]||input).focus();
 });
 document.getElementById('detail').addEventListener('close',()=>{
  if(searchReturn?.isConnected&&!workstationLocked){
   setSearchResultsOpen(true);
   searchReturn.focus({preventScroll:true});
  }
  searchReturn=null;
 });
 window.addEventListener('resize',sizeSearchResults);
 window.addEventListener('scroll',sizeSearchResults,{passive:true});
 window.visualViewport?.addEventListener('resize',sizeSearchResults);
 window.visualViewport?.addEventListener('scroll',sizeSearchResults);
 document.addEventListener('change',event=>{if(event.target.id==='department-picker'){selectedDepartment=event.target.value;expandedDirectory=find('departments',selectedDepartment)?.parent||selectedDepartment;scope='all';$('#department-directory-list').innerHTML=directoryHTML();renderSelected();}});
 function openDepartment(id){selectedDepartment=id;expandedDirectory=find('departments',id)?.parent||id;tab='beds';scope='all';go('departments');}
 function rememberRelatedPage(route,focus,filterDepartment='',personEditor=null){
   relatedPosition={route:'#'+route,id:selectedDepartment,name:name('departments',selectedDepartment),date:state.date,
    focus,filterDepartment,personEditor,scrollTop:window.scrollY,directoryTop:$('#department-directory-list').scrollTop,
    directoryOpen:$('#department-directory-body').classList.contains('is-expanded')};
 }
 function openRelated(button){
   const kind=button.dataset.workspaceRelated,isPeople=kind==='people',route=isPeople?'data/people':kind==='flow'?'people/flow':'contacts';
   const id=button.dataset.id||'';
   const focus=`[data-workspace-related="${kind}"]${id?`[data-id="${CSS.escape(id)}"]`:':not([data-id])'}`;
   rememberRelatedPage(route,focus,selectedDepartment,isPeople?{id}:null);
   go(route);
 }
 function relatedPage(){
  if(!relatedPosition)return null;
  if(relatedPosition.route===location.hash)return relatedPosition;
  const personnel=hash=>resolveWorkspace(hash).section==='people';
  return personnel(relatedPosition.route)&&personnel(location.hash)?relatedPosition:null;
 }
 async function returnToDepartment(id){
   const origin=relatedPage();
   if(origin?.id!==id){openDepartment(id);return;}
   if(origin.date!==state.date){
    $('#asof').value=origin.date;
    await refresh();
    if(relatedPage()!==origin||state.date!==origin.date)return;
   }
   returnPosition=origin;
   go('departments');
 }
 function clearRelatedPage(){
  if(!relatedPosition)return;
  relatedPosition=null;
  returnPosition=null;
  Object.assign(flowState,{mode:'person',department:'',term:'',range:'current'});
 }
 function overviewState(){
  return {mode:cockpitMode,selection:cockpitSelected,category:cockpitCategory,sorted:cockpitSorted,expanded:[...expandedOverview]};
 }
 function applyOverviewState(view){
  cockpitMode=view.mode;
  cockpitSelected=view.selection;
  cockpitCategory=view.category;
  cockpitSorted=view.sorted;
  expandedOverview.clear();
  for(const id of view.expanded)expandedOverview.add(id);
 }
 function afterNavigation(){
   const related=relatedPage(),position=returnPosition;
   if(!related)clearRelatedPage();
   returnPosition=null;
   if(position&&$('#workspace-department')){
    setDirectoryExpanded(position.directoryOpen);
    $('#department-directory-list').scrollTop=position.directoryTop;
    window.scrollTo(0,position.scrollTop);
    const trigger=$(`#workspace-department ${position.focus}`);
    (trigger||$('#main-content')).focus({preventScroll:true});
    if(trigger)revealWorkspaceFocus(trigger);
    return;
   }
   if(!document.querySelector('dialog[open]'))$('#main-content').focus({preventScroll:true});
   if(!related)return;
   window.scrollTo(0,0);
   if(page==='contacts')$('[data-contact-kind=""][aria-pressed="false"]')?.click();
   if(related.personEditor){
    const {id}=related.personEditor;
    related.personEditor=null;
    $('[data-return-department]')?.focus({preventScroll:true});
    openEditor('people',id||null,id?{}:{department:related.id}).catch(error=>toast(error.message));
   }
 }
 return {render,renderTools,clearTools,detachChart,renderDepartments,openRelated,rememberRelatedPage,relatedPage,clearRelatedPage,returnToDepartment,afterNavigation,overviewState,applyOverviewState};
})();

// Existing application and business workflows.
'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
// Preserve the current scroll position whenever the focused control clears both toolbars.
function revealWorkspaceFocus(target,bar,group){
 const sticky=bar&&getComputedStyle(bar).position==='sticky'?bar.getBoundingClientRect().height:0;
 const top=$('.topbar').getBoundingClientRect().bottom+sticky+8,bottom=innerHeight-8;
 const row=group?.getBoundingClientRect();
 const rect=row&&row.height<=bottom-top?row:target.getBoundingClientRect();
 if(rect.top<top||rect.height>bottom-top)window.scrollBy(0,rect.top-top);
 else if(rect.bottom>bottom)window.scrollBy(0,rect.bottom-bottom);
}
$('.skip-link').addEventListener('click',event=>{event.preventDefault();$('#main-content').focus();});
// Text and quoted HTML attributes only; URLs and CSS selectors use their own encoders.
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const today=()=>{const d=new Date();return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;};
let contactsUI;
let schemas={},token='',state={data:{}},page='dashboard',query='',filter='',editorDirty=false,editEntity='',editId='',visibleRows=[],selected=new Set();
let workspaces,confirmExit,backupUI;
function navigationIcon(key){const paths={office:'<rect x="5" y="4" width="14" height="17" rx="2"/><rect x="9" y="2" width="6" height="4" rx="1"/><path d="m8 11 1 1 2-2m2 1h3m-8 6 1 1 2-2m2 1h3"/>',dashboard:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',departments:'<path d="M4 21V3h16v18M2 21h20M9 21v-6h6v6M8 7h1m6 0h1M8 11h1m6 0h1"/>',beds:'<path d="M3 21V5m18 16V11H3m0 6h18M7 11V7h4v4m2 0V7h5v4"/>',rotations:'<path d="M3 8h15l-4-4m7 12H6l4 4M3 8v6m18 2v-6"/>',contacts:'<path d="m7 3 3 5-3 3c1.5 3 3 4.5 6 6l3-3 5 3-1 4C10 23 1 14 3 4l4-1Z"/>',data:'<path d="m9 3-1 3-3 1-2 4 2 2v3l4 3h3l2 2 4-2 1-3 3-1v-5l-3-1-1-3-4-2-2 1H9Z"/><circle cx="12" cy="12" r="3"/>'};return `<svg viewBox="0 0 24 24" aria-hidden="true">${paths[key]||paths.dashboard}</svg>`;}
const UNASSIGNED='__unassigned__',MOBILE='__mobile__';
let bedTab='beds',dataTab='exchange',activityMode='',activityKind='',activityState='',statusFilter='',gradeFilter='',sortKey='',sortAsc=true;
let bedQuery='';
let renderedRoute=null,rotationCurrent=false,personnelTab='';
const entity=()=>page==='beds'?(bedTab==='config'?'buildings':bedTab):page==='data'?dataTab:rotationCurrent?'people':page;
const bedLedgerLabels={wards:'病区管理',beds:'床位明细',allocations:'初始数量台账'};
function isBedLedger(){return page==='beds'&&Object.hasOwn(bedLedgerLabels,bedTab)&&renderedRoute!=='#beds/workspace';}
function usesBedDrawer(entity){
 if(page==='beds'&&bedTab==='config')return entity==='buildings'||entity==='settings'||entity==='wards';
 return isBedLedger()&&Object.hasOwn(bedLedgerLabels,entity);
}
let workstationLocked=false;
const workstationRequests=new AbortController();
const toastBox=$('#toast');
let toastTimer;
function hideToast(){
 toastBox.classList.add('hidden');
 if(toastBox.parentElement!==document.body)document.body.append(toastBox);
}
function releaseInlineToast(){
 if(toastBox.parentElement!==document.body)hideToast();
}
function toast(msg,before=null){
 if(workstationLocked)return;
 const box=toastBox;
 releaseInlineToast();
 if(before)before.before(box);
 box.textContent=msg;
 box.classList.toggle('toast-brief',box.textContent.length<=12);
 box.classList.remove('hidden');
 clearTimeout(toastTimer);
 toastTimer=setTimeout(hideToast,4000);
}
// 行或抽屉随数据重绘，保存回执也随之移除，不浮在下一次操作上方。
function saveReceipt(anchor,position,message){
 if(workstationLocked)return;
 if(!anchor)return toast(message);
 hideToast();
 const receipt=document.createElement('span');
 receipt.className='subtext';
 receipt.setAttribute('role','status');
 anchor.insertAdjacentElement(position,receipt);
 receipt.textContent=message;
}
let appDialogStack=[];
const registeredDialogs=new WeakSet();
function topAppDialog(){appDialogStack=appDialogStack.filter(d=>d.open);return appDialogStack[appDialogStack.length-1];}
function showAppDialog(dialog){
 if(!registeredDialogs.has(dialog)){
  registeredDialogs.add(dialog);
  dialog.addEventListener('cancel',event=>{event.preventDefault();requestDialogDismiss(dialog);});
 }
 if(!dialog.open)dialog.showModal();
 appDialogStack=appDialogStack.filter(d=>d.open&&d!==dialog);appDialogStack.push(dialog);
 placeSessionWarning();
}
function requestDialogDismiss(dialog){
 if(!dialog?.open||dialog!==topAppDialog()||dialog.appPending)return;
 if(['editor','edit-confirm'].includes(dialog.id)&&editorContext?.busy)return;
 if(dialog.id==='edit-confirm'||dialog.id==='editor'&&editorContext?.reviewDialog){
  clearEditorPreview();
  if(editorContext?.plan)showAppDialog($('#editor'));
  $('#editor button[type=submit]').focus();return;
 }
 const dirty=dialog.id==='editor'?editorDirty:dialog.id==='utility'&&dialog.appDirty;
 if(dirty&&!confirm('有未保存的内容，确定放弃？'))return;
 if(dialog.id==='utility'&&planFlow){
  if(['choose','read-error'].includes(planFlow.step))backToPlanList(planFlow);
  else leavePlanList();
  return;
 }
 if(dialog.id==='editor'&&editorContext?.plan){backToPlanList(editorContext.plan);return;}
 if(dialog.id==='editor'){clearEditorPreview();editorDirty=false;++editorSequence;}
 if(dialog.id==='detail')++detailSequence;
 dialog.appDirty=false;dialog.close();
 if(dialog.id==='utility')finishUtilityClose();
 if(dialog.id==='editor')restoreLedgerDetail(editorContext);
 if(dialog.id==='detail')focusLedgerOpener(dialog);
}
async function keepUtilityOpen(work){
 const dialog=topAppDialog()?.id==='utility'?topAppDialog():null;
 if(dialog){dialog.appPending=(dialog.appPending||0)+1;dialog.setAttribute('aria-busy','true');}
 try{return await work();}finally{if(dialog){dialog.appPending--;if(!dialog.appPending)dialog.removeAttribute('aria-busy');}}
}
async function apiResponse(path,body,signal=workstationRequests.signal){
 if(workstationLocked)throw Error('请重新登录');
 const response=await fetch(path,{...(body?{method:'POST',headers:{'Content-Type':'application/json','X-App-Token':token},body:JSON.stringify(body)}:{}),signal});
 if(response.status===401){lockWorkstation();throw Error('请重新登录');}
 return response;
}
function api(path,body){return keepUtilityOpen(()=>requestJSON(path,body));}
async function requestJSON(path,body){
 const r=await apiResponse(path,body);
 let data;try{data=JSON.parse(await r.text());}catch(e){throw Error(body?'未收到完整操作结果，请先刷新核对，避免重复提交。':'未收到完整资料，请点击 Reload 后重试。');}
 if(workstationLocked)throw Error('请重新登录');
 if(!r.ok)throw Object.assign(Error(data.error||'请求失败'),{status:r.status});return data;
}
async function downloadExcel(path,body,filename){
 const {ids,...options}=body;
 const getPath=path+'?'+new URLSearchParams({...options,ids:ids.join(',')});
 // Keep short worksheet URLs compatible and send large or comma-containing IDs intact.
 const useGet=getPath.length<=8000&&ids.every(id=>!id.includes(','));
 const response=useGet?await apiResponse(getPath):await apiResponse(path,body);
 if(!response.ok){
  const error=await response.json().catch(()=>null);
  throw Error(error?.error||'导出失败，请重试');
 }
 const file=await response.blob();
 if(workstationLocked)throw Error('请重新登录');
 const url=URL.createObjectURL(file),link=document.createElement('a');
 link.href=url;link.download=filename;link.click();
 setTimeout(()=>URL.revokeObjectURL(url),1000);
}
const items=k=>state.data[k]||[];
const find=(k,id)=>items(k).find(r=>r.id===id);
function name(k,id){if(k==='departments'&&id===MOBILE)return '机动床位';if(k==='departments'&&id===UNASSIGNED)return '未定科';const r=find(k,id);return r?(r.name||r.number):'—';}
function ref(k,id){if(k==='departments'&&id===MOBILE)return badge('机动床位','amber');if(k==='departments'&&id===UNASSIGNED)return badge('未定科','amber');return id&&find(k,id)?`<button class="link" data-detail="${k}" data-id="${esc(id)}">${k==='beds'?esc(find('wards',find('beds',id)?.ward)?.building||'')+' · ':''}${esc(k==='departments'?departmentPath(id):name(k,id))}</button>`:'—';}
function badge(text,kind=''){return `<span class="badge ${kind}">${esc(text)}</span>`;}
function statusBadge(r){return (r.status==='退休返聘'?badge('退休返聘'):'')+(r.status==='退休返聘'&&!r.rotation_label?'':badge(r.rotation_label||r.status,r.rotation_label?'amber':(['停用','离职','退休','取消'].includes(r.status)?'gray':'')));}
function empty(title,desc,action=''){return `<div class="empty"><div class="empty-icon" aria-hidden="true"><svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V2h6v2M9 10h6m-6 4h5"/></svg></div><h3>${esc(title)}</h3><p>${esc(desc)}</p>${action}</div>`;}
function buttonNew(k,label){return `<button class="primary" data-new="${k}">＋ ${label||'新增'+schemas[k].label}</button>`;}
let refreshSequence=0;
async function refresh(){
 const dateField=$('#asof'),at=dateField.value,sequence=++refreshSequence;
 const isCurrent=()=>sequence===refreshSequence&&dateField.value===at;
 let next;
 try{next=await api('/api/state?date='+encodeURIComponent(at));}
 catch(error){
  if(!isCurrent())return;
  if(state.date)dateField.value=state.date;
  throw error;
 }
 if(!isCurrent())return;
 if(state.date!==next.date){selected.clear();listPage=1;}
 state=next;refreshNotice();render();
 if($('#utility').open&&$('#away-people')){const departmentId=$('#away-people').dataset.department,kind=$('[data-away-kind][aria-pressed="true"]')?.dataset.awayKind||'',focused=document.activeElement?.dataset.awayKind;showOffDuty(departmentId,kind);if(focused!==undefined)($$('[data-away-kind]').find(b=>b.dataset.awayKind===focused)||$('[data-away-kind]'))?.focus({preventScroll:true});}else if($('#utility').open&&$('#on-duty-rotation-list'))showOnDutyRotations();const d=$('#detail');if(d.open&&d.dataset.entity){if(find(d.dataset.entity,d.dataset.id))await detail(d.dataset.entity,d.dataset.id);else d.close();}}
function go(k){const target=k==='people'?'data/people':k;if(location.hash==='#'+target)render();else location.hash=target;}
let startupError='';
function resolveWorkspace(hash){return workspaces.resolve(hash);}
function selectSection(section){
 for(const link of $$('#nav a')){
  const active=link.dataset.section===section;
  link.classList.toggle('active',active);
  if(active)link.setAttribute('aria-current','page');
  else link.removeAttribute('aria-current');
 }
}
const compactNav=matchMedia('(max-width: 900px)');
function setNavigationOpen(open,returnFocus=false){
 const trigger=$('[data-cockpit-menu]');
 open=open&&compactNav.matches;
 document.body.classList.toggle('cockpit-menu-open',open);
 trigger.setAttribute('aria-expanded',String(open));
 $('.workspace').inert=open;
 $('.skip-link').inert=open;
 if(open)$('#nav [aria-current]')?.focus();
 else if(returnFocus)trigger.focus();
}
compactNav.addEventListener('change',()=>setNavigationOpen(false));
document.addEventListener('keydown',event=>{
 if(event.key==='Escape'&&document.body.classList.contains('cockpit-menu-open')){
  event.preventDefault();
  setNavigationOpen(false,true);
 }
});
$('#sidebar').addEventListener('keydown',event=>{
 if(event.altKey||event.ctrlKey||event.metaKey||event.shiftKey||!event.target.closest('#nav a'))return;
 const links=$$('#nav a'),index=links.indexOf(event.target.closest('a'));
 const next={ArrowDown:(index+1)%links.length,ArrowUp:(index-1+links.length)%links.length,Home:0,End:links.length-1}[event.key];
 if(typeof next==='number'){event.preventDefault();links[next].focus();}
});
function render(){
 if(workstationLocked)return;
 releaseInlineToast();
 const current=workspaces?.resolve(location.hash);
 if(current){
  ({page,dataTab,personnelTab,rotationCurrent}=current);
  selectSection(current.section);
  $('#page-title').textContent=current.title;
 }
 if(!current||!schemas.departments||!state.stats||startupError){
  $('#breadcrumb').replaceChildren();
  $('#page-title').ariaDescription='';
  $('.top-actions').classList.add('hidden');
  $('#actions').replaceChildren();
  if(startupError){
   $('#content').innerHTML=empty('连接本地服务失败',startupError,'<button type="button" data-retry-startup>重新加载</button>');
   $('[data-retry-startup]').onclick=()=>location.reload();
  }else $('#content').innerHTML='<p class="panel-body" role="status">正在读取本地资料…</p>';
  return;
 }
 const {route,section,title}=current;
 const [bedSection,bedConfigQuery]=route[1]?.split('?')||[];
 bedQuery=page==='beds'?bedConfigQuery||'':'';
 document.body.classList.toggle('maintenance-layout',page==='data');
 document.body.classList.toggle('contacts-layout',page==='contacts');
 document.body.classList.toggle('dashboard-layout',page==='dashboard');
 $('#nav').hidden=false;
 if(page!=='dashboard')departmentWorkspace.detachChart();
 if(renderedRoute!==location.hash&&$('#quick-contacts-dialog')?.open)$('#quick-contacts-dialog').close();
 document.body.classList.toggle('department-layout',page==='departments'&&route[1]!=='list'&&route[1]!=='active');
 if(renderedRoute!==location.hash){
  if(page==='data'&&route[1]==='people'&&['active','on-duty'].includes(route[2]))statusFilter=route[2]==='on-duty'?'目前在岗':'在职';
  if(page==='departments'&&['active','list'].includes(route[1]))statusFilter='启用';
  if(page==='beds'){
   if(bedSection==='config')bedTab='config';
   else bedTab=Object.hasOwn(bedLedgerLabels,bedSection)||bedSection==='summary'?bedSection:'beds';
  }
  renderedRoute=location.hash;
 }
 document.body.classList.toggle('personnel-layout',!!personnelTab&&section!=='training');
 const officePage=page==='office',localDate=today(),currentOnly=current.currentOnly;
 const exportView=section==='data'&&dataTab==='exchange';
 $('.top-actions').classList.toggle('hidden',currentOnly);
 $('.date-label').textContent=exportView?'导出快照日期':'查看日期';
 $('#weekday').textContent='周'+'日一二三四五六'[new Date(state.date+'T12:00:00').getDay()];
 $('#today').hidden=state.date===localDate;
 $('#page-title').ariaDescription=officePage?'当前办公台账 · 今天 '+localDate:current.subtitle;
 $('#breadcrumb').replaceChildren();
 $('#footer-date').textContent=currentOnly?'本机今天 '+localDate:(exportView?'导出快照日期 ':'数据日期 ')+state.date;
 if(rotationCurrent)$('#page-title').ariaDescription='按查看日期列出正在轮转的在职人员，每人一行。';
 const hist=state.date!==localDate;
 $('#historical').classList.toggle('hidden',currentOnly||!hist||exportView);
 $('#historical').textContent=!currentOnly&&hist&&!exportView?`正在查看 ${state.date} 的资料。新增和修改请确认生效日期；轮转计划按本次查看日期计算。${state.earliest&&state.date<state.earliest?' 此日期早于建档基准，无历史记录。':''}`:'';
 $('#actions').replaceChildren();
 departmentWorkspace.renderTools();
 showPlanNotice();
 if(page!=='data'&&workspaces.has(page))loadWorkspace(page);
 else if(personnelTab)renderPersonnel();else if(page==='consultations')ConsultationUI.render();else if(page==='office')OfficeUI.render();else if(page==='dashboard')renderDashboard();else if(page==='departments'&&route[1]!=='list'&&route[1]!=='active')departmentWorkspace.renderDepartments();else if(page==='data')renderData();else if(page==='beds'&&bedSection==='workspace')renderWardWorkspace();else if(page==='beds'&&bedTab==='config'&&new URLSearchParams(bedConfigQuery).get('section')==='approved')renderApprovedBedsConfig();else renderList();
 if(page!=='dashboard'&&overviewOrigin){
  const back=document.createElement('button');
  back.type='button';back.className='link return-overview';back.textContent='← 返回全院总览';
  back.onclick=()=>go('dashboard');
  $('#breadcrumb').append(back);
 }
 OfficeTrip.link();
}
function loadWorkspace(name){
 const route=location.hash,host=$('#content');
 const loading=document.createElement('p');
 loading.className='panel-body';loading.setAttribute('role','status');loading.textContent='正在读取本机台账…';
 host.replaceChildren(loading);
 return workspaces.mount(name,loading,error=>{
  if(workstationLocked||route!==location.hash)return;
  host.innerHTML=empty('页面暂时无法打开',error.message,'<button type="button" data-retry-workspace>重新加载</button>');
  $('[data-retry-workspace]').onclick=render;
 });
}
function renderDashboard(){
 departmentWorkspace.render();
 const entry=document.createElement('button');
 entry.type='button';entry.dataset.go='quality';entry.id='quality-home';
 entry.textContent='病历质控';
 $('#actions').append(entry);
 // 刷新总览时名单可能已经重新打开。后台计数无须占用当前弹窗。
 requestJSON('/api/quality/overview').then(counts=>{
  if(!entry.isConnected||workstationLocked)return;
  const n=counts.check+counts.review+counts.verify;
  if(n)entry.append(' · 待办 '+n);
  entry.title='当前待直抽 '+counts.check+'、待审阅 '+counts.review+'、待复核 '+counts.verify+' 条，含其他月份';
 }).catch(()=>{
  if(!entry.isConnected||workstationLocked)return;
  entry.textContent='病历质控 · 待办数暂不可用';
  entry.title='暂时无法读取待办数，点击进入病历质控重试';
 });
}
// The header always refers to today's selector. Retain only the rows needed by the two lists.
let notice=null,noticeRequest=0,noticeFailed=false,midnightTimer;
function noticeProjection(view){
 const {reminders,overdue}=view.medical_metrics.plans;
 const people=new Map(view.data.people.map(person=>[person.id,person]));
 const activities=new Map(view.data.activities.map(row=>[row.id,row]));
 const rows=new Map(reminders.ids.map(id=>{
  const {name,employee_no}=people.get(id);
  const hint=reminders.reasons[id];
  const details=(hint.overdue||[]).map(key=>{
   const {id,start,end,kind,destination}=activities.get(key);
   return {id,start,end,kind,destination};
  });
  return [id,{name,employee_no,returning:hint.returning,ending:hint.rotation_ending,details}];
 }));
 return {date:view.date,revision:view.revision,reminders,overdue,rows};
}
function scheduleNewDay(){
 clearTimeout(midnightTimer);
 const next=new Date();
 next.setHours(24,0,1,0);
 midnightTimer=setTimeout(()=>{if(!workstationLocked){refreshNotice();scheduleNewDay();}},next-Date.now());
}
async function refreshNotice(force=false){
 if(workstationLocked||!state.stats)return;
 const date=today(),seq=++noticeRequest;
 if(!force&&state.date===date)notice=noticeProjection(state);
 else if(force||notice?.date!==date||notice.revision!==state.revision){
  notice=null;
  noticeFailed=false;
  showPlanNotice();
  try{
   const view=await api('/api/state?date='+encodeURIComponent(date));
   if(workstationLocked||seq!==noticeRequest)return;
   if(view.date!==today()){refreshNotice(true);return;}
   notice=noticeProjection(view);
  }catch{
   if(workstationLocked||seq!==noticeRequest)return;
   noticeFailed=true;
  }
 }
 if(notice)noticeFailed=false;
 showPlanNotice();
}
let planNoticeDay='',noticeDismissed=false;
function showPlanNotice(){
 const target=$('#today-notice');
 const count=notice?.reminders.count||0;
 const available=notice?.date===today()&&count>0;
 const reopen=$('[data-plan-list]');
 if(reopen)reopen.hidden=!available;
 target.hidden=!available&&!noticeFailed;
 if(!available){
  target.innerHTML=noticeFailed?'<button type="button" class="quiet" data-plan-retry>重试今日提醒</button>':'';
  return;
 }
 const date=notice.date,late=notice.overdue.count;
 if(planNoticeDay!==date){
  planNoticeDay=date;
  noticeDismissed=false;
  try{
   noticeDismissed=localStorage.getItem('plan-notice-day')===date;
   localStorage.setItem('plan-notice-day',date);
  }catch{}
 }
 const dismissed=noticeDismissed;
 const label=`今日需核对 ${count} 人，查看名单`;
 target.innerHTML=`<div class="plan-tools" ${dismissed?'':'id="plan-alert" role="status"'}>
  <button type="button" data-plan-today aria-label="${label}" title="${label} · ${date}">
   <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 10a6 6 0 1 1 12 0c0 5 3 5 3 7H3c0-2 3-2 3-7m4 10a2.5 2.5 0 0 0 4 0M12 2v2"/></svg>
   ${dismissed?'':'<span class="plan-label">今日需核对</span>'}<b>${count}<span class="sr-only"> 人</span></b>
  </button>
  ${late?`<button type="button" data-plan-overdue aria-label="今天 ${late} 人到期未确认"><span class="plan-prefix">其中 </span>${late} 人<span class="plan-due">到期</span>未确认<span class="plan-arrow" aria-hidden="true">›</span></button>`:''}
  ${dismissed?'':'<button type="button" data-plan-dismiss aria-label="收起今日提醒" title="收起今日提醒">×</button>'}
 </div>`;
}
// A notice counts people. Only an explicit (person, activity) selection enters the shared editor.
let planFlow=null;
function planIdentity(flow){
 const {person,item}=flow;
 return `<div class="plan-identity"><strong>${esc(person.name)} · ${esc(person.employee_no)}</strong>
  <span>${esc(item.kind)} · ${esc(item.destination)}</span>
  <span>${esc(item.start)} 至 ${esc(item.end)}</span></div>`;
}
function planPosition(){
 const plot=$('#cockpit-chart .cockpit-bars,#cockpit-chart .table-wrap');
 return {view:departmentWorkspace.overviewState(),date:state.date,route:location.hash,
  scroll:window.scrollY,chart:plot?.scrollTop||0,left:plot?.scrollLeft||0};
}
function restorePlanPosition(origin){
 if(page!=='dashboard'||location.hash!==origin.route||state.date!==origin.date)return;
 const plot=$('#cockpit-chart .cockpit-bars,#cockpit-chart .table-wrap');
 if(plot){plot.scrollTo(origin.left,origin.chart);plot.dispatchEvent(new Event('scroll'));}
 window.scrollTo(0,origin.scroll);
}
function leavePlanList(){
 const {origin}=planFlow;
 planFlow=null;
 $('#utility').close();
 restorePlanPosition(origin);
 ($('[data-plan-overdue]')||$('[data-plan-today]')||$('[data-plan-retry]')||$('#main-content')).focus({preventScroll:true});
}
function showPlanList(overdueOnly=false,origin=null,selectedKey='',result=''){
 if(notice?.date!==today()){
  refreshNotice(true);toast('正在更新今天的人员安排，请稍后重试');return;
 }
 const {date,reminders,overdue}=notice;
 const {count,ids}=overdueOnly?overdue:reminders;
 const heading=overdueOnly?'今日到期未确认':'人员安排提醒';
 const canCheck=overdueOnly&&page==='dashboard';
 planFlow=canCheck?{origin:origin||planPosition(),source:notice,step:'list'}:null;
 const rows=ids.map(id=>{
  const row=notice.rows.get(id);
  const details=row.details.map(item=>{
   if(!canCheck)return [item.end,item.kind,item.destination].filter(Boolean).map(esc).join(' · ');
   return `<div class="plan-item"><div>${esc(item.kind)} · ${esc(item.destination)}
    <small>${esc(item.start)} 至 ${esc(item.end)}</small></div>
    <button type="button" data-plan-check="${esc(item.id)}" data-plan-person="${esc(id)}"
     aria-label="核对 ${esc(row.name)} ${esc(row.employee_no)} ${esc(item.kind)} ${esc(item.start)} 至 ${esc(item.end)} ${esc(item.destination)}"><span class="plan-subject" aria-hidden="true">${esc(row.name)} · ${esc(row.employee_no)}</span>核对</button></div>`;
  }).join(canCheck?'':'<br>');
  return `<tr><td>${esc(row.name)}<br><small>${esc(row.employee_no)}</small></td>
   <td>${esc(row.returning||'—')}</td><td>${esc(row.ending||'—')}</td><td>${details||'—'}</td></tr>`;
 }).join('');
 const period=overdueOnly?`截至今天 ${date}`:`今天 ${date} 至 ${reminders.end}，含首尾两天`;
 utility(heading+' · '+count+' 人',`${result?`<p role="status">${esc(result)} 请继续核对剩余安排。</p>`:''}<p class="small">${esc(period)}。${canCheck?'按人计数。请逐条核对工号和安排，再登记返回或延期。':'到期未确认的人员请核对返院或延期。'}</p>
  <div class="table-wrap"><table id="plan-alert-list" ${canCheck?'class="plan-action-list"':''}><thead><tr><th>人员</th><th>预计返回</th><th>轮转阶段结束</th><th>到期未确认</th></tr></thead><tbody>${rows}</tbody></table></div>
  ${canCheck?'<div class="plan-actions"><button type="button" data-close="utility">返回总览</button></div>':''}`);
 if(canCheck){
  const opener=selectedKey&&$$('[data-plan-check]').find(b=>b.dataset.planCheck===selectedKey);
  (opener||$('#utility [data-close]')).focus();
 }
}
function activePlan(flow){
 return !workstationLocked&&flow===planFlow&&page==='dashboard'&&location.hash===flow.origin.route;
}
function planMessage(flow,message,retryRead=false){
 if(!activePlan(flow))return;
 flow.step=retryRead?'read-error':'refresh';
 utility('重新核对到期安排',`<p role="alert">${esc(message)}</p><div class="plan-actions">
  <button type="button" class="primary" ${retryRead?'data-plan-read-again':'data-plan-refresh'}>${retryRead?'重读原安排':'刷新名单'}</button>
  <button type="button" data-close="utility">${retryRead?'返回名单':'返回总览'}</button></div>`);
 $('#utility .primary').focus();
}
async function readPlan(flow){
 flow.step='loading';
 utility('核对到期安排','<p role="status">正在读取今天的人员安排…</p>');
 try{
  const {view,row}=await loadEditorBaseline('activities',flow.item.id,flow.source.date);
  if(!activePlan(flow))return;
  const {item,personId,source}=flow;
  if(source.date!==today()||view.date!==today())return planMessage(flow,'日期已变，请按今天的名单重新选择。');
  if(view.revision!==source.revision||row?.person!==personId||row.end!==item.end||
     !view.medical_metrics.plans.reminders.reasons[personId]?.overdue?.includes(item.id)){
   return planMessage(flow,'资料已更新或这条安排已处理。请刷新名单，重新选择。');
  }
  flow.loaded={view,row};
  flow.step='choose';
  utility('核对到期安排',`${planIdentity(flow)}<p class="small">今天 ${esc(view.date)} · 总览查看日 ${esc(flow.origin.date)}</p>
   <p>已回到岗位，请登记实际返回日期。仍未返回，请核对新的预计结束日期。</p>
   <div class="plan-actions"><button type="button" class="primary" data-plan-mode="returned">登记返回</button>
   <button type="button" data-plan-mode="end">延期</button><button type="button" data-close="utility">返回名单</button></div>`);
  $('[data-plan-mode]').focus();
 }catch{planMessage(flow,'暂时无法读取这条安排。请重读原安排，或返回名单。',true);}
}
function renderPlanFields(c){
 const {plan,effective}=c,returned=plan.mode==='returned',row=c.row;
 const label=returned?'实际返回日期':'新的预计结束日期';
 const title=returned?'登记返回':'延期';
 $('#edit-title').textContent=title+' · '+row.kind;
 $('#form-fields').innerHTML=`<div class="field full">${planIdentity(plan)}</div>
  <label class="field"><span>${label} *</span>
   <input required type="date" name="${plan.mode}" min="${esc(returned?row.start:effective)}"
    ${returned?`max="${esc(effective)}" value="${esc(effective)}"`:''}></label>
  <label class="field"><span>本次生效日期</span><input type="text" name="_effective" readonly tabindex="-1" value="${esc(effective)}"></label>
  <label class="field full"><span>修改原因</span><input name="_reason" value="${title}"></label>
  <div class="field full small">总览查看日 ${esc(plan.origin.date)}。${returned?'返回日期是已回岗的第一天，不能晚于今天。':'预计结束日包含当天，延期从今天生效。'}已有后续版本不会自动重写。</div>`;
 const input=$('#editor [name="'+plan.mode+'"]');
 if(returned)input.oninput=()=>{
  c.effective=input.value;
  $('#editor [name=_effective]').value=input.value;
 };
 clearEditorPreview();
}
function planReview(c,change,reason){
 const {item,person,origin}=c.plan;
 return `<div class="plan-review">
  <strong>${esc(person.name)} · ${esc(person.employee_no)} · ${esc(item.kind)}</strong>
  <div class="plan-change">${esc(change.label)}　${esc(change.before||'未登记')} → <strong>${esc(change.after)}</strong></div>
  <div>生效日 ${esc(c.effective)}　总览查看日 ${esc(origin.date)}</div>
  <div>${esc(item.start)} 至 ${esc(item.end)} · ${esc(item.destination)}</div>
  <div class="small">修改原因　${esc(reason)}。后续版本不会自动重写。</div>
 </div>`;
}
function resetPlanEditor(){
 clearEditorPreview();
 for(const button of $$('#edit-confirm button,#editor button[type=submit]'))button.disabled=false;
 $('#edit-confirm-save').textContent='确认保存';
 $('#editor').close();
 editorDirty=false;
 editorContext=null;
 ++editorSequence;
 $('#form-fields').replaceChildren();
 $('#form-error').textContent='';
}
function backToPlanList(flow){
 if(flow.step==='edit')resetPlanEditor();
 if(flow.source.date!==today()||flow.source.revision!==notice?.revision){
  planMessage(flow,'日期或资料已更新，请刷新名单后重新选择。');return;
 }
 showPlanList(true,flow.origin,flow.item?.id);
}
async function syncPlanList(flow){
 if(!activePlan(flow))return;
 const {origin}=flow;
 flow.step='sync';
 utility('更新人员安排','<p role="status">正在核对今日名单和原总览…</p>');
 const date=today();
 ++noticeRequest;++refreshSequence;
 try{
  const current=await api('/api/state?date='+encodeURIComponent(date));
  const view=origin.date===date?current:await api('/api/state?date='+encodeURIComponent(origin.date));
  if(!activePlan(flow))return;
  if(date!==today()||current.revision!==view.revision){
   planMessage(flow,'日期或资料又有变化，请刷新名单。');return;
  }
  state=view;notice=noticeProjection(current);noticeFailed=false;
  departmentWorkspace.applyOverviewState(origin.view);
  render();showPlanNotice();restorePlanPosition(origin);
  if(notice.overdue.count)showPlanList(true,origin,'',flow.result);
  else{
   leavePlanList();
   if(flow.result)toast(flow.result);
  }
 }catch{
  planMessage(flow,(flow.result||'')+'暂时无法更新名单，请重试刷新，无需重新提交。');
 }
}
$('#utility-content').addEventListener('click',async event=>{
 const button=event.target.closest('button'),flow=planFlow;
 if(!button||!flow||!activePlan(flow)||$('#utility').appPending)return;
 if(flow.step==='list'&&button.hasAttribute('data-plan-check')){
  flow.personId=button.dataset.planPerson;
  flow.person=flow.source.rows.get(flow.personId);
  flow.item=flow.person?.details.find(row=>row.id===button.dataset.planCheck);
  if(flow.item)await readPlan(flow);
 }else if(flow.step==='read-error'&&button.hasAttribute('data-plan-read-again'))await readPlan(flow);
 else if(flow.step==='refresh'&&button.hasAttribute('data-plan-refresh'))await syncPlanList(flow);
 else if(flow.step==='choose'&&['returned','end'].includes(button.dataset.planMode)){
  if(today()!==flow.source.date)return planMessage(flow,'日期已变，请刷新名单后重新选择。');
  flow.mode=button.dataset.planMode;
  flow.step='edit';
  $('#utility').close();
  await openEditor('activities',flow.item.id,{_effective:flow.source.date},{plan:flow});
 }
});
document.addEventListener('click',event=>{
 const trigger=event.target.closest('[data-plan-list],[data-plan-today],[data-plan-overdue],[data-plan-dismiss],[data-plan-retry]');
 if(!trigger)return;
 if(trigger.hasAttribute('data-plan-retry')){refreshNotice(true);return;}
 if(trigger.hasAttribute('data-plan-dismiss')){
  noticeDismissed=true;
  showPlanNotice();$('[data-plan-today]')?.focus();
  return;
 }
 showPlanList(trigger.hasAttribute('data-plan-overdue'));
});
document.addEventListener('visibilitychange',()=>{
 if(!document.hidden&&!workstationLocked&&notice?.date!==today())refreshNotice();
});

const columns={buildings:[['楼幢','name'],['别称','aliases'],['楼层数','floors'],['状态','status']],departments:[['科室','name'],['类别','category'],['负责人','director'],['位置','locations'],['人数','people_count'],['开放床位','bed_count'],['状态','status']],people:[['工号','employee_no'],['姓名','name'],['类别','category'],['当前科室','current_department'],['职称','title'],['职务','position'],['状态／安排','status']],activities:[['人员','person'],['类型','kind'],['事项及去向','destination'],['开始','start'],['预计结束','end'],['实际返回','returned'],['脱岗','off_duty'],['当前状态','current_status']],allocations:[['病区','ward'],['科室','department'],['开放床位','count']],wards:[['病区','name'],['别称','aliases'],['楼幢','building'],['楼层','floor'],['统计依据','count_mode'],['状态','status']],beds:[['床号','number'],['楼幢','building'],['楼层','floor'],['病区','ward'],['房间','room'],['科室','department']],rotations:[['人员','person'],['轮转科室','department'],['开始','start'],['结束','end'],['状态','status']],contacts:[['名称','name'],['联系人','contact_name'],['类型','kind'],['科室／部门','department'],['电话','phone'],['短号','short_phone'],['状态','status']]};
function resolvedContacts(view=state){return view.contact_directory;}
function viewName(k,id,view=state){if(id===UNASSIGNED)return '未定科';const r=(view.data[k]||[]).find(r=>r.id===id);return r?.name||r?.number||'';}
function departmentChain(id,view=state){const chain=[],seen=new Set();while(id&&!seen.has(id)){seen.add(id);const row=(view.data.departments||[]).find(d=>d.id===id);if(!row)break;chain.unshift(row);id=row.parent;}return chain;}
function departmentPath(id,view=state){return departmentChain(id,view).map(d=>d.name).join(' / ');}
// Keep a replaced personnel snapshot and its drill-downs together. Reuse the
// server's dated selections whenever their membership still matches the rows.
function datedRoster(){
 const projection=state.medical_metrics.people,live=items('people').filter(isEmployed);
 const group=(key,rows)=>{
  const supplied=projection[key];
  if(supplied.count===rows.length&&rows.every((row,i)=>row.id===supplied.ids[i]))return supplied;
  const ids=[...new Set(rows.map(row=>row.id))];
  return {ids,count:ids.length};
 };
 return {...projection,
  employed:group('employed',live),
  doctors:group('doctors',live.filter(row=>row.category==='医生')),
  technicians:group('technicians',live.filter(row=>row.category==='医技')),
  rehired:group('rehired',live.filter(row=>row.status==='退休返聘')),
  on_duty:group('on_duty',live.filter(row=>!row.off_duty)),
  off_duty:group('off_duty',live.filter(row=>row.off_duty))
 };
}
function selectedPeople(selection){
 const ids=new Set(selection.ids);
 return items('people').filter(person=>ids.has(person.id));
}
function onDutyRotations(){return selectedPeople(state.medical_metrics.people.on_duty_rotating);}
function showEndingRotations(){
 const selection=state.medical_metrics.plans.rotation_ending;
 const stages=new Set(selection.stage_ids),byPerson=new Map();
 for(const row of items('rotations')){
  if(!stages.has(row.id))continue;
  if(!byPerson.has(row.person))byPerson.set(row.person,[]);
  byPerson.get(row.person).push(row);
 }
 const rows=selectedPeople(selection).map(person=>{
  const records=byPerson.get(person.id).map(row=>`<div class="personnel-summary-record"><span>${esc(viewName('departments',row.department))} · ${esc(row.start)} 至 ${esc(row.end)}</span><button class="link" data-detail="rotations" data-id="${esc(row.id)}">查看轮转</button></div>`).join('');
  return personnelSummaryRow(person,records);
 });
 utility('未来30天轮转阶段将结束',personnelSummaryIntro(selection.count,'仅统计当前有效阶段，按人员去重。')+rows.join(''));
}
function personnelSummaryIntro(count,note,extra=''){
 return `<div class="personnel-summary-intro"><p>查看日期 ${esc(state.date)} · 共 ${count} 人${extra?` · ${esc(extra)}`:''}</p><p class="small">${esc(note)}</p></div>`;
}
function personnelSummaryRow(person,records,extraClass='',singleAction=false){
 const meta=[departmentPath(person.current_department),person.title||person.grade,person.position].filter(Boolean).join(' · ');
 return `<section class="personnel-summary-row ${extraClass}"><div class="personnel-summary-heading"><div>${singleAction?esc(person.name):ref('people',person.id)} ${person.status==='退休返聘'?badge('退休返聘'):''}<p class="small">${esc(meta)}</p></div><button class="quiet small" data-detail="people" data-id="${esc(person.id)}">人员详情</button></div>${records}</section>`;
}
function showOnDutyRotations(){
 const people=onDutyRotations();
 const rows=people.map(p=>{
  const stage=find('rotations',state.medical_metrics.plans.rotation_stage_by_person[p.id]);
  const record=stage?`<div class="personnel-summary-record"><div>${badge('轮转')} ${badge('进行中')} <span>接收科室：${esc(departmentPath(stage.department))}</span><p class="small">${esc(stage.start)} 至 ${esc(stage.end)}</p></div><button class="link" data-detail="rotations" data-id="${esc(stage.id)}">查看轮转</button></div>`:'';
  return personnelSummaryRow(p,record);
 }).join('');
 utility('全院 · 在岗轮转人员',`${personnelSummaryIntro(people.length,'已包含在目前在岗人数中，按当前接收科室显示；已登记脱岗的轮转人员不列入此名单。')}<div id="on-duty-rotation-list">${rows||'<p>暂无在岗轮转人员</p>'}</div>`);
}
document.addEventListener('click',event=>{if(event.target.closest('[data-show-on-duty-rotations]'))showOnDutyRotations();});

function offDutySummary(department){
 const entries=Object.entries(department.off_duty_kind_counts||{}).sort((a,b)=>b[1]-a[1]);
 if(!entries.length)return '';
 return `<small class="off-duty-summary">${entries.slice(0,2).map(([kind,count])=>`${esc(kind)} ${count}`).join(' · ')}${entries.length>2?` · 另 ${entries.length-2} 类`:''}</small>`;
}
function showOffDuty(departmentId='',selectedKind=''){
 const department=find('departments',departmentId);
 const scope=department?state.medical_metrics.departments.by_id[department.id]:datedRoster();
 const people=selectedPeople(scope.off_duty);
 const ids=new Set(people.map(p=>p.id));
 const arrangements=items('activities').filter(a=>ids.has(a.person)&&a.off_duty==='脱岗'&&['进行中','到期未确认'].includes(a.current_status));
 const kinds=['请假','进修','培训','外派','其他'].map(kind=>[kind,new Set(arrangements.filter(a=>a.kind===kind).map(a=>a.person)).size]).filter(([,count])=>count);
 if(selectedKind&&!kinds.some(([kind])=>kind===selectedKind))selectedKind='';
 const overdue=new Set(arrangements.filter(a=>a.current_status==='到期未确认').map(a=>a.person)).size;
 utility(`${department?.name||'全院'} · 当前脱岗人员`,`${personnelSummaryIntro(people.length,'总人数按人去重；一人可有多项安排，分类人数不可直接相加。到期未确认返回的人员仍计入脱岗。不脱岗安排请在“人员安排”查看。',overdue?`到期未确认 ${overdue} 人`:'')}<div id="away-filters" class="away-filters" aria-label="脱岗类型筛选"><button data-away-kind="" aria-pressed="true">全部脱岗 ${people.length}</button>${kinds.map(([kind,count])=>`<button data-away-kind="${kind}" aria-pressed="false">${kind} ${count}</button>`).join('')}</div><div id="away-people" aria-live="polite"></div>`);
 $('#away-people').dataset.department=departmentId;
 const draw=()=>{
  for(const button of $$('[data-away-kind]'))button.setAttribute('aria-pressed',String(button.dataset.awayKind===selectedKind));
  const visible=people.filter(p=>!selectedKind||arrangements.some(a=>a.person===p.id&&a.kind===selectedKind));
  $('#away-people').innerHTML=visible.map(p=>personnelSummaryRow(p,arrangements.filter(a=>a.person===p.id&&(!selectedKind||a.kind===selectedKind)).map(a=>`<div class="personnel-summary-record"><div>${badge(a.kind)} ${badge(a.current_status,a.current_status==='到期未确认'?'amber':'')} <span>${esc(a.destination)}</span><p class="small">${esc(a.start)} 起 · 预计 ${esc(a.end)} 返回${a.current_status==='到期未确认'?' · 请登记返回或调整安排':''}</p></div><button class="link" data-detail="activities" data-id="${esc(a.id)}">查看安排</button></div>`).join(''),'away-person')).join('')||'<p>暂无脱岗人员</p>';
 };
 for(const button of $$('[data-away-kind]'))button.onclick=()=>{selectedKind=button.dataset.awayKind;draw();};
 draw();
}
document.addEventListener('click',event=>{if(event.target.closest('[data-show-off-duty]'))showOffDuty();});

async function reviewDepartmentLeaders(){
 const at=state.date,view=await api('/api/state?date='+encodeURIComponent(at));
 const departments=view.data.departments.filter(d=>d.status==='启用'&&!d.director&&(d.leader_candidate_ids||[]).length);
 let approved='';
 utility('负责人关联核对',`<p>生效日期：${esc(at)}。人员职务保留原值；副主任是否主持工作请明确选择。本页不会自动保存。</p><div class="leader-review-list">${departments.map(d=>`<label class="leader-review-row"><span>${esc(departmentPath(d.id,view))}</span><select data-leader-choice="${esc(d.id)}" aria-label="${esc(d.name)}负责人"><option value="">暂不指定</option>${d.leader_candidate_ids.map(id=>{const p=view.data.people.find(p=>p.id===id);return `<option value="${esc(id)}">${esc(p.name)} · ${esc(p.position)}</option>`;}).join('')}</select></label>`).join('')||'<p>没有待关联的职务候选，可在科室维护中指定负责人。</p>'}</div><p id="leader-review-status" role="status"></p><div class="calendar-row"><button id="leader-review-unique">选中唯一科主任／组长候选</button><button id="leader-review-save" class="primary">核对所选关联</button></div>`);
 const button=$('#leader-review-save'),status=$('#leader-review-status');
 const reset=()=>{approved='';button.textContent='核对所选关联';status.textContent='';};
 for(const choice of $$('[data-leader-choice]'))choice.onchange=reset;
 $('#leader-review-unique').onclick=()=>{
  for(const d of departments){
   const ids=d.leader_candidate_ids.filter(id=>view.data.people.find(p=>p.id===id)?.position.replaceAll('；',';').split(';').some(role=>['科主任','组长'].includes(role.trim())));
   if(ids.length!==1)continue;
   const p=view.data.people.find(p=>p.id===ids[0]);
   if(p.position.replaceAll('；',';').split(';').some(role=>['科主任','组长'].includes(role.trim())))$(`[data-leader-choice="${CSS.escape(d.id)}"]`).value=p.id;
  }
  reset();
 };
 button.onclick=async()=>{
  button.disabled=true;for(const control of $$('[data-leader-choice],#leader-review-unique'))control.disabled=true;
  try{
   const changes=departments.flatMap(d=>{
    const person=$(`[data-leader-choice="${CSS.escape(d.id)}"]`).value;if(!person)return [];
    const data=Object.fromEntries(schemas.departments.fields.map(f=>[f.key,d[f.key]||'']));data.director=person;
    return [{entity:'departments',id:d.id,data,effective:at}];
   });
   if(!changes.length)throw Error('请先选择需要建立的负责人关联');
   const payload={changes,revision:view.revision,reason:'核对后建立科室负责人关联（保留人员实际职务）'},fingerprint=JSON.stringify(payload);
   if(approved!==fingerprint){
    await api('/api/save',{...payload,preview:true});approved=fingerprint;
    status.textContent=`将建立 ${changes.length} 项关联，生效日期 ${at}：`+changes.map(c=>`${c.data.name} → ${view.data.people.find(p=>p.id===c.data.director).name}`).join('；');
    button.textContent='确认保存所选负责人';return;
   }
   await api('/api/save',payload);$('#utility').close();await refresh();toast('负责人关联已保存，原职务保持不变');
  }catch(error){reset();status.textContent=error.message;}
  finally{button.disabled=false;for(const control of $$('[data-leader-choice],#leader-review-unique'))control.disabled=false;}
 };
}

function departmentLeaderHTML(d){
 const p=find('people',d.director);
 if(p)return `负责人：${ref('people',p.id)}（${esc(p.position||'职务未填')}） ${esc(p.phone||'')} ${p.short_phone?'短号 '+esc(p.short_phone):''}`;
 const candidates=(d.leader_candidate_ids||[]).map(id=>find('people',id)).filter(Boolean);
 return `负责人：未指定${candidates.length?`<span class="subtext">待确认候选：${candidates.map(p=>`${esc(p.name)}（${esc(p.position)}） <button class="link" data-assign-leader="${esc(d.id)}" data-person="${esc(p.id)}">设为负责人</button>`).join('；')}</span>`:' <span class="subtext">请在维护资料中指定</span>'}`;
}
function departmentContains(parent,id,view=state){return departmentChain(id,view).some(d=>d.id===parent);}
function contactPersonHTML(c){return c.contact_name?`<span class="subtext">联系人：${esc(c.contact_name)}</span>`:'';}
function isBusinessDepartment(row){return ['临床','医技'].includes(row?.category)&&departmentChain(row.id).every(d=>d.category!=='职能');}
function contactSearchText(c,view=state){const p=(view.data.people||[]).find(p=>p.id===c.person);return [c.name,c.contact_name,p?.employee_no,...departmentChain(c.department,view).flatMap(d=>[d.name,d.aliases]),departmentPath(c.department,view),c.group,c.phone,c.short_phone,c.extra,c.notes,c.status].filter(Boolean).join(' ').toLowerCase();}
let indexedSearchView,indexedSearchSession;
function getSearchSession(view=state){
 if(indexedSearchView!==view){
  const contacts=resolvedContacts(view),available=new Set(contacts.filter(c=>c.status==='启用'&&c.person).map(c=>c.person));
  const people=view.data.people.map(p=>available.has(p.id)?p:{...p,phone:'',short_phone:''});
  const directory=MedicalSearch.createSession(view);
  let calls;
  indexedSearchSession={search:directory.search,quickContacts:q=>{
   calls??=MedicalSearch.createSession({data:{...view.data,people,contacts:contacts.filter(c=>!c._person)}});
   return calls.quickContacts(q);
  }};
  indexedSearchView=view;
 }
 return indexedSearchSession;
}
function searchRecords(query,view=state){return getSearchSession(view).search(query,{includeInactive:$('#search-include-inactive')?.checked||false});}
function personActivityBadges(person){return (person.activity_labels||[]).map(label=>badge(label,'amber')).join(' ');}
function activityDestination(a){
 return [a.host_department&&'院内跨科 · '+departmentPath(a.host_department),a.support_task,a.destination].filter(Boolean).join(' · ');
}
function activityRows(personId){return items('activities').filter(a=>a.person===personId).sort((a,b)=>b.start.localeCompare(a.start));}
function activityCard(a){
 return `<div class="activity-record"><div>${badge(a.kind)} ${badge(a.current_status,a.current_status==='到期未确认'?'amber':'')} ${badge(a.off_duty,a.off_duty==='脱岗'?'amber':'gray')} <strong>${esc(activityDestination(a))}</strong></div><p class="small">${a.start} 至 ${a.end}（预计）${a.returned?' · 实际返回 '+a.returned:''}</p><div class="row-actions"><button class="quiet small" data-detail="activities" data-id="${esc(a.id)}">详情与历史</button><button class="quiet small" data-edit="activities" data-id="${esc(a.id)}">延期／调整</button>${!a.returned&&a.status==='有效'?`<button class="quiet small" data-return="${esc(a.id)}">登记返回／提前结束</button>`:''}</div></div>`;
}
function activityMatches(a,q){
 const p=find('people',a.person),active=['进行中','到期未确认'].includes(a.current_status);
 const text=[a.kind,a.destination,a.notes,a.support_task,departmentPath(a.host_department),p?.name,p?.employee_no,departmentPath(p?.current_department),departmentPath(p?.department)].join(' ').toLowerCase();
 const included=!activityMode||(activityMode==='off_duty'?isEmployed(p)&&a.off_duty==='脱岗'&&active:state.medical_metrics.plans[activityMode].activity_ids.includes(a.id));
 return included&&(!q||text.includes(q))&&(!filter||(p?.current_department||UNASSIGNED)===filter||departmentContains(filter,p?.current_department)||departmentContains(filter,a.host_department))&&(!activityKind||a.kind===activityKind)&&(!activityState||a.current_status===activityState);
}
function installActivityFilters(){
 $('#filter').insertAdjacentHTML('beforeend',`<option value="${UNASSIGNED}">未定科／待安排</option>`);$('#filter').value=filter;
 const selects=[['activity-kind','类型',['请假','进修','培训','外派','其他'],activityKind],['activity-state','状态',['待开始','进行中','到期未确认','已返回','已取消'],activityState]];
 $('#filter').insertAdjacentHTML('afterend',selects.map(([id,label,options,value])=>`<select id="${esc(id)}" aria-label="安排${label}筛选"><option value="">全部${label}</option>${options.map(v=>`<option ${v===value?'selected':''}>${v}</option>`).join('')}</select>`).join('')+`<select id="activity-mode" aria-label="安排范围"><option value="">全部安排</option><option value="off_duty">当前脱岗</option><option value="returning">未来30天预计返回</option><option value="overdue">到期未确认</option></select>`);
 $('#activity-mode').value=activityMode;
 $('#activity-kind').onchange=e=>{activityKind=e.target.value;drawTable();};$('#activity-state').onchange=e=>{activityState=e.target.value;drawTable();};$('#activity-mode').onchange=e=>{activityMode=e.target.value;drawTable();};
 $('#content .panel').insertAdjacentHTML('beforebegin',`<div class="notice">查看日期：${state.date}。在职人数包含外出人员；脱岗人数按人去重。不脱岗培训仅展示安排，不计入脱岗人数。</div>`);
}
// Only retain the ID. A new date or page must resolve it against the rows now displayed.
const personSummaryRoom=matchMedia('(min-width: 88rem)');
let personSummaryId='';
function personSummaryButton(r){
 return `<button type="button" class="quiet small" data-person-summary="${esc(r.id)}" aria-controls="people-summary" aria-expanded="false" aria-label="摘要 · ${esc(r.name)} · 工号 ${esc(r.employee_no)}">摘要</button>`;
}
function personSummaryContent(p){
 const current=departmentPath(p.current_department)||'待安排';
 const fields=[
  ['正式所属',departmentPath(p.department)||'未定科'],['当前科室',current],
  ['职称',[p.title,p.grade].filter(Boolean).join(' · ')],
  ['职务',[p.position,p.qc_role].filter(Boolean).join(' · ')]
 ];
 const duty=isEmployed(p)?badge(p.off_duty?'脱岗':'在岗',p.off_duty?'amber':''):'';
 return `<div class="person-summary-head"><h3>人员摘要</h3>
   <button type="button" class="quiet small" data-summary-close aria-label="收起人员摘要">收起</button></div>
  <div class="person-summary-body">
   <strong>${esc(p.name)}</strong>
   <p class="small">工号 ${esc(p.employee_no)} · ${esc(p.category)}</p>
   <div class="row-actions">${badge(p.status,isEmployed(p)?'blue':'gray')} ${duty}
    ${p.rotation_label?badge(p.rotation_label,'amber'):''} ${personActivityBadges(p)}</div>
   <dl>${fields.map(([label,value])=>`<div><dt>${label}</dt><dd>${esc(value||'—')}</dd></div>`).join('')}</dl>
   <p class="small">查看日 <time>${esc(state.date)}</time></p>
   <button type="button" class="link" data-detail="people" data-id="${esc(p.id)}">查看完整档案</button>
  </div>`;
}
function syncPersonSummary(id=personSummaryId){
 const panel=$('#people-summary');
 if(!panel)return;
 const list=$('#list-table');
 const enabled=personSummaryRoom.matches&&!selected.size;
 const trigger=id&&list.querySelector(`[data-person-summary="${CSS.escape(id)}"]`);
 const person=enabled&&trigger&&find('people',id);
 const previous=list.querySelector('[data-person-summary][aria-expanded=true]');
 const active=document.activeElement;
 const losingButton=!enabled&&(panel.contains(active)?previous:active.closest('[data-person-summary]'));
 const check=scrollY&&list.contains(active)&&active.matches('[data-select]')?active:null;
 const top=check?.getBoundingClientRect().top;
 list.classList.toggle('summary-enabled',enabled);
 previous?.setAttribute('aria-expanded','false');
 personSummaryId=person?person.id:'';
 panel.hidden=!person;
 if(!person){
  panel.replaceChildren();
  delete panel.dataset.id;
  if(check)window.scrollBy(0,check.getBoundingClientRect().top-top);
  if(losingButton){
   const fallback=losingButton.closest('td').querySelector('[data-detail]')||$('#search');
   fallback.focus({preventScroll:true});
   revealWorkspaceFocus(fallback,null,fallback.closest('tr'));
  }
  return;
 }
 trigger.setAttribute('aria-expanded','true');
 panel.dataset.id=person.id;
 panel.innerHTML=personSummaryContent(person);
 panel.scrollTop=0;
}
personSummaryRoom.addEventListener('change',()=>syncPersonSummary());
function setupPersonSummary(){
 const list=$('#list-table'),frame=document.createElement('div');
 list.closest('.panel').classList.add('people-panel');
 frame.className='people-records';
 list.replaceWith(frame);
 frame.append(list);
 frame.insertAdjacentHTML('beforeend','<aside id="people-summary" aria-label="人员摘要" hidden></aside>');
 function toggle(button,keyboard){
  const id=button.dataset.personSummary,closing=id===personSummaryId;
  const top=button.getBoundingClientRect().top;
  syncPersonSummary(closing?'':id);
  // Keep the same record under the pointer when wrapping changes earlier row heights.
  if(scrollY)window.scrollBy(0,button.getBoundingClientRect().top-top);
  if(closing){
   button.focus({preventScroll:true});
   revealWorkspaceFocus(button,null,button.closest('tr'));
  }else if(keyboard)$('#people-summary [data-summary-close]')?.focus({preventScroll:true});
 }
 frame.addEventListener('click',event=>{
  const button=event.target.closest('button');
  if(!button)return;
  if(button.hasAttribute('data-summary-close'))toggle(list.querySelector('[aria-expanded=true][data-person-summary]'));
  else if(button.dataset.personSummary)toggle(button,event.detail===0);
  else if(personSummaryId&&list.contains(button)&&button.dataset.id!==personSummaryId&&
   (button.dataset.detail==='people'||button.dataset.edit==='people'))syncPersonSummary(button.dataset.id);
 });
 frame.addEventListener('keydown',event=>{
  if(!personSummaryId||topAppDialog())return;
  const current=list.querySelector('[aria-expanded=true][data-person-summary]');
  if(event.key==='Escape'){
   event.preventDefault();
   toggle(current);
  }else if(event.key==='Tab'&&event.shiftKey&&event.target.hasAttribute('data-summary-close')){
   event.preventDefault();
   current.focus({preventScroll:true});
   revealWorkspaceFocus(current,null,current.closest('tr'));
  }
 });
}
function personSummary(p){
 const duty=!isEmployed(p)?p.status:p.off_duty?'脱岗':'在岗';
 return `<section id="person-current" class="panel-body"><div class="row-actions">
  ${badge(p.status)} ${badge('正式所属 · '+(departmentPath(p.department)||'未定科'),'gray')}
  ${badge('当前科室 · '+(departmentPath(p.current_department)||'待安排'),'blue')}
  ${isEmployed(p)?badge(duty,p.off_duty?'amber':''):''}</div>
  ${['离职','退休'].includes(p.status)?'<p id="person-status-since"></p>':''}
  <p class="small">查看日 ${esc(state.date)}。轮转按当前有效阶段显示，院内培训和外派单列去向。</p></section>`;
}
function showDepartureDate(history,status,at){
 const label=$('#person-status-since');
 if(!label)return;
 // History is newest first. Only the final save on each effective day is replayed.
 let since='',previous='';
 for(const h of history){
  if(h.effective>at||h.effective===previous)continue;
  previous=h.effective;
  if(h.payload.status!==status){
   if(since)label.textContent=status+'状态生效日 '+since;
   return;
  }
  since=h.effective;
 }
 if(since)label.textContent='首条档案已为'+status+'（'+since+'）';
}
function journeyHTML(person){
 const stages=items('rotations').filter(r=>r.person===person.id&&r.status==='有效');
 const lines=stages.map(row=>({start:row.start,end:row.end,title:'轮转 · '+departmentPath(row.department)}));
 for(const a of activityRows(person.id)){
  if(a.status==='有效')lines.push({start:a.start,end:a.end,title:[a.kind,activityDestination(a),a.current_status,a.returned&&'返院 '+a.returned].filter(Boolean).join(' · ')});
 }
 if(person.completed_date)lines.push({start:person.completed_date,title:'正式定科'});
 if(!lines.length)return '';
 const timeline=lines.sort((a,b)=>b.start.localeCompare(a.start)).map(item=>`<li><time>${esc(item.start)}${item.end?' 至 '+esc(item.end):''}</time>${esc(item.title)}</li>`).join('');
 return `<details id="person-journey" class="detail-section"><summary>人员经历 · ${lines.length} 条</summary><ol>${timeline}</ol></details>`;
}

const flowState={mode:'person',term:'',department:'',range:'current'};
const flowRange=status=>status==='待开始'?'future':status==='已返回'||status==='已结束'?'past':'current';
function flowEvents(){
 const events=new Map(items('people').map(p=>[p.id,[]]));
 for(const [person,rows] of effectiveStages()){
  const stages=continuousStages(rows);
  stages.forEach((stage,i)=>{
   const next=stages[i+1],prev=stages[i-1];
   const status=stage.start>state.date?'待开始':stage.end<state.date?'已结束':'轮转中';
   const from=prev&&shiftPlanDate(prev.end,1)===stage.start?prev.department:'';
   const onward=next?[departmentPath(next.department),next.start].join(' · '):'';
   events.get(person)?.push({...stage,status,kind:'轮转',from,host:stage.department,destination:departmentPath(stage.department),onward});
  });
 }
 for(const a of items('activities')){
  if(a.status!=='有效')continue;
  const kind=a.host_department?'院内跨科':a.kind;
  events.get(a.person)?.push({...a,kind,status:a.current_status,host:a.host_department,destination:activityDestination(a)});
 }
 for(const rows of events.values())rows.sort((a,b)=>a.start.localeCompare(b.start));
 return events;
}
function renderPersonnelFlow(){
 const {mode,term,department,range}=flowState;
 const choices=[['person','按人员'],['department','按科室'],['destination','按去向']];
 $('#actions').innerHTML=`<button data-action="rotation-month">科室接收安排</button>${buttonNew('activities','登记人员安排')}`;
 const selectors=items('departments').map(d=>`<option value="${esc(d.id)}" ${department===d.id?'selected':''}>${esc(departmentPath(d.id))}</option>`).join('');
 const filters=`<div class="toolbar flow-filters"><div class="row-actions" role="group" aria-label="查看人员流向">
  ${choices.map(([key,label])=>`<button type="button" data-flow-mode="${key}" aria-pressed="${key===mode}" class="${key===mode?'primary':'quiet'}">${label}</button>`).join('')}</div>
  <input class="search" type="search" id="flow-search" value="${esc(term)}" aria-label="搜索人员流向" placeholder="工号、姓名、科室、去向或支援任务">
  <select id="flow-department" aria-label="涉及科室" ${mode==='department'?'':'hidden'}><option value="">全部科室</option>${selectors}</select>
  <select id="flow-range" aria-label="安排时间">${[['current','当前'],['future','待开始'],['past','已结束'],['all','全部计划与经历']].map(([key,label])=>`<option value="${key}" ${range===key?'selected':''}>${label}</option>`).join('')}</select>
  <span id="flow-count" class="count" role="status"></span></div>`;
 const related=departmentWorkspace.relatedPage();
 const origin=related?`<p class="notice">来自科室管理 · ${esc(related.name)} <button class="quiet small" data-return-department="${esc(related.id)}">返回 ${esc(related.name)}</button></p>`:'';
 $('#content').innerHTML=`${origin}<section class="panel">${filters}<p id="flow-hint" class="panel-body small"></p><div id="flow-table" class="table-wrap"></div></section>`;
 const events=flowEvents();
 const personButton=p=>`<button class="link" data-detail="people" data-id="${esc(p.id)}">${esc(p.name)}</button><small class="subtext">${esc(p.employee_no)} · ${esc(p.status)}</small>`;
 const location=p=>{
  const duty=isEmployed(p)?p.off_duty?'脱岗':'在岗':p.status;
  const current=p.off_duty?'':departmentPath(p.current_department)||'待安排';
  return `${esc(departmentPath(p.department)||'未定科')}<small class="subtext">当前 · ${esc([current,duty].filter(Boolean).join(' · '))}</small>`;
 };
 const label=a=>[a.host_department?'':a.kind,a.destination,a.status].filter(Boolean).join(' · ');
 const action=(p,row)=>{
  if(row?.kind==='轮转')return row.onward?'下一科 · '+row.onward:p.completed_date?'定科日 '+p.completed_date:
   p.rotation_end&&p.rotation_end>row.end?'后续未排，核对至 '+p.rotation_end:'核实定科或延期';
  if(row?.status==='到期未确认')return row.host?'核实返科或延期':'核实返院或延期';
  if(row?.returned)return '实际返回 '+row.returned;
  if(row?.status==='待开始')return '按通知核实出发';
  if(row)return '按期核实返回';
  return p.rotation_label==='到期待处理'?'核对后续计划':'待安排';
 };
 const draw=()=>{
  const {mode,department,range}=flowState,q=flowState.term.trim().toLowerCase();
  const personal=mode==='person',byDept=mode==='department',display=[];
  const titles=personal?['人员','正式所属与当前情况','安排与期限','下一步','操作']:
   [byDept?'涉及科室':'去向／任务','人员','正式所属与当前情况','起止及状态','下一步','操作'];
  const related=id=>department&&id&&departmentContains(department,id);
  for(const p of items('people')){
   const all=events.get(p.id),employee=[p.name,p.employee_no,departmentPath(p.department),departmentPath(p.current_department)];
   if(range==='current'&&!isEmployed(p))continue;
   const matches=(...extra)=>!q||[...employee,...extra].join(' ').toLowerCase().includes(q);
   const rows=all.filter(a=>range==='all'||flowRange(a.status)===range);
   if(personal){
    const pending=p.rotation_label&&p.rotation_label!=='轮转';
    if(!rows.length&&!(pending&&range==='current'))continue;
    if(!matches(...all.map(label)))continue;
    const plans=rows.map(a=>`<div>${esc(label(a))}<small class="subtext">${a.start} 至 ${a.end}</small></div>`).join('')||esc(p.rotation_label);
    const next=all.find(a=>a.start>state.date);
    const hints=new Set(rows.filter(a=>flowRange(a.status)==='current').map(a=>action(p,a)));
    if(next&&!rows.some(a=>a.onward&&a.onward.includes(next.start)))hints.add('下一安排 · '+next.start+' '+next.destination);
    if(!hints.size&&pending)hints.add(action(p));
    if(p.off_duty&&p.rotation_label==='轮转')hints.add('轮转期间脱岗，请核对排期');
    display.push({id:p.id,cells:[personButton(p),location(p),plans,[...hints].map(esc).join('<br>')||'—',
     `<button class="link" data-detail="people" data-id="${esc(p.id)}">查看经历</button>`]});
    continue;
   }
   for(const a of rows){
    if(!byDept&&(a.kind==='轮转'||a.host))continue;
    const source=a.from||p.department;
    if(byDept&&department&&!related(source)&&!related(a.host))continue;
    if(!matches(label(a),departmentPath(source)))continue;
    const from=departmentPath(source)||'未定科';
    const place=byDept?from+' → '+(departmentPath(a.host)||a.destination):a.destination;
    const eventLabel=[a.kind,a.off_duty].filter(Boolean).join(' · ');
    const controls=a.kind==='轮转'?`<button class="link" data-detail="people" data-id="${esc(p.id)}">轮转计划</button>`:
     `<button class="link" data-edit="activities" data-id="${esc(a.id)}">调整</button>${flowRange(a.status)==='current'&&!a.returned?`<button class="link" data-return="${esc(a.id)}">登记返回</button>`:''}`;
    display.push({id:p.id,sort:place,cells:[`${esc(place)}<small class="subtext">${esc(eventLabel)}</small>`,personButton(p),location(p),
     `${esc(a.start)} 至 ${esc(a.end)}<small class="subtext">${esc(a.status)}</small>`,esc(action(p,a)),controls]});
   }
  }
  if(!personal)display.sort((a,b)=>a.sort.localeCompare(b.sort,'zh-CN'));
  $('#flow-count').textContent=new Set(display.map(item=>item.id)).size+' 人'+(personal?'':' · '+display.length+' 条安排');
  $('#flow-hint').textContent=personal?'每人一行。查看经历可核对以往、当前和已登记的后续安排。':
   byDept?'按派出和接收科室查进出，含下级科室。院内学习保留正式归属。':'按事项及去向查在外人员。支援按每次通知登记，批次之间允许间隔。';
  $('#flow-table').innerHTML=display.length?`<table data-personnel-table="flow"><thead><tr>${titles.map(t=>`<th>${t}</th>`).join('')}</tr></thead>
   <tbody>${display.map(item=>`<tr>${item.cells.map(content=>`<td>${content}</td>`).join('')}</tr>`).join('')}</tbody></table>`:empty('该范围暂无安排','可切换时间范围，或清空搜索条件。');
 };
 for(const button of $$('[data-flow-mode]'))button.onclick=()=>{
  flowState.mode=button.dataset.flowMode;
  for(const el of $$('[data-flow-mode]')){el.className=el===button?'primary':'quiet';el.setAttribute('aria-pressed',String(el===button));}
  $('#flow-department').hidden=flowState.mode!=='department';draw();
 };
 $('#flow-department').onchange=e=>{flowState.department=e.target.value;draw();};
 $('#flow-range').onchange=e=>{flowState.range=e.target.value;draw();};
 $('#flow-search').oninput=e=>{flowState.term=e.target.value;draw();};
 draw();
}
function renderPersonnel(){
 const sections=[['people','全部人员','data/people'],['rotations','轮转与定科','rotations'],
  ['activities','人员安排','data/activities'],['flow','人员流向','people/flow']];
 const notes={people:'查看正式所属、当前科室、在职状态和完整经历。',activities:'登记院内跨科、外院进修、外派支援及返院。',rotations:'按阶段排科、检查衔接，核实后办理正式定科。',flow:'按查看日核对人员去向。正式所属与所在科室分开显示。'};
 if(!rotationCurrent)$('#page-title').ariaDescription=notes[personnelTab]||'';
 if(personnelTab==='training'){
  TrainingUI.render();
  return;
 }
 if(personnelTab==='flow')renderPersonnelFlow();
 else renderList();
 const tabs=sections.map(([key,label,route])=>`<button type="button" data-personnel-tab="${key}" data-go="${route}" class="${key===personnelTab?'active':''}" aria-pressed="${key===personnelTab}">${label}</button>`).join('');
 $('#content').insertAdjacentHTML('afterbegin',`<nav aria-label="人员管理分区" class="tabs personnel-tabs">${tabs}<a href="#people/training">业务培训</a></nav>`);
}
function renderData(){
 if(dataTab==='departments'||dataTab==='buildings'){
  const isDept=dataTab==='departments';
  const heading=isDept?'科室维护':'楼幢维护';
  $('#page-title').ariaDescription=isDept?'维护临床、医技、职能和停用科室。全院统计以启用的业务科室为准。':'维护楼幢资料，查阅病区与床位时按楼幢浏览。';
  renderList();
  $('#content').insertAdjacentHTML('afterbegin',`<div class="tabs data-tabs" role="group" aria-label="${heading}">
   <button type="button" data-go="${isDept?'departments':'beds/workspace'}">${isDept?'科室目录':'工作区'}</button>
   <button type="button" class="active" aria-pressed="true" data-go="data/${dataTab}">${heading}</button>
  </div>`);
  return;
 }
 const sections=[['exchange','导入导出'],['backups','备份恢复'],['history','历史与纠错'],['settings','系统设置']];
 const tabs=sections.map(([key,label])=>`<button type="button" data-go="data/${key}" class="${key===dataTab?'active':''}" aria-pressed="${key===dataTab}">${label}</button>`).join('');
 if(dataTab==='history'||dataTab==='settings')loadWorkspace('data');
 else backupUI.renderDataTools();
 $('#content').insertAdjacentHTML('afterbegin',`<div class="tabs data-tabs" role="group" aria-label="数据管理分区">${tabs}</div>`);
 if(dataTab!=='settings')backupUI.backupReminder($('#content'));
}
function listRows(k){
 const queryText=query.toLowerCase(),metrics=state.medical_metrics;
 const rows=k==='contacts'?resolvedContacts():items(k);
 // Medical drill-downs and their totals share the IDs for the same view date.
 const personnel=k==='people'&&statusFilter==='目前在岗'?datedRoster().on_duty:
  k==='people'&&statusFilter==='在职'?datedRoster().employed:null;
 const rootList=k==='departments'&&location.hash==='#departments/active';
 const scope=personnel||(rootList&&statusFilter==='启用'?metrics.departments.roots:null);
 const memberIds=scope?new Set(scope.ids):null;
 const rotationIds=rotationCurrent?new Set(metrics.people.rotating.ids):null;
 return rows.filter(row=>{
  if(k==='activities')return activityMatches(row,queryText);
  if(memberIds&&!memberIds.has(row.id))return false;
  if(!memberIds&&statusFilter&&row.status!==statusFilter)return false;
  if(rotationIds&&!rotationIds.has(row.id))return false;
  if(k==='departments'&&page==='departments'&&(!isBusinessDepartment(row)||(rootList&&row.parent)))return false;
  if(bedContext&&page==='beds'&&(row.ward!==bedContext.ward||(bedContext.department&&row.department!==bedContext.department)))return false;
  if(gradeFilter&&gradeBucket(row.grade)!==gradeFilter)return false;
  if(queryText){
   if(k==='contacts'){
    if(!contactsUI.matches(row,queryText))return false;
   }else{
    let text=Object.values(row).join(' ');
    for(const field of schemas[k].fields)if(field.kind==='ref')text+=' '+name(field.options,row[field.key]);
    if(k==='people')text+=' '+name('departments',row.current_department);
    if(!text.toLowerCase().includes(queryText))return false;
   }
  }
  if(!filter)return true;
  if(k==='departments')return row.category===filter;
  if(k==='wards')return row.building===filter;
  if(k==='contacts')return row.department?departmentContains(filter,row.department):(row.group||'其他')===filter;
  if(k==='beds')return row.ward===filter;
  const department=row.current_department||row.department;
  return (department||UNASSIGNED)===filter||departmentContains(filter,department);
 });
}
const wardWorkspace={building:'',ward:'',query:'',date:'',panel:''};
const WARD_CHART_COLORS=[
 'var(--color-primary)',
 'color-mix(in srgb, var(--color-primary) 62%, var(--color-bg-card))',
 'var(--color-success)',
 'var(--color-text-zero)',
 'var(--color-warning)'
];

function wardLocation(ward){return /^\d+$/.test(ward.floor)?ward.floor+'层':ward.floor;}
function wardStatus(ward){return ward.status==='停用'?badge('停用，不计入统计','gray'):statusBadge(ward);}

function drawWardBedPreview(beds){
 const query=wardWorkspace.query.trim().toLowerCase();
 const rows=query?beds.filter(bed=>[bed.number,bed.room,name('departments',bed.department),departmentPath(bed.department)]
  .some(value=>String(value??'').toLowerCase().includes(query))):beds;
 visibleRows=rows;
 const table=$('#ward-preview-rows');
 if(!rows.length){
  table.innerHTML=`<p class="ward-empty">${query?'没有匹配的床位':'暂无已登记床号'}</p>`;
 }else{
  table.innerHTML=`<table class="ward-record-table"><thead><tr><th scope="col">床号</th><th scope="col">房间</th><th scope="col">科室</th></tr></thead>
   <tbody>${rows.map(bed=>`<tr>
    <td>${esc(bed.number)}</td>
    <td>${esc(bed.room||'—')}</td><td>${esc(name('departments',bed.department))}</td>
   </tr>`).join('')}</tbody></table>`;
 }
 const count=$('#ward-preview-count');
 if(count)count.textContent=`${rows.length} 条`;
}

function updateWardBulkAction(){
 $('#ward-bulk')?.classList.toggle('hidden',!visibleRows.some(row=>selected.has(row.id)));
}

function renderWardLedger(ward,groups,registeredCount){
 if(ward.count_mode==='数量台账'){
  const rows=groups.map(group=>`<tr><td>${esc(name('departments',group.department))}</td>
   <td class="ward-cell-number">${group.count}</td><td class="ward-cell-number">${group.detail}</td>
   <td>${bedReconciliation(group)}</td></tr>`).join('');
  return `<section class="panel ward-subpanel" aria-labelledby="ward-ledger-title">
   <header class="ward-subpanel-head"><h3 id="ward-ledger-title">数量台账</h3></header>
   ${rows?`<div class="table-wrap"><table class="ward-record-table"><thead><tr><th scope="col">科室</th><th scope="col" class="ward-cell-number">台账张数</th><th scope="col" class="ward-cell-number">已登记床号</th><th scope="col">核对情况</th></tr></thead><tbody>${rows}</tbody></table></div>`:'<p class="ward-empty">暂无纳入统计的数量记录</p>'}
  </section>`;
 }
 return `<section class="panel ward-subpanel" aria-labelledby="ward-ledger-title">
  <header class="ward-subpanel-head"><h3 id="ward-ledger-title"><span class="nav-icon">${navigationIcon('beds')}</span>床位明细</h3>
   <input id="ward-bed-search" type="search" value="${esc(wardWorkspace.query)}" placeholder="搜索床号、房间或科室" aria-label="搜索本病区床位"></header>
  <div id="ward-preview-rows" class="table-wrap"></div>
  <div class="ward-ledger-foot"><small id="ward-preview-count" role="status"></small></div>
 </section>`;
}

function renderWardAllocation(ward,groups,total){
 const withRing=total>0&&groups.length<=WARD_CHART_COLORS.length;
 return `<section class="panel ward-subpanel ward-allocation-panel" aria-labelledby="ward-allocation-title">
  <header class="ward-subpanel-head"><h3 id="ward-allocation-title">本病区分配</h3></header>
  ${total>0?`<div class="ward-allocation-body${withRing?' has-ring':''}">
   ${withRing?`<div id="ward-allocation-ring" class="ward-allocation-ring" aria-hidden="true"><span><strong>${total}</strong><small>张</small></span></div>`:''}
   <ul class="ward-allocation-legend" aria-label="开放床位共 ${total} 张">${groups.map(group=>`<li><span>${esc(find('departments',group.department)?departmentPath(group.department):group.department===MOBILE?'机动床位':'其他归属')}</span><b>${group.count} 张</b></li>`).join('')}</ul>
  </div>`:'<p class="ward-empty">暂无开放床位</p>'}
 </section>`;
}

function paintWardAllocation(groups,total){
 const ring=$('#ward-allocation-ring');
 if(!ring)return;
 const legend=$$('.ward-allocation-legend li');
 let end=0;
 const segments=groups.map((group,index)=>{
  const start=end;
  end+=group.count;
  const color=WARD_CHART_COLORS[index];
  legend[index].style.setProperty('--ward-swatch',color);
  return `${color} ${start/total*100}% ${end/total*100}%`;
 });
 ring.style.background=groups.length===1?WARD_CHART_COLORS[0]:`conic-gradient(${segments.join(', ')})`;
}

function renderWardWorkspace(){
 bedTab='beds';
 const byWard=state.medical_metrics?.beds?.by_ward;
 if(!byWard){
  visibleRows=[];
  $('#content').innerHTML=bedViewSwitch()+'<section class="panel"><div class="panel-body" role="status"><h2>病区统计暂不可用</h2><p>数据服务尚未加载病区统计。重启本地服务后再查看。</p><button type="button" data-go="beds/beds">打开维护</button></div></section>';
  return;
 }
 const buildings=items('buildings');
 const buildingIds=new Map(buildings.map(building=>[building.name,building.id]));
 const choices=new Map(buildings.map(building=>[building.id,building.name]));
 const wards=items('wards').map(ward=>{
  const building=ward.building_id||buildingIds.get(ward.building)||'legacy:'+ward.building;
  if(!choices.has(building))choices.set(building,ward.building||'未登记楼幢');
  return {ward,building};
 });
 const requestedWard=OfficeTrip.destination('ward');
 if(requestedWard){
  const target=wards.find(row=>row.ward.id===requestedWard);
  if(!target){
   $('#content').innerHTML=empty('查看日找不到关联病区','可切换查看日期，或返回工作事项核对关联。');
   return;
  }
  Object.assign(wardWorkspace,{building:target.building,ward:requestedWard,query:''});
  OfficeTrip.arrive();
 }
 if(!choices.has(wardWorkspace.building)){
  wardWorkspace.building=(wards.find(row=>row.ward.status==='启用')||wards[0])?.building||choices.keys().next().value||'';
 }
 const listed=wards.filter(row=>row.building===wardWorkspace.building).map(row=>row.ward);
 const ward=listed.find(row=>row.id===wardWorkspace.ward)||listed.find(row=>row.status==='启用')||listed[0];
 if(wardWorkspace.ward!==(ward?.id||'')){
  wardWorkspace.ward=ward?.id||'';
  wardWorkspace.query='';
  selected.clear();
 }
 if(wardWorkspace.date!==state.date){
  wardWorkspace.date=state.date;
  wardWorkspace.panel='';
  selected.clear();
 }
 $('#page-title').ariaDescription='按楼幢查看病区、床位与科室分配。';
 $('#actions').innerHTML=`<span class="ward-approved">全院核定 ${approvedBedValue()}</span>`;
 if(wardWorkspace.panel==='hospital'){
  $('#content').innerHTML=bedViewSwitch()+renderWardHospital();
  visibleRows=[];
  return;
 }
 const record=byWard[ward?.id];
 const total=record?.count||0;
 const registered=record?.registered_bed_ids||[];
 const groups=ward?state.bed_summary.filter(group=>group.ward===ward.id):[];
 const distribution=groups.filter(group=>group.count>0).sort((a,b)=>b.count-a.count);
 $('#content').innerHTML=bedViewSwitch()+`<div class="ward-workspace">
  <div class="ward-buildings" role="group" aria-label="楼幢">${[...choices].map(([id,label])=>`<button type="button" class="ward-building${id===wardWorkspace.building?' primary':''}" data-ward-building="${esc(id)}" aria-pressed="${id===wardWorkspace.building}" aria-controls="ward-directory ward-record"><span class="nav-icon">${navigationIcon('departments')}</span>${esc(label)}</button>`).join('')||'<p class="ward-empty">尚未登记楼幢。请打开维护登记。</p>'}</div>
  <div class="ward-layout">
   <section class="panel ward-directory" id="ward-directory" aria-labelledby="ward-directory-title">
    <header class="ward-directory-head"><h2 id="ward-directory-title"><span class="nav-icon">${navigationIcon('departments')}</span>病区列表</h2><small>${listed.length} 个</small></header>
    <div class="ward-directory-list">${listed.map(row=>`<button type="button" class="ward-directory-row" data-ward-select="${esc(row.id)}" aria-pressed="${row.id===wardWorkspace.ward}" aria-controls="ward-record">
     <span class="ward-directory-copy"><span class="ward-directory-name"><strong>${esc(row.name)}</strong>${wardStatus(row)}</span>
     <small>${esc(wardLocation(row)||'楼层未填写')} · ${esc(row.count_mode||'床位明细')}</small></span>
     <span class="ward-directory-count"><b>${byWard[row.id]?.count||0}</b> 张</span>
    </button>`).join('')||'<p class="ward-empty">当前楼幢暂无病区</p>'}</div>
   </section>
   <section id="ward-record" class="panel ward-record" aria-labelledby="ward-record-title">
    ${ward?`<header class="ward-record-head">
     <span class="ward-record-icon nav-icon">${navigationIcon('beds')}</span>
     <div><h2 id="ward-record-title">${esc(ward.name)}</h2><p>${esc(ward.building||'楼幢未填写')} · ${esc(wardLocation(ward)||'楼层未填写')}</p></div>
     <div class="ward-record-status">${wardStatus(ward)}</div>
    </header>
    <dl class="ward-metrics metric-strip">
     <div><dt>开放床位</dt><dd data-ward-open><strong class="${total===0?'is-zero':''}">${total}</strong> <small>张</small></dd></div>
     <div><dt>已登记床号</dt><dd data-ward-registered><strong class="${registered.length===0?'is-zero':''}">${registered.length}</strong> <small>个</small></dd></div>
     <div><dt>统计依据</dt><dd class="ward-mode">${esc(ward.count_mode||'床位明细')}</dd></div>
    </dl>
    <div class="ward-record-grid">${renderWardLedger(ward,groups,registered.length)}${renderWardAllocation(ward,distribution,total)}</div>`:`<h2 id="ward-record-title">暂无病区</h2><p class="ward-empty">${choices.size?'可在当前楼幢新增病区。':'请先在楼幢与核定登记楼幢。'}</p>`}
   </section>
  </div>
 </div>`;
 visibleRows=[];
 const search=$('#ward-bed-search');
 if(search){
  const ids=new Set(registered);
  const beds=items('beds').filter(bed=>ids.has(bed.id)).sort((a,b)=>a.number.localeCompare(b.number,'zh-CN',{numeric:true}));
  drawWardBedPreview(beds);
  search.addEventListener('input',event=>{
   wardWorkspace.query=event.target.value;
   selected.clear();
   drawWardBedPreview(beds);
  });
 }
 paintWardAllocation(distribution,total);
}

function renderWardHospital(){
 const rows=state.bed_summary.map(row=>`<tr><td>${esc(name('wards',row.ward))}</td><td>${esc(name('departments',row.department))}</td><td>${row.count} 张</td><td>${row.detail} 张</td><td>${bedReconciliation(row)}</td><td>${esc(row.mode)}</td></tr>`).join('');
 return `<section id="ward-hospital" class="panel"><div class="panel-body">
  <p class="summary-total">统计日期：${esc(state.date)} · 共 ${state.stats.beds} 张</p>
  <button type="button" data-ward-panel="ward">返回本病区</button>
  <div class="table-wrap"><table><thead><tr><th>病区</th><th>科室</th><th>开放床位</th><th>已登记床号</th><th>核对情况</th><th>统计依据</th></tr></thead><tbody>${rows}</tbody></table></div>
  ${rows?'':'<p>暂无床位分配 · 0 张</p>'}
 </div></section>`;
}
function bedViewSwitch(){
 const workspace=location.hash.startsWith('#beds/workspace');
 const button=(label,route,pressed)=>`<button type="button" data-go="${route}" class="${pressed?'active':''}" aria-pressed="${pressed}">${label}</button>`;
 const compare=workspace&&wardWorkspace.panel!=='hospital'&&state.medical_metrics?.beds?.by_ward?
  '<button type="button" data-ward-panel="hospital">全院对照</button>':'';
 return `<div class="tabs bed-view-switch" role="group" aria-label="病区与床位视图">${button('工作区','beds/workspace',workspace)}${button('维护','beds/beds',!workspace)}${compare}</div>`;
}
function bedTabs(){
 const ledgers=Object.entries(bedLedgerLabels).map(([key,label])=>`<button type="button" data-tab="${key}" class="${bedTab===key?'active':''}" aria-pressed="${bedTab===key}">${label}</button>`).join('');
 return `<div class="tabs" role="group" aria-label="维护分段">${ledgers}<button type="button" data-action="bed-summary" class="${bedTab==='summary'?'active':''}" aria-pressed="${bedTab==='summary'}">分配汇总</button><button type="button" data-go="beds/config?section=buildings" class="${bedTab==='config'?'active':''}" aria-pressed="${bedTab==='config'}">楼幢与核定</button></div>`;
}
function bedConfigTabs(section){
 return `<div class="tabs" role="group" aria-label="配置分区">
  <button type="button" data-go="beds/config?section=buildings" class="${section==='buildings'?'active':''}" aria-pressed="${section==='buildings'}">楼幢维护</button>
  <button type="button" data-go="beds/config?section=approved" class="${section==='approved'?'active':''}" aria-pressed="${section==='approved'}">核定床位</button>
 </div>`;
}
function approvedBedValue(){
 return items('settings').length?`<strong class="approved-number${state.stats.approved===0?' is-zero':''}">${state.stats.approved}</strong><small> 张</small>`:'<span class="subtext">未配置</span>';
}
function renderApprovedBedsConfig(){
 const setting=items('settings')[0];
 $('#actions').innerHTML=setting?`<button type="button" class="primary" data-edit="settings" data-id="${esc(setting.id)}">维护核定床位</button>`:buttonNew('settings','设置核定床位');
 $('#content').innerHTML=bedViewSwitch()+bedTabs()+bedConfigTabs('approved')+`<section id="bed-config-approved" class="panel">
  <div class="panel-body">
   <dl class="bed-config-metrics metric-strip">
    <div><dt>全院核定</dt><dd data-approved-beds>${approvedBedValue()}</dd></div>
    <div><dt>全院开放</dt><dd data-open-beds><b class="${state.stats.beds===0?'is-zero':''}">${state.stats.beds}</b> 张</dd></div>
   </dl>
   ${setting?`<div class="actions"><span class="small">生效日期 <time datetime="${esc(setting.effective)}">${esc(setting.effective)}</time></span><button type="button" class="quiet" data-detail="settings" data-id="${esc(setting.id)}">查看详情与历史</button></div>`:''}
  </div>
 </section>`;
 $('#page-title').ariaDescription='维护全院核定。';
}
const LIST_PAGE_SIZE=200;
let listPage=1;
function renderBedScope(){
 const host=$('#bed-maintenance-scope');
 if(!host)return;
 const ward=bedContext?.ward||(bedTab==='beds'?filter:'');
 const scope=ward?name('wards',ward):'全部病区';
 const dept=bedContext?.department||(!ward&&bedTab==='allocations'?filter:'');
 const previous=wardWorkspace.date===state.date&&find('wards',wardWorkspace.ward);
 let actions='';
 if(bedContext){
  actions='<button class="link small" data-action="clear-bed-context">查看全部</button>';
  if(bedContext.returnDepartment)actions+=`<button class="quiet small" data-return-department="${esc(bedContext.returnDepartment)}">返回 ${esc(name('departments',bedContext.returnDepartment))}</button>`;
 }else if(previous&&!ward){
  const quantity=previous.count_mode==='数量台账';
  actions=`<button type="button" class="link small" data-bed-maintain="${quantity?'allocations':'beds'}" data-ward="${esc(previous.id)}">仅看${esc(previous.name)}${quantity?'数量台账':'床位明细'}</button>`;
 }
 const building=bedTab==='wards'&&filter?' · '+filter:'';
 host.innerHTML=`<strong>当前范围 · ${esc(scope+(dept?' · '+name('departments',dept):'')+building)}</strong>${actions}`;
}
function renderList(){
 const bedSubtitles={wards:'维护病区档案。',beds:'按床号维护开放床位。',allocations:'按病区和科室维护数量台账。',summary:'对照开放张数和已登记床号。',config:'维护楼幢。'};
 const bedPlaceholders={wards:'搜索病区或别称',beds:'搜索床号、房间或科室',allocations:'搜索病区或科室'};
 if(page==='beds'){
  $('#page-title').ariaDescription=bedSubtitles[bedTab]||resolveWorkspace('#beds').subtitle;
 }
 if(page==='beds'&&bedTab==='summary'){
  $('#actions').innerHTML=`<a class="export-link" href="/api/report?kind=beds&date=${state.date}">↓ 导出床位汇总 Excel</a>`;
  $('#content').innerHTML=bedViewSwitch()+bedTabs()+`<section id="bed-summary" class="panel"><div class="panel-body">${bedSummaryContent()}</div></section>`;return;
 }
 const k=entity(),ledger=isBedLedger(),buildingConfig=page==='beds'&&bedTab==='config';
 if(page==='beds'&&bedTab!=='config'&&bedTab!=='summary'&&!pendingBedContext){
  const params=new URLSearchParams(bedQuery);
  const ward=params.get('ward');
  if(ward)bedContext={ward,department:params.get('department')||'',returnDepartment:params.get('return')||''};
 }
 if(ledger&&bedContext&&!filter)filter=k==='beds'?bedContext.ward:bedContext.department||'';
 const secondary=ledger||buildingConfig?' class="quiet"':'';
 $('#actions').innerHTML=`<button${secondary} data-action="export">↓ 导出 Excel</button><button${secondary} data-import="${k}">↑ 导入</button>${buttonNew(k)}`;
 if(rotationCurrent)$('#actions').innerHTML='<button data-action="export">↓ 导出当前名单</button>';
 if(page==='data'&&['people','departments','activities'].includes(k)){
  $('#actions [data-import]')?.remove();$('#actions').insertAdjacentHTML('beforeend','<button class="quiet" data-go="data/exchange">导入导出</button>');
 }
 if(k==='people'&&page!=='data'&&!rotationCurrent)$('#actions').insertAdjacentHTML('beforeend','<button data-go="data/departments">维护科室 →</button>');
 if(k==='departments'&&page==='departments')$('#actions').innerHTML='<button data-go="data/departments">维护科室</button>';
 let options=[];if(k==='departments')options=schemas.departments.fields.find(f=>f.key==='category').options.filter(v=>page!=='departments'||['临床','医技'].includes(v)).map(v=>[v,v]);else if(k==='wards')options=[...new Set(items('wards').map(w=>w.building))].map(x=>[x,x]);else if(k==='beds')options=items('wards').map(w=>[w.id,w.name]);else if(k==='contacts')options=[...items('departments').map(d=>[d.id,departmentPath(d.id)]),...[...new Set(items('contacts').filter(c=>!c.department).map(c=>c.group||'其他'))].map(x=>[x,x])];else if(k!=='buildings')options=items('departments').map(d=>[d.id,departmentPath(d.id)]);if(['allocations','beds'].includes(k)&&k!=='beds')options.push([MOBILE,'机动床位']);
 const pagination=['people','beds'].includes(k)&&!rotationCurrent
  ?'<div id="list-pagination" class="row-actions hidden" role="group" aria-label="列表分页"><button type="button" class="quiet small" data-list-page="-1">上一页</button><span role="status" data-page-count></span><button type="button" class="quiet small" data-list-page="1">下一页</button></div>'
  :'';
 const searchPlaceholder=k==='people'?'姓名、工号或兼任身份…':page==='beds'&&bedPlaceholders[k]?bedPlaceholders[k]:`搜索${schemas[k].label}、名称或号码…`;
 $('#content').innerHTML=(page==='beds'?bedViewSwitch()+bedTabs():'')+(buildingConfig?bedConfigTabs('buildings'):'')+(rotationCurrent?`<div class="notice">当前轮转人员 · ${state.stats.rotating} 人 · 查看日期 ${state.date}。每人一行，只列在职且当前处于有效轮转阶段的人员；完整阶段安排请查看全部轮转计划。</div>`:'')+`<section class="panel"><div class="toolbar"><input id="search" class="search" placeholder="${searchPlaceholder}" value="${esc(query)}" aria-label="搜索"><select id="filter" aria-label="分类筛选"><option value="">全部${k==='beds'?'病区':k==='departments'?'类别':['people','rotations','allocations','activities'].includes(k)?'科室':'分组'}</option>${options.map(([v,t])=>`<option value="${esc(v)}" ${v===filter?'selected':''}>${esc(t)}</option>`).join('')}</select>${['people','beds'].includes(k)&&!rotationCurrent?'<button data-action="bulk">批量调科</button>':''}${k==='beds'?'<button type="button" class="quiet" data-action="generate-beds">批量建立床位</button>':''}${k==='rotations'?'<button data-action="copy-rotations">复制轮转计划</button><button data-action="rotation-month">科室接收安排</button>':''}${['people','contacts','departments','wards','rotations'].includes(k)&&!rotationCurrent?`<select id="status-filter" aria-label="状态筛选"><option value="">全部状态</option>${k==='people'?`<option value="目前在岗" ${statusFilter==='目前在岗'?'selected':''}>目前在岗</option>`:''}${(schemas[k].fields.find(f=>f.key==='status')?.options||[]).map(v=>`<option value="${esc(v)}" ${statusFilter===v?'selected':''}>${k==='people'&&v==='在职'?'在职（含退休返聘）':esc(v)}</option>`).join('')}</select>`:''}${k==='people'?`<select id="grade-filter" aria-label="职称筛选"><option value="">全部职称</option>${gradeLevels.map(v=>`<option ${gradeFilter===v?'selected':''}>${v}</option>`).join('')}</select>`:''}<span class="count" id="row-count"></span>${pagination}</div>
 ${pagination?'<div class="selection-tools"><span role="status" id="selection-count"></span><button class="link small" type="button" id="select-results"></button><button class="link small" type="button" id="clear-selection">清空选择</button></div>':''}
 <div id="list-table"></div></section>`;
 if(ledger){
  $('#list-table').insertAdjacentHTML('beforebegin','<div class="bed-ledger-scope" id="bed-maintenance-scope"></div>');
  if(bedContext&&(k==='beds'||bedContext.department))$('#filter').disabled=true;
 }
 if(k==='departments'&&page==='departments'){
  $('#content').insertAdjacentHTML('afterbegin','<p class="small">业务科室列表 · 临床及医技科室，默认查看启用资料。职能科室请在“维护科室”中查找。</p>');
 }
 const related=departmentWorkspace.relatedPage();
 if(related&&!bedContext)$('#list-table').insertAdjacentHTML('beforebegin',`<div class="notice">来自科室管理 · ${esc(related.name)} <button class="quiet small" data-return-department="${esc(related.id)}">返回 ${esc(related.name)}</button></div>`);
 const drawFirstPage=()=>{listPage=1;drawTable();};
 if($('#status-filter'))$('#status-filter').onchange=e=>{
  statusFilter=e.target.value;
  if(k==='people'&&['#data/people/on-duty','#data/people/active'].includes(location.hash)){
   history.replaceState(history.state,'','#data/people');
   renderedRoute=location.hash;
  }
  drawFirstPage();
 };
 if(personnelTab==='people')setupPersonSummary();
 if(k==='people')$('#list-table').addEventListener('click',event=>{
  if(!event.target.closest('[data-find-all-people]'))return;
  filter=gradeFilter=$('#filter').value=$('#grade-filter').value='';
  $('#status-filter').value='';
  $('#status-filter').dispatchEvent(new Event('change'));
  $('#search').focus();
 });
 if($('#grade-filter'))$('#grade-filter').onchange=e=>{gradeFilter=e.target.value;drawFirstPage();};
 $('#search').addEventListener('input',e=>{query=e.target.value;drawFirstPage();});
 $('#filter').addEventListener('change',e=>{filter=e.target.value;selected.clear();drawFirstPage();});
 const pager=$('#list-pagination');
 if(pager)pager.addEventListener('click',event=>{
  const button=event.target.closest('[data-list-page]');
  if(!button||button.disabled)return;
  listPage+=Number(button.dataset.listPage);drawTable();
  if(button.disabled)pager.querySelector('[data-list-page]:enabled')?.focus();
 });
 drawTable();
 if(k==='people')$('#filter').insertAdjacentHTML('beforeend',`<option value="${UNASSIGNED}" ${filter===UNASSIGNED?'selected':''}>未定科／待补充</option>`);
 if(k==='activities')installActivityFilters();
 if(k==='contacts')contactsUI.mount();
}
function updateSelection(){
 const count=$('#selection-count');
 if(!count)return;
 const rows=$$('#list-table [data-select]'),header=$('#select-all');
 let checked=0;
 for(const box of rows){
  box.checked=selected.has(box.dataset.select);
  if(box.checked)checked++;
 }
 if(header){
  header.checked=checked===rows.length&&checked>0;
  header.indeterminate=checked>0&&checked<rows.length;
 }
 count.textContent='已选 '+selected.size+' 条 · 本页 '+checked+' 条'+(selected.size>checked?' · 其他页 '+(selected.size-checked)+' 条':'');
 const all=$('#select-results');
 all.textContent='选中全部 '+visibleRows.length+' 条';
 all.hidden=visibleRows.length<=LIST_PAGE_SIZE;
 all.disabled=selected.size===visibleRows.length;
 $('#clear-selection').disabled=!selected.size;
 if(personnelTab==='people')syncPersonSummary();
}
function syncTableSelection(){
 if(!$('#selection-count'))return;
 const matches=new Set(visibleRows.map(r=>r.id));
 for(const id of selected)if(!matches.has(id))selected.delete(id);
 updateSelection();
 $('#select-results').onclick=()=>{selected=new Set(matches);updateSelection();$('#clear-selection').focus();};
 $('#clear-selection').onclick=()=>{selected.clear();updateSelection();$('#select-all')?.focus();};
 const header=$('#select-all');
 if(header)header.onchange=()=>{
  for(const box of $$('#list-table [data-select]')){
   if(header.checked)selected.add(box.dataset.select);else selected.delete(box.dataset.select);
  }
  updateSelection();
 };
}
// On narrow ledgers the same cells reflow below the row identity and its actions.
function prepareLedger(table,identityColumns=1){
 if(!table)return;
 table.parentElement.classList.add('record-ledger');
 const labels=[...table.tHead.rows[0].cells].map(th=>th.textContent.replace(/ [↑↓]$/,''));
 for(const row of table.tBodies[0].rows){
  for(let i=identityColumns;i<labels.length-1;i++)row.cells[i].dataset.label=labels[i];
  if(table.dataset.personnelTable==='people'){
   const number=row.querySelector('[data-column=employee_no]');
   number.id='people-number-'+row.sectionRowIndex;
   for(const action of row.querySelectorAll('[data-detail=people],[data-edit=people]'))action.setAttribute('aria-describedby',number.id);
  }
 }
 table.addEventListener('focusin',event=>{
  const row=event.target.closest('tbody tr');
  if(row&&event.target.matches(':focus-visible'))revealWorkspaceFocus(event.target,null,row);
 });
}
function drawTable(){const focusedSort=document.activeElement?.dataset.sort;const k=entity();visibleRows=listRows(k);if(k==='contacts')visibleRows=contactsUI.filterRows(visibleRows);if(sortKey)visibleRows.sort((a,b)=>String(a[sortKey]??'').localeCompare(String(b[sortKey]??''),'zh-CN',{numeric:true})*(sortAsc?1:-1));$('#row-count').textContent=`${visibleRows.length} ${rotationCurrent?'人':'条记录'}`;
 if(page==='beds')renderBedScope();
 const exportButton=$('[data-action="export"]');if(exportButton)exportButton.disabled=visibleRows.length===0;
 if(k==='contacts'){contactsUI.draw(visibleRows);return;}
 const pager=$('#list-pagination');
 let displayedRows=visibleRows;
 if(pager){
  const pageCount=Math.max(1,Math.ceil(visibleRows.length/LIST_PAGE_SIZE));
  listPage=Math.min(listPage,pageCount);
  const start=(listPage-1)*LIST_PAGE_SIZE;
  displayedRows=visibleRows.slice(start,start+LIST_PAGE_SIZE);
  pager.classList.toggle('hidden',pageCount===1);
  pager.querySelector('[data-list-page="-1"]').disabled=listPage===1;
  pager.querySelector('[data-list-page="1"]').disabled=listPage===pageCount;
  pager.querySelector('[data-page-count]').textContent='第 '+listPage+' / '+pageCount+' 页';
 }
 const displayColumns=k==='departments'&&page==='data'?[['科室名称','name'],['上级科室','parent'],['类别','category'],['状态','status']]:columns[k];
 if(!visibleRows.length&&rotationCurrent){$('#list-table').innerHTML=empty('暂无匹配的当前轮转人员','可以调整筛选或查看其他日期；完整安排请进入全部轮转计划。');return;}
 if(!visibleRows.length&&k==='people'&&(query||filter||gradeFilter||statusFilter)){
  const limited=filter||gradeFilter||statusFilter;
  $('#list-table').innerHTML=empty('没有匹配的记录',limited?'可保留搜索内容，取消科室、状态和职称限制，查找退休、离职等人员。':'请核对姓名、工号和查看日期。档案从生效当天起可查。',limited?'<button type="button" data-find-all-people>在全部人员中查找</button>':'');
  syncTableSelection();return;
 }
 if(!visibleRows.length){syncTableSelection();$('#list-table').innerHTML=empty(query||filter?'没有匹配的记录':'还没有'+schemas[k].label+'资料','可以手动新增，或下载模板填写后导入。');return;}
 $('#list-table').innerHTML=`<div class="table-wrap"><table ${personnelTab?`data-personnel-table="${k}"`:''}><thead><tr>${['beds','people'].includes(k)&&!rotationCurrent?'<th><label class="select-hit"><input type="checkbox" id="select-all" aria-label="选择本页" title="选择本页"></label></th>':''}${displayColumns.map(([h,key])=>`<th data-column="${key}" ${sortKey===key?`aria-sort="${sortAsc?'ascending':'descending'}"`:''}><button class="quiet small" data-sort="${key}">${h}${sortKey===key?(sortAsc?' ↑':' ↓'):''}</button></th>`).join('')}<th>操作</th></tr></thead><tbody>${displayedRows.map(r=>`<tr>${['beds','people'].includes(k)&&!rotationCurrent?`<td><label class="select-hit"><input type="checkbox" class="selection" data-select="${esc(r.id)}" ${selected.has(r.id)?'checked':''} aria-label="选择 ${esc(r.name||r.number)}${k==='people'?'，工号 '+esc(r.employee_no):''}"></label></td>`:''}${displayColumns.map(([,key])=>`<td data-column="${key}">${cell(k,r,key)}</td>`).join('')}<td><div class="row-actions">${personnelTab==='people'?personSummaryButton(r):''}<button class="link" data-detail="${r._person?'people':k}" data-id="${esc(r.id)}">详情</button><button class="quiet small" data-edit="${r._person?'people':k}" data-id="${esc(r.id)}">编辑</button></div></td></tr>`).join('')}</tbody></table></div>`;
 if(k==='people')prepareLedger($('#list-table [data-personnel-table="people"]'),3);
 if(focusedSort)$$('[data-sort]').find(b=>b.dataset.sort===focusedSort)?.focus({preventScroll:true});
 syncTableSelection();
}
function cell(k,r,key){if(['phone','short_phone'].includes(key))return `<span class="phone">${esc(r[key]||'—')}</span>`+(k==='contacts'&&key==='phone'&&r.extra?`<span class="subtext phone-purpose">${esc(r.extra)}</span>`:'');if(k==='beds'&&['building','floor'].includes(key))return esc(find('wards',r.ward)?.[key]||'—');if(['name','number'].includes(key))return `<button class="link" data-detail="${r._person?'people':k}" data-id="${esc(r.id)}">${esc(r[key])}</button>`;if(k==='departments'&&key==='locations')return esc([...(r.inpatient_locations||[]),r.locations].filter(Boolean).join('；')||'—');
 if(key==='status'){
  if(k!=='people')return statusBadge(r);
  const role=r.qc_role?`<small class="subtext">${esc(r.qc_role)}</small>`:'';
  return statusBadge(r)+personActivityBadges(r)+(r.needs_completion?badge('资料待补充','amber'):'')+role;
 }
 if(key==='current_status')return badge(r[key],r[key]==='到期未确认'?'amber':'');
 if(k==='activities'&&key==='person'){
  const p=find('people',r.person);
  return ref('people',r.person)+`<small class="subtext">${esc(p?.employee_no)} · ${esc(departmentPath(p?.current_department)||'未定科')}</small>`;
 }
 if(k==='activities'&&key==='destination')return esc(activityDestination(r));
 if(key==='current_department')return ref('departments',r[key])+(r.rotation_label?' '+badge(r.rotation_label,'amber'):'');if(key==='department')return ref('departments',r[key])+(k==='contacts'&&!r[key]?esc(r.group||''): '');if(key==='parent')return ref('departments',r[key]);if(key==='director'||key==='person')return ref('people',r[key]);if(key==='ward')return ref('wards',r[key]);return esc(r[key]||'—');}
function fieldInput(f,value,view=state){let control='';if(f.kind==='select'||f.kind==='ref'||f.options&&f.key==='position'){let opts=f.kind==='select'||f.key==='position'?f.options.map(x=>[x,x]):(view.data[f.options]||[]).map(x=>[x.id,(x.employee_no?x.employee_no+' · ':'')+(f.options==='departments'?departmentPath(x.id,view):(x.name||x.number))+(x.status==='停用'?'（停用）':'')]);if(f.kind==='ref'&&value&&![UNASSIGNED,MOBILE].includes(value)&&!opts.some(([v])=>v===String(value)))opts.push([String(value),name(f.options,value)+'（该日期尚未建档）']);if(f.key==='position'&&value&&!opts.some(([v])=>v===String(value)))opts.push([String(value),String(value)+'（原有资料）']);control=`<select name="${f.key}" ${f.required?'required':''}><option value="">${f.key==='position'?'未填写':f.key==='qc_role'?'无兼任':'请选择'}</option>${opts.map(([v,t])=>`<option value="${esc(v)}" ${String(value)===v?'selected':''}>${esc(t)}</option>`).join('')}</select>`;}else if(f.kind==='textarea')control=`<textarea name="${f.key}">${esc(value)}</textarea>`;else control=`<input name="${f.key}" type="${f.kind==='date'?'date':f.kind==='number'?'number':'text'}" value="${esc(value)}" ${f.required?'required':''} ${f.kind==='number'?'min="0" step="1"':''}>`;
 return `<label class="field ${f.kind==='textarea'?'full':''}"><span>${f.label}${f.required?' *':''}</span>${control}</label>`;}
const personChangeModes={
 department:{label:'调整科室',fields:['department','completed_date'],help:'调整人员正式所属科室；轮转期间换科请维护轮转计划，正式定科仍使用“正式定科”入口。'},
 professional:{label:'职称／职务变更',fields:['title','grade','position','qc_role'],help:'核对职称、职务和兼任身份。兼任科室质控员时保留原职务。'},
 status:{label:'在职状态变更',fields:['status'],help:'请选择在职、退休返聘、退休或离职。退休返聘计入在职。退休／离职不删除档案；如担任负责人或仍有未结束安排，请先处理关联记录。'}
};
function personChangeActions(person){return `<section class="person-change-actions" aria-label="人员变动"><div><h3>人员变动</h3><p>选择本次维护事项，核对生效日期后保存。</p></div><div class="actions"><button data-person-change="department" data-id="${esc(person.id)}">调整科室</button><button data-person-change="professional" data-id="${esc(person.id)}">职称／职务</button><button data-person-change="status" data-id="${esc(person.id)}">${isEmployed(person)?'退休／离职':'在职状态'}</button></div></section>`;}
function editorFields(k,initial,view=state,compact=false,moreOpen=false,personChange=''){
 const fields=schemas[k].fields,draw=f=>{
 if(k==='wards'&&['building','floor'].includes(f.key)){
 const buildings=view.data.buildings||[],b=buildings.find(b=>b.name===initial.building);
 const values=f.key==='building'?buildings.filter(b=>b.status==='启用'||b.name===initial.building).map(b=>[b.name,b.name+(b.aliases?'（'+b.aliases+'）':'')]):(b?Array.from({length:b.floors},(_,i)=>[(i+1)+'层',(i+1)+'层']):[]);
 if(initial[f.key]&&!values.some(([v])=>v===initial[f.key]))values.push([initial[f.key],initial[f.key]+'（原记录）']);
 return `<label class="field"><span>${f.label} *</span><select name="${f.key}" required><option value="">请选择</option>${values.map(([v,t])=>`<option value="${esc(v)}" ${v===initial[f.key]?'selected':''}>${esc(t)}</option>`).join('')}</select></label>`;
 }
 if(k==='departments'&&f.key==='director'){
  const scope=(view.data.departments||[]).find(d=>d.id===editorContext?.id)?.leader_scope_department_ids||[];
  const choices=(view.data.people||[]).filter(p=>isEmployed(p)&&!p.qc_role&&scope.includes(p.department));
  return fieldInput(f,initial.director||'',{...view,data:{...view.data,people:choices}});
 }
 if(k==='departments'&&f.key==='parent'){
  const choices=(view.data.departments||[]).filter(d=>!d.parent&&d.id!==editorContext?.id);
  return fieldInput({...f},initial.parent||'',{...view,data:{...view.data,departments:choices}});
 }
 if(k==='people'&&f.key==='qc_role')return fieldInput(f,initial.qc_role||'',view).replace('</label>','<small>限在职或退休返聘医生。科主任及科室负责人不兼任。</small></label>');
 if(k==='people'&&f.key==='completed_date')return fieldInput(f,initial[f.key]??'',view).replace('</label>','<small>填写实际正式定科日期，可早于本次生效日期。补录旧日期不回溯修改科室历史；未定科可留空。</small></label>');
 return fieldInput(f,initial[f.key]??'',view);
 };
 const mode=k==='people'?personChangeModes[personChange]:null;
 if(mode){
  const person=editorContext.row||{},department=(view.data.departments||[]).find(d=>d.id===person.department);
  const primary=initial.qc_role&&!mode.fields.includes('qc_role')?[...mode.fields,'qc_role']:mode.fields;
  return `<div class="field full person-change-context"><strong>${esc(person.name)} · ${esc(person.employee_no)}</strong><span>基准所属科室：${esc(department?.name||(person.department===UNASSIGNED?'未定科':'待补充'))} · 在职状态：${esc(person.status)}</span><p>${esc(mode.help)}</p></div>`+primary.map(key=>draw(fields.find(f=>f.key===key))).join('')+`<details id="person-more" class="field full more-person-fields" ${moreOpen?'open':''}><summary>其他档案资料（保留原值，可展开核对）</summary><div class="form-grid">${fields.filter(f=>!primary.includes(f.key)).map(draw).join('')}</div></details>`;
 }
 if(k==='people'&&compact){
  const common=['employee_no','name','category','department','completed_date','title','grade','position','status','qc_role','phone','short_phone'];
  return '<h3 class="field full">基本与常用信息</h3>'+common.map(key=>draw(fields.find(f=>f.key===key))).join('')+`<details id="person-more" class="field full more-person-fields" ${moreOpen?'open':''}><summary>更多档案：专业、学历、轮转及备注</summary><div class="form-grid">${fields.filter(f=>!common.includes(f.key)).map(draw).join('')}</div></details>`;
 }
 if(k==='people'){
  const basic=['employee_no','name','category','department','completed_date','position','status','qc_role','phone','short_phone'];
  return '<h3 class="field full">基本资料</h3>'+basic.map(key=>draw(fields.find(f=>f.key===key))).join('')+'<h3 class="field full">专业、联系与轮转资料</h3>'+fields.filter(f=>!basic.includes(f.key)).map(draw).join('');
 }
 if(k==='contacts')return '<p id="contact-editor-help" class="field full">公用电话：填写电话名称、联系人及所属科室；例如“仓库电话”、联系人“张某”。个人电话：姓名填在名称中，已有人员档案可关联。多个部门可以共用同一号码。其他部门／分组仅用于尚未建立科室的临时归类，别名请在科室资料维护。</p>'+['kind','name','contact_name','department','phone','short_phone','extra','person','group','status','notes'].map(key=>draw(fields.find(f=>f.key===key))).join('');
 if(k==='departments')return fields.filter(f=>['name','category','parent','status','director'].includes(f.key)).map(draw).join('')+'<details class="field full advanced-department"><summary>更多资料：位置、别名和备注</summary><div class="form-grid">'+fields.filter(f=>!['name','category','parent','status','director'].includes(f.key)).map(draw).join('')+'</div></details>';
 return fields.map(draw).join('');
}
let editorContext=null,editorSequence=0;
function editorDiff(baseline,data,fields){return fields.filter(f=>String(baseline[f.key]??'').trim()!==String(data[f.key]??'').trim()).map(f=>({key:f.key,label:f.label,before:baseline[f.key]??'',after:data[f.key]??''}));}
function editorData(){
 const c=editorContext;
 return Object.fromEntries(schemas[editEntity].fields.map(({key})=>[
  key,c?.plan&&key!==c.plan.mode?(c.baseline[key]??''):$('#editor [name="'+key+'"]').value
 ]));
}
async function loadEditorBaseline(entity,id,effective){const view=await api('/api/state?date='+encodeURIComponent(effective));return {view,row:id?(view.data[entity]||[]).find(r=>r.id===id):null};}
function ensureEditorConfirmation(){
 if($('#edit-confirm'))return;
 document.body.insertAdjacentHTML('beforeend',`<dialog id="edit-confirm" aria-labelledby="edit-confirm-title"><div class="dialog-head"><h2 id="edit-confirm-title">核对本次修改</h2><button type="button" id="edit-confirm-close" class="close" aria-label="返回修改">×</button></div><section id="edit-preview" class="edit-preview" hidden></section><div class="dialog-foot"><button type="button" id="edit-confirm-back" autofocus>返回修改</button><button type="submit" form="edit-form" id="edit-confirm-save" class="primary">确认保存</button></div></dialog>`);
 const back=()=>requestDialogDismiss(editorContext?.reviewDialog?$('#editor'):$('#edit-confirm'));
 $('#edit-confirm-back').onclick=back;$('#edit-confirm-close').onclick=back;
}
// 从人员详情进入时，借用原核对内容作为抽屉内的下一步，保存完成前不关闭编辑器。
function showEditorReview(context){
 const dialog=$('#edit-confirm');
 if(context.peopleDrawer&&context.ledgerDetail){
  const step=document.createElement('section');
  context.reviewDialog=dialog;
  dialog.remove();
  step.id=dialog.id;
  step.append(...dialog.children);
  $('#edit-form').hidden=true;
  $('#editor').append(step);
  $('#editor').setAttribute('aria-labelledby','edit-confirm-title');
 }else{
  if(context.plan)$('#editor').close();
  showAppDialog(dialog);
 }
 $('#edit-confirm-back').focus();
}
function closeEditorReview(context){
 const step=$('#edit-confirm');
 if(!context.reviewDialog){step?.close();return;}
 const dialog=context.reviewDialog;
 step.remove();
 dialog.append(...step.children);
 document.body.append(dialog);
 context.reviewDialog=null;
 $('#editor').setAttribute('aria-labelledby','edit-title');
 $('#edit-form').hidden=false;
}
function clearEditorPreview(){if(!editorContext)return;editorContext.fingerprint='';closeEditorReview(editorContext);const preview=$('#edit-preview');if(preview){preview.hidden=true;preview.innerHTML='';}$('#editor button[type=submit]').textContent='核对并保存';}
function editorMissingReferences(c,data){return schemas[c.entity].fields.filter(f=>f.kind==='ref'&&data[f.key]&&![UNASSIGNED,MOBILE].includes(data[f.key])&&!(c.view.data[f.options]||[]).some(r=>r.id===data[f.key])).map(f=>`${f.label}“${name(f.options,data[f.key])}”在 ${c.effective} 尚未建档，请先补齐对应资料的早期历史，或选择当日已有记录。`).join(' ');}
function editorSavePayload(c){
 const data=editorData(),changes=[{entity:c.entity,id:c.id,data,effective:c.effective}];
 if(c.entity==='people'&&c.id&&$('#set-department-leader')?.checked){
  const department=(c.view.data.departments||[]).find(d=>d.id===data.department);
  if(!department)throw Error('请先选择正式所属科室');
  const payload=Object.fromEntries(schemas.departments.fields.map(f=>[f.key,department[f.key]||'']));payload.director=c.id;
  changes.push({entity:'departments',id:department.id,data:payload,effective:c.effective});
 }
 return {changes,revision:c.revision,reason:$('#editor [name=_reason]').value||'手动维护'};
}

function enabledBuildingWards(building,view){
 if(!building)return [];
 const uniqueName=view.data.buildings.filter(row=>row.name===building.name).length===1;
 return view.data.wards.filter(ward=>ward.status==='启用'&&(ward.building_id?ward.building_id===building.id:uniqueName&&ward.building===building.name));
}
function renderEditorFields(initial,reason=''){
 const c=editorContext,k=c.entity,rows=key=>c.view.data[key]||[];
 $('#form-fields').innerHTML=editorFields(k,initial,c.view,c.compact,$('#person-more')?.open||false,c.personChange)+`<label class="field"><span>本次生效／基准日期 *</span><input type="date" name="_effective" value="${esc(c.effective)}" required><small>正在查看 ${esc(state.date)}；本次修改于所选日期生效。</small></label><label class="field"><span>修改原因</span><input name="_reason" value="${esc(reason)}" placeholder="如首次建档、调科、资料纠错"></label><div class="field full small">未来已有安排不会自动重写；历史记录保留。${k==='people'?'未定科请选择“未定科”，职务可留空。轮转换科请调整轮转计划。':''}${k==='activities'?'预计结束日包含当天；返回日期是已回岗的第一天。':''}</div>`;
 if(k==='wards'){
  const building=$('#editor [name=building]'),floor=$('#editor [name=floor]');
  building.onchange=()=>{const b=rows('buildings').find(b=>b.name===building.value),old=floor.value;
   const values=b?Array.from({length:b.floors},(_,i)=>(i+1)+'层'):[];
   floor.innerHTML='<option value="">请选择</option>'+values.map(v=>`<option value="${v}">${v}</option>`).join('');floor.value=values.includes(old)?old:'';
   editorDirty=true;clearEditorPreview();
  };
 }
 if(k==='buildings'){
  const wards=enabledBuildingWards(c.row,c.view);
  if(wards.length){
   const status=$('#editor [name=status]');
   const impact=document.createElement('div');
   impact.className='notice field full building-disable-impact';
   impact.innerHTML=`<strong>${esc(c.effective)} 仍有关联的启用病区</strong><ul>${wards.map(ward=>`<li>${c.effective===state.date?`<button type="button" class="link" data-blocking-ward="${esc(ward.id)}">${esc(ward.name)}</button>`:esc(ward.name)} · ${esc(ward.floor)}</li>`).join('')}</ul>`;
   status.closest('label').after(impact);
   const update=()=>{impact.classList.toggle('hidden',status.value!=='停用');};
   status.addEventListener('change',update);
   update();
  }
 }
 if(['allocations','beds'].includes(k))$('#editor [name=department]').insertAdjacentHTML('beforeend',`<option value="${MOBILE}" ${initial.department===MOBILE?'selected':''}>机动床位</option>`);
 if(k==='people'&&c.id)$('#form-fields').insertAdjacentHTML('beforeend','<label class="field full leader-opt-in"><span><input type="checkbox" id="set-department-leader"> 同时设为所属科室负责人（需核对确认，可能替换原负责人）</span></label>');
 if(k==='people'){$('#editor [name=department]').insertAdjacentHTML('beforeend',`<option value="${UNASSIGNED}" ${initial.department===UNASSIGNED?'selected':''}>未定科</option>`);}
 if(k==='contacts'){
  const kind=$('#editor [name=kind]'),person=$('#editor [name=person]');
  const explain=()=>{const publicPhone=kind.value==='公用';$('#editor [name=name]').closest('label').querySelector('span').textContent=publicPhone?'公用电话名称 *':'个人姓名 *';person.closest('label').hidden=publicPhone&&!person.value;};
  kind.onchange=()=>{explain();editorDirty=true;clearEditorPreview();};explain();
 }
 if(k==='departments'){
  if(c.id&&(page!=='data'||c.advanced))$('#editor .advanced-department').open=true;
  const locations=[...new Set([...rows('wards').map(w=>w.building+' / '+w.floor),...rows('departments').flatMap(d=>(d.locations||'').split('\n').filter(Boolean))])];
  $('#editor [name=locations]').insertAdjacentHTML('afterend',`<div class="calendar-row">${locations.map(l=>`<label><input type="checkbox" data-location="${esc(l)}" ${(initial.locations||'').split('\n').includes(l)?'checked':''}> ${esc(l)}</label>`).join('')}</div>`);
 }
 $('#editor [name=_effective]').onchange=e=>reloadEditorDate(e.target.value);

 if(k==='activities'){
  $('#editor [name=returned]').onchange=e=>{if(e.target.value)reloadEditorDate(e.target.value,true);};
  const kind=$('#editor [name=kind]'),host=$('#editor [name=host_department]'),task=$('#editor [name=support_task]');
  const update=()=>{
   host.closest('label').hidden=kind.value!=='培训'&&!host.value;
   task.closest('label').hidden=kind.value!=='外派'&&!task.value;
  };
  host.insertAdjacentHTML('afterend','<small>院内跨科可选。保留原正式归属、定科日期和统计科室。</small>');
  const projects=[...new Set(rows('activities').map(a=>a.support_task).filter(Boolean))];
  task.setAttribute('list','support-tasks');
  task.insertAdjacentHTML('afterend',`<datalist id="support-tasks">${projects.map(label=>`<option value="${esc(label)}"></option>`).join('')}</datalist><small>同一任务可分批派出，按通知分别登记。</small>`);
  kind.onchange=update;update();
 }
 clearEditorPreview();
}
async function reloadEditorDate(effective,keepChoice){
 const c=editorContext;if(!c)return;
 const sourceEffective=c.effective;
 const before=editorData(),patch=Object.fromEntries(editorDiff(c.baseline,before,schemas[c.entity].fields).map(d=>[d.key,d.after]));
 const keep=c.correction||!Object.keys(patch).length|| (keepChoice??confirm('生效日期已改变。保留刚才修改的字段吗？取消将读取该日期的原资料。'));
 const reason=$('#editor [name=_reason]').value,sequence=++editorSequence;c.loading=true;c.effective=effective;clearEditorPreview();
 $('#editor [name=_effective]').value=effective;
 $('#editor button[type=submit]').disabled=true;
 for(const field of $$('#form-fields input:not([name=_effective]),#form-fields select,#form-fields textarea'))field.disabled=true;
 try{
  if(!effective)throw Error('请选择本次生效日期');
  const {view,row}=await loadEditorBaseline(c.entity,c.id,effective);if(sequence!==editorSequence||editorContext!==c)return;
  if(c.id&&!row&&!c.correction){
   $('#form-error').innerHTML='该日期早于此记录建档日期。可保留当前填写资料，按此日期补录历史；已有后续版本不会自动重写。 <button type="button" id="editor-backfill">以当前资料补录此日期</button>';
   $('#editor-backfill').onclick=()=>{c.correction={effective:sourceEffective,payload:before};c.compact=false;c.personChange='';$('#edit-title').textContent='补录早期历史';editorDirty=true;reloadEditorDate(effective,true);};
   return;
  }
  c.view=view;c.row=row;c.baseline=row||{};c.revision=view.revision;c.loading=false;
  const initial={...c.defaults,...c.baseline,...(c.correction?c.correction.payload:{}),...(keep?patch:{})};
  renderEditorFields(initial,reason);$('#form-error').textContent=editorMissingReferences(c,initial);$('#editor button[type=submit]').disabled=false;
 }catch(error){if(sequence===editorSequence&&editorContext===c){c.loading=true;$('#form-error').textContent=error.message;}}
}
function restoreLedgerDetail(context){
 const origin=context?.ledgerDetail;
 if(!origin||origin.route!==location.hash||workstationLocked)return;
 if(context.peopleDrawer&&origin.sequence!==detailSequence)return;
 const dialog=$('#detail');
 if(dialog.dataset.entity!==origin.entity||dialog.dataset.id!==origin.id)return;
 showAppDialog(dialog);
 if(origin.trigger?.isConnected)origin.trigger.focus({preventScroll:true});
}
async function openEditor(k,id=null,preset={},options={}){
 const sequence=++editorSequence,effective=preset._effective||today();
 const sourceDetail=$('#detail'),trigger=document.activeElement;
 const peopleDrawer=personnelTab==='people'&&!options.plan&&
  (k==='people'||sourceDetail.open&&sourceDetail.dataset.entity==='people');
 const ledgerRoute=usesBedDrawer(k)||peopleDrawer?location.hash:null;
 const ledgerDetail=ledgerRoute&&sourceDetail.open&&sourceDetail.matches('.bed-ledger-drawer,.person-ledger-drawer')
  ?{route:ledgerRoute,entity:sourceDetail.dataset.entity,id:sourceDetail.dataset.id,trigger,sequence:detailSequence}:null;
 const editor=$('#editor');
 editor.classList.toggle('bed-ledger-drawer',Boolean(ledgerRoute)&&!peopleDrawer);
 editor.classList.toggle('person-ledger-drawer',peopleDrawer);
 if(k==='contacts'){editorDirty=false;editorContext=null;}
 contactsUI.beginEditor(k);
 let loaded;try{loaded=options.plan?.loaded||await (k==='contacts'?contactsUI.withDeadline(loadEditorBaseline(k,id,effective)):loadEditorBaseline(k,id,effective));
  if(k==='settings'&&ledgerRoute&&!id&&loaded.view.data.settings[0]){
   loaded.row=loaded.view.data.settings[0];
   id=loaded.row.id;
   preset={...preset,name:loaded.row.name};
  }
  if(id&&!loaded.row&&!options.correction)throw Error('该日期尚无此记录，请核对生效日期。');
 }catch(error){
  if(k==='contacts'&&sequence===editorSequence){contactsUI.editorError(error,()=>openEditor(k,id,preset,options));return;}
  throw error;
 }if(sequence!==editorSequence||(ledgerRoute&&ledgerRoute!==location.hash))return;
 // A pending read must never replace a newer detail, even when the two people have the same name.
 if(peopleDrawer&&(ledgerDetail?(!sourceDetail.open||ledgerDetail.sequence!==detailSequence):sourceDetail.open||!trigger.isConnected))return;
 contactsUI.editorReady();
 editEntity=k;editId=id;editorDirty=false;
 const defaults={count_mode:'床位明细',status:k==='people'?'在职':['rotations','activities'].includes(k)?'有效':'启用',kind:k==='activities'?'请假':'个人',off_duty:'脱岗',category:k==='people'?'医生':'临床'};
 editorContext={entity:k,id,effective,view:loaded.view,row:loaded.row,baseline:loaded.row||{},revision:loaded.view.revision,correction:options.correction||null,advanced:preset._advanced,compact:k==='people'&&!!id&&!options.correction&&!options.full,personChange:k==='people'&&id&&!options.correction&&!options.full&&personChangeModes[options.personChange]?options.personChange:'',defaults,loading:false,fingerprint:'',ledgerRoute,ledgerDetail,peopleDrawer};
 $('#edit-title').textContent=editorContext.personChange?personChangeModes[editorContext.personChange].label+' · '+loaded.row.name:options.correction?'依据历史版本纠错':(id?'维护':'新增')+schemas[k].label;$('#form-error').textContent='';
 if(peopleDrawer&&k==='people'&&loaded.row){
  $('#edit-title').textContent=(editorContext.personChange?personChangeModes[editorContext.personChange].label:$('#edit-title').textContent)+' · '+loaded.row.employee_no+' '+loaded.row.name;
 }
 ensureEditorConfirmation();
 $('#form-fields').innerHTML='';
 if(options.plan){
  editorContext.plan=options.plan;
  renderPlanFields(editorContext);
 }else renderEditorFields({...defaults,...editorContext.baseline,...(options.correction?.payload||{}),...preset},options.correction?'依据历史版本纠错':(editorContext.personChange?personChangeModes[editorContext.personChange].label:''));
 $('#editor button[type=submit]').disabled=false;
 if(ledgerDetail)sourceDetail.close();
 showAppDialog(editor);
 if(options.plan)$('#editor [name="'+options.plan.mode+'"]').focus();
 if(editorContext.personChange)$('#editor [name="'+personChangeModes[editorContext.personChange].fields[0]+'"]').focus();
 if(options.correction)editorDirty=true;
}
$('#edit-form').addEventListener('invalid',event=>{const fold=event.target.closest('details');if(fold)fold.open=true;},true);
$('#edit-form').addEventListener('input',()=>{editorDirty=true;clearEditorPreview();});
$('#edit-form').addEventListener('submit',async e=>{
 e.preventDefault();const c=editorContext;if(!c||c.loading||c.busy)return;
 if(c.plan&&(!activePlan(c.plan)||today()!==c.plan.source.date)){
  resetPlanEditor();planMessage(c.plan,'日期已变，请刷新名单后重新选择。');return;
 }
 const data=editorData(),effective=c.effective,reason=$('#editor [name=_reason]').value||'手动维护',btn=e.submitter;
 c.busy=true;btn.disabled=true;const buttonLabel=btn.textContent;btn.textContent=c.fingerprint?'正在保存…':'正在核对…';$('#edit-form').setAttribute('aria-busy','true');
 try{
  if(c.entity==='people'&&c.id){const p=c.row||{};if(p.rotation_label&&data.department!==p.department&&!data.completed_date)throw Error('正在轮转的人员请通过轮转计划换科，正式定科请填写正式定科日期');if(data.completed_date&&data.completed_date!==c.baseline.completed_date&&data.completed_date>effective)throw Error('正式定科日期不能晚于本次生效日期');}
  if(c.plan&&effective<c.row.effective){
   throw Error('所选返回日早于这条安排的当前版本。请从人员管理核对历史版本后再登记。');
  }
  const missing=editorMissingReferences(c,data);if(missing)throw Error(missing);
  const payload=editorSavePayload(c);
  const fingerprint=JSON.stringify(payload);
  if(c.fingerprint!==fingerprint||btn.id!=='edit-confirm-save'||!(c.reviewDialog||$('#edit-confirm').open)){
   await api('/api/save',{...payload,preview:true});
   if(editorContext!==c||!$('#editor').open||JSON.stringify(editorSavePayload(c))!==fingerprint)return;
   const label=(key,value)=>{const f=schemas[c.entity].fields.find(f=>f.key===key);if(f.kind!=='ref')return esc(value||'—');if(value===MOBILE)return '机动床位';if(value===UNASSIGNED)return '未定科';const r=(c.view.data[f.options]||[]).find(r=>r.id===value);return esc(r?.name||r?.employee_no||value||'—');};
   const diff=editorDiff(c.baseline,data,schemas[c.entity].fields);
   if(payload.changes.length>1){const dep=(c.view.data.departments||[]).find(d=>d.id===data.department);diff.push({key:'name',label:dep.name+' · 负责人',before:(c.view.data.people||[]).find(p=>p.id===dep.director)?.name||'未指定',after:data.name});}
   if(c.plan&&today()!==c.plan.source.date){
    resetPlanEditor();planMessage(c.plan,'日期已变，请刷新名单后重新选择。');return;
   }
   if(c.plan){
    if(diff.length!==1||diff[0].key!==c.plan.mode)throw Error('请核对本次变更的日期。');
    $('#edit-preview').innerHTML=planReview(c,diff[0],reason);
    $('#edit-preview').scrollTop=0;
   }else $('#edit-preview').innerHTML=`<p>查看日期：${esc(state.date)} · 本次生效日期：${esc(effective)}${c.correction?' · 历史来源：'+esc(c.correction.effective):''}</p>${c.id&&!c.row?'<p>此纠错将补入该日期尚不存在的早期版本。</p>':''}<div class="table-wrap"><table><thead><tr><th>字段</th><th>原资料</th><th>本次资料</th></tr></thead><tbody>${diff.map(d=>`<tr><td>${esc(d.label)}</td><td>${label(d.key,d.before)}</td><td>${label(d.key,d.after)}</td></tr>`).join('')||'<tr><td colspan="3">资料没有变化</td></tr>'}</tbody></table></div><p class="small">确认后保存；未来已有版本不会自动重写。</p>`;
   if(c.peopleDrawer){
    const person=c.entity==='people'?c.row||data:c.view.data.people.find(p=>p.id===data.person);
    if(person){
     const identity=document.createElement('strong');
     identity.className='person-review-identity';
     identity.textContent='工号 '+person.employee_no+' · '+person.name;
     $('#edit-preview').prepend(identity);
    }
    $('#edit-preview').scrollTop=0;
   }
   $('#edit-preview').hidden=false;c.fingerprint=fingerprint;$('#form-error').textContent='';
   showEditorReview(c);return;
  }
  for(const button of $$('#edit-confirm button'))button.disabled=true;
  const saved=await api('/api/save',payload);editorDirty=false;closeEditorReview(c);$('#editor').close();++editorSequence;
  if(c.plan){
   c.plan.result=c.plan.item.kind+(c.plan.mode==='returned'?'已登记返回。':'已延期。');
   resetPlanEditor();await syncPlanList(c.plan);return;
  }
  restoreLedgerDetail(c);
  try{await refresh();}
  catch(error){
   if(!c.peopleDrawer)throw error;
   if(workstationLocked||editorContext!==c)return;
   // 保存已完成。读回失败时退出旧档案，防止把旧值当成未保存的草稿。
   if(c.ledgerRoute===location.hash){
    if(c.ledgerDetail?.sequence===detailSequence)requestDialogDismiss($('#detail'));
    if(!topAppDialog()){
     syncPersonSummary('');
     $('#search')?.focus();
    }
   }
   toast('资料已保存，页面刷新失败。请重新加载后核对。');
   return;
  }
  if(c.peopleDrawer&&(workstationLocked||editorContext!==c))return;
  if(c.entity==='contacts')contactsUI.saved(saved.ids[0],!c.id);
  const archived=c.entity==='people'&&data.status!==c.baseline.status&&['退休','离职'].includes(data.status);
  const message=(c.personChange?personChangeModes[c.personChange].label:'资料')+'已保存，生效日期 '+effective+(archived?'。可在人员管理的“全部人员”按工号查档。':'');
  let receiptCell=null;
  if(c.ledgerRoute===location.hash){
   const rowEdit=`[data-edit="${c.entity}"][data-id="${CSS.escape(saved.ids[0])}"]`;
   const detailOpen=c.ledgerDetail&&$('#detail').open;
   const activeLedger=detailOpen?$('#detail'):$('#list-table');
   const fallback=detailOpen?$('#detail [data-close]'):$(`#actions [data-new="${c.entity}"], #actions [data-edit="${c.entity}"]`);
   let target=activeLedger?.querySelector(rowEdit)||fallback;
   if(c.peopleDrawer){
    if(detailOpen){
     if(activeLedger.dataset.id!==c.ledgerDetail.id||activeLedger.dataset.entity!==c.ledgerDetail.entity)return;
     const trigger=c.ledgerDetail.trigger;
     const action=[...trigger.attributes].filter(a=>a.name.startsWith('data-'))
      .map(a=>`[${a.name}="${CSS.escape(a.value)}"]`).join('');
     target=action&&activeLedger.querySelector(action)||target;
    }else if(c.id&&!activeLedger?.querySelector(rowEdit))target=$('#search');
   }
   if(c.entity==='allocations'&&!detailOpen&&target?.matches(rowEdit)){
    receiptCell=target.closest('td');
    if(receiptCell)saveReceipt(receiptCell,'beforeend',message);
   }
   const revealRow=c.peopleDrawer||c.entity==='allocations';
   target?.focus({preventScroll:!revealRow});
   if(revealRow&&target?.closest('tr'))revealWorkspaceFocus(target,null,target.closest('tr'));
  }
  if(c.entity==='departments'&&!$('#detail').open)$(`#workspace-department [data-edit="departments"][data-id="${CSS.escape(c.id)}"]`)?.focus({preventScroll:true});
  if(!receiptCell)toast(message);
 }catch(error){
  if(editorContext===c){
   if(c.plan&&(error.status===409||btn.id==='edit-confirm-save'&&!error.status)){
    resetPlanEditor();
    planMessage(c.plan,error.status===409?'资料已更新，本次未保存。请刷新名单后重新选择。':'没有收到完整的保存结果。请先刷新名单核对，避免重复提交。');
   }else{
    clearEditorPreview();
    if(c.plan&&!$('#editor').open)showAppDialog($('#editor'));
    $('#form-error').textContent=error.message;
    if(c.peopleDrawer&&c.ledgerDetail&&btn.id==='edit-confirm-save')$('#edit-form button[type=submit]').focus();
   }
  }
 }finally{c.busy=false;if(editorContext===c){for(const button of $$('#edit-confirm button'))button.disabled=false;btn.disabled=c.loading;if(btn.textContent==='正在保存…'||btn.textContent==='正在核对…')btn.textContent=buttonLabel;}$('#edit-form').removeAttribute('aria-busy');}
});
let departmentScope='all',departmentTab='people',bedContext=null,pendingBedContext=null,detailSequence=0,detailTrail=[];
const departmentMembers=(departmentId,scope='all',view=state)=>(view.data.people||[]).filter(p=>isEmployed(p)&&departmentContains(departmentId,p.current_department,view)&&(scope==='all'||(scope==='off_duty'?p.off_duty:!p.off_duty)));
function departmentBedGroups(departmentId,view=state,groupKeys=null){
 const keys=groupKeys&&new Set(groupKeys.map(key=>JSON.stringify(key)));
 return view.bed_summary.filter(g=>keys?keys.has(JSON.stringify([g.ward,g.department])):departmentContains(departmentId,g.department,view))
  .map(g=>({...g,ward:(view.data.wards||[]).find(w=>w.id===g.ward),beds:(view.data.beds||[]).filter(b=>b.ward===g.ward&&b.department===g.department)}));
}
function departmentMemberHTML(id){const rows=departmentMembers(id,departmentScope),counts=gradeCounts(rows);return `<div id="department-grades" class="grade-summary">${Object.entries(counts).map(([g,n])=>`<span data-grade="${g}">${g} <strong>${n}</strong></span>`).join('')}</div><div id="department-members">${rows.map(p=>`<div class="activity member-record"><div>${ref('people',p.id)} <span class="small">${esc(p.title||p.grade||'职称待补充')} · ${esc(p.position)}</span> ${p.status==='退休返聘'?badge('退休返聘'):''} ${p.rotation_label?badge(p.rotation_label,'amber'):''} ${personActivityBadges(p)}</div><button class="quiet small" data-edit="people" data-id="${esc(p.id)}">维护人员</button></div>`).join('')||'<p class="small">该范围暂无人员</p>'}</div>`;}
function departmentOverview(r){
 const contacts=resolvedContacts().filter(c=>departmentContains(r.id,c.department)&&c.status==='启用'),director=find('people',r.director),groups=departmentBedGroups(r.id);
 const other=items('people').filter(p=>isEmployed(p)&&departmentContains(r.id,p.department)&&!departmentContains(r.id,p.current_department));
 return `<div class="department-header"><p>查看日期：${state.date} · ${esc(r.category)}</p><p>${r.child_department_count?`含下级汇总 · 直属 ${r.direct_people_count} 人`:r.parent?`二级科室 · ${esc(departmentPath(r.id))}`:'本科室'}</p><p>${departmentLeaderHTML(r)}</p><div class="actions"><button data-department-jump="beds">开放床位 ${r.bed_count} 张 · 查看病区床号</button><button data-edit="departments" data-id="${esc(r.id)}">维护科室与负责人</button></div></div><section id="department-people" data-department-panel="people" class="department-section"><div class="section-title"><strong>人员概况</strong><button class="quiet" data-new="people" data-department="${esc(r.id)}">＋ 新增人员</button></div><div class="panel-body"><div class="member-summary">${[['all','当前科室人数',r.people_count],['off_duty','其中脱岗',r.off_duty_count],['on_duty','目前在岗',r.on_duty_count]].map(([scope,label,n])=>`<button data-member-scope="${scope}" class="${departmentScope===scope?'active':''}"><span>${label}</span><strong>${n} <small>人</small></strong></button>`).join('')}</div><p class="small">在岗指当前科室人员中未登记脱岗的人；不代表当天考勤。当前轮转 ${r.rotation_count} 人 · 到期待处理 ${r.pending_rotation_count} 人。</p><div id="department-personnel">${departmentMemberHTML(r.id)}</div></div></section><section id="department-beds" data-department-panel="beds" class="department-section"><div class="section-title"><strong>开放床位 · ${r.bed_count} 张</strong><span class="small">按病区统计依据汇总</span></div><div class="panel-body">${groups.map(g=>`<section class="bed-ward" data-bed-ward="${esc(g.ward.id)}"><div class="bed-ward-heading"><div>${ref('wards',g.ward.id)} <strong>${g.count} 张</strong><small>床位归属：${esc(departmentPath(g.department))} · ${esc(g.ward.building)} / ${esc(g.ward.floor)} · ${esc(g.mode)} · 已录床号 ${g.detail} 张</small></div><button class="quiet small" data-bed-maintain="${g.mode==='数量台账'?'allocations':'beds'}" data-ward="${esc(g.ward.id)}" data-department="${esc(g.department)}" data-return-scope="${esc(r.id)}">调整分配</button></div>${g.mode==='数量台账'&&g.count!==g.detail?`<p class="notice small">${g.count>g.detail?'床号待补齐 '+(g.count-g.detail)+' 张':'明细多于数量台账 '+(g.detail-g.count)+' 张，请核对'}；开放床位仍按数量台账统计。</p>`:''}<div class="calendar-row">${g.beds.map(b=>`<span class="bed-number">${ref('beds',b.id)}<small>${esc(b.room)}</small></span>`).join('')||'<p class="small">尚未录入具体床号</p>'}</div></section>`).join('')||'<p class="small">暂无床位分配 · 0 张</p>'}</div></section><section id="department-contacts" data-department-panel="contacts" class="department-section"><div class="section-title"><strong>科室联系方式</strong></div><div class="panel-body">${contacts.map(c=>`<div class="contact-line"><strong>${esc(c.name)}</strong>${contactPersonHTML(c)}<small>${esc(departmentPath(c.department))}</small> <span class="phone">${esc(c.phone)} ${c.short_phone?'短号 '+esc(c.short_phone):''}</span><small>${esc(c.extra||'')}</small></div>`).join('')||'<p class="small">暂无联系方式，可在人员档案或院内通讯录维护。</p>'}</div></section>${other.length?`<details class="detail-section" data-department-panel="people"><summary>正式归属本科、当前在其他科室工作的人员 · ${other.length} 人</summary><div class="panel-body">${other.map(p=>`<div>${ref('people',p.id)} 当前在 ${ref('departments',p.current_department)}</div>`).join('')}</div></details>`:''}`;
}
function departmentNavigation(){return `<nav id="department-navigation" class="department-tabs" aria-label="科室资料分区">${[['people','人员概况'],['beds','病区与床位'],['contacts','联系方式'],['archive','资料与历史']].map(([tab,label])=>`<button data-department-tab="${tab}" aria-controls="department-${tab}" aria-pressed="${tab===departmentTab}">${label}</button>`).join('')}</nav>`;}
function selectDepartmentTab(tab,resetScroll=true){
 departmentTab=['people','beds','contacts','archive'].includes(tab)?tab:'people';
 for(const panel of $$('#detail [data-department-panel]'))panel.classList.toggle('hidden',panel.dataset.departmentPanel!==departmentTab);
 for(const button of $$('#detail [data-department-tab]')){const active=button.dataset.departmentTab===departmentTab;button.classList.toggle('active',active);button.setAttribute('aria-pressed',String(active));}
 if(resetScroll)$('#detail').scrollTop=0;
}
function focusLedgerOpener(dialog){
 const origin=dialog.ledgerOpener;
 dialog.ledgerOpener=null;
 if(!origin||origin.route!==location.hash)return;
 const {element}=origin;
 if(origin.entity==='people'){
  const selector=`[data-detail="people"][data-id="${CSS.escape(element.dataset.id)}"]`;
  const row=$('#list-table '+(origin.rowAction||origin.summary?'.row-actions ':'')+selector);
  const target=(origin.summary&&$('#people-summary '+selector))||row||$('#search');
  target?.focus({preventScroll:true});
  if(target)revealWorkspaceFocus(target,null,target.closest('tr'));
  return;
 }
 if(element.isConnected){element.focus({preventScroll:true});return;}
 const actionScope=origin.rowAction?'.row-actions ':'';
 const detailSelector='[data-detail="'+CSS.escape(element.dataset.detail)+'"][data-id="'+CSS.escape(element.dataset.id)+'"]';
 const container=origin.entity==='settings'?'#bed-config-approved ':'#list-table ';
 ($(container+actionScope+detailSelector)||$('#search')||$('#actions [data-new], #actions [data-edit]'))?.focus({preventScroll:true});
}
function detailScrollArea(){const d=$('#detail');return d.matches('.bed-ledger-drawer,.person-ledger-drawer')?$('#detail-content'):d;}
function detailContext(){const d=$('#detail');return {entity:d.dataset.entity,id:d.dataset.id,date:d.dataset.date,scope:departmentScope,tab:departmentTab,scrollTop:detailScrollArea().scrollTop,expanded:[...d.querySelectorAll('details.detail-section[open]>summary')].map(s=>s.textContent)};}
function updateDetailBack(){const back=$('#detail-back'),parent=detailTrail.at(-1);back.hidden=!parent;back.textContent=parent?'返回 '+name(parent.entity,parent.id):'返回上一级';}
function restoreDetailContext(context){if(context.entity==='departments')selectDepartmentTab(context.tab,false);for(const summary of $$('#detail details.detail-section>summary'))summary.parentElement.open=context.expanded.includes(summary.textContent);detailScrollArea().scrollTop=context.scrollTop;}
async function backDetail(){while(detailTrail.length){const parent=detailTrail.pop();if(parent.date===state.date&&find(parent.entity,parent.id)){await detail(parent.entity,parent.id,{restore:parent});return;}}++detailSequence;$('#detail').close();}
function functionalDepartmentOverview(department){
 const contacts=resolvedContacts().filter(c=>departmentContains(department.id,c.department)&&c.status==='启用');
 const keys=['category','aliases','parent','director','status','locations','notes'];
 return `<p>查看日期：${esc(state.date)} · 职能科室</p><dl class="details">${schemas.departments.fields.filter(f=>keys.includes(f.key)).map(f=>`<div><dt>${esc(f.label)}</dt><dd>${f.kind==='ref'?ref(f.options,department[f.key]):esc(department[f.key]||'—')}</dd></div>`).join('')}</dl><h3 class="section-title">联系方式</h3><div class="panel-body">${contacts.map(c=>`<div class="activity"><div>${ref(c.person?'people':'contacts',c.person||c.id)}${contactPersonHTML(c)}<small>${esc(departmentPath(c.department))}</small><p class="phone">${esc(c.phone||'')}${c.short_phone?' · 短号 '+esc(c.short_phone):''}</p>${c.extra?`<p>${esc(c.extra)}</p>`:''}</div></div>`).join('')||'<p>尚未登记启用的联系方式，请在院内通讯录中关联本科室。</p>'}</div><div class="dialog-foot"><button data-edit="departments" data-id="${esc(department.id)}">维护科室资料</button><button data-action="functional-contacts">院内通讯录</button></div>`;
}
async function detail(k,id,options={}){
 const r=find(k,id);if(!r)return;
 const peopleDrawer=personnelTab==='people'&&k==='people';
 const sequence=++detailSequence,d=$('#detail'),ledgerDrawer=usesBedDrawer(k)||peopleDrawer;
 const previousContext=d.open?detailContext():null;
 contactsUI.beginDetail(k);
 d.classList.toggle('bed-ledger-drawer',ledgerDrawer&&!peopleDrawer);
 d.classList.toggle('person-ledger-drawer',peopleDrawer);
 const businessDepartment=k==='departments'&&isBusinessDepartment(r);
 const changed=d.dataset.entity!==k||d.dataset.id!==id;
 if(!d.open||d.dataset.date!==state.date)detailTrail=[];else if(changed&&!options.restore)detailTrail.push(previousContext);
 if(changed){departmentScope='all';if(businessDepartment)departmentTab='people';}if(options.restore){departmentScope=options.restore.scope;departmentTab=options.restore.tab||'people';}
 if(businessDepartment&&['people','beds','contacts','archive'].includes(options.initialTab))departmentTab=options.initialTab;
 d.classList.toggle('department-workspace',businessDepartment);$('#department-navigation')?.remove();if(businessDepartment)d.querySelector('.dialog-head').insertAdjacentHTML('beforeend',departmentNavigation());
 d.dataset.date=state.date;updateDetailBack();
 $('#detail').dataset.entity=k;$('#detail').dataset.id=id;$('#detail-title').textContent=peopleDrawer?r.employee_no+' · '+r.name:r.name||r.number||(k==='activities'?name('people',r.person)+' · '+r.kind:'轮转阶段');
 const fields=`<dl class="details">${schemas[k].fields.map(f=>`<div><dt>${f.label}</dt><dd ${['phone','short_phone'].includes(f.key)?'class="phone"':''}>${f.kind==='ref'?ref(f.options,r[f.key]):esc(r[f.key]||'—')}</dd></div>`).join('')}</dl>`;
 let html=businessDepartment?departmentOverview(r):k==='departments'?functionalDepartmentOverview(r):(k==='people'?personSummary(r)+personChangeActions(r):'')+fields+`<div class="dialog-foot"><button data-edit="${k}" data-id="${esc(id)}">${k==='activities'?'延期／调整':'编辑资料'}</button>${k==='people'?`<button data-new="activities" data-person="${esc(id)}">登记人员安排</button><button data-new="rotations" data-person="${esc(id)}">安排轮转</button><button data-settle="${esc(id)}">正式定科</button>`:''}${k==='activities'&&!r.returned&&r.status==='有效'?`<button data-return="${esc(id)}">登记返回／提前结束</button>`:''}</div>`;
 if(businessDepartment)html+=`<section id="department-archive" data-department-panel="archive"><details class="detail-section"><summary>科室基本资料</summary>${fields}</details>`;
 if(k==='contacts'){
  const entry=resolvedContacts().find(c=>c.id===id);
  if(entry?.unavailable_reason)html='<p class="notice">查看日不可用 · '+esc(entry.unavailable_reason)+'。下方状态为联系人原设置。</p>'+html;
 }
 if(k==='people')html+=journeyHTML(r)+rotationWarnings(r)+`<div class="section-title">轮转计划</div><div class="panel-body">${items('rotations').filter(x=>x.person===id).sort((a,b)=>a.start.localeCompare(b.start)).map(x=>`<div class="stage">${ref('departments',x.department)} ${badge(x.status)}<small>${x.start} 至 ${x.end}</small><button class="quiet" data-edit="rotations" data-id="${esc(x.id)}">调整阶段</button></div>`).join('')||'<p>暂无轮转安排</p>'}</div>`;
 if(k==='people')html+=`<div class="section-title">人员安排 · 当前安排与完整记录</div><div class="panel-body">${personActivityBadges(r)}${activityRows(id).map(activityCard).join('')||'<p>尚无记录</p>'}</div>`;
 html+=businessDepartment?'<details class="detail-section"><summary>生效历史与修改记录</summary><div id="record-history">读取中…</div></details></section>':'<div class="section-title">生效历史与修改记录</div><div id="record-history">读取中…</div>';$('#detail-content').innerHTML=html;
 if(ledgerDrawer)d.append($('#detail-content > .dialog-foot'));
 if(businessDepartment)selectDepartmentTab(departmentTab,false);
 if(options.restore)restoreDetailContext(options.restore);else if(changed)detailScrollArea().scrollTop=0;
 if(!d.open){
  const opener=ledgerDrawer?document.activeElement?.closest('#list-table [data-detail][data-id], #people-summary [data-detail][data-id], #bed-config-approved [data-detail][data-id]'):null;
  d.ledgerOpener=opener?{element:opener,entity:k,route:location.hash,rowAction:Boolean(opener.closest('.row-actions')),summary:Boolean(opener.closest('#people-summary'))}:null;
  showAppDialog(d);
 }
 contactsUI.detailReady(k);
 const restored=options.restore?JSON.stringify(detailContext()):null;
 const renderHistory=history=>{
  const restoreUnchanged=restored!==null&&JSON.stringify(detailContext())===restored;
  if(k==='people')showDepartureDate(history,r.status,state.date);
  $('#record-history').innerHTML=history.map(h=>`<details class="history-item"><summary>${h.effective} 生效 · ${k==='people'&&h.payload.status?esc(h.payload.status)+' · ':''}${esc(h.reason)} <span class="subtext">保存于 ${esc(h.created)}</span></summary>${schemas[k].fields.map(f=>`<p>${f.label}：${f.kind==='ref'?esc(name(f.options,h.payload[f.key])):esc(h.payload[f.key]||'—')}</p>`).join('')}<button class="quiet" data-revert="${k}" data-id="${esc(id)}" data-seq="${esc(h.seq)}">以此版本填写纠错</button> <button class="quiet danger" data-undo="${esc(h.batch)}">撤销此批次</button></details>`).join('');if(restoreUnchanged)restoreDetailContext(options.restore);};
 if(k==='contacts'){await contactsUI.loadHistory($('#record-history'),()=>api(`/api/history?entity=${encodeURIComponent(k)}&id=${encodeURIComponent(id)}`),renderHistory,()=>sequence===detailSequence&&d.open);return;}
 try{const history=await api(`/api/history?entity=${encodeURIComponent(k)}&id=${encodeURIComponent(id)}`);if(sequence!==detailSequence)return;renderHistory(history);}catch(e){toast(e.message);}
}
function rotationWarnings(p){const stages=items('rotations').filter(r=>r.person===p.id&&r.status==='有效').sort((a,b)=>a.start.localeCompare(b.start));const warnings=[];const dayAfter=d=>{const a=new Date(d+'T12:00:00Z');a.setUTCDate(a.getUTCDate()+1);return a.toISOString().slice(0,10);};for(let i=1;i<stages.length;i++)if(dayAfter(stages[i-1].end)<stages[i].start)warnings.push(`${stages[i-1].end} 至 ${stages[i].start} 之间有未安排时间`);if(stages.length&&p.rotation_start&&stages[0].start!==p.rotation_start)warnings.push('首段轮转日期与指定起算日期不同');if(stages.length&&p.rotation_end&&stages[stages.length-1].end!==p.rotation_end&&!p.completed_date)warnings.push('最后一段结束日期与总计划结束日期不同，请核对是否为有意调整');return warnings.length?`<div class="panel-body"><div class="notice">${warnings.map(esc).join('<br>')}</div></div>`:'';}
// 主动关闭时立即交还焦点。原生 close 会排队，不能再处理已经重开的窗口。
function finishUtilityClose(){
 const dialog=$('#utility');
 if(dialog.open)return;
 const onClosed=dialog.appClosed;
 dialog.appClosed=null;
 onClosed?.();
}
$('#utility').addEventListener('close',finishUtilityClose);
function utility(title,html,onClosed=null){
 const dialog=$('#utility');
 dialog.appDirty=false;dialog.appClosed=onClosed;
 $('#utility-title').textContent=title;
 $('#utility-content').innerHTML=`<div class="utility-body">${html}</div>`;
 if(!dialog.open)showAppDialog(dialog);
}
function selectHTML(k,id,required=true){return `<select id="${esc(id)}" ${required?'required':''}><option value="">请选择${schemas[k].label}</option>${items(k).map(r=>`<option value="${esc(r.id)}">${esc(r.name||r.number)}</option>`).join('')}</select>`;}
async function bulk(){
 const k=entity(),rows=visibleRows.filter(r=>selected.has(r.id));
 if(!rows.length)return toast('请先勾选需要调整的记录');
 const label=(r,view)=>k==='people'?r.employee_no+' · '+r.name+(r.qc_role?' · 保留'+r.qc_role+'身份':''):viewName('wards',r.ward,view)+' · 床号 '+r.number;
 const preview=(records,view)=>records.map(r=>'<li>'+esc(label(r,view))+' · '+esc(viewName('departments',r.department,view))+'</li>').join('');
 utility('批量调科',`<p>已选择 ${rows.length} 条${schemas[k].label}记录。请核对全部已选对象及生效日。</p>
   <ol class="checklist" id="bulk-preview" tabindex="0" aria-label="已选记录">${preview(rows,state)}</ol>
   <label>目标科室 ${selectHTML('departments','bulk-dept')}</label><label>生效日期 <input type="date" id="bulk-date" value="${today()}"></label>
   <label>调整原因 <input id="bulk-reason"></label><button class="primary" id="bulk-save">预检查并保存</button>`);
 const submit=$('#bulk-save');
 let reviewedLabels=rows.map(r=>label(r,state));
 submit.onclick=async()=>{
  if(submit.disabled)return;
  const dept=$('#bulk-dept').value,effective=$('#bulk-date').value,reason=$('#bulk-reason').value||'批量调科';
  if(!dept||!effective)return toast('请选择目标科室和生效日期');
  submit.disabled=true;
  try{
   const view=await api('/api/state?date='+encodeURIComponent(effective));
   if(!submit.isConnected)return;
   const byId=new Map(view.data[k].map(r=>[r.id,r])),records=rows.map(row=>byId.get(row.id));
   if(records.some(r=>!r))throw Error('部分记录在该日期尚不存在，请核对生效日期');
   if(k==='people'&&records.some(r=>r.rotation_label))throw Error('轮转人员请在轮转模块调整');
   const changes=records.map(r=>({entity:k,id:r.id,effective,data:{...r,department:dept}}));
   await api('/api/save',{changes,revision:view.revision,preview:true});
   if(!submit.isConnected||!$('#utility').open)return;
   $('#bulk-preview').innerHTML=preview(records,view);
   const labels=records.map(r=>label(r,view));
   if(labels.some((value,index)=>value!==reviewedLabels[index])){
    reviewedLabels=labels;
    $('#bulk-preview').focus();
    return toast('生效日的记录与查看日不同，请核对更新后的名单再保存');
   }
   const sources=[...new Set(records.map(r=>viewName('departments',r.department,view)))].join('、');
   if(!confirm(`将 ${rows.length} 条记录由 ${sources} 调至 ${viewName('departments',dept,view)}，生效日期 ${effective}。确认保存？`))return;
   await api('/api/save',{changes,revision:view.revision,reason});
   $('#utility').close();selected.clear();await refresh();toast('批量调整完成');
  }catch(e){toast(e.message);}finally{submit.disabled=false;}
 };
}
function importDialog(k){
 utility('导入'+schemas[k].label,`<p>使用标准模板，第一行为表头。工号、床号及电话号码按文本填写。空白值不覆盖已有信息。</p>
  <a href="/api/export?entity=${esc(k)}&template=1&date=${esc(state.date)}">↓ 下载 Excel 模板</a>
  <div class="actions">
   <label>数据基准／生效日期 <input type="date" id="import-date" value="${esc(state.date)}"></label>
   <label>工作表名称（留空取第一张） <input id="import-sheet"></label>
  </div>
  <label>选择 .xlsx 文件 <input id="import-file" type="file" accept=".xlsx"></label>
  <button type="button" class="primary" id="import-preview">预检查</button>
  <div id="import-result" class="contact-line"></div>`,invalidate);
 const dialog=$('#utility'),output=$('#import-result'),check=$('#import-preview');
 const source=$('#import-file'),sheet=$('#import-sheet'),date=$('#import-date');
 const inputs=[source,sheet,date];
 let sequence=0,saving=false;
 const active=()=>dialog.open&&output.isConnected&&!workstationLocked;
 function invalidate(){
  ++sequence;
  output.replaceChildren();
 }
 function showError(message){
  output.innerHTML=`<p class="danger contact-line" role="alert">${esc(message)}</p>`;
 }
 for(const input of inputs){
  input.oninput=input.onchange=invalidate;
 }
 check.onclick=async()=>{
  if(saving)return;
  invalidate();
  const attempt=sequence,file=source.files[0],tab=sheet.value,at=date.value;
  if(!file)return showError('请选择文件');
  if(!at)return showError('请选择生效日期');
  // A new selection may have the same filename, or an older request may finish last.
  function current(){
   if(attempt!==sequence||!active())return false;
   if(file===source.files[0]&&tab===sheet.value&&at===date.value)return true;
   invalidate();
   showError('导入资料已变化，请重新预检。');
   return false;
  }
  output.textContent='正在预检…';
  try{
   const raw=await fileBase64(file);
   if(!current())return;
   const p=await api('/api/import/preview',{entity:k,file:raw,date:at,sheet:tab||null});
   if(!current())return;
   if(!Number.isSafeInteger(p.revision)||p.revision<0)return showError('未取得数据版本，请重新预检。');
   output.innerHTML=importPreviewHTML(k,p,file.name,at);
   if(p.errors.length){
    const summary=output.querySelector('[role="status"]');
    summary.tabIndex=-1;
    summary.focus({preventScroll:true});
    output.scrollIntoView({block:'start',inline:'nearest'});
    return;
   }
   const confirmButton=output.querySelector('#import-commit');
   if(!confirmButton)return;
   confirmButton.onclick=async()=>{
    if(saving||!current())return;
    ++sequence;
    saving=true;
    for(const control of [...inputs,check,confirmButton])control.disabled=true;
    confirmButton.textContent='正在保存…';
    try{
     const saved=await api('/api/save',{changes:p.changes,revision:p.revision,reason:'Excel 导入：'+file.name});
     if(!Number.isSafeInteger(saved?.revision)||!Array.isArray(saved.ids)||saved.ids.length!==p.changes.length){
      throw Error('未收到完整操作结果');
     }
    }catch(e){
     if(active()){
      if(e.status===409)showError('资料已变化，请刷新后重新预检。');
      else if(e.status&&e.status<500)showError(e.message);
      else showError('未收到完整保存结果，请先刷新核对是否已导入，避免重复提交。');
     }
     return;
    }finally{
     saving=false;
     for(const control of [...inputs,check])control.disabled=false;
    }
    if(!active())return;
    dialog.close();
    try{await refresh();toast('导入完成');}
    catch{toast('已导入，但页面刷新失败。请重新加载页面核对。');}
   };
  }catch(e){if(current())showError(e.message);}
 };
}
function importPreviewHTML(k,p,filename,at){
 const errors=p.errors.map(e=>`<div class="danger contact-line">${e.row==='整批'?'整批':`第 ${esc(e.row)} 行`} · ${esc(e.message)}</div>`);
 const count=p.changes.length;
 const people=p.changes.filter(c=>c.entity==='people').length;
 const totals=k==='contacts'&&count?`（联系人 ${count-people} 条，人员档案 ${people} 条）`:'';
 const summary=errors.length?`发现 ${errors.length} 处错误，整批未写入。请修正后重新预检。`:`待保存 ${count} 条${totals}`;
 function describe({entity,field,before,after}){
  const target=entity==='people'?'人员档案':entity==='contacts'?'联系人':schemas[entity].label;
  const label=field==='short_phone'?'分机':schemas[entity].fields.find(f=>f.key===field).label;
  const value=v=>v===''?'（空）':esc(v);
  return `<div>${esc(target)} · ${esc(label)}　${value(before)} → <strong>${value(after)}</strong></div>`;
 }
 const lines=p.items.filter(r=>r.status!=='错误').map(r=>`<div class="contact-line">
  第 ${esc(r.row)} 行 · <strong>${esc(r.name)}</strong>${badge(r.status,r.status==='冲突'?'amber':r.status==='无变化'?'gray':'')}
  ${(r.conflicts||[]).map(message=>`<div class="danger">${esc(message)}</div>`).join('')}
  ${r.diffs.map(describe).join('')}</div>`);
 return `<div class="notice" role="status">
  <strong>${esc(schemas[k].label)} · ${esc(filename)}</strong>
  <div>工作表　${esc(p.sheet)}　·　${esc(at)} 生效</div>
  <div>识别 ${p.items.length} 行　·　${summary}</div></div>
  ${errors.length||lines.length?`<div class="checklist" tabindex="0" aria-label="预检明细">${errors.join('')}${lines.join('')}</div>`:''}
  ${!errors.length&&count?'<p class="actions"><button type="button" class="primary" id="import-commit">确认导入</button></p>':''}`;
}
async function fileBase64(file,maxMB=10){return keepUtilityOpen(async()=>{if(file.size>maxMB*1024*1024)throw Error('文件不能超过 '+maxMB+' MB');return new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result.split(',')[1]);r.onerror=()=>reject(Error('文件读取失败'));r.readAsDataURL(file);});});}
function generateBeds(){utility('批量建立床位',`<p>按连续数字生成床号，同一楼幢内重复时整批拒绝。可分房间逐批创建。</p><label>床号前缀 <input id="bed-prefix" placeholder="例如 A-"></label><label>起始编号 <input id="bed-first" type="number" min="0" value="1"></label><label>数量（最多 500） <input id="bed-count" type="number" min="1" max="500" value="10"></label><label>数字位数 <input id="bed-width" type="number" min="1" max="8" value="3"></label><label>病区 ${selectHTML('wards','bed-ward')}</label><label>科室 ${selectHTML('departments','bed-dept')}</label><label>房间 <input id="bed-room"></label><label>生效日期 <input id="bed-date" type="date" value="${state.date}"></label><button class="primary" id="bed-generate">生成并保存</button>`);$('#bed-generate').onclick=async()=>{try{const n=Number($('#bed-count').value),first=Number($('#bed-first').value),width=Number($('#bed-width').value);if(!Number.isInteger(n)||n<1||n>500||!Number.isInteger(first)||first<0||width<1||width>8)throw Error('编号、数量或位数不正确');const changes=Array.from({length:n},(_,i)=>({entity:'beds',effective:$('#bed-date').value,data:{number:$('#bed-prefix').value+String(first+i).padStart(width,'0'),ward:$('#bed-ward').value,department:$('#bed-dept').value,room:$('#bed-room').value,notes:''}}));await api('/api/save',{changes,revision:state.revision,reason:'批量建立床位'});$('#utility').close();await refresh();toast('床位已建立');}catch(e){toast(e.message);}};}
function shiftPlanDate(value,days){
 const day=new Date(value+'T12:00:00Z');
 day.setUTCDate(day.getUTCDate()+days);
 if(!Number.isFinite(+day)||day.getUTCFullYear()<1||day.getUTCFullYear()>9999)throw Error('平移后的日期超出了有效范围');
 return day.toISOString().slice(0,10);
}
function effectiveStages(view=state){
 const byPerson=new Map();
 for(const stage of view.data.rotations){
  if(stage.status!=='有效')continue;
  if(!byPerson.has(stage.person))byPerson.set(stage.person,[]);
  byPerson.get(stage.person).push(stage);
 }
 for(const stages of byPerson.values())stages.sort((a,b)=>a.start.localeCompare(b.start));
 return byPerson;
}
function copyWarnings(person,proposed,existing){
 if(!person)return ['生效日尚无人员档案'];
 const warnings=[],all=[...existing,...proposed].sort((a,b)=>a.start.localeCompare(b.start));
 if(!person.rotation_end)warnings.push('总期限未登记，请核实');
 if(proposed.some(row=>person.rotation_start&&row.start<person.rotation_start||person.rotation_end&&row.end>person.rotation_end)){
  warnings.push('超出总计划 '+(person.rotation_start||'未登记')+' 至 '+(person.rotation_end||'未登记'));
 }
 for(let i=1;i<all.length;i++){
  const before=all[i-1],after=all[i];
  if(before.end<after.start&&shiftPlanDate(before.end,1)<after.start){
   warnings.push('空档 '+shiftPlanDate(before.end,1)+' 至 '+shiftPlanDate(after.start,-1));
  }
 }
 return warnings;
}
function copyRotations(){
 const people=items('people').filter(isEmployed),sources=effectiveStages(),at=state.date;
 const personName=p=>esc(p.employee_no+' · '+p.name);
 utility('复制轮转计划',`<p>以 ${esc(at)} 的有效计划为依据。只复制科室和起止日期，个人备注及调期原因不随计划复制。</p>
  <div class="form-grid" id="copy-fields">
   <label class="field full"><span>计划来源</span><select id="copy-source"><option value="">选择已有计划的人员</option>
    ${people.filter(p=>sources.has(p.id)).map(p=>`<option value="${esc(p.id)}">${personName(p)}</option>`).join('')}</select></label>
   <label class="field"><span>日期平移天数</span><input id="copy-days" type="number" value="0" step="1" required></label>
   <label class="field"><span>记录生效日</span><input id="copy-effective" type="date" value="${today()}" required></label>
   <div class="full"><strong>目标人员</strong><div class="checklist">${people.map(p=>`<label><input type="checkbox" name="copy-target" value="${esc(p.id)}">${personName(p)}</label>`).join('')}</div></div>
  </div>
  <div id="copy-results"></div><p id="copy-status" role="status"></p>
  <div class="dialog-foot"><button id="copy-preview">逐人预览</button><button id="copy-save" class="primary" disabled>确认复制</button></div>`);
 const form=$('#copy-fields'),source=$('#copy-source'),days=$('#copy-days'),date=$('#copy-effective');
 const preview=$('#copy-preview'),save=$('#copy-save'),results=$('#copy-results'),status=$('#copy-status');
 const inputs=[...form.querySelectorAll('input,select')];
 let reviewed=null;
 const signature=()=>JSON.stringify(inputs.map(el=>el.type==='checkbox'?el.checked:el.value));
 const invalidate=()=>{reviewed=null;save.disabled=true;results.replaceChildren();status.textContent='';};
 form.oninput=form.onchange=invalidate;
 async function verify(groups,revision){
  try{
   await api('/api/save',{changes:groups.flatMap(g=>g.changes),preview:true,revision});
  }catch(error){
   if(error.status!==400)throw error;
   if(groups.length===1){groups[0].error=error.message;return;}
   // Isolate failing people only when the complete preview was rejected.
   const half=Math.floor(groups.length/2);
   await verify(groups.slice(0,half),revision);
   await verify(groups.slice(half),revision);
  }
 }
 preview.onclick=async()=>{
  invalidate();
  const shift=days.valueAsNumber,effective=date.value,signatureAtStart=signature();
  const targets=inputs.filter(el=>el.checked).map(el=>el.value);
  if(!source.value||!targets.length||targets.includes(source.value)||!Number.isSafeInteger(shift)||!effective){
   status.textContent='请选择来源和不同的目标人员，填写整数天数与生效日。';return;
  }
  preview.disabled=true;status.textContent='正在核对目标人员及未来生效的安排…';
  try{
   const view=effective===at?state:await api('/api/state?date='+encodeURIComponent(effective));
   if(view.revision!==state.revision)throw Error('数据已变化，请刷新后核对来源计划');
   const stages=sources.get(source.value).map(r=>({department:r.department,status:'有效',start:shiftPlanDate(r.start,shift),end:shiftPlanDate(r.end,shift)}));
   if(stages.length*targets.length>5000)throw Error('一次最多复制 5000 条阶段，请减少目标人数');
   const existing=effectiveStages(view);
   const groups=targets.map(person=>{
    const target=view.data.people.find(p=>p.id===person);
    return {person,warnings:copyWarnings(target,stages,existing.get(person)||[]),
     changes:stages.map(stage=>({entity:'rotations',effective,data:{...stage,person}}))};
   });
   await verify(groups,view.revision);
   if(!preview.isConnected||signatureAtStart!==signature()||workstationLocked)return;
   const lines=stages.map(r=>`<li>${esc(departmentPath(r.department))} · ${r.start} 至 ${r.end}</li>`).join('');
   results.innerHTML=groups.map(g=>`<section data-copy-person="${esc(g.person)}"><strong>${personName(find('people',g.person))}</strong>
    <ul>${lines}</ul>${g.warnings.map(w=>`<p class="small">${esc(w)}</p>`).join('')}
    ${g.error?`<p class="notice">${esc(g.error)}</p>`:'<p class="small">日期冲突检查通过</p>'}</section>`).join('');
   if(groups.some(g=>g.error)){status.textContent='有安排冲突，整批未保存。请核对生效日及未来的安排。';return;}
   reviewed={changes:groups.flatMap(g=>g.changes),revision:view.revision,signature:signatureAtStart};
   status.textContent=`${targets.length} 人，共 ${reviewed.changes.length} 段，${effective} 生效。请核对后再保存。`;
   save.disabled=false;
  }catch(error){status.textContent=error.message;}
  finally{preview.disabled=false;}
 };
 save.onclick=async()=>{
  if(!reviewed||reviewed.signature!==signature()){invalidate();status.textContent='内容已变更，请重新预览';return;}
  const {changes,revision}=reviewed;
  reviewed=null;preview.disabled=save.disabled=true;inputs.forEach(el=>el.disabled=true);
  try{
   await api('/api/save',{changes,revision,reason:'复制轮转计划'});
   $('#utility').appDirty=false;$('#utility').close();await refresh();toast('轮转计划已复制');
  }catch(error){
   status.textContent=error.message;
   if(!$('#utility').open)toast('保存后刷新失败，请重新核对列表');
  }finally{preview.disabled=false;inputs.forEach(el=>el.disabled=false);}
 };
}
function continuousStages(stages){
 const spans=[];
 for(const stage of stages){
  const last=spans.at(-1);
  if(last&&last.department===stage.department&&last.end<stage.start&&shiftPlanDate(last.end,1)===stage.start)last.end=stage.end;
  else spans.push({...stage});
 }
 return spans;
}
function rotationMonth(){
 utility('按月查看科室接收安排',`<p>依据 ${esc(state.date)} 已生效的计划，阶段含起止当天。同科连续阶段合并显示。计划不代表已报到，请另核未来生效的调整。</p>
  <label>月份 <input type="month" id="rotation-month" value="${state.date.slice(0,7)}"></label><div id="month-list"></div>`);
 const plans=effectiveStages();
 const draw=()=>{
  const month=$('#rotation-month').value,output=$('#month-list');
  if(!month){output.textContent='请选择月份';return;}
  const byDepartment=new Map();
  for(const [id,rows] of plans){
   const stages=continuousStages(rows);
   stages.forEach((row,i)=>{
    const start=row.start.slice(0,7),end=row.end.slice(0,7);
    if(start>month||end<month)return;
    const next=stages[i+1],person=find('people',id);
    const entries=byDepartment.get(row.department)||{people:new Set(),stages:[]};
    entries.people.add(id);
    const arrival=start===month?'本月拟入':'上月延续';
    const onward=next?`${next.start} ${departmentPath(next.department)}`:person?.completed_date?'定科 '+person.completed_date:'后续未排';
    const departure=end===month?`本月拟转出 · ${onward}`:'延续至下月';
    entries.stages.push(`<div class="stage" data-month-person="${esc(id)}">${ref('people',id)}
     <small>${arrival} · ${row.start} 至 ${row.end}</small><span>${esc(departure)}</span></div>`);
    byDepartment.set(row.department,entries);
   });
  }
  output.innerHTML=[...byDepartment].map(([id,entries])=>`<section data-month-department="${esc(id)}"><div class="section-title">${esc(departmentPath(id))} · ${entries.people.size} 人 · ${entries.stages.length} 段</div>${entries.stages.join('')}</section>`).join('')||'<p>本月暂无安排</p>';
 };
 $('#rotation-month').onchange=draw;draw();
}
function bedReconciliation(group){
 if(group.mode!=='数量台账')return '按床号统计';
 const difference=group.count-group.detail;
 if(difference>0)return `床号待补齐 ${difference} 张`;
 if(difference<0)return `明细多于台账 ${-difference} 张`;
 return '与台账一致';
}
function bedSummaryContent(){return `<p class="summary-total">统计日期：${state.date} · 共 ${state.stats.beds} 张</p><div class="notice">每个病区按“数量台账”或“床位明细”统计，两种口径不会相加。床位明细表只列已登记床号，数量可能少于开放床位；差额在下表说明。</div><div class="table-wrap"><table><thead><tr><th>病区</th><th>科室</th><th>开放床位</th><th>已登记床号</th><th>核对情况</th><th>统计依据</th><th>查看与维护</th></tr></thead><tbody>${state.bed_summary.map(r=>`<tr><td>${ref('wards',r.ward)}</td><td>${ref('departments',r.department)}</td><td>${r.count} 张</td><td>${r.detail} 张</td><td>${bedReconciliation(r)}</td><td>${r.mode}</td><td><button class="quiet small" data-bed-maintain="${r.mode==='数量台账'?'allocations':'beds'}" data-department="${esc(r.department)}" data-ward="${esc(r.ward)}">${r.mode==='数量台账'?'查看数量台账':'查看床号明细'}</button></td></tr>`).join('')}</tbody></table></div>${state.bed_summary.length?'':'<p>暂无床位分配 · 0 张</p>'}`;}
function bedSummary(){go('beds/summary');}
// History carries only an opaque index. Dates, focus and chart state stay in this tab.
const overviewVisits=new Map();
let overviewOrigin=null,visitNumber=0;
function rememberOverview(event){
 if(page!=='dashboard')return;
 const target=event.target.closest('#content [data-go],#content [data-cockpit-activity],#content [data-overview-department],#content [data-cockpit-bed-summary]');
 if(!target)return;
 const attribute=['data-go','data-cockpit-activity','data-overview-department','data-cockpit-bed-summary'].find(key=>target.hasAttribute(key));
 const region=target.closest('#cockpit-selection, #cockpit-chart');
 const scope=region?'#'+region.id+' ':'';
 overviewOrigin={
  focus:`${scope}[${attribute}="${CSS.escape(target.getAttribute(attribute))}"]`,
  scroll:window.scrollY,chart:$('#cockpit-chart .cockpit-bars,#cockpit-chart .table-wrap')?.scrollTop||0,
  view:departmentWorkspace.overviewState(),date:state.date,activity:target.dataset.cockpitActivity||'',pending:true
 };
}
document.addEventListener('click',rememberOverview,true);
function openOverviewDestination(){
 if(overviewOrigin?.pending){
  const ticket=++visitNumber;
  overviewOrigin.pending=false;
  overviewVisits.set(ticket,overviewOrigin);
  if(overviewVisits.size>20)overviewVisits.delete(overviewVisits.keys().next().value);
  history.replaceState({...history.state,overview:ticket},'');
 }else{
  overviewOrigin=overviewVisits.get(history.state?.overview)||null;
 }
 if(location.hash==='#data/activities'){
  activityMode=overviewOrigin?.activity||'';
  activityKind=activityState='';
 }
}
function restoreOverview(origin){
 const plot=$('#cockpit-chart .cockpit-bars,#cockpit-chart .table-wrap');
 if(plot){plot.scrollTop=origin.chart;plot.dispatchEvent(new Event('scroll'));}
 window.scrollTo(0,origin.scroll);
 ($('#content '+origin.focus)||$('#main-content')).focus({preventScroll:true});
}
async function navigate(){
 if(workstationLocked)return;
 if(!workspaces||!state.stats||startupError)return render();
 const route=location.hash;
 if(planFlow&&route!==planFlow.origin.route){
  history.replaceState(history.state,'',planFlow.origin.route||location.pathname+location.search);
  toast('请先结束本次核对，再切换页面。');return;
 }
 // A deliberate switch back from maintenance keeps the selected ward. A3 navigation starts at the page.
 const restoreWard=route==='#beds/workspace'&&wardWorkspace.date===state.date&&
  document.activeElement?.matches('.bed-view-switch [data-go="beds/workspace"]')?wardWorkspace.ward:null;
 if(!workspaces.canLeave(toast)){
  history.replaceState(history.state,'',renderedRoute);
  return;
 }
 if(!OfficeTrip.guard(route))return;
 workspaces.release();
 const returning=resolveWorkspace(route).page==='dashboard'&&overviewOrigin;
 if(returning){
  departmentWorkspace.applyOverviewState(returning.view);
  overviewOrigin=null;
 }else openOverviewDestination();
 bedContext=pendingBedContext;pendingBedContext=null;listPage=1;query='';filter=departmentWorkspace.relatedPage()?.filterDepartment||'';
 if(filter&&route==='#people/flow')Object.assign(flowState,{mode:'department',department:filter,term:'',range:'current'});
 statusFilter='';gradeFilter='';sortKey='';selected.clear();personSummaryId='';
 setNavigationOpen(false);
 if(returning&&state.date!==returning.date){
  $('#asof').value=returning.date;
  try{await refresh();}
  catch(error){
   if(location.hash!==route||workstationLocked)return;
   render();
   toast('无法恢复原查看日期。'+error.message);
  }
  if(location.hash!==route||workstationLocked)return;
 }else render();
 departmentWorkspace.afterNavigation();
 if(returning)restoreOverview(returning);
 else if(restoreWard){
  const ward=$('.ward-directory-row[aria-pressed="true"]');
  if(ward?.dataset.wardSelect===restoreWard&&!$('dialog[open]')){
   ward.focus({preventScroll:true});
   revealWorkspaceFocus(ward);
  }
 }else if(overviewOrigin)window.scrollTo(0,0);
}
window.addEventListener('hashchange',navigate);
$('#sidebar').addEventListener('click',event=>{
 const link=event.target.closest('a[href^="#"]');
 if(!link||event.defaultPrevented||event.button||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
 event.preventDefault();
 const returning=link.hash==='#dashboard'&&overviewOrigin;
 const resetScope=departmentWorkspace.relatedPage()||overviewOrigin||link.hash==='#data/people';
 departmentWorkspace.clearRelatedPage();
 if(!returning)overviewOrigin=null;
 if(link.hash!==location.hash){
  history.pushState(null,'',link.hash);
  navigate();
 }else if(resetScope){
  history.replaceState(null,'');
  navigate();
 }else{
  setNavigationOpen(false);
  $('#main-content').focus({preventScroll:true});
 }
 if(!returning)window.scrollTo(0,0);
});
$('[data-date-picker]').onclick=()=>{
 const input=$('#asof');
 if(input.showPicker)input.showPicker();
 else input.focus();
};
$('#asof').value=today();$('#asof').addEventListener('change',()=>refresh().catch(e=>toast(e.message)));$('#today').onclick=()=>{$('#asof').value=today();refresh().catch(e=>toast(e.message));};
let backdropPress=null;
const outsideDialog=(dialog,event)=>{const r=dialog.getBoundingClientRect();return event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom;};
document.addEventListener('pointerdown',event=>{
 const dialog=topAppDialog();
 backdropPress=dialog&&event.button===0&&event.isPrimary&&event.target===dialog&&outsideDialog(dialog,event)?{dialog,pointerId:event.pointerId,released:false}:null;
},true);
document.addEventListener('pointerup',event=>{
 const press=backdropPress;
 if(press)press.released=press.pointerId===event.pointerId&&press.dialog===topAppDialog()&&event.target===press.dialog&&outsideDialog(press.dialog,event);
},true);
document.addEventListener('pointercancel',()=>{backdropPress=null;},true);
document.addEventListener('click',event=>{
 const press=backdropPress;backdropPress=null;
 if(press?.released&&press.dialog===topAppDialog()&&event.target===press.dialog&&outsideDialog(press.dialog,event)){
  event.preventDefault();event.stopPropagation();requestDialogDismiss(press.dialog);
 }
},true);
for(const type of ['input','change'])document.addEventListener(type,event=>{
 if(event.target.closest('#utility')&&!event.target.hasAttribute('data-tr-filter')&&event.target.matches('input:not([type=month]),textarea,select'))$('#utility').appDirty=true;
});
function exitState({ignoreUtility=false}={}){
 const office=OfficeUI.exitState(),visit=workspaces?.state(),dialog=$('#utility');
 return {
  busy:Boolean(office.busy||TrainingUI.busy()||ConsultationUI.busy()||visit?.busy||backupUI?.busy()||
   editorContext?.busy||dialog?.open&&dialog.appPending),
  dirty:Boolean(office.dirty||visit?.dirty||editorDirty||!ignoreUtility&&dialog?.open&&dialog.appDirty),
 };
}
window.addEventListener('beforeunload',event=>{
 if(workstationLocked)return;
 const {busy,dirty}=exitState();
 if(busy||dirty){event.preventDefault();event.returnValue='';}
});
document.addEventListener('change',e=>{
 if(e.target.dataset.select){
  e.target.checked?selected.add(e.target.dataset.select):selected.delete(e.target.dataset.select);
  if(e.target.closest('#ward-preview-rows'))updateWardBulkAction();else updateSelection();
 }
 if(e.target.dataset.location){const t=$('[name="locations"]');const lines=new Set(t.value.split('\n').map(x=>x.trim()).filter(Boolean));e.target.checked?lines.add(e.target.dataset.location):lines.delete(e.target.dataset.location);t.value=[...lines].join('\n');editorDirty=true;}
});
document.addEventListener('click',async e=>{const b=e.target.closest('button,[data-go]');if(!b)return;try{
 if(b.hasAttribute('data-detail-back')){await backDetail();}
 else if(b.dataset.departmentTab){selectDepartmentTab(b.dataset.departmentTab);}
 else if(b.dataset.departmentJump){selectDepartmentTab('beds');}
 else if(b.dataset.memberScope){departmentScope=b.dataset.memberScope;$('#department-personnel').innerHTML=departmentMemberHTML($('#detail').dataset.id);for(const button of $$('[data-member-scope]'))button.classList.toggle('active',button.dataset.memberScope===departmentScope);}
 else if(b.dataset.returnDepartment){await departmentWorkspace.returnToDepartment(b.dataset.returnDepartment);}
 else if(b.dataset.workspaceRelated){departmentWorkspace.openRelated(b);}
 else if(b.matches('[data-ward-building], [data-ward-select]')){
  const building=b.hasAttribute('data-ward-building');
  const attribute=building?'data-ward-building':'data-ward-select';
  const key=building?'building':'ward',choice=b.getAttribute(attribute);
  if(wardWorkspace[key]!==choice){
   wardWorkspace[key]=choice;
   wardWorkspace.query='';
   selected.clear();
   renderWardWorkspace();
   $(`[${attribute}="${CSS.escape(choice)}"]`)?.focus({preventScroll:true});
  }
 }
 else if(b.dataset.wardPanel){
  wardWorkspace.panel=b.dataset.wardPanel==='hospital'?'hospital':'';
  renderWardWorkspace();
 }
 else if(b.dataset.bedMaintain){
  const {department,ward}=b.dataset;
  const returnDepartment=page==='departments'||($('#detail').open&&$('#detail').dataset.entity==='departments')?(b.dataset.returnScope||department):'';
  bedTab=b.dataset.bedMaintain;
  const params=new URLSearchParams();
  if(ward)params.set('ward',ward);
  if(department)params.set('department',department);
  if(returnDepartment)params.set('return',returnDepartment);
  const route='beds/'+bedTab+(params.toString()?'?'+params.toString():'');
  if(b.closest('#workspace-pane'))departmentWorkspace.rememberRelatedPage(route,`[data-bed-maintain][data-ward="${CSS.escape(ward)}"][data-department="${CSS.escape(department)}"]`);
  pendingBedContext={ward,department,returnDepartment};$('#detail').close();
  if(location.hash==='#'+route){bedContext={ward,department,returnDepartment};pendingBedContext=null;listPage=1;query='';filter='';selected.clear();render();}else go(route);
 }
 else if(b.dataset.blockingWard){
  requestDialogDismiss($('#editor'));
  if(!$('#editor').open)await detail('wards',b.dataset.blockingWard);
 }
 else if(b.dataset.close){requestDialogDismiss($('#'+b.dataset.close));}
 else if(b.dataset.return){await openEditor('activities',b.dataset.return,{returned:today(),_effective:today()});$('#edit-title').textContent='登记返回／提前结束';$('[name="_reason"]').value='登记实际返回';}
 else if(b.dataset.new){const preset={};if(bedContext&&['beds','allocations'].includes(b.dataset.new))Object.assign(preset,bedContext);if(b.dataset.person)preset.person=b.dataset.person;if(b.dataset.department)preset.department=b.dataset.department;if(b.dataset.new==='wards'&&b.dataset.building)preset.building=b.dataset.building;if(b.dataset.new==='settings')preset.name='全院核定床位';await openEditor(b.dataset.new,null,preset);}
 else if(b.dataset.personChange){await openEditor('people',b.dataset.id,{}, {personChange:b.dataset.personChange});}
 else if(b.hasAttribute('data-review-leaders')){await reviewDepartmentLeaders();}
 else if(b.dataset.assignLeader){await openEditor('departments',b.dataset.assignLeader,{director:b.dataset.person});}
 else if(b.dataset.edit){await openEditor(b.dataset.edit,b.dataset.id,{_advanced:!!b.closest('#detail')});}
 else if(b.dataset.quickCopy||b.dataset.searchCopy){const number=b.dataset.quickCopy||b.dataset.searchCopy;let message;try{await navigator.clipboard.writeText(number);message='已复制 '+number;}catch{message='无法复制，请手动选择号码 '+number;}toast(message);const contactDialog=b.closest('#quick-contacts-dialog');if(contactDialog){let status=contactDialog.querySelector('#quick-copy-status');if(!status){status=document.createElement('p');status.id='quick-copy-status';status.className='small';status.setAttribute('role','status');contactDialog.querySelector('.panel-body').append(status);}status.textContent=message;}}
 else if(b.dataset.detail){await detail(b.dataset.detail,b.dataset.id);}
 else if(b.dataset.settle){await openEditor('people',b.dataset.settle,{completed_date:today()},{full:true});toast('请选择定科科室，并确认正式定科日期和生效日期');}
 else if(b.dataset.undo){if(!confirm('仅可撤销最后一次维护批次；同批所有记录将一起撤销。确认？'))return;await api('/api/undo',{batch:b.dataset.undo,revision:state.revision});$('#detail').close();await refresh();toast('批次已撤销，保留撤销审计记录');}
 else if(b.dataset.revert){const rows=await api(`/api/history?entity=${encodeURIComponent(b.dataset.revert)}&id=${encodeURIComponent(b.dataset.id)}`);const h=rows.find(x=>String(x.seq)===b.dataset.seq);if(!h)throw Error('未找到历史版本，请刷新后重试');await openEditor(b.dataset.revert,b.dataset.id,{_effective:h.effective},{correction:h});}
 else if(b.dataset.go){
  if(b.matches('.bed-view-switch [data-go="beds/beds"]'))wardWorkspace.panel='';
  activityMode='';activityKind='';activityState='';go(b.dataset.go);
 }
 else if(b.dataset.import)importDialog(b.dataset.import);
 else if(b.dataset.sort){sortAsc=sortKey===b.dataset.sort?!sortAsc:true;sortKey=b.dataset.sort;listPage=1;drawTable();}
 else if(b.dataset.tab){bedTab=b.dataset.tab;bedContext=null;listPage=1;query='';filter='';statusFilter='';gradeFilter='';sortKey='';selected.clear();go('beds/'+bedTab);}
 else switch(b.dataset.action){case 'functional-contacts':$('#detail').close();query='';filter='';statusFilter='';go('contacts');break;case 'clear-bed-context':bedContext=null;listPage=1;query='';filter='';selected.clear();if(location.hash.includes('?'))go('beds/'+bedTab);else render();break;case 'refresh':await refresh();break;case 'export':{
  const k=entity(),date=state.date,ids=visibleRows.map(row=>row.id);
  if(rotationCurrent)await downloadExcel('/api/report',{kind:'rotating',date,ids},'汇总-'+date+'.xlsx');
  else await downloadExcel('/api/export',{entity:k,date,ids},schemas[k].label+'-'+date+'.xlsx');
  break;
 }case 'bulk':await bulk();break;case 'generate-beds':generateBeds();break;case 'copy-rotations':copyRotations();break;case 'rotation-month':rotationMonth();break;case 'bed-summary':bedSummary();break;case 'backup':await backupUI.downloadBackup(b);break;case 'restore':backupUI.showRestore();break;}
 }catch(err){toast(err.message);}});
let exiting=false;
async function exitWorkspace(action){
 if(exiting||workstationLocked||!confirmExit||!confirmExit(action,exitState(),toast))return;
 exiting=true;
 document.body.inert=true;
 try{
  await api(action==='logout'?'/api/auth/logout':'/api/shutdown',{});
  if(workstationLocked)return;
  clearWorkstation();
  if(action==='logout')location.replace('/');
  else document.body.innerHTML='<main><h1>程序已退出</h1><p>可以关闭此网页。下次双击启动程序即可继续使用。</p></main>';
 }catch(error){toast(error.message);}
 finally{document.body.inert=false;exiting=false;}
}
$('#shutdown').onclick=()=>exitWorkspace('shutdown');
$('#logout').onclick=()=>exitWorkspace('logout');
$('#change-password').onclick=()=>{
 utility('修改管理员密码',`<form id="password-form"><label class="field"><span>当前密码</span><input id="old-password" type="password" autocomplete="current-password" required maxlength="256"></label><label class="field"><span>新密码（至少 10 个字符）</span><input id="new-password" type="password" autocomplete="new-password" required minlength="10" maxlength="256"></label><label class="field"><span>确认新密码</span><input id="repeat-password" type="password" autocomplete="new-password" required maxlength="256"></label><p id="password-error" class="form-error" role="alert"></p><p class="small">修改后，其他已登录窗口需要重新登录。</p><button type="submit" class="primary">保存新密码</button></form>`);
 $('#password-form').onsubmit=async event=>{
  event.preventDefault();const error=$('#password-error'),button=event.target.querySelector('button');error.textContent='';
  if($('#new-password').value!==$('#repeat-password').value){error.textContent='两次输入的新密码不一致';return;}
  button.disabled=true;
  try{await api('/api/auth/password',{old_password:$('#old-password').value,password:$('#new-password').value});event.target.reset();$('#utility').appDirty=false;location.reload();}catch(e){error.textContent=e.message;}finally{button.disabled=false;}
 };
};
const SESSION_ACTIVITY_INTERVAL = 60000;
const SESSION_STATUS_INTERVAL = 30000;
const SESSION_WARNING_LEAD = 120000;
let sessionDeadline = null;
let sessionDeadlineTimer = 0;
let lastActivityRequest = -Infinity;
let lastStatusTick = Date.now();
let sessionWarning = null;
let sessionWarningReturnFocus = null;
let sessionReview = null;
let sessionQueue = Promise.resolve();
const sessionRequests = new Map();

function sessionRemaining() {
 if (!sessionDeadline) return null;
 const elapsed = Math.max(0, performance.now() - sessionDeadline.monotonic, Date.now() - sessionDeadline.wall);
 return {
  idle: sessionDeadline.idle - elapsed,
  absolute: sessionDeadline.absolute - elapsed,
 };
}

function acceptSessionDeadline(session) {
 if (!Number.isFinite(session?.idle_remaining_ms) || session.idle_remaining_ms <= 0 ||
     !Number.isFinite(session.absolute_remaining_ms) || session.absolute_remaining_ms <= 0) return;
 sessionDeadline = {
  idle: session.idle_remaining_ms,
  absolute: session.absolute_remaining_ms,
  monotonic: performance.now(),
  wall: Date.now(),
 };
 setSessionReview(false);
 scheduleSessionDeadline();
}

function placeSessionWarning() {
 if (!sessionWarning?.isConnected || sessionReview?.open || workstationLocked) return;
 const host = topAppDialog() || document.body;
 if (sessionWarning.parentElement !== host) {
  if (!sessionWarning.contains(document.activeElement)) sessionWarningReturnFocus = document.activeElement;
  host.append(sessionWarning);
 }
}

function renderSessionWarning(kind) {
 if (!kind) {
  const restoreFocus = sessionWarning?.contains(document.activeElement) && sessionWarningReturnFocus?.isConnected;
  sessionWarning?.remove();
  if (restoreFocus) sessionWarningReturnFocus.focus({preventScroll:true});
  sessionWarningReturnFocus = null;
  return;
 }
 if (!sessionWarning) {
  sessionWarning = document.createElement('aside');
  sessionWarning.id = 'session-warning';
  sessionWarning.className = 'session-warning';
  const message = document.createElement('p');
  message.setAttribute('role', 'status');
  const button = document.createElement('button');
  button.type = 'button';
  button.id = 'session-continue';
  button.className = 'primary';
  button.textContent = '继续工作';
  button.addEventListener('click', event => {
   if (event.isTrusted) sendSessionActivity(true);
  });
  sessionWarning.append(message, button);
 }
 const message = sessionWarning.firstElementChild;
 const button = sessionWarning.lastElementChild;
 const text = kind === 'absolute' ? '登录即将达到 12 小时上限，锁定后请重新登录。' : '工作台即将锁定。继续工作可延长登录时间。';
 if (message.textContent !== text) message.textContent = text;
 button.hidden = kind === 'absolute';
 if (!sessionWarning.isConnected) {
  sessionWarningReturnFocus = document.activeElement;
  document.body.append(sessionWarning);
 }
 placeSessionWarning();
}

function setSessionReview(active) {
 if (active) {
  if (!sessionReview) {
   sessionReview = document.createElement('dialog');
   sessionReview.id = 'session-review';
   sessionReview.setAttribute('aria-label', '核验登录状态');
   const message = document.createElement('p');
   message.setAttribute('role', 'status');
   message.textContent = '正在核验登录状态…';
   sessionReview.append(message);
   sessionReview.addEventListener('cancel', event => event.preventDefault());
   document.body.append(sessionReview);
  }
  document.body.classList.add('session-reviewing');
  if (!sessionReview.open) sessionReview.showModal();
 } else if (sessionReview?.open) {
  document.body.classList.remove('session-reviewing');
  sessionReview.close();
 }
}

function scheduleSessionDeadline() {
 clearTimeout(sessionDeadlineTimer);
 if (workstationLocked) return;
 const remaining = sessionRemaining();
 if (!remaining) return;
 const untilExpiry = Math.min(remaining.idle, remaining.absolute);
 if (untilExpiry <= 0) {
  reviewSession();
  return;
 }
 if (sessionReview?.open) return;
 renderSessionWarning(untilExpiry <= SESSION_WARNING_LEAD ?
   (remaining.absolute <= remaining.idle ? 'absolute' : 'idle') : null);
 const delay = untilExpiry > SESSION_WARNING_LEAD ? untilExpiry - SESSION_WARNING_LEAD : untilExpiry;
 sessionDeadlineTimer = setTimeout(scheduleSessionDeadline, Math.max(1, delay));
}

function lockWorkstation() {
 if (workstationLocked) return;
 setSessionReview(true);
 sessionReview.firstElementChild.textContent = '工作台已锁定，未提交的草稿已丢弃。';
 clearWorkstation();
 location.replace('/locked');
}
function clearWorkstation() {
 workstationLocked = true;
 clearTimeout(sessionDeadlineTimer);
 clearTimeout(toastTimer);
 clearInterval(sessionStatusTimer);
 workstationRequests.abort();
 workspaces?.release();
 renderSessionWarning(null);
 editorDirty = false;
 personSummaryId='';
 if(personnelTab&&personnelTab!=='training')query='';
 const personHeader=entity=>entity==='people'||entity==='activities';
 if(personHeader($('#detail').dataset.entity))$('#detail-title').textContent='';
 const clearPersonBack=personHeader(detailTrail.at(-1)?.entity);
 if($('#detail').ledgerOpener?.entity==='people')$('#detail').ledgerOpener=null;
 if(editorContext?.entity==='people')$('#edit-title').textContent='';
 if(editorContext?.reviewDialog)closeEditorReview(editorContext);
 editorContext = null;
 detailTrail = [];
 if(clearPersonBack)updateDetailBack();
 ++refreshSequence;
 ++editorSequence;
 ++detailSequence;
 OfficeUI.clearSession();TrainingUI.clearSession();ConsultationUI.clearSession();
 Object.assign(flowState,{mode:'person',term:'',department:'',range:'current'});
 ++noticeRequest;clearTimeout(midnightTimer);
 notice=null;planFlow=null;overviewOrigin=null;overviewVisits.clear();
 $('#edit-preview')?.replaceChildren();
 $('#today-notice').replaceChildren();
 departmentWorkspace.clearTools();
 departmentWorkspace.detachChart();
 schemas = {};
 token = '';
 state = {data:{}};
 visibleRows = [];
 selected.clear();
 for (const dialog of $$('dialog[open]')) {
  if (dialog === sessionReview) continue;
  dialog.appDirty = false;
  dialog.close();
 }
 for (const target of ['#content','#form-fields','#detail-content','#utility-content','#toast']) {
  $(target).replaceChildren();
 }
}

async function fetchSession(mode) {
 if (workstationLocked || !token) return;
 const activity = mode === 'activity';
 const signal = AbortSignal.any([workstationRequests.signal, AbortSignal.timeout(5000)]);
 try {
  const response = await fetch(activity ? '/api/auth/activity' : '/api/auth/status', activity ? {
   method: 'POST',
   headers: {'Content-Type':'application/json', 'X-App-Token': token},
   body: '{}',
   signal,
  } : {signal});
  if (workstationLocked) return;
  if (response.status === 401) {
   lockWorkstation();
   return;
  }
  if (!response.ok) return;
  const status = await response.json();
  if (workstationLocked || typeof status?.authenticated !== 'boolean') return;
  if (!activity && (typeof status.configured !== 'boolean' || typeof status.token !== 'string' || !status.token)) return;
  if (!status.authenticated) lockWorkstation();
  else acceptSessionDeadline(status.session);
 } catch {
  // A transient or incomplete response preserves the last confirmed deadline.
 }
}

function syncSession(mode) {
 if (workstationLocked || !token || sessionRequests.has(mode)) return;
 const pending = sessionQueue.then(() => fetchSession(mode));
 sessionRequests.set(mode, pending);
 sessionQueue = pending.finally(() => sessionRequests.delete(mode));
}

function reviewSession() {
 if (workstationLocked || !token) return;
 if (sessionDeadline) setSessionReview(true);
 syncSession('status');
}

function sendSessionActivity(explicit = false) {
 if (!token || workstationLocked || sessionReview?.open || document.hidden) return;
 const now = performance.now();
 if (sessionRequests.has('activity') || (!explicit && now - lastActivityRequest < SESSION_ACTIVITY_INTERVAL)) return;
 lastActivityRequest = now;
 syncSession('activity');
}

function noteSessionActivity(event) {
 if (!event.isTrusted || event.target.closest?.('#session-warning')) return;
 sendSessionActivity();
}

const sessionStatusTimer = setInterval(() => {
 const now = Date.now();
 const delayed = now - lastStatusTick >= SESSION_STATUS_INTERVAL * 1.5 || now < lastStatusTick;
 lastStatusTick = now;
 const remaining = sessionRemaining();
 if (delayed || (remaining && Math.min(remaining.idle, remaining.absolute) <= 0)) reviewSession();
 else syncSession('status');
}, SESSION_STATUS_INTERVAL);
for (const type of ['keydown','pointerdown','pointermove','touchstart']) {
 document.addEventListener(type, noteSessionActivity, {capture:true, passive:true});
}
document.addEventListener('close', placeSessionWarning, true);
window.addEventListener('pageshow', event => { if (event.persisted) reviewSession(); });
window.addEventListener('focus', () => {
 if (document.hidden) return;
 const remaining = sessionRemaining();
 if (remaining && Math.min(remaining.idle, remaining.absolute) <= 0) reviewSession();
 else syncSession('status');
});
document.addEventListener('visibilitychange', () => { if (!document.hidden) reviewSession(); });
async function startWorkspace(){
 render();
 try{
  // Bookmarks determine the heading even while bootstrap is pending or needs a retry.
  const registry=await import('/workspaces.js');
  if(workstationLocked)return;
  workspaces=registry.createWorkspaces($$('#nav a'));
  confirmExit=registry.confirmExit;
  render();
  const [{createContactsUI},b]=await Promise.all([import('/contacts.js'),api('/api/bootstrap')]);
  if(workstationLocked)return;
  workspaces.register(b.workspaces);
  const dataTools=await workspaces.load('data');
  if(workstationLocked)return;
  backupUI=dataTools.createBackupUI(b.backupModules);
  contactsUI=createContactsUI({esc,revealWorkspaceFocus,view:()=>state,search:q=>getSearchSession().search(q,{includeInactive:true}),draw:drawTable,detail,showDialog:showAppDialog,departmentLink:id=>ref('departments',id),searchText:contactSearchText,sort:()=>({key:sortKey,asc:sortAsc}),badge:statusBadge,empty,newButton:()=>buttonNew('contacts')});
  schemas=b.schemas;
  schemas.people.fields.find(f=>f.key==='completed_date').label='正式定科日期';
  token=b.token;
  acceptSessionDeadline(b.session);
  await refresh();
  if(!workstationLocked)scheduleNewDay();
 }catch(error){
  if(workstationLocked)return;
  startupError=error.message||'请检查本地服务。';
  render();
 }
}
startWorkspace();

// Native account disclosure: dismiss after choosing an action or moving outside it.
document.addEventListener('click',event=>{const menu=$('.account-menu');if(menu&&(event.target.closest('.account-menu button')||!event.target.closest('.account-menu')))menu.open=false;});
document.addEventListener('keydown',event=>{if(event.key==='Escape'){const menu=$('.account-menu');if(menu)menu.open=false;}});
