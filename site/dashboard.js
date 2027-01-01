"use strict";
const {funds,sign,pct,share,money}=Weekly;
const isNum=Number.isFinite;
function h(tag,attrs,...children){
  const el=document.createElement(tag);
  for(const [name,val] of Object.entries(attrs||{})){
    if(val==null||val===false) continue;
    if(name.startsWith("on")) el.addEventListener(name.slice(2),val);
    else el.setAttribute(name,val===true?"":val);
  }
  for(const child of children.flat(Infinity)){
    if(child!=null&&child!==false) el.append(child instanceof Node?child:String(child));
  }
  return el;
}
const sub=(...kids)=>h("p",{class:"sub"},...kids);
const currency=(v,decimals=1,unit="")=>isNum(v)?v.toFixed(decimals)+unit:"—";
const short=date=>Weekly.day(date)?date.slice(5).replace("-","/"):"—";
const link=(name,url)=>typeof url==="string"&&/^https?:\/\//i.test(url)?
  h("a",{href:url,target:"_blank",rel:"noopener noreferrer"},name," ↗"):h("span",null,name);
const button=(name,onclick,cls="")=>h("button",{type:"button",class:cls,onclick},name);
const delta=(n,text=pct(n))=>h("span",{class:n>0?"rise":n<0?"fall":"num"},text);
const head=(title,...kids)=>h("div",{class:"between"},h("h2",null,title),kids);
const note=(label,...kids)=>h("div",{class:"fact"},h("span",null,label),h("strong",null,kids));
function popup(title,...content){
  const dlg=h("dialog",{"aria-label":title},
    head(title,button("关闭",()=>dlg.close())),content);
  dlg.addEventListener("close",()=>dlg.remove(),{once:true});
  document.body.append(dlg);
  dlg.showModal();
}
function table(headers,rows){
  return h("div",{class:"scroll"},h("table",null,
    h("thead",null,h("tr",null,headers.map(label=>h("th",{scope:"col"},label)))),
    h("tbody",null,rows.map(row=>h("tr",null,row.map((value,i)=>h(i?"td":"th",i?null:{scope:"row"},value)))))));
}
function toggle(items,get,update,label){
  const el=h("div",{class:"switch",role:"group","aria-label":label});
  const refresh=()=>Array.from(el.children).forEach((btn,i)=>btn.setAttribute("aria-pressed",String(items[i][0]===get())));
  for(const [key,name] of items) el.append(button(name,()=>{update(key);refresh();}));
  refresh();
  return el;
}

function chart(view){
  const assets=view.levels;
  const el=h("section",{class:"chart","aria-label":"基金区间比较"});
  const options=Object.keys(funds).filter(key=>key!=="core"&&Weekly.history(assets[key]));
  let compare=options[0],period=120;
  const picker=h("select",{"aria-label":"与中证A500联接基金对比"},options.map(k=>h("option",{value:k},funds[k])));
  const controls=h("div"),legend=h("div",{class:"legend","aria-live":"off"}),plot=h("div",{class:"plot"});
  const caption=sub(),tip=h("div",{class:"cursor",hidden:true});
  const draw=()=>{
    const left=assets.core,right=assets[compare];
    const periods=[5,20,60,120].filter(n=>Weekly.series(left,right,n));
    if(!periods.includes(period)) period=periods.at(-1);
    const rows=period&&Weekly.series(left,right,period);
    controls.replaceChildren();
    legend.replaceChildren();
    plot.replaceChildren();
    caption.replaceChildren();
    if(!rows){
      plot.append(sub("缺少可比的基金净值，暂不连线。"));
      return;
    }
    controls.append(toggle(periods.map(p=>[p,p+"期"]),()=>period,p=>{period=p;renderLine();},"比较区间"));
    const renderLine=()=>{
      const data=Weekly.series(left,right,period);
      const legacy=Weekly.history(left).step===3;
      legend.replaceChildren();
      const dataLabel=h("span",{class:"cross-date"});
      const a=h("b"),b=h("b");
      legend.append(h("span",{class:"a-key"},"中证A500 ",a),h("span",{class:"b-key"},funds[compare]," ",b),dataLabel);
      const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
      const add=(tag,props,txt)=>{
        const child=document.createElementNS(svg.namespaceURI,tag);
        for(const [k,v] of Object.entries(props))child.setAttribute(k,v);
        if(txt!=null)child.textContent=txt;
        svg.append(child);
        return child;
      };
      plot.replaceChildren(svg,tip);
      const label=date=>legacy?date:short(date);
      let active=data.length-1;
      const select=(index,show=false)=>{
        active=index;
        const row=data[index];
        a.textContent=pct(row.left);
        b.textContent=pct(row.right);
        dataLabel.textContent=label(row.date);
        if(!legacy)caption.textContent="基金累计涨跌 · 共同净值日 · "+row.date;
        tip.hidden=!show;
        tip.style.left="calc(42px + (100% - 53px) * "+index/(data.length-1)+")";
      };
      function paint(){
        const w=plot.clientWidth,height=plot.clientHeight;
        if(w<100) return;
        svg.replaceChildren();
        svg.setAttribute("viewBox","0 0 "+w+" "+height);
        const all=data.flatMap(r=>[r.left,r.right]);
        const low=Math.min(...all),high=Math.max(...all);
        const range=Math.max(0.01,high-low);
        const unit=10**Math.floor(Math.log10(range/4));
        const tick=unit*[1,2,2.5,5,10].find(v=>v>=range/4/unit-1e-10);
        const min=Math.floor(low/tick),max=Math.max(min+1,Math.ceil(high/tick));
        const x=i=>42+(w-53)*i/(data.length-1);
        const y=v=>10+(height-36)*(max-v/tick)/(max-min);
        for(let n=min;n<=max;n++){
          add("line",{x1:42,x2:w-11,y1:y(n*tick),y2:y(n*tick),stroke:n===0?"var(--dim)":"var(--line)","stroke-dasharray":n===0?"4 3":"none"});
          add("text",{x:35,y:y(n*tick)+4,"text-anchor":"end"},+(n*tick).toFixed(3)+"%");
        }
        const steps=w<400?2:4;
        for(let i=0;i<=steps;i++){
          const j=Math.round(i*(data.length-1)/steps);
          add("text",{x:x(j),y:height-3,"text-anchor":!i?"start":i===steps?"end":"middle"},label(data[j].date));
        }
        for(const key of ["left","right"]){
          const color=key==="left"?"var(--teal)":"var(--violet)";
          const path=data.map((r,i)=>(i?"L":"M")+x(i).toFixed(2)+","+y(r[key]).toFixed(2)).join(" ");
          add("path",{d:path,stroke:color,"stroke-width":2.2,fill:"none","stroke-linejoin":"round","stroke-linecap":"round"});
          add("circle",{cx:x(data.length-1),cy:y(data.at(-1)[key]),r:3.3,fill:color,stroke:"var(--paper)"});
        }
      }
      select(active);
      paint();
      plot.onpointermove=e=>{
        const position=(e.clientX-plot.getBoundingClientRect().left-42)/(plot.clientWidth-53);
        select(Math.round(Math.min(1,Math.max(0,position))*(data.length-1)),true);
      };
      plot.onpointerleave=plot.onblur=()=>select(data.length-1);
      plot.onkeydown=e=>{
        if(!["ArrowLeft","ArrowRight","End","Home"].includes(e.key))return;
        e.preventDefault();
        select(e.key==="End"?data.length-1:e.key==="Home"?0:Math.min(data.length-1,Math.max(0,active+(e.key==="ArrowLeft"?-1:1))),true);
      };
      plot.tabIndex=0;
      plot.setAttribute("role","img");
      plot.setAttribute("aria-label","截至 "+data.at(-1).date+"，近 "+period+" 期，中证A500联接 "+pct(data.at(-1).left)+"，"+funds[compare]+" "+pct(data.at(-1).right));
      caption.replaceChildren("基金累计涨跌 · "+(legacy?"每 3 期取样 · ":"共同净值日 · ")+data.at(-1).date);
      resize?.disconnect();
      resize=new ResizeObserver(paint);
      resize.observe(plot);
    };
    renderLine();
  };
  let resize;
  picker.addEventListener("change",()=>{
    compare=picker.value;
    draw();
  });
  el.append(h("div",{class:"chart-top"},h("div",{class:"compare"},h("h2",null,"中证A500"),"对比",picker),controls),legend,plot,caption);
  el.release=()=>resize?.disconnect();
  draw();
  return el;
}

function brief(view,book,summary,rows){
  const p=Weekly.plan(view,book,summary,rows);
  const flow=Weekly.liquidity(view);
  const bond=rows.find(r=>r.group==="bond");
  const bondText={rally:"目标内继续持有，新钱暂不追涨。",rising:"停止追加，超配部分再分批转短债。",
    stabilized:"仅在低配时分批补，先留足现金。",hold:"维持原有配置，短期用钱留现金。"};
  const amount=summary&&summary.buckets.attack+summary.amounts.growth;
  const prop=summary&&share(amount,summary.total);
  const why=book?.pending&&summary.recent&&view.valid&&amount>0?
    "科技与成长基金占 "+prop+"。还有交易在途，先保留现金，暂缓追加这类基金。":p.reason;
  return h("article",{class:"plan"},
    h("div",{class:"between titlebar"},h("div",{class:"eyebrow"},h("i"),"每日参考"),button("判断依据 ›",()=>method(view),"text")),
    h("h1",null,p.title),h("p",{class:"reason"},why),
    view.valid&&p.facts&&h("p",{class:"evidence"},p.facts),
    view.valid&&!book&&h("button",{type:"button",class:"liquidity-line",onclick:()=>flowDetail(view)},
      h("strong",null,"流动性"),h("span",null,flow.reason+"，"+(flow.cap===0?"暂停新增":flow.cap===50?"可投额度上限减半":"不额外限额")),"›"),
    !book&&view.valid&&bond?.state&&h("p",{class:"evidence bond-line"},h("strong",null,bond.name+"　"),bondText[bond.state]),
    h("div",{class:"checkline"},h("strong",null,view.valid&&view.friday&&!book?"周五复盘":"下次复核"),h("span",null,p.check)));
}

function bondEvidence(view,row){
  const asset=view.levels.bond;
  if(!row.periods) return sub("基金净值日 ",asset?.nav_date||"待核"," · ",link("基金资料", "https://www.gffunds.com.cn/funds/?fundcode=003376"));
  const yieldText=v=>currency(v,4,"%");
  const bp=v=>sign(v,2," bp");
  const rates=row.periods.map(p=>[p.date,yieldText(p.y7),yieldText(p.y10)]);
  if(row.d20) rates.push(["近 5 期变化",...row.d5.map(bp)],["近 20 期变化",...row.d20.map(bp)]);
  return [
    h("h3",null,"广发中债 7–10 年国开债指数 A"),
    note("基金近 5 期 / 20 期涨跌",pct(row.gain5)+" / "+pct(row.gain20)),
    sub(link("003376 基金资料","https://www.gffunds.com.cn/funds/?fundcode=003376")," · ",link("净值来源",asset.nav_source)," · 截至 "+asset.nav_date),
    h("h3",null,"国开债到期收益率"),table(["净值日","7 年","10 年"],rates),
    sub(link("中债国开债收益率曲线",asset.curve_source)," · 1 bp 为 0.01 个百分点。按基金净值日期对齐，空值表示当期未核实。"),
    sub("收益率上行通常会压低债券价格。曲线利率和基金涨跌含义不同，长债也有回撤，不能替代应急现金。")
  ];
}

function flowDetail(view){
  const flow=Weekly.liquidity(view);
  const field=(id,label,text)=>note(button(label+" · "+short(view.metrics[id]?.as_of),()=>metricDialog(view,id),"text"),text);
  popup("流动性 · "+flow.label,
    h("p",null,flow.reason+"。"+(flow.cap===0?"暂不新增宽基和红利。":flow.cap===50?
      "符合条件的宽基、红利最多投入各自原额度的一半，已有停投条件继续生效。":"可按原额度复核，仍需满足估值和财报条件。")),
    field("shibor_on","隔夜 Shibor",currency(flow.overnight,3,"%")),
    field("ashare_turnover_vs_60d","全 A 成交额 · 5 日均值 / 60 日均值",currency(flow.ratio,2," 倍")),
    field("margin_5d_chg_yi","融资余额近 5 日变化",sign(view.margin,1," 亿元")),
    sub("点指标查看来源。市场缩量、融资余额下降、隔夜利率偏高分别反映交易活跃度、杠杆需求和银行间资金成本。"),
    h("p",null,"仅限制新增投入。资金面宽松也不能单独触发买入，样本 ETF 申赎只作背景。"),
    button("查看限额规则",()=>method(view),"text"));
}

function trendEvidence(line,income){
  if(!line) return sub("缺少同日 52 周区间或完整均线数据，不据此补仓。");
  const r=line.range,digits=income?3:2,dip=line.pullback;
  return [
    h("h3",null,income?"价格位置 · ETF "+line.code:"价格位置 · "+line.code),
    note("52 周收盘区间位置",currency(line.pos,1,"%")),
    h("div",{class:"price-range","aria-hidden":"true"},h("i",{style:"left:"+line.pos+"%"})),
    h("div",{class:"range-ends"},h("small",null,"低 "+currency(r.low,digits)),h("small",null,"收盘 "+currency(r.close,digits)),h("small",null,"高 "+currency(r.high,digits))),
    income&&dip&&[
      note("180 日均线 / 相对偏离",currency(dip.ma180,4)+" / "+pct(dip.bias180)),
      note("20 日均线 / 近 5 日涨跌",currency(dip.ma20,4)+" / "+pct(dip.change5)),
      sub(!dip.below?"价格尚未跌破 180 日线，不触发低位加投。":dip.stable?
        "已在 180 日线下，收盘不低于 20 日线，近 5 日未跌。还需核实股息率与其他条件。":
        "已在 180 日线下，尚未同时满足收盘不低于 20 日线、近 5 日不跌。")],
    note("相对 250 日均线",pct(line.bias)),
    note("60 日线 / 250 日线",currency(line.ma60,digits)+" / "+currency(line.year,digits)),
    sub(link(income?"前复权 ETF 收盘价":"指数收盘价",line.source)," · "+r.start+" 至 "+line.asOf+"，共 "+r.count+" 个交易日。区间最低为 0%，最高为 100%。"),
    income&&line.hot&&sub("恢复复核需同时满足位置低于 90%、年线偏离低于 15%，且当位置仍在 80% 以上时，偏离须低于 8%。")
  ];
}

function guidePanel(view,rows,book,summary){
  const peers=Weekly.guide(view,true);
  const income=rows.filter(r=>r.group==="income");
  function monthly(){
    const total=income.reduce((sum,r)=>sum+r.budget/2,0);
    const limit=summary&&summary.ready&&summary.recent&&summary.reserve!=null&&!book.pending&&summary.due?
      Math.max(0,Math.min(summary.spare,summary.targets.income-summary.buckets.income)):null;
    popup("红利低波 · 月度再平衡",
      h("p",null,total?"两只合计最多使用本月红利预算的 "+total+"%。先扣除本月已投，合计不超过红利目标缺口。":
        "两只本月都不追加，保留已有底仓，未用预算留在现金。"),
      book&&sub(limit==null?"先按首页个人计划核对持仓、在途交易、现金底线和复盘日。":
        "按本机目标缺口和可用现金，本次合计最多可补 "+money(total?limit:0)+" 元，仍受下方月预算限制。"),
      table(["品种","操作","占月预算","每千元示例"],income.map(r=>[r.name,r.action,r.budget/2+"%",r.budget*5+" 元"])),
      note("留作现金",100-total+"%"),
      h("h3",null,"什么时候可以多投"),
      h("p",null,"小额定投每只用月总预算的 25%。股息率至少 5%、价格同时低于 180 和 250 日线、52 周位置 ≤ 40%，确认止跌后可提高到 50%。股息率达到 5.5% 且高于十年国债至少 3.8 个百分点时，也可分批用到 50%。"),
      sub("两种情况都要通过利差、盈利、现金流和资金面检查。跌破 180 日线后，先等收盘不低于 20 日线且近 5 个交易日涨跌幅不为负。"),
      h("h3",null,"每月只用一次预算"),
      h("p",null,"两只默认各分一半。一只停投，另一只不接收闲置额度。先留足应急现金，再用闲钱补低配。已经达标或超配时不加。"),
      h("p",null,"若合计超配，先把新钱投向组合中其他低配项。只有到个人复盘日仍超出目标、且需要降低风险时，再分批处理超出部分。"),
      sub("页面不读取交易记录，请自行扣除当月已投金额。每天更新行情，每月只用一次预算。"),
      button("查看分档和复投条件",()=>method(view),"text"));
  }
  function detail(row){
    const steps=Weekly.instructions(row);
    const personal=book&&view.valid?Weekly.plan(view,book,summary,rows):null;
    popup(row.name+" · "+row.action,
      personal&&sub("个人计划优先 · "+personal.title+"。"+personal.check),
      row.line?.code==="515450"&&sub(link("南方标普红利低波50 ETF 联接 A · 008163","https://dataclouds.cninfo.com.cn/sjother2/fund/2026/20261027/16ece0902d318d7a1e4cef82a4c058f6.pdf#page=3"),
        " · 均线看目标 ETF 515450，场外持有表现看联接基金净值。"),
      h("p",null,row.reason),
      h("dl",{class:"trade-steps"},[["已有仓位",steps.held],["新增资金",steps.cash],["改变条件",steps.next]].map(
        ([label,detail])=>[h("dt",null,label),h("dd",null,detail)])),
      (row.tone==="risk"||row.state==="stabilized")&&sub("分批比例仅为示例，以目标缺口或超配额为基数。先留足现金，每次复核最多执行一批。"),
      row.group==="income"&&view.valid&&button("查看两只红利本月分配",monthly,"text"),
      (row.group==="income"||row.group==="core")&&[
        trendEvidence(row.line,row.group==="income"),
        view.valid&&button("流动性 · "+Weekly.liquidity(view).reason+" ›",()=>flowDetail(view),"text"),
        h("h3",null,row.group==="income"?"分红与现金流":"估值与盈利")],
      row.group==="bond"&&bondEvidence(view,row),
      isNum(row.spread)&&note("股息率减十年国债收益率",sign(row.spread,2," 个百分点")),
      row.note&&sub(row.note),
      row.details.map(item=>{
        const m=view.metrics[item.id];
        const cover=/权重覆盖([\d.]+)%/.exec(m?.raw_excerpt||"");
        return h("div",{class:"observation"},note(item.label,item.text),
          sub(m?.as_of||"日期待核",cover&&" · 样本权重 "+cover[1]+"%",m&&" · ",
            m&&button("原始口径 ›",()=>metricDialog(view,item.id),"text")));
      }),
      row.details.some(item=>item.id.endsWith("_dpn_yoy"))&&sub("扣非净利同比取样本加权中位数，现金流仅含非金融样本。两者均不代表指数整体。"),
      button("查看判断规则",()=>method(view),"text"));
  }
  function signal(row){
    const line=row.line,incomeRow=row.group==="income";
    const extra=line?(incomeRow?"52 周位置 "+currency(line.pos,1,"%")+" · 年线 "+sign(line.bias,1,"%"):"年线 "+sign(line.bias,1,"%")):"";
    return h("button",{type:"button",class:"signal "+row.group+" "+(row.tone||""),onclick:()=>detail(row)},
      h("span",null,row.name),h("small",{class:extra?"trend-set":null},h("span",null,row.summary),extra&&h("span",null,extra)),
      h("strong",null,row.action),h("i",{"aria-hidden":"true"},"›"));
  }
  return h("section",{class:"guide","aria-label":"分项参考"},
    head("分项参考",view.valid&&button("红利月度分配 ›",monthly,"text")),
    rows.map(signal),
    h("details",{class:"peers"},h("summary",null,"宽基对照 · 沪深300 / 中证500"),
      peers.map(signal),sub("同一份宽基预算，避免重复买入。PE 与各指数自身历史比较，A500 发布以来的样本较短。")),
    sub("年线为 250 日均线，PE、PB 为历史分位。点各行查看操作条件。"));
}

function portfolio(view,book,s,actions){
  const el=h("section",{id:"position",class:"panel side"});
  if(!book){
    const item=(name,id,unit)=>{
      const m=view.metrics[id],v=view.metric(id);
      return note(name+" · "+short(m?.as_of),delta(v,sign(v,1,unit)));
    };
    el.append(head("资金动向",button("流动性与额度 ›",()=>flowDetail(view),"text")),
      item("样本 ETF 近两周估算净申购","nt_flow_2w_yi"," 亿元"),
      item("融资余额近 5 日变化","margin_5d_chg_yi"," 亿元"),
      item("南向近 5 日净买入","southbound_5d_yi"," 亿港元"),
      sub("ETF 申赎按份额变化估算，无法确认国家队买卖。仅作观察。"));
    if(actions){
      el.append(h("div",{class:"load"},h("h2",null,"我的组合"),sub("导入持仓后查看占比与集中度，数据仅在本页处理。"),
        button("导入持仓",actions.load,"primary"),button("手工填写",actions.edit)));
    }else{
      const core=view.prices["000510"],star=view.prices["000688"];
      const a=core?.gain_20d_pct,b=star?.gain_20d_pct;
      const matched=Weekly.day(core?.as_of)&&core.as_of===star?.as_of&&isNum(a)&&isNum(b);
      el.append(h("div",{class:"load"},head("宽基与成长",sub("近 20 个交易日")),
        matched&&note("中证A500",delta(a)),matched&&note("科创50",delta(b)),
        sub(!matched?"缺少同日收盘数据，暂不比较。":a===b?"两个指数区间涨跌幅相同。":
          "科创50 "+(b>a?"领先":"落后")+"中证A500 "+Math.abs(b-a).toFixed(2)+" 个百分点。")));
    }
    return el;
  }
  const rows=Weekly.allocation(s);
  const items=book.positions.filter(row=>row.amount>0);
  const details=()=>{
    const goals=Object.entries(Rotation.groups).map(([k,name])=>[name,share(s.buckets[k],s.total),
      currency(book.targets[k],1,"%"),s.ready&&k!=="legacy"?money(s.buckets[k]-s.targets[k]):"—"]);
    const holdings=items.slice().sort((a,b)=>b.amount-a.amount).map(row=>[row.name,money(Math.round(row.amount*100)),
      share(Math.round(row.amount*100),s.total),isNum(row.profit)?money(row.profit*100):"—"]);
    const grouped=items.filter(row=>["star","tech","growth"].includes(row.key)).map(row=>row.name.replace(/^\d+\s*/,""));
    const corr=view.data.rotation?.pairs?.find(r=>r.left==="core"&&r.right==="star"&&r.count>=60);
    popup("持仓明细",sub("市值日期 "+book.asOf+" · 单位为元 · 空值表示未记录"),
      grouped.length>0&&h("p",null,"科技与成长合并统计了"+grouped.join("、")+"。按基金分类，不含宽基或投顾内的间接持股。"),
      corr&&h("p",null,"A500 与科创50联接基金日收益相关系数 "+currency(corr.value,2)+"，截至 "+corr.end+" 匹配 "+corr.count+" 期。相关性会变化。"),
      table(["资产","市值","占比","持仓收益"],holdings),
      h("h3",null,"对照个人目标"),sub("沿用持仓文件分组。进攻含科创50、恒生科技。过渡持仓含创业板、TMT、投顾等。差额为市值减目标金额。"),
      table(["分类","实际","目标","差额（元）"],goals),
      sub("目标基数 "+money(s.base)+" 元，扣除计划保留的投顾。现金底线 "+(s.reserve==null?"未设":money(s.reserve)+" 元")+"。"),
      sub("复盘日 "+s.next+"。仅按已确认市值统计，到账前不重复计入现金。"));
  };
  el.append(head("我的组合",button("持仓明细 ›",details,"text")),
    h("div",{class:"total"},h("span",null,"¥ "+money(s.total)),h("small",null,"截至 "+short(book.asOf))),
    h("div",{class:"stack","aria-hidden":"true"},rows.map(([,amount,color])=>h("i",{style:"width:"+100*amount/s.total+"%;background:"+color}))),
    h("div",{class:"weights"},rows.map(([name,amount,color])=>h("div",null,
      h("i",{style:"background:"+color}),h("span",null,name),h("b",null,share(amount,s.total))))),
    sub("现金 "+money(s.amounts.cash,0)+" 元 · "+(s.reserve==null?"现金底线未设":"储备线 "+money(s.reserve,0)+" 元")+(s.recent?"":" · 持仓已超过 7 天")),
    h("div",{class:"actions"},button("编辑持仓",actions.edit),button("导出 JSON",actions.save),button("清除本页持仓",actions.clear,"text")));
  return el;
}

const labels={
  nt_flow_2w_yi:"样本 ETF 估算净申购 · 近两周",margin_5d_chg_yi:"融资余额变化 · 近 5 日",
  margin_prior5_yi:"融资余额变化 · 前 5 日",southbound_5d_yi:"南向净买入 · 近 5 日",
  southbound_20d_yi:"南向净买入 · 近 20 日",sw1_tmt_5d_share:"科技行业成交占比 · 近 5 日",
  corp_rev_yoy_med:"营收同比中位数",corp_dpn_yoy_med:"扣非净利同比中位数",corp_dpn_pos_ratio:"扣非净利正增长占比",
  corp_ocf_np_ratio:"经营现金流 / 归母净利",corp_fcf_np_ratio:"自由现金流 / 归母净利",corp_ar_yoy_med:"应收账款同比中位数"
};
const capital=Object.keys(labels).slice(0,6),earnings=Object.keys(labels).slice(6);
function metricDialog(view,initial=""){
  const search=h("input",{type:"search",placeholder:"搜索指标名称或来源","aria-label":"搜索指标"});
  const list=h("div",{class:"sources"});
  function show(){
    const key=search.value.trim().toLowerCase();
    const exact=Object.hasOwn(view.metrics,key);
    const items=Object.values(view.metrics).filter(m=>!/(评分|打分|得分|买入分|卖出分)/.test(m.name)&&
      (exact?m.id===key:key==="资金"?capital.includes(m.id):[m.id,m.name,m.source_name,labels[m.id]].join(" ").toLowerCase().includes(key)));
    list.replaceChildren(...items.map(m=>{
      const valid=isNum(view.metric(m.id));
      const coverage=/权重覆盖([\d.]+)%/.exec(m.raw_excerpt||"");
      const readable=str=>str&&!/(打分|评分|加分|减分|扣分|计分|得分|满分|分值|[0-9]分[，。； ])/u.test(str);
      return h("details",{open:items.length===1},h("summary",null,labels[m.id]||m.name,"　",valid?m.formatted:"待核"),
        sub(m.as_of||"未注明日期"," · ",link(m.source_name||"数据来源",m.source_url)),
        coverage&&Number(coverage[1])<100&&sub("样本覆盖指数权重 "+coverage[1]+"%，仅代表部分成分股。"),
        readable(m.formula)&&h("p",null,m.formula),
        readable(m.raw_excerpt)&&h("p",null,m.raw_excerpt),
        !valid&&sub("缺失、缓存或日期异常的读数不参与当日判断。"));
    }));
    if(!items.length) list.append(sub("没有匹配的指标。"));
  }
  search.value=initial;
  search.addEventListener("input",show);
  show();
  popup("数据与口径",search,list);
}
function fundDetail(view,key){
  const x=view.levels[key]||{};
  const corr=(view.data.rotation?.pairs||[]).filter(p=>[p.left,p.right].includes(key)&&p.count>=60&&isNum(p.value));
  popup(funds[key],sub(link("基金 "+(x.code||""),x.nav_source)," · 净值日 ",x.nav_date||"—"),
    note("近 5 期",delta(x.gain_5)),note("近 20 期",delta(x.gain)),note("距近 120 期高点",delta(x.drawdown)),
    sub("用日涨跌幅复合计算。距高点按期末对区间最高累计净值计算，最大回撤另需比较所有历史峰谷。"),
    key==="bond"&&bondEvidence(view,Weekly.guide(view).find(r=>r.group==="bond")),
    key!=="bond"&&!x.valuation_date&&sub("补充估值源暂缺，主要指标见首页分项参考。"),
    key!=="bond"&&x.valuation_date&&[h("h3",null,"跟踪指数估值 · 补充口径"),sub(link("估值来源",x.source)," · ",x.valuation_date),
      note("市盈率",currency(x.pe,2," 倍")),note("市净率",currency(x.pb,2," 倍")),note("股息率",currency(x.dy,2,"%"))],
    corr.length>0&&[h("h3",null,"日收益相关性"),table(["对照基金","相关系数","匹配期数","截至"],corr.map(p=>
      [funds[p.left===key?p.right:p.left],currency(p.value,2),p.count,p.end])),
      sub("只比较起止日期相同的区间，至少 60 期。历史相关性会变化。")]);
}
function market(view){
  const pane=h("div",{class:"readings"});
  let selected="fund";
  const choose=key=>{
    selected=key;
    if(key==="fund"){
      const rows=Object.entries(funds).map(([key,label])=>{
        const x=view.levels[key]||{};
        return [button(label,()=>fundDetail(view,key),"text"),delta(x.gain_5),delta(x.gain),delta(x.drawdown),short(x.nav_date)];
      });
      pane.replaceChildren(table(["联接 / 指数基金","近 5 期","近 20 期","距高点","净值日"],rows),
        sub("距高点取近 120 期。点基金名看估值、相关性和来源。"));
    }else if(key==="index"){
      const indexRow=r=>[link(r.name,r.source_url),delta(r.change_pct),delta(r.gain_20d_pct),delta(r.gain_60d_pct),short(r.as_of)];
      const shortlist=["000510","000688","399006","HSTECH","SPX","NDX"].map(k=>view.prices[k]).filter(Boolean);
      const all=Object.values(view.prices).map(r=>[link(r.name,r.source_url),currency(r.price,2),delta(r.gain_20d_pct),delta(r.gain_60d_pct),short(r.as_of)]);
      pane.replaceChildren(table(["指数 / ETF","当日","20 日","60 日","收盘日"],shortlist.map(indexRow)),
        h("details",null,h("summary",null,"全部行情及收盘点位"),table(["名称","收盘","20 日","60 日","截至"],all)),sub("按各市场本币收盘价计算，交易日可能不同。"));
    }else{
      const capitalTab=key==="flow";
      const ids=capitalTab?capital:earnings;
      const rows=ids.map(id=>{
        const m=view.metrics[id],val=view.metric(id);
        const text=!isNum(val)?"—":id==="nt_flow_2w_yi"?sign(val,1," 亿元"):m.formatted;
        return [button(labels[id],()=>metricDialog(view,id),"text"),capitalTab&&id!=="sw1_tmt_5d_share"?delta(val,text):text,
          capitalTab?short(m?.as_of):m?.as_of||"—"];
      });
      pane.replaceChildren(table(["指标","读数",capitalTab?"截至":"报告期"],rows),
        sub(capitalTab?"各项周期不同，不能相加。ETF 份额变化不能识别买卖方。":
        (view.data.fundamentals?.source_name||"非金融企业样本")+"。仅代表样本。"));
      if(capitalTab&&(view.data.etf_flows||[]).length) pane.append(h("details",null,h("summary",null,"样本 ETF 明细（亿元）"),
        table(["基金","近两周","近四周","截至"],view.data.etf_flows.map(r=>[link(r.name,r.source_url),sign(r.flow_2w_yi,2),sign(r.flow_4w_yi,2),short(r.latest_date)]))));
    }
  };
  choose(selected);
  const tabs=toggle([["fund","基金"],["index","指数"],["flow","资金"],["earnings","财报"]],()=>selected,choose,"市场数据类型");
  return h("section",{id:"market",class:"panel"},head("市场数据",tabs),pane);
}
function method(view){
  const offline=Boolean(document.querySelector("#snapshot"));
  popup("判断依据",h("h3",null,"底仓与机动仓"),
    h("p",null,"先留足现金。每天看数据，周五核对偏离，红利每月按预算补低配。价格高先停新增，不据此清仓。"),
    offline&&h("p",null,"持仓超过 7 天，先更新数据。有在途交易先核对到账金额。现金低于已设储备时，优先补足储备。"),
    h("h3",null,"价格位置 · 宽基与红利"),
    h("p",null,"52 周位置按（最新收盘 − 最低收盘）÷（最高收盘 − 最低收盘）计算。年线偏离为收盘价相对最近 250 个交易日平均收盘价的涨跌幅。"),
    h("p",null,"位置 ≥ 90%、年线偏离 ≥ 15%，或位置 ≥ 80% 且偏离 ≥ 8%，任一成立即停加。位置 ≥ 70%、偏离 ≥ 8% 或同时跌破 60 日线和年线，最多用一半额度。红利低位企稳时可解除后一项限制。"),
    h("h3",null,"宽基 · 先看 PE 再看走势"),
    h("p",null,"PE 分位低于 40%，同季样本扣非利润不降且经营现金流覆盖净利，才考虑新增。20% 起或价格在年线上方，最多半份。40% 起只持有，60% 起停加，达到 80% 且利润下降才减超配机动仓。"),
    sub("A500 自 2024 年 9 月发布，样本较短。沪深300 PE 分位达到 80% 或缺失时，A500 最多投半份。"),
    h("h3",null,"红利低波 · 股息率与国债利差"),
    h("p",null,"每只最多占月度红利总预算的 50%。股息率不足 4.5%、高于十年国债不到 2.8 个百分点、同季财报不齐或样本扣非利润下降，均不新增。跌破 180 日线后，等收盘不低于 20 日线且近 5 日不跌再复核。"),
    h("p",null,"通常每只小额投 25%。股息率 ≥ 5% 且价格低于 180 日线和年线、52 周位置 ≤ 40%、短线企稳，可提高到 50%。另一种可投 50% 的情形是股息率 ≥ 5.5% 且利差 ≥ 3.8 个百分点。均须通过停投与限额条件。"),
    sub("非金融样本经营现金流低于净利时最多投半份。红利低波100 自身五年 PE 分位达到 80% 或待核时也只投半份，南方红利50 不套用这项数据。多重限制取最严的一项。"),
    h("h3",null,"流动性 · 只收紧新增预算"),
    h("p",null,"隔夜 Shibor ≥ 2.15%、全 A 近 5 日与 60 日均成交额之比低于 0.8、融资余额近 5 日下降，任一成立或缺一项时最多半份。利率偏高且另有一项恶化，或缺两项时暂停新增。ETF 申赎不单独决定仓位。"),
    h("h3",null,"成长 · 防止估值透支"),
    h("p",null,"科创和创业板看三项。PE 分位达到 80%、样本扣非利润下降、成交拥挤。满足两项才分批减机动仓。PE 分位低于 20% 且 PB 分位达到 80% 时，警惕盈利高点。"),
    sub("拥挤要求同日全 A 五日均量分位达到 80%，且 TMT 五日成交占比超过 40%。恒科仅看估值。纳指与其他科技仓合并检查集中度。"),
    h("h3",null,"7–10 年国开债 · 先看利率，再看净值"),
    h("p",null,"对照 003376 的净值日期。7 年和 10 年国开债收益率近 20 期均下行至少 5 个基点且基金上涨，持有不追。"),
    h("p",null,"若两端近 20 期均上行至少 10 个基点，近 5 期仍均上行且基金下跌，只减超配部分。近 5 期均不再上行且基金不跌，才考虑补低配。其他情况维持原配置。"),
    sub("利率观察线与分批比例均为复盘示例，未做收益回测。曲线缺项或净值日未对齐时，暂停债券判断。"),
    h("h3",null,"数据有效期"),
    h("p",null,"生成日或 A500 行情超过 7 天暂停判断。市场读数最多落后收盘 3 天，财报期末距收盘最多 190 天。南方红利50 用披露持仓估算，休市沿用最近收盘。"),
    sub("阈值用于复盘，尚未验证预测能力。缺失项不按零计算。"),
    button("查看原始指标",()=>metricDialog(view)));
}
function bindTheme(){
  const root=document.documentElement;
  root.dataset.theme=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";
  try{ const mode=localStorage.getItem("desk-theme"); if(["light","dark"].includes(mode)) root.dataset.theme=mode; }catch{}
  document.querySelector("#theme").onclick=()=>{
    const mode=root.dataset.theme|| (matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light");
    root.dataset.theme=mode==="dark"?"light":"dark";
    try{localStorage.setItem("desk-theme",root.dataset.theme);}catch{}
  };
}
async function main(){
  bindTheme();
  const app=document.querySelector("#app");
  const embedded=document.querySelector("#snapshot");
  const personal=embedded&&document.querySelector("#local-book");
  const picker=h("input",{type:"file",accept:"application/json,.json",hidden:true});
  const notice=h("p",{class:"error",role:"alert"});
  let book=null,data,currentChart,today;
  const actions={
    load:()=>picker.click(),
    edit:()=>editPortfolio(book,apply),
    save:()=>{
      const url=URL.createObjectURL(new Blob([JSON.stringify(book,null,2)],{type:"application/json"}));
      h("a",{href:url,download:"个人组合-"+book.asOf+".json"}).click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
    },
    clear:()=>apply(null)
  };
  function render(){
    today=Rotation.dayInChina();
    const view=Weekly.read(data,today),s=book&&Rotation.summarize(book,today);
    currentChart?.release();
    currentChart=chart(view);
    const rows=Weekly.guide(view);
    const context=embedded?(book?"持仓 "+book.asOf:"未导入持仓"):"每日 20:30 更新 · 周五复盘";
    const footer=h("footer",null,h("span",null,"生成于 "+(view.published||"日期待核")+" · 仅供复盘，不连接交易账户"),

      button("全部指标与来源",()=>metricDialog(view),"text"));
    app.replaceChildren(...(embedded?[picker]:[]),notice,
      h("div",{id:"overview",class:"meta"},h("span",null,view.valid&&view.close<today?"沿用 ":"A 股 ",h("b",null,view.close||"待核")," 收盘",
        !view.valid&&h("strong",{class:"alert"},data.demo?"演示":"待更新")),
        h("span",null,context)),
      h("div",{class:"hero"},brief(view,book,s,rows),guidePanel(view,rows,book,s)),
      h("div",{class:"columns"},portfolio(view,book,s,embedded?actions:null),market(view)),
      h("details",{class:"panel comparison"},h("summary",null,"基金走势对比"),currentChart),footer);
  }
  function apply(next){
    book=next;
    notice.textContent="";
    render();
  }
  function fail(err){
    notice.textContent=err instanceof SyntaxError?"文件格式有误，请导入组合 JSON。":err.message;
    notice.scrollIntoView({block:"nearest"});
  }
  picker.addEventListener("change",async()=>{
    const file=picker.files[0];picker.value="";
    if(!file)return;
    try{
      if(file.size>200000)throw Error("文件过大，请选择组合 JSON。");
      apply(Rotation.validate(JSON.parse(await file.text()),Rotation.dayInChina()));
    }catch(err){fail(err);}
  });
  try{
    if(embedded) data=JSON.parse(embedded.textContent);
    else {
      const url=new URLSearchParams(location.search).has("demo")?"demo/latest.json":"data/latest.json";
      const res=await fetch(url,{cache:"no-store"});
      if(!res.ok)throw Error("HTTP "+res.status);
      data=await res.json();
    }
    if(data?.schema!==1)throw Error("数据格式异常");
    if(personal){
      try{book=Rotation.validate(JSON.parse(personal.textContent),Rotation.dayInChina());}
      catch{notice.textContent="本机持仓未通过校验，请重新导入。";}
    }
    render();
    if(embedded){
      document.querySelector('nav a[href="#position"]').textContent="我的组合";
      document.querySelector(".tools").append(button("导入持仓",actions.load));
    }
    document.addEventListener("visibilitychange",()=>{
      if(!document.hidden&&today!==Rotation.dayInChina())render();
    });
    if(["#position","#market"].includes(location.hash)) document.querySelector(location.hash).scrollIntoView();
    if(["#fundamentals","#audit"].includes(location.hash))metricDialog(Weekly.read(data,today),location.hash==="#audit"?"":"corp_");
    if(location.hash==="#strategy")method(Weekly.read(data,today));
  }catch(err){
    console.error(err);
    app.replaceChildren(h("p",{role:"alert",class:"empty"},"每日参考未能载入。请检查公开数据，或打开单文件离线版。",button("重试",()=>location.reload())));
  }
}
main();
