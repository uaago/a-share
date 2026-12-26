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

test("Uses only observations, never a score, including when capital series diverge",()=>{
  const expected=plan(raw);
  assert.match(expected.reason,/方向不同/);
  assert.match(expected.facts,/减少 2.0/);
  assert.deepEqual(plan({...raw,cards:{bottom:{total:12}},offensive_cards:[{exit_pressure:10}]}),expected);
  const happy=structuredClone(raw);
  happy.metrics[1].value=1;
  assert.match(plan(happy).title,/资金回流/);
  assert.doesNotMatch(JSON.stringify(plan(happy)),/持仓|账户|导入/);
  happy.metrics[1].value=0;
  assert.match(plan(happy).facts,/持平/);
});

test("Old, demo, missing or cached data cannot justify a new allocation",()=>{
  for(const change of [{demo:true},{generated_at:"2026-04-19"},{indices:[]},{generated_at:"invalid"}])
    assert.match(plan({...raw,...change}).check,/暂停/);
  for(const change of [{value:null},{status:"cache"},{as_of:"2026-05-02"},{as_of:"2026-05-09"}]){
    const data=structuredClone(raw);
    Object.assign(data.metrics[0],change);
    assert.match(plan(data).title,/核实/);
    assert.equal(plan(data).facts,"");
  }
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
