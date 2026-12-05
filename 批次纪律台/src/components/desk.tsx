import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { assess, pathSketch, PRESETS, type Bias, type Inputs, type Step } from "@/lib/discipline";

const TONE: Record<Step["tone"], string> = {
  now: "border-pine bg-pine-soft",
  hold: "border-line bg-card",
  wait: "border-line bg-card",
  off: "border-line bg-paper opacity-70",
  done: "border-line bg-paper-deep",
};

const MARK: Record<Step["tone"], string> = {
  now: "text-pine",
  hold: "text-ink",
  wait: "text-muted",
  off: "text-muted",
  done: "text-sell",
};

export function Desk() {
  const [presetId, setPresetId] = useState(PRESETS[1]?.id ?? "stab");
  const [inputs, setInputs] = useState<Inputs>(PRESETS[1]?.inputs ?? PRESETS[0].inputs);
  const view = useMemo(() => assess(inputs), [inputs]);
  const path = useMemo(() => pathSketch(), []);

  function applyPreset(id: string) {
    const preset = PRESETS.find((p) => p.id === id);
    if (!preset) return;
    setPresetId(id);
    setInputs(preset.inputs);
  }

  function patch(partial: Partial<Inputs>) {
    setPresetId("custom");
    setInputs((prev) => ({ ...prev, ...partial }));
  }

  return (
    <main className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 sm:py-10">
      <header className="max-w-3xl">
        <p className="text-sm text-muted">低β框架 V3 · 封闭市场</p>
        <h1 className="mt-2 font-serif text-4xl leading-tight text-ink sm:text-5xl">批次纪律台</h1>
        <p className="mt-4 text-base text-ink">
          A 股牛短熊长，底和顶都不是一个可以打分打出来的点。赔率只决定你最多能买多少，流动性决定这一周动哪一批。
          熊市里水一停止变差就小买；牛市里水一拐头、价格还没破就小卖。
        </p>
      </header>

      <div className="mt-6 flex gap-2 overflow-x-auto pb-1">
        {PRESETS.map((p) => {
          const on = p.id === presetId;
          return (
            <button
              key={p.id}
              type="button"
              onClick={() => applyPreset(p.id)}
              className={`min-h-11 shrink-0 rounded-lg border px-3 py-2 text-left ${on ? "border-ink bg-ink text-on-ink" : "border-line bg-card text-ink"}`}
            >
              <span className="block text-sm font-medium">{p.name}</span>
              <span className={`mt-0.5 block text-xs ${on ? "text-on-ink" : "text-muted"}`}>{p.hint}</span>
            </button>
          );
        })}
      </div>

      <section className="mt-6 rounded-lg bg-ink px-5 py-6 text-on-ink sm:px-7">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-sm text-on-ink">
              {view.phaseLabel} · {view.oddsLabel}
            </p>
            <h2 className="mt-1 font-serif text-4xl leading-none">{view.actionTitle}</h2>
          </div>
          <p className="rounded-lg bg-brass px-3 py-2 text-sm text-on-brass">{view.todayLabel}</p>
        </div>
        <p className="mt-4 max-w-3xl text-sm leading-relaxed text-on-ink">{view.week}</p>
        <p className="mt-2 max-w-3xl text-sm text-on-ink">{view.actionDetail}</p>
      </section>

      <Allocation layers={view.layers} china={view.chinaEquity} />

      <section className="mt-6 grid gap-4 lg:grid-cols-2">
        <Ladder title="买入：熊里分批，不找最低点" steps={view.buy} side="buy" />
        <Ladder title="卖出：水先拐就减，不等破位" steps={view.sell} side="sell" />
      </section>

      <section className="mt-6 grid gap-4 lg:grid-cols-12">
        <div className="rounded-lg border border-line bg-card p-4 lg:col-span-7">
          <h3 className="font-serif text-2xl">同一段行情，两条路径</h3>
          <p className="mt-1 text-sm text-muted">
            纵轴是波段仓，不是总权益。旧卡在便宜时一次抬上去，在水拐头时还拿着，破位才清。新纪律早买一小笔，早卖一小笔。
          </p>
          <div className="mt-4 h-56">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={path} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                <CartesianGrid stroke="var(--color-line)" vertical={false} />
                <XAxis dataKey="stage" tick={{ fill: "var(--color-muted)", fontSize: 12 }} axisLine={false} tickLine={false} />
                <YAxis unit="%" width={36} tick={{ fill: "var(--color-muted)", fontSize: 12 }} axisLine={false} tickLine={false} />
                <Tooltip
                  formatter={(value, name) => [
                    `${value ?? ""}%`,
                    name === "next" ? "新纪律" : "旧打分卡",
                  ]}
                />
                <Line type="monotone" dataKey="old" name="old" stroke="var(--color-sell)" strokeWidth={2} dot={false} isAnimationActive={false} />
                <Line type="monotone" dataKey="next" name="next" stroke="var(--color-pine)" strokeWidth={2.5} dot={false} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
          <div className="mt-2 flex gap-4 text-xs text-muted">
            <span className="text-sell">旧打分卡</span>
            <span className="text-pine">新纪律</span>
          </div>
        </div>

        <div className="rounded-lg border border-line bg-card p-4 lg:col-span-5">
          <h3 className="font-serif text-2xl">和旧 12 分卡的差别</h3>
          <p className="mt-3 text-sm text-muted">旧口径此刻大概会说</p>
          <p className="mt-1 font-serif text-2xl text-sell">{view.oldTitle}</p>
          <p className="mt-3 text-sm leading-relaxed text-ink">{view.oldMiss}</p>
          <ul className="mt-4 space-y-3 border-t border-line pt-4 text-sm leading-relaxed">
            {view.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </div>
      </section>

      <section className="mt-6 rounded-lg border border-line bg-card px-4 py-2 sm:px-5">
        <h3 className="py-3 font-serif text-2xl">用你自己的读数</h3>
        <p className="pb-2 text-sm text-muted">拖动以后按当前相位重算。这些就是原来邮件里的同一批指标，只是不再合成一个抄底分和逃顶分。</p>
        <div className="grid gap-x-8 lg:grid-cols-2">
          <fieldset className="min-w-0 border-0 p-0">
            <legend className="pt-2 text-sm text-muted">赔率，只决定上限</legend>
            <Range label="中证全指 PE" value={inputs.pe} min={12} max={24} step={0.1} unit="x" onChange={(pe) => patch({ pe })} />
            <Range label="沪深300股息" value={inputs.dy} min={2} max={4.5} step={0.05} unit="%" onChange={(dy) => patch({ dy })} />
            <Range label="沪深300 ERP" value={inputs.erp} min={2} max={9} step={0.1} unit="%" onChange={(erp) => patch({ erp })} />
            <legend className="pt-4 text-sm text-muted">流动性，决定批次</legend>
            <Range label="成交额 250 日分位" value={inputs.turnPct} min={5} max={98} step={1} unit="%" onChange={(turnPct) => patch({ turnPct })} />
            <Range label="M1−M2 剪刀差" value={inputs.m1m2} min={-6} max={3} step={0.1} unit="pct" onChange={(m1m2) => patch({ m1m2 })} />
            <Range label="SHIBOR 隔夜" value={inputs.shibor} min={1} max={3} step={0.05} unit="%" onChange={(shibor) => patch({ shibor })} />
            <BiasRow label="两融边际" value={inputs.margin} onChange={(margin) => patch({ margin })} />
            <BiasRow label="宽基 ETF 份额" value={inputs.etf} onChange={(etf) => patch({ etf })} />
            <Toggle on={inputs.policy} label="宽货币已落地" onChange={(policy) => patch({ policy })} />
          </fieldset>
          <fieldset className="min-w-0 border-0 p-0">
            <legend className="pt-2 text-sm text-muted">拥挤与趋势</legend>
            <Range label="最大行业 5 日成交占比" value={inputs.top1} min={6} max={28} step={0.1} unit="%" onChange={(top1) => patch({ top1 })} />
            <Range label="泛科技 TMT 5 日占比" value={inputs.tmt} min={15} max={55} step={0.5} unit="%" onChange={(tmt) => patch({ tmt })} />
            <Range label="主线相对 MA250 乖离" value={inputs.bias} min={-15} max={60} step={1} unit="%" onChange={(bias) => patch({ bias })} />
            <Range label="上涨家数占比" value={inputs.breadth} min={20} max={80} step={1} unit="%" onChange={(breadth) => patch({ breadth })} />
            <div className="flex flex-wrap gap-2 py-3">
              <Toggle on={inputs.aboveMa20} label="宽基在 MA20 上" onChange={(aboveMa20) => patch({ aboveMa20 })} />
              <Toggle on={inputs.aboveMa60} label="宽基在 MA60 上" onChange={(aboveMa60) => patch({ aboveMa60 })} />
            </div>
            <legend className="pt-2 text-sm text-muted">外部约束，只减速</legend>
            <Range label="美债 10Y" value={inputs.us10y} min={3.2} max={5.4} step={0.05} unit="%" onChange={(us10y) => patch({ us10y })} />
            <Range label="美元指数" value={inputs.dxy} min={96} max={112} step={0.1} unit="" onChange={(dxy) => patch({ dxy })} />
          </fieldset>
        </div>
      </section>

      <footer className="mt-6 pb-8 text-xs leading-relaxed text-muted">
        四层仓位始终同时存在：短债装子弹，红利底仓穿越熊市，波段只做沪深300或中证A500，海外和黄金不跟 A 股信号摇摆。
        这是个人复盘纪律，不是买卖建议，也不预测指数点位。
      </footer>
    </main>
  );
}

function Allocation({ layers, china }: { layers: { cash: number; dividend: number; swing: number; global: number }; china: number }) {
  const parts = [
    { key: "cash", name: "短债", value: layers.cash, bar: "bg-paper-deep text-ink", swatch: "bg-paper-deep" },
    { key: "div", name: "红利底仓", value: layers.dividend, bar: "bg-pine text-on-pine", swatch: "bg-pine" },
    { key: "swing", name: "波段", value: layers.swing, bar: "bg-brass text-on-brass", swatch: "bg-brass" },
    { key: "global", name: "海外", value: layers.global, bar: "bg-ink text-on-ink", swatch: "bg-ink" },
  ];
  return (
    <div className="mt-4">
      <div className="flex h-12 overflow-hidden rounded-lg border border-line">
        {parts.map((p) =>
          p.value > 0 ? (
            <div key={p.key} style={{ width: `${p.value}%` }} className={`flex items-center justify-center text-xs ${p.bar}`}>
              {p.value >= 12 ? <span className="num">{p.value}</span> : null}
            </div>
          ) : null,
        )}
      </div>
      <div className="mt-3 flex flex-wrap gap-x-4 gap-y-2 text-xs text-muted">
        {parts.map((p) => (
          <span key={p.key} className="inline-flex items-center gap-1.5">
            <i className={`inline-block h-2.5 w-2.5 ${p.swatch}`} />
            {p.name} <span className="num">{p.value}%</span>
          </span>
        ))}
        <span>
          中资权益 <span className="num">{china}%</span>
        </span>
      </div>
    </div>
  );
}

function Ladder({ title, steps, side }: { title: string; steps: Step[]; side: "buy" | "sell" }) {
  return (
    <section className="rounded-lg border border-line bg-card p-4">
      <h3 className="font-serif text-2xl">{title}</h3>
      <ol className="mt-3 space-y-2">
        {steps.map((s, idx) => (
          <li key={s.id} className={`rounded-lg border px-3 py-3 ${TONE[s.tone]}`}>
            <div className="flex items-baseline justify-between gap-3">
              <p className="text-sm font-medium">
                <span className="num mr-2 text-muted">{idx + 1}</span>
                {s.name}
                {side === "buy" && s.weight > 0 ? <span className="num text-muted"> · {s.weight}%</span> : null}
              </p>
              <span className={`shrink-0 text-xs ${MARK[s.tone]}`}>{s.mark}</span>
            </div>
            <p className="mt-1 text-sm text-muted">{s.rule}</p>
          </li>
        ))}
      </ol>
    </section>
  );
}

function Range({
  label,
  value,
  min,
  max,
  step,
  unit,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  unit: string;
  onChange: (value: number) => void;
}) {
  const shown = step < 1 ? value.toFixed(step < 0.1 ? 2 : 1) : String(Math.round(value));
  return (
    <label className="block border-b border-line py-3">
      <span className="flex items-baseline justify-between gap-3 text-sm">
        <span>{label}</span>
        <span className="num">
          {shown}
          {unit}
        </span>
      </span>
      <input
        className="mt-1"
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        aria-label={label}
        onChange={(e) => onChange(Number(e.target.value))}
      />
    </label>
  );
}

function BiasRow({ label, value, onChange }: { label: string; value: Bias; onChange: (value: Bias) => void }) {
  const opts: { v: Bias; t: string }[] = [
    { v: -1, t: "收缩" },
    { v: 0, t: "走平" },
    { v: 1, t: "扩张" },
  ];
  return (
    <div className="border-b border-line py-3">
      <p className="text-sm">{label}</p>
      <div className="mt-2 grid grid-cols-3 gap-2">
        {opts.map((o) => (
          <button
            key={o.v}
            type="button"
            aria-pressed={value === o.v}
            onClick={() => onChange(o.v)}
            className={`min-h-11 rounded-lg border text-sm ${value === o.v ? "border-ink bg-ink text-on-ink" : "border-line bg-paper text-ink"}`}
          >
            {o.t}
          </button>
        ))}
      </div>
    </div>
  );
}

function Toggle({ on, label, onChange }: { on: boolean; label: string; onChange: (value: boolean) => void }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={() => onChange(!on)}
      className={`my-2 min-h-11 rounded-lg border px-3 text-sm ${on ? "border-ink bg-ink text-on-ink" : "border-line bg-paper text-ink"}`}
    >
      {label}
      {on ? "：是" : "：否"}
    </button>
  );
}
