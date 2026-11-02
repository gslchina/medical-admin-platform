'use strict';
const form=document.querySelector('#login-form');
const error=document.querySelector('#login-error');
let configured=true,loginToken='';
async function initialize(){
  try{
    const response=await fetch('/api/auth/status');
    if(!response.ok)throw Error('无法连接本地服务，请刷新重试。');
    const status=await response.json();
    if(status.authenticated){location.replace('/');return;}
    configured=status.configured;loginToken=status.token;
    document.querySelector('#login-title').textContent=configured?'欢迎回来':'设置管理员密码';
    document.querySelector('#login-description').textContent=configured?'请输入密码，继续维护医院资料。':'首次使用，请设置至少 10 个字符的密码。请妥善保存密码。';
    document.querySelector('#login-submit').textContent=configured?'登录工作台':'设置密码并进入';
    document.querySelector('#confirm-field').hidden=configured;
    document.querySelector('#confirm-password').required=!configured;
    document.querySelector('#password').autocomplete=configured?'current-password':'new-password';
    document.querySelector('#password').minLength=configured?1:10;
    form.hidden=false;document.querySelector('#password').focus();
  }catch(e){document.querySelector('#login-title').textContent='暂时无法连接';error.textContent=e.message;form.hidden=false;}
}
form.addEventListener('submit',async event=>{
  event.preventDefault();error.textContent='';
  const password=document.querySelector('#password').value;
  if(!configured&&password!==document.querySelector('#confirm-password').value){error.textContent='两次输入的密码不一致';return;}
  const button=document.querySelector('#login-submit');button.disabled=true;
  try{
    const response=await fetch(configured?'/api/auth/login':'/api/auth/setup',{method:'POST',headers:{'Content-Type':'application/json','X-App-Token':loginToken},body:JSON.stringify({password})});
    const result=await response.json();
    if(!response.ok)throw Error(result.error||'登录失败，请重试');
    form.reset();location.replace('/');
  }catch(e){error.textContent=e.message;}finally{button.disabled=false;}
});
initialize();
