HTML = """<!doctype html><meta charset=utf-8><title>AgenticOps</title>
<style>body{font:14px system-ui;margin:20px;max-width:1000px}table{border-collapse:collapse;margin:8px 0}
td,th{border:1px solid #ccc;padding:3px 8px;text-align:left}.bar{background:#4a90d9;height:10px}
.alert{color:#b00}</style>
<h1>AgenticOps</h1><div id=m>loading...</div><h2>Recent runs</h2><div id=r></div><h2>Drift</h2><div id=d></div>
<script>
const tbl=(h,rows)=>'<table><tr>'+h.map(x=>'<th>'+x+'</th>').join('')+'</tr>'+rows.map(r=>'<tr>'+r.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</table>';
const esc=s=>String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
async function load(){
 const m=await (await fetch('metrics.json')).json(), runs=await (await fetch('runs')).json();
 const maxl=Math.max(1,...Object.values(m.latency).map(x=>x.avg_ms));
 document.getElementById('m').innerHTML=tbl(['metric','value'],[['runs',m.runs],['verdicts',m.verdicts],
  ['cost per verdict (USD)',m.cost_per_verdict.toFixed(4)],['cache hit rate',(m.cache_hit_rate*100).toFixed(1)+'%'],
  ['fallbacks',m.fallbacks_total],['blocked injections',m.blocked_injections_total],
  ['approvals',esc(JSON.stringify(m.approvals))]])
  +tbl(['agent','calls','avg latency ms',''],Object.entries(m.latency).map(([a,v])=>[esc(a),v.count,v.avg_ms.toFixed(0),
  '<div class=bar style="width:'+(200*v.avg_ms/maxl)+'px"></div>']))
  +tbl(['agent/kind','steps'],Object.entries(m.steps).map(([k,n])=>[esc(k),n]));
 document.getElementById('r').innerHTML=tbl(['run','status','verdict','steps','cost','latency ms'],
  runs.slice(-20).reverse().map(r=>['<a href="runs/'+encodeURIComponent(r.run_id)+'/trace">'+esc(r.run_id)+'</a>',esc(r.status),esc(r.verdict||''),r.steps,r.cost.toFixed(4),r.latency_ms]));
 const d=await (await fetch('drift')).json();
 document.getElementById('d').innerHTML=d.error?esc(d.error):'<p>freshness days: '+esc(JSON.stringify(d.freshness_days))+'</p>'+
  (d.alerts.length?d.alerts.map(a=>'<p class=alert>'+esc(a)+'</p>').join(''):'<p>no drift alerts</p>');
}
load();setInterval(load,10000);
</script>"""
