"""Render a ReportContext to Markdown (方案 §11, the 10 sections)."""

from __future__ import annotations

from jinja2 import Template

from crypto_analyze.contracts import ReportContext

_TEMPLATE = Template(
    """# {{ token.get('symbol', '?') }} 分析报告

_生成时间: {{ ctx.generated_at.isoformat() }} · 数据完整度: {{ '%.0f' % (ctx.data_completeness * 100) }}%_
{% if ctx.missing_data %}
> ⚠️ **数据缺失**: {{ ctx.missing_data | join('、') }} 维度本次无可用数据，相关结论已降权，请人工复核。
{% endif %}

## 1. 结论摘要
{% if ctx.score %}- 综合评分: **{{ '%.1f' % ctx.score.total }} / 100** · 风险等级: **{{ ctx.score.risk_level }}**
{% endif %}- {{ ctx.conclusion or '（待人工复核）' }}
{% if ctx.data_completeness < 0.6 %}- ⚠️ 数据完整度不足 60%，结论仅供参考，不构成强方向判断。{% endif %}

## 2. 价格与成交量
{% if ctx.market_snapshot %}- 现价: {{ ctx.market_snapshot.price }}（来源: {{ ctx.market_snapshot.source }}, as_of: {{ ctx.market_snapshot.as_of.isoformat() }}）
- 24h 涨跌: {{ '%.2f' % ctx.market_snapshot.change_24h }}%
- 24h 成交量: {{ ctx.market_snapshot.volume_24h }}
- 波动率: {{ '%.4f' % ctx.market_snapshot.volatility }}
{% else %}- 无行情数据。
{% endif %}

## 3. 技术指标
{% if ctx.technical_summary %}- 趋势: {{ ctx.technical_summary.trend }}
- RSI(14): {{ ctx.technical_summary.rsi_14 if ctx.technical_summary.rsi_14 is not none else 'n/a' }}
- MACD 信号: {{ ctx.technical_summary.macd_signal }}
- 支撑位: {{ ctx.technical_summary.support_levels | join(', ') or 'n/a' }}
- 阻力位: {{ ctx.technical_summary.resistance_levels | join(', ') or 'n/a' }}
{% else %}- 无技术指标数据。
{% endif %}

## 4. 链上资金流
{% if ctx.onchain_summary and ctx.onchain_summary.available %}- 交易所净流入: {{ ctx.onchain_summary.exchange_netflow }}
- 活跃地址变化: {{ ctx.onchain_summary.active_addresses_change }}
- 巨鲸活动: {{ ctx.onchain_summary.whale_activity | length }} 笔
{% else %}- 链上数据缺失或不可用。
{% endif %}

## 5. 钱包追踪
{% if ctx.wallet_events %}{% for e in ctx.wallet_events %}- {{ e.get('summary', e) }}
{% endfor %}{% else %}- 无跟踪钱包事件。
{% endif %}

## 6. 新闻与叙事
{% if ctx.news_events %}{% for n in ctx.news_events %}- {{ n.get('title', n) }}（{{ n.get('source', '?') }}）
{% endfor %}{% else %}- 无相关新闻。
{% endif %}

## 7. 风险提示
{% if ctx.risk_flags %}{% for r in ctx.risk_flags %}- {{ r }}
{% endfor %}{% else %}- 暂无显著风险标记。
{% endif %}

## 8. 触发条件
{% if ctx.triggers %}{% for t in ctx.triggers %}- {{ t }}
{% endfor %}{% else %}- （未指定）
{% endif %}

## 9. 失效条件
{% if ctx.invalidations %}{% for iv in ctx.invalidations %}- {{ iv }}
{% endfor %}{% else %}- （未指定）
{% endif %}

## 10. 数据来源
{% if ctx.evidence %}{% for ev in ctx.evidence %}- {{ ev.claim }} — {{ ev.source }}{% if ev.as_of %} ({{ ev.as_of.isoformat() }}){% endif %}
{% endfor %}{% else %}- 无显式证据条目。
{% endif %}
"""
)


def render_markdown(ctx: ReportContext) -> str:
    return _TEMPLATE.render(ctx=ctx, token=ctx.token)
