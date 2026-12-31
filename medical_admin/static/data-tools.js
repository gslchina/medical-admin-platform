// Paging, local settings and explicit corrections for legacy imports. No persistent browser storage.
const choice=(id,label,current)=>`<option value="${esc(id)}" ${id===current?'selected':''}>${esc(label)}</option>`;
const stamp=value=>value?value.replace('T',' '):'暂无记录';
function errorBox(message){
 return `<p class="notice" role="alert">${esc(message)}</p>`;
}

// Use the same registered module names on the office shortcut and both restore prompts.
export function createBackupUI(moduleNames){
 const backupContents=['人员','科室','病区与床位','通讯录','全部历史','办公事项',...moduleNames,'附件和审计'].join('、');
 const summary='含人员、通讯录、历史、'+moduleNames.join('、')+'和附件原文';
 async function restoreFile(file){return keepUtilityOpen(async()=>{
  if(workstationLocked)throw Error('请重新登录');
  const response=await fetch('/api/restore',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-App-Token':token},body:file,signal:workstationRequests.signal});
  if(response.status===401){lockWorkstation();throw Error('请重新登录');}
  const result=await response.json();
  if(workstationLocked)throw Error('请重新登录');
  if(!response.ok)throw Error(result.error||'备份恢复失败，请重试');return result;
 });}
 const backupScope=`包含${backupContents}。仅会诊原档单独加密，整库备份请妥善保管。`;
 async function backupReminder(container){
  if(!container||workstationLocked)return;
  const list=document.createElement('div');
  list.className='notice backup-warning';list.hidden=true;list.setAttribute('role','status');
  container.prepend(list);
  try{
   const {warnings}=await api('/api/backup/status');
   if(!list.isConnected||workstationLocked||!warnings.length)return;
   list.textContent=warnings.join(' ');
   const settings=document.createElement('button');
   settings.type='button';settings.className='link';settings.dataset.go='data/settings';settings.textContent='查看备份设置';
   list.append(' ',settings);list.hidden=false;
  }catch{
   if(list.isConnected&&!workstationLocked){list.textContent='暂时无法核对上次备份时间，请检查本机备份。';list.hidden=false;}
  }
 }
 let downloading=false;
 async function downloadBackup(button){
  if(button.disabled)return;
  if(downloading)return toast('正在建立完整业务备份，请稍候');
  downloading=true;
  button.disabled=true;
  try{
   const result=await api('/api/backup',{}),link=document.createElement('a');
   link.href='/api/backup/download?name='+encodeURIComponent(result.name);
   link.download=result.name;link.click();toast('完整业务备份已建立');
   if(page==='data'&&dataTab==='backups')loadBackups();
  }finally{downloading=false;button.disabled=false;}
 }
 async function loadBackups(){
  const target=$('#backup-list');
  if(!target)return;
  try{
   const rows=await api('/api/backups');
   if(!target.isConnected)return;
   target.innerHTML=rows.map(r=>`<div class="activity">${r.valid
     ?`<a href="/api/backup/download?name=${encodeURIComponent(r.name)}${r.packed?'&amp;packed=1':''}" download>${esc(r.name)}</a>${r.packed?'<span class="small">合并为完整文件下载</span>':''}`
     :`<span>${esc(r.name)}</span><strong>校验失败，无法下载</strong>`}
     <small>${Math.ceil(r.size/1024)} KB</small></div>`).join('')||'<p>尚无备份。</p>';
  }catch(error){if(target.isConnected)target.textContent=error.message;}
 }
 function showRestore(){
  utility('恢复完整业务备份',`<p>先校验文件并备份当前业务库，再整库替换。无法只恢复某一天。登录密码保持不变。</p>
    <p>${esc(backupScope)}</p>
    <p>会诊原档随备份恢复。调阅时请使用制作该备份时的独立原档密码，登录密码不能替代。</p>
    <label>选择完整业务备份 <input type="file" id="restore-file" accept=".sqlite3"></label>
    <button id="restore-confirm" class="danger">核对并恢复</button>`);
  const button=$('#restore-confirm');
  button.onclick=async()=>{
   const file=$('#restore-file').files[0];
   if(!file)return toast('请选择备份文件');
   const {busy,dirty}=exitState({ignoreUtility:true});
   if(busy)return toast('正在处理，请稍候再恢复');
   const warning=dirty?'恢复会放弃未保存的内容。\n':'';
   if(!confirm(warning+`使用“${file.name}”恢复完整业务库？\n将先备份当前资料，再替换全部业务资料，包括${backupContents}。登录密码不变，会诊原档请使用备份对应的原档密码。`))return;
   button.disabled=true;
   try{await restoreFile(file);clearWorkstation();location.reload();}
   catch(error){toast(error.message);button.disabled=false;}
  };
 }
 function renderDataTools(){
  const reports=`<section class="panel"><div class="panel-head"><h3>医疗汇总报表</h3></div>
    <div class="panel-body"><p>报表快照日期 ${state.date}。仅用于导出汇总，不影响完整备份与恢复。</p>
     <div class="calendar-row"><a href="/api/report?kind=departments&date=${state.date}">导出科室人员汇总</a><a href="/api/report?kind=beds&date=${state.date}">导出床位分配汇总</a></div>
     <p>首次建档日期 ${esc(state.earliest||'尚未建档')} · 当前数据版本 ${state.revision}</p></div></section>`;
  if(dataTab==='backups'){
   $('#page-title').ariaDescription='完整业务库的备份与恢复不受查看日期限制。';
   $('#content').innerHTML=`<div class="settings-grid"><section class="panel"><div class="panel-head"><h3>备份与恢复</h3></div>
     <div class="panel-body"><p>${esc(backupScope)}</p><div class="actions"><button class="primary" data-action="backup">下载完整业务备份</button>
     <button data-action="restore">从备份恢复</button></div>
     <p>每日首次使用自动备份，保留最近 30 份有效日备份。手动备份不会自动清理。</p>
     <p>当天保留完整文件，历史日备份复用相同数据块。换机请下载完整文件。<button type="button" class="link" data-go="data/settings">设置外部副本</button></p>
     <p>备份会保留历史关联。恢复时若仍有记录引用已停用的病区等对象，系统会提示冲突并保留当前库。</p>
     <div id="backup-list" aria-live="polite">正在校验备份…</div></div></section>${reports}</div>`;
   loadBackups();
   return;
  }
  const kinds=['buildings','departments','people','wards','allocations','beds','rotations','contacts','activities'];
  $('#page-title').ariaDescription='按资料类型下载模板、预检导入或导出快照。导入的生效日期在预检时单独核对。';
  $('#content').innerHTML=`<div class="settings-grid exchange-grid"><section class="panel">
    <div class="panel-head"><h3>Excel 数据交换</h3><span class="small">导出快照 ${state.date}</span></div>
    <div class="panel-body">${kinds.map(k=>`<div class="exchange-row" data-exchange="${k}">
     <strong>${esc(schemas[k].label)}</strong>
     <a href="/api/export?entity=${k}&template=1&date=${state.date}" aria-label="下载${esc(schemas[k].label)}模板">模板</a>
     <button class="quiet small" data-import="${k}" aria-label="${esc(schemas[k].label)}导入">预检导入</button>
     <a href="/api/export?entity=${k}&date=${state.date}" aria-label="导出${esc(schemas[k].label)}快照">导出</a></div>`).join('')}</div></section>
    <div class="exchange-more">${reports}<section class="panel"><div class="panel-head"><h3>旧办公站迁入</h3></div>
    <div class="panel-body"><p>旧站 JSON 只迁入办公记录，不含附件原文。整库恢复请使用完整业务备份。</p>
    <div class="actions"><button data-office="import">迁入旧办公站 JSON</button><button data-go="data/backups">备份与恢复</button></div></div></section>
    <section class="panel"><div class="panel-head"><h3>全院核定床位</h3><span data-approved-beds>${approvedBedValue()}</span></div>
     <div class="panel-body"><button type="button" data-go="beds/config?section=approved">维护核定床位</button></div></section></div></div>`;
 }
 return {summary,backupReminder,downloadBackup,showRestore,renderDataTools,busy:()=>downloading};
}

export function create(loading){
 const host=document.createElement('div');
 host.id='data-tools';
 loading.replaceWith(host);
 function settingsState(){
  const fields=host.querySelectorAll('#external-form input,#brief-settings-form input');
  return {
   dirty:[...fields].some(field=>field.value!==field.defaultValue),
   busy:Boolean(host.querySelector('form[data-saving],form[data-busy]')),
  };
 }
 return {start:()=>render(host),state:settingsState};
}

async function render(host){
 if(dataTab==='history'){
  $('#page-title').ariaDescription='依据原版本纠错时会新增一条医疗版本，原历史仍可回看。';
  await historyPage(host);
 }else{
  $('#page-title').ariaDescription='设置只保存在本机，不随业务备份迁移。';
  host.className='settings-grid';
  host.innerHTML='<section class="panel" id="backup-settings"></section><section class="panel" id="brief-settings"></section>';
  await Promise.all([backupSettings(host.querySelector('#backup-settings')),briefSettings(host.querySelector('#brief-settings'))]);
 }
}

async function backupSettings(host){
 const paint=info=>{
  host.innerHTML=`<div class="panel-head"><h3>外部备份副本</h3></div>
  <div class="panel-body">
   ${info.warnings.length?errorBox(info.warnings.join(' ')):''}
   <dl class="settings-status">
    <dt>本机最近备份</dt><dd>${esc(stamp(info.local_at))}</dd>
    <dt>最近外部副本</dt><dd>${info.directory?esc(stamp(info.external_at)):'尚未启用'}</dd>
    ${info.copy?`<dt>副本文件</dt><dd>${esc(info.copy)}</dd>`:''}
   </dl>
   <form id="external-form" autocomplete="off">
    <label class="field"><span>已挂载的外部目录</span><input name="directory" type="text" required value="${esc(info.directory)}" placeholder="填写本机可访问的完整目录路径"></label>
    <p class="small">请使用有权限保管业务资料的目录。首次启用会写入完整业务库，含人员、附件和历史。每日备份和手动备份会更新同一副本。停用保留已有文件。</p>
    <div class="actions"><button type="submit" class="primary">保存并生成副本</button>
    ${info.directory?'<button type="button" id="disable-external">停用外部副本</button>':''}
    <button type="button" class="link" data-go="data/backups">查看备份</button></div>
    <p class="form-error" role="alert"></p></form></div>`;
  const form=host.querySelector('form');
  async function save(directory){
   const message=host.querySelector('[role=alert].form-error');
   const buttons=[...form.querySelectorAll('button,input')];
   if(form.dataset.saving)return;
   if(directory&&!confirm('将完整业务资料写入所选目录。请确认目录正确并已限制访问。'))return;
   if(!directory&&!confirm('停用后将不再更新外部副本，已有文件仍会保留。'))return;
   form.dataset.saving='yes';
   buttons.forEach(b=>b.disabled=true);
   message.textContent=directory?'正在写入并校验完整副本…':'正在停用…';
   try{
    const next=await api('/api/backup/settings',{directory});
    if(!host.isConnected||workstationLocked)return;
    paint(next);toast(directory?'外部副本已校验并保存':'已停用，已有文件保留');
   }catch(error){message.textContent=error.message;}
   finally{delete form.dataset.saving;buttons.forEach(b=>b.disabled=false);}
  }
  form.onsubmit=event=>{
   event.preventDefault();
   const path=form.elements.directory.value.trim();
   if(path)save(path);else form.elements.directory.focus();
  };
  const disable=host.querySelector('#disable-external');
  if(disable)disable.onclick=()=>save('');
 };
 try{
  const value=await api('/api/backup/status');
  if(host.isConnected&&!workstationLocked)paint(value);
 }catch(error){host.innerHTML=errorBox(error.message);}
}

async function historyPage(host){
 let sequence=0,mode='history',before='',entity='',stack=[];
 host.innerHTML=`<section class="panel">
  <div class="toolbar">
   <div class="tabs" role="group" aria-label="历史范围">
    <button data-history-mode="history" class="active" aria-pressed="true">医疗版本</button>
    <button data-history-mode="audit" aria-pressed="false">操作审计</button>
   </div>
   <select id="history-entity" aria-label="历史资料类别"><option value="">全部资料</option>${Object.entries(schemas).map(([k,s])=>choice(k,s.label,'')).join('')}</select>
   <button id="history-refresh">刷新</button>
  </div>
  <div id="history-results" aria-live="polite"></div>
  <div class="panel-body actions"><button id="history-newer" disabled>上一页</button><button id="history-older" disabled>下一页</button></div>
 </section>`;
 const output=host.querySelector('#history-results'),selector=host.querySelector('select');
 const prev=host.querySelector('#history-newer'),next=host.querySelector('#history-older');
 async function load(){
  const turn=++sequence;
  prev.disabled=next.disabled=true;
  output.textContent='正在读取历史…';
  const query=new URLSearchParams({mode,before,entity});
  try{
   const record=await api('/api/audit?'+query);
   if(!host.isConnected||turn!==sequence||workstationLocked)return;
   const medical=mode==='history';
   const header=medical?['资料类别','记录','生效日期','保存时间','原因','操作']:['序号','操作','登记时间','说明'];
   const rows=record.items.map(row=>{
    const fields=medical?[esc(schemas[row.entity]?.label||row.entity),esc(row.title||row.id),esc(row.effective),esc(stamp(row.created)),
      esc(row.reason),`<button class="link" data-revert="${esc(row.entity)}" data-id="${esc(row.id)}" data-seq="${row.seq}">依据此版纠错</button>`]:
      [String(row.seq),esc(row.action),esc(stamp(row.created)),esc(row.summary||'—')];
    return '<tr>'+fields.map(v=>'<td>'+v+'</td>').join('')+'</tr>';
   }).join('');
   output.innerHTML=rows?`<div class="table-wrap" tabindex="0" aria-label="记录明细"><table class="history-table"><thead><tr>${header.map(label=>'<th scope="col">'+label+'</th>').join('')}</tr></thead><tbody>${rows}</tbody></table></div>`:
      empty('没有相应记录','可选择其他资料类别或刷新。');
   next.disabled=!record.more;prev.disabled=!stack.length;
   next.onclick=()=>{stack.push(before);before=String(record.items.at(-1).seq);load();};
   prev.onclick=()=>{before=stack.pop()||'';load();};
  }catch(error){if(turn===sequence)output.innerHTML=errorBox(error.message);}
 }
 function first(){stack=[];before='';return load();}
 selector.onchange=()=>{entity=selector.value;first();};
 host.querySelector('#history-refresh').onclick=first;
 host.querySelectorAll('[data-history-mode]').forEach(button=>{
  button.onclick=()=>{
   mode=button.dataset.historyMode;
   selector.hidden=mode==='audit';selector.value=entity='';
   host.querySelectorAll('[data-history-mode]').forEach(b=>{
    b.classList.toggle('active',b===button);b.setAttribute('aria-pressed',String(b===button));
   });
   first();
  };
 });
 await first();
}


// A mapping belongs to a specific file and row. Any edit invalidates the last signed preview.
export function importOffice(office,departments,commit){
 const enabled=departments.filter(d=>d.status==='启用');
 const options=(current,blank)=>choice('',blank,current)+enabled.map(d=>choice(d.id,d.name+' · '+d.id.slice(-6),current)).join('');
 const mappings=new Map(),actions={add:'新增',skip:'跳过',invalid:'阻断',conflict:'冲突'};
 const summary=r=>`<p class="import-summary" tabindex="-1">旧办公 JSON（v1）　<span>新增 ${r.added} 项，</span><span>跳过 ${r.skipped} 项，</span><span>冲突 ${r.conflicts} 项，</span><span>待匹配 ${r.pending} 项。</span><span>JSON 不含附件。</span>${r.imported_at?'迁入时间 '+esc(r.imported_at)+'。':''}</p>`;
 utility('迁入旧工作台记录',`<div class="ledger-drawer import-ledger">
  <p>选择旧站导出的 JSON。相同编号、相同内容会跳过，冲突会阻断整批。请核对名单，确认前会自动完整备份。</p>
  <label class="field">JSON 备份文件<input id="office-import-file" type="file" accept=".json,application/json"></label>
  <div class="actions"><button id="office-import-preview">预览迁入</button><span id="mapping-status" role="status"></span></div>
  <div id="office-import-result"></div></div>`);
 const input=$('#office-import-file'),button=$('#office-import-preview'),output=$('#office-import-result');
 const status=$('#mapping-status'),dialog=$('#utility');
 let generation=0,submitting=false;
 const active=turn=>turn===generation&&output.isConnected&&dialog.open&&!workstationLocked;
 dialog.addEventListener('close',()=>{
  generation++;mappings.clear();input.value='';
  output.closest('.import-ledger')?.remove();
 },{once:true});
 input.onchange=()=>{generation++;mappings.clear();output.replaceChildren();status.textContent='';};
 function mountEditor(container,line,source){
  const map=mappings.get(line.id)||{};
  const targets=map.targets||(Array.isArray(source.targets)?source.targets:[]);
  const receipts=source.received&&typeof source.received==='object'?Object.keys(source.received):[];
  const collection=source.kind==='collections'||targets.length||receipts.length;
  const holder=document.createElement('div');
  holder.className='mapping-fields';
  holder.innerHTML=`<label class="field">负责科室<select data-map="department">${options(map.department||'','按来源匹配或保留原名称')}</select></label>
   ${collection?`<fieldset><legend>应报科室名单</legend>
   <p class="small">只勾选来源明确的科室，不默认全选。有收件时间的旧科室必须逐条对应。</p>
   <div class="mapping-targets">${enabled.map(d=>`<label><input type="checkbox" data-target value="${esc(d.id)}" ${targets.includes(d.id)?'checked':''}> ${esc(d.name)} · ${esc(d.id.slice(-6))}</label>`).join('')}</div>
   ${receipts.map(id=>`<label class="field">旧收件科室 ${esc(id)} · ${esc(source.received[id])}
    <select data-receipt="${esc(id)}">${options(map.target_ids?.[id]||id,'请选择收件科室')}</select></label>`).join('')}</fieldset>`:''}`;
  holder.onchange=()=>{
   generation++;
   const dept=holder.querySelector('[data-map=department]').value;
   const next=dept?{department:dept}:{};
   if(collection){
    next.targets=[...holder.querySelectorAll('[data-target]:checked')].map(n=>n.value);
    next.target_ids=Object.fromEntries([...holder.querySelectorAll('[data-receipt]')].map(n=>[n.dataset.receipt,n.value]));
   }
   if(Object.keys(next).length)mappings.set(line.id,next);else mappings.delete(line.id);
   output.querySelector('#office-import-confirm')?.remove();
   status.textContent='映射已变更，请重新预览。';
   dialog.appDirty=true;
  };
  container.append(holder);
 }
 function lines(result,backup){
  const report=result.report,current=new Map(office.items.map(r=>[r.id,r]));
  const preview=new Map(result.items.map(r=>[r.id,r]));
  const rows=report.rows.map((line,index)=>{
   const raw=backup.items[index]||{},item=preview.get(line.id);
   const dept=item?.dept||raw.dept||'未指定';
   const old=current.get(line.id);
   const described=line.action==='conflict'&&old?
    `<p>当前记录　${esc(old.title)} · ${esc(old.date)} · ${esc(old.status)}</p>
    <p class="small">请在来源中核对编号和内容后重新选择文件。本机记录不会被覆盖。</p>`:'';
   const revise=line.id&&line.action!=='skip'&&line.action!=='conflict';
   return `<li><strong>第 ${line.row} 行 · ${esc(actions[line.action])}</strong>　${esc(line.id||'缺编号')}
    <p>${esc(raw.title||'无标题')} · ${esc(raw.date)} · ${esc(raw.status)} · ${esc(dept)}</p>
    ${line.reason?`<p class="mt-attention">${esc(line.reason)}</p>`:''}${described}
    ${item?.targets?.length?`<p class="small">应报 ${item.targets.length} 科 · ${item.targets.map(id=>esc(departments.find(d=>d.id===id)?.name||id)).join('、')}</p>`:''}
    ${revise?`<details data-map-row="${index}"><summary>核对科室与名单${mappings.has(line.id)?'（已调整）':''}</summary></details>`:''}</li>`;
  }).join('');
  const first=report.rows.find(line=>line.action==='invalid'||line.action==='conflict');
  const cause=first?`第 ${first.row} 行 · ${first.reason||actions[first.action]}`:'';
  const graph=report.graph_error!==first?.reason?report.graph_error:'';
  const reasons=[cause,graph].filter(Boolean).join('。');
  const warning=report.blocked?errorBox('迁入已阻断。'+(reasons?reasons+'。':'')+'请修正来源或映射后重新预览。'):'';
  output.innerHTML=summary(report)+warning+`<ol>${rows}</ol>`+(report.blocked?'':
   '<div class="actions import-confirm"><button id="office-import-confirm" class="primary">确认迁入</button></div>');
  output.querySelectorAll('[data-map-row]').forEach(section=>{
   section.ontoggle=()=>{
    if(!section.open||section.querySelector('.mapping-fields'))return;
    const index=Number(section.dataset.mapRow);
    mountEditor(section,report.rows[index],backup.items[index]||{});
   };
  });
  const heading=output.querySelector('.import-summary');
  heading.focus({preventScroll:true});
  heading.scrollIntoView({block:'start',container:'nearest'});
 }
 button.onclick=async()=>{
  const turn=++generation;
  output.replaceChildren();button.disabled=true;status.textContent='正在预览…';
  try{
   const file=input.files[0];
   if(!file)throw Error('请先选择 JSON 备份');
   if(file.size>12*1024*1024)throw Error('文件超过 12 MB');
   let backup;
   try{backup=JSON.parse(await file.text());}catch{throw Error('无法读取 JSON，请检查文件格式。');}
   if(!active(turn))return;
   const candidate={backup,revision:office.revision,mappings:Object.fromEntries(mappings)};
   const result=await api('/api/office/import/preview',candidate);
   if(!active(turn))return;
   status.textContent='';lines(result,backup);
   if(result.report.blocked)return;
   const confirmButton=output.querySelector('#office-import-confirm');
   confirmButton.onclick=async()=>{
    if(submitting||!active(turn))return;
    submitting=true;
    const controls=[...dialog.querySelectorAll('input,select,button')].filter(n=>!n.disabled);
    controls.forEach(n=>n.disabled=true);
    try{
     const done=await commit({...candidate,preview_token:result.preview_token});
     if(!active(turn))return;
     dialog.appDirty=false;output.innerHTML=summary(done.report);
     mappings.clear();input.value='';button.hidden=input.hidden=true;
     toast('迁入完成');
    }catch(error){if(active(turn))output.textContent=error.message;}
    finally{submitting=false;controls.forEach(n=>n.disabled=false);}
   };
  }catch(error){if(active(turn))status.textContent=error.message;}
  finally{button.disabled=false;}
 };
}

async function briefSettings(host){
 function paint(state){
  host.innerHTML=`<div class="panel-head"><h3>AI 简报接口配置</h3></div><div class="panel-body">
   <p>${state.configured?'已配置，可按需测试连接。':'未配置，仍可使用本地大纲和导出。'}</p>
   <form id="brief-settings-form" autocomplete="off">
    <label class="field">API Base URL<input type="url" required name="base" value="${esc(state.base)}" placeholder="http://127.0.0.1:11434/v1"></label>
    <label class="field">Model 名称<input name="model" required maxlength="160" value="${esc(state.model)}" placeholder="填写服务提供的模型名称"></label>
    <label class="field">API Key<input type="password" name="key" autocomplete="new-password" maxlength="2048" placeholder="${state.has_key?'已设置，同一地址留空保留原密钥':'本机接口可留空'}"></label>
    <p class="small">密钥仅保存在本机配置文件，请保护当前系统账户。更换地址需要重新填写。测试只发送固定检查语句。正式生成前还需逐次预览并确认。</p>
    <div class="actions">
     <button type="submit" class="primary">保存配置</button>
     <button type="button" id="brief-test" ${state.configured?'':'disabled'}>测试连接</button>
     ${state.configured?'<button type="button" id="brief-disable" class="link">停用并清除配置</button>':''}
    </div><p role="status"></p>
   </form><button type="button" class="link" data-go="office/brief">打开工作汇总与简报</button></div>`;
  const form=host.querySelector('form'),check=form.querySelector('#brief-test');
  const status=form.querySelector('[role=status]');
  form.oninput=()=>{check.disabled=true;status.textContent='请先保存配置，再测试连接。';};
  async function invoke(action){
   if(form.dataset.busy)return;
   const fields=Object.fromEntries(new FormData(form));
   if(action==='disable'&&!confirm('确认清除本机接口设置和密钥？本地简报不受影响。'))return;
   if(action==='test'&&!confirm('将向已保存的接口发送固定的连接测试，不含工作资料。继续吗？'))return;
   form.dataset.busy='1';
   const enabled=[...form.querySelectorAll('input,button')].filter(b=>!b.disabled);
   enabled.forEach(b=>b.disabled=true);
   status.textContent=action==='test'?'正在检查连接…':'正在保存…';
   try{
    if(action==='test'){
     await api('/api/brief/test',{});status.textContent='连接成功。';
    }else{
     const next=await api('/api/brief/settings',action==='disable'?{disable:true}:fields);
     if(!workstationLocked&&form.isConnected){paint(next);toast(next.configured?'简报接口配置已保存':'接口设置已清除');}
    }
   }catch(error){status.textContent=error.message;}
   finally{form.elements.key.value='';delete form.dataset.busy;enabled.forEach(b=>b.disabled=false);}
  }
  form.onsubmit=event=>{event.preventDefault();invoke('save');};
  check.onclick=()=>invoke('test');
  const clear=form.querySelector('#brief-disable');
  if(clear)clear.onclick=()=>invoke('disable');
 }
 try{
  const value=await api('/api/brief/settings');
  if(host.isConnected&&!workstationLocked)paint(value);
 }catch(error){host.innerHTML=errorBox(error.message);}
}

async function readBrief(ticket,output,signal){
 const response=await apiResponse('/api/brief/generate',{ticket,confirmed:true},signal);
 if(!response.ok)throw Error((await response.json()).error||'生成失败，请使用本地大纲。');
 const decoder=new TextDecoder('utf-8',{fatal:true}),reader=response.body.getReader();
 let pending='',text='',done=false;
 try{
  for(;;){
   const result=await reader.read();
   if(workstationLocked||!output.isConnected)throw Error('已离开简报页面。');
   if(result.done)break;
   pending+=decoder.decode(result.value,{stream:true});
   const lines=pending.split('\n');pending=lines.pop();
   for(const line of lines){
    if(!line)continue;
    const event=JSON.parse(line);
    if(event.error)throw Error(event.error);
    if(event.done===true)done=true;
    else if(typeof event.delta==='string'){
     text+=event.delta;
     output.textContent=text;
     output.scrollTop=output.scrollHeight;
    }
   }
  }
  if(!done||!text.trim()||pending.trim())throw Error('生成未完成，本地简报已保留。');
  return text;
 }finally{if(!done)await reader.cancel().catch(()=>{});reader.releaseLock();}
}

export async function previewBrief(request,host,apply){
 const preview=await api('/api/brief/preview',request);
 if(!host.isConnected||workstationLocked||topAppDialog())return;
 utility('核对本次发送内容',`<div class="ledger-drawer brief-preview">
  <p>目标接口　${esc(preview.base)}<br>模型　${esc(preview.model)}</p>
  <p>仅保留预设的管理用语。发送 ${preview.items.length} 项，排除 ${preview.omitted} 项。附件、原文、人员、科室和统计数字不发送。</p>
  <details><summary>本次写作要求</summary><p>${esc(preview.instruction)}</p></details>
  <ol>${preview.items.map(row=>`<li><strong>${esc(row.标题)}</strong> · ${esc(row.状态)}<p>${row.备注.map(esc).join(' / ')||'无备注'}</p></li>`).join('')}</ol>
  <p class="small">请核对脱敏后的含义。生成内容需要人工复核。5 分钟内确认有效，关闭后不发送。</p>
  <div id="ai-progress" role="status"></div>
  <div class="dialog-foot"><button type="button" id="ai-cancel">返回选材</button>
   <button type="button" id="ai-approve" class="primary">确认发送并生成</button></div></div>`);
 const dialog=$('#utility'),send=$('#ai-approve'),back=$('#ai-cancel'),progress=$('#ai-progress');
 $('#utility-content').scrollTop=0;
 const controller=new AbortController(),stop=()=>controller.abort();
 back.onclick=()=>{stop();requestDialogDismiss(dialog);};
 dialog.addEventListener('close',()=>{
  stop();workstationRequests.signal.removeEventListener('abort',stop);
  progress.closest('.brief-preview')?.remove();
 },{once:true});
 send.onclick=async()=>{
  if(send.disabled||!host.isConnected||workstationLocked)return;
  send.disabled=true;back.textContent='停止接收并返回';
  workstationRequests.signal.addEventListener('abort',stop,{once:true});
  progress.textContent='已发送，正在生成。停止接收会保留本地大纲。';
  progress.scrollIntoView({block:'nearest'});
  try{
   const text=await readBrief(preview.ticket,progress,controller.signal);
   if(workstationLocked||controller.signal.aborted||!dialog.open||!host.isConnected||!progress.isConnected)return;
   dialog.close();apply(text);
   toast('已生成可编辑草稿，请对照本地选材核对。');
  }catch(error){
   if(workstationLocked||controller.signal.aborted||!dialog.open||!progress.isConnected)return;
   progress.textContent=error.message+' 可直接返回本地大纲。';back.textContent='返回选材';
   send.hidden=true;back.focus();
  }
 };
}
