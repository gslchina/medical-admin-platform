/* Shared, offline search over an already dated API snapshot. No DOM or network access. */
(function(root,factory){
 'use strict';
 const api=factory(typeof module==='object'&&module.exports?require('./pinyin-pro.js'):root.pinyinPro);
 if(typeof module==='object'&&module.exports)module.exports=api;
 else root.MedicalSearch=api;
})(typeof globalThis==='object'?globalThis:this,function(pinyinLibrary){
 'use strict';
 const text=value=>String(value??'').trim();
 const lower=value=>text(value).toLowerCase();
 const employed=p=>['在职','退休返聘'].includes(p?.status);
 const phoneLike=value=>/^\+?[\d\s()（）\-－]+$/.test(value)&&/\d/.test(value);
 const phoneKey=value=>lower(value).replace(/[\s()（）\-－]/g,'');
 function extraNumbers(value){
  return (text(value).match(/\+?\d[\d()（）\-－]*(?:[ \t]+\d[\d()（）\-－]*)*/g)||[]).flatMap(candidate=>{
   const groups=candidate.split(/[ \t]+/),digits=groups.map(phoneKey);
   const formatted=groups.length===1||
    (groups.length===2&&/^(?:0\d{1,3}|\+\d{1,3})$/.test(digits[0])&&digits[1].length>=6)||
    (groups.length===3&&/^1[3-9]\d$/.test(digits[0])&&digits.slice(1).every(n=>n.length===4));
   return formatted?[candidate]:groups;
  });
 }
 function tokens(query){
  const q=lower(query);return !q?[]:phoneLike(q)?[q]:[...new Set(q.split(/\s+/))];
 }
 function build(view,includeInactive){
  const data=view.data||{},records=[],people=new Map(),byId=k=>new Map((data[k]||[]).map(r=>[r.id,r]));
  const departments=byId('departments'),wards=byId('wards');
  function chain(id){const rows=[],seen=new Set();while(id&&!seen.has(id)){seen.add(id);const d=departments.get(id);if(!d)break;rows.unshift(d);id=d.parent;}return rows;}
  const specialNames={__unassigned__:'未定科',__mobile__:'机动床位'};
  const path=id=>specialNames[id]||chain(id).map(d=>d.name).join(' / ');
  const field=(r,label,value,rank=3,phone=false)=>{if(text(value))r.fields.push({label,value:text(value),rank,phone,normalized:lower(value),number:phone?phoneKey(value):''});};
  function departmentFields(r,id){if(specialNames[id])field(r,'科室',specialNames[id]);for(const d of chain(id)){field(r,'科室',d.name);field(r,'科室别名',d.aliases,2);}}
  function base(entity,row,active,context){return {entity,id:row.id,label:row.name||row.number||'',active,status:row.status||'',context,fields:[],channels:[],kind:row.kind||'',group:row.group||'',department:row.department||''};}
  function channel(r,c,active){
   if(![c.phone,c.short_phone,c.extra].some(v=>text(v)))return;
   const item={phone:text(c.phone),short_phone:text(c.short_phone),extra:text(c.extra),active};
   if(!r.channels.some(old=>['phone','short_phone','extra','active'].every(k=>old[k]===item[k])))r.channels.push(item);
   field(r,'号码',c.phone,0,true);field(r,'短号',c.short_phone,0,true);
   field(r,'用途及其他号码',c.extra);
   // Only recognized phone formatting joins digit groups; separate short numbers stay separate.
   for(const n of extraNumbers(c.extra))field(r,'其他号码',n,0,true);
  }
  for(const p of data.people||[]){
   if(!includeInactive&&!employed(p))continue;
   const current=p.current_department||p.department;
   const r=base('people',p,employed(p),[p.employee_no,path(current),p.status].filter(Boolean).join(' · '));
   r.person=p.id;r.department=current;r.kind='个人';r.status=p.status;r.sortPlace=path(current);
   field(r,'姓名',p.name,0);field(r,'工号',p.employee_no,0);
   departmentFields(r,current);if(p.department!==current)departmentFields(r,p.department);
   field(r,'职称',p.title);field(r,'职称级别',p.grade);field(r,'职务',p.position);field(r,'备注',p.notes,4);
   channel(r,p,employed(p));people.set(p.id,r);records.push(r);
  }
  const allPeople=byId('people');
  for(const c of data.contacts||[]){
   const p=allPeople.get(c.person),active=c.status==='启用'&&(!p||employed(p));
   if(!includeInactive&&!active)continue;
   let r=p?people.get(p.id):null;
   if(p&&!r)continue;
   const dept=p?(p.current_department||p.department):c.department;
   if(!r){r=base('contacts',c,active,[path(dept)||c.group,c.contact_name?'联系人：'+c.contact_name:'',c.status].filter(Boolean).join(' · '));r.sortPlace=path(dept)||c.group||'';r.contact_name=c.contact_name||'';records.push(r);}
   const resolved=p?{...c,name:p.name,phone:p.phone,short_phone:p.short_phone}:c;
   field(r,p||c.kind==='个人'?'姓名':'电话名称',resolved.name,0);field(r,'联系人',c.contact_name,2);
   departmentFields(r,dept);field(r,'分组',c.group);field(r,'备注',c.notes,4);
   channel(r,resolved,active);
   if(c.contact_name)r.contact_name=[...new Set([r.contact_name,c.contact_name].filter(Boolean))].join('、');
  }
  for(const d of data.departments||[]){
   const active=d.status==='启用';if(!includeInactive&&!active)continue;
   const r=base('departments',d,active,[d.category,d.locations,d.status].filter(Boolean).join(' · '));
   field(r,'科室名称',d.name,0);field(r,'科室别名',d.aliases,2);field(r,'类别',d.category);field(r,'位置',d.locations);field(r,'备注',d.notes,4);departmentFields(r,d.parent);records.push(r);
  }
  for(const b of data.beds||[]){
   const w=wards.get(b.ward),building=(data.buildings||[]).find(x=>x.name===w?.building);
   const r=base('beds',b,true,[path(b.department),w?.building,w?.name,w?.status,w?.count_mode,b.room?'房间 '+b.room:''].filter(Boolean).join(' · '));
   field(r,'床号',b.number,0);field(r,'房间',b.room);field(r,'病区',w?.name);field(r,'病区别名',w?.aliases,2);field(r,'楼幢',w?.building);field(r,'楼幢别名',building?.aliases,2);field(r,'备注',b.notes,4);departmentFields(r,b.department);records.push(r);
  }
  return records;
 }
 const pinyinFields=new Set(['姓名','电话名称','联系人','科室','科室名称','科室别名','分组']);
 const latinKey=value=>lower(value).replace(/ü/g,'v');
 function readings(f,cache){
  if(!pinyinFields.has(f.label)||!/[\u3400-\u9fff]/.test(f.value)||!pinyinLibrary)return [];
  const surname=['姓名','联系人'].includes(f.label)?'head':'off',key=surname+':'+f.value;
  if(!cache.has(key))cache.set(key,f.value.split(/[^\p{L}\p{N}]+/u).filter(s=>/[\u3400-\u9fff]/.test(s)).map(segment=>{
   const parts=pinyinLibrary.pinyin(segment,{type:'all',toneType:'none',surname,nonZh:'consecutive'});
   return {full:latinKey(parts.map(p=>p.result).join('')),initials:latinKey(parts.map(p=>p.isZh?p.first:p.origin).join(''))};
  }));
  return cache.get(key);
 }
 function match(r,parts,query,cache){
  const hits=[];
  for(const token of parts){
   let best=null;
   for(const f of r.fields){
    const numeric=f.phone&&phoneLike(token),value=numeric?f.number:f.normalized,needle=numeric?phoneKey(token):token;
    if(value.includes(needle)){
     const score=f.rank===0?(value===needle?0:value.startsWith(needle)?1:2):f.rank;
     if(!best||score<best.score)best={score,field:f,token,kind:''};
    }
    if(/^[a-zü]{2,}$/i.test(token)&&(!best||best.score>=5))for(const reading of readings(f,cache)){
     for(const [kind,key,base] of [['拼音',reading.full,5],['首字母',reading.initials,8]]){
      const q=latinKey(token);if(!key.includes(q))continue;
      const score=base+(key===q?0:key.startsWith(q)?1:2);
      if(!best||score<best.score)best={score,field:f,token,kind};
     }
    }
   }
   if(!best)return null;hits.push(best);
  }
  const whole=r.fields.some(f=>f.rank===0&&(f.phone&&phoneLike(query)?phoneKey(f.value)===phoneKey(query):lower(f.value)===lower(query)));
  const scores=hits.map(h=>h.score);
  return {...r,score:[Math.max(...scores),whole?0:1,scores.reduce((a,b)=>a+b,0)],reason:hits.map(h=>{
   const value=h.field.value,index=lower(value).indexOf(h.token),start=Math.max(0,index-12),snippet=value.slice(start,start+70);
   return `匹配${h.field.label}${h.kind}：${start?'…':''}${snippet}${start+70<value.length?'…':''}`;
  }).filter((v,i,all)=>all.indexOf(v)===i).join('；')};
 }
 function compare(a,b,quick=false){
  for(let i=0;i<3;i++){const difference=(a.score?.[i]||0)-(b.score?.[i]||0);if(difference)return difference;}
  return Number(b.active)-Number(a.active)||(quick?Number(b.kind==='公用')-Number(a.kind==='公用'):0)||
   (quick?(a.sortPlace||'').localeCompare(b.sortPlace||'','zh-CN'):0)||a.label.localeCompare(b.label,'zh-CN')||
   (a.fields.find(f=>['工号','床号'].includes(f.label))?.value||'').localeCompare(b.fields.find(f=>['工号','床号'].includes(f.label))?.value||'','zh-CN')||a.id.localeCompare(b.id);
 }
 function searchRows(query,records,mode,cache){
  const parts=tokens(query);if(!parts.length)return [];
  const rows=records.filter(r=>mode!=='quick'||(['people','contacts'].includes(r.entity)&&r.active&&r.channels.length));
  return rows.map(r=>match(r,parts,query,cache)).filter(Boolean).sort((a,b)=>compare(a,b,mode==='quick'));
 }
 function quickRows(records,query,cache){
  const rows=text(query)?searchRows(query,records,'quick',cache):records.filter(r=>r.entity==='contacts'&&r.kind==='公用'&&r.channels.length).sort((a,b)=>compare(a,b,true));
  return rows.map(r=>({...r,name:r.label,person:r.person||'',phone:r.channels[0]?.phone||'',short_phone:r.channels[0]?.short_phone||'',extra:[...new Set(r.channels.map(c=>c.extra).filter(Boolean))].join('；'),status:'启用'}));
 }
 function createSession(view){
  const active=build(view,false),all=build(view,true),cache=new Map();
  return {search:(query,{includeInactive=false,mode='global'}={})=>searchRows(query,includeInactive?all:active,mode,cache),quickContacts:(query='')=>quickRows(active,query,cache)};
 }
 function search(query,view,{includeInactive=false,mode='global'}={}){return searchRows(query,build(view,includeInactive),mode,new Map());}
 function quickContacts(view,query=''){return quickRows(build(view,false),query,new Map());}
 return {search,quickContacts,extraNumbers,createSession};
});
