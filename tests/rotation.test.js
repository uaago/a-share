const test=require("node:test");
const assert=require("node:assert/strict");
const {empty,validate,summarize,plan,observe,nextDate}=require("../site/rotation.js");

const today="2026-02-28";
const market={pe:20,rank:10,drawdown:-14,gain:-5,nav_date:today,valuation_date:today};
const star=observe("star",market,2,today);
const clear={blocked:false,caution:false};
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
  assert.deepEqual(plan(account,[star],clear).pick,{key:"star",size:5000,action:"补",gap:20000,rank:10});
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
    assert.equal(observe("star",{...market,...patch},2,today).side,"hold");
  }
  assert.equal(observe("core",market,null,today).zone,"待核对");
  assert.equal(observe("sp",market,2,today).zone,"待核对");
  assert.equal(observe("sp",market,2,today,{day:today,pe:11,dy:5}).side,"add");
});
test("sell only a fraction of excess when both hot and expensive",()=>{
  const held=summary(baseBook({star:400,core:0}));
  const high={...market,rank:90,drawdown:0};
  assert(!plan(held,[observe("star",high,2,today)],clear).pick);
  const hot=observe("star",{...high,gain:12},2,today);
  assert.equal(plan(held,[hot],clear).pick.size,3333);
  assert(!plan(summary(baseBook()),[hot],clear).pick);
});
test("red pair directs new money towards smaller allocation",()=>{
  const account=summary(baseBook({low:20,advisor:130}));
  const dividend={...market,pe:10,dy:6};
  assert.equal(plan(account,["low","sp"].map(key=>observe(key,dividend,2,today)),clear).pick.key,"sp");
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
  const rows=["low","sp"].map(key=>observe(key,dividend,2,today));
  const skewed=summary(baseBook({low:3,advisor:147}));
  assert.equal(plan(skewed,rows,clear).pick.size,300);
  const equal=summary(baseBook());
  assert(!plan(equal,rows.slice(0,1),clear).pick);
  const pair=plan(equal,rows,clear).pick;
  assert.equal(pair.pair,true);
  assert.equal(pair.size%2,0);
});
