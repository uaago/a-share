"use strict";
const NS = "http://www.w3.org/2000/svg";
function h(tag, attrs, ...kids){
  const el = document.createElement(tag);
  for (const [k,v] of Object.entries(attrs||{})){
    if (v==null || v===false) continue;
    if (k==="class") el.className=v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v===true?"":v);
  }
  for (const k of kids.flat(Infinity)){ if (k==null||k===false) continue; el.append(k.nodeType?k:document.createTextNode(String(k))); }
  return el;
}
function s(tag, attrs, ...kids){
  const el = document.createElementNS(NS, tag);
  for (const [k,v] of Object.entries(attrs||{})) if (v!=null) el.setAttribute(k, v);
  for (const k of kids.flat(Infinity)){ if (k==null) continue; el.append(k.nodeType?k:document.createTextNode(String(k))); }
  return el;
}
const safeUrl = u => /^https?:\/\//i.test(u||"") ? u : "";
const link = (text, url, cls) => safeUrl(url) ? h("a",{href:url,target:"_blank",rel:"noopener noreferrer",class:cls},text) : h("span",{class:cls},text);
const isNum = v => typeof v==="number" && isFinite(v);
const fx = (v,d=1) => isNum(v) ? v.toFixed(d) : "—";
const sg = (v,d=1,suf="") => isNum(v) ? (v>0?"+":"")+v.toFixed(d)+suf : "—";
const dir = v => !isNum(v)||v===0 ? "" : v>0 ? "up":"down";
const arrow = v => !isNum(v)||v===0 ? "" : v>0 ? "▲ ":"▼ ";
const tz = {timeZone:"Asia/Shanghai"};
const fmtTime = iso => { const d=new Date(iso); return isNaN(d)?"":new Intl.DateTimeFormat("zh-CN",{...tz,month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit",hour12:false}).format(d); };
const fmtDay = iso => { const d=new Date(iso); return isNaN(d)?"":new Intl.DateTimeFormat("zh-CN",{...tz,year:"numeric",month:"long",day:"numeric",weekday:"short"}).format(d); };

const glossary = [
  ["再平衡 · 低配 / 超配","把持仓占比和自己设定的目标比。目标 20%，实际 17%，就是低配 3 个百分点。可以先用新钱补缺口。"],
  ["回落 · 距高点","从这段时间的最高水平到现在跌了多少。即使跌了很多，企业盈利也可能同时减少，估值不一定便宜。"],
  ["相关系数 · 同涨同跌","越接近 1，过去涨跌越同步。接近 0 表示线性关系弱，不能保证以后不会一起跌。"],
  ["市盈率 · PE / 估值", "买下每 1 元年盈利要花多少钱。19 倍就是要付约 19 元。盈利会变，不能理解为 19 年一定能回本。"],
  ["市净率 · PB","市价除以每股净资产。0.9 倍代表每 1 元账面净资产对应 0.9 元价格。若过去通常只需 0.6 元，现在仍可能偏贵。"],
  ["相对估值 · 风格轮动","用两个指数的市盈率做比值，再与这对指数过去的比值比较。相对分位越高，说明今天相对另一种风格付出的价格越高。"],
  ["股息率 · 分红", "用一年现金分红除以当前价格。3% 表示按过去的分红，每 100 元市值对应约 3 元现金。下次可能不同。"],
  ["股债利差 · ERP", "风格栏用各指数的盈利收益率减中国十年期国债收益率，宏观栏用沪深300。市盈率 10 倍、国债 2% 时，利差为 8 个百分点。它不能保证未来多赚 8%。"],
  ["历史位置 · 分位 / 3Y Z / SD", "第 10 分位表示约 10% 的历史读数不高于它。3Y Z 用近三年的标准差（SD）量距离：0 是平均值，+1 是高出一个标准差。"],
  ["行业拥挤 · 筹码出清 / TMT", "很多成交挤在少数行业里，称为拥挤。占比下降说明交易分散一些，不能据此判断谁在买卖。这里的泛科技（TMT）是电子、计算机、通信、传媒。"],
  ["均线 · MA20 / MA60 / MA250 / 乖离", "均线是最近 20、60 或 250 个交易日收盘价的平均。偏离（乖离）−12% 表示当前比均价低 12%，不是这段时间跌了 12%。"],
  ["宽基 · ETF / 净申购 / 净赎回", "宽基指数覆盖多个行业。ETF 是可以在交易所买卖的基金。这里按份额变化估算申购减赎回的金额，正数是净申购，不等于二级市场成交额。"],
  ["融资余额 · 两融 / 杠杆", "融资是借钱买证券，融券是借证券卖出。本表的 20 日变化看的是市场上尚未归还的融资金额，不是你的账户负债。"],
  ["成交额 · 量比 / 情绪", "成交额是市场买卖了多少钱。5 日与 60 日的量比低于 1 表示近期成交偏少。情绪分还参考融资和小盘相对表现，不是问卷调查。"],
  ["趋势 · 双宽基 / 破位", "这里用沪深300和中证全指观察大盘。说两个指数都低于20日线，是指本期都在各自20日均价之下，不代表今天刚跌破。"],
  ["流动性 · 资金松紧 / DXY / SHIBOR / HIBOR", "资金好不好借、成本高不高。DXY 是美元指数，SHIBOR、HIBOR 分别反映上海、香港银行之间的拆借利率。"],
  ["制造业采购经理指数 · PMI", "对采购经理的月度调查。高于 50 表示活动比上月扩张，低于 50 表示收缩。49 不代表利润下降了 1%。"],
  ["社零 · CPI / PPI / M1−M2", "社零看消费品零售额；CPI 看居民消费价格；PPI 看工业品出厂价格。M1−M2 指两类货币供应量的同比增速差，不是资金流出金额。"],
  ["预喜率 · 盈利修复", "发出业绩预告的样本中，预增、略增、扭亏或续盈的公司占比。没发预告的企业不在分母中，小样本不能代表整个市场。"],
  ["底仓 · 波段仓 / 卫星仓", "底仓是打算长期持有的部分，波段仓是可随市场变化调整的部分，卫星仓是用于分散风险的其他市场或资产。"],
  ["回撤 · 风险预算 / 百分点", "回撤是资产从高点回落的幅度。风险预算是你事先能承受的损失上限。占比从 18% 到 23% 相差 5 个百分点。"],
  ["β（Beta）与 α（Alpha）· 市场和选股", "β 描述跟随市场波动的程度；α 是扣除所用模型能解释的风险收益后剩余的部分。行业集中带来的涨幅不一定是选股能力。"],
  ["扣非净利润 · 真实主业盈利","剔除政府补贴、卖资产、炒股等非经常性损益后的净利润。比表面归母净利更能反映企业主营业务是否真正赚钱。"],
  ["净现比 · OCF / NP","经营活动现金流净额除以归母净利润。≥ 1.0x 表示账面赚到的利润收回了真现金；若长期低于 0.7x，需高度警惕纸面利润或赊账销售。"],
  ["白条剪刀差 · 应收−营收增速差","应收账款同比增速减去营业总收入同比增速。正值越大说明企业越靠“打白条/拉长账期”撑营收，一旦下游违约容易利润变坏账。"],
  ["DSO / DPO · 应收与应付周转天数","DSO 衡量卖货后平均几天能收回货款；DPO 衡量平均压上游供应商几天货款。两者双双拉长往往说明产业链整体资金链吃紧。"],
  ["自由现金流 · FCF / 股本稀释", "对非金融企业，可用经营活动现金净额减购建长期资产的支出(CapEx)作近似。如果利润上涨但 FCF/净利 很低甚至为负，说明赚的钱全拿去内卷扩产了，股东分不到真钱。"],
  ["南向资金 · AH 溢价", "南向资金指内地投资者通过港股通买卖港股的资金。AH 溢价指数反映同一批公司在内地和香港的相对价格，不能直接当作涨跌空间。"]
];

function enableThemeToggle(){
  const btn=document.getElementById("theme-toggle");
  if(!btn) return;
  const root=document.documentElement;
  try{
    const saved=localStorage.getItem("ashare-theme");
    if(saved==="light"||saved==="dark") root.setAttribute("data-theme",saved);
  }catch(_){}
  btn.addEventListener("click",()=>{
    const cur=root.getAttribute("data-theme");
    const sysDark=window.matchMedia&&window.matchMedia("(prefers-color-scheme: dark)").matches;
    const isDark=cur?cur==="dark":sysDark;
    const next=isDark?"light":"dark";
    root.setAttribute("data-theme",next);
    try{localStorage.setItem("ashare-theme",next);}catch(_){}
  });
}

function enableGlossary(){
  const dialog=document.getElementById("glossary");
  const search=document.getElementById("term");
  const list=document.getElementById("definitions");
  function show(){
    const query=search.value.trim().toLowerCase();
    const terms=glossary.filter(pair=>pair.join(" ").toLowerCase().includes(query));
    list.replaceChildren(...terms.flatMap(([name,definition])=>[h("dt",null,name),h("dd",null,definition)]));
    if(!terms.length) list.append(h("dd",null,"没找到这个词。试试更短的关键词，或清空输入查看全部。"));
  }
  search.addEventListener("input",show);
  document.getElementById("lookup").addEventListener("click",()=>{
    search.value="";
    show();
    dialog.showModal();
    dialog.scrollTop=0;
  });
}

const SECTOR="sw1_top1_5d_share", TECH="sw1_tmt_5d_share", BIAS="hot_mainline_ma250_bias";
const metricNames={
  [SECTOR]:"单行业5日占比",[TECH]:"泛科技5日占比",[BIAS]:"热门指数偏离年均价",
  nt_flow_4w_yi:"4周基金申赎", csi_all_pe:"全指市盈率", hs300_dy:"沪深300股息率", hs300_erp:"股债利差",
  pmi_mfg:"制造业采购经理指数", retail_yoy:"消费品零售增速", earnings_positive_rate:"业绩预喜率",
  corp_dpn_yoy_med:"非金融龙头扣非净利中位", corp_ocf_np_ratio:"整体净现比OCF/NP",
  corp_fcf_np_ratio:"自由现金流/净利FCF/NP", corp_ar_yoy_med:"应收账款同比中位",
  corp_ar_rev_gap:"应收−营收白条剪刀差", corp_dso_days:"应收周转天数DSO", corp_dpo_days:"应付周转天数DPO",
  ashare_turnover_250d_pct:"成交额历史位置",sentiment_index:"交易情绪",us10y_yield:"美债利率",
  brent_oil:"布伦特油价",m1_m2_scissors:"货币增速差"
};
const metricState={live:"已采集",fallback:"替代值",cached:"历史缓存",unavailable:"缺数据"};
const pct=value=>isNum(value)?fx(value,2)+"%":"待核对";
function viewFor(data){
  const metrics=Object.fromEntries(data.metrics.map(item=>[item.id,item]));
  const checks=data.regime.checks;
  const eligible=new Set(checks?.eligible||[]);
  const get=key=>eligible.has(key)&&metrics[key]?.status==="live"&&isNum(metrics[key].value)?metrics[key].value:null;
  const dimensions=Object.fromEntries(Object.values(data.cards).flatMap(card=>card.dimensions.map(item=>[item.code,item])));
  const age=(Date.now()-Date.parse(data.generated_at))/36e5;
  const stale=!isNum(age)||age>36||age < -1;
  const missing=checks?.missing||["新版判断依据"];
  const blocked=stale||data.demo||missing.length>0;
  const alerts=checks?.alerts||[];
  const crowd=checks?.crowded_metrics||[];
  const name=get(SECTOR)!=null?metrics[SECTOR].formatted.replace(/\s*[+-]?\d+(?:\.\d+)?%.*$/,"").trim():"";
  const sector=name||"成交最集中的行业";
  const risk=data.cards.top.total, chance=data.cards.bottom.total;
  return {data,metrics,checks,dimensions,get,eligible,missing,alerts,crowd,sector,risk,chance,blocked,stale};
}

function fundamentalsPanel(view){
  const {data,metrics}=view;
  const f=data.fundamentals||{};
  const m=f.market||{};
  const section=h("section",{id:"fundamentals"},
    h("div",{class:"head"},
      h("h2",null,"上市公司真实业绩与现金流质量（防白条 · 抗博傻）"),
      f.as_of&&h("span",{class:"small muted"},"正式财报期 ",f.as_of," · ",link("东方财富业绩报表 ↗",f.source_url))));
  if(!f.available){
    section.append(h("div",{class:"panel"},h("p",{class:"fine"},"当前快照暂未包含全A正式财报三表穿透数据，运行最新一次本地或云端采集后自动展示扣非净利、净现比、自由现金流与应收“白条”剪刀差。")));
    return section;
  }

  const tone=f.status_tone==="ok"?"ok":f.status_tone==="wait"?"wait":"";
  const banner=h("div",{class:"fund-banner "+tone},
    h("div",{class:"fund-banner-top"},
      h("div",{class:"between",style:"gap:10px;flex-wrap:wrap"},
        h("span",{class:"status "+tone},f.status_label||"财报体检"),
        h("strong",null,"A股缺乏美股式做空纠偏，估值常过度反映多头情绪 —— 必须先验真业绩、再看便宜贵")),
      h("span",{class:"small muted"},f.source_name||"")),
    h("p",null,f.diagnosis||""),
    h("div",{class:"fund-weights"},
      h("span",null,"V3.1 进攻资产评分权重："),
      h("span",{class:"weight-pill primary"},"① 真实业绩与现金流 4.0 分 (40%)"),
      h("span",{class:"weight-pill"},"② 历史估值分位 2.5 分 (25%)"),
      h("span",{class:"weight-pill"},"③ 政策与流动性 2.0 分 (20%)"),
      h("span",{class:"weight-pill"},"④ 情绪拥挤安全 1.5 分 (15%)")));

  // KPI 1: 扣非归母净利与盈利广度
  const dpnGood=isNum(m.dpn_yoy)&&m.dpn_yoy>=5;
  const dpnBad=isNum(m.dpn_yoy)&&m.dpn_yoy<0;
  const profCap=Math.max(12,Math.abs(m.dpn_yoy||0),Math.abs(m.rev_yoy||0));
  const kpiProfit=h("article",{class:"fund-kpi"+(dpnGood?" good-card":dpnBad?" warn-card":"")},
    h("div",{class:"fund-kpi-head"},h("span",null,"真主业 · 扣非净利同比中位"),h("span",{class:"status "+(dpnGood?"ok":dpnBad?"wait":"")},"广度 "+fx(m.dpn_pos_ratio,1)+"%")),
    h("div",{class:"fund-kpi-val "+(dpnGood?"good":dpnBad?"bad":"")},sg(m.dpn_yoy,2,"%")),
    h("div",{class:"fund-dual-bars"},
      h("div",{class:"fund-dual-row"},h("span",null,"扣非"),h("div",{class:"fund-bar"+(dpnBad?" hot":"")},h("i",{style:`width:${Math.max(0,Math.min(100,Math.max(0,m.dpn_yoy||0)/profCap*100))}%`})),h("strong",null,sg(m.dpn_yoy,1,"%"))),
      h("div",{class:"fund-dual-row"},h("span",null,"广度"),h("div",{class:"fund-bar"},h("i",{style:`width:${Math.max(0,Math.min(100,m.dpn_pos_ratio||0))}%`})),h("strong",null,fx(m.dpn_pos_ratio,0)+"%"))),
    h("div",{class:"fund-kpi-foot"},"营收中位 ",h("b",{class:"num"},sg(m.rev_yoy,2,"%"))," · 归母中位 ",h("b",{class:"num"},sg(m.np_yoy,2,"%")),"（剔除非经常性损益防粉饰）"));

  // KPI 2: 净现比 OCF/NP vs 自由现金流 FCF/NP
  const fcfWeak=isNum(m.fcf_np)&&m.fcf_np<0.45;
  const kpiCash=h("article",{class:"fund-kpi"+(fcfWeak?" warn-card":" good-card")},
    h("div",{class:"fund-kpi-head"},h("span",null,"真现金 · 净现比 vs 自由现金流"),h("span",{class:"status "+(fcfWeak?"gold":"ok")},"正FCF "+fx(m.fcf_pos_ratio,0)+"%")),
    h("div",{class:"fund-kpi-dual"},
      h("div",null,h("b",null,isNum(m.ocf_np)?fx(m.ocf_np,2)+"x":"—"),h("small",null,"净现比 OCF/NP")),
      h("div",null,h("b",{style:fcfWeak?"color:var(--hot)":"color:var(--cold)"},isNum(m.fcf_np)?fx(m.fcf_np,2)+"x":"—"),h("small",null,"扣CapEx后 FCF/NP"))),
    h("div",{class:"fund-dual-bars"},
      h("div",{class:"fund-dual-row"},h("span",null,"OCF"),h("div",{class:"fund-bar"},h("i",{style:`width:${Math.max(0,Math.min(100,(m.ocf_np||0)/2*100))}%`})),h("strong",null,fx(m.ocf_np,2)+"x")),
      h("div",{class:"fund-dual-row"},h("span",null,"FCF"),h("div",{class:"fund-bar"+(fcfWeak?" hot":"")},h("i",{style:`width:${Math.max(0,Math.min(100,Math.max(0,m.fcf_np||0)/2*100))}%`})),h("strong",null,fx(m.fcf_np,2)+"x"))),
    h("div",{class:"fund-kpi-foot"},m.fcf_excerpt?m.fcf_excerpt.replace(/^[^:]+:\s*/,""):"检验扣除扩产内卷(CapEx)后，是否真正给股东留下现金。"));

  // KPI 3: 白条剪刀差 (应收同比 vs 营收同比 & GDP)
  const arWarn=isNum(m.ar_rev_gap)&&m.ar_rev_gap>=2.5;
  const arMax=Math.max(12,Math.abs(m.ar_yoy||0),Math.abs(m.rev_yoy||0),Math.abs(m.gdp_real_yoy||0));
  const kpiWhiteSlip=h("article",{class:"fund-kpi"+(arWarn?" warn-card":" good-card")},
    h("div",{class:"fund-kpi-head"},h("span",null,"“白条”剪刀差 · 应收 − 营收"),h("span",{class:"status "+(arWarn?"wait":"ok")},arWarn?"警惕赊账扩张":"回款可控")),
    h("div",{class:"fund-kpi-val "+(arWarn?"bad":"good")},sg(m.ar_rev_gap,2," pct")),
    h("div",{class:"fund-dual-bars"},
      h("div",{class:"fund-dual-row"},h("span",null,"应收"),h("div",{class:"fund-bar hot"},h("i",{style:`width:${Math.max(0,Math.min(100,Math.max(0,m.ar_yoy||0)/arMax*100))}%`})),h("strong",null,sg(m.ar_yoy,1,"%"))),
      h("div",{class:"fund-dual-row"},h("span",null,"营收"),h("div",{class:"fund-bar"},h("i",{style:`width:${Math.max(0,Math.min(100,Math.max(0,m.rev_yoy||0)/arMax*100))}%`})),h("strong",null,sg(m.rev_yoy,1,"%")))),
    h("div",{class:"fund-kpi-foot"},isNum(m.gdp_real_yoy)?`应收增速(${sg(m.ar_yoy,1,"%")}) 对比 实际GDP(${sg(m.gdp_real_yoy,1,"%")})，剪刀差越大说明越靠打白条撑营收。`:"应收账款增速持续高于营收时，需严防账面利润变坏账。"));

  // KPI 4: DSO / DPO 产业链占款周期
  const dayCap=Math.max(90,m.dso_days||0,m.dpo_days||0);
  const kpiDays=h("article",{class:"fund-kpi"},
    h("div",{class:"fund-kpi-head"},h("span",null,"产业链账期 · DSO vs DPO"),h("span",{class:"status"},"周转天数")),
    h("div",{class:"fund-kpi-dual"},
      h("div",null,h("b",null,isNum(m.dso_days)?fx(m.dso_days,1)+"天":"—"),h("small",null,"应收周转 DSO")),
      h("div",null,h("b",{style:"color:var(--gold)"},isNum(m.dpo_days)?fx(m.dpo_days,1)+"天":"—"),h("small",null,"应付周转 DPO"))),
    h("div",{class:"fund-dual-bars"},
      h("div",{class:"fund-dual-row"},h("span",null,"DSO"),h("div",{class:"fund-bar"},h("i",{style:`width:${Math.min(100,(m.dso_days||0)/dayCap*100)}%`})),h("strong",null,fx(m.dso_days,0)+"天")),
      h("div",{class:"fund-dual-row"},h("span",null,"DPO"),h("div",{class:"fund-bar hot"},h("i",{style:`width:${Math.min(100,(m.dpo_days||0)/dayCap*100)}%`})),h("strong",null,fx(m.dpo_days,0)+"天"))),
    h("div",{class:"fund-kpi-foot"},m.ar_excerpt?m.ar_excerpt.replace(/^[^:]+:\s*/,""):"观察下游回款速度与向上游占款周期是否拉长。"));

  section.append(banner,h("div",{class:"fund-kpi-grid"},kpiProfit,kpiCash,kpiWhiteSlip,kpiDays));

  // Index-Level Fundamental Penetration Comparison Table
  const pen=f.index_penetration||[];
  if(pen.length){
    const judge=row=>{
      const badAr=isNum(row.ar_gap)&&row.ar_gap>=5;
      const badFcf=isNum(row.fcf_np)&&row.fcf_np<0;
      const weakCash=isNum(row.ocf_np)&&row.ocf_np<0.8;
      if(badFcf|| (badAr&&weakCash)) return h("span",{class:"status wait"},"⚠ 现金流偏弱 / 白条偏高");
      if(badAr) return h("span",{class:"status gold"},"留意应收剪刀差");
      if(isNum(row.dpn_yoy)&&row.dpn_yoy>=5&&isNum(row.ocf_np)&&row.ocf_np>=1.0&&(!isNum(row.fcf_np)||row.fcf_np>=0.35))
        return h("span",{class:"status ok"},"真业绩 + 真现金优质");
      if(isNum(row.fcf_np)&&row.fcf_np>=0.5) return h("span",{class:"status ok"},"自由现金流厚实");
      if(isNum(row.dpn_yoy)&&row.dpn_yoy<0) return h("span",{class:"status gold"},"盈利承压 · 盯现金流");
      return h("span",{class:"status"},"盈利温和 · 关注CapEx");
    };
    const numCls=(val,goodCond,badCond)=>"pen-num "+(val==null?"":goodCond?"good":badCond?"bad":"mid");
    section.append(
      h("div",{class:"panel fund-pen-wrap"},
        h("div",{class:"head"},
          h("h3",null,"核心指数成分股穿透体检（官方权重 × 正式财报三表）"),
          h("span",{class:"small muted"},"剔除金融股口径测算净现比 / FCF / 白条剪刀差")),
        h("div",{class:"scroll"},
          h("table",{class:"fund-pen-table"},
            h("thead",null,h("tr",null,
              h("th",null,"指数与定位"),
              h("th",{class:"r"},"扣非净利同比 (加权中位)"),
              h("th",{class:"r"},"非金融净现比 OCF/NP"),
              h("th",{class:"r"},"自由现金流 FCF/NP"),
              h("th",{class:"r"},"白条剪刀差 (应收−营收)"),
              h("th",null,"财报含金量速评"))),
            h("tbody",null,pen.map(row=>h("tr",null,
              h("td",null,h("div",{class:"pen-name"},row.name,h("span",{class:"pen-kind"+(row.code==="000510"?" core":"")},row.kind))),
              h("td",{class:"r"},h("span",{class:numCls(row.dpn_yoy,row.dpn_yoy>=8,row.dpn_yoy<0)},sg(row.dpn_yoy,2,"%"))),
              h("td",{class:"r"},h("span",{class:numCls(row.ocf_np,row.ocf_np>=1.1,row.ocf_np<0.8)},isNum(row.ocf_np)?fx(row.ocf_np,2)+"x":"—")),
              h("td",{class:"r"},h("span",{class:numCls(row.fcf_np,row.fcf_np>=0.4,row.fcf_np<0.15)},isNum(row.fcf_np)?fx(row.fcf_np,2)+"x":"—")),
              h("td",{class:"r"},h("span",{class:numCls(row.ar_gap,row.ar_gap<=2.0,row.ar_gap>=5.0)},sg(row.ar_gap,2," pct"))),
              h("td",null,judge(row)))))))));
  }
  return section;
}

function strategyPanel(view){
  const {data,metrics,eligible,missing,stale}=view;
  const section=h("section",{id:"strategy"},h("div",{class:"head"},
    h("h2",null,"低β框架 · V3.1 业绩优先评分矩阵"),h("a",{href:"#macro-checks"},"看 11 项市场评分依据 ↘")));
  if(!data.dividend_cards || !data.offensive_cards){
    section.append(h("p",{class:"fine"},"这份历史快照未包含 V3 资产评分。"));
    return section;
  }
  function meter(title,card,tone){
    const width=v=>Math.max(0,Math.min(v/card.max*100,100))+"%";
    return h("a",{class:"meter",href:"#macro-checks",style:"--tone:var(--"+tone+")"},
      h("div",{class:"between"},title,h("strong",{class:"num"},fx(card.total),h("small",null," / "+card.max))),
      h("div",{class:"track","aria-hidden":"true"},h("b",{style:"width:"+width(card.total)}),
        card.thresholds.map(t=>h("i",{style:"left:"+width(t.value)}))),
      h("div",{class:"small muted"},card.thresholds.map(t=>fx(t.value)+" "+t.label).join("　")));
  }
  function sources(card){
    return h("ul",{class:"fine"},card.metric_ids.map(key=>{
      const m=metrics[key];
      if(!m) return null;
      return h("li",null,link(m.name,m.source_url),"　",m.formatted," · ",m.as_of||"日期待核",
        !eligible.has(key)&&h("span",{class:"miss"}," · 未计分"));
    }).filter(Boolean));
  }
  const dividends=data.dividend_cards.map(c=>{
    const available=isNum(c.dividend_yield);
    const dyPos=available?Math.max(4,Math.min(96,(c.dividend_yield-2.5)/4.0*100)):50;
    const tone=c.light==="green"?"ok":c.light==="red"?"wait":"gold";
    const cashWarn=c.cash_backing_note&&c.cash_backing_note.includes("⚠");
    return h("article",{class:"yield-item light-"+(c.light||"neutral")},
      h("div",{class:"yield-item-head"},
        h("h3",null,c.name.split(" (")[0],h("small",{class:"muted num"},"　ETF "+c.etf_code)),
        h("span",{class:"status "+tone},c.zone_label.split("（")[0])),
      h("div",{class:"yield-line"},h("b",{class:"num"},available?pct(c.dividend_yield):"—"),
        h("span",null,"股息率"),h("b",{class:"num"},sg(c.spread_vs_cn10y,2)),h("span",null,"硬利差(pct)"),
        available&&h("span",{class:"small muted",style:"margin-left:auto"},"综合分 "+fx(c.score)+" / 10")),
      available&&h("div",null,
        h("div",{class:"yield-spectrum","aria-hidden":"true"},h("span",{class:"yield-marker",style:`left:${dyPos}%`})),
        h("div",{class:"yield-scale"},h("span",null,"2.5%"),h("span",null,"3.5%拥挤"),h("span",null,"4.5%舒适"),h("span",null,"5.5%黄金"),h("span",null,"6.5%"))),
      c.cash_backing_note&&h("div",{class:"cash-badge "+(cashWarn?"warn":"ok")},h("b",null,"现金流分红兜底："),c.cash_backing_note),
      h("details",null,h("summary",null,"操作纪律、容量防线与来源"),
        h("p",{class:"fine"},h("b",null,"指令："),c.suggested_action),
        h("p",{class:"fine"},c.dy_basis,"。距年线 ",sg(c.bias_ma250_pct,1,"%"),"。"),
        h("p",{class:"fine"},c.capacity_warning),sources(c)));
  });
  const rows=data.offensive_cards.map(c=>{
    const ready=isNum(c.pe_pct)||isNum(c.pb_pct)||isNum(c.earnings_score);
    const earnMax=4.0, valMax=2.5, liqMax=2.0, crdMax=1.5;
    const earnTone=c.earnings_score>=2.6?"good":c.earnings_score>=1.8?"mid":"bad";
    const stageTone=c.light==="green"?"ok":c.light==="red"?"wait":"gold";
    const score=(value,tone)=>h("span",{class:"matrix-score "+tone},
      h("b",{class:"num"},ready?fx(value):"—"),
      h("i",{"aria-hidden":"true"},h("i",{style:"width:"+(ready?Math.min(100,value*10):0)+"%"})));
    const pillar=(label,val,max,cls="")=>h("div",{class:"pillar-item "+cls},
      h("div",{class:"between"},h("span",null,label),h("strong",null,fx(val,2)+"/"+max)),
      h("div",{class:"pillar-track"},h("i",{style:`width:${Math.max(0,Math.min(100,val/max*100))}%`})));
    return h("details",{class:"matrix-row"},
      h("summary",{class:"matrix-grid"},
        h("div",{class:"matrix-asset"},
          h("div",{class:"matrix-asset-top"},h("b",null,c.name),h("span",{class:"tier-tag"+(c.code==="000510"?" a500":"")},c.code==="000510"?"主攻核心":c.asset_tier)),
          c.earnings_quality_tag&&h("span",{class:"small muted"},c.earnings_quality_tag)),
        h("span",{class:"earn-pill "+earnTone,title:"真实业绩与现金流得分 (满分4.0)"},fx(c.earnings_score,1)+"/4.0"),
        score(c.total_buy_score,"buy"),
        score(c.exit_pressure,"exit"),
        h("span",{class:"matrix-stage"},
          h("span",{class:"status "+stageTone},ready?c.stage_label:"待核对"),
          c.anti_bubble_flag&&h("span",{class:"bubble-tag"},"防博傻"))),
      h("div",{class:"matrix-detail"},
        h("div",{class:"pillar-grid"},
          pillar("① 真实业绩与现金流",c.earnings_score,earnMax,"first"),
          pillar("② 历史估值安全边际",c.valuation_score,valMax,"val"),
          pillar("③ 宏观政策与流动性",c.macro_liquidity_score,liqMax),
          pillar("④ 情绪拥挤与筹码",c.crowding_safety_score,crdMax)),
        (isNum(c.dpn_yoy)||isNum(c.ocf_np_ratio)||isNum(c.ar_rev_gap))&&h("div",{class:"fund-chips"},
          c.earnings_basis&&h("span",{class:"fund-chip"},"财报口径：",h("b",null,c.earnings_basis)),
          isNum(c.dpn_yoy)&&h("span",{class:"fund-chip"},"扣非同比 ",h("b",null,sg(c.dpn_yoy,2,"%"))),
          isNum(c.ocf_np_ratio)&&h("span",{class:"fund-chip"},"净现比 ",h("b",null,fx(c.ocf_np_ratio,2)+"x")),
          isNum(c.fcf_np_ratio)&&h("span",{class:"fund-chip"},"FCF/净利 ",h("b",null,fx(c.fcf_np_ratio,2)+"x")),
          isNum(c.ar_rev_gap)&&h("span",{class:"fund-chip"},"白条剪刀差 ",h("b",null,sg(c.ar_rev_gap,2," pct")))),
        h("p",{class:"fine"},c.rationale),
        h("div",{class:"action-callout"+(c.light==="red"?" hot":"")},h("b",null,"无KPI操作指令："),c.action_plan),
        sources(c)));
  });
  const pending=stale||data.demo||missing.length>0;
  section.append(
    h("div",{class:"meters"},meter("市场机会",data.cards.bottom,"cold"),meter("撤退压力",data.cards.top,"hot")),
    h("p",{class:"fine"},h("b",null,pending?"仅供核对 · ":data.regime.name+" · "),
      missing.length?"缺少"+missing.join("、")+"，暂停仓位试算。":data.exit_ladder_stage,
      " 两张市场评分卡各 12 分，单项进攻资产满分 10 分（业绩现金流占 4.0 分首位）。"),
    h("div",{class:"panel v3-panel"},
      h("div",{class:"head",style:"margin-bottom:12px"},h("h3",null,"红利压舱石 · 股息率 + 现金流双核验"),h("span",{class:"small muted"},"红利低波100 & 南方标普红利50")),
      h("div",{class:"yield-pair"},dividends),
      h("div",{class:"matrix-head-note"},h("h3",null,"进攻资产多维打分矩阵（中证A500 主攻）"),h("span",{class:"small muted"},"点击任意一行展开 4 维柱状拆解、财报穿透与数据来源")),
      h("div",{class:"matrix-grid small muted"},
        h("span",null,"进攻指数"),
        h("span",null,"业绩/4.0"),
        h("span",null,"布局总分"),
        h("span",{class:"col-exit"},"撤退压力"),
        h("span",{class:"matrix-stage"},"模型档位与防博傻")),
      rows),
    drawer("blueprint","四层仓位与港股观察",pending?"仅展示已有读数":"模型区间，独立于个人组合",
      h("p",{class:"fine"},data.regime.reason),
      !pending&&h("ul",{class:"fine"},data.position.layers.map(l=>h("li",null,l.name,"　",l.weight))),
      h("p",{class:"fine"},"港股极值开关　",data.hk_sniper.ah_premium==null&&data.hk_sniper.hsi_pe==null?"缺少读数":data.hk_sniper.status_label,
        "。AH 溢价指数 ",fx(data.hk_sniper.ah_premium,2),"，恒指市盈率 ",fx(data.hk_sniper.hsi_pe,2)," 倍。"),
      h("p",{class:"fine"},"模型区间仅供研究，不会改写下方的个人目标。",h("a",{href:"#macro"},"查看季末五项检查 ↘"))));
  return section;
}

function moneyTest(){
  const fields=[
    ["组合总额（元）",100000],["能承受的损失（元）",3000],
    ["行业内的个股（元）",10000],["基金中该行业（元）",10000]
  ];
  const inputs=fields.map(([,value])=>h("input",{type:"number",inputmode:"decimal",min:0,step:"any",value,autocomplete:"off",oninput:calculate}));
  const percent=h("input",{id:"drop",type:"range",min:1,max:60,value:20,oninput:calculate});
  const label=h("strong",{class:"num"});
  const outcome=h("output",{class:"result","aria-live":"polite"});
  const yuan=number=>number.toLocaleString("zh-CN",{maximumFractionDigits:2})+" 元";
  function calculate(){
    const decline=percent.valueAsNumber;
    label.textContent=decline+"%";
    const values=inputs.map(input=>input.valueAsNumber);
    const [total,budget,shares,funds]=values;
    const exposed=shares+funds;
    outcome.className="result";
    if(values.some(value=>!isNum(value)||value<0||value>Number.MAX_SAFE_INTEGER)||total<=0||exposed>total||budget>total){
      outcome.classList.add("invalid");
      outcome.textContent="请填完整的非负金额。组合总额要大于零，行业合计和可承受损失都不能超过总额。";
      return;
    }
    const loss=Math.round(exposed*decline)/100;
    const gap=loss-budget;
    outcome.classList.toggle("over",gap>0);
    const critical=exposed>0&&budget>0&&budget<=exposed?`如果只有这个行业下跌，跌约 ${pct(budget/exposed*100)} 就会触及设定的损失上限。`:"";
    outcome.replaceChildren(h("b",null,`模拟损失 ${yuan(loss)} · 占总额 ${pct(loss/total*100)}`),
      `这个行业占组合 ${pct(exposed/total*100)}。`,critical,
      gap>0?`超过设定上限 ${yuan(gap)}。先找出哪几笔持仓在重复承担风险。`:
        gap===0?"刚好达到设定上限，还没算其他资产一起下跌的影响。":`距离上限还差 ${yuan(-gap)}，不代表其他资产没有风险。`);
  }
  function reset(){
    fields.forEach(([,value],index)=>inputs[index].value=String(value));
    percent.value="20";calculate();
  }
  calculate();
  return h("div",{class:"panel stress"},
    h("div",{class:"between"},h("h3",null,"一个行业下跌，会亏多少？"),h("button",{type:"button",class:"reset",onclick:reset},"恢复示例")),
    h("p",{class:"fine"},"填同一行业的金额。例如：2 万元基金有一半投向电子，基金这栏就填 1 万元。几只基金要相加。"),
    h("div",{class:"fields"},fields.map(([title],index)=>h("label",null,title,inputs[index]))),
    h("div",{class:"between"},h("label",{for:"drop"},"假设这个行业整体下跌"),label),percent,outcome,
    h("p",{class:"fine"},"默认是虚构示例。只算该行业，假设其他资产不变，不含杠杆、成本和税费。输入只在本页计算，不保存、不上传。"));
}

const questionText={
  B1:"现在买，价格够便宜吗？",B2:"成交分散开了吗？",B3:"有人在增加宽基基金份额吗？",
  B4:"全市场交易冷清吗？",B5:"资金环境帮得上忙吗？",B6:"企业经营好转了吗？",
  T1:"热门行业太挤了吗？",T2:"宽基基金被大量赎回吗？",T3:"价格透支了多少期待？",
  T4:"利率和油价压力大吗？",T5:"大家都在追涨吗？"
};
function reading(view,item){
  const {checks,get,sector,metrics}=view;
  const share=get(SECTOR),tech=get(TECH),turnover=get("ashare_turnover_250d_pct");
  const pe=get("csi_all_pe"),dividend=get("hs300_dy"),yieldUS=get("us10y_yield"),oil=get("brent_oil");
  const pmi=get("pmi_mfg"),forecast=get("earnings_positive_rate"),spread=get("small_vs_div_20d_spread");
  const flow=get("nt_flow_4w_yi");
  const high=item.score>=1.5;
  const active=item.metric_ids.some(key=>get(key)!=null);
  if(item.light==="neutral"||!active||item.missing_metrics.length===item.metric_ids.length)
    return ["待核对","关键数字不可用。缺项记低分不等于市场平静。"];
  switch(item.code){
    case "B1":
      return [checks?.cheap==null?"待核对":checks.cheap?"通过":"不够便宜",
        (pe==null?"市盈率缺失。":`中证全指每 1 元年盈利，市场愿意付约 ${fx(pe,2)} 元。`)+
        (dividend==null?"":`沪深300每 100 元市值对应过去约 ${fx(dividend,2)} 元分红。`)+
        (checks?.cheap==null?"等三项数据齐全再判断。":checks.cheap?"估值分满足 1.5 分门槛，仍要查风险。":"估值这一项要拿到 1.5 分才算通过。")];
    case "B2":
      return [high?"较分散":item.score<1?"仍集中":"一般",
        (share==null?"缺少单行业5日占比。":`近5日${sector}的成交占比估算为 ${pct(share)}。`)+
        (tech==null?"泛科技合计缺少可评分的5日数据。":`泛科技合计约 ${pct(tech)}。电子属于泛科技，不能重复相加。`)];
    case "B3":
      return [flow==null?"待核对":flow>0?"净申购":flow<0?"净赎回":"持平",
        flow==null?"近4周的基金份额变化暂时无法核对。":`样本基金近4周估算${flow>=0?"净申购":"净赎回"} ${fx(Math.abs(flow))} 亿元。看得出份额变化，看不出是不是国家队。`];
    case "B4":
      return [high?"偏冷":item.score===0?"偏热":"一般",
        (turnover==null?"成交额历史排名不全。":`把近250个交易日的成交额从小到大排，最近5日的日均成交额约在 ${fx(turnover,0)}% 的位置。`)+"整体冷清和局部拥挤可以同时出现。"];
    case "B5":
      return [high?"较有利":item.score<1?"助力有限":"有利有弊",
        `美国10年期国债收益率 ${pct(yieldUS)}，布伦特油价每桶 ${fx(oil,2)} 美元。利率和油价越低，这部分得分越高。`];
    case "B6":{
      const dpn=get("corp_dpn_yoy_med"), ocf=get("corp_ocf_np_ratio"), fcf=get("corp_fcf_np_ratio"), arGap=get("corp_ar_rev_gap");
      if(dpn!=null||ocf!=null){
        return [checks?.verified?"通过":"未确认",
          `非金融龙头正式财报：扣非净利同比中位 ${sg(dpn,2,"%")}，净现比 ${fx(ocf,2)}x，自由现金流/净利 ${fx(fcf,2)}x，应收−营收白条剪刀差 ${sg(arGap,2," pct")}。`+pmiReading(pmi)];
      }
      return [checks?.verified?"通过":"未确认",
        pmiReading(pmi)+(forecast==null?"缺少可用的业绩预告。":metrics.earnings_positive_rate.note==="voluntary_small_sample"?
          `预告中虽有 ${fx(forecast)}% 报喜，但样本太小。`:`已披露预告的公司中 ${fx(forecast)}% 报喜，不代表所有公司。`)];
    }
    case "T1":
      return [item.score===3?"触发警戒":item.score===1?"缩量集中":item.score?"值得留意":"未触发",
        item.score===1?"成交集中，但全市场缩量，热门指数仍低于年线。本项只记 1 分。":
          item.summary.replaceAll("N/A","待核对")];
    case "T2":
      return [item.score===3?"赎回较多":item.score?"出现赎回":"未触发",
        `近4周 ${sg(flow,1," 亿")}，近6周 ${sg(get("nt_flow_6w_yi"),1," 亿")}。正数是净申购，负数是净赎回。两个时间段有重叠，不相加。`];
    case "T3":
      return [item.score===2?"压力较大":item.score?"注意价格":"未触发",
        `全指市盈率 ${fx(pe,2)} 倍，沪深300的股债利差为 ${fx(get("hs300_erp"),2)} 个百分点。前者越高、后者越低，价格留给判断错误的余地通常越小。`];
    case "T4":
      return [high?"压力较大":item.score?"有压力":"未触发",
        `美国10年期国债收益率 ${pct(yieldUS)}，美元指数 ${fx(get("dxy_index"),2)}。这里看融资环境，不把政策讲话直接算成收紧或放松。`];
    case "T5":
      return [item.score===2?"过热":item.score?"有升温信号":"未见普遍过热",
        (spread==null?"小盘股与分红股的表现差异缺数据。":`近20日中证1000的回报比红利低波${spread>=0?"高":"低"} ${fx(Math.abs(spread),2)} 个百分点。`)+
        "还要结合成交和情绪看是否普遍追涨。"];
  }
  return ["参考",item.summary];
}

function pmiReading(value){
  return value==null?"缺少制造业调查数据。":`制造业采购经理指数 ${fx(value)}，${value===50?"正好在荣枯线":value<50?"低于 50，活动比上月收缩":"高于 50，活动比上月扩张"}。`;
}

function scorecards(view){
  const {data,metrics,eligible}=view;
  function cardPanel(card,tone,title,caption){
    const rows=card.dimensions.map(item=>{
      const [label,meaning]=reading(view,item);
      const pending=label==="待核对";
      const kind=pending?"":item.light==="red"?"wait":item.light==="green"?"ok":"";
      const sources=item.metric_ids.map(key=>metrics[key]).filter(Boolean);
      const missing=item.missing_metrics.map(key=>metricNames[key]||metrics[key]?.name||key);
      return h("article",{class:"dim",id:"score-"+item.code},
        h("div",{class:"row-title"},h("b",null,questionText[item.code]||item.name),
          h("span",null,h("span",{class:"status "+kind},label),h("span",{class:"pt"},`${fx(item.score)}/${item.max}`))),
        h("p",null,meaning),
        h("details",null,h("summary",null,"为什么是这个分数？"),
          h("div",{class:"fine"},
            h("div",null,item.rule_basis),
            missing.length>0&&h("div",{class:"miss"},"未纳入或缺失：",missing.join("、")),
            h("div",{class:"source"},h("strong",null,"打分时的读数"),h("div",null,item.summary.replaceAll("N/A","缺数据"))),
            h("ul",null,sources.map(item=>h("li",null,link(item.name+" "+item.formatted,item.source_url),
              h("span",{class:"muted"}," · ",item.as_of||"日期不明"),
              !eligible.has(item.id)&&h("span",{class:"miss"}," · 不参与本次评分")))))));
    });
    return h("div",{class:"card "+tone},h("header",null,h("h3",null,title),h("div",{class:"tot"},fx(card.total),h("small",null," / 12"))),
      h("p",{class:"small muted"},caption),rows);
  }
  const contrast=!view.blocked&&view.alerts.includes("crowded")&&view.get("nt_flow_4w_yi")>0;
  return h("section",{id:"scores",class:"wrap"},h("div",{class:"head"},h("h2",null,"分数是怎么来的？"),
    h("button",{type:"button",class:"reset",onclick:()=>document.getElementById("lookup").click()},"PE、股债利差、均线是什么意思？")),
    h("p",{class:"lede"},contrast?`本期宽基基金净申购，给机会分贡献了 ${fx(view.dimensions.B3.score)} 分。但交易过度集中，单这一项就贡献了 3 分风险。`:"机会看价格和经营，风险看拥挤和过热。","两种分数不能相减，也不是涨跌概率。"),
    h("div",{class:"cards"},
      cardPanel(data.cards.bottom,"cold","值得开始研究吗？","6 项，每项 2 分。高分只代表值得进一步核实。"),
      cardPanel(data.cards.top,"hot","哪些风险值得留意？","5 项，共 12 分。单项也可能触发警戒。")));
}

function evidence(view){
  const {get,metrics,checks}=view;
  const flow=get("nt_flow_4w_yi"), pmi=get("pmi_mfg"), rate=get("earnings_positive_rate");
  const dpn=get("corp_dpn_yoy_med"), ocf=get("corp_ocf_np_ratio"), fcf=get("corp_fcf_np_ratio"), arGap=get("corp_ar_rev_gap");
  const small=metrics.earnings_positive_rate?.note==="voluntary_small_sample";
  const lesson=(title,claim,fact,next,target,caption,warn=false)=>h("article",{class:"panel lesson"},
    h("div",null,h("h3",null,title),h("p",null,claim),h("p",{class:"ev"+(warn?" warn":"")},fact),h("p",null,next)),
    h("a",{class:"jump",href:target},caption+" →"));
  const cashFact=ocf!=null||fcf!=null
    ? `净现比 ${fx(ocf,2)}x · FCF/净利 ${fx(fcf,2)}x · 白条剪刀差 ${sg(arGap,2," pct")}`
    : "财报三表数据待采集";
  const cashWarn=(arGap!=null&&arGap>=3)||(fcf!=null&&fcf<0.45);
  return h("section",{class:"wrap",id:"paradigm"},
    h("h2",null,"从消息到证据，还差哪一步？"),
    h("p",{class:"lede"},"政策和投行观点用来提出问题，不直接加分。A股缺少做空纠偏机制，必须穿透资金与正式财报，检验利润是否收回真现金。"),
    h("div",{class:"lessons"},
      lesson("政策说稳市，就不会跌吗？","稳住交易秩序和保证股价是两件事。",
        flow==null?"基金份额数据待核实":`样本基金4周估算净${flow<0?"赎回":"申购"} ${fx(Math.abs(flow))} 亿元`,
        "这是宽基基金的份额变化，不能据此认定谁在买，更不能推算哪个点位一定守得住。","#flows","查基金份额"),
      lesson("研报说盈利会好转，兑现了吗？",pmiReading(pmi),
        dpn!=null?`正式财报扣非净利中位 ${sg(dpn,2,"%")}（预告 ${fx(rate)}% 报喜${small?"·小样本":""}）`
          :rate==null?"预告样本待核实":`预告中 ${fx(rate)}% 报喜${small?"，但样本偏小":""}`,
        (checks?.verified?"本期通过景气与真实财报检查。":"本期盈利尚未确认全面强劲修复。")+"高权重优先考察正式三表扣非增速，不被小样本业绩预告或情绪研报误导。","#macro","核对经济读数"),
      lesson("利润增长，真现金落袋了吗？","技术投入和赊账冲营收不一定能给股东留下真现金。",
        cashFact,
        "已自动采集前250家非金融龙头正式利润表、资产负债表与现金流量表：持续盯紧 FCF/净利 是否偏薄、应收账款“白条”增速是否显著快于营收。",
        "#fundamentals","查真实财报与防白条体检",cashWarn)));
}

function drawer(id,title,caption,...body){
  return h("details",{class:"drawer",id},h("summary",null,title,h("span",{class:"muted small"},caption)),body);
}
function trend(d){
  const hist=d.history||[], n=hist.length;
  const W=720,H=250,m={l:30,r:48,t:12,b:26}, iw=W-m.l-m.r, ih=H-m.t-m.b;
  const x=i=>m.l+(n<=1?iw/2:i*iw/(n-1)), y=v=>m.t+(1-v/12)*ih;
  const svg=s("svg",{viewBox:`0 0 ${W} ${H}`,role:"img","aria-label":"机会与风险评分的历史轨迹"});
  [0,3,6,9,12].forEach(v=>svg.append(s("line",{x1:m.l,x2:W-m.r,y1:y(v),y2:y(v),class:"g-line"}),s("text",{x:m.l-6,y:y(v)+4,"text-anchor":"end",class:"g-txt"},v)));
  const levels=d.cards.top.thresholds.map(t=>t.value);
  levels.forEach(v=>svg.append(s("line",{x1:m.l,x2:W-m.r,y1:y(v),y2:y(v),class:"dash"}),s("text",{x:W-m.r+6,y:y(v)+4,class:"g-txt"},fx(v))));
  const ticks=Math.min(5,n);
  for(let k=0;k<ticks;k++){ const i=ticks===1?0:Math.round(k*(n-1)/(ticks-1)); if(hist[i]) svg.append(s("text",{x:x(i),y:H-6,"text-anchor":k===0?"start":k===ticks-1?"end":"middle",class:"g-txt"},hist[i].date.slice(5))); }
  const path=key=>hist.map((p,i)=>`${i?"L":"M"}${x(i).toFixed(1)} ${y(p[key]).toFixed(1)}`).join("");
  if(n>1) svg.append(s("path",{d:path("bottom"),class:"ln ln-cold"}),s("path",{d:path("top"),class:"ln ln-hot"}));
  const last=hist[n-1];
  if(last) [["bottom","var(--cold)"],["top","var(--hot)"]].forEach(([k,c])=>svg.append(s("circle",{cx:x(n-1),cy:y(last[k]),r:4,fill:c})));
  const cross=s("line",{y1:m.t,y2:H-m.b,stroke:"var(--ink3)","stroke-width":1,style:"display:none"}); svg.append(cross);
  const tip=h("div",{class:"tip"}), box=h("div",{class:"chart"},svg,tip);
  if(n>1) svg.addEventListener("pointermove",e=>{
    const r=svg.getBoundingClientRect(), vx=(e.clientX-r.left)/r.width*W;
    const i=Math.max(0,Math.min(n-1,Math.round((vx-m.l)/(iw/(n-1))))), p=hist[i];
    cross.setAttribute("x1",x(i)); cross.setAttribute("x2",x(i)); cross.style.display="";
    tip.style.display="block"; tip.style.left=Math.max(21,Math.min(79,x(i)/W*100))+"%"; tip.style.top=(y(Math.max(p.bottom,p.top))/H*100)+"%";
    tip.replaceChildren(h("div",null,p.date),h("div",null,`机会 ${fx(p.bottom,1)} · 风险 ${fx(p.top,1)}`),h("div",null,p.regime));
  });
  svg.addEventListener("pointerleave",()=>{cross.style.display="none";tip.style.display="none";});
  return drawer("trend","历史分数",`最近 ${n} 次归档`,
    h("p",{class:"lede"},"虚线为本期撤退压力阈值 "+levels.map(v=>fx(v)).join("、")+" 分。历史分数按当时规则保留，缺失日期没有补算。"),
    box, h("div",{class:"legend"},h("span",null,h("i",{style:"background:var(--cold)"}),"机会分"),h("span",null,h("i",{style:"background:var(--hot)"}),"风险分")));
}

function flows(d){
  const etf=d.etf_flows||[];
  const mx=Math.max(1,...etf.flatMap(e=>[e.flow_2w_yi,e.flow_4w_yi,e.flow_6w_yi].filter(isNum).map(Math.abs)));
  const fcell=v=>h("td",{class:"r"}, isNum(v)?h("div",{class:"flow"},
      h("span",{class:`v num ${dir(v)}`},arrow(v),sg(v,1,"亿")),
      h("span",{class:"fbar"},h("b",{style:`${v>=0?"left:50%":"right:50%"};width:${Math.abs(v)/mx*50}%;background:${v>=0?"var(--up)":"var(--down)"}`}))
    ):h("span",{class:"muted"},"累计中"));
  const etfTable=h("div",{class:"scroll"},h("table",null,
    h("thead",null,h("tr",null,h("th",null,"ETF"),h("th",{class:"r"},"最新份额"),h("th",{class:"r"},"近2周"),h("th",{class:"r"},"近4周"),h("th",{class:"r"},"近6周"),h("th",{class:"r"},"5日/20日量比"),h("th",null,"口径"))),
    h("tbody",null,etf.map(e=>h("tr",null,
      h("td",null,h("b",{class:"num"},e.code)," ",e.name),
      h("td",{class:"r num"},fx(e.latest_shares_wan/10000,2),"亿份",h("div",{class:"muted small"},e.latest_date)),
      fcell(e.flow_2w_yi),fcell(e.flow_4w_yi),fcell(e.flow_6w_yi),
      h("td",{class:"r num"},isNum(e.vol_spike_ratio)?fx(e.vol_spike_ratio,2)+"x":"—"),
      h("td",{class:"small"},link(`${e.exchange}官网`,e.source_url),h("span",{class:"muted"}," ",e.basis_note)))))));
  const inds=(d.industries||[]).map(i=>{

    const five=isNum(i.share_5d_pct);
    const share=five?i.share_5d_pct:i.share_1d_pct;
    return h("div",{class:"ind"},
      h("div",null,i.name,i.is_tmt&&h("span",{class:"tag"},"科技")),
      h("div",{class:"trk"},isNum(share)&&h("b",{class:five&&share>18?"hotb":"",style:`width:${Math.min(share/30*100,100)}%`}),five&&h("u",{style:"left:60%"})),
      h("div",{class:"p"},pct(share)),
      h("small",null,five?"5日占比":"仅当日 · 不按5日评分",` · 当日成交 ${fx(i.turnover_1d_yi,0)} 亿元 · 涨跌 ${sg(i.change_pct,2,"%")}`));
  });
  const hk=d.hk_sniper||{};
  const tile=(name,number,caption)=>h("div",{class:"tile"},h("div",{class:"k"},name),h("div",{class:"v"},number),h("div",{class:"t"},caption));
  return drawer("flows","基金份额与行业热度","宽基基金、行业成交和港股对照",
    h("p",{class:"lede"},"正数表示估算净申购，负数表示估算净赎回。时间段重叠，不能相加。"),
    etfTable,
    h("div",{class:"split"},
      h("div",null,h("h3",null,"行业成交占比"),
        h("p",{class:"muted small"},"按当日成交选取样本。五日占比优先采用申万的日均占比，具体来源见指标库。虚线标注 18%，单日值不画警戒线。"),
        inds.length?inds:h("p",{class:"empty"},"暂无行业数据")),
      h("div",null,h("h3",null,"对照港股价格和资金成本"),
        h("p",{class:"muted small"},"同一批公司在两地的价格可以不同。是否便宜，还要考虑利润与汇率。以下为采集原值，日期见指标库。"),
        h("div",{class:"tiles"},
          tile("AH 溢价指数",fx(hk.ah_premium,1),"A股相对港股价格"),tile("恒生指数",fx(hk.hsi_pe,2),"市盈率（倍）"),
          tile("恒生科技指数",fx(hk.hstech_pe,2),"市盈率（倍）"),tile("南向资金",sg(hk.southbound_20d_yi,0,"亿"),"近20日 · 港元"),
          tile("港元拆借利率",pct(hk.hibor_1m),"一个月期")))));
}

function indices(data){
  const comparison=(price,average)=>{
    if(!isNum(price)||!isNum(average)||average<=0) return h("td",null,"待核对");
    return h("td",{class:"r num"},fx(average,2),h("div",{class:"muted small"},price>average?"在上方":price<average?"在下方":"相同"));
  };
  const body=[];
  for(const group of new Set(data.indices.map(item=>item.group))){
    body.push(h("tr",{class:"grp"},h("td",{colspan:6},group)));
    for(const item of data.indices.filter(row=>row.group===group)){
      body.push(h("tr",null,h("td",null,link(item.name,item.source_url),h("div",{class:"muted small"},item.as_of||"日期缺失")),
        h("td",{class:"r num"},fx(item.price,2)),h("td",{class:"r num "+dir(item.change_pct)},sg(item.change_pct,2,"%")),
        comparison(item.price,item.ma20),comparison(item.price,item.ma60),h("td",{class:"r num"},sg(item.bias_ma250_pct,1,"%"))));
    }
  }
  return drawer("indices","指数与均价","大盘、成长、红利和海外市场",
    h("p",{class:"lede"},"在上方指最新价高于该时段平均价。红涨绿跌，手机可左右滑动查看。"),
    h("div",{class:"scroll"},h("table",null,
      h("thead",null,h("tr",null,h("th",null,"指数与日期"),["最新","涨跌","20日均价","60日均价","偏离250日均价"].map(name=>h("th",{class:"r"},name)))),
      h("tbody",null,body))));
}

function macro(data){
  const names=["工厂活动与名义增长是否回暖？","消费和货币增速是否一起改善？","正式财报真实盈利与现金流过关吗？","海外基金价格和南向资金都支持吗？","产业链白条与周转账期可控吗？"];
  return drawer("macro","经济与财报盈利核对表","区分月度调查、业绩预告与正式财报三表",
    h("p",{class:"lede"},"这里的制造业调查用 50.5 检查回暖力度，和扩张分界线 50 不同。各项日期可能不同，一次通过不等于长期趋势逆转。"),
    h("div",{class:"scroll"},h("table",null,
      h("thead",null,h("tr",null,["问题","读数","结果","检查条件"].map(label=>h("th",null,label)))),
      h("tbody",null,(data.paradigm||[]).map((item,index)=>h("tr",null,h("td",null,h("b",null,names[index]||item.name)),
        h("td",null,item.current_reading,h("div",{class:"muted small"},item.as_of)),
        h("td",null,h("span",{class:item.passed?"status ok":"status"},item.passed==null?"待核实":item.passed?"通过":"未通过")),
        h("td",{class:"small"},item.threshold_rule," ",link("来源",item.source_url))))))));
}
function newsBlock(title, items, empty){
  return h("div",null,h("h3",null,title), items.length?items.map(n=>h("article",{class:"news"},
    h("h4",null,link(n.title,n.link)), h("div",{class:"meta"},`${fmtTime(n.published_at)} · ${n.source}`), n.summary&&n.summary!==n.title&&h("p",null,n.summary))):h("p",{class:"empty"},empty));
}

function news(data){
  return drawer("news","本期消息原文","只作线索，不直接改变分数",
    h("div",{class:"newsgrid"},
      newsBlock("国内政策与市场动态",data.news.policy,"没有匹配的政策消息。"),
      newsBlock("海外机构观点与报道",data.news.institution,"没有匹配的机构观点。")));
}


function audit(view){
  const {data,metrics,eligible}=view;
  const categories={fundamentals:"上市公司真实财报与防白条",dividend_core:"红利股息率与利差",offensive_val:"进攻资产估值",valuation:"价格与分红",crowding:"行业集中度与融资",national_team:"宽基基金份额",sentiment:"成交与情绪",liquidity:"利率和资金环境",earnings:"经济与盈利",hk_switch:"港股对照"};
  const keys=[...new Set(data.metrics.map(item=>item.category))];
  const list=h("div",null);
  const search=h("input",{type:"search",placeholder:"搜指标名称、简称或代码","aria-label":"搜索指标"});
  const select=h("select",{"aria-label":"按类别筛选"},h("option",{value:""},"全部类别"),
    keys.map(key=>h("option",{value:key},categories[key]||data.category_labels[key]||key)));
  const only=h("input",{type:"checkbox"});
  const unavailable=data.metrics.filter(item=>!eligible.has(item.id));
  function render(){
    const query=search.value.trim().toLowerCase();
    list.replaceChildren();
    for(const key of keys){
      if(select.value&&select.value!==key) continue;
      const rows=data.metrics.filter(item=>item.category===key&&(!only.checked||!eligible.has(item.id))&&
        (item.name+item.id+(metricNames[item.id]||"")+item.formula).toLowerCase().includes(query));
      if(!rows.length) continue;
      list.append(h("div",{class:"cat"},categories[key]||data.category_labels[key]||key),...rows.map(item=>h("details",{class:"row"},
        h("summary",null,h("span",null,item.name,h("span",{class:"id"},item.id)),
          h("span",null,h("span",{class:"val"},item.formatted),
            h("span",{class:"st "+(eligible.has(item.id)?"live":"fallback")},eligible.has(item.id)?"符合时效":item.status==="live"?"日期或数值待核对":metricState[item.status]||"待核对"),
            h("div",{class:"muted small"},item.as_of||"日期缺失")),
          h("span",{class:"small"},item.source_name)),
        h("div",{class:"body"},
          h("div",null,link("来源网页",item.source_url),item.api_url&&[" · ",link("原始接口",item.api_url)]),
          item.formula&&h("div",null,"怎么算：",item.formula),item.raw_excerpt&&h("div",null,"采集读数：",item.raw_excerpt),
          h("div",{class:"muted"},"采集时间：",item.fetched_at||"—")))));
    }
    if(!list.childElementCount) list.append(h("p",{class:"empty"},"没有匹配的指标，请换个词或取消筛选。"));
  }
  for(const control of [search,select,only]) control.addEventListener(control===search?"input":"change",render);
  render();
  const warnings=(data.warnings||[]).filter(message=>!message.startsWith("双评分排除")).map(message=>
    message.replace(/[a-z][a-z0-9_]+/gi,key=>metrics[key]?.name||key));
  return h("section",{id:"audit",class:"wrap"},h("h2",null,"查数据和来源"),
    h("p",{class:"lede"},`共 ${data.metrics.length} 项，${unavailable.length} 项因缺失、使用替代值或日期等原因不参与本次双评分。点开可查看算法、采集时间和原始出处。`),
    warnings.length>0&&h("div",{class:"warn"},"采集提示",h("ul",null,warnings.slice(0,10).map(text=>h("li",null,text)))),
    h("div",{class:"ctl"},search,select,h("label",null,only," 只看需核对的指标")),list);
}

function navigation(){
  const links=Array.from(document.querySelectorAll(".top nav a"));
  function highlight(){
    const active=links.filter(anchor=>{
      const target=document.getElementById(anchor.hash.slice(1));
      return target&&target.getBoundingClientRect().top<=130;
    }).at(-1)||links[0];
    for(const anchor of links){
      if(anchor===active) anchor.setAttribute("aria-current","location");
      else anchor.removeAttribute("aria-current");
    }
  }
  function reveal(){
    const target=document.getElementById(location.hash.slice(1));
    if(!target) return;
    if(target.matches("details")) target.open=true;
    target.scrollIntoView();
  }
  document.addEventListener("click",event=>{
    const anchor=event.target.closest("a");
    if(!anchor||!anchor.getAttribute("href")?.startsWith("#")) return;
    const panel=document.getElementById(anchor.hash.slice(1));
    if(panel?.matches("details")) panel.open=true;
  });
  window.addEventListener("hashchange",reveal);
  window.addEventListener("scroll",highlight,{passive:true});
  highlight();
  reveal();
}

async function loadDashboard(){
  const snapshot=document.getElementById("snapshot");
  if(snapshot) return JSON.parse(snapshot.textContent);
  const demo=new URLSearchParams(location.search).has("demo");
  const response=await fetch((demo?"demo/":"data/")+"latest.json",{cache:"no-store"});
  if(!response.ok) throw new Error("HTTP "+response.status);
  return response.json();
}

async function main(){
  enableThemeToggle();
  enableGlossary();
  const app=document.getElementById("app");
  try{
    const data=await loadDashboard();
    const view=viewFor(data);
    document.title="配置复盘簿 V3.1 · 业绩优先 · A股与港股";
    const chapters=[];
    if(data.demo||view.stale) chapters.push(h("div",{class:"ribbon",role:"status"},data.demo?"这是演示数据，不反映真实市场。":"本期时间异常或超过36小时没有更新，仅展示历史判断。"));
    chapters.push(rotationDesk(view),evidence(view),
      h("section",{class:"wrap",id:"details"},h("h2",null,"展开查看完整资料"),
        drawer("macro-checks","宏观风险与机会评分","估值、盈利与风险参与轮动",scorecards(view)),
        drawer("stress","行业下跌试算","独立示例",moneyTest()),
        news(data),indices(data),flows(data),macro(data),trend(data)),
      audit(view),
      h("footer",null,h("div",{class:"wrap"},
        h("p",null,`${fmtDay(data.generated_at)} · 模型仅供复盘，不构成个人投资建议。不能预测顶部或底部，不读取交易账户，不自动交易。`),
        h("p",null,"延伸阅读：",link("国家统计局 · 采购经理指数","https://www.stats.gov.cn/zs/tjws/tjzb/202301/t20230101_1903972.html"),"　",
          link("Investor.gov · 分散投资","https://www.investor.gov/introduction-investing/getting-started/asset-allocation"),"　",
          link("更新记录","https://github.com/uaago/a-share/actions/workflows/pages.yml")))));
    app.replaceChildren(...chapters);
    navigation();
  }catch(error){
    console.error(error);
    app.replaceChildren(h("div",{class:"wrap"},h("p",{class:"empty"},"看板没有成功载入，请刷新或检查更新记录。本地预览需通过 HTTP 服务器打开。")));
  }
}
main();
