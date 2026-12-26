'use strict';
const root=document.querySelector('#qc'), toast=document.querySelector('#message');
const roles={office:'医务科',inspector:'质控员',department:'科室'};
const kinds={blood:'输血病历',implant:'植入性高值耗材',surgery:'三级及以上手术',archive:'归档病历',running:'运行病历',critical:'住院危急值',vte:'VTE 病历',path:'临床路径病历'};
const allKinds=['blood','implant','surgery'];
const modes={monthly:'月度检查',special:'临时专项',direct:'医务科抽检'};
const states={assigned:'待接收',accepted:'待检查',draft:'草稿',submitted:'待审阅',returned:'退回补充',rectify:'待整改',replied:'待核验',verified:'已销号',closed:'已审结',excluded:'未抽中'};
const localDay=(d=new Date())=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
let session=null, catalog={}, users=[], listing={}, main, month=localDay().slice(0,7), dirty=false, page='home';
let until=0, lastTouch=0, messageTimer, epoch=0;
const access=()=>session.user.role;
const office=()=>access()==='office';
const el=(tag,cls,...content)=>{
  const e=document.createElement(tag);
  if(cls) e.className=cls;
  e.append(...content.flat().filter(c=>c!==undefined&&c!==null&&c!==false));
  return e;
};
const block=(cls,...content)=>el('div',cls,...content);
const line=(...content)=>block('q-line',...content);
const note=s=>el('p','q-muted',s);
const section=(...content)=>el('section','q-panel',...content);
const heading=(title,...rest)=>block('q-head',el('h2','',title),...rest);
const field=(title,input)=>{
  input.setAttribute('aria-label',title);
  return el('label','q-field',el('span','',title),input);
};
function input(type='text',value='',hint=''){
  const n=el(type==='textarea'?'textarea':'input','');
  if(type!=='textarea') n.type=type;
  n.value=value;n.placeholder=hint;return n;
}
function select(items,initial){
  const n=el('select','');
  for(const [v,label] of Object.entries(items)) n.add(new Option(label,v));
  if(initial!=null) n.value=initial;
  return n;
}
function say(message,bad=false){
  toast.textContent=message;toast.hidden=false;toast.className=bad?'q-error':'';
  clearTimeout(messageTimer);messageTimer=setTimeout(()=>{toast.hidden=true;toast.textContent=''},bad?8000:3300);
}
function guard(fn){
  return async function(event){
    const target=this;
    if(target.dataset.busy){event.preventDefault();return}
    target.dataset.busy='yes';
    try{await fn(event)}catch(err){if(err.name!=='AbortError')say(err.message,true)}
    finally{delete target.dataset.busy}
  };
}
function btn(label,click,cls=''){
  const n=el('button',cls,label);n.type='button';n.onclick=guard(click);return n;
}
function form(submit,label,...items){
  const n=el('form','q-stack',...items,el('button','primary',label));
  n.onsubmit=guard(async e=>{e.preventDefault();await submit()});return n;
}
function table(titles,rows){
  if(!rows.length) return block('q-empty','暂无符合条件的记录');
  const t=el('table','q-grid',el('thead','',el('tr','',titles.map(s=>el('th','',s)))),
    el('tbody','',rows.map(row=>el('tr','',row.map(cell=>el('td','',cell))))));
  return block('q-scroll',t);
}
async function api(action,body={}){
  const start=epoch;
  const res=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':session?.csrf||''},
    body:JSON.stringify(body),cache:'no-store',credentials:'same-origin'});
  const reply=await res.json();
  if(epoch!==start) throw new DOMException('会话已切换','AbortError');
  if(!reply.ok){
    if(res.status===401&&session) login('登录已过期，未保存的输入已清除');
    throw Error(reply.error||'操作未完成');
  }
  return reply.data;
}
function setSession(data){
  session=data;until=Date.now()+1000*data.expiresIn;
  document.querySelector('#expiry').hidden=true;
}
function leave(){
  if(dirty&&!confirm('离开会放弃尚未保存的填写内容，确定离开吗？'))return false;
  dirty=false;return true;
}
function present(title,...items){
  main.replaceChildren(...items);document.title=title+' · 病历质控';dirty=false;
  window.scrollTo(0,0);main.focus({preventScroll:true});
}
const brand=()=>block('q-brand',el('i','q-symbol'),el('strong','','病历质控'));
function login(info=''){
  epoch++;session=null;listing={};users=[];catalog={};dirty=false;main=null;
  document.querySelector('#expiry').replaceChildren();document.querySelector('#expiry').hidden=true;
  toast.hidden=true;toast.textContent='';
  const username=input('text','','请输入账号'),password=input('password','','请输入密码');
  username.required=password.required=true;username.autocomplete='username';password.autocomplete='current-password';
  const loginForm=form(async()=>{
    const s=await api('login',{username:username.value,password:password.value});password.value='';
    await start(s);
  },'登录工作台',field('账号',username),field('密码',password));
  const art=el('img','q-hero');art.src='/login-hero.png';art.alt='';
  root.replaceChildren(block('q-login',block('q-login-wrap',art,block('q-login-body',brand(),
    el('h1','','登录工作台'),note(info||'请使用医务科分配的质控账号'),loginForm))));
  document.title='登录 · 病历质控';username.focus();
}
async function refresh(){
  const updated=await api('list',{month});
  if(office()) users=await api('users');
  listing=updated;
}
async function go(key='home',opts={}){
  if(!leave())return;
  await refresh();
  page=key;
  for(const n of root.querySelectorAll('[data-nav]')) n.classList.toggle('active',n.dataset.nav===key);
  if(key==='home') renderHome();
  else if(key==='cases') renderCases(opts);
  else if(key==='dispatch') renderDispatch(opts);
  else if(key==='accounts') renderAccounts();
  else if(key==='password') renderPassword();
}
async function start(data){
  setSession(data);lastTouch=Date.now();
  if(access()!=='department') catalog=await api('catalog');
  main=el('main','q-main');main.tabIndex=-1;
  const nav=el('nav','q-nav');
  const tabs=office()?{home:'工作台',cases:'检查台账',dispatch:'派发任务',accounts:'人员与权限'}:
    {home:'工作台',cases:access()==='department'?'整改台账':'我的检查'};
  for(const [k,title] of Object.entries(tabs)){
    const b=btn(title,()=>go(k));b.dataset.nav=k;nav.append(b);
  }
  const profile=btn(session.user.name+' · '+roles[access()],()=>go('password'),'q-profile');
  profile.title='修改密码';
  const logout=btn('退出',async()=>{if(leave()){await api('logout');login()}},'quiet');
  root.replaceChildren(el('header','q-top',block('q-topin',brand(),nav,line(profile,logout))),main);
  await go();
}
function renderPassword(){
  const old=input('password'),next=input('password'),again=input('password');
  old.autocomplete='current-password';next.autocomplete=again.autocomplete='new-password';
  const f=form(async()=>{
    if(next.value!==again.value)throw Error('两次输入的密码不一致');
    setSession(await api('password',{old:old.value,new:next.value}));say('已修改，其他会话已退出');await go();
  },'保存新密码',field('当前密码',old),field('新密码 · 至少 12 位',next),field('确认新密码',again));
  present('修改密码',block('q-slim',section(heading('修改密码'),note(session.user.username),f)));
}
function renderAccounts(){
  const username=input(),name=input(),role=select({inspector:'质控员',department:'责任科室',office:'医务科'}),dept=input(),password=input('password');
  password.autocomplete='new-password';
  const edit=section(heading('建立账号'),form(async()=>{
    if(role.value==='office'&&!confirm('医务科账号可查看全部检查结果并管理账号，确认创建？'))return;
    await api('create_user',{username:username.value,name:name.value,role:role.value,dept:dept.value,password:password.value});
    await go('accounts');say('账号已建立');
  },'建立账号',field('账号 · 字母或数字',username),field('显示名称',name),field('角色',role),
  field('科室 · 责任科室必填，与名单一致',dept),field('初始密码 · 至少 12 位',password)));
  function reset(u){
    const pw=input('password');pw.autocomplete='new-password';
    edit.replaceChildren(heading('重置密码',btn('取消',renderAccounts)),note(u.name),
      form(async()=>{await api('reset_password',{id:u.id,password:pw.value});await go('accounts');say('密码已重置，旧会话已退出')},'重置密码',field('新密码 · 至少 12 位',pw)));
    pw.focus();
  }
  present('人员与权限',heading('人员与权限'),block('q-split',section(table(['账号','名称','权限范围','操作'],users.map(u=>[
    u.username,u.name,u.active?(roles[u.role]+(u.dept?' · '+u.dept:'')):'已停用',
    u.id===session.user.id?'当前用户':line(btn('重置',()=>reset(u),'link'),btn(u.active?'停用':'启用',async()=>{
      if(!confirm('确定更改 '+u.name+' 的使用权限？'))return;
      await api('set_active',{id:u.id,active:!u.active});await go('accounts');
    },'link'))
  ]))),edit));
}
const expire=document.querySelector('#expiry');
function renew(){
  if(!session||Date.now()-lastTouch<60000)return;
  lastTouch=Date.now();api('touch').then(setSession).catch(()=>{});
}
for(const event of ['pointerdown','keydown','touchstart','pointermove']) document.addEventListener(event,e=>{if(e.isTrusted)renew()},{passive:true});
setInterval(()=>{
  if(!session)return;
  if(until<=Date.now())login('空闲超时，未保存的输入已清除');
  else if(until-Date.now()<120000&&expire.hidden){
    expire.replaceChildren('即将锁定，请先保存草稿。',btn('继续使用',async()=>setSession(await api('touch'))));expire.hidden=false;
  }
},1000);
async function checkSession(){
  if(!session)return;
  const prev=session.csrf;
  try{const s=await api('session');if(s.csrf===prev)setSession(s);else login('账号已切换，请重新登录')}
  catch(e){if(e.name!=='AbortError')login('请重新登录')}
}
document.addEventListener('visibilitychange',()=>{
  if(document.hidden)root.classList.add('q-private');
  else checkSession().finally(()=>root.classList.remove('q-private'));
});
window.addEventListener('pageshow',e=>{if(e.persisted)checkSession()});
setInterval(()=>{if(session&&!document.hidden)checkSession()},60000);
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=''}});
document.addEventListener('DOMContentLoaded',async()=>{
  try{await start(await api('session'))}catch{login()}
});
