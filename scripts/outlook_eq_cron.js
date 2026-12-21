const cmd = "cd /home/hanzhong/.openclaw/workspace && bash scripts/outlook_eq_worker.sh";
const r = await exec({command:cmd});
const txt = (r.aggregated && r.aggregated[0] && r.aggregated[0].text) || "";
return r.exitCode === 0 ? {ok:true} : {ok:false, text: txt.slice(-300)};
