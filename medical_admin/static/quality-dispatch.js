import {el,block,stack,line,split,panel,note,strong,head,field,input,select,button,table,download,upload,modes,titles,full} from './quality-ui.js';

export function dispatch(ctx,initial,project){
 const {data,month,call,show,exit,published}=ctx;
 const mode=select(modes,initial),kind=select(titles,project||'running');
 const due=input('date',today().slice(0,7)>month?today():month+'-'+new Date(+month.slice(0,4),+month.slice(5),0).getDate());
 const title=input('text','','默认用检查项目名称');
 const source=input('text','','例：本月在院清单'),basis=input('text','','可选，补充本次核查要求');
 const policy=note(''),sample=input('checkbox'),zero=input('checkbox');
 const rate=input('number','','输入比例'),count=input('number','','可选');
 const unit=select({case:'按病历',event:'按事件明细'});
 const sampleBox=el('label','mq-check',sample,'按比例抽查');
 const noneBox=el('label','mq-check',zero,'已核实，本月无应查对象');
 const opts=block('mq-grid',field('抽样单位',unit),field('比例（%）',rate),field('指定应抽数（优先）',count));
 const defaultStage=select({'归档':'归档','运行':'运行'});
 const stageBox=field('专项未填阶段时按',defaultStage);
 const roster=input('textarea','','QC-001，康复一科，事件01\nQC-002，康复一科，事件02');
 roster.rows=5;
 const scope=select({current:'在任质控员',all:'全部在职人员'});
 const departments=new Map(data.departments.map(d=>[d.id,d.name]));
 const department=select({'':'全部科室',...Object.fromEntries(departments)},'');
 const personSearch=input('search','','工号、姓名或科室');
 const rosterLabel='病历代号、科室、事件编号、病历阶段';
 const rosterField=field(rosterLabel,roster);
 const rosterHelp=note('');
 const rosterExample=roster.placeholder;
 const method=select({mixed:'组合分派',balance:'按量均分',rotate:'按月轮换',fixed:'固定分工'});
 const fixed=input('textarea','','每行一组，例如 康复一科=0012');
 fixed.rows=2;
 const pinned=field('固定科室与工号（可选）',fixed);
 const assignees=block('mq-people');
 const info=note('');
 const members=data.people.map(person=>{
  const box=input('checkbox'),label=person.name+' · '+person.employee_no;
  const dept=departments.get(person.department)||'科室未启用';
  const caption=el('span','mq-caption',el('span','',label),el('small','mq-note',dept+(person.inspector?'':' · 未兼任')));
  const wrap=el('label','mq-check',box,caption);
  assignees.append(wrap);
  return {person,box,label,wrap,dept};
 });
 const selected=()=>members.filter(m=>m.box.checked).map(m=>m.person);
 const empty=note('');
 function updateMembers(){
  const query=personSearch.value.trim().toLowerCase();
  let shown=0;
  for(const m of members){
   const eligible=scope.value==='all'||m.person.inspector;
   if(!eligible)m.box.checked=false;
   m.wrap.hidden=!eligible||(department.value&&department.value!==m.person.department)||
    !(m.label+' '+m.dept).toLowerCase().includes(query);
   if(!m.wrap.hidden)shown++;
  }
  const list=selected();
  assignees.hidden=!shown;
  empty.hidden=shown>0;
  empty.textContent=scope.value==='current'&&!members.some(m=>m.person.inspector)?
   '暂无在任质控员。请在人员管理的医生资料中设置兼任身份。':'未找到匹配人员，请调整科室或查找条件。';
  info.textContent=list.length?'已选 '+list.length+' 人 · '+list.map(p=>p.employee_no).join('、'):
   '勾选承担本次检查的人员，工号来自人员管理。';
 }
 personSearch.oninput=department.onchange=updateMembers;
 const assignments=panel(head('质控员分工',button('前往人员管理',()=>go('data/people'),'link')),
  block('mq-grid',field('分派方式',method),field('人员范围',scope)),
  block('mq-grid',field('所属科室',department),field('查找质控员',personSearch)),assignees,empty,info,pinned);
 const arrangement=panel(head('检查安排',note(month)),block('mq-grid',field('任务类型',mode),field('检查表',kind),field('完成期限',due)),
  policy,sampleBox,opts,block('mq-grid',field('任务名称',title),field('检查依据',basis)));
 const files=panel(head('应查名单',button('下载模板',async()=>download(await call('template',{kind:kind.value}),'病历质控名单'),'link'),
  button('导入名单',()=>upload(async file=>{
   const res=await call('roster',{file,kind:kind.value});
   if(!roster.isConnected||roster.value.trim()&&!confirm('用导入的清单替换当前输入吗？'))return;
   roster.value=res.rows.map(r=>[r.ref,r.dept,r.event,r.stage||'',...(kind.value==='vte'?[r.physician_no||'']:[])].join('\t')).join('\n');
   zero.checked=false;changed();
  }))),block('mq-grid',field('名单来源',source),stageBox),
  rosterField,rosterHelp,
  el('details','',el('summary','','核对科室名称'),note(data.departments.map(d=>d.name).join('、')||'请先在科室管理维护科室。')),noneBox);
 const preview=panel();
 const edit=stack(arrangement,files,assignments);
 const review=button('预览分派',previewPlan,'primary');
 const help=note('');
 let generation=0;
 function configure(){
  const direct=mode.value==='direct',monthly=mode.value==='monthly';
  if(!monthly)zero.checked=false;
  const partial=monthly?!full.has(kind.value):!direct&&sample.checked;
  opts.hidden=zero.checked||!partial;noneBox.hidden=!monthly;
  sampleBox.hidden=mode.value!=='special';
  assignments.hidden=direct||zero.checked;
  pinned.hidden=!['mixed','fixed'].includes(method.value);
  stageBox.hidden=zero.checked||['running','archive'].includes(kind.value);
  roster.disabled=zero.checked;
  const f=data.catalog[kind.value],vte=kind.value==='vte';
  unit.disabled=vte;
  if(vte)unit.value='case';
  basis.placeholder=vte?f.basis:'可选，补充本次核查要求';
  const label=rosterLabel+(vte?'、主治医师工号（选填）':'（每行一条）');
  rosterField.firstChild.textContent=label;
  roster.setAttribute('aria-label',label);
  roster.placeholder=vte?'QC-001，康复一科，，归档，0001':rosterExample;
  rosterHelp.textContent='只用脱敏代号，不填患者姓名、原始病案号或病历原文。可从 Excel 粘贴。'+
   (vte?'同一次住院只列一行，风险阶段在检查时选择。工号保留前导零。':'多次治疗请分行，区分事件编号。');
  const rule=direct?'直接核查所列病历':partial?'比例抽查':'所列名单全查';
  policy.textContent=rule+' · '+f.title+(f.running80?' · 江苏 2025 版 80 条 + 时限检查 · 不判级':
   vte?' · 按实际风险阶段分组核查':' · 每份 '+f.fields.length+' 项')+(kind.value==='archive'?' · 江苏 2025 版':'');
  help.textContent=direct?'确认后直接打开第一份检查表。':zero.checked?'确认后保留本月零申报记录。':'确认后按人导出派发表，由医务科线下交接。';
  review.textContent=direct?'预览抽检':'预览分派';
  updateMembers();
  // Blurring a field can fire change between pointerdown and click on this button.
  if(!preview.contains(review))preview.replaceChildren(head('核对安排'),help,review);
 }
 function changed(){
  generation++;
  ctx.markDirty();
  configure();
 }
 function onEdit(e){
  if(e.target!==personSearch&&e.target!==department)changed();
 }
 edit.addEventListener('input',onEdit);
 edit.addEventListener('change',onEdit);
 function payload(){
  const rows=zero.checked?[]:roster.value.split(/\r?\n/).filter(s=>s.trim()).map((s,i)=>{
   const parts=s.split(s.includes('\t')?'\t':/[,，]/).map(x=>x.trim());
   const vte=kind.value==='vte';
   if(parts.length>(vte?5:4)||!parts[0]||!parts[1])throw Error('请核对名单第 '+(i+1)+' 行，应包含病历代号和科室');
   return {ref:parts[0],dept:parts[1],event:parts[2]||'',stage:parts[3]||(stageBox.hidden?'':defaultStage.value),
    ...(vte?{physician_no:parts[4]||''}:{})};
  });
  if(!source.value.trim()||!due.value)throw Error('请填写完成期限和名单来源');
  if(!zero.checked&&!rows.length)throw Error('请填写名单，或确认本月无应查对象');
  if(!opts.hidden&&!rate.value&&!count.value)throw Error('请填写抽查比例或指定应抽数');
  const people=selected(),pins=Object.create(null);
  if(!assignments.hidden&&!people.length)throw Error('请在质控员分工中勾选人员');
  if(!assignments.hidden&&!pinned.hidden)for(const s of fixed.value.split(/\r?\n/).filter(s=>s.trim())){
   const [dept,no,...extra]=s.split('=').map(t=>t.trim());
   const matches=people.filter(p=>p.employee_no===no);
   if(!dept||pins[dept]||extra.length||matches.length!==1||!rows.some(r=>r.dept===dept))throw Error('固定分工请填名单中的科室和已勾选人员的工号，每科一行');
   pins[dept]=matches[0].id;
  }
  return {month,mode:mode.value,kind:kind.value,title:title.value,due:due.value,basis:basis.value,source:source.value,rows,
   unit:unit.value,zero:zero.checked,sample:!opts.hidden,rate:rate.value||'100',count:opts.hidden?'':count.value,
   inspectors:people.map(p=>p.id),allStaff:scope.value==='all',fixed:pins,method:method.value};
 }
 async function previewPlan(){
  const seq=generation,body=payload(),plan=await call('preview',body);
  if(seq!==generation||!edit.isConnected)return;
  const selectedRows=plan.rows.filter(r=>Object.hasOwn(r,'inspector'));
  const direct=plan.mode==='direct';
  const confirmPlan=button(direct?'开始逐份检查':plan.selected?'确认派发':'确认零申报',async()=>{
   if(seq!==generation)throw Error('安排已变更，请重新预览');
   const result=await call('publish',{...body,workRevision:plan.workRevision,seed:plan.settings.seed,fingerprint:plan.fingerprint});
   await published(result.task,direct);
  },'primary');
  preview.replaceChildren(head('确认安排'),strong(plan.title),note(modes[plan.mode]+' · '+plan.due+' 前'),
   line(strong(plan.selected+' / '+plan.population),plan.settings.unit==='case'?'份病历入选':'条明细入选'),
   note(['运行','归档'].map(stage=>stage+' '+selectedRows.filter(r=>r.stage===stage).length+' 条').join(' · ')),
   ...plan.workers.map(w=>split(w.name,strong(w.count))),
   el('details','',el('summary','','核对入选名单与分工'),
    table(['代号','科室',plan.kind==='vte'?'主治工号':'事件','负责人'],
     plan.rows.map(r=>[r.ref,r.dept,(plan.kind==='vte'?r.physician_no:r.event)||'—',r.name||'未抽中']))),
   help,confirmPlan);
  preview.scrollIntoView({block:'nearest'});
  confirmPlan.focus({preventScroll:true});
 }
 configure();
 show(split(button('‹ 返回检查安排',exit,'link'),note('检查月份 '+month)),block('mq-plan',edit,block('mq-side',preview)));
}
