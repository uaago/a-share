/** 低β V3：赔率定上限，流动性定批次。不预测点位。 */

export type Bias = -1 | 0 | 1;

export type Inputs = {
  pe: number;
  dy: number;
  erp: number;
  turnPct: number;
  margin: Bias;
  etf: Bias;
  m1m2: number;
  shibor: number;
  policy: boolean;
  top1: number;
  tmt: number;
  bias: number;
  aboveMa20: boolean;
  aboveMa60: boolean;
  breadth: number;
  us10y: number;
  dxy: number;
};

export type Odds = "expensive" | "fair" | "cheap" | "deep";
export type Phase = "contract" | "stabilize" | "expand" | "topping" | "broken";
export type StepTone = "now" | "hold" | "wait" | "off" | "done";

export type Step = {
  id: string;
  name: string;
  rule: string;
  weight: number;
  tone: StepTone;
  mark: string;
};

export type Layers = {
  cash: number;
  dividend: number;
  swing: number;
  global: number;
};

export type Assessment = {
  odds: Odds;
  phase: Phase;
  oddsLabel: string;
  phaseLabel: string;
  actionTitle: string;
  actionDetail: string;
  week: string;
  todayLabel: string;
  layers: Layers;
  chinaEquity: number;
  buy: Step[];
  sell: Step[];
  reasons: string[];
  oldTitle: string;
  oldMiss: string;
  externalCap: boolean;
  stopAdd: boolean;
};

export type Preset = {
  id: string;
  name: string;
  stage: string;
  hint: string;
  inputs: Inputs;
};

const ODDS_LABEL: Record<Odds, string> = {
  expensive: "赔率差",
  fair: "赔率中性",
  cheap: "赔率好",
  deep: "赔率极好",
};

const PHASE_LABEL: Record<Phase, string> = {
  contract: "流动性收缩",
  stabilize: "流动性止缩",
  expand: "流动性扩张",
  topping: "流动性见顶",
  broken: "趋势退潮",
};

export const PRESETS: Preset[] = [
  {
    id: "bear",
    name: "估值已低，水还在缩",
    stage: "水缩",
    hint: "旧卡会因为便宜而建仓",
    inputs: {
      pe: 15.6,
      dy: 3.45,
      erp: 6.4,
      turnPct: 33,
      margin: -1,
      etf: -1,
      m1m2: -3.0,
      shibor: 1.9,
      policy: false,
      top1: 12,
      tmt: 28,
      bias: 0,
      aboveMa20: false,
      aboveMa60: false,
      breadth: 38,
      us10y: 4.5,
      dxy: 103.5,
    },
  },
  {
    id: "stab",
    name: "水停止变差",
    stage: "止缩",
    hint: "第一批，不等恐慌满分",
    inputs: {
      pe: 17.6,
      dy: 3.15,
      erp: 5.9,
      turnPct: 28,
      margin: 0,
      etf: 0,
      m1m2: -1.8,
      shibor: 1.5,
      policy: true,
      top1: 10,
      tmt: 24,
      bias: -2,
      aboveMa20: false,
      aboveMa60: false,
      breadth: 43,
      us10y: 4.2,
      dxy: 102,
    },
  },
  {
    id: "deep",
    name: "深值且水已转",
    stage: "水转",
    hint: "分批走到上限，今天只加一批",
    inputs: {
      pe: 14.4,
      dy: 3.75,
      erp: 7.2,
      turnPct: 42,
      margin: 1,
      etf: 1,
      m1m2: -0.3,
      shibor: 1.45,
      policy: true,
      top1: 9,
      tmt: 22,
      bias: -4,
      aboveMa20: true,
      aboveMa60: true,
      breadth: 56,
      us10y: 4.0,
      dxy: 101,
    },
  },
  {
    id: "mid",
    name: "牛市中段",
    stage: "牛中",
    hint: "放量先停买，不减",
    inputs: {
      pe: 17.1,
      dy: 2.95,
      erp: 5.2,
      turnPct: 71,
      margin: 1,
      etf: 1,
      m1m2: 0.2,
      shibor: 1.7,
      policy: false,
      top1: 14.2,
      tmt: 35,
      bias: 22,
      aboveMa20: true,
      aboveMa60: true,
      breadth: 60,
      us10y: 4.35,
      dxy: 102.4,
    },
  },
  {
    id: "tail",
    name: "价还在，水先拐",
    stage: "水拐",
    hint: "不等破位，先卖一批",
    inputs: {
      pe: 19.4,
      dy: 2.75,
      erp: 4.5,
      turnPct: 73,
      margin: -1,
      etf: -1,
      m1m2: -0.6,
      shibor: 1.85,
      policy: false,
      top1: 16.8,
      tmt: 37,
      bias: 34,
      aboveMa20: true,
      aboveMa60: true,
      breadth: 48,
      us10y: 4.5,
      dxy: 104,
    },
  },
  {
    id: "break",
    name: "共振退潮",
    stage: "破位",
    hint: "波段清零，红利留下",
    inputs: {
      pe: 21.4,
      dy: 2.5,
      erp: 3.8,
      turnPct: 90,
      margin: -1,
      etf: -1,
      m1m2: -1.2,
      shibor: 2.05,
      policy: false,
      top1: 21,
      tmt: 43,
      bias: 48,
      aboveMa20: false,
      aboveMa60: false,
      breadth: 31,
      us10y: 4.8,
      dxy: 106,
    },
  },
];

export function bandOdds(i: Inputs): Odds {
  if (i.pe <= 14.8 || (i.dy >= 3.5 && i.erp >= 6.5 && i.pe <= 16)) return "deep";
  if (i.pe <= 16.5 && (i.dy >= 3.1 || i.erp >= 6)) return "cheap";
  if (i.pe >= 20.2 || (i.pe >= 19.2 && i.dy < 2.85)) return "expensive";
  return "fair";
}

export function bandPhase(i: Inputs): Phase {
  const hot = i.top1 >= 16 || i.tmt >= 36 || i.bias >= 32 || i.turnPct >= 82;
  const rollover = i.margin < 0 || i.etf < 0;
  if (hot && rollover && !i.aboveMa20 && i.breadth < 42) return "broken";
  if (
    (hot && rollover) ||
    (i.turnPct >= 85 && i.margin < 0) ||
    (i.etf < 0 && i.bias >= 28 && i.turnPct >= 70)
  ) {
    return "topping";
  }

  const notHot = i.turnPct < 75 && i.top1 < 16 && i.tmt < 36 && i.bias < 30;
  const domesticEase = i.policy || i.m1m2 >= -1 || i.shibor <= 1.55;
  const riskIn = i.margin > 0 && i.etf > 0;
  if ((i.policy && i.margin >= 0 && i.etf >= 0) || riskIn) {
    if (domesticEase && notHot && i.breadth >= 46 && i.aboveMa60) return "expand";
  }

  const stopped = i.margin >= 0 && i.etf >= 0;
  const notTight = i.shibor < 2.15 && i.m1m2 > -3.4;
  if (stopped && (i.policy || notTight) && i.turnPct < 72 && i.top1 < 16) return "stabilize";
  return "contract";
}

function trancheWeights(odds: Odds): [number, number, number, number] {
  if (odds === "deep") return [10, 10, 8, 8];
  if (odds === "cheap") return [8, 10, 8, 0];
  if (odds === "fair") return [6, 8, 0, 0];
  return [0, 0, 0, 0];
}

function buyCount(phase: Phase, odds: Odds, stopAdd: boolean, externalCap: boolean, aboveMa60: boolean): number {
  if (odds === "expensive") return 0;
  if (phase === "contract" || phase === "topping" || phase === "broken") return 0;
  if (phase === "stabilize") return 1;
  if (stopAdd || externalCap) return 2;
  if (odds === "fair") return 2;
  if (!aboveMa60) return 2;
  if (odds === "cheap") return 3;
  return 4;
}

function shouldStopAdd(i: Inputs, phase: Phase, odds: Odds): boolean {
  if (odds === "expensive" || phase === "topping" || phase === "broken") return true;
  if (phase !== "expand") return false;
  return i.turnPct >= 68 || i.top1 >= 15 || i.tmt >= 34 || i.bias >= 24;
}

function oldReading(i: Inputs, phase: Phase): { title: string; miss: string } {
  const resonance = (i.top1 >= 18 || i.tmt >= 40) && i.etf < 0 && !i.aboveMa20;
  const hot = i.pe >= 20.2 || i.turnPct >= 75 || i.top1 >= 18;
  const deepBuy = i.pe <= 14.5 || (i.pe <= 16 && i.dy >= 3.3 && i.turnPct <= 25);
  const valueBuy = i.pe <= 16 || i.dy >= 3.3;

  if (resonance) {
    return {
      title: "红灯清仓",
      miss: "旧卡把清仓绑在破位之后。牛很短，等均线共振时，前一段利润往往已经还回去了。",
    };
  }
  if (hot) {
    return {
      title: "黄灯减半",
      miss: "要成交分位、拥挤或估值先过线。水已经拐头、价格还强的时候，旧卡经常仍显示未触发。",
    };
  }
  if (deepBuy) {
    return {
      title: "满格重击",
      miss: "极低 PE 被当成抄底完成。熊很长，一次打满就没有后面的子弹。",
    };
  }
  if (valueBuy && phase === "contract") {
    return {
      title: "估值触发建仓",
      miss: "股息和 PE 到线就加波段，不看流动性是否还在变差。便宜可以维持很久。",
    };
  }
  if (phase === "stabilize") {
    return {
      title: "守子弹磨底",
      miss: "止缩还没到恐慌满分，旧卡继续空等，第一批买点被跳过。",
    };
  }
  if (phase === "topping") {
    return {
      title: "逃顶未触发",
      miss: "分数和破位都还没满。新纪律在这一步已经开始卖。",
    };
  }
  return {
    title: "守子弹 / 未触发",
    miss: "旧卡中段往往既不喊买也不喊卖，定投会在放量以后继续打满。",
  };
}

function buySteps(
  weights: number[],
  count: number,
  phase: Phase,
  odds: Odds,
  stopAdd: boolean,
): Step[] {
  const rules = [
    "熊市默认状态结束后的第一笔。水不再变差即可，不等情绪冰点，也不等站上均线。",
    "两融与宽基份额一起转正，或宽货币已经落地并且价格站上 MA60，才允许第二笔。",
    "只在赔率便宜时开放。仍然不是最后一笔。",
    "只在深值开放。打完以后现金仍不得低于 12%。",
  ];
  const names = ["第一批", "第二批", "第三批", "预备队"];
  return names.map((name, idx) => {
    const weight = weights[idx] ?? 0;
    if (weight === 0 || odds === "expensive") {
      return { id: `b${idx}`, name, rule: rules[idx] ?? "", weight, tone: "off" as const, mark: "这档赔率不开" };
    }
    if (phase === "topping" || phase === "broken") {
      return { id: `b${idx}`, name, rule: rules[idx] ?? "", weight, tone: "off" as const, mark: "卖出阶段，停止开仓" };
    }
    if (idx < count) {
      if (stopAdd) {
        return { id: `b${idx}`, name, rule: rules[idx] ?? "", weight, tone: "hold" as const, mark: "已有则拿着，不再加" };
      }
      if (idx === count - 1) {
        return { id: `b${idx}`, name, rule: rules[idx] ?? "", weight, tone: "now" as const, mark: "本周只做这一批" };
      }
      return { id: `b${idx}`, name, rule: rules[idx] ?? "", weight, tone: "hold" as const, mark: "可持有" };
    }
    return { id: `b${idx}`, name, rule: rules[idx] ?? "", weight, tone: "wait" as const, mark: "还没到" };
  });
}

function sellSteps(i: Inputs, phase: Phase, stopAdd: boolean): Step[] {
  const s1: StepTone = phase === "topping" || phase === "broken" ? "done" : stopAdd ? "now" : "wait";
  const s2: StepTone = phase === "broken" || (phase === "topping" && !i.aboveMa20) ? "done" : phase === "topping" ? "now" : "wait";
  const s3on = phase === "topping" && !i.aboveMa20 && i.breadth >= 42;
  const s3: StepTone = phase === "broken" ? "done" : s3on ? "now" : "wait";
  const s4: StepTone = phase === "broken" || (phase === "topping" && !i.aboveMa20 && (i.top1 >= 18 || i.tmt >= 40)) ? "now" : "wait";
  const mark = (tone: StepTone, active: string) =>
    tone === "now" ? active : tone === "done" ? "已过" : "未到";
  return [
    {
      id: "s1",
      name: "停止买入",
      rule: "放量、单行业或泛科技占比抬头就停。牛可以很短，最后一段不赚也没关系。",
      weight: 0,
      tone: s1,
      mark: mark(s1, "从这一周起不再加"),
    },
    {
      id: "s2",
      name: "卖出第一批",
      rule: "两融或宽基份额拐头、价格却还在 20 日线上。卖在强势里，不猜高点。",
      weight: 0,
      tone: s2,
      mark: mark(s2, "先减一批"),
    },
    {
      id: "s3",
      name: "再卖一批",
      rule: "广度转差或跌破 20 日线，确认水不是一天的噪音。",
      weight: 0,
      tone: s3,
      mark: mark(s3, "再减一批"),
    },
    {
      id: "s4",
      name: "波段清零",
      rule: "拥挤和失血叠在一起。只清沪深300 / A500 波段，红利底仓和海外卫星不动。",
      weight: 0,
      tone: s4,
      mark: mark(s4, "波段退出"),
    },
  ];
}

export function assess(i: Inputs): Assessment {
  const odds = bandOdds(i);
  const phase = bandPhase(i);
  const externalCap = i.us10y >= 4.7 && i.dxy >= 105.5 && (phase === "expand" || phase === "stabilize");
  const stopAdd = shouldStopAdd(i, phase, odds);
  const weights = trancheWeights(odds);
  const count = buyCount(phase, odds, stopAdd, externalCap, i.aboveMa60);

  let dividend = odds === "deep" ? 25 : odds === "cheap" ? 24 : odds === "expensive" ? 20 : 22;
  let global = odds === "deep" ? 12 : odds === "expensive" || phase === "topping" || phase === "broken" ? 18 : 15;
  if (phase === "topping") dividend = Math.min(dividend, 20);
  if (phase === "broken") dividend = 16;

  let swing = weights.slice(0, count).reduce((sum, w) => sum + w, 0);
  if (phase === "topping" && i.aboveMa20) swing = odds === "expensive" ? 8 : 10;
  if (phase === "broken" || (phase === "topping" && !i.aboveMa20)) swing = 0;

  let cash = 100 - dividend - swing - global;
  if (cash < 12) {
    swing = Math.max(0, swing - (12 - cash));
    cash = 100 - dividend - swing - global;
  }

  const layers = { cash, dividend, swing, global };
  const buy = buySteps(weights, count, phase, odds, stopAdd);
  const sell = sellSteps(i, phase, stopAdd);
  const frontier = buy.find((s) => s.tone === "now");
  const old = oldReading(i, phase);

  let actionTitle = "守住底仓";
  let todayLabel = "今天不加不减";
  let week = "流动性还在变差，或赔率已经不好。波段仓保持为空，红利和海外继续承担分散，子弹放在短债。";

  if (phase === "broken" || (phase === "topping" && !i.aboveMa20)) {
    actionTitle = "波段退出";
    todayLabel = "分两笔卖到 0%";
    week = "波段仓分两笔减到零。红利底仓和海外卫星不动，也不要在反弹里把波段加回去。";
  } else if (phase === "topping") {
    actionTitle = "先卖一批";
    todayLabel = `波段降到 ${swing}%`;
    week = `价格还在 20 日线上方。若波段高于 ${swing}%，先卖掉高出的部分，分两笔，不猜最高点。卖完不再加。`;
  } else if (phase === "expand" && stopAdd) {
    actionTitle = "停买，让利润跑";
    todayLabel = "加仓关闭";
    week = `放量或拥挤已经出现。波段上限停在 ${swing}%，不减，但任何新买都停止，直到水自己拐头。`;
  } else if (phase === "stabilize" || (phase === "expand" && frontier)) {
    actionTitle = phase === "stabilize" ? "只打第一批" : "只补一批";
    const lot = frontier?.weight ?? 0;
    todayLabel = lot > 0 ? `今天至多 +${lot}%` : "不加";
    const cheapWait = odds === "cheap" || odds === "deep";
    if (odds === "deep" && phase === "expand") {
      week = `本阶段波段上限是 ${swing}%，那是几批走完的结果，不是今天的量。今天只补 ${lot} 个点，现金留在 ${cash}%。`;
    } else if (!cheapWait && phase === "stabilize") {
      week = `赔率只是中性，所以第一批只有 ${lot}%。加完就停，等水确认转扩再谈下一批。不要因为怕踏空改成一次买完。`;
    } else {
      week = `今天只动 ${lot} 个点，目标是把波段慢慢放到 ${swing}% 以内。熊市很长，下一批必须看到水继续变好。`;
    }
  } else if (phase === "contract" && (odds === "cheap" || odds === "deep")) {
    actionTitle = "便宜，但还不能买波段";
    todayLabel = "波段 +0";
    week = `赔率已经${odds === "deep" ? "极好" : "不差"}，流动性仍在收缩。只把红利维持在 ${dividend}%，波段一批都不打。等两融和宽基份额至少不再流出。`;
  } else if (phase === "contract") {
    actionTitle = "守住底仓";
    todayLabel = "波段 +0";
    week = "这是 A 股多数时间的默认状态。不加波段，红利拿着，短债装子弹。";
  }

  const reasons: string[] = [];
  reasons.push(
    `赔率看全指 PE ${i.pe.toFixed(1)}x、股息 ${i.dy.toFixed(2)}%、ERP ${i.erp.toFixed(1)}%，只决定每批多大、波段最高到哪，不决定今天买不买。`,
  );
  const flowBits = [
    i.margin < 0 ? "两融在收缩" : i.margin > 0 ? "两融在扩张" : "两融走平",
    i.etf < 0 ? "宽基份额净赎回" : i.etf > 0 ? "宽基份额净申购" : "宽基份额走平",
    i.policy ? "宽货币已落地" : "没有新的宽货币",
  ];
  reasons.push(`流动性相位看方向，不看绝对金额：${flowBits.join("，")}。成交处于近一年 ${Math.round(i.turnPct)}% 分位。`);
  if (externalCap) reasons.push("美债和美元一起偏紧，加仓停在前两批，外部因素只减速，不单独触发卖出。");
  else if (phase === "topping" && i.aboveMa20) reasons.push("卖出条件是水先坏、价还没坏。跌破均线只负责后面几批，不负责第一批。");
  else reasons.push("海外卫星和红利底仓不参与择时。波段只做沪深300或中证A500，不做拥挤单票和微盘。");

  const actionDetail =
    phase === "contract"
      ? "封闭市场的底通常是一个区间，不是一根针。收缩期的正确动作是等水停，而不是找最低点。"
      : phase === "stabilize"
        ? "止缩是第一买点。它看起来不够恐慌，所以旧分数卡几乎永远会错过。"
        : phase === "expand" && !stopAdd
          ? "水已经转好。仓位沿着批次上移，任何一周都只上一档。"
          : phase === "expand"
            ? "牛市中段最常见的错误是把定投继续打满。停买本身就是动作。"
            : phase === "topping"
              ? "顶部不是一个分数。水拐头的那一周，就是开始卖的那一周。"
              : "退潮只清理波段。分散后的底仓留下来，才有下一轮熊市的筹码。";

  return {
    odds,
    phase,
    oddsLabel: ODDS_LABEL[odds],
    phaseLabel: PHASE_LABEL[phase],
    actionTitle,
    actionDetail,
    week,
    todayLabel,
    layers,
    chinaEquity: dividend + swing,
    buy,
    sell,
    reasons,
    oldTitle: old.title,
    oldMiss: old.miss,
    externalCap,
    stopAdd,
  };
}

export function pathSketch(): { stage: string; next: number; old: number }[] {
  const oldSwing: Record<string, number> = { bear: 30, stab: 0, deep: 45, mid: 45, tail: 45, break: 0 };
  return PRESETS.map((p) => ({
    stage: p.stage,
    next: assess(p.inputs).layers.swing,
    old: oldSwing[p.id] ?? 0,
  }));
}
