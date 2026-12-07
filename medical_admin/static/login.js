'use strict';
const form=document.querySelector('#login-form');
const error=document.querySelector('#login-error');
let configured=true,loginToken='';
const messages={invalid:'密码不正确，请重新输入。',limited:'尝试次数过多，请稍后再试。',refresh:'登录页面已过期，请重新输入密码。',mismatch:'两次输入的密码不一致。',setup:'密码设置未完成，请使用 10 至 256 个字符；已设置密码时请直接登录。',storage:'无法保存登录配置，请检查资料目录权限。'};
async function initialize(){
  try{
    const response=await fetch('/api/auth/status');
    if(!response.ok)throw Error('无法连接本地服务，请刷新重试。');
    const raw=await response.text();let status;
    try{status=JSON.parse(raw);}catch(e){throw Error('预览未返回完整的登录状态，请点击 Reload 后重试。');}
    if(typeof status.configured!=='boolean'||typeof status.authenticated!=='boolean'||typeof status.token!=='string'||!status.token)throw Error('登录状态无效，请点击 Reload 后重试。');
    if(status.authenticated){location.replace('/');return;}
    configured=status.configured;loginToken=status.token;
    form.action=configured?'/auth/login':'/auth/setup';
    document.querySelector('#login-token').value=loginToken;
    error.textContent=messages[new URLSearchParams(location.search).get('login_error')]||'';
    document.querySelector('#login-title').textContent=configured?'欢迎回来':'设置管理员密码';
    document.querySelector('#login-description').textContent=configured?'':'首次使用，请设置至少 10 个字符的密码。请妥善保存密码。';
    document.querySelector('#login-submit').textContent=configured?'进入工作台 →':'设置密码并进入';
    document.querySelector('#confirm-field').hidden=configured;
    document.querySelector('#confirm-password').required=!configured;
    document.querySelector('#password').autocomplete=configured?'current-password':'new-password';
    document.querySelector('#password').minLength=configured?1:10;
    form.hidden=false;if(['invalid','mismatch'].includes(new URLSearchParams(location.search).get('login_error')))passwordError();document.querySelector('#password').focus();
  }catch(e){document.querySelector('#login-title').textContent='暂时无法连接';error.textContent=e.message;form.hidden=false;document.querySelector('#login-submit').disabled=true;}
}
form.addEventListener('submit',event=>{
  error.textContent='';document.querySelector('#password').removeAttribute('aria-invalid');
  const password=document.querySelector('#password').value;
  if(!configured&&password!==document.querySelector('#confirm-password').value){event.preventDefault();error.textContent='两次输入的密码不一致';passwordError();return;}
  const button=document.querySelector('#login-submit');button.disabled=true;
  // Keep credentials out of URLs and avoid reading POST responses via fetch.
  // Native navigation also works when a preview bridge drops fetch response bodies.
  setTimeout(()=>{button.disabled=false;},15000);
});
function passwordError(){
 document.querySelector('#password').setAttribute('aria-invalid','true');
 const wrap=document.querySelector('#password-wrap');wrap.classList.remove('login-shake');requestAnimationFrame(()=>wrap.classList.add('login-shake'));
}
for(const button of document.querySelectorAll('[data-password-toggle]'))button.addEventListener('click',()=>{
 const input=document.getElementById(button.dataset.passwordToggle),visible=input.type==='password';input.type=visible?'text':'password';button.setAttribute('aria-pressed',String(visible));button.setAttribute('aria-label',(visible?'隐藏':'显示')+(input.id==='confirm-password'?'确认密码':'密码'));
});
document.querySelector('#password').addEventListener('input',()=>document.querySelector('#password').removeAttribute('aria-invalid'));
initialize();
