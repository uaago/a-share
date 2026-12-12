"use strict";

function rotationDesk(view){
  const {names,groups,sectors,traded,empty,validate,summarize,observe,plan,fresh,dayInChina}=Rotation;
  let today=dayInChina();
  const feed=view.data.rotation||{};
  const treasury=view.metrics.cn10y_yield;
  let rate;
  const marketDay=view.data.indices.find(row=>row.code==="000300")?.as_of;
  let outdated;
  const macro={caution:view.alerts.length>0 || view.checks?.defensive===true};
  const money=cents=>(cents/100).toLocaleString("zh-CN",{minimumFractionDigits:2,maximumFractionDigits:2})+" 元";
  const root=h("div",{class:"wrap desk"});
  const top=h("div",{id:"overview"}),styles=h("section",{id:"styles"}),position=h("section",{id:"position"});
  const button=(name,onclick,primary=false)=>h("button",{type:"button",class:"desk-btn"+(primary?" primary":""),onclick},name);
  const caption=(...text)=>h("div",{class:"small muted"},...text);
  const error=h("p",{class:"miss",role:"alert"});
  let book=null;

  function showHeading(rows,summary){
    const research=rows.filter(row=>row.side==="add").map(row=>names[row.key]);
    const trim=rows.filter(row=>row.side==="trim").map(row=>names[row.key]);
    const action=summary?plan(summary,rows,macro):null;
    const message=outdated?"市场数据待更新，下面只回看历史读数。":
      [research.length?research.join("、")+"符合低估和回落条件，列入观察。":"暂无同时满足低估和回落条件的品种。",
      trim.length?trim.join("、")+"偏贵且涨得快，核对是否超配。":"暂无同时偏贵和涨得过快的品种。"].join("");
    const heroTitle=action?.title||(outdated?"等市场数据更新":research.length?"先看"+research[0]+"，不急着加":trim.length?"检查超配，分步处理":"先持有，等好价格");
    const gauge=rows.slice(0,2).map(row=>{
      const valid=isNum(row.rank)&&fresh(row.valuation_date,today);
      return h("div",{class:"gauge"},h("div",{class:"between"},h("b",null,names[row.key]),
        h("strong",null,valid?`第 ${fx(row.rank,1)} 分位`:"待更新")),
        h("div",{class:"ruler"},valid&&h("i",{style:`left:${row.rank}%`})));
    });
    const why=macro.blocked?"暂停试算":macro.caution?"暂缓新增权益":"未触发额外警戒";
    const risk=riskTriggers(view);
    const warning=outdated?"请核对行情日期。":view.missing.length?
      view.missing.join("、")+"待核实。单项估值仍可观察，暂不计算调整金额。":
      risk.length?risk.slice(0,2).join("。")+"。":macro.caution?"原框架提示防御，先核对资金和盈利。":"先查盈利能否兑现、股息能否持续，政策表态不触发买卖。";
    top.replaceChildren(
      h("div",{class:"dateline"},h("span",null,h("strong",null,"A股与港股 · 每日观察"),"　沪深300行情 ",marketDay||"待核对"),
        h("span",null,fmtTime(view.data.generated_at)," 生成 · 每天 20:30 启动更新")),
      h("div",{class:"hero-grid"},h("div",{class:"lead"},
        h("span",{class:"flag"+(macro.caution||macro.blocked?" caution":"")},summary?
          summary.due?"已到复盘日":`下次复盘 ${summary.next}`:"公开行情 · 未载入持仓"),
        h("h1",{class:"verdict"},heroTitle),h("p",{class:"reason"},message),
        action&&h("p",{class:"advice"},action.gap!=null&&h("b",null,"现金缺口 ",money(action.gap),"。"),
          action.pick&&h("b",null,`${action.pick.action}仓试算上限 ${money(action.pick.size)}。`),action.note),
        h("div",{class:"tools"},button(book?"更换本地文件":"导入本地持仓",()=>picker.click(),true),
          h("a",{href:book?"#position":"#styles"},book?"查看我的组合 ↓":"看各类价格 ↓")),error),
        h("div",{class:"price-board"},h("div",{class:"between"},h("h3",null,"科技跌了，便宜了吗？"),h("small",null,"近三年市盈率")),
          gauge,h("div",{class:"between ruler-key"},"较低  0–20",h("span",null,"中间"),"80–100  较高"),
          h("p",null,"越靠左，当前市盈率在它自己的历史中越低。企业盈利变差时，即使价格大跌，估值也可能依然高。"))),
      h("div",{class:"macro-note"},h("strong",null,why),h("span",null,warning,
        !outdated&&isNum(view.get("pmi_mfg"))&&" 制造业采购经理指数 "+fx(view.get("pmi_mfg"))+"，"+(view.checks.verified?"景气检查通过，仍需核对企业回款。":"景气改善尚待确认。")),
        h("a",{href:"#macro-checks"},"宏观依据 ↘")));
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
    const assetRows=rows.map(row=>{
      const group=sectors[row.key];
      const valid=fresh(row.valuation_date,today);
      const fact=group==="attack"?`市盈率 ${fx(row.pe,2)} 倍 · 第 ${fx(row.rank)} 分位`:
        group==="bond"?"利率升高时，债券价格可能下跌":
        row.pe?`市盈率 ${fx(row.pe,2)} 倍 · 股息率 ${pct(row.dy)}`:"缺少可核验的指数估值";
      const detail=group==="bond"?"独立于现金储备":group==="attack"?`近三年 · ${row.samples||0} 个样本`:
        isNum(row.spread)?`${group==="income"?"股息率":"盈利收益率"}比国债高 ${fx(row.spread,2)} 个百分点`:
        row.key==="sp"?"可在组合编辑中补录":"待核对国债利率";
      const source=row.key==="sp"?link("指数说明","https://www.spglobal.com/spdji/zh/education/article/talkingpoints-finding-resilience-amid-uncertainty-a-low-volatility-high-dividend-approach-for-the-a-share-market/"):
        row.source&&link("估值来源",row.source);
      const mark=row.zone==="低估区"?"ok":row.zone==="高估区"?"wait":"";
      return h("div",{class:"style-row"},
        h("div",{class:"fund-name"},h("b",null,names[row.key]),caption(groups[group]," · ",link(row.code||"基金净值",row.nav_source)),
          summary&&h("div",{class:"held"},money(summary.amounts[row.key]),caption("占组合 ",pct(100*summary.amounts[row.key]/summary.total)))),
        h("div",{class:"fund-value"},h("span",null,fact),caption(detail),
          group!=="bond"&&caption(source,row.manual?" · 手填 ":" · ",row.valuation_date||"待补",row.valuation_date&&!valid?" 已过期":"")),
        h("div",{class:"curve"},spark(row),caption(row.nav_date||"日期待核",!row.navOK&&" · 待更新")),
        h("div",{class:"fund-change"},h("b",{class:"num"},isNum(row.drawdown)?pct(row.drawdown):"—"),caption("近20期 ",sg(row.gain,2,"%"))),
        h("div",{class:"fund-call"},h("span",{class:"status "+mark},row.zone),
          h("p",null,outdated?"历史读数，暂不作判断。":row.why)));
    });
    styles.replaceChildren(h("div",{class:"head"},h("h2",null,"哪一类值得等？"),h("a",{href:"#rules"},"查看判断条件 ↘")),
      h("p",{class:"lede"},"低估时等回落，合理时持有，高估又过热时只看超配的部分。各类用自己的尺度判断。"),
      h("div",{class:"style-list panel"},h("div",{class:"style-row headings"},
        ["方向 / 基金","现在的价格","近120期走势","距区间高点","复盘时怎么做"].map(title=>h("span",null,title))),assetRows),
      caption(book&&"持仓金额取自 "+book.asOf+" 的本机快照，不随行情自动变化。","走势按人民币基金公布的日涨幅连乘，每三期取一点，分图纵轴不同。指数估值与基金净值各按标示日期更新。"),
      drawer("rules","判断条件与局限","研究假设，可展开核对",
        h("div",{class:"logic"},
          h("p",null,h("b",null,"科创50与恒生科技　"),"各自比较蛋卷基金近三年的市盈率，历史中不高于当前值的比例 ≤20% 算低，≥80% 算高。至少 100 个有效样本且首尾跨 900 天。还要查盈利和现金流，盈利接近零时市盈率容易失真。"),
          h("p",null,h("b",null,"中证A500　"),"用 100 除以中证市盈率2，再减去十年期国债收益率。差值 ≥5 个百分点算低，≤2.5 算高。当前国债收益率 ",pct(rate),"。差值不能当作未来超额收益。"),
          h("p",null,h("b",null,"两只红利　"),"市盈率 ≤12 倍且股息率比国债高至少 3 个百分点，才算低估。市盈率 ≥16 倍且差值不超过 2 个百分点，才算高估。红利低波100用中证股息率2和市盈率2，标普红利低波50需核对本指数，不能借用另一只的数据。"),
          h("p",null,h("b",null,"分批的条件　"),"低估且距近120期高点回落至少 8%，才列入补仓观察。高估且近20期涨幅至少 8%，才复核减仓。涨幅只是情绪热度的近似指标。中间区包括条件不一致的情况。日期超过 5 天、缺项或样本不足时暂停相关判断。"),
          h("p",null,h("b",null,"低频复盘　"),"到期、持仓在 7 天内、目标和储备已设才试算。以组合的 2 个百分点为偏差门槛，先看超配，再看低配，缺口大者优先。每次只展示一项，最多调整偏差的三分之一。国开债只看权重和净值时效。宏观警戒暂停新增权益，低估也不能突破现金线。"),
          h("p",null,"这些门槛用于整理研究问题，未经完整历史回测。不包含交易费用、赎回到账时间和税费，也不自动下单。"))));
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
        (split&&rows.find(row=>row.key===smaller).side!=="add"?"较少一侧未满足低估与回落条件，不急着补齐。":"以上按当前金额估算，不要求一次完成。")),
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
      caption("仅录入该指数同日的滚动市盈率和过去一年股息率，无法核实请整组留空。"),
      grid(field("估值日期",spDay),field("市盈率（倍）",spPe),field("股息率 %",spDy)),
      h("div",{class:"apply"},message,h("button",{type:"submit",class:"desk-btn primary"},"在本页应用")));
    const read=control=>control.value===""?null:Number(control.value);
    editor.addEventListener("submit",event=>{
      event.preventDefault();
      try{
        const next=validate({version:1,asOf:asOf.value,review:review.value,months:read(months),floor:read(floor),retain:read(retain),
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
    macro.blocked=view.blocked||outdated;
    const summary=book?summarize(book,today):null;
    const rows=traded.map(key=>observe(key,feed.assets?.[key],rate,today,book?.sp));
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
  root.append(picker,top,styles,position,correlation());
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
