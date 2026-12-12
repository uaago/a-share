"""低β时代中国权益投资框架监测系统核心数据模型（全指标附带可验证数据源溯源）。"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

LOCAL_TZ = timezone(timedelta(hours=8))


@dataclass
class SourceEvidence:
    """单个数据点的可验证信息源头元数据。"""

    source_name: str  # 权威机构或公开数据平台名称
    source_url: str  # 面向人类浏览器打开核验的网页链接
    api_url: str = ""  # 程序实际请求的原始接口 URL（便于 curl / 审计复现）
    as_of: str = ""  # 数据所属交易日或报告期（如 2026-11-25 / 2026年10月）
    fetched_at: str = ""  # 实际抓取时间（北京时间 YYYY-MM-DD HH:MM:SS）
    formula: str = ""  # 计算口径与代理说明
    raw_excerpt: str = ""  # 关键原始读数摘要


@dataclass
class MetricPoint:
    """带完整溯源、状态与格式化输出的单指标观测值。"""

    metric_id: str
    category: str  # valuation / crowding / national_team / sentiment / liquidity / earnings / hk_switch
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
    group: str  # A股宽基 / 红利低波 / 港股风向 / 全球与商品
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
class PositionBlueprint:
    """四层哑铃+赔率动态仓位映射结果。"""

    regime_name: str
    regime_badge: str
    regime_color: str
    trigger_reason: str
    layer1_safe_bond: str  # 第一层：安全垫短债/货基
    layer2_dividend: str  # 第二层：高FCF红利底仓
    layer3_valuation_swing: str  # 第三层：中资股估值赔率波段仓
    layer4_global_satellite: str  # 第四层：全球分散与抗通胀卫星
    total_china_equity: str  # 中资总权益 = 第二层 + 第三层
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
    trigger_label: str  # 例如：首次部署汇总打分 / 周一例行打分 / 周四例行打分 / 周日复盘打分
    bottom_card: ScorecardResult
    top_card: ScorecardResult
    position_plan: PositionBlueprint
    hk_sniper: HkSniperStatus
    indices: list[IndexSnapshot]
    etf_flows: list[EtfFlowItem]
    top_industries: list[IndustryShareItem]
    metrics: dict[str, MetricPoint]
    paradigm_checks: list[ParadigmCheckItem]
    policy_news: list = field(default_factory=list)
    institution_news: list = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
