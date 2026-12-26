"use strict";

// This page reads measurements only. A saved portfolio never alters the public feed.
const Weekly = (() => {
  const numeric = Number.isFinite;
  const funds = {core:"中证A500",star:"科创50",tech:"恒生科技",low:"红利低波100",sp:"红利低波50",bond:"7–10年国开债"};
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
    return {data,today,prices,metrics,close,published,valid,metric,levels,flow,margin};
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
  // The two series are separate observations with different windows, never added.
  function plan(view,book,summary){
    const {valid,flow,margin}=view;
    let title,reason,check;
    const format = (x,up,down) => x===0?"持平":(x>0?up:down)+Math.abs(x).toFixed(1)+" 亿";
    const known=numeric(flow)&&numeric(margin);
    const facts=known?"样本 ETF 近两周"+format(flow,"估算净申购 ","估算净赎回 ")+"，融资余额近 5 日"+format(margin,"增加 ","减少 ")+"。":"";
    if(!valid){
      title=view.data.demo?"演示数据":"仅回看历史数据";
      reason="周报或 A500 行情日期缺失、异常或已超过 7 天。";
      check="更新行情后再判断，本期暂停调仓建议。";
    }else if(summary&&!summary.recent){
      title="先更新持仓";
      reason="持仓快照已超过 7 天。当前市值和到账现金需要重新核对。";
      check="按最新市值更新组合，再核对仓位。";
    }else if(book?.pending){
      title="本周先不调仓";
      reason="还有交易在途。确认到账前，先保留现金，暂缓追加成长类基金。";
      check="交易确认后核对余额，再看成长仓占比和现金需求。";
    }else if(summary?.reserve!=null&&summary.buckets.cash<summary.reserve){
      title="先补足现金储备";
      reason="现金低于已设储备线，差额 "+money(summary.reserve-summary.buckets.cash)+" 元。";
      check="优先保留新增资金，达到储备线后再评估。";
    }else if(!known){
      title="先核实资金数据";
      reason=[!numeric(flow)&&"ETF 申赎",!numeric(margin)&&"融资余额"].filter(Boolean).join("、")+"缺失、滞后或未核实。";
      check="等两项数据更新后再评估，缺失值不按零计算。";
    }else if(flow<=0||margin<=0){
      title=summary?"本周先不调仓":"本周暂缓加仓";
      reason=flow*margin<0?"ETF 申赎与融资余额变化方向不同，暂缓追加权益仓位。":"两项资金数据没有同时增加，先观察后续变化。";
      check=summary?"两项都为正时，再复核现金余量和配置偏差。":"观察两项资金指标能否同时转正，再看宽基和成长指数的表现。";
    }else if(!summary){
      title="关注资金回流能否持续";
      reason="样本 ETF 净申购，融资余额也在增加。单期变化仍不足以确认反转。";
      check="下周看两项指标是否持续为正，同时核对宽基和成长指数的表现。";
    }else if(!summary.ready||summary.reserve==null){
      title="先核对配置计划";
      reason="两项资金数据都在增加，尚缺完整的配置目标或现金底线。";
      check="确认现金需求和目标比例后，再评估是否需要调整。";
    }else if(!summary.due){
      title="维持现有配置";
      reason="两项资金数据都在增加，现金达到储备线，尚未到复盘日。";
      check=summary.next+" 核对目标差额。";
    }else{
      title="复核配置偏差";
      reason="已到复盘日，现金达到储备线，两项资金数据都在增加。";
      check="核实过渡仓和投顾后，再考虑用新增资金补低配。";
    }
    return {title,reason,check,facts};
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
  return {read,plan,allocation,series,history,funds,sign,pct,share,money,day,recent};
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
