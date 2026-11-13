'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const enginePath=path.join(__dirname,'../medical_admin/static/search.js');
test('shared search engine is available offline',()=>assert.ok(fs.existsSync(enginePath)));
const engine=fs.existsSync(enginePath)?require(enginePath):{search:()=>[],quickContacts:()=>[]};
function fixture(){return {date:'2026-11-13',data:{
 departments:[{id:'d',name:'内科',aliases:'内一',status:'启用'},{id:'c',name:'心内科',aliases:'心脏',parent:'d',status:'启用'},{id:'x',name:'医务科',aliases:'医疗事务',category:'职能',status:'启用'}],
 people:[{id:'p',name:'张三',employee_no:'0001',department:'d',current_department:'c',status:'在职',phone:'021-12345678',short_phone:'6001',notes:'值班'},{id:'p2',name:'张三丰',employee_no:'0010',current_department:'d',status:'在职',notes:'张三的同事'},{id:'r',name:'退休同事',status:'退休',phone:'9999'}],
 contacts:[{id:'a',name:'夜间总值班',contact_name:'李四',department:'x',kind:'公用',phone:'021-76543210',extra:'夜间应急：8000',status:'启用'},{id:'linked',person:'p',name:'旧姓名',phone:'旧号码',status:'启用',extra:'夜班：7000'},{id:'off',person:'p',name:'停用来源',status:'停用',extra:'废弃用途：8888'},{id:'same',name:'共号办公室',kind:'公用',phone:'021-76543210',status:'启用'}],
 beds:[{id:'b',number:'0012',ward:'w',department:'c',room:'03',notes:'靠窗'}],wards:[{id:'w',name:'一病区',aliases:'东区',building:'楼幢A',status:'启用',count_mode:'床位明细'}],buildings:[{id:'z',name:'楼幢A',aliases:'主楼'}]
}};}
test('AND keywords span fields, exact names beat prefix and notes; no internal IDs',()=>{
 const v=fixture();assert.equal(engine.search('张三',v)[0]?.id,'p');
 assert.deepEqual(engine.search('内一 张三',v).filter(r=>r.entity==='people').map(r=>r.id),['p','p2']);
 assert.equal(engine.search('心脏 张三',v)[0]?.id,'p');
 assert.equal(engine.search('张三 不存在',v).length,0);
 assert.equal(engine.search('linked',v).length,0);
 assert.equal(engine.search('医疗事务 夜间',v)[0]?.id,'a');
});
test('phone formatting is equivalent without joining different phone fields',()=>{
 const v=fixture();assert.equal(engine.search('021 12345678',v)[0]?.id,'p');
 assert.equal(engine.search('张三 02112345678',v)[0]?.id,'p');
 assert.equal(engine.search('021123456786001',v).length,0);
 assert.equal(engine.search('0001',v)[0]?.id,'p');
 assert.equal(engine.search('0012',v)[0]?.id,'b');
 assert.equal(engine.search('主楼 0012',v)[0]?.id,'b');
});
test('source filtering precedes person aggregation; inactive source stays labelled',()=>{
 const v=fixture();let rows=engine.search('张三',v);const p=rows.find(r=>r.id==='p');
 assert.equal(rows.filter(r=>r.id==='p').length,1);
 assert.ok(p?.channels.some(c=>c.extra==='夜班：7000'));
 assert.ok(!p?.channels.some(c=>c.extra?.includes('8888')));
 assert.equal(engine.search('废弃用途',v).length,0);
 rows=engine.search('废弃用途',v,{includeInactive:true});
 assert.equal(rows[0]?.id,'p');assert.ok(rows[0]?.channels.some(c=>!c.active&&c.extra.includes('8888')));
 v.data.contacts.find(c=>c.id==='linked').status='停用';
 assert.equal(engine.search('张三',v)[0]?.id,'p');
 assert.equal(engine.search('夜班',v).length,0);
 assert.equal(engine.search('退休同事',v).length,0);
 assert.equal(engine.search('退休同事',v,{includeInactive:true})[0]?.id,'r');
});
test('same numbers in independent contacts are not merged; more than 40 are returned',()=>{
 const v=fixture();assert.equal(engine.search('02176543210',v).length,2);
 v.data.people=Array.from({length:55},(_,i)=>({id:`many${i}`,name:`合成人员${i}`,status:'在职'}));
 assert.equal(engine.search('合成人员',v).length,55);
});
test('dated snapshots use dated person phone and departments',()=>{
 const v=fixture();v.data.people[0].phone='旧号码';v.data.people[0].current_department='d';
 assert.equal(engine.search('02112345678',v).length,0);
 const p=engine.search('旧号码',v)[0];assert.equal(p?.id,'p');assert.ok(!p?.context.includes('心内科'));
});
test('quick contacts default to all active public contacts, exact person outranks department',()=>{
 const v=fixture();assert.equal(engine.quickContacts(v,'').length,2);
 assert.equal(engine.quickContacts(v,'张三')[0]?.person,'p');
 assert.equal(engine.quickContacts(v,'退休同事').length,0);
 assert.equal(engine.quickContacts(v,'医疗事务 夜间')[0]?.id,'a');
 assert.equal(engine.quickContacts(v,'021 12345678')[0]?.phone,'021-12345678');
 assert.ok(engine.search('值班',v).some(r=>r.reason?.includes('备注')));
});
test('quick ties use department then telephone name, not contact person name',()=>{
 const v=fixture();v.data.contacts=[
  {id:'first',name:'A值班',kind:'公用',department:'d',contact_name:'Z联系人',phone:'100',status:'启用'},
  {id:'second',name:'Z值班',kind:'公用',department:'d',contact_name:'A联系人',phone:'101',status:'启用'}];
 assert.deepEqual(engine.quickContacts(v,'').map(r=>r.id),['first','second']);
});
test('whole name wins against separate name/contact matches at the same weakest rank',()=>{
 const v=fixture();v.data.people.push({id:'whole',name:'张三 李四',status:'在职'});
 v.data.contacts.push({id:'split',name:'张三',contact_name:'李四',kind:'公用',status:'启用',phone:'100'});
 assert.equal(engine.search('张三 李四',v)[0]?.id,'whole');
});
test('separate extra numbers never become a fabricated concatenated phone',()=>{
 for(const extra of ['白班 6001 6002','6001\n6002','6001 6002']){
  const v=fixture();v.data.contacts=[{id:'multi',name:'多号码',kind:'公用',status:'启用',extra}];
  assert.equal(engine.search('60016002',v).length,0,extra);
  assert.equal(engine.search('6001',v)[0]?.id,'multi');
 }
 const v=fixture();v.data.contacts=[{id:'formatted',name:'格式号码',kind:'公用',status:'启用',extra:'夜间：021 12345678'}];
 assert.equal(engine.search('02112345678',v)[0]?.id,'formatted');
});
test('unassigned personnel and mobile beds use their visible department names',()=>{
 const v=fixture();v.data.people[0].department='__unassigned__';v.data.people[0].current_department='__unassigned__';v.data.beds[0].department='__mobile__';
 assert.equal(engine.search('未定科 张三',v)[0]?.id,'p');
 assert.equal(engine.quickContacts(v,'未定科 张三')[0]?.person,'p');
 assert.equal(engine.search('机动床位 0012',v)[0]?.id,'b');
});
test('full pinyin, initials and mixed tokens match names and departments only',()=>{
 const v=fixture();
 assert.equal(engine.search('zhangsan',v)[0]?.id,'p');
 assert.equal(engine.search('ZS',v)[0]?.id,'p');
 assert.equal(engine.search('nk zs',v)[0]?.id,'p');
 assert.equal(engine.quickContacts(v,'neike zhangsan')[0]?.person,'p');
 assert.ok(engine.search('zs',v)[0]?.reason.includes('首字母'));
 assert.equal(engine.search('yeban',v).length,0); // Uses/notes do not transliterate.
 assert.equal(engine.search('z',v).length,0); // No single-initial broad matches.
 v.data.people.push({id:'latin',name:'zhangsan',status:'在职'});
 assert.equal(engine.search('zhangsan',v)[0]?.id,'latin');
});
test('surname pronunciation differs from department words and umlaut accepts v',()=>{
 const v=fixture();v.data.people.push({id:'shan',name:'单明',status:'在职'},{id:'lv',name:'吕明',status:'在职'});
 v.data.departments.push({id:'icu',name:'重症医学科',status:'启用'});
 assert.equal(engine.search('shanming',v)[0]?.id,'shan');
 assert.equal(engine.search('lvm',v)[0]?.id,'lv');
 assert.equal(engine.search('zhongzheng',v)[0]?.id,'icu');
});
test('explicit sessions reuse their snapshot; fresh APIs and new sessions see updates',()=>{
 assert.equal(typeof engine.createSession,'function');
 const v=fixture(),session=engine.createSession(v);
 assert.equal(session.search('zs')[0]?.id,'p');
 assert.equal(session.search('废弃用途').length,0);
 assert.equal(session.search('废弃用途',{includeInactive:true})[0]?.id,'p');
 v.data.people[0].phone='更新号码';
 assert.equal(session.search('02112345678')[0]?.id,'p');
 assert.equal(engine.createSession(v).search('02112345678').length,0);
 assert.equal(engine.search('更新号码',v)[0]?.id,'p');
 assert.equal(session.quickContacts('zs')[0]?.phone,'021-12345678');
});
test('offline pinyin distribution matches pinned upstream bytes and includes license',()=>{
 const {createHash}=require('node:crypto');
 const root=path.dirname(enginePath);
 assert.equal(createHash('sha256').update(fs.readFileSync(path.join(root,'pinyin-pro.js'))).digest('hex'),'a488173470768ace074c3c4fffbb880e83523b3aa9598a8147c930e7f2d5c7dc');
 assert.match(fs.readFileSync(path.join(root,'pinyin-pro.LICENSE.txt'),'utf8'),/MIT License/);
});
