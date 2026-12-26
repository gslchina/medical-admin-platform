// Native ES module: presentation only; persistence stays in app.js.
export function createContactsUI(ctx) {
 const $=s=>document.querySelector(s), esc=ctx.esc;
 let kind='',returnFocus=null,matchView=null,matchQuery='',matchIds=new Set();
 function remember(){const active=document.activeElement;if(active?.closest('dialog'))return;const row=active?.closest('[data-contact-row]');returnFocus={id:row?.dataset.contactRow,creating:active?.matches('[data-new=contacts]'),element:row?null:active};}
 function restoreFocus(){
  if(document.querySelector('dialog[open]')||!returnFocus)return;
  const row=returnFocus.id?$('#list-table [data-contact-row="'+CSS.escape(returnFocus.id)+'"]'):null;
  const fallback=returnFocus.creating?$('#actions [data-new=contacts]'):$('#search')||$('#actions [data-new=contacts]');
  const target=row||(!returnFocus.id&&returnFocus.element?.isConnected?returnFocus.element:fallback);
  if(!target)return;
  target.focus({preventScroll:true});
  ctx.revealWorkspaceFocus(target);
 }
 function saved(id,creating){returnFocus={id,creating};restoreFocus();}
 function drawer(dialog,enabled){
  dialog.classList.toggle('entity-drawer',enabled);
  if(!dialog.dataset.drawerBound){dialog.dataset.drawerBound='true';dialog.addEventListener('close',()=>queueMicrotask(()=>{if(dialog.classList.contains('entity-drawer'))restoreFocus();}));}
 }
 function beginEditor(entity){
  const editor=$('#editor');drawer(editor,entity==='contacts');if(entity!=='contacts')return;
  remember();$('#detail').close();$('#edit-title').textContent='读取通讯录资料…';$('#form-fields').replaceChildren();$('#form-error').textContent='';
  editor.querySelector('[type=submit]').disabled=true;editor.setAttribute('aria-busy','true');ctx.showDialog(editor);
 }
 async function withDeadline(request){let timer;try{return await Promise.race([request,new Promise((resolve,reject)=>{timer=setTimeout(()=>reject(Error('读取超时，请重试。')),4500);})]);}finally{clearTimeout(timer);}}
 function editorReady(){$('#editor').removeAttribute('aria-busy');}
 function editorError(error,retry){editorReady();$('#edit-title').textContent='无法打开通讯录编辑';$('#form-error').textContent=error.message;const b=document.createElement('button');b.type='button';b.textContent='重试';b.addEventListener('click',retry);$('#form-fields').replaceChildren(b);}
 function beginDetail(entity){const d=$('#detail');remember();drawer(d,entity==='contacts');d.querySelector(':scope > .dialog-foot')?.remove();}
 function detailReady(entity){if(entity!=='contacts')return;const foot=$('#detail-content > .dialog-foot');if(foot)$('#detail').append(foot);}
 async function loadHistory(target,read,render,current){
  let busy=false;const message=document.createElement('p'),retry=document.createElement('button');
  retry.type='button';retry.textContent='重试';retry.hidden=true;target.replaceChildren(message,retry);
  async function load(){
   if(busy||!current())return;busy=true;retry.disabled=true;message.textContent='读取中…';target.setAttribute('aria-busy','true');
   try{const rows=await withDeadline(read());if(!current())return;if(rows.length)render(rows);else target.textContent='暂无历史记录';}
   catch(error){if(current()){message.textContent='读取历史失败：'+error.message;message.setAttribute('role','alert');retry.hidden=false;}}
   finally{busy=false;if(current()){retry.disabled=false;target.removeAttribute('aria-busy');}}
  }
  retry.addEventListener('click',load);await load();
 }
 function enhanceSearch(target,rows){
  for(const r of rows.filter(r=>r.entity==='contacts')){
   const body=target.querySelector('[data-detail="contacts"][data-id="'+CSS.escape(r.id)+'"]')?.closest('.search-result-body');
   const notes=r.fields.find(f=>f.label==='备注')?.value;if(!body||!notes)continue;
   const disclosure=document.createElement('details'),summary=document.createElement('summary'),text=document.createElement('p');
   summary.textContent='完整备注';text.className='contact-search-notes';text.textContent=notes;disclosure.append(summary,text);body.append(disclosure);
  }
 }
 function matches(row,query){const view=ctx.view();if(view!==matchView||query!==matchQuery){matchView=view;matchQuery=query;matchIds=new Set(ctx.search(query).map(r=>r.entity+':'+r.id));}return ctx.searchText(row).includes(query)||matchIds.has('contacts:'+row.id)||(row.person&&matchIds.has('people:'+row.person));}
 function filterRows(rows){return rows.filter(r=>!kind||(kind==='other'?!r.department:r.kind===kind));}
 function mount(){
  const toolbar=$('#content .toolbar');toolbar.classList.add('contacts-toolbar');const chips=document.createElement('div');chips.className='contact-chips';chips.setAttribute('aria-label','通讯录分类');
  for(const [key,label] of [['','全部'],['个人','个人'],['公用','公用'],['other','其他部门']]){const b=document.createElement('button');b.type='button';b.dataset.contactKind=key;b.textContent=label;b.setAttribute('aria-pressed',String(kind===key));b.addEventListener('click',()=>{kind=key;for(const el of chips.children)el.setAttribute('aria-pressed',String(el===b));ctx.draw();});chips.append(b);}
  toolbar.prepend(chips);$('#search').placeholder='搜索姓名、科室、拼音或号码';
 }
 function draw(rows){
  const focusedSort=document.activeElement?.dataset.sort;const target=$('#list-table');if(!rows.length){target.innerHTML=ctx.empty('暂无匹配的联系人','调整搜索或分类，或新增通讯录资料。',ctx.newButton());return;}
  const sort=(key,label)=>'<button class="quiet small" data-sort="'+key+'">'+label+(ctx.sort().key===key?(ctx.sort().asc?' ↑':' ↓'):'')+'</button>';
  const number=(label,value)=>value?`<div class="contact-number"><small>${label}</small><button class="link phone" data-quick-copy="${esc(value)}" aria-label="复制${esc(label)} ${esc(value)}">${esc(value)}</button></div>`:'';
  target.innerHTML=`<div class="table-wrap contacts-table"><table><thead><tr><th>${sort('name','名称')}／${sort('contact_name','联系人')}／${sort('kind','类型')}</th><th>${sort('department','所属科室／分组')}</th><th>${sort('phone','主号')}／${sort('short_phone','分机')}</th><th>备注</th><th>${sort('status','查看日状态')}</th><th>操作</th></tr></thead><tbody>${rows.map(r=>`<tr tabindex="0" data-contact-row="${esc(r.id)}" data-contact-entity="${r._person?'people':'contacts'}"><td data-label="名称"><button class="link contact-name" data-detail="${r._person?'people':'contacts'}" data-id="${esc(r.id)}">${esc(r.name)}</button>${r.contact_name?`<small class="subtext">${esc(r.contact_name)}</small>`:''}<small class="subtext">${esc(r.kind)}</small></td><td data-label="所属科室／分组">${r.department?ctx.departmentLink(r.department):esc(r.group||'其他部门')}</td><td data-label="联系电话">${number('主号',r.phone)}${number('分机',r.short_phone)}${r.extra?`<div class="contact-extra"><small>其他</small> ${esc(r.extra)}</div>`:''}${!r.phone&&!r.short_phone&&!r.extra?'<small>未登记号码</small>':''}</td><td class="contact-notes" data-label="备注">${esc(r.notes||'—')}</td><td data-label="状态">${ctx.badge(r)}${r.unavailable_reason?`<small class="subtext">${esc(r.unavailable_reason)}</small>`:''}</td><td data-label="操作"><div class="row-actions"><button class="link" data-detail="${r._person?'people':'contacts'}" data-id="${esc(r.id)}">详情</button><button class="quiet small" data-edit="${r._person?'people':'contacts'}" data-id="${esc(r.id)}">编辑</button></div></td></tr>`).join('')}</tbody></table></div>`;
  if(ctx.sort().key)target.querySelector('[data-sort="'+CSS.escape(ctx.sort().key)+'"]')?.closest('th').setAttribute('aria-sort',ctx.sort().asc?'ascending':'descending');
  if(focusedSort)target.querySelector('[data-sort="'+CSS.escape(focusedSort)+'"]')?.focus({preventScroll:true});
  for(const row of target.querySelectorAll('[data-contact-row]')){const open=()=>{row.focus();ctx.detail(row.dataset.contactEntity,row.dataset.contactRow);};row.addEventListener('click',e=>{if(!e.target.closest('button,a,input,select'))open();});row.addEventListener('keydown',e=>{if(e.target===row&&['Enter',' '].includes(e.key)){e.preventDefault();open();}});}
 }
 return {saved,loadHistory,withDeadline,enhanceSearch,mount,draw,filterRows,matches,beginEditor,editorReady,editorError,beginDetail,detailReady};
}
