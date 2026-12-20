// Paging, local settings and explicit corrections for legacy imports. No persistent browser storage.
const choice=(id,label,current)=>`<option value="${esc(id)}" ${id===current?'selected':''}>${esc(label)}</option>`;
const stamp=value=>value?value.replace('T',' '):'暂无记录';
function errorBox(message){
 return `<p class="notice" role="alert">${esc(message)}</p>`;
}

export async function render(loading){
 const host=document.createElement('div');
 host.id='data-tools';
 loading.replaceWith(host);
 if(dataTab==='history'){
  $('#page-subtitle').textContent='依据原版本纠错时会新增一条医疗版本，原历史仍可回看。';
  await historyPage(host);
 }else{
  $('#page-subtitle').textContent='设置只保存在本机，不随业务备份迁移。';
  host.className='settings-grid';
  host.innerHTML='<section class="panel" id="backup-settings"></section><section class="panel" id="brief-settings"></section>';
  await backupSettings(host.querySelector('#backup-settings'));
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
 const summary=r=>`<p>旧办公 JSON（v1）　新增 ${r.added} 项，跳过 ${r.skipped} 项，冲突 ${r.conflicts} 项，待匹配 ${r.pending} 项。JSON 不含附件。${r.imported_at?'迁入时间 '+esc(r.imported_at)+'。':''}</p>`;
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
  output.innerHTML=summary(report)+`<ol>${rows}</ol>`+(report.blocked?errorBox('迁入已阻断，请修正来源或映射后重新预览。'+(report.graph_error||'')):
   '<div class="dialog-foot"><button id="office-import-confirm" class="primary">确认迁入</button></div>');
  output.querySelectorAll('[data-map-row]').forEach(section=>{
   section.ontoggle=()=>{
    if(!section.open||section.querySelector('.mapping-fields'))return;
    const index=Number(section.dataset.mapRow);
    mountEditor(section,report.rows[index],backup.items[index]||{});
   };
  });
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
