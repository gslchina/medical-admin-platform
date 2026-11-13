/* Reproducible synthetic-only engine benchmark. Timings are evidence, not assertions. */
'use strict';
const engine=require('../medical_admin/static/search.js');
const {performance}=require('node:perf_hooks');
const view={data:{
 departments:Array.from({length:30},(_,i)=>({id:'d'+i,name:'合成科室'+i,aliases:'别名'+i,status:'启用'})),
 people:Array.from({length:1000},(_,i)=>({id:'p'+i,name:'合成人员'+i,employee_no:String(i).padStart(5,'0'),status:'在职',department:'d'+i%30,current_department:'d'+i%30,phone:'138'+String(i).padStart(8,'0'),notes:'合成测试备注'})),
 beds:Array.from({length:3000},(_,i)=>({id:'b'+i,number:String(i).padStart(5,'0'),ward:'w',department:'d'+i%30})),
 contacts:Array.from({length:300},(_,i)=>({id:'c'+i,name:'合成公用电话'+i,kind:'公用',department:'d'+i%30,phone:'6'+String(i).padStart(3,'0'),status:'启用'})),
 wards:[{id:'w',name:'合成病区',building:'测试楼',status:'启用'}]
}};
const start=performance.now(),session=engine.createSession(view);
console.log(JSON.stringify({snapshotBuildMs:+(performance.now()-start).toFixed(1)}));
for(const query of ['合成人员','科室1 001','hcry']){
 const times=[];for(let i=0;i<12;i++){const t=performance.now();session.search(query);times.push(performance.now()-t);}
 const first=times[0];times.sort((a,b)=>a-b);
 console.log(JSON.stringify({query,firstMs:+first.toFixed(1),medianMs:+times[6].toFixed(1),p90Ms:+times[10].toFixed(1)}));
}
