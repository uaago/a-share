"use strict";
const {test}=require("node:test");
const assert=require("node:assert/strict");
const Weekly=require("../site/desk.js");
const Rotation=require("../site/rotation.js");
const today="2026-05-08";
const raw={
  generated_at:"2026-05-08T20:00:00+08:00",
  indices:[{code:"000510",as_of:today}],
  metrics:[{id:"nt_flow_2w_yi",status:"live",value:5,as_of:today},
    {id:"margin_5d_chg_yi",status:"live",value:-2,as_of:"2026-05-07"}]
};
const plan=(data,book)=>Weekly.plan(Weekly.read(data,today),book,book&&Rotation.summarize(book,today));
function marketPrice(code,pos=45,bias=0,weak=false){
  const close=1+pos/100;
  return {code,as_of:today,price:close,ma60:close+(weak ? .01 : -.01),ma250:close/(1+bias/100),bias_ma250_pct:bias,
    ma180:close-.01,ma20:close-.03,close_5d_ago:close-.02,
    range_52w:{low:1,high:2,start:"2025-05-12",count:243,close,position_pct:pos}};
}
const fixture=(values,as_of=today)=>({...raw,
  indices:["000510","515100","515450","000300","000905"].map(code=>marketPrice(code)),
  metrics:[raw.metrics[0],{...raw.metrics[1],value:1},
    ...Object.entries({...values,shibor_on:values.shibor_on??1.5,ashare_turnover_vs_60d:values.ashare_turnover_vs_60d??1,hs300_pe_pct:values.hs300_pe_pct??45})
      .map(([id,value])=>({id,value,as_of,status:"live"}))]});
const guide=values=>Weekly.guide(Weekly.read(fixture(values),today));

test("Legacy scores and flows alone cannot force buying or override a risk warning",()=>{
  for(const input of [raw,fixture({csi_a500_pe_hist_pct:85,csi_a500_dpn_yoy:-1})]){
    const expected=plan(input);
    assert.deepEqual(plan({...input,cards:{bottom:{total:12}},offensive_cards:[{exit_pressure:10}]}),expected);
    for(const value of [-1,0,1,null]){
      const copy=structuredClone(input);
      copy.metrics[1].value=value;
      assert.deepEqual(plan(copy),expected);
      assert.equal(Weekly.read(copy,today).margin,value);
    }
    assert.doesNotMatch(JSON.stringify(expected),/持仓|账户|导入/);
  }
  assert.match(plan(raw).title,/核实估值/);
});

test("Old, demo, missing or cached data cannot justify a new allocation",()=>{
  const input=fixture({csi_a500_pe_hist_pct:85,csi_a500_dpn_yoy:-1});
  for(const change of [{demo:true},{generated_at:"2026-04-19"},{indices:[]},{generated_at:"invalid"}]){
    const data={...input,...change};
    assert.match(plan(data).check,/暂停/);
    assert.ok(Weekly.guide(Weekly.read(data,today)).every(r=>r.action==="待核"));
  }
  for(const change of [{value:null},{value:101},{status:"cache"},{as_of:"2026-05-02"},{as_of:"2026-05-09"}]){
    const data=structuredClone(input);
    Object.assign(data.metrics[2],change);
    assert.match(plan(data).title,/核实/);
  }
});

test("A500 distinguishes cheap prices from confirmed earnings and cash flow",()=>{
  const f={csi_a500_dpn_yoy:2,csi_a500_ocf_np:1};
  for(const [pe,action] of [[0,"分批补仓"],[20,"小额定投"],[40,"持有底仓"],[60,"暂停加仓"],[80,"暂停加仓"]]){
    assert.equal(guide({...f,csi_a500_pe_hist_pct:pe})[0].action,action);
  }
  const low=fixture({...f,csi_a500_pe_hist_pct:10});
  for(const as_of of ["2026-03-31","2025-06-30","2026-05-09"]){
    low.metrics[2].as_of=as_of;
    assert.equal(Weekly.guide(Weekly.read(low,today))[0].action,"等财报");
  }
  assert.equal(guide({...f,csi_a500_pe_hist_pct:10,csi_a500_ocf_np:0.8})[0].action,"等财报");
  assert.equal(guide({csi_a500_pe_hist_pct:80,csi_a500_dpn_yoy:-1})[0].tone,"risk");
});

test("Dividend tiers depend on yields, spreads and reported earnings",()=>{
  const f={div100_dpn_yoy:1,div100_ocf_np:1,cn10y_yield:1.7,div100_pe_5y_pct:50};
  for(const [dy,action] of [[3.9,"暂停加仓"],[4,"持有底仓"],[4.5,"小额定投"],[5,"小额定投"],[5.5,"分批补仓"]]){
    assert.equal(guide({...f,div100_dy:dy})[1].action,action);
  }
  assert.equal(guide({...f,div100_dy:5,cn10y_yield:2.3})[1].action,"持有底仓");
  assert.equal(guide({...f,div100_dy:5.5,div100_dpn_yoy:-1})[1].action,"核实分红");
  assert.equal(guide({...f,div100_dy:5.5,cn10y_yield:null})[1].action,"核对利差");
});

const redValues={div100_dpn_yoy:3,div100_ocf_np:1.1,div100_dy:5.5,cn10y_yield:1.5,div100_pe_5y_pct:50,
  sp_div50_dpn_yoy:2,sp_div50_ocf_np:1.2,sp_div50_dy:5.5,
  csi_a500_pe_hist_pct:15,csi_a500_dpn_yoy:4,csi_a500_ocf_np:1.1};
const rowsOf=data=>Weekly.guide(Weekly.read(data,today));
const red=data=>rowsOf(data).slice(1,3).map(r=>r.budget/2);
const setMetric=(data,id,edit)=>Object.assign(data.metrics.find(m=>m.id===id),edit);

test("Only a stabilized dividend dip can upgrade an ordinary yield to a full sleeve",()=>{
  const data=fixture({...redValues,sp_div50_dy:5,div100_dy:5});
  assert.deepEqual(red(data),[25,25]);
  const price=marketPrice("515450",40,-5,true);
  data.indices[2]=price;
  price.ma180=price.price+.1;
  price.ma20=price.price+.02;
  assert.equal(rowsOf(data)[2].action,"等止跌");
  price.ma20=price.price;
  price.close_5d_ago=price.price+.01;
  assert.deepEqual(red(data),[25,0]);
  price.close_5d_ago=price.price;
  assert.deepEqual(red(data),[25,50]);
  assert.equal(rowsOf(data)[2].action,"低位多投");
  setMetric(data,"sp_div50_dy",{value:4.99});
  assert.deepEqual(red(data),[25,25]);
  setMetric(data,"sp_div50_dy",{value:5.1});
  setMetric(data,"margin_5d_chg_yi",{value:-1});
  assert.deepEqual(red(data),[25,25]);
  setMetric(data,"sp_div50_dpn_yoy",{value:-1});
  assert.deepEqual(red(data),[25,0]);
});

test("A large spread cannot override an ongoing decline, missing prices or a weak cash flow",()=>{
  const data=fixture(redValues);
  const price=marketPrice("515100",30,-4,true);
  data.indices[1]=price;
  price.ma180=price.price+.1;
  assert.deepEqual(red(data),[50,50]);
  setMetric(data,"div100_ocf_np",{value:.85});
  assert.deepEqual(red(data),[25,50]);
  price.close_5d_ago=price.price+.1;
  assert.deepEqual(red(data),[0,50]);
  delete price.ma180;
  assert.equal(rowsOf(data)[1].action,"等行情");
});

test("52-week and annual limits apply to each ETF independently, without clearing the base",()=>{
  const data=fixture(redValues);
  for(const [pos,bias,share] of [[0,0,50],[69,7,50],[70,1,25],[20,8,25],[80,8,0],[89,7,25],[90,1,0],[50,15,0]]){
    data.indices[1]=marketPrice("515100",pos,bias);
    assert.deepEqual(red(data),[share,50]);
    if(!share) assert.match(Weekly.instructions(rowsOf(data)[1]).held,/持有/);
  }
  data.indices[2]=marketPrice("515450",97,11);
  assert.deepEqual(red(data),[0,0]);
  assert.match(plan(data).facts,/暂停定投/);
  data.indices[1]=marketPrice("515100",20,-3,true);
  assert.deepEqual(red(data),[25,0]);
  assert.deepEqual(red(fixture({...redValues,div100_pe_5y_pct:92})),[25,50]);
  assert.deepEqual(red(fixture({...redValues,div100_pe_5y_pct:null})),[25,50]);
});

test("Liquidity can only reduce eligible purchases, not override poor earnings or trigger selling",()=>{
  const data=fixture(redValues);
  setMetric(data,"ashare_turnover_vs_60d",{value:.79});
  assert.deepEqual(red(data),[25,25]);
  assert.equal(rowsOf(data)[0].budget,50);
  setMetric(data,"shibor_on",{value:2.15});
  assert.deepEqual(red(data),[0,0]);
  assert.equal(rowsOf(data)[0].budget,0);
  assert.equal(rowsOf(data).some(r=>r.tone==="risk"),false);
  setMetric(data,"shibor_on",{status:"cache"});
  setMetric(data,"ashare_turnover_vs_60d",{as_of:"2025-01-01"});
  assert.deepEqual(red(data),[0,0]);
  assert.deepEqual(red(fixture({...redValues,div100_dpn_yoy:-2,sp_div50_dy:3.8})),[0,0]);
  const outflow=fixture(redValues);
  setMetric(outflow,"margin_5d_chg_yi",{value:-500});
  assert.deepEqual(red(outflow),[25,25]);
  setMetric(outflow,"nt_flow_2w_yi",{value:1000});
  assert.deepEqual(red(outflow),[25,25]);
});

test("Old snapshots, misaligned prices, invalid ranges or missing MA250 never allow a top-up",()=>{
  for(const edit of [x=>delete x.range_52w,x=>x.range_52w.low=2,x=>x.range_52w.count=10,
    x=>x.range_52w.position_pct=1,x=>x.ma250=null,x=>x.as_of="2026-05-07"]){
    const data=fixture(redValues);
    edit(data.indices[1]);
    assert.deepEqual(red(data),[0,50]);
  }
  const old=fixture(redValues);
  setMetric(old,"div100_dy",{as_of:"2026-05-07"});
  setMetric(old,"cn10y_yield",{as_of:"2026-05-07"});
  assert.deepEqual(red(old),[0,0]);
});

test("Broad index trend limits cheap PE purchases, never upgrades high PE",()=>{
  const data=fixture({...redValues,hs300_pe_pct:65,csi500_pe_pct:15,csi500_dpn_yoy:2,csi500_ocf_np:1.2});
  assert.equal(rowsOf(data)[0].budget,100);
  data.indices[0]=marketPrice("000510",15,-15,true);
  assert.equal(rowsOf(data)[0].budget,50);
  data.indices[0]=marketPrice("000510",91,8);
  assert.equal(rowsOf(data)[0].budget,0);
  data.indices[0]=marketPrice("000510",35,-1);
  setMetric(data,"hs300_pe_pct",{value:80});
  assert.equal(rowsOf(data)[0].budget,50);
  data.indices[3]=marketPrice("000300",5,-12,true);
  const peers=Weekly.guide(Weekly.read(data,today),true);
  assert.deepEqual(peers.map(x=>[x.name,x.budget]),[["沪深300",0],["中证500",100]]);
});

test("A holiday estimate can use the prior close, never a future observation",()=>{
  const data=fixture({sp_div50_dy:4.8,cn10y_yield:1.8,sp_div50_dpn_yoy:2,sp_div50_ocf_np:1});
  const sat="2026-05-09";
  data.generated_at=sat;
  data.metrics[2].as_of=sat;
  assert.equal(Weekly.guide(Weekly.read(data,sat))[2].spread,3);
  assert.equal(Weekly.read(data,sat).friday,false);
  assert.equal(Weekly.read(raw,today).friday,true);
  data.metrics[2].as_of="2026-05-10";
  assert.equal(Weekly.guide(Weekly.read(data,sat))[2].action,"待核");
});

test("Growth requires two warnings, checks PB and keeps HK separate",()=>{
  const f={star50_pe_pct:80,star50_pb_pct:85,hstech_pe_pct:88,hstech_pb_pct:91,
    ashare_turnover_250d_pct:80,sw1_tmt_5d_share:40.1};
  assert.equal(guide(f)[3].tone,"risk");
  assert.notEqual(guide(f)[5].tone,"risk");
  assert.equal(guide({...f,star50_pe_pct:8})[3].action,"不抄底");
  assert.notEqual(guide({...f,sw1_tmt_5d_share:40})[3].tone,"risk");
  const data=fixture({...f,csi_a500_pe_hist_pct:10,csi_a500_dpn_yoy:1,csi_a500_ocf_np:1});
  assert.match(plan(data).title,/降风险/);
  data.metrics.find(m=>m.id==="sw1_tmt_5d_share").status="fallback";
  assert.match(plan(data).title,/补低配/);
});

function withBond(old,week,last,level=101){
  const dates=Array.from({length:21},(_,i)=>new Date(Date.parse(today)-(20-i)*86400000).toISOString().slice(0,10));
  const levels=Array(21).fill(100);
  levels[20]=level;
  const curves=Object.fromEntries([old,week,last].map(([y7,y10],i)=>[dates[[0,15,20][i]],{y7,y10}]));
  return {...fixture({csi_a500_pe_hist_pct:55}),rotation:{assets:{bond:{code:"003376",nav_date:today,dates,levels,curves}}}};
}
const bond=data=>Weekly.guide(Weekly.read(data,today)).find(r=>r.group==="bond");

test("CDB yields are compared in bp on exact NAV dates and do not drive equities",()=>{
  const rally=withBond([1.6131,1.6957],[1.5341,1.6183],[1.5417,1.622]);
  assert.deepEqual(bond(rally).d20,[-7.14,-7.37]);
  assert.deepEqual(bond(rally).d5,[0.76,0.37]);
  assert.equal(bond(rally).state,"rally");
  const pressure=withBond([1.4,1.6],[1.45,1.66],[1.5,1.7],99);
  assert.equal(bond(pressure).state,"rising");
  assert.match(Weekly.instructions(bond(pressure)).held,/超出目标/);
  const stable=withBond([1.4,1.6],[1.51,1.7],[1.5,1.7],100);
  assert.equal(bond(stable).state,"stabilized");
  assert.match(Weekly.instructions(bond(stable)).cash,/缺口的 1\/3/);
  assert.deepEqual(plan(stable),plan(pressure));
  assert.equal(bond(withBond([1.4,1.6],[1.51,1.7],[1.5,1.7],99.998)).state,"hold");
  assert.equal(bond(withBond([1.4,1.6],[1.51,1.7],[1.5,1.699])).state,"hold");
});

test("CDB guidance pauses on any missing date or yield, including if treasury data exists",()=>{
  for(const edit of [
    a=>delete a.curves[a.dates[15]],a=>a.curves[today].y7=null,a=>a.curves[today].y10=NaN,
    a=>a.nav_date="2026-05-07",a=>a.code="003377",a=>a.dates.reverse(),a=>delete a.curves
  ]){
    const data=withBond([1.4,1.6],[1.51,1.7],[1.5,1.7]);
    data.metrics.push({id:"cn10y_yield",as_of:today,status:"live",value:1.7});
    edit(data.rotation.assets.bond);
    assert.equal(bond(data).tone,"muted");
    assert.match(Weekly.instructions(bond(data)).held,/暂不调仓/);
  }
});

test("Every detail includes an action for holdings, new money and reassessment",()=>{
  const rows=guide({csi_a500_pe_hist_pct:80,csi_a500_dpn_yoy:-1,div100_dy:4.6,cn10y_yield:1.5,
    div100_dpn_yoy:3,div100_ocf_np:1,star50_pe_pct:6,star50_pb_pct:85});
  assert.equal(rows.length,7);
  for(const row of rows){
    const {held,cash,next}=Weekly.instructions(row);
    assert.ok(held&&cash&&next);
  }
  assert.match(Weekly.instructions(rows[0]).held,/超配机动仓/);
  assert.match(Weekly.instructions(rows[1]).cash,/共用一次预算/);
});

test("Pending trades and cash constraints override flows. Each position is counted once",()=>{
  const input=Rotation.empty(today);
  input.pending=true;
  input.positions.forEach((p,i)=>p.amount=i+1);
  input.floor=100;
  const b=Rotation.validate(input,today);
  const s=Rotation.summarize(b,today);
  assert.equal(Weekly.allocation(s).reduce((t,r)=>t+r[1],0),s.total);
  assert.match(plan(raw,b).reason,/在途/);
  assert.match(plan(raw,{...b,pending:false}).title,/现金/);
  assert.match(plan(raw,{...b,asOf:"2026-04-12"}).title,/更新/);
  assert.throws(()=>Rotation.validate({...b,pending:"false"},today));
});

test("Common dates only, rebased, including different holiday schedules",()=>{
  const a={dates:["2026-05-05","2026-05-06",today],levels:[100,115,125],nav_date:today};
  const b={dates:["2026-05-05","2026-05-07",today],levels:[200,175,150],nav_date:today};
  assert.deepEqual(Weekly.series(a,b,1),[{date:"2026-05-05",left:0,right:0},{date:today,left:25,right:-25}]);
  assert.equal(Weekly.series(a,b,2),null);
  assert.equal(Weekly.series(a,{...b,levels:[200,0,150]},1),null);
  const old={count:120,nav_date:today,line:Array(41).fill(100)};
  assert.equal(Weekly.series(old,old,5),null);
  assert.equal(Weekly.series(old,old,60).length,21);
  assert.equal(Weekly.series(old,{...old,nav_date:"2026-05-07"},120),null);
});
