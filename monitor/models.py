"""低β时代个人投资者“无KPI·买低卖高”中国权益框架 V3.0 核心数据模型（全指标可验证溯源）。"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

LOCAL_TZ = timezone(timedelta(hours=8))


@dataclass
class SourceEvidence:
    """单个数据点的可验证信息源头元数据。"""

    source_name: str  # 权威机构或公开数据平台名称
    source_url: str  # 面向人类浏览器打开核验的网页链接
    api_url: str = ""  # 程序实际请求的原始接口 URL（便于 curl / 审计复现）
    as_of: str = ""  # 数据所属交易日或报告期（如 2026-12-14 / 2026年11月）
    fetched_at: str = ""  # 实际抓取时间（北京时间 YYYY-MM-DD HH:MM:SS）
    formula: str = ""  # 计算口径与代理说明
    raw_excerpt: str = ""  # 关键原始读数摘要


@dataclass
class MetricPoint:
    """带完整溯源、状态与格式化输出的单指标观测值。"""

    metric_id: str
    category: str  # dividend_core / offensive_val / valuation / crowding / national_team / sentiment / liquidity / earnings / hk_switch
    name: str
    value: float | None
    unit: str = ""
    formatted_value: str = "N/A"
    status: str = "live"  # live / fallback / cached / unavailable
    evidence: SourceEvidence = field(
        default_factory=lambda: SourceEvidence(source_name="未知", source_url="")
    )
    note: str = ""

    @property
    def available(self) -> bool:
        return self.value is not None and self.status != "unavailable"


@dataclass
class IndexSnapshot:
    """宽基/红利/全球指数行情与均线状态（含 MA250 乖离率）。"""

    secid: str
    code: str
    name: str
    group: str
    price: float
    change_pct: float
    change_val: float
    ma5: float | None = None
    ma20: float | None = None
    ma60: float | None = None
    ma250: float | None = None
    bias_ma250_pct: float | None = None
    gain_60d_pct: float | None = None
    gain_20d_pct: float | None = None
    below_ma20: bool | None = None
    trend_note: str = ""
    source_url: str = ""
    api_url: str = ""
    as_of: str = ""
    range_52w: dict | None = None
    ma180: float | None = None
    close_5d_ago: float | None = None


@dataclass
class EtfFlowItem:
    """核心国家队宽基 ETF 份额与估算净申赎详情。"""

    code: str
    name: str
    exchange: str  # SSE / SZSE
    price: float
    latest_date: str
    latest_shares_wan: float  # 最新总份额（万份）
    delta_2w_wan: float | None = None
    flow_2w_yi: float | None = None  # 近2周估算净申赎（亿元）
    delta_4w_wan: float | None = None
    flow_4w_yi: float | None = None  # 近4周估算净申赎（亿元）
    delta_6w_wan: float | None = None
    flow_6w_yi: float | None = None  # 近6周估算净申赎（亿元）
    vol_spike_ratio: float | None = None  # 近5日日均成交额 / 近20日日均成交额
    basis_note: str = ""  # 口径说明（SSE官方日度历史 / SZSE最新+本地记录）
    source_url: str = ""
    api_url: str = ""


@dataclass
class IndustryShareItem:
    """申万一级行业成交额占比明细。"""

    bk_code: str
    name: str
    is_tmt: bool
    turnover_1d_yi: float
    share_1d_pct: float
    turnover_5d_yi: float | None = None
    share_5d_pct: float | None = None
    change_pct: float = 0.0
    bias_ma250_pct: float | None = None
    source_url: str = ""


@dataclass
class DimensionScore:
    """评分卡单个维度的得分、触发状态、依据与引用的指标 ID。"""

    code: str  # e.g. B1..B6, T1..T5
    name: str
    score: float
    max_score: float
    light: str  # green / yellow / red / neutral
    summary: str
    rule_basis: str
    metric_ids: list[str] = field(default_factory=list)
    missing_metrics: list[str] = field(default_factory=list)


@dataclass
class ScorecardResult:
    """单面（抄底或逃顶）评分卡总结果。"""

    card_type: str  # bottom / top
    title: str
    total_score: float
    max_score: float
    signal_label: str
    signal_color: str
    dimensions: list[DimensionScore] = field(default_factory=list)
    resonance_triggered: bool = False
    resonance_detail: str = ""


@dataclass
class DividendAssetScore:
    """红利压舱石专属监测卡（红利低波100 / 南方标普红利50 —— 以股息率与硬利差为核心锚）。"""

    code: str  # 930955 / 515450
    name: str
    etf_code: str  # 515100 / 515450
    dividend_yield: float | None
    dy_basis: str
    spread_vs_cn10y: float | None
    pe: float | None
    pb: float | None
    pe_5y_pct: float | None
    bias_ma250_pct: float | None
    score: float  # 0~10 股息性价比得分
    light: str  # green / yellow / red / neutral
    zone_label: str  # 高息黄金建仓 / 舒适持有定投 / 偏贵停买警戒 / 低息拥挤撤退
    suggested_action: str
    capacity_warning: str  # 防“大资金拥挤把6%买成2%”的容量拥挤预警
    metric_ids: list[str] = field(default_factory=list)
    dpn_yoy: float | None = None  # 成分股扣非归母净利同比 (%)
    ocf_np_ratio: float | None = None  # 非金融成分净现比 OCF/NP
    fcf_np_ratio: float | None = None  # 非金融成分自由现金流/净利 FCF/NP
    ar_rev_gap: float | None = None  # 非金融成分应收−营收剪刀差 (pct)
    cash_backing_note: str = ""  # 分红现金流兜底核验结论
    score_parts: dict = field(default_factory=dict)


@dataclass
class OffensiveAssetScore:
    """进攻资产多维统一评估卡（业绩与现金流质量优先 · 防缺做空市场多头情绪博傻）。"""

    code: str
    name: str
    asset_tier: str  # 核心宽基(主攻) / 核心宽基 / 中盘弹性 / 成长弹性 / 硬科技弹性 / 港股弹性
    pe: float | None
    pe_pct: float | None
    pb: float | None
    pb_pct: float | None
    erp: float | None
    roe: float | None
    bias_ma250_pct: float | None
    below_ma20: bool | None
    valuation_score: float  # 0~2.5 历史估值分位与安全边际（防情绪定价失真，降权）
    earnings_score: float  # 0~4.0 真实扣非业绩 + 现金流兑现 + 防白条质量（第一核心权重）
    macro_liquidity_score: float  # 0~2.0 宏观政策与内外流动性
    crowding_safety_score: float  # 0~1.5 情绪出清/低拥挤安全边际
    total_buy_score: float  # 0~10 熊市左侧布局吸引力总分
    exit_pressure: float  # 0~10 牛市分批撤退压力（含无业绩博傻额外惩罚）
    light: str  # green / yellow / red / neutral
    stage_label: str  # 熊市黄金布局 / 左侧试探定投 / 中性守子弹 / 牛市撤退①档 / 牛市清仓②档
    action_plan: str
    rationale: str
    metric_ids: list[str] = field(default_factory=list)
    dpn_yoy: float | None = None  # 扣非归母净利同比 (%)
    ocf_np_ratio: float | None = None  # 净现比 OCF/NP
    fcf_np_ratio: float | None = None  # 自由现金流/净利 FCF/NP
    ar_rev_gap: float | None = None  # 应收−营收剪刀差 (pct / 白条温度)
    earnings_basis: str = ""  # 成分股穿透 / 全A非金融基线 / 宏观盈利代理
    earnings_quality_tag: str = ""  # 真业绩+真现金 / 盈利改善·留意白条 / 现金流偏弱·防博傻
    anti_bubble_flag: bool = False  # 高估且缺乏真业绩/真现金支撑警示
    score_parts: dict = field(default_factory=dict)


@dataclass
class PositionBlueprint:
    """四层“哑铃 + 周期进攻”动态仓位映射结果（强化无KPI个人优势：熊市布局、牛市分批撤退）。"""

    regime_name: str
    regime_badge: str
    regime_color: str
    trigger_reason: str
    layer1_safe_bond: str  # 第一层：安全垫短债/货基（熊市待命子弹）
    layer2_dividend: str  # 第二层：红利低波100 + 南方标普红利50（按股息率独立调节）
    layer3_valuation_swing: str  # 第三层：周期进攻仓（中证A500为主攻，牛市机械分批撤至0%）
    layer4_global_satellite: str  # 第四层：全球复利与抗通胀卫星
    total_china_equity: str  # 中资总权益 = 第二层 + 第三层
    exit_ladder_stage: str = "未触发撤退（按熊市/中性纪律执行）"
    dividend_core_guidance: str = ""
    offensive_core_guidance: str = ""
    action_discipline: list[str] = field(default_factory=list)
    checks: dict = field(default_factory=dict)


@dataclass
class HkSniperStatus:
    """港股极值反手狙击开关状态。"""

    triggered: bool
    status_label: str
    summary: str
    ah_premium: float | None
    hsi_pe: float | None
    hstech_pe: float | None
    southbound_20d_yi: float | None
    hibor_1m: float | None
    metric_ids: list[str] = field(default_factory=list)


@dataclass
class ParadigmCheckItem:
    """季末四大范式切换温度计单条观测。"""

    name: str
    current_reading: str
    threshold_rule: str
    passed: bool | None
    as_of: str
    source_name: str
    source_url: str


@dataclass
class FrameworkReport:
    """一次完整框架巡检与打分的汇总报告。"""

    generated_at: datetime
    trigger_label: str
    bottom_card: ScorecardResult
    top_card: ScorecardResult
    position_plan: PositionBlueprint
    hk_sniper: HkSniperStatus
    indices: list[IndexSnapshot]
    etf_flows: list[EtfFlowItem]
    top_industries: list[IndustryShareItem]
    metrics: dict[str, MetricPoint]
    paradigm_checks: list[ParadigmCheckItem]
    dividend_cards: list[DividendAssetScore] = field(default_factory=list)
    offensive_cards: list[OffensiveAssetScore] = field(default_factory=list)
    policy_news: list = field(default_factory=list)
    institution_news: list = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
