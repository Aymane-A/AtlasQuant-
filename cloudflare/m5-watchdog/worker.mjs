const policy = "e6d1d01e1bb0eb6efaad2532c09c54fca7a235cc35ae2de762dac8adc90027b6";
export function windowAt(date) {
 const h=date.getUTCHours(), m=date.getUTCMinutes();
 return h===1 && m>=5 && m<=45;
}
export function valid(r, day, runtime) {
 const n=Date.parse(day+'T01:00:00Z'), i=Date.parse(r.issued), t=Date.parse(r.maturity);
 return Date.parse(r.nominal)===n && i>=n && i<=n+3600000 && t===n+86400000 && Number.isFinite(r.var) && Number.isFinite(r.es) && r.var<=r.es && r.es<=1 && r.policy_sha256===policy && r.runtime_sha256===runtime;
}
async function api(env,path,opts={}) {
 const r=await fetch(`https://api.github.com/repos/${env.GITHUB_REPO}/${path}`,{...opts,headers:{Authorization:`Bearer ${env.GITHUB_TOKEN}`,Accept:'application/vnd.github+json','User-Agent':'atlasquant-m5-watchdog','X-GitHub-Api-Version':'2022-11-28','Content-Type':'application/json'}});
 if(!r.ok) throw Error(`GitHub ${r.status} ${path.split('?')[0]}`);
 return r.status===204?null:r.json();
}
async function record(env,path) {
 try {const x=await api(env,`contents/${path}?ref=m5-shadow-log`);return JSON.parse(atob(x.content.replace(/\s/g,'')));}
 catch(e){if(String(e).includes('GitHub 404 '))return null;throw e;}
}
async function recordHash(env,path){const x=await api(env,`contents/${path}?ref=m5-shadow-log`);const bytes=Uint8Array.from(atob(x.content.replace(/\s/g,'')),c=>c.charCodeAt(0));return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),x=>x.toString(16).padStart(2,'0')).join('');}
async function provenance(env,r,day){
 if(!/^\d+$/.test(String(r.run_id))||!/^[a-f0-9]{40}$/.test(r.code_sha||'')||!/^[a-f0-9]{64}$/.test(r.input_sha256||''))return false;
 const cut=day.slice(0,4)+(day.slice(5,7)<='06'?'-01-01':'-07-01');
 if(r.selection_cutoff!==cut)return false;
 const s=await record(env,`selections/${cut}.json`);return !!s&&s.selected===r.config&&r.selection_sha256===await recordHash(env,`selections/${cut}.json`);
}
async function remoteSla(env,r,day){
 const run=await api(env,`actions/runs/${r.run_id}`);
 if(run.head_sha!==r.code_sha||run.path!=='.github/workflows/m5-shadow-live.yml'||run.conclusion!=='success')return false;
 const jobs=await api(env,`actions/runs/${r.run_id}/jobs?per_page=100`);
 const step=jobs.jobs.flatMap(j=>j.steps||[]).find(s=>s.name==='Persist append-only records'&&s.conclusion==='success');
 if(!step||!step.completed_at)return false;
 const t=Date.parse(step.completed_at);return t>=Date.parse(r.issued)&&t<=Date.parse(day+'T02:00:00Z');
}
async function alert(env,status){if(!env.ALERT_WEBHOOK)throw Error('ALERT_WEBHOOK missing');const r=await fetch(env.ALERT_WEBHOOK,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({content: "AtlasQuant M5: "+JSON.stringify(status), allowed_mentions:{parse:[]}})});if(!r.ok)throw Error('Alert delivery failed '+r.status);}
async function check(env, dispatch=false) {
 if(env.ENABLED!=='true')return {status:'DISABLED'};
 const now=new Date(), day=now.toISOString().slice(0,10);
 if(!env.START_DATE || day<env.START_DATE) return {status:'BEFORE_START'};
 const r=await record(env,`forecasts/${day}.json`);
 const ok=!!r&&valid(r,day,env.RUNTIME_SHA)&&await provenance(env,r,day);
 const timely=ok&&await remoteSla(env,r,day);
 const yesterday=new Date(now.getTime()-86400000).toISOString().slice(0,10);
 const previous=await record(env,`forecasts/${yesterday}.json`);
 const settled=previous?!!await record(env,`settlements/${yesterday}.json`):null;
 const status={day,forecast:timely?'VALID':ok?'UNCONFIRMED_REMOTE_SLA':r?'INVALID':'MISSING',previous_settlement_present:settled};
 if(dispatch&&windowAt(now)&&!r){
  const runs=await api(env,'actions/workflows/m5-shadow-live.yml/runs?per_page=20');
  if(!runs.workflow_runs.some(x=>['queued','in_progress','waiting','requested','pending'].includes(x.status))){
   await api(env,'actions/workflows/m5-shadow-live.yml/dispatches',{method:'POST',body:JSON.stringify({ref:env.CODE_REF||'main',inputs:{mode:'once'}})});status.dispatch='REQUESTED';
  }else status.dispatch='BUSY';
 }
 if(dispatch&&!windowAt(now)&&now.getUTCHours()>=2){
  const runs=await api(env,'actions/workflows/m5-shadow-live.yml/runs?per_page=20');
  if(!runs.workflow_runs.some(x=>['queued','in_progress','waiting','requested','pending'].includes(x.status)))await api(env,'actions/workflows/m5-shadow-live.yml/dispatches',{method:'POST',body:JSON.stringify({ref:env.CODE_REF||'main',inputs:{mode:'settle'}})});
  if(!timely||settled===false)await alert(env,status);
 }
 return status;
}
export default {async scheduled(event,env,ctx){ctx.waitUntil(check(env,true).then(x=>console.log(JSON.stringify(x))).catch(e=>{console.error(String(e));throw e;}));},async fetch(req,env){if(new URL(req.url).pathname!='/health')return new Response('Not found',{status:404});if(!env.HEALTH_TOKEN||req.headers.get('Authorization')!==`Bearer ${env.HEALTH_TOKEN}`)return new Response('Unauthorized',{status:401});try{return Response.json(await check(env));}catch(e){return Response.json({status:'ERROR'},{status:503});}}};

export {remoteSla,provenance};
