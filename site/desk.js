"use strict";

// This page reads measurements only. A saved portfolio never alters the public feed.
const Weekly = (() => {
  const numeric = Number.isFinite;
  const funds = {core:"中证A500",star:"科创50",tech:"恒生科技",low:"红利低波100",sp:"南方红利50",bond:"7–10年国开债"};
  const day = value => typeof value==="string" && /^\d{4}-\d{2}-\d{2}$/.test(value) &&
    numeric(Date.parse(value)) && new Date(value).toISOString().slice(0,10)===value;
  const recent = (date,today,limit=7) => day(date)&&date<=today&&Date.parse(today)-Date.parse(date)<=limit*86400000;
  const sign = (value,places=1,unit="") => numeric(value)?(value>0?"+":"")+value.toFixed(places)+unit:"—";
  const pct = value => sign(value,2,"%");
  const share = (amount,total) => numeric(amount)&&total>0?(amount*100/total).toFixed(1)+"%":"—";
  const money = (cents,digits=2) => numeric(cents)?(cents/100).toLocaleString("zh-CN",{
    minimumFractionDigits:digits,maximumFractionDigits:digits}):"—";

  function read(data,today){
    const prices = Object.fromEntries((data.indices||[]).map(x=>[x.code,x]));
    const metrics = Object.fromEntries((data.metrics||[]).map(x=>[x.id,x]));
    const close = prices["000510"]?.as_of;
    const stamp = Date.parse(data.generated_at);
    const published = numeric(stamp)?new Date(stamp+28800000).toISOString().slice(0,10):null;
    const valid = !data.demo && recent(published,today) && recent(close,today) && close<=published;
    const metric = id => {
      const m = metrics[id];
      return m?.status==="live"&&numeric(m.value)&&day(m.as_of)&&m.as_of<=today ? m.value : null;
    };
    const available = id => valid&&recent(metrics[id]?.as_of,today)&&recent(metrics[id]?.as_of,close,3)?metric(id):null;
    const flow = available("nt_flow_2w_yi"), margin = available("margin_5d_chg_yi");
    const levels = data.rotation?.assets||{};
    const friday=day(today)&&new Date(today).getUTCDay()===5;
    return {data,today,prices,metrics,close,published,valid,metric,available,levels,flow,margin,friday};
  }

  function trend(view,code){
    const p=view.prices[code],r=p?.range_52w;
    if(!view.valid||p?.as_of!==view.close||!r||!recent(r.start,view.close,364)||recent(r.start,view.close,345)||
        !Number.isInteger(r.count)||r.count<200||!(r.low>0&&r.high>r.low&&r.close>=r.low&&r.close<=r.high)||
        ![r.low,r.high,r.close,r.position_pct,p.ma250,p.bias_ma250_pct,p.ma60].every(numeric)||
        p.ma250<=0||p.ma60<=0||Math.abs((r.close-r.low)*100/(r.high-r.low)-r.position_pct)>.02||
        Math.abs((r.close/p.ma250-1)*100-p.bias_ma250_pct)>.02) return null;
    const pos=r.position_pct,bias=p.bias_ma250_pct;
    const hot=pos>=90||bias>=15||(pos>=80&&bias>=8);
    const pullback=[p.ma180,p.ma20,p.close_5d_ago].every(x=>numeric(x)&&x>0)?{
      ma180:p.ma180,ma20:p.ma20,bias180:(r.close/p.ma180-1)*100,
      below:r.close<p.ma180,change5:(r.close/p.close_5d_ago-1)*100,
      stable:r.close>=p.ma20&&r.close>=p.close_5d_ago
    }:null;
    return {code,range:r,pos,bias,year:p.ma250,ma60:p.ma60,asOf:p.as_of,source:p.api_url,
      hot,warm:pos>=70||bias>=8,weak:r.close<p.ma60&&bias<0,pullback};
  }

  function liquidity(view){
    const rate=view.available("shibor_on"),volume=view.available("ashare_turnover_vs_60d");
    const overnight=rate>0&&rate<30?rate:null,ratio=volume>0?volume:null;
    const missing=[overnight,ratio,view.margin].filter(x=>!numeric(x)).length;
    const tight=overnight>=2.15,thin=ratio!=null&&ratio<0.8,falling=view.margin<0;
    const causes=[tight&&"隔夜利率偏高",thin&&"市场缩量",falling&&"融资余额下降",missing>0&&"部分读数待核"].filter(Boolean);
    const cap=missing>=2||tight&&(thin||falling)?0:causes.length?50:100;
    return {overnight,ratio,cap,label:missing>=2?"流动性待核":cap===0?"资金偏紧":cap===50?"谨慎投入":"按原计划",
      reason:causes.join("、")||"资金面未触发限额"};
  }

  // Each row keeps the observations used by the rule so the detail view can
  // show the exact dates, sources and sample coverage behind the conclusion.
  function guide(view,peers=false){
    const {close,valid,metrics,available,metric,published}=view;
    const fundsFlow=liquidity(view);
    const date=id=>metrics[id]?.as_of;
    const percent=value=>numeric(value)&&value>=0&&value<=100?value:null;
    const fmt=value=>numeric(value)?value.toFixed(1)+"%":"—";
    const reading=(id,label,value,text=fmt(value))=>({id,label,value,text:numeric(value)?text:"待核"});
    const unavailable={action:"待核",tone:"muted",reason:"关键数据缺失或日期不符，暂停判断。"};
    function reports(key){
      const profit=key+"_dpn_yoy",cash=key+"_ocf_np";
      const report=id=>valid&&recent(date(id),close,190)?metric(id):null;
      const yoy=report(profit),ratio=report(cash);
      const aligned=numeric(yoy)&&numeric(ratio)&&date(profit)===date(cash);
      return {yoy,aligned,sound:aligned&&yoy>=0&&ratio>=1,
        details:[reading(profit,"样本扣非净利同比",yoy,sign(yoy,1,"%")),
          reading(cash,"非金融样本经营现金流 / 净利",ratio,ratio?.toFixed(2)+" 倍")]};
    }
    function broad(code,name,key){
      const core=code==="000510",id=core?"csi_a500_pe_hist_pct":key+"_pe_pct";
      const pe=percent(available(id)),f=reports(key),line=trend(view,code);
      const reference=core?percent(available("hs300_pe_pct")):null;
      const base={group:"core",name,line,summary:"PE 分位 "+fmt(pe),budget:0,
        details:[reading(id,core?"发布以来 PE 分位":"PE 历史分位",pe),...f.details]};
      if(core) base.details.push(reading("hs300_pe_pct","对照 · 沪深300 PE 分位",reference));
      if(pe==null) return {...base,...unavailable};
      if(pe>=80&&numeric(f.yoy)&&f.yoy<0) return {...base,action:"分批减仓",tone:"risk",
        reason:"估值处于高位，样本扣非利润同比下降。只分批减机动仓，保留底仓。"};
      if(pe>=60) return {...base,action:"暂停加仓",reason:pe>=80?
        "估值进入最高两成，等盈利兑现。若样本扣非利润转负，再考虑减机动仓。":"估值分位偏高，即使价格低于年线也先不补。"};
      if(pe>=40) return {...base,action:"持有底仓",reason:line?.weak?
        "价格低于 60 日线和年线，但 PE 仍在中间区间。先持有，等 PE 回到第 40 分位以下。":
        "估值居中，回到第 40 分位以下再核对盈利和现金流。"};
      if(!f.sound) return {...base,action:"等财报",reason:f.aligned?
        "分位虽低，样本利润或现金流仍偏弱，等下一份财报确认。":"缺少同一报告期的盈利和现金流数据，暂不加仓。"};
      if(!line||date(id)!==close) return {...base,action:"等数据",reason:"缺少同日趋势和 PE 分位，暂缓新增。"};
      if(line.hot) return {...base,action:"暂不追涨",reason:"PE 分位低，但价格进入偏热区。等价格回落后再看。"};
      if(!fundsFlow.cap) return {...base,action:"暂停加仓",reason:fundsFlow.reason+"，本期保留资金。"};
      const limited=pe>=20||line.weak||line.warm||line.bias>0||core&&(reference==null||reference>=80);
      const budget=Math.min(limited?50:100,fundsFlow.cap);
      return {...base,budget,action:budget===100?"分批补仓":"小额定投",tone:"add",
        reason:"估值和样本财报符合补仓条件。"+(line.weak?"价格仍在 60 日线和年线下方，先用半份预算。":
          core&&(reference==null||reference>=80)?"沪深300 估值偏高或缺失，A500 短样本只用半份预算。":
          budget===50?"估值、趋势或资金面仍需留余量。":"只在低配时按计划分批补。")};
    }
    if(peers) return [broad("000300","沪深300","hs300"),broad("000905","中证500","csi500")];
    function dividend(key,name,estimate){
      const id=key+"_dy",rateId="cn10y_yield",f=reports(key);
      // The fund look-through estimate is stamped on collection day, including holidays.
      const dy=percent(estimate&&valid&&date(id)===published&&recent(close,published,3)?metric(id):available(id));
      const rate=available(rateId);
      const paired=dy>0&&numeric(rate)&&rate>0&&rate<30&&date(rateId)===(estimate?close:date(id));
      const spread=paired?Math.round((dy-rate)*100)/100:null;
      const label=estimate?"估算股息率":"股息率";
      const line=trend(view,estimate?"515450":"515100");
      const pe=estimate||date("div100_pe_5y_pct")!==close?null:percent(available("div100_pe_5y_pct"));
      const base={group:"income",name,line,budget:0,summary:label+" "+(dy>0?dy.toFixed(2)+"%":"—"),
        details:[reading(id,label,dy>0?dy:null,dy?.toFixed(2)+"%"),
          reading(rateId,"十年国债收益率",rate,rate?.toFixed(2)+"%"),...f.details],
        note:estimate?"按 515450 披露持仓估算，日期为采集日，国债取 A 股收盘日。":"采用中证 930955 总股本股息率，国债取同日读数。",
        spread};
      if(!estimate) base.details.push(reading("div100_pe_5y_pct","红利低波100 近五年 PE 分位",pe));
      if(!dy) return {...base,...unavailable};
      if(!line?.pullback) return {...base,action:"等行情",reason:"价格区间、均线或近 5 日行情不完整，暂不追加。"};
      const dip=line.pullback;
      if(line.hot) return {...base,action:"持有停投",reason:"价格已进入偏热区，暂停新增，保留原有份额。"+
        (f.aligned&&f.yoy<0?"样本扣非利润也在下降，等分红持续性改善。":"")};
      if(dy<4) return {...base,action:"暂停加仓",reason:"股息率不足 4%，保留底仓，等待分红或估值改善。"};
      if(!paired||date(rateId)!==close) return {...base,action:"核对利差",reason:"缺少收盘日对应的利差，暂不追加。"};
      if(dy<4.5||spread<2.8) return {...base,action:"持有底仓",reason:"股息率未达 4.5%，或相对国债的利差不足 2.8 个百分点。"};
      if(!f.aligned||f.yoy<0) return {...base,action:"核实分红",reason:f.aligned?
        "样本扣非利润同比下降。先核实分红能否持续，暂不按高股息加仓。":"财报样本不完整，等盈利和现金流确认。"};
      if(!fundsFlow.cap) return {...base,action:"暂停加仓",reason:fundsFlow.reason+"，先留现金。"};
      if(dip.below&&!dip.stable) return {...base,action:"等止跌",
        reason:"已跌破 180 日线。等收盘回到 20 日线或以上、近 5 个交易日涨跌幅也不再为负，再看股息与利差。"};
      // A confirmed dip can restore the full monthly sleeve, never enlarge it.
      const recovery=dip.below&&dip.stable&&line.range.close<line.year&&line.pos<=40&&dy>=5;
      const highYield=dy>=5.5&&spread>=3.8;
      const limits=[line.warm&&"价格偏高",line.weak&&!recovery&&"仍在 60 日线和年线下方",
        !estimate&&pe==null&&"五年 PE 分位待核",pe>=80&&"五年 PE 分位偏高",
        !f.sound&&"样本现金流偏弱",!recovery&&!highYield&&"未达到低位企稳或高息条件",
        fundsFlow.cap===50&&fundsFlow.reason].filter(Boolean);
      const budget=limits.length?50:100;
      const action=budget===50?"小额定投":recovery?"低位多投":"分批补仓";
      return {...base,action,budget,tone:"add",reason:limits.length?
        limits.join("、")+"，最多用该品种月度额度的一半。":recovery?
        "股息率达到 5%，价格低于 180 日线和年线，位于 52 周区间下四成，短线已企稳。低配时可从半份增至一份。":
        "股息率和利差达到高息条件，按低配缺口分批补。"};
    }
    function growth(key,name){
      const mainland=key!=="hstech",peId=key+"_pe_pct",pbId=key+"_pb_pct";
      const pe=percent(available(peId)),pb=percent(available(pbId));
      const turn="ashare_turnover_250d_pct",tmt="sw1_tmt_5d_share";
      const volume=percent(available(turn)),share=percent(available(tmt));
      const f=reports(key);
      const base={group:"growth",name,summary:"PE "+fmt(pe)+" · PB "+fmt(pb),
        details:[reading(peId,"PE 历史分位",pe),reading(pbId,"PB 历史分位",pb)]};
      if(mainland) base.details.push(...f.details,reading(turn,"全 A 五日均量分位",volume),reading(tmt,"科技五日成交占比",share));
      if(pe==null||pb==null||date(peId)!==date(pbId)) return {...base,...unavailable};
      const flags=[];
      if(pe>=80) flags.push("PE 分位偏高");
      if(mainland&&numeric(f.yoy)&&f.yoy<0) flags.push("样本扣非利润下降");
      if(mainland&&volume>=80&&share>40&&date(turn)===date(tmt)) flags.push("科技成交拥挤");
      if(flags.length>=2) return {...base,action:"分批减仓",tone:"risk",reason:flags.join("、")+"。分批减机动仓，保留长期配置。"};
      if(pe<20&&pb>=80) return {...base,action:"不抄底",reason:"PE 分位低，PB 分位仍高。先核实盈利能否持续，避免只看低 PE。"};
      if(flags.length) return {...base,action:"暂不追涨",reason:flags[0]+"。单一信号不足以减仓，先控制成长总仓位。"};
      if(!mainland) return {...base,action:"观察",reason:"缺少同口径港股盈利与成交数据。只观察估值，不套用 A 股信号。"};
      return {...base,action:"持有观察",reason:"未同时出现两项减仓信号。科创、创业板、TMT、恒科和纳指合并检查集中度。"};
    }
    return [broad("000510",funds.core,"csi_a500"),dividend("div100",funds.low,false),dividend("sp_div50",funds.sp,true),
      growth("star50",funds.star),growth("chinext","创业板指"),growth("hstech",funds.tech),bondGuide(view)];
  }

  // Match both maturities on the exact fund valuation dates. Treasury yields
  // and the fund's trailing return are not substitutes for the CDB curve.
  function bondGuide(view){
    const asset=view.levels.bond;
    const base={name:funds.bond,group:"bond",details:[],summary:"净值待核",tone:"muted",action:"待核",
      reason:"基金数据缺失、过期或净值日与收盘日不同。更新后再判断。"};
    const nav=history(asset);
    if(!view.valid||asset?.code!=="003376"||!nav?.dates||nav.dates.length<21||
        asset.nav_date!==view.close) return base;
    const periods=[0,5,20].map(n=>{
      const date=nav.dates.at(-1-n),c=asset.curves?.[date];
      const valid=v=>numeric(v)&&v>0&&v<30;
      return {date,n,y7:valid(c?.y7)?c.y7:null,y10:valid(c?.y10)?c.y10:null};
    });
    const gain=n=>(nav.levels.at(-1)/nav.levels.at(-1-n)-1)*100;
    const gain5=gain(5),gain20=gain(20);
    const row={...base,periods,gain5,gain20,summary:"近 20 期 "+pct(gain20),
      action:"等利率",reason:"国开债曲线不完整，只展示已核实的净值表现，暂不调整久期。"};
    if(periods.some(p=>p.y7==null||p.y10==null)) return row;
    const [now,week,month]=periods;
    const change=from=>["y7","y10"].map(k=>Math.round((now[k]-from[k])*10000)/100);
    const d5=change(week),d20=change(month);
    const cheaper=d20.every(x=>x>=10);
    const rising=d5.every(x=>x>0),steady=d5.every(x=>x<=0);
    const common={...row,tone:"neutral",d5,d20};
    if(cheaper&&rising&&gain5<0) return {...common,action:"超配再减",state:"rising",
      reason:"两端利率近 20 期均上行至少 10 个基点，近 5 期仍上行，基金同期下跌。继续拉长久期可能加大回撤。"};
    if(cheaper&&steady&&gain5>=0) return {...common,action:"低配可补",state:"stabilized",
      reason:"两端利率近 20 期均上行至少 10 个基点，近 5 期未再上行，基金同期未跌。只考虑补足原有债券目标。"};
    if(d20.every(x=>x<=-5)&&gain20>0) return {...common,action:"持有不追",state:"rally",
      reason:"两端利率近 20 期均下行至少 5 个基点，债基同期上涨。过去的涨幅不能当作今后的票息。"};
    return {...common,action:"持有观察",state:"hold",
      reason:"利率变化和基金净值尚未同时满足调仓条件。先维持现有期限结构。"};
  }

  // Public examples size each step against the allocation gap, never total assets.
  function instructions(row){
    const {group,action,tone,state}=row;
    if(tone==="muted") return {held:"先核对数据日期，暂不调仓。",cash:"保留现金，等数据齐全。",next:group==="bond"?
      "核对 003376 最新净值日及前 5、20 期的国开债曲线。":"等对应指数的估值更新。"};
    if(group==="bond"){
      const held=state==="rising"?"低配或达标时先持有。若超配，先将超出目标的部分分两批转回短债，每次复核后再动。":
        "目标内继续持有。若超配或近期要用钱，先核对赎回费和到账日，分批缩短期限。";
      const cash=state==="stabilized"?"仅用长期闲钱。低配时可先补债券缺口的 1/3，余下两批等后续复核。":
        "暂停追加长债。近期支出留现金，短期闲钱可考虑短债，短债也会波动。";
      const next=state==="stabilized"?"若任一期限近 5 期利率再上升，或基金近 5 期转负，停止补仓。":
        "两端近 20 期均上行至少 10 个基点后，等近 5 期均不再上行且基金同期不跌，再考虑补低配。";
      return {held,cash,next};
    }
    if(tone==="risk") return {
      held:"保留长期底仓。先核对超配额，首批最多减超配机动仓的一半，已达标就不减。",
      cash:"新增和减仓资金先留现金或短债，避免转入同类高波动品种。",
      next:group==="core"?"PE 分位回到 80% 以下或样本利润不再下降时，停止按此条件减仓。":"周五复核。风险条件少于两项时停止减仓。"};
    if(group==="growth") return {
      held:"科创、创业板、TMT、恒科和纳指合看集中度。若合计超配，先停重复定投。",
      cash:"不因低 PE 加码。先留现金，再看宽基和红利是否低配并满足条件。",
      next:row.name===funds.tech?"等同口径港股盈利和成交数据确认，再单独复核恒科。":
        "PE 分位达到 80%、样本扣非利润下降、科技成交拥挤，满足两项再分批减超配机动仓。"};
    if(group==="income") return {
      held:"两只红利合看目标，达标就持有。超配时停投，优先用新钱补其他低配资产，高位不自动清仓。",
      cash:row.budget?"两只共用一次预算。这只最多用红利月预算的 "+row.budget/2+"%，扣除本月已投，且不超过低配缺口。":
        "这只本月不再追加。未用额度留现金，不转投另一只。",
      next:row.action==="低位多投"?"若仍在 180 日线下，又跌破 20 日线或近 5 日转负，暂停追加。达到目标就停。":
        row.action==="分批补仓"?"股息率低于 5.5% 或利差小于 3.8 个百分点，重新核对额度。达到目标就停。":
        (row.budget?"":"价格退出偏热区、股息率 ≥ 4.5%、利差 ≥ 2.8 个百分点，财报和资金面允许时再小额投。")+
        "股息率 ≥ 5%、价格低于 180 和 250 日线、52 周位置 ≤ 40%，止跌后再考虑多投。"};
    return {held:"保留宽基底仓。若已达目标，停止补仓，不根据单日涨跌来回买卖。",
      cash:row.budget?"仅在低配时最多投入本期该宽基原预算的 "+row.budget+"%，不超过缺口。":"本期不追加，先留现金，不提前用下期预算。",
      next:"PE 分位低于 40%，样本利润不降、现金流覆盖净利且价格未过热、资金面允许时才补。达到 80% 且利润下降再减机动仓。"};
  }

  function daily(view,all){
    const rows=all.filter(r=>r.group!=="bond");
    const risk=rows.filter(r=>r.tone==="risk"),add=rows.filter(r=>r.tone==="add");
    const focus=risk[0]||add[0]||rows.find(r=>r.tone!=="muted");
    if(!focus) return {title:"先核实估值数据",reason:"暂缺可用的估值，资金流向不能单独决定仓位。",check:"等估值更新后再判断。"};
    const check=view.friday?"核对现金储备和成长总仓位，只调整偏离目标的部分。":
      risk.length?"风险缓和后停止减仓，回收资金先留在现金或短债。":
      "周五核对现金储备和成长总仓位，避免重复买入同一类资产。";
    const title=risk.length?"保留底仓，分批降风险":add.length?"只补低配，不追涨":"权益持有，暂不加仓";
    const conflict=rows.find(r=>r!==focus&&r.action==="不抄底");
    const dividends=rows.filter(r=>r.group==="income");
    const hot=dividends.filter(r=>r.line?.hot);
    const amount=dividends.reduce((sum,r)=>sum+r.budget/2,0);
    const facts=risk.length?"复核机动仓　"+risk.map(r=>r.name).join("、"):
      amount?"红利低配时本月最多投预算的 "+amount+"%，已投入部分要扣除。":
      hot.length===2?"两只红利价格均偏高，本月暂停定投，保留底仓。":
      dividends.some(r=>r.action==="核实分红")?"红利暂不新增，先核实分红能否持续。":
      conflict?conflict.name+" 的 PE 分位低、PB 分位高，先核实盈利。":"先留足现金，科技与成长合并看仓位。";
    return {title,reason:focus.name+" · "+focus.summary+"。"+focus.reason,check,facts};
  }

  function allocation(summary){
    const a=summary.amounts;
    const rows=[
      ["核心宽基",a.core,"#187b77"],["科技与成长",a.star+a.tech+a.growth,"#4d7fb7"],
      ["红利低波",a.low+a.sp,"#b58439"],["海外基金",a.us,"#8276ae"],
      ["债券与现金",a.cash+a.bond,"#68afa6"],["投顾",a.advisor,"#8196ad"],
      ["其他及黄金",a.other+a.gold,"#acaa9e"]
    ];
    return rows.filter(row=>row[1]>0).sort((a,b)=>b[1]-a[1]);
  }

  // Stale snapshots, unconfirmed transactions and cash needs take precedence.
  function plan(view,book,summary,rows=guide(view)){
    const {valid}=view;
    let title,reason,check;
    if(!valid){
      title=view.data.demo?"演示数据":"仅回看历史数据";
      reason=view.data.demo?"示例仅供查看页面。":"生成日或 A500 行情日期缺失、异常或已超过 7 天。";
      check="更新行情后再判断，本期暂停调仓建议。";
    }else if(summary&&!summary.recent){
      title="先更新持仓";
      reason="持仓快照已超过 7 天。当前市值和到账现金需要重新核对。";
      check="按最新市值更新组合，再核对仓位。";
    }else if(book?.pending){
      title="先不调仓";
      reason="还有交易在途。确认到账前，先保留现金，暂缓追加成长类基金。";
      check="交易确认后核对余额，再看成长仓占比和现金需求。";
    }else if(summary?.reserve!=null&&summary.buckets.cash<summary.reserve){
      title="先补足现金储备";
      reason="现金低于已设储备线，差额 "+money(summary.reserve-summary.buckets.cash)+" 元。";
      check="优先保留新增资金，达到储备线后再评估。";
    }else if(!summary){
      return daily(view,rows);
    }else if(!summary.ready||summary.reserve==null){
      title="先核对配置计划";
      reason="尚缺完整的配置目标或现金底线。";
      check="确认现金需求和目标比例后，再评估是否需要调整。";
    }else if(!summary.due){
      title="维持现有配置";
      reason="现金达到储备线，尚未到复盘日。";
      check=summary.next+" 核对目标差额。";
    }else{
      title="复核配置偏差";
      reason="已到复盘日，现金达到储备线。"+daily(view,rows).title+"。";
      check="核实过渡仓和投顾后，再考虑用新增资金补低配。";
    }
    return {title,reason,check};
  }

  function history(asset){
    const {dates,levels,line,nav_date:end}=asset||{};
    const ok=a=>Array.isArray(a)&&a.every(v=>numeric(v)&&v>0);
    if(!day(end)) return null;
    if(ok(levels)&&Array.isArray(dates)&&dates.length===levels.length&&dates.at(-1)===end&&
        dates.every((d,i)=>day(d)&&(!i||d>dates[i-1]))) return {dates,levels,step:1};
    if(ok(line)&&line.length===41&&asset.count===120) return {levels:line,step:3};
    return null;
  }

  // Join by calendar date. Legacy snapshots sampled every third observation.
  function series(a,b,period){
    const first=history(a),second=history(b);
    if(!first||!second||first.step!==second.step) return null;
    const step=first.step;
    let values;
    if(step===1){
      const right=new Map(second.dates.map((d,i)=>[d,second.levels[i]]));
      values=first.dates.flatMap((d,i)=>right.has(d)?[[d,first.levels[i],right.get(d)]]:[]);
    }else{
      if(a.nav_date!==b.nav_date) return null;
      values=first.levels.map((p,i)=>[i===40?a.nav_date:"前 "+(120-i*3)+" 期",p,second.levels[i]]);
    }
    if(period<=0||period%step||values.length<=period/step) return null;
    const slice=values.slice(-1-period/step);
    return slice.map(([date,left,right])=>({date,left:100*(left/slice[0][1]-1),right:100*(right/slice[0][2]-1)}));
  }
  return {read,plan,guide,liquidity,instructions,allocation,series,history,funds,sign,pct,share,money,day,recent};
})();
if(typeof module!=="undefined") module.exports=Weekly;

function editPortfolio(book,onApply){
    const {empty,groups,names,validate,traded}=Rotation,today=Rotation.dayInChina();
    const button=(title,onclick)=>h("button",{type:"button",onclick},title);
    const caption=text=>h("p",{class:"sub"},text);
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
    const pending=h("input",{type:"checkbox",checked:state.pending});
    const goals=Object.entries(state.targets).map(([key,value])=>[key,input(value)]);
    const spDay=input(state.sp?.day,"date"),spPe=input(state.sp?.pe),spDy=input(state.sp?.dy);
    const refs=traded.slice(0,-1).map(key=>{
      const entry=state.reviews?.[key];
      return {key,source:input(entry?.source??"","text"),day:input(entry?.day,"date"),
        label:select({"":"未填","高估":"高估","中性":"中性","低估":"低估"},entry?.label??"")};
    });
    const balances=state.positions.map(row=>({...row,amount:input(row.amount),profit:input(row.profit)}));
    const message=h("p",{role:"alert",class:"error"});
    const dialog=h("dialog",{class:"editor","aria-labelledby":"edit-title"});
    const editor=h("form",{autocomplete:"off"},h("div",{class:"between"},h("h2",{id:"edit-title"},"本机持仓与复盘计划"),
      button("取消",()=>dialog.close())),
      caption("金额用元，目标用百分数。仅在本页生效，刷新前请导出保存。"),
      h("label",{class:"check"},pending,"仍有在途交易（确认到账后取消勾选）"),
      grid(field("市值日期",asOf),field("上次复盘 / 起算日",review),field("复盘周期",months),field("投顾保留额",retain)),
      h("h3",null,"五类目标与现金底线 · 可留空"),
      grid(goals.map(([key,control])=>field(groups[key]+" %",control)),field("最低保留现金（元）",floor)),
      caption("填齐目标时合计须为 100%，现金须大于零。这里只对照目标和现有市值。"),
      h("h3",null,"持仓市值 · 元"),
      grid(balances.map(row=>field(row.name,row.amount))),
      h("details",null,h("summary",null,"持仓收益 · 可选"),caption("市值和收益请按同日更新。未确认的收益可留空。"),grid(balances.map(row=>field(row.name,row.profit)))),
      h("h3",null,"标普中国A股大盘红利低波50 · 可选"),
      caption("自动读取历史估值。这里可填写另一来源的市盈率和股息率，仅作记录。"),
      grid(field("估值日期",spDay),field("市盈率（倍）",spPe),field("股息率 %",spDy)),
      h("details",null,h("summary",null,"机构或平台的估值判断 · 可选"),
        caption("只填同一指数的独立判断。随组合导出，仅作记录。"),
        refs.map(entry=>grid(field(names[entry.key]+" · 来源",entry.source),field("估值日",entry.day),field("判断",entry.label)))),
      h("div",{class:"apply"},message,h("button",{type:"submit",class:"desk-btn primary"},"在本页应用")));
    const read=control=>control.value===""?null:Number(control.value);
    editor.addEventListener("submit",event=>{
      event.preventDefault();
      try{
        const next=validate({version:1,pending:pending.checked,asOf:asOf.value,review:review.value,months:read(months),floor:read(floor),retain:read(retain),
          reviews:Object.fromEntries(refs.filter(row=>row.source.value||row.day.value||row.label.value)
            .map(row=>[row.key,{source:row.source.value,day:row.day.value,label:row.label.value}])),
          targets:Object.fromEntries(goals.map(([key,control])=>[key,read(control)])),
          positions:balances.map(row=>({key:row.key,name:row.name,amount:read(row.amount),profit:read(row.profit)})),
          sp:spDay.value||spPe.value||spDy.value?{day:spDay.value,pe:read(spPe),dy:read(spDy)}:null},today);
        dialog.close();
        onApply(next);
      }catch(err){message.textContent=err.message;}
    });
    dialog.append(editor);
    dialog.addEventListener("close",()=>dialog.remove(),{once:true});
    document.body.append(dialog);
    dialog.showModal();
  }
