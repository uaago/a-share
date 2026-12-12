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
      floor:null,retain:null,sp:null,positions:Object.entries(names).map(([key,name])=>({key,name,amount:0}))};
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
    return {version:1,asOf:input.asOf,review:input.review,months:input.months,targets,floor:input.floor??null,retain:input.retain,positions,sp};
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
  function observe(key,raw,rate,today,manual){
    const fact={...raw};
    if(key==="sp" && manual) Object.assign(fact,{valuation_date:manual.day,pe:manual.pe,dy:manual.dy,manual:true});
    const navOK=fresh(fact.nav_date,today) && numeric(fact.drawdown) && numeric(fact.gain);
    const output={...fact,key,navOK,zone:"待核对",side:"hold",why:"估值缺失或已过期，不能只凭跌幅判断。"};
    if(key==="bond") return {...output,zone:"防御",why:navOK?"留意利率上行带来的净值损失，不能代替现金。":"净值待更新，暂缓测算。"};
    if(!fresh(fact.valuation_date,today)||!numeric(fact.pe)||fact.pe<=0) return output;
    let low,high;
    if(sectors[key]==="attack"){
      if(!numeric(fact.rank)||fact.rank<0||fact.rank>100) return output;
      low=fact.rank<=20;
      high=fact.rank>=80;
    }else{
      const dividend=sectors[key]==="income";
      if(!numeric(rate) || (dividend && !(numeric(fact.dy)&&fact.dy>0))) return {...output,why:"缺少有效的利率或股息率，暂缓判断。"};
      output.spread=(dividend?fact.dy:100/fact.pe)-rate;
      low=dividend?fact.pe<=12 && output.spread>=3:output.spread>=5;
      high=dividend?fact.pe>=16 && output.spread<=2:output.spread<=2.5;
    }
    output.zone=low?"低估区":high?"高估区":"中间区";
    if(!navOK) return {...output,why:"净值过期或样本不足，等数据补齐。"};
    if(low && fact.drawdown<=-8) return {...output,side:"add",why:"估值偏低、回落够大。复盘时先查是否低配。"};
    if(high && fact.gain>=8) return {...output,side:"trim",why:"估值偏高且近期涨得快。只复核超配部分。"};
    output.why=low?"价格有吸引力，回落还不到 8%。":high?"估值偏高，近期涨幅还没达到过热线。":"未同时满足条件，持有观察。";
    return output;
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
      if(!row.navOK) continue;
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
          candidates.push({key,action:"补",pair:true,size:2*Math.min(Math.floor(spare/2),Math.floor(addGap/3)),gap:addGap});
        }else{
          const cap=red?Math.min(spare,imbalance):spare;
          candidates.push({key,action:"补",size:Math.min(cap,Math.floor(addGap/3)),gap:addGap,rank:row.rank});
        }
      }
    }
    const pick=candidates.filter(item=>item.size>0).sort((left,right)=>
      (left.action==="减"?0:1)-(right.action==="减"?0:1)||right.gap-left.gap||(left.rank??100)-(right.rank??100))[0];
    if(!pick) return {title:"这次可以不动",note:macro.caution?"宏观风险提示仍在，暂停新增权益。未达到其他调整条件。":"估值、偏差和可用现金未同时满足，留到下次复盘。"};
    const note=pick.pair?"两只各分一半，合计不超过偏差的三分之一。":
      pick.action==="补"?"最多试算缺口的三分之一，只用储备以上的现金。":"只试算超配部分的三分之一，到账前不安排下一笔。";
    return {title:pick.pair?"优先复核 · 红利各半":`优先复核 · ${names[pick.key]}`,note,pick};
  }
  return {names,groups,sectors,traded,empty,validate,summarize,observe,plan,fresh,nextDate,dayInChina};
})();
if(typeof module!=="undefined") module.exports=Rotation;
