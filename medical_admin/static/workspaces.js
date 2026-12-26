// Sidebar labels are the source of page titles. Legacy bookmarks keep their own view state.
const subtitles={
 dashboard:'把科室、人员与床位信息连接在一起。',
 departments:'查看临床、医技科室的人员、轮转、床位与联系方式。',
 beds:'按床号管理开放床位，让分配调整有据可查。',
 rotations:'从分段安排到正式定科，清晰掌握每个人的去向。',
 contacts:'全院联系方式，一处维护，随时查找。',
 data:'导入导出资料，管理备份与恢复。',
 consultations:'院内多学科会诊、外请来院与本院外出',
 technology:'全院技术目录、分科开展和逐项授权',
 quality:'医务科 · 检查安排、审阅与整改复核',
};
const todaySections=new Set(['office','training','consultations','technology','quality']);
const personnel=new Set(['people','activities','flow','training']);
const dataViews=new Set([...personnel,'departments','buildings','backups','history','settings']);

export function createWorkspaces(links){
 let entries={};
 const titles=new Map([...links].map(link=>[link.dataset.section,link.textContent.trim()]));
 let generation=0,visit=null;

 function resolve(hash){
  const route=hash.slice(1).split('/');
  const [key,part]=route;
  const root=key==='people'?'data':key;
  const page=root==='rotations'||(root!=='training'&&titles.has(root))?root:'dashboard';
  let dataTab='exchange';
  if(key==='people')dataTab=personnel.has(part)?part:'people';
  if(key==='data'&&dataViews.has(part))dataTab=part;
  const personnelTab=page==='rotations'?'rotations':
   page==='data'&&personnel.has(dataTab)?dataTab:'';
  const section=personnelTab?(personnelTab==='training'?'training':'people'):
   page==='data'&&dataTab==='departments'?'departments':
   page==='data'&&dataTab==='buildings'?'beds':page;
  const rotationCurrent=page==='rotations'&&part==='current';
  const title=rotationCurrent?'当前轮转人员':titles.get(section);
  const currentOnly=todaySections.has(section)||(section==='data'&&dataTab!=='exchange');
  return {route,page,dataTab,personnelTab,section,rotationCurrent,title,currentOnly,subtitle:subtitles[page]};
 }

 function release(){
  ++generation;
  visit=null;
 }

 function register(routes){entries=routes;}
 async function load(key){
  const target=entries[key];
  if(!Object.hasOwn(entries,key)||!/^\/[a-z0-9-]+\.js$/.test(target))throw Error('页面入口未登记');
  return import(target);
 }

 async function mount(key,loading,onError){
  release();
  const turn=generation;
  try{
   const module=await load(key);
   if(turn!==generation||!loading.isConnected)return;
   if(module.create){
    visit=module.create(loading);
    await visit.start();
   }else await module.render(loading);
  }catch(error){
   if(turn!==generation)return;
   visit=null;
   onError(error);
  }
 }

 const state=()=>visit?.state()??{busy:false,dirty:false};
 return {resolve,register,load,mount,release,state,has:key=>Object.hasOwn(entries,key),
  canLeave:notify=>confirmLeave(state(),notify)};
}

export function confirmLeave({busy,dirty},notify){
 if(busy){notify('正在处理，请稍候');return false;}
 return !dirty||confirm('离开将放弃尚未保存的内容，确认离开吗？');
}

// In-session office drafts survive ordinary navigation, but cannot survive termination.
export function confirmExit(action,{busy,dirty},notify){
 if(busy){notify('正在处理，请稍候再退出');return false;}
 if(action==='logout')return !dirty||confirm('有未保存的内容，确定放弃并退出登录？');
 const warning=dirty?'有未保存的内容，退出将放弃这些内容。\n':'';
 return confirm(warning+'确定退出本地服务？下次双击程序即可重新打开。');
}
