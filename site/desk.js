"use strict";

function rotationDesk(view){
  const {names,groups,sectors,traded,empty,validate,summarize,observe,plan,fresh,dayInChina}=Rotation;
  let today=dayInChina();
  const feed=view.data.rotation||{};
  const treasury=view.metrics.cn10y_yield;
  let rate;
  const marketDay=view.data.indices.find(row=>row.code==="000300")?.as_of;
  let outdated;
  let macro;
  const money=cents=>(cents/100).toLocaleString("zh-CN",{minimumFractionDigits:2,maximumFractionDigits:2})+" 元";
  const root=h("div",{class:"wrap desk"});
  const top=h("div",{id:"overview"}),styles=h("section",{id:"styles"}),position=h("section",{id:"position"});
  const button=(name,onclick,primary=false)=>h("button",{type:"button",class:"desk-btn"+(primary?" primary":""),onclick},name);
  const caption=(...text)=>h("div",{class:"small muted"},...text);
  const error=h("p",{class:"miss",role:"alert"});
  let book=null;

  const fmtRank=value=>isNum(value)?fx(value,1):"—";
  const flowText=value=>isNum(value)?sg(value,1," 亿"):"待核";
  const groupsText=rows=>rows.map(row=>names[row.key]).join("、");
  function showHeading(rows,summary){
    const cheap=rows.filter(row=>row.zone==="低估区");
    const rich=rows.filter(row=>row.zone==="高估区");
    const additions=rows.filter(row=>row.side==="add");
    const trims=rows.filter(row=>row.side==="trim");
    const action=summary?plan(summary,rows,macro):null;
    const title=outdated?"查看上期数据":action?.title||
      (macro.blocked?"组合试算暂缓":macro.caution?"暂缓新增权益":additions.length?"复核低估与低配":trims.length?"复核高估与超配":"本期先观察");
    const verdict=outdated?"本期快照仅供复盘，组合试算已暂停。":[
      cheap.length?groupsText(cheap)+"的估值处于自身历史低位。":"暂无确认低估的风格。",
      rich.length?groupsText(rich)+"处于历史高位。":"",
      trims.length?"到期只复核超配部分。":additions.length?"到期后再检查现金和目标。":"目前没有通过全部条件的权益调整项。"].join("");
    function flow(title,prior,current,label){
      const ready=isNum(prior)&&isNum(current);
      const cap=Math.max(Math.abs(prior||0),Math.abs(current||0),1);
      const text=!ready?"数据待核":prior>=0&&current<0?"由增转减":prior<0&&current>=0?"由减转增":
        current===0?"走平":current>0?current<prior?"流入放慢":"继续流入":current>prior?"流出放慢":"继续流出";
      const pair=(time,value)=>h("div",{class:"flow-period"},h("span",null,time),
        h("div",{class:"flow-track"},isNum(value)&&h("i",{style:`width:${Math.abs(value)*50/cap}%;${value<0?"right":"left"}:50%;background:${value<0?"#f5b984":"#7adbc0"}`})),
        h("strong",null,flowText(value)));
      return h("div",{class:"flow-section"},h("div",{class:"between"},h("b",null,title),h("span",null,text)),
        pair("前"+label,prior),pair("近"+label,current));
    }
    const causes=macro.blocked&&macro.missing.length?"缺少 "+macro.missing.join("、")+"。暂停调整试算。":
      macro.veto.join("、")||(macro.limited?"资金初步企稳或盈利待确认，降低单次试算上限。":"仍须逐项核对价格与持仓。");
    top.replaceChildren(
      h("div",{class:"dateline"},h("span",null,h("i",{class:"live-dot","aria-hidden":"true"}),h("strong",null,"A股与港股 · 低β框架 V3.1 业绩优先"),"　",h("time",null,"沪深300行情 ",marketDay||"待核对")),
        h("span",null,fmtTime(view.data.generated_at)," 生成 · 北京时间每周五 20:30 计划更新　",
          link("更新记录 ↗","https://github.com/uaago/a-share/actions/workflows/pages.yml"))),
      financialStrip(view),
      h("div",{class:"hero-grid"},h("div",{class:"lead"},
        h("span",{class:"flag"+(macro.caution?" caution":"")},summary?
          summary.due?"已到复盘日":`下次复盘 ${summary.next}`:"公开行情 · 默认每季复盘"),
        h("h1",{class:"verdict"},title),h("p",{class:"reason"},verdict),
        action&&h("p",{class:"advice"},action.gap!=null&&h("b",null,"现金缺口 ",money(action.gap),"。"),
          action.pick&&h("b",null,`${action.pick.action}仓试算上限 ${money(action.pick.size)}。`),action.note),
        h("div",{class:"tools"},button(book?"更换本地文件":"导入本地持仓",()=>picker.click(),true),
          h("a",{class:"desk-btn",href:"#fundamentals"},"基本面明细 ↓"),
          h("a",{href:book?"#position":"#strategy"},book?"查看我的组合 ↓":"权重与得分 ↓")),error),
        h("div",{class:"price-board"},h("div",{class:"between"},h("h3",null,"资金方向变了吗？"),h("small",null,"人民币 · 各组独立刻度")),
          flow("融资余额变化",macro.previous,macro.margin,"5日"),
          flow("宽基 ETF 份额变化估算",macro.priorFlow,macro.flow,"2周"),
          h("p",null,"融资截至 ",view.metrics.margin_5d_chg_yi?.as_of||"待核","。ETF 取 ",macro.fundCount," 只同日样本，按最新价格估算，不识别买方。"))),
      h("div",{class:"macro-note"},h("strong",null,"流动性 · ",outdated?"已过期":macro.phase==="过热后转弱"?"交易拥挤，资金转弱":macro.phase),h("span",null,outdated?"请核对数据日期。":causes),
        h("a",{href:"#liquidity"},"查看判定过程 ↘")),
      drawer("liquidity","宏观与资金怎样约束轮动",macro.caution?"暂停新增权益":"按条件复核",
        h("div",{class:"logic"},
          h("p",null,h("b",null,"资金拐点　"),"比较两段不重叠的融资余额变化，以及同一组 ETF 两段份额变化。两者均停止流出才可能企稳。近 20 日融资变化 ",sg(view.get("margin_20d_chg_pct"),2,"%"),"。"),
          h("p",null,h("b",null,"资金成本与趋势　"),"隔夜拆借利率 ",pct(macro.shibor),"，M1 与 M2 增速差（",view.metrics.m1_m2_scissors?.as_of||"日期待核","）",sg(macro.money,1," 个百分点"),"。上涨家数占比 ",pct(macro.up),"。沪深300与中证全指",macro.above60?"均站上":"未确认同时站上"," 60 日线。"),
          h("p",null,h("b",null,"拥挤度　"),"单行业、泛科技近 5 日成交占比 ",pct(macro.top),"、",pct(macro.tech),"，热门指数距年线 ",sg(macro.bias,1,"%"),"。全市场成交额历史分位 ",fmtRank(macro.turn),"。"),
          h("p",null,h("b",null,"估值与盈利　"),"全指市盈率 ",fx(view.get("csi_all_pe"),2)," 倍，沪深300股息率 ",pct(view.get("hs300_dy")),"，股债利差 ",fx(view.get("hs300_erp"),2)," 个百分点，在近三年排第 ",fmtRank(view.get("hs300_erp_3y_pct"))," 分位。制造业采购经理指数 ",fx(view.get("pmi_mfg")),"。",
            view.metrics.earnings_positive_rate?.note==="voluntary_small_sample"?"本期业绩预告样本较小，不能据此确认盈利改善。":"",
            macro.cheap?"大盘低估通过。":"大盘低估未确认。",macro.verified?"盈利改善通过。":"盈利改善尚未确认。"),
          h("p",null,h("b",null,"外部与港股　"),"美债十年 ",pct(view.get("us10y_yield")),"，美元指数 ",fx(view.get("dxy_index"),2),"。南向资金近 5 日 / 20 日为 ",flowText(macro.south)," / ",flowText(macro.south20),"港元。恒生科技还需两段均无净流出。"),
          h("p",null,h("b",null,"下次看什么　"),macro.blocked?"先等缺失的行情数据补齐。":
            [macro.margin<0&&"近 5 日融资不再减少",macro.flow<0&&"宽基份额停止净赎回",macro.top>=16&&"单行业占比降至 16% 以下",
             macro.tech>=36&&"泛科技占比降至 36% 以下",!macro.cheap&&!macro.verified&&"大盘估值或盈利至少一项通过",
             !macro.hkOK&&"恒生科技还需确认南向资金"].filter(Boolean).join("、")||"每季度复核一次偏差，届时重新检查风险与估值。"),
          h("p",null,h("b",null,"本期限制　"),macro.veto.join("、")||"未触发额外限制。",macro.missing.length?"。待核对 "+macro.missing.join("、"):"",h("a",{href:"#macro-checks"},"　查评分与来源 ↘")))));
  }


  function spark(row){
    const line=row.line;
    if(!line?.length) return caption("样本不足");
    const min=Math.min(...line),range=Math.max(...line)-min||1;
    const points=line.map((value,index)=>[2+index/(line.length-1)*112,36-(value-min)/range*32]);
    const coords=points.map(point=>point.join(",")).join(" ");
    return s("svg",{class:"spark",viewBox:"0 0 116 42","aria-hidden":"true"},
      s("polygon",{points:"2,41 "+coords+" 114,41",fill:"currentColor",opacity:".09"}),
      s("polyline",{points:coords,stroke:"currentColor","stroke-width":"1.9","stroke-linejoin":"round",fill:"none"}),
      s("circle",{cx:114,cy:points.at(-1)[1],r:2,fill:"currentColor"}));
  }
  function styleList(rows,summary){
    function tile(name,rank,value,inverted=false){
      const level=inverted?100-rank:rank;
      const color=!isNum(rank)?"":level>=80?" dear":level<=20?" cheap":"";
      return h("div",{class:"tile-rank"+color},h("small",null,name),h("strong",null,fmtRank(rank)),h("small",null,value));
    }
    const cards=rows.filter(row=>row.key!=="bond").map(row=>{
      const {rank,pb_rank,dy_rank,erp,reference,official,five}=row;
      const tone=row.zone==="低估区"?"ok":row.zone==="高估区"||row.conflict?"wait":"";
      const review=book?.reviews?.[row.key];
      return h("article",{class:"asset-block"},
        h("div",{class:"asset-grid"},
          h("div",{class:"fund-name"},h("b",null,names[row.key]),
            caption(groups[sectors[row.key]]," · ",link(row.code||"基金",row.nav_source)),
            summary&&h("div",{class:"held"},money(summary.amounts[row.key]),caption("占组合 ",pct(100*summary.amounts[row.key]/summary.total)))),
          h("div",{class:"rank-group"},
            tile("市盈率",rank,fx(row.pe,2)+" 倍"),tile("市净率",pb_rank,fx(row.pb,2)+" 倍"),
            tile("股息率",dy_rank,isNum(row.dy)?pct(row.dy):"待核",true),
            tile("股债利差",erp?.rank,isNum(erp?.value)?fx(erp.value,2)+" 点":"待核",true),
            tile("相对估值",row.relativeRank,"跨风格")),
          h("div",{class:"fund-call"},h("span",{class:"status "+tone},outdated?"过期":row.zone),h("p",null,outdated?"历史读数，暂停判断。":row.why))),
        h("div",{class:"asset-meta"},caption(row.valuation_date||"估值待补"," · ",row.samples||0," 周 · 距高点 ",pct(row.drawdown)," · 近20期 ",sg(row.gain,2,"%")),
          h("span",{class:row.conflict?"miss":"muted"},row.conflict?"来源分歧，暂停试算":row.confirmed?"已与外部读数核对":"等待第二来源")),
        h("details",{class:"asset-details"},h("summary",null,"为什么这样判断？看比值、来源和走势"),
          h("div",{class:"logic"},
            h("p",null,h("b",null,"怎么看　"),row.zone==="高估区"&&sectors[row.key]==="income"?
              "市盈率排第 "+fmtRank(rank)+" 分位，股息率却只排第 "+fmtRank(dy_rank)+" 分位。同样买一元利润，当前付得多，能拿到的分红占价格的比例也偏低。":
              row.zone==="低估区"?"市盈率与市净率同时处于低位，盈利相对国债的补偿也较高。仍需核对资金与仓位。":
              row.conflict?"请对照下方的权重、计算窗口和估值日，分歧消除前暂不调整。":row.why),
            h("p",null,h("b",null,"与谁比　"),"下表看本指数市盈率除以另一指数市盈率，在共同历史中排多高。排名越低，相对过去越便宜。"),
            h("div",{class:"ratio-list"},traded.filter(peer=>peer!==row.key&&peer!=="bond").map(peer=>{
              const pair=row.relative?.[peer];
              return h("div",null,h("b",null,names[peer]),h("span",null,fx(pair?.value,2)," 倍 · 第 ",fmtRank(pair?.rank)," 分位"),
                caption(pair?`${pair.n} 周 · ${pair.end}`:"暂无共同样本",sectors[peer]===sectors[row.key]?" · 同风格仅供对照":""));
            })),
            h("p",null,h("b",null,"数据口径　"),link(row.index_code||"指数资料",row.source)," · Balanced Portfolio，市盈率周样本从 ",row.start||"—"," 开始。市净率和股息率使用该站近三年栏的历史分位。上市较晚的指数以可用历史为限。"),
            h("p",null,"同源近五年分位（市盈率 / 市净率 / 股息率）为 ",[five?.pe,five?.pb,five?.dy].map(fmtRank).join(" / "),"。缺项不作推断。"),
            h("p",null,"十年国债 ",pct(row.rate),"，盈利收益率与国债相差 ",fx(erp?.value,2)," 个百分点（",erp?.n||0," 周）。股息率与国债相差 ",fx(row.spread,2)," 个百分点。"),
            official&&h("p",null,link("中证指数官网",official.url)," 同日市盈率2 为 ",fx(official.pe,2)," 倍，股息率2 为 ",pct(official.dy),"。与滚动口径分开列示。"),
            reference&&h("p",null,link(reference.label,reference.url)," · ",reference.date," · 独立市盈率分位 ",fmtRank(reference.pe),isNum(reference.pb)?"，市净率分位 "+fmtRank(reference.pb):"","。成分权重和计算方法可能不同。"),
            review&&h("p",null,"本机对照 · ",review.source," · ",review.day," · ",review.label,row.external?"":"（过期，仅留存）"),
            row.key==="sp"&&book?.sp&&h("p",null,"手填记录 ",book.sp.day," · 市盈率 ",book.sp.pe," 倍，股息率 ",book.sp.dy,"% 。只用于交叉核对。"),
            h("div",{class:"nav-row"},spark(row),caption("人民币基金净值 · ",row.nav_date||"待核"," · 近120期，每3期取一点")))));
    });
    const bond=rows.find(row=>row.key==="bond");
    styles.replaceChildren(h("div",{class:"head"},h("h2",null,"风格估值 · 谁更便宜？"),h("a",{href:"#rules"},"查看判断条件 ↘")),
      h("p",{class:"lede"},"大数字是近三年历史分位，小数字是当前值。市盈率、市净率和相对估值越低越便宜，股息率、股债利差越高越有吸引力。"),
      h("div",{class:"panel style-list"},cards,
        h("div",{class:"nav-row bond-line"},h("div",null,h("b",null,names.bond),caption("防御 · ",link(bond.code||"基金",bond.nav_source))),spark(bond),
          h("div",null,bond.why,caption(bond.nav_date||"待更新"," · 距高点 ",pct(bond.drawdown)," · 近20期 ",sg(bond.gain,2,"%"))))),
      caption(book&&"市值取自 "+book.asOf+" 的本机快照。","每周更新公开数据。股债利差单位为百分点。点击各行下方查看交叉核对。"),
      drawer("rules","轮动规则与局限","研究假设，尚未完整回测",
        h("div",{class:"logic"},
          h("p",null,h("b",null,"自身历史　"),"市盈率、股债利差和跨风格比值在近三年取每周最后一个共同有效观察值，至少 90 周、跨 660 天。市盈率 ≤20 分位且市净率 ≤35 分位，盈利收益率比国债高且利差 ≥65 分位，才可能低估。红利还须股息率 ≥70 分位且高于国债。五年市盈率或市净率 ≥80 分位、红利股息率 ≤20 分位时排除低估。"),
          h("p",null,h("b",null,"高估与减仓　"),"市盈率 ≥80 分位，同时市净率 ≥70 分位或股债利差 ≤25 分位。红利另须股息率 ≤35 分位。只有相对估值 ≥65，且近 20 期涨幅 ≥8%，或全市场成交分位 ≥82 且资金转弱，才复核超配部分。高估本身不触发卖出。"),
          h("p",null,h("b",null,"跨风格　"),"先对每个同日市盈率比值算历史分位，再按进攻、宽基、红利分组。排除自身所在组，其余两组各占一半。分位 ≤35 且基金距近120期高点回落至少 8% 才进入补仓观察。比值只反映相对自己历史的变化。"),
          h("p",null,h("b",null,"交叉检查　"),"股债利差按 100 ÷ 滚动市盈率 − 同日中国十年期国债收益率计算，港股也用人民币资产比较基准，未计汇率。不同来源的市盈率或市净率分位相差 30 点及以上，或本机外部结论与高低估判断不一致时，暂停该项。单源只观察。"),
          h("p",null,h("b",null,"资金约束　"),"融资与宽基份额均停止流出，国内资金不紧且成交不拥挤，才可能企稳。扩张还需两项转正、上涨家数至少 46%、两只宽基站上 60 日线及资金宽松。美债 ≥4.7% 且美元指数 ≥105.5、原模型风险警戒、大盘低估和盈利改善均未确认时，各自都能暂停权益补仓。"),
          h("p",null,h("b",null,"执行节奏　"),"非复盘日只观察。复盘时市值须在 7 天内、现金与目标已设、组合偏差至少 2 个百分点。先复核超配，再按相对价格选低配，每次最多一项，至多调整偏差三分之一。刚企稳、盈利未确认或融资近20日仍收缩时，权益补仓上限减半。未计费用和到账时间，不自动下单。"))));
  }


  function portfolio(summary,rows){
    const privacy="只在当前页面计算，刷新后清空。修改后请导出新文件，留在本机。";
    const controls=h("div",{class:"tools"},button("导入组合",()=>picker.click()),button(book?"更新持仓与目标":"手动填写",edit,true),
      book&&[button("导出本地文件",save),button("清除本页数据",()=>{book=null;render();})]);
    position.replaceChildren(h("div",{class:"head"},h("h2",null,"我的组合"),controls),h("p",{class:"lede"},privacy));
    if(!book){
      position.append(h("div",{class:"panel intro"},
        h("h3",null,"每季看一次仓位，平时只看市场"),
        h("p",null,"导入后可查看实际占比、红利各半的差额和下一次复盘日。五项目标和现金底线留空时，仅展示现状。"),
        h("div",{class:"steps"},["留足现金 / 活期宝","核对过渡持仓","用新钱补低配","超配且过热才减"].map((text,index)=>h("b",null,"0"+(index+1)+"　"+text)))));
      return;
    }
    const {total,base,amounts,buckets,targets,ready,reserve,spare,next,recent}=summary;
    const percent=value=>pct(100*value/total);
    const colors=["#26736d","#5e95bb","#b1782d","#8678ab","#69b99b","#889594"];
    const split=Math.abs(amounts.low-amounts.sp);
    const smaller=amounts.low>amounts.sp?"sp":"low";
    const redSummary=buckets.income?`低波100 占 ${pct(100*amounts.low/buckets.income)}，标普低波50 占 ${pct(100*amounts.sp/buckets.income)}。`:"尚未配置两只红利基金。";
    const spreadRow=(label,text)=>h("div",{class:"review-line"},h("b",null,label),h("p",null,text));
    const transition=book.positions.filter(row=>!sectors[row.key]&&row.amount>0);
    const overseas=transition.filter(row=>row.key==="us");
    const profit=overseas.length&&overseas.every(row=>isNum(row.profit))?overseas.reduce((sum,row)=>sum+Math.round(row.profit*100),0):null;
    const chart=h("div",{class:"panel holdings"},
      caption("持仓快照 · ",book.asOf,!recent&&" · 请更新市值"),h("h3",{class:"total"},money(total)),
      h("div",{class:"allocation-bar","aria-hidden":"true"},Object.keys(groups).map((key,index)=>h("i",{style:`width:${100*buckets[key]/total}%;background:${colors[index]}`}))),
      Object.entries(groups).map(([key,name],index)=>h("div",{class:"allocation-row"},
        h("b",null,h("i",{class:"swatch",style:"background:"+colors[index]}),name),
        h("span",{class:"num"},money(buckets[key])),h("strong",null,percent(buckets[key])),
        key!=="legacy"&&h("div",{class:"allocation-note"},book.targets[key]===null?"目标未设":
          `目标 ${book.targets[key]}%`+(ready?` · ${targets[key]>buckets[key]?"少":"多"} ${money(Math.abs(targets[key]-buckets[key]))}`:" · 待填齐")))),
      caption("占比按全部市值计算，过渡仓未穿透。",base!==total?"目标金额的计算基数扣除计划保留的投顾。":"目标金额按全部市值计算。"),
      h("div",{class:"cash-box"},h("b",null,reserve==null?"可用现金待确认":`储备线 ${money(reserve)} · 线以上 ${money(spare)}`),
        h("p",null,"储备取现金目标金额与最低保留额中较高者。未设底线时不显示可加仓金额。国开债和在途赎回都不算现金。")));
    const toReview=h("div",{class:"panel reviews"},
      h("span",{class:"flag"},summary.due?"已到复盘期":`下次复盘 ${next}`),
      h("h3",null,`每 ${book.months} 个月，先核对三件事`),
      spreadRow("进攻是否重复",`科创50和恒生科技合计 ${percent(buckets.attack)}。连同过渡成长仓，共 ${money(buckets.attack+amounts.growth)}，占 ${percent(buckets.attack+amounts.growth)}。补仓前合并检查，尚未计入宽基和投顾内可能重复的成分。`),
      spreadRow("红利如何靠近 1∶1",redSummary+(split?`保持总额不变，两边各调整约 ${money(Math.round(split/2))}。仅用新钱，较少的${names[smaller]}还差 ${money(split)}。`:"")+
        (split&&rows.find(row=>row.key===smaller).side!=="add"?"较少一侧未通过全部补仓条件，不急着补齐。":"以上按当前金额估算，不要求一次完成。")),
      spreadRow("哪些钱还没到账",`过渡持仓 ${money(buckets.legacy)}。投顾${book.retain===null?"保留额待定":book.retain?"计划保留 1,000 元":"计划退出"}，黄金目标为零。其余按实际赎回进度更新。`),
      caption("复盘后在「更新持仓与目标」里修改起算日，再导出文件。"));
    position.append(h("div",{class:"portfolio"},chart,toReview),
      drawer("transition","过渡清单与回本口径",`${transition.length} 项 · 不计入可用现金`,
        h("div",{class:"logic"},transition.map(row=>spreadRow(row.name,money(Math.round(row.amount*100))+
          (row.key==="us"?(isNum(row.profit)?` · 持有盈亏 ${money(Math.round(row.profit*100))}`:" · 盈亏待核"):""))),
          amounts.us>0&&h("p",null,isNum(profit)?`美股合计持有盈亏 ${money(profit)}。`:"美股合计盈亏待核。",
            "逐只回本和合计回本可能不同。用持有盈亏核对自己的退出计划，先查赎回费、汇率和最新净值。"),
          h("p",null,"过渡资产不参与风格买入排序。实际到账后减少原持仓、增加现金，避免重复计算。"))));
  }

  function correlation(){
    const data=feed.pairs||[];
    const pairs=data.filter(pair=>fresh(pair.end,today) && pair.count>=60 && isNum(pair.value));
    const sorted=pairs.slice().sort((first,second)=>second.value-first.value);
    const best=sorted[0];
    const pairRow=pair=>h("div",{class:"cor-row"},h("b",null,names[pair.left]," × ",names[pair.right]),
      h("div",{class:"cor-axis"},h("i",{style:`left:${Math.min(50,50+pair.value*50)}%;width:${Math.abs(pair.value)*50}%;background:var(--${pair.value>=0?"hot":"cold"})`})),
      h("strong",{class:"num"},fx(pair.value,2)),caption(pair.count," 期 · ",pair.end));
    const choices=sorted.filter(pair=>pair===best||pair.left==="core"&&["star","bond"].includes(pair.right)||pair.left==="star"&&pair.right==="tech"||pair.left==="low"&&pair.right==="sp");
    return h("section",{id:"pairs"},h("h2",null,"持有几只，真的分散了吗？"),
      h("p",{class:"lede"},best?`有效样本中，${names[best.left]}和${names[best.right]}最同步，相关系数 ${fx(best.value,2)}。`:"近期可比数据不足。",
        "接近 1 时更容易同涨同跌，接近 0 表示线性关系较弱。"),
      h("div",{class:"panel correlations"},choices.map(pairRow),
        sorted.length>choices.length&&h("details",null,h("summary",null,"其余配对"),sorted.filter(pair=>!choices.includes(pair)).map(pairRow)),
        caption("比较最近 120 期内起止日期完全相同的基金日收益，至少匹配 60 期。基金净值可能滞后，相关性会变化，不能保证将来对冲风险。")));
  }

  function edit(){
    const state=book||empty(today);
    const input=(value,type="number")=>h("input",{type,value:value??"",autocomplete:"off",
      step:type==="number"?"0.01":null,max:type==="date"?today:null});
    const select=(options,value)=>h("select",null,Object.entries(options).map(([key,label])=>h("option",{value:key,selected:key===String(value)},label)));
    const field=(label,control)=>h("label",null,label,control);
    const grid=(...children)=>h("div",{class:"edit-grid"},children);
    const asOf=input(state.asOf,"date"),review=input(state.review,"date");
    const months=select({2:"每两个月",3:"每季度",6:"每半年",12:"每年"},state.months);
    const retain=select({"":"待定",0:"不保留",1000:"保留 1,000 元"},state.retain??"");
    const floor=input(state.floor);
    const goals=Object.entries(state.targets).map(([key,value])=>[key,input(value)]);
    const spDay=input(state.sp?.day,"date"),spPe=input(state.sp?.pe),spDy=input(state.sp?.dy);
    const refs=traded.slice(0,-1).map(key=>{
      const entry=state.reviews?.[key];
      return {key,source:input(entry?.source??"","text"),day:input(entry?.day,"date"),
        label:select({"":"未填","高估":"高估","中性":"中性","低估":"低估"},entry?.label??"")};
    });
    const balances=state.positions.map(row=>({...row,amount:input(row.amount),profit:row.key==="us"?input(row.profit):null}));
    const message=h("p",{role:"alert",class:"miss"});
    const dialog=h("dialog",{class:"editor","aria-labelledby":"edit-title"});
    const editor=h("form",{autocomplete:"off"},h("div",{class:"between"},h("h2",{id:"edit-title"},"本机持仓与复盘计划"),
      button("取消",()=>dialog.close())),
      caption("金额用元，目标用百分数。只填写实际持有的市值，已退出的项目填 0。"),
      grid(field("市值日期",asOf),field("上次复盘 / 起算日",review),field("复盘周期",months),field("投顾保留额",retain)),
      h("h3",null,"五类目标与现金底线 · 可留空"),
      grid(goals.map(([key,control])=>field(groups[key]+" %",control)),field("最低保留现金（元）",floor)),
      caption("填齐目标时合计须为 100%，现金须大于零。红利内部各半，进攻内部不设固定比例。"),
      h("h3",null,"持仓市值 · 元"),
      grid(balances.flatMap(row=>[field(row.name,row.amount),row.profit&&field(row.name+" · 持有盈亏",row.profit)])),
      h("h3",null,"标普中国A股大盘红利低波50 · 可选"),
      caption("自动读取历史估值。这里可填另一来源的滚动市盈率和过去一年股息率，只用于核对。"),
      grid(field("估值日期",spDay),field("市盈率（倍）",spPe),field("股息率 %",spDy)),
      h("details",null,h("summary",null,"机构或平台的估值判断 · 可选"),
        caption("只填同一指数的独立判断。五天内有效，发生分歧时暂停试算。随组合一起导出，保存在本机。"),
        refs.map(entry=>grid(field(names[entry.key]+" · 来源",entry.source),field("估值日",entry.day),field("判断",entry.label)))),
      h("div",{class:"apply"},message,h("button",{type:"submit",class:"desk-btn primary"},"在本页应用")));
    const read=control=>control.value===""?null:Number(control.value);
    editor.addEventListener("submit",event=>{
      event.preventDefault();
      try{
        const next=validate({version:1,asOf:asOf.value,review:review.value,months:read(months),floor:read(floor),retain:read(retain),
          reviews:Object.fromEntries(refs.filter(row=>row.source.value||row.day.value||row.label.value)
            .map(row=>[row.key,{source:row.source.value,day:row.day.value,label:row.label.value}])),
          targets:Object.fromEntries(goals.map(([key,control])=>[key,read(control)])),
          positions:balances.map(row=>({key:row.key,name:row.name,amount:read(row.amount),profit:row.profit?read(row.profit):null})),
          sp:spDay.value||spPe.value||spDy.value?{day:spDay.value,pe:read(spPe),dy:read(spDy)}:null},today);
        book=next;
        dialog.close();
        render();
        position.scrollIntoView();
      }catch(err){message.textContent=err.message;}
    });
    dialog.append(editor);
    dialog.addEventListener("close",()=>dialog.remove(),{once:true});
    document.body.append(dialog);
    dialog.showModal();
  }

  function save(){
    const blob=new Blob([JSON.stringify(book,null,2)],{type:"application/json"});
    const url=URL.createObjectURL(blob);
    const anchor=h("a",{href:url,download:`个人组合-${book.asOf}.json`});
    anchor.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  function render(){
    today=dayInChina();
    rate=fresh(treasury?.as_of,today)?view.get("cn10y_yield"):null;
    outdated=view.stale||view.data.demo||!fresh(marketDay,today)||Date.now()-Date.parse(view.data.generated_at)>36*36e5;
    macro=Rotation.market(view,today);
    if(outdated){macro.blocked=true;macro.caution=true;}
    const summary=book?summarize(book,today):null;
    const rows=traded.map(key=>observe(key,feed.assets?.[key],rate,today,book?.sp,macro,book?.reviews?.[key]));
    showHeading(rows,summary);
    styleList(rows,summary);
    portfolio(summary,rows);
    error.textContent="";
  }
  const picker=h("input",{type:"file",accept:".json,application/json",hidden:true,"aria-label":"选择本地组合文件"});
  picker.addEventListener("change",async()=>{
    const file=picker.files[0];
    if(!file) return;
    picker.value="";
    try{
      if(file.size>200000) throw new Error("文件过大，请选择本看板导出的 JSON。");
      book=validate(JSON.parse(await file.text()),today);
      render();
      position.scrollIntoView();
    }catch(err){
      error.textContent=err instanceof SyntaxError?"无法读取组合 JSON，请检查文件格式。":err.message;
      top.scrollIntoView();
    }
  });
  render();
  root.append(picker,top,fundamentalsPanel(view),strategyPanel(view),styles,position,correlation());
  function checkAge(){
    if(dayInChina()!==today || (!outdated&&Date.now()-Date.parse(view.data.generated_at)>36*36e5)){
      render();
      root.querySelector("#pairs").replaceWith(correlation());
    }
  }
  document.addEventListener("visibilitychange",checkAge);
  setInterval(checkAge,60000);
  return root;
}
