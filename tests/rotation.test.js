const test=require("node:test");
const assert=require("node:assert/strict");
const {empty,validate,summarize,plan,observe,nextDate,market:phase}=require("../site/rotation.js");

const today="2026-02-28";
const clear={blocked:false,caution:false,hkOK:true};
const ratios=rank=>Object.fromEntries(["core","star","tech","low","sp"].map(key=>[key,{rank,n:125,end:today}]));
const market={pe:10,rank:10,pb:1,pb_rank:20,dy:6,dy_rank:80,rate:2,erp:{value:8,n:108,rank:75,end:today},
  samples:125,reference:{pe:9,pb:25,date:today},relative:ratios(15),drawdown:-14,gain:-5,nav_date:today,valuation_date:today};
const star=observe("star",market,2,today,null,clear);
const high={...market,rank:90,pb_rank:85,dy_rank:20,erp:{...market.erp,rank:15},drawdown:0,
  relative:ratios(90),reference:{pe:93,pb:75,date:today}};
function baseBook(overrides={}){
  const book=empty(today);
  book.review="2025-11-30";
  book.floor=200;
  book.targets={attack:30,core:30,income:10,bond:20,cash:10};
  for(const row of book.positions) row.amount=({star:100,core:300,bond:200,cash:250,advisor:150,...overrides})[row.key]||0;
  return book;
}
const summary=book=>summarize(validate(book,today),today);

test("quarter-end calendar and no trade between reviews",()=>{
  assert.equal(nextDate("2023-11-30",3),"2024-02-29");
  const book=baseBook();
  assert.equal(summary(book).next,today);
  book.review="2025-12-01";
  assert(!plan(summary(book),[star],clear).pick);
});
test("unassigned targets, cash floor and stale holdings disable estimates",()=>{
  const book=baseBook();
  book.floor=null;
  assert.equal(summary(book).spare,null);
  assert(!plan(summary(book),[star],clear).pick);
  book.floor=200;
  book.targets.core=null;
  assert(!plan(summary(book),[star],clear).pick);
  book.targets.core=30;
  book.asOf="2026-02-01";
  assert(!plan(summary(book),[star],clear).pick);
});
test("unsettled proceeds never count as available and cash floor wins",()=>{
  const account=summary(baseBook());
  assert.equal(account.spare,5000);
  assert.deepEqual(plan(account,[star],clear).pick,{key:"star",size:5000,action:"补",gap:20000,rank:15});
  const short=summary(baseBook({cash:50,advisor:350}));
  assert.equal(plan(short,[star],clear).gap,15000);
  assert.equal(short.spare,0);
  assert.equal(summary({...baseBook(),floor:10}).reserve,10000);
});
test("macro risk or legacy growth can each block equity additions",()=>{
  assert(!plan(summary(baseBook()),[star],{caution:true}).pick);
  assert(!plan(summary(baseBook()),[star],{blocked:true}).pick);
  const crowded=summary(baseBook({growth:200,core:100}));
  assert(!plan(crowded,[star],clear).pick);
});
test("a correction alone cannot establish value and stale facts never qualify",()=>{
  for(const patch of [{rank:50},{rank:null},{pe:0},{valuation_date:"2025-10-12"},{nav_date:"2026-03-03"},{drawdown:-7}]){
    assert.equal(observe("star",{...market,...patch},2,today,null,clear).side,"hold");
  }
  assert.equal(observe("core",market,null,today,null,clear).side,"hold");
  assert.equal(observe("sp",{},2,today,{day:today,pe:11,dy:5},clear).zone,"待核对");
  assert.equal(observe("sp",{...market,reference:null},2,today,null,clear).side,"hold");
});
test("sell only a fraction of excess when both hot and expensive",()=>{
  const held=summary(baseBook({star:400,core:0}));
  assert(!plan(held,[observe("star",high,2,today,null,clear)],clear).pick);
  const hot=observe("star",{...high,gain:12},2,today,null,clear);
  assert.equal(plan(held,[hot],clear).pick.size,3333);
  assert(!plan(summary(baseBook()),[hot],clear).pick);
});
test("red pair directs new money towards smaller allocation",()=>{
  const account=summary(baseBook({low:20,advisor:130}));
  const dividend={...market,pe:10,dy:6};
  assert.equal(plan(account,["low","sp"].map(key=>observe(key,dividend,2,today,null,clear)),clear).pick.key,"sp");
});
test("negative amounts, invalid totals, unknown categories and dates rejected",()=>{
  assert.throws(()=>summary(baseBook({star:-1})));
  const book=baseBook();
  book.targets.cash=0;
  assert.throws(()=>summary(book));
  assert.throws(()=>summary({...baseBook(),positions:[{key:"constructor",name:"x",amount:5}]}));
  assert.throws(()=>summary({...baseBook(),review:"2026-02-29"}));
});
test("red income never crosses parity and splits equally when both qualify",()=>{
  const dividend={...market,pe:10,dy:6};
  const rows=["low","sp"].map(key=>observe(key,dividend,2,today,null,clear));
  const skewed=summary(baseBook({low:3,advisor:147}));
  assert.equal(plan(skewed,rows,clear).pick.size,300);
  const equal=summary(baseBook());
  assert(!plan(equal,rows.slice(0,1),clear).pick);
  const pair=plan(equal,rows,clear).pick;
  assert.equal(pair.pair,true);
  assert.equal(pair.size%2,0);
});
test("low absolute multiple and a high spread cannot overrule dividend history",()=>{
  const asset={...high,pe:10,dy:5.5,dy_rank:22,drawdown:-10};
  const red=observe("low",asset,2,today,null,clear);
  assert.equal(red.zone,"高估区");
  assert.equal(red.side,"hold");
  assert.equal(observe("low",asset,2,today,null,{...clear,weakening:true,turn:23}).side,"hold");
  assert.equal(observe("low",asset,2,today,null,{...clear,weakening:true,turn:85}).side,"trim");
  for(const patch of [{pb_rank:null},{dy_rank:null},{dy_rank:40},{dy:1},{pb_rank:45},{erp:null},
    {five:{pb:84}},{five:{dy:14}},{erp:{...market.erp,value:4}},{erp:{...market.erp,end:"2026-02-27"}}]){
    assert.notEqual(observe("low",{...market,...patch},2,today,null,clear).zone,"低估区");
  }
});
test("independent checks, manual labels and freshness cannot create a cheap signal",()=>{
  const warning={source:"平台",day:today,label:"高估"};
  assert.equal(observe("low",market,2,today,null,clear,warning).zone,"口径分歧");
  assert.equal(observe("low",market,2,today,null,clear,{...warning,day:"2025-10-01"}).side,"add");
  assert.equal(observe("sp",{...market,reference:null},2,today,null,clear,{...warning,label:"低估"}).side,"add");
  assert.equal(observe("core",{...market,reference:{pe:40,date:today}},2,today,null,clear).zone,"口径分歧");
  assert.equal(observe("star",{...market,reference:{pe:4,date:"2026-01-01"}},2,today,null,clear).side,"hold");
  assert.throws(()=>summary({...baseBook(),reviews:{low:{...warning,source:""}}}));
});
test("opposite styles count equally and missing comparisons pause rotation",()=>{
  const relative=ratios(15);
  relative.tech.rank=99;
  relative.core.rank=45;
  const read=()=>observe("star",{...market,relative},2,today,null,clear);
  assert.equal(read().relativeRank,30);
  relative.core.rank=65;
  assert.equal(read().side,"hold");
  delete relative.sp;
  assert.equal(read().relativeRank,null);
  assert.equal(read().side,"hold");
  const held=summary(baseBook({core:200,advisor:250}));
  assert.equal(plan(held,[star,{...star,key:"core",relativeRank:7}],clear).pick.key,"core");
});
function regime(patch={},other={}){
  const values={margin_5d_chg_yi:5,margin_prior5_yi:10,margin_20d_chg_pct:2,nt_flow_2w_yi:3,nt_flow_4w_yi:5,
    market_up_ratio:52,ashare_turnover_250d_pct:50,sw1_top1_5d_share:13,sw1_tmt_5d_share:30,hot_mainline_ma250_bias:6,
    m1_m2_scissors:0,shibor_on:1.4,us10y_yield:4,dxy_index:100,pmi_mfg:51,csi_all_pe:17,hs300_erp:6,
    hs300_dy:3,cn10y_yield:2,southbound_5d_yi:10,southbound_20d_yi:11,...patch};
  const data={indices:["000300","000985"].map(code=>({code,as_of:today,price:other.price??120,ma20:100,ma60:98})),
    etf_flows:Array.from({length:other.samples??3},()=>({latest_date:today,price:1,delta_2w_wan:10000,delta_4w_wan:other.four??15000}))};
  return phase({data,get:key=>values[key],checks:other.checks||{verified:true,cheap:true},missing:[],alerts:[],blocked:false},today);
}
test("a turn in each non-overlapping period changes the size and direction",()=>{
  const open=regime();
  assert.equal(open.phase,"扩张");
  assert.equal(open.caution,false);
  assert.equal(open.flow,3);
  assert.equal(open.priorFlow,1.5);
  const first=regime({margin_prior5_yi:-30},{four:5000});
  assert(first.justTurned&&first.limited);
  assert.equal(plan(summary(baseBook()),[star],first).pick.size,3333);
  assert.equal(regime({margin_5d_chg_yi:0}).phase,"企稳");
  assert.equal(regime({margin_5d_chg_yi:-1}).phase,"收缩");
  const weakening={margin_5d_chg_yi:-1,ashare_turnover_250d_pct:84,market_up_ratio:39};
  assert.equal(regime(weakening).phase,"过热后转弱");
  assert.equal(regime(weakening,{price:80}).phase,"过热后破位");
  assert(regime(weakening).justFell);
});
test("market risks and absent data constrain actual candidates, HK requires both windows",()=>{
  const asset=(macro,key="star")=>observe(key,market,2,today,null,macro).side;
  for(const macro of [regime({margin_prior5_yi:null}),regime({margin_5d_chg_yi:-5}),regime({us10y_yield:5,dxy_index:107}),
    regime({sw1_tmt_5d_share:null}),regime({sw1_top1_5d_share:20}),regime({shibor_on:2.3}),
    regime({margin_20d_chg_pct:-9}),regime({},{samples:2}),regime({},{checks:{verified:false,cheap:false}})]){
    assert.equal(asset(macro),"hold");
  }
  assert.equal(asset(regime(),"tech"),"add");
  assert.equal(asset(regime({southbound_20d_yi:-2}),"tech"),"hold");
  assert.equal(asset(regime({southbound_5d_yi:null}),"tech"),"hold");
  assert.equal(asset(regime({southbound_5d_yi:null})),"add");
});
