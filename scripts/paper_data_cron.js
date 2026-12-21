const cmd = "cd /home/hanzhong/.openclaw/workspace && MD_PACE=2 timeout 240 python3 markets_data.py; python3 positions_news.py && python3 neutral_strategies.py && python3 desk_ls_paper.py && python3 funding_carry.py";
const r = await exec({command:cmd});
return {ok: true, text: (r.aggregated && r.aggregated[0] && r.aggregated[0].text) || "ok"};
