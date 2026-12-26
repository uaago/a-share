"use strict";
const Rotation = (() => {
  const names = {
    core:"中证A500",star:"科创50",tech:"恒生科技",low:"红利低波100",sp:"南方标普红利低波50",bond:"7–10年国开债",
    cash:"现金 / 活期宝",advisor:"投顾",growth:"过渡 · 成长",other:"其他待精简",us:"美股基金",gold:"黄金"
  };
  const groups = {attack:"进攻",core:"核心宽基",income:"红利",bond:"防御",cash:"现金",legacy:"过渡持仓"};
  const sectors = {star:"attack",tech:"attack",core:"core",low:"income",sp:"income",bond:"bond",cash:"cash"};
  const traded = ["star","tech","core","low","sp","bond"];
  const numeric = Number.isFinite;
  const dayValid = day => typeof day==="string" && /^\d{4}-\d{2}-\d{2}$/.test(day) &&
    numeric(Date.parse(day)) && new Date(day).toISOString().slice(0,10)===day;
  const fresh = (day,today,limit=5) => dayValid(day) && day<=today && Date.parse(today)-Date.parse(day)<=limit*86400000;
  const dayInChina = () => new Date(Date.now()+8*36e5).toISOString().slice(0,10);
  function nextDate(day,months){
    const start = new Date(day);
    const end = new Date(Date.UTC(start.getUTCFullYear(),start.getUTCMonth()+months+1,0));
    end.setUTCDate(Math.min(end.getUTCDate(),start.getUTCDate()));
    return end.toISOString().slice(0,10);
  }
  function empty(today){
    return {version:1,asOf:today,review:today,months:3,targets:{attack:null,core:null,income:null,bond:null,cash:null},
      floor:null,retain:null,reviews:{},sp:null,positions:Object.entries(names).map(([key,name])=>({key,name,amount:0}))};
  }
  function validate(input,today){
    const requireValue = (ok,message)=>{ if(!ok) throw new Error(message); };
    const amountOK = amount => numeric(amount) && amount>=0 && amount<=1e11 && Math.abs(Math.round(amount*100)-amount*100)<0.001;
    requireValue(input?.version===1 && Array.isArray(input.positions) && input.positions.length<=200,"请选择本看板导出的组合文件。");
    requireValue([input.asOf,input.review].every(day=>dayValid(day)&&day<=today) && [2,3,6,12].includes(input.months),"请核对持仓日、复盘起算日和周期，日期不能在未来。");
    requireValue(input.floor==null || (amountOK(input.floor)&&input.floor>0),"现金底线请留空或填正数。");
    requireValue([null,0,1000].includes(input.retain),"投顾保留额无效。");
    const targets = {};
    for(const key of Object.keys(empty(today).targets)){
      const value = input.targets?.[key]??null;
      requireValue(value===null || (amountOK(value)&&value<=100),"目标比例应为 0 到 100 之间的百分数。");
      targets[key]=value;
    }
    const values=Object.values(targets).filter(numeric);
    const sum=values.reduce((total,value)=>total+Math.round(value*100),0);
    requireValue(sum<=10000 && (values.length<5 || (sum===10000 && targets.cash>0)),"五项目标填齐时请合计 100%，现金需大于零。");
    const positions=input.positions.map(row=>{
      requireValue(row && Object.hasOwn(names,row.key) && typeof row.name==="string" && row.name.trim() && row.name.length<=100 &&
        amountOK(row.amount) && (row.profit==null || amountOK(Math.abs(row.profit)) && numeric(row.profit)),"请核对持仓名称、分类和金额，市值须为非负数且最多两位小数。");
      return {key:row.key,name:row.name,amount:row.amount,profit:row.profit??null};
    });
    requireValue(positions.some(row=>row.amount>0),"请至少填写一笔持仓。");
    let sp=null;
    if(input.sp!=null){
      const {day,pe,dy}=input.sp;
      requireValue(dayValid(day)&&day<=today&&numeric(pe)&&pe>0&&pe<1000&&numeric(dy)&&dy>0&&dy<50,"手填估值需有日期、正市盈率和股息率，或三项都留空。");
      sp={day,pe,dy};
    }
    const reviews={};
    for(const key of traded.slice(0,-1)){
      const entry=input.reviews?.[key];
      if(!entry) continue;
      requireValue(dayValid(entry.day)&&entry.day<=today&&["高估","中性","低估"].includes(entry.label)&&
        typeof entry.source==="string"&&entry.source.trim()&&entry.source.length<=48,"外部判断需填写来源、估值日和结论，或整组留空。");
      reviews[key]={day:entry.day,label:entry.label,source:entry.source.trim()};
    }
    requireValue(input.pending==null || typeof input.pending==="boolean","请核对在途交易状态。");
    return {version:1,reviews,asOf:input.asOf,review:input.review,months:input.months,targets,floor:input.floor??null,retain:input.retain,positions,sp,
      ...(input.pending ? {pending:true} : {})};
  }
  function summarize(book,today){
    const amounts=Object.fromEntries(Object.keys(names).map(key=>[key,0]));
    const buckets=Object.fromEntries(Object.keys(groups).map(key=>[key,0]));
    for(const row of book.positions){
      amounts[row.key]+=Math.round(row.amount*100);
      buckets[sectors[row.key]||"legacy"]+=Math.round(row.amount*100);
    }
    const total=Object.values(buckets).reduce((sum,value)=>sum+value,0);
    const base=total-Math.min(amounts.advisor,(book.retain??0)*100);
    const ready=Object.values(book.targets).every(numeric) && base>0;
    const targets={};
    if(ready) for(const [key,percent] of Object.entries(book.targets)) targets[key]=Math.round(base*percent/100);
    const reserve=numeric(book.floor)?Math.max(Math.round(book.floor*100),targets.cash||0):null;
    const spare=reserve==null?null:Math.max(0,buckets.cash-reserve);
    const next=nextDate(book.review,book.months);
    return {total,base,buckets,amounts,targets,ready,reserve,spare,next,due:next<=today,recent:fresh(book.asOf,today,7)};
  }
  const point=value=>numeric(value)&&value>=0&&value<=100;
  const mean=values=>values.reduce((sum,value)=>sum+value,0)/values.length;
  function market(view,today){
    const {get,checks={},data}=view;
    const needed={
      margin_5d_chg_yi:"融资近5日",margin_prior5_yi:"融资前5日",margin_20d_chg_pct:"融资20日",
      nt_flow_2w_yi:"ETF两周",nt_flow_4w_yi:"ETF四周",market_up_ratio:"上涨家数",
      ashare_turnover_250d_pct:"成交分位",sw1_top1_5d_share:"行业5日成交占比",sw1_tmt_5d_share:"科技5日成交占比",
      hot_mainline_ma250_bias:"主线偏离年线",m1_m2_scissors:"M1与M2",shibor_on:"隔夜拆借",
      us10y_yield:"美债",dxy_index:"美元",pmi_mfg:"制造业景气",csi_all_pe:"全市场市盈率",
      hs300_erp:"股债利差",hs300_dy:"沪深300股息率",cn10y_yield:"国债收益率"
    };
    const missing=new Set(view.missing);
    for(const [key,name] of Object.entries(needed)){
      if(!numeric(get(key))) missing.add(name);
    }
    const indices=["000300","000985"].map(code=>data.indices.find(index=>index.code===code));
    if(indices.some(index=>!fresh(index?.as_of,today)||![index.price,index.ma20,index.ma60].every(val=>numeric(val)&&val>0))||
       indices[0]?.as_of!==indices[1]?.as_of) missing.add("宽基同日均线");
    const above60=indices.every(index=>index&&index.price>index.ma60);
    const below20=indices.every(index=>index&&index.price<index.ma20);
    const margin=get("margin_5d_chg_yi"),previous=get("margin_prior5_yi");
    const etfs=(data.etf_flows||[]).filter(row=>row.latest_date===indices[0]?.as_of &&
      numeric(row.delta_2w_wan)&&numeric(row.delta_4w_wan)&&numeric(row.price)&&row.price>0);
    const aggregate=fn=>etfs.reduce((sum,row)=>sum+fn(row)*row.price/10000,0);
    const flow=etfs.length>=3?aggregate(row=>row.delta_2w_wan):null;
    const priorFlow=etfs.length>=3?aggregate(row=>row.delta_4w_wan-row.delta_2w_wan):null;
    if(!numeric(flow)) missing.add("同一批ETF份额");
    const up=get("market_up_ratio"),turn=get("ashare_turnover_250d_pct");
    const top=get("sw1_top1_5d_share"),tech=get("sw1_tmt_5d_share"),bias=get("hot_mainline_ma250_bias");
    const shibor=get("shibor_on"),money=get("m1_m2_scissors");
    const easy=money>=-1||shibor<=1.55;
    const hot=top>=16||tech>=36||bias>=32||turn>=82;
    const rolling=margin<0||flow<0;
    const crosses=([past,now],up)=>numeric(past)&&numeric(now)&&(up?past<0&&now>=0:past>=0&&now<0);
    const periods=[[previous,margin],[priorFlow,flow]];
    const justTurned=periods.some(pair=>crosses(pair,true));
    const justFell=periods.some(pair=>crosses(pair,false));
    const weakening=(hot&&rolling)||(flow<0&&bias>=28&&turn>=70);
    const domestic=shibor<2.15&&money>-3.4;
    const loose=margin>0&&flow>0&&domestic&&easy&&above60&&up>=46&&turn<75&&top<16&&tech<36&&bias<30;
    const stopped=!rolling&&domestic&&turn<72&&top<16&&!hot;
    const phase=missing.size?"待核对":weakening?(below20&&up<42?"过热后破位":"过热后转弱"):
      loose?"扩张":stopped?"企稳":rolling?"收缩":"尚未确认";
    const external=get("us10y_yield")>=4.7&&get("dxy_index")>=105.5;
    const expensive=get("csi_all_pe")>=20.2 || (get("csi_all_pe")>=19.2&&get("hs300_dy")<2.85);
    const stretched=loose&&(turn>=68||top>=15||tech>=34||bias>=24);
    const blocked=view.blocked||missing.size>0;
    const veto=[];
    if(blocked) veto.push("数据待核对");
    if(!blocked&&!["扩张","企稳"].includes(phase)) veto.push("资金尚未企稳");
    if(view.alerts.length||checks.defensive||stretched||get("margin_20d_chg_pct")<=-8) veto.push("拥挤或风险警戒");
    if(external) veto.push("美元与美债同时偏强");
    if(expensive) veto.push("大盘估值偏高");
    if(!checks.cheap&&!checks.verified) veto.push("大盘估值和盈利改善都未通过");
    if(get("nt_flow_2w_yi")<0||get("nt_flow_4w_yi")<0) veto.push("样本宽基仍有净赎回");
    const limited=phase==="企稳"||justTurned||!checks.verified||get("margin_20d_chg_pct")<0;
    const south=get("southbound_5d_yi"),south20=get("southbound_20d_yi");
    return {blocked,missing:[...missing],caution:veto.length>0,phase,limited,veto,
      margin,previous,flow,priorFlow,fundCount:etfs.length,top,tech,bias,turn,up,above60,shibor,money,
      justTurned,justFell,weakening,external,verified:checks.verified,cheap:checks.cheap,
      south,south20,hkOK:numeric(south)&&south>=0&&numeric(south20)&&south20>=0};
  }

  function relativePosition(key,ratios,today){
    const groups=new Map();
    for(const peer of traded){
      if(sectors[peer]===sectors[key]||peer==="bond") continue;
      const item=ratios?.[peer];
      if(!point(item?.rank)||!fresh(item.end,today)||!(item.n>=90)) return null;
      if(!groups.has(sectors[peer])) groups.set(sectors[peer],[]);
      groups.get(sectors[peer]).push(item.rank);
    }
    return groups.size===2?mean([...groups.values()].map(mean)):null;
  }

  function observe(key,raw,rate,today,manual,macro,review){
    const fact={...raw};
    const navOK=fresh(fact.nav_date,today)&&numeric(fact.drawdown)&&numeric(fact.gain);
    const relative=relativePosition(key,fact.relative,today);
    const result={...fact,key,relativeRank:relative,navOK,zone:"待核对",side:"hold",why:"估值缺失或过期，不能只凭回落判断。"};
    if(key==="bond") return {...result,zone:"防御",why:navOK?"单独按防御目标复核。利率上升可能使净值下跌。":"净值待更新，暂缓测算。"};
    const red=sectors[key]==="income";
    const {rank,pb_rank:pb,dy_rank:dy,erp,valuation_date:day}=fact;
    if(!fresh(day,today)||!numeric(fact.pe)||!(fact.pe>0)||!point(rank)||!(fact.samples>=90)) return result;
    if(!point(pb)||!numeric(fact.pb)||fact.pb<=0||red&&(!point(dy)||!numeric(fact.dy)||fact.dy<=0))
      return {...result,why:"缺少市净率或红利股息率的历史分位。"};
    const validERP=point(erp?.rank)&&numeric(erp.value)&&erp.n>=90&&erp.end===day&&numeric(fact.rate)&&
      Math.abs(erp.value-(100/fact.pe-fact.rate))<0.01;
    const rich=rank>=80&&(pb>=70||validERP&&erp.rank<=25)&&(!red||dy<=35);
    const five=fact.five||{};
    const longerRisk=five.pe>=80||five.pb>=80||red&&point(five.dy)&&five.dy<=20;
    const low=rank<=20&&pb<=35&&validERP&&erp.rank>=65&&erp.value>0&&!longerRisk&&
      (!red||dy>=70&&fact.dy>fact.rate);
    result.zone=rich?"高估区":!validERP?"待核对":low?"低估区":"中间区";
    const ref=fact.reference;
    const freshRef=point(ref?.pe)&&fresh(ref.date,today)&&Math.abs(Date.parse(ref.date)-Date.parse(day))<=3*86400000;
    const external=review&&fresh(review.day,today)?review.label:null;
    const conflict=(freshRef&&(Math.abs(ref.pe-rank)>=30||point(ref.pb)&&Math.abs(ref.pb-pb)>=30||
      low&&(ref.pe>=65||ref.pb>=70)||rich&&ref.pe<=35))||
      (point(fact.pe_rank)&&Math.abs(fact.pe_rank-rank)>=25)||
      (external==="高估"&&!rich||external==="低估"&&!low||external==="中性"&&(rich||low))||
      (key==="sp"&&manual&&fresh(manual.day,today)&&(Math.abs(manual.pe/fact.pe-1)>0.2||Math.abs(manual.dy-fact.dy)>0.8));
    result.external=external;
    result.confirmed=freshRef||Boolean(external);
    result.conflict=Boolean(conflict);
    result.spread=numeric(fact.dy)&&numeric(fact.rate)?fact.dy-fact.rate:null;
    if(conflict) return {...result,zone:"口径分歧",why:"不同来源的估值判断相差较大，暂停这一项。"};
    if(!validERP||!numeric(rate)) return {...result,why:"缺少同日盈利收益率与国债的差值或有效利率，暂停试算。"};
    if(!navOK) return {...result,why:"净值过期或样本不足，等数据补齐。"};
    if(!result.confirmed) return {...result,why:"仅有单一估值来源。核对第二来源前只观察。"};
    if(relative===null) return {...result,why:"跨风格可比样本不足，暂停轮动。"};
    if(low){
      if(relative>35) return {...result,why:"自身偏低，但与其他风格相比优势不足。"};
      if(fact.drawdown>-8) return {...result,why:"估值偏低，回落尚未达到 8%。"};
      if(!macro||macro.blocked||macro.caution) return {...result,why:"列入低价观察，等待资金和宏观条件通过。"};
      if(key==="tech"&&!macro.hkOK) return {...result,why:"等待南向资金近5日和20日均无净流出。"};
      return {...result,side:"add",why:"相对便宜且资金条件通过，到期再查低配与现金。"};
    }
    if(rich){
      if(relative<65) return {...result,why:"自身偏高，跨风格溢价尚不明显。"};
      if(fact.gain<8&&!(macro?.weakening&&macro.turn>=82)) return {...result,why:"先不追高。近期涨幅和全市场过热转弱信号均未达标。"};
      if(!macro||macro.blocked) return {...result,why:"市场数据待核对，不按高估标签单独减仓。"};
      return {...result,side:"trim",why:"估值和过热信号同时出现，到期只复核超配部分。"};
    }
    return {...result,why:pb>=80||rank>=80||longerRisk?"部分历史指标偏高，回落没有消除估值压力。":"各项证据未同时触及高低区间，继续观察。"};
  }
  function plan(summary,rows,macro){
    const {buckets,amounts,ready,spare,reserve,next,due,recent,base,targets}=summary;
    if(reserve!==null && buckets.cash<reserve) return {title:"先留足现金",note:"新增或到账资金先补储备，暂停加仓。",gap:reserve-buckets.cash};
    if(!due) return {title:"本期先观察",note:`${next} 再复盘。期间只记录市场变化，未到账的资金不计入现金。`};
    if(!recent) return {title:"先核对持仓",note:"持仓快照已超过 7 天，请先按实际市值和到账现金更新。"};
    if(!ready||spare===null) return {title:"只看结构，暂不算金额",note:"尚未设齐五类目标和现金底线，不推算该买卖多少。"};
    if(macro.blocked) return {title:"等数据更新",note:"关键数据不全或已过期，本期不生成调整试算。"};
    const candidates=[];
    for(const row of rows){
      const key=row.key,group=sectors[key];
      if(!row.navOK || row.conflict) continue;
      const groupGap=targets[group]-buckets[group];
      const gap=group==="attack"?groupGap-amounts.growth:groupGap;
      const red=group==="income";
      const limit=red?targets.income/2:targets[group];
      const ownGap=limit-amounts[key];
      const minGap=base*0.02;
      const addGap=Math.min(gap,ownGap);
      const imbalance=Math.abs(amounts.low-amounts.sp);
      const pairedIncome=red && imbalance===0;
      const excess=red?Math.min(-groupGap,-ownGap):Math.min(-groupGap,amounts[key]);
      const bond=key==="bond";
      const divisor=!bond&&macro.limited?6:3;
      if((row.side==="trim"||bond) && excess>=minGap){
        if(pairedIncome){
          if(key==="low" && rows.some(other=>other.key==="sp"&&other.side==="trim"&&other.navOK))
            candidates.push({key,action:"减",pair:true,size:2*Math.floor(excess/3),gap:excess});
        }else if(!red || amounts[key]===Math.max(amounts.low,amounts.sp)){
          candidates.push({key,action:"减",size:red?Math.min(imbalance,Math.floor(excess/3)):Math.floor(excess/3),gap:excess});
        }
      }
      if((bond || row.side==="add" && !macro.caution) && addGap>=minGap && spare>0){
        if(red && amounts[key]>Math.min(amounts.low,amounts.sp)) continue;
        if(pairedIncome){
          if(key!=="low" || !rows.some(other=>other.key==="sp"&&other.side==="add"&&other.navOK)) continue;
          const peer=rows.find(other=>other.key==="sp");
          candidates.push({key,action:"补",pair:true,size:2*Math.min(Math.floor(spare/2),Math.floor(addGap/divisor)),
            gap:addGap,rank:mean([row.relativeRank,peer.relativeRank])});
        }else{
          const cap=red?Math.min(spare,imbalance):spare;
          candidates.push({key,action:"补",size:Math.min(cap,Math.floor(addGap/divisor)),gap:addGap,rank:row.relativeRank});
        }
      }
    }
    const pick=candidates.filter(item=>item.size>0).sort((left,right)=>
      (left.action==="减"?0:1)-(right.action==="减"?0:1)||(left.rank??100)-(right.rank??100)||right.gap-left.gap)[0];
    if(!pick) return {title:"这次可以不动",note:macro.caution?"宏观风险提示仍在，暂停新增权益。未达到其他调整条件。":"估值、偏差和可用现金未同时满足，留到下次复盘。"};
    const small=pick.key!=="bond"&&pick.action==="补"&&macro.limited;
    const note=small?"资金刚企稳或盈利尚待验证，只试算缺口的六分之一，保留现金底线。":pick.pair?"两只各分一半，合计不超过偏差的三分之一。":
      pick.action==="补"?"最多试算缺口的三分之一，只用储备以上的现金。":"只试算超配部分的三分之一，到账前不安排下一笔。";
    return {title:pick.pair?"优先复核 · 红利各半":`优先复核 · ${names[pick.key]}`,note,pick};
  }
  return {names,groups,sectors,traded,empty,validate,summarize,observe,market,plan,fresh,nextDate,dayInChina};
})();
if(typeof module!=="undefined") module.exports=Rotation;
