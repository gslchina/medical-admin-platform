'use strict';
const methods={fixed:'固定分工',rotate:'按月轮换',balance:'按量均分',mixed:'组合分派'};
function download(file,name){
  const blob=new Blob([Uint8Array.from(atob(file),c=>c.charCodeAt(0))],{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'});
  const a=el('a','');a.download=name+'.xlsx';a.href=URL.createObjectURL(blob);
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
function chooseXlsx(callback){
  const control=input('file');control.accept='.xlsx';
  control.onchange=guard(async()=>{
    const file=control.files[0];if(!file)return;
    if(file.size>5*1024*1024)throw Error('请选择 5 MiB 以内的工作簿');
    const bytes=new Uint8Array(await file.arrayBuffer());
    let s='';
    for(let i=0;i<bytes.length;i+=16384)s+=String.fromCharCode(...bytes.subarray(i,i+16384));
    await callback(btoa(s),file.name);
  });
  control.click();
}
function renderDispatch(opts={}){
  const reviewers=users.filter(u=>u.active&&u.role==='inspector');
  const mode=select(modes,opts.mode||'monthly'),kind=select(kinds,opts.kind||'blood');
  const period=input('month',month),title=input('text','','留空沿用项目名称');
  const due=input('date',localDay(new Date(Number(month.slice(0,4)),Number(month.slice(5)),0)));
  const source=input('text','','名单出处和取数期间'),basis=input('text','','专项检查要求或文件版本');
  const roster=input('textarea','','QC-001，康复一科，事件01\nQC-002，康复二科，事件02');
  const zero=input('checkbox'), sample=input('checkbox'), rate=input('number','','比例 1–100');
  const unit=select({case:'按住院编号',event:'按事件明细'}),count=input('number','','默认向上取整');
  const method=select(methods,'mixed'),fixed=input('textarea','','康复一科=qc1\n康复二科=qc2');
  const pin=field('固定科室 · 每行填写 科室=账号',fixed);
  const stage=select({'归档':'归档','运行':'运行'});
  const defaultStage=field('未标注阶段的专项病历按此归类',stage);
  const preview=section(heading('分派预览'),note('选择人员并填写名单后预览。核对范围与每人工作量，再确认派发。'));
  const preset=select({'':'选择常用分工',...Object.fromEntries(listing.presets.map((p,i)=>[i+1,p.name]))},'');
  const members=block('q-members');
  const checks=reviewers.map(u=>{
    const cb=input('checkbox');cb.checked=true;
    members.append(el('label','q-choice',cb,u.name+' · '+u.username));return cb;
  });
  if(!reviewers.length) members.append(note('请先在“人员与权限”建立质控员账号。'));
  const info=note('');
  const sampling=block('q-cols',field('抽样单位',unit),field('比例 %',rate),field('指定应抽数（可选）',count));
  const isSample=el('label','q-choice',sample,'按比例抽查');
  const empty=el('label','q-choice',zero,'已核实，本月无应查对象');
  const routing=()=>{
    const pins=Object.create(null);
    if(!pin.hidden)for(const s of fixed.value.split(/\n/).filter(x=>x.trim())){
      const [department,username,...extra]=s.split('=').map(x=>x.trim());
      const person=reviewers.find(u=>u.username===username);
      if(extra.length||!department||!person||pins[department])throw Error('请核对固定科室和账号，每个科室填写一次');
      pins[department]=person.id;
    }
    return {method:method.value,inspectors:reviewers.filter((_,i)=>checks[i].checked).map(u=>u.id),fixed:pins};
  };
  const savePreset=btn('保存常用分工',async()=>{
    const name=prompt('常用分工名称');if(!name)return;
    const data=routing();await api('preset',{...data,name});
    listing.presets.push({name,data});preset.add(new Option(name,listing.presets.length));say('已保存，可在下次派发时沿用');
  });
  const crew=section(heading('质控员分工',savePreset),line(field('分配方式',method),field('沿用分工',preset)),info,members,pin);
  const kindHelp=note('');
  const config=section(heading('检查安排'),
    block('q-cols',field('任务类型',mode),field('所属月份',period),field('截止日',due)),
    block('q-cols',field('检查表',kind),field('任务名称',title)),
    field('检查依据 · VTE 和临床路径须填写院内依据',basis),kindHelp,isSample,sampling);
  const files=section(heading('应查清单',line(
    btn('下载模板',async()=>download((await api('template')).file,'质控名单模板'),'link'),
    btn('导入名单',()=>chooseXlsx(async(file)=>{
      const rows=await api('roster',{file});
      if(roster.value.trim()&&!confirm('用导入清单替换当前输入？'))return;
      roster.value=rows.map(r=>[r.ref,r.dept,r.event,r.stage||''].join('\t')).join('\n');zero.checked=false;changed();
      say('已读取 '+rows.length+' 条，预览后再派发');
    })))),
    field('名单来源',source),defaultStage,field('每行填写住院代号、科室、事件编号、病历阶段（可选）',roster),
    note('可从 Excel 粘贴。专项可混合运行、归档，第四列优先。'),
    note('只填写内部代号，不填患者姓名。一次住院多项记录请分行，使用不同事件编号。'),empty);
  function configure(){
    const monthly=mode.value==='monthly',direct=mode.value==='direct';
    const proportion=monthly?!allKinds.includes(kind.value):!direct&&sample.checked;
    isSample.hidden=mode.value!=='special';empty.hidden=!monthly;
    if(!monthly)zero.checked=false;
    sampling.hidden=!proportion||zero.checked;
    crew.hidden=direct||zero.checked;
    defaultStage.hidden=zero.checked||['running','archive'].includes(kind.value);
    roster.disabled=zero.checked;
    kindHelp.textContent=direct?'医务科自行检查，记录后直接进入待检查。':monthly?
      (proportion?'月度比例抽查，按本期应查清单选样。':'月度全查，逐条核实所有相关明细。'):'追加任务单独汇总，可选择检查表并指定本次要求。';
    info.textContent={
      fixed:'按固定科室分配。其余对象由列表中首名选中的质控员负责。',
      balance:'按本批抽样单位平均分配，人数间工作量尽量接近。',
      rotate:'按人员列表逐月轮换起始人，依名单顺序依次分配。',
      mixed:'先落实固定科室，再优先分给本批工作量较少的人。同量时按月轮换。'
    }[method.value];pin.hidden=!['mixed','fixed'].includes(method.value);
  }
  let generation=0;
  function changed(){
    dirty=true;generation++;configure();
    preview.replaceChildren(heading('分派预览'),note('请重新预览以核对最新安排。'));
  }
  preset.onchange=()=>{
    if(!preset.value)return;
    const data=listing.presets[Number(preset.value)-1].data;
    method.value=data.method;
    checks.forEach((c,i)=>c.checked=data.inspectors.includes(reviewers[i].id));
    fixed.value=Object.entries(data.fixed).map(([d,id])=>d+'='+(reviewers.find(r=>r.id===id)?.username||'已停用')).join('\n');
    if(data.inspectors.some(id=>!reviewers.some(u=>u.id===id)))say('分工中有不可用的账号，请重新核对',true);
    changed();
  };
  const edit=block('q-stack',config,files,crew);
  edit.addEventListener('input',changed);edit.addEventListener('change',changed);
  const launch=btn('预览分派',async()=>{
    const token=generation;
    const rows=zero.checked?[]:roster.value.split(/\r?\n/).filter(x=>x.trim()).map((s,i)=>{
      const parts=s.split(s.includes('\t')?/\t/:/[,，]/).map(v=>v.trim());
      if(parts.length>4||!parts[0]||!parts[1])throw Error('第 '+(i+1)+' 行格式有误');
      return {ref:parts[0],dept:parts[1],event:parts[2]||'',stage:parts[3]||(defaultStage.hidden?'':stage.value)};
    });
    const data={month:period.value,due:due.value,source:source.value,basis:basis.value,mode:mode.value,kind:kind.value,
      title:title.value,unit:unit.value,rate:rate.value,count:count.value,sample:sample.checked,zero:zero.checked,rows,
      ...(crew.hidden?{}:routing())};
    const plan=await api('preview',data);
    if(generation!==token)return;
    const publish=btn(plan.mode==='direct'?'开始抽检':plan.selected?'确认派发':'确认零申报',async()=>{
      if(generation!==token)throw Error('请重新预览');
      const r=await api('publish',{...data,seed:plan.settings.seed,fingerprint:plan.fingerprint});
      month=plan.month;dirty=false;await go('cases',{task:r.task});say('已登记 '+r.selected+' 个检查对象');
    },'primary');
    preview.replaceChildren(heading('分派预览',publish),note(plan.title+' · '+plan.month),
      block('q-total',el('strong','',plan.selected+' / '+plan.population),plan.settings.unit==='case'?'份病历入选':'条明细入选'),
      note(['运行','归档'].map(s=>s+' '+plan.rows.filter(r=>r.inspector&&r.stage===s).length+' 条').join(' · ')),
      ...plan.workers.map(w=>block('q-head',w.name,el('strong','',String(w.count)))),
      el('details','',el('summary','','核对名单与抽样结果'),
        table(['代号','科室','阶段','事件','负责人'],plan.rows.map(r=>[r.ref,r.dept,r.stage,r.event||'—',r.name||'未抽中']))));
    preview.scrollIntoView({block:'nearest'});
  },'primary');
  configure();
  present('派发任务',heading('派发任务',btn('返回工作台',()=>go())),block('q-split',edit,block('q-sticky q-stack',launch,preview)));
}
