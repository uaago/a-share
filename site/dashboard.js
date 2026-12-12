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
  ["市盈率 · PE / 估值", "买下每 1 元年盈利要花多少钱。19 倍就是要付约 19 元。盈利会变，不能理解为 19 年一定能回本。"],
  ["股息率 · 分红", "用一年现金分红除以当前价格。3% 表示按过去的分红，每 100 元市值对应约 3 元现金。下次可能不同。"],
  ["股债利差 · ERP", "本表用沪深300市盈率的倒数减中国10年期国债收益率。差距大时股票相对更便宜，但这个差不是保证多赚的收益。"],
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
  ["自由现金流 · FCF / 股本稀释", "对非金融企业，可用经营活动现金净额减购建长期资产的支出作近似，再除以股数。增发使股数变多，利润增长也未必能让每股分到更多。"],
  ["南向资金 · AH 溢价", "南向资金指内地投资者通过港股通买卖港股的资金。AH 溢价指数反映同一批公司在内地和香港的相对价格，不能直接当作涨跌空间。"]
];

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

function riskTriggers(view){
  const {crowd,sector,get,checks,risk,alerts}=view;
  const names={[SECTOR]:sector+"成交占比",[TECH]:"泛科技合计占比",[BIAS]:"热门指数高于250日均价的幅度"};
  const reasons=crowd.map(key=>`${names[key]} ${pct(get(key))}（警戒线 ${checks.crowd_limits[key]}%）`);
  if(alerts.includes("risk_score")) reasons.push(`风险分 ${fx(risk)}，达到 6.5 分警戒线`);
  if(alerts.includes("expensive")) reasons.push(`中证全指市盈率 ${fx(get("csi_all_pe"),2)} 倍，达到 20.2 倍警戒线`);
  if(alerts.includes("margin")) reasons.push(`融资余额近20日减少 ${pct(Math.abs(get("margin_20d_chg_pct")))}，降幅达到 8%`);
  if(alerts.includes("weak")) reasons.push("沪深300和中证全指都低于各自20日和60日均价");
  return reasons;
}

function explanation(view){
  const {data,checks,stale,missing,alerts,crowd,chance,risk,get}=view;
  if(stale||data.demo) return ["先核对日期，再做判断","这里只展示当时的行情与评分。请等最新数据更新，不要把旧信号当作今天的操作依据。"];
  const causes=riskTriggers(view);
  if(missing.length) return ["数据不全，先别照表调仓",`还缺${missing.join("、")}。${causes.length?"已看到的风险："+causes[0]+"。":"缺数据不等于风险低。"}本期不推算比例。`];
  if(checks.defensive){
    const cause=alerts.includes("weak")&&alerts.includes("margin")?"两个指数也在60日均价下方，且市场融资余额近20日降幅达到8%。":
      data.cards.top.resonance_triggered?"交易拥挤与大额基金赎回同时出现。":`风险分已达 ${fx(risk)}，达到 8.5 分高风险线。`;
    return ["先查能承受多少亏损","两个大盘指数都低于20日均价。"+cause+"先看可调整的部分，不把这个信号当成清空长期持仓的指令。"];
  }
  if(alerts.length){
    const headline=crowd.length?"暂缓加仓，先查持仓是否扎堆":alerts.includes("margin")?"暂缓加仓，先查借款风险":alerts.includes("weak")?"大盘偏弱，先做亏损试算":"先暂停加仓，检查持仓风险";
    const firstTrigger=crowd.includes(SECTOR)?`近5日${view.sector}行业的成交占比约 ${pct(get(SECTOR))}，超过了 ${checks.crowd_limits[SECTOR]}%`:causes[0];
    const gap=risk<6.5?`风险总分 ${fx(risk)}，低于 6.5 分警戒线。但${firstTrigger}，单项就能触发警戒。`:`${firstTrigger}。${crowd.length?"风险总分也已达到警戒线。":""}`;
    return [headline,gap+(crowd.length?"这不是市场见顶的预报。":"先看风险是否超出自己的承受范围。")];
  }
  if(checks.second) return ["修复信号增多，复核第二批","价格、市场走势和企业景气都通过了模型检查。对照首批计划看公司回款和每股现金流，有改善再评估下一批。"];
  if(checks.first) return ["价格有吸引力，先研究首批","估值已达标，机会分达到 6.5。还没满足第二批条件，先把资金分批计划和判断错误时的应对写下来。"];
  const wait=[!checks.cheap&&"价格优势还不够",chance<6.5&&`机会分 ${fx(chance)}，未到 6.5 分`,checks.trend==="below"&&"两个指数都低于20日均价"].filter(Boolean);
  return ["先观察，不急着加仓",wait.join("；")+"。可以先列出想研究的公司，等价格和市场走势都符合条件再看。"];
}

function figure(view){
  const {get,sector,checks}=view;
  const share=get(SECTOR), limit=checks?.crowd_limits?.[SECTOR];
  if(!isNum(share)||!isNum(limit)||share<0||share>100){
    return h("aside",{class:"figure"},h("h3",null,"每 100 元成交，有多少集中在同一行业？"),
      h("p",{class:"unit"},"缺少可核实的 5 日占比，暂不画图。"),h("p",{class:"fig-note"},"不能拿一天的成交额代替五天来判断热度。"));
  }
  const graphic=s("svg",{viewBox:"0 0 118 118",class:"waffle",role:"img","aria-label":`100元成交中${sector}约占${fx(share,2)}元`});
  for(let cell=0;cell<100;cell++){
    const left=cell%10*12, top=Math.floor(cell/10)*12;
    graphic.append(s("rect",{x:left,y:top,width:10,height:10,rx:2,fill:"#37605b"}));
    if(cell<share) graphic.append(s("rect",{x:left,y:top,width:10*Math.min(1,share-cell),height:10,rx:2,fill:cell<limit?"#a2e1c7":"#ffbb70"}));
  }
  const excess=share-limit;
  return h("aside",{class:"figure"},
    h("div",{class:"between"},h("h3",null,"每 100 元成交，钱都在哪？"),h("span",{class:"fig-label"},"近5日估算")),
    h("div",{class:"fig-body"},graphic,
      h("div",null,h("div",null,sector+"约占"),
        h("div",{class:"fig-number"},fx(share,2),h("small",null," 元")),
        h("div",{class:"unit"},excess===0?"正好在警戒线上":`${excess>0?"高于":"低于"} ${limit}% 警戒线`,
          excess!==0&&[h("br"),`${fx(Math.abs(excess),2)} 个百分点`]))),
    h("p",{class:"fig-note"},h("i",{class:"swatch",style:"background:#a2e1c7"}),"一格 1 元　",
      excess>0&&[h("i",{class:"swatch",style:"background:#ffbb70"}),"超出部分　"],"成交占比 ≠ 持仓占比"));
}

function meter(name,card,tone,caption){
  return h("a",{class:"meter "+tone,href:"#scores"},
    h("div",{class:"between"},name,h("strong",{class:"num"},fx(card.total),h("small",null," / "+card.max))),
    h("div",{class:"track","aria-hidden":"true"},h("b",{style:`width:${card.total/card.max*100}%`}),h("i",{style:`left:${6.5/card.max*100}%`})),
    h("div",{class:"small muted"},caption));
}

function hero(view){
  const {data,alerts,missing,stale}=view;
  const [headline,summary]=explanation(view);
  const tradingDay=data.indices.find(item=>item.code==="000300")?.as_of;
  return h("div",{class:"wrap",id:"overview"},
    h("div",{class:"dateline",id:"stamp"},
      h("strong",null,"沪深300行情 · ",tradingDay||"日期待核对"),
      h("span",null,fmtTime(data.generated_at)," 更新",h("span",{class:"schedule"},"　/　每日 20:30 北京时间"))),
    h("div",{class:"hero-grid"},
      h("div",{class:"lead"},
        h("span",{class:"flag"+(alerts.length||missing.length||stale?" caution":"")},stale?"历史复盘 · "+data.regime.name:data.regime.name),
        h("h1",{class:"verdict"},headline),h("p",{class:"reason"},summary),
        h("div",{class:"meters"},
          meter("布局机会",data.cards.bottom,"cold","越高越值得研究 · 6.5 初筛"),
          meter("市场风险",data.cards.top,"hot","越高越需谨慎 · 6.5 警戒"))),
      figure(view)));
}

function tasks(view){
  const {checks,alerts,blocked,sector,crowd}=view;
  const focus=crowd.includes(SECTOR)?sector:crowd.includes(TECH)?"泛科技":"持仓最多的行业";
  const weak=checks?.weak_styles||[];
  const review=blocked?["核实数据","打开“查数据”看有效日期和缺项。没有新读数时，不据此调整仓位。"]:
    alerts.length?["先别把新钱加到同一方向","先算最重的行业下跌时会亏多少。超出事先定的上限，优先复核超出的部分；没超不因警戒重复减仓。"]:
    checks.second?["核对第二批的理由","即使模型通过，也要比较本季和去年同期的每股现金流。若利润增长但回款变慢，先查应收账款。"]:
    checks.first?["只评估第一批","先写下首批金额和最多能承受的损失。第二批条件没齐，不用一次把计划用完。"]:
    ["先列观察名单","写出什么价格才有吸引力，以及哪个财报变化会让你放弃。单条利好不足以改变计划。"];
  const book=[
    [`算清${focus}在组合里的占比`,"把这个行业的股票市值，加上每只基金投向它的金额。基金名称不同，也可能重复持有同一批股票。"],
    weak.length?[`单独检查${weak.join("、")}`,"本期低于20日和60日均价。看看你持有的基金是否也偏向这类股票，不要只看大盘涨跌。"]:
      ["分清长期和临时持仓","长期持有看企业回款和分红；打算灵活调整的部分，核对买入时设定的风险上限。"],
    review
  ];
  const cash=[
    review,
    ["分开备用钱和投资钱","列出近期确定会用到的金额，再计算有多少资金能承受波动。不要把下跌本身当作便宜的证据。"],
    ["给下一次复盘留一个问题",checks?.second?"这家公司增加的利润，扣掉扩产支出后，每股能留下多少钱？":"下一次更新时，先看警戒项是否消失，再看价格和盈利条件。政策新闻不替代这两步。"]
  ];
  const debt=[
    ["先看券商账户，不只看大盘","查清借了多少、利息和到期日，记录合同里的担保比例要求。市场融资余额不是个人账户的安全线。"],
    ["在券商端做下跌试算","用券商的风险试算功能，核对最重持仓下跌时是否需要补足担保。下面的简单试算不适用于融资账户。"],
    ["检查能否独立偿还","把可动用现金和近期还款分开列。若无法确定能否履约，先联系券商核实，不以政策托底代替还款计划。"]
  ];
  const scenarios=[["已有持仓",book,"#position","去做行业亏损试算"],["准备买入",cash,"#scores","看价格和盈利依据"],["使用融资",debt,"#indices","看各指数强弱"]];
  const group=h("div",{class:"switch",role:"group","aria-label":"选择持仓情况"});
  const panel=h("div",{id:"task-panel","aria-live":"polite"});
  function choose(index){
    Array.from(group.children).forEach((button,number)=>button.setAttribute("aria-pressed",String(index===number)));
    const [,items,target,linkText]=scenarios[index];
    panel.replaceChildren(h("ol",{class:"todo"},items.map(([title,copy],number)=>
      h("li",null,h("span",{class:"rank","aria-hidden":"true"},number+1),h("div",null,h("b",null,title),h("p",null,copy))))),
      h("a",{class:"jump",href:target},linkText+" →"));
  }
  scenarios.forEach(([label],index)=>group.append(h("button",{type:"button","aria-controls":"task-panel",onclick:()=>choose(index)},label)));
  choose(0);
  return h("div",{class:"panel"},h("h2",null,"我现在可以做什么？"),group,panel);
}

function watch(view){
  const {checks,alerts,missing,blocked,chance,get,dimensions}=view;
  const heading=h("h2",null,"什么变化会改变判断？");
  const checkpoint=(title,tag,copy,kind,more)=>h("div",{class:"checkpoint"},
    h("div",{class:"between"},title,h("span",{class:"status "+kind},tag)),h("p",null,copy),more);
  if(blocked) return h("div",{class:"panel"},heading,
    checkpoint("先恢复可用数据","暂不判断",missing.length?"需要补齐："+missing.join("、")+"。":"请核实更新时间，当前仅供回顾。","wait"),
    h("p",{class:"fine"},"缺数时，分数可能偏低。原来出现的风险不会因为缺数而消失。"),
    h("a",{class:"jump",href:"#audit"},"检查指标日期与来源 →"));
  const names={[SECTOR]:view.sector+"成交占比",[TECH]:"泛科技合计占比",[BIAS]:"热门指数偏离250日均价的幅度"};
  const reset=checks.crowded_metrics.map(key=>`${names[key]}从 ${pct(get(key))} 回到 ${checks.crowd_limits[key]}% 或以下`);
  if(alerts.includes("risk_score")) reset.push("风险分降到 6.5 以下");
  if(alerts.includes("expensive")) reset.push("全指市盈率降到 20.2 倍以下");
  if(alerts.includes("margin")) reset.push("融资余额20日变化回到 −8% 以上（不含 −8%）");
  if(alerts.includes("weak")) reset.push("两个指数中至少一个回到20日或60日均价之上或与之持平");
  const blockers=[];
  if(!checks.cheap) blockers.push(`估值 ${fx(dimensions.B1.score)} 分，需至少 1.5 分`);
  if(chance<6.5) blockers.push(`机会分还差 ${fx(6.5-chance)} 分才到 6.5`);
  if(checks.trend==="below") blockers.push("两个指数中至少一个需回到20日均价或以上");
  const further=[];
  if(chance<8.5) further.push(`机会分 ${fx(chance)}，需至少 8.5 分。`);
  if(checks.trend!=="above"){
    for(const item of view.data.indices.filter(row=>["000300","000985"].includes(row.code)&&row.price<=row.ma20)){
      further.push(`${item.name}报 ${fx(item.price,2)} 点，需高于20日均价（本期 ${fx(item.ma20,2)} 点）。`);
    }
  }
  if(!checks.verified){
    if(dimensions.B6.score<1.5) further.push(`企业景气分 ${fx(dimensions.B6.score)}，需至少 1.5 分。`);
    if((get("pmi_mfg")??0)<50) further.push(`制造业采购经理指数 ${fx(get("pmi_mfg"))}，需达到 50。`);
    if((get("earnings_positive_rate")??0)<60||view.metrics.earnings_positive_rate?.note==="voluntary_small_sample")
      further.push("业绩预告需有足够样本，且至少 60% 的公司报喜。");
  }
  return h("div",{class:"panel"},heading,
    checkpoint("先看风险有没有降下来",alerts.length?"仍需警惕":"未触发警戒",
      reset.length?reset.join("；")+"。"+(reset.length>1?"这些条件要同时满足。":""):"本期没有触发警戒项。这不代表不会下跌。",alerts.length?"wait":"ok"),
    checkpoint("什么时候能研究第一批？",checks.first?"已满足":"条件未齐",
      checks.first?"价格与机会分达标，两个指数也没有同时低于20日均价。":(alerts.length?"先解除警戒。":"")+(blockers.length?blockers.join("；")+"。":"其余首批条件已经满足。"),checks.first?"ok":""),
    checkpoint("什么情况再评估第二批？",checks.second?"已满足":"仍需观察",
      checks.second?"首批条件、两个指数的走势和盈利检查均通过。仍要核对具体公司的财报。":"先满足首批条件，还要看机会分、两个大盘指数和企业经营能否一起改善。",checks.second?"ok":"",
      further.length>0&&h("details",null,h("summary",null,`还有 ${further.length} 项额外条件待确认`),h("ul",{class:"fine"},further.map(text=>h("li",null,text))))),
    h("details",null,h("summary",null,"查看完整警戒与收缩规则"),
      h("ul",{class:"fine"},
        h("li",null,"警戒：风险分≥6.5、全指市盈率≥20.2倍、市场融资余额20日降幅≥8%、两个指数均低于20和60日均价、交易过度集中。任一项就触发。"),
        h("li",null,"过度集中：单行业近5日成交占比>18%、泛科技合计>40%、热门指数比250日均价高出40%以上（不含40%）。任何一项超过界线都算。"),
        h("li",null,"收缩：两个指数都低于20日均价，且符合下列任一项：风险分≥8.5；交易过度集中并且样本基金4周或6周净赎回至少800亿元；两个指数还低于60日均价且融资余额20日降幅≥8%。"),
        h("li",null,"模型先查数据，再检查收缩和警戒。风险解除后才考虑第一批或第二批；条件未齐则观察。门槛是复盘假设，不是市场规律。"))));
}

function actions(view){
  return h("section",{id:"actions",class:"wrap actions"},tasks(view),watch(view));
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

function position(view){
  const {data,blocked}=view;
  const layers={
    safe_bond:["短债和现金类资产","用于保留流动性，短债也会波动。","#829b9a"],
    dividend:["长期分红仓","看公司的现金流能否持续覆盖分红。","#1a8b74"],
    swing:["灵活调整的部分","分批观察市场变化，不因同一信号反复操作。","#dd903f"],
    global:["其他市场与资产","分散单一市场风险，不等于保本。","#8276a2"]
  };
  const rows=data.position.layers.map(item=>({key:item.key,weight:item.weight,amount:parseFloat(item.weight)}));
  const show=!blocked&&rows.every(item=>layers[item.key]&&item.amount>=0)&&rows.reduce((sum,item)=>sum+item.amount,0)===100;
  const amount=key=>rows.find(item=>item.key===key)?.weight;
  return h("section",{id:"position",class:"wrap"},
    h("h2",null,"用自己的数字，算一算能否承受"),
    h("p",{class:"lede"},"先估算一次下跌的影响，再看模型怎么分配资金。两者互不影响，看板不知道你的实际持仓。"),
    h("div",{class:"portfolio"},moneyTest(),h("div",{class:"panel scenario"},
      h("h3",null,"模型举例：每 100 元如何分配"),
      show?[h("p",null,`“${data.regime.name}”情景下，中资股票占 ${data.position.china_equity}，包括 ${amount("dividend")} 长期分红仓和 ${amount("swing")} 灵活仓。`),
        h("div",{class:"stacked","aria-hidden":"true"},rows.map(item=>h("span",{style:`width:${item.amount}%;background:${layers[item.key][2]}`}))),
        rows.map(({key,amount})=>h("div",{class:"layer"},h("div",{class:"between"},h("b",null,h("i",{class:"swatch",style:"background:"+layers[key][2]}),layers[key][0]),
          h("strong",{class:"num"},amount+" 元")),h("div",{class:"muted small"},layers[key][1]))),
        h("p",{class:"fine"},"以上是占总资产的模型比例，不是每次买卖金额，也不是个人目标。比例未经完整历史回测。")]:
        h("p",null,"本期数据不全、已过期或没有可靠的比例，暂不展示分配示例。你仍可以独立进行亏损试算。"))));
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
    case "B6":
      return [checks?.verified?"通过":"未确认",
        pmiReading(pmi)+(forecast==null?"缺少可用的业绩预告。":metrics.earnings_positive_rate.note==="voluntary_small_sample"?
          `预告中虽有 ${fx(forecast)}% 报喜，但样本太小。`:`已披露预告的公司中 ${fx(forecast)}% 报喜，不代表所有公司。`)];
    case "T1":
      return [item.score===3?"触发警戒":item.score?"值得留意":"未触发",
        item.score===3?riskTriggers(view).slice(0,checks.crowded_metrics.length).join("；")+"。只要一项超过门槛，风险总分不高也要检查。":
          "同时看单行业、泛科技成交占比，以及热门指数离过去250日均价有多远。这与机会分中的成交分散度看的是同一组数据。"];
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
  const small=metrics.earnings_positive_rate?.note==="voluntary_small_sample";
  const lesson=(title,claim,fact,next,target,caption)=>h("article",{class:"panel lesson"},
    h("h3",null,title),h("p",null,claim),h("p",{class:"ev"},fact),h("p",null,next),h("a",{class:"jump",href:target},caption+" →"));
  return h("section",{class:"wrap",id:"paradigm"},
    h("h2",null,"从消息到证据，还差哪一步？"),
    h("p",{class:"lede"},"政策和投行观点用来提出问题，不直接加分。先看资金有没有变化，再看企业能不能把增长变成现金。"),
    h("div",{class:"lessons"},
      lesson("政策说稳市，就不会跌吗？","稳住交易秩序和保证股价是两件事。",
        flow==null?"基金份额数据待核实":`样本基金4周估算净${flow<0?"赎回":"申购"} ${fx(Math.abs(flow))} 亿元`,
        "这是宽基基金的份额变化，不能据此认定谁在买，更不能推算哪个点位一定守得住。","#flows","查基金份额"),
      lesson("研报说盈利会好转，兑现了吗？",pmiReading(pmi),
        rate==null?"预告样本待核实":`预告中 ${fx(rate)}% 报喜${small?"，但样本偏小":""}`,
        (checks?.verified?"本期通过景气检查。":"本期还不能确认普遍好转。")+"下一步要看正式财报里，利润上升的企业是否也收到更多现金。","#macro","核对经济读数"),
      lesson("行业很热，股东也能受益吗？","技术投入和销售增长不一定能留下现金。",
        "要查财报 · 尚未自动采集",
        "以非金融企业为例：用经营现金净额减去扩产等长期投入，再除以股数。和去年同期比，每股留下的钱和现金分红增加了吗？","#news","回看政策与研报")));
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
  [[8.5,"8.5"],[6.5,"6.5"]].forEach(([v,t])=>svg.append(s("line",{x1:m.l,x2:W-m.r,y1:y(v),y2:y(v),class:"dash"}),s("text",{x:W-m.r+6,y:y(v)+4,class:"g-txt"},t)));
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
    h("p",{class:"lede"},"虚线为 6.5 和 8.5 分。横轴按归档次序排列，空缺的日期没有补算。"),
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
      h("small",null,five?"5日估算":"仅当日 · 不按5日评分",` · 当日成交 ${fx(i.turnover_1d_yi,0)} 亿元 · 涨跌 ${sg(i.change_pct,2,"%")}`));
  });
  const hk=d.hk_sniper||{};
  const tile=(name,number,caption)=>h("div",{class:"tile"},h("div",{class:"k"},name),h("div",{class:"v"},number),h("div",{class:"t"},caption));
  return drawer("flows","基金份额与行业热度","宽基基金、行业成交和港股对照",
    h("p",{class:"lede"},"正数表示估算净申购，负数表示估算净赎回。时间段重叠，不能相加。"),
    etfTable,
    h("div",{class:"split"},
      h("div",null,h("h3",null,"行业成交占比"),
        h("p",{class:"muted small"},"按当日成交选取样本，5日占比是估算值，虚线标注18%。单日值不画警戒线。"),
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
  const names=["工厂活动是否明显回暖？","消费和货币增速是否一起改善？","报喜的公司够多吗？","海外基金价格和南向资金都支持吗？"];
  return drawer("macro","经济与盈利核对表","区分月度调查、业绩预告和实际利润",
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
  const categories={valuation:"价格与分红",crowding:"行业集中度与融资",national_team:"宽基基金份额",sentiment:"成交与情绪",liquidity:"利率和资金环境",earnings:"经济与盈利",hk_switch:"港股对照"};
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
    const active=links.filter(anchor=>document.getElementById(anchor.hash.slice(1)).getBoundingClientRect().top<=130).at(-1)||links[0];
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

async function main(){
  enableGlossary();
  const app=document.getElementById("app");
  try{
    const demo=new URLSearchParams(location.search).has("demo");
    const response=await fetch((demo?"demo/":"data/")+"latest.json",{cache:"no-store"});
    if(!response.ok) throw new Error("HTTP "+response.status);
    const data=await response.json();
    const view=viewFor(data);
    document.title=`${data.regime.name} · A股复盘簿`;
    const chapters=[];
    if(data.demo||view.stale) chapters.push(h("div",{class:"ribbon",role:"status"},data.demo?"这是演示数据，不反映真实市场。":"本期时间异常或超过36小时没有更新，仅展示历史判断。"));
    chapters.push(hero(view),actions(view),scorecards(view),position(view),evidence(view),
      h("section",{class:"wrap",id:"details"},h("h2",null,"展开查看完整资料"),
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
