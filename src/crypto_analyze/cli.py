"""Command-line interface (方案 §10)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import click
from sqlalchemy import func, select

from crypto_analyze.analysis.pipeline import analyze_candles
from crypto_analyze.config import get_settings
from crypto_analyze.db.models import IngestionRun, Token
from crypto_analyze.db.store import init_db, make_engine, make_session_factory, upsert
from crypto_analyze.normalizers.market import parse_ohlcv
from crypto_analyze.observability.logging import configure_logging
from crypto_analyze.reports.html import render_html
from crypto_analyze.reports.markdown import render_markdown


def _session():
    settings = get_settings()
    engine = make_engine(settings.database_url)
    return make_session_factory(engine)(), engine


@click.group()
def cli() -> None:
    """crypto-analyze — 加密资产多维度分析。"""
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)


@cli.command("init-db")
def init_db_cmd() -> None:
    """初始化数据库表结构。"""
    _, engine = _session()
    init_db(engine)
    click.echo(f"Database initialized at {get_settings().database_url}")


@cli.command("add-token")
@click.argument("symbol")
@click.option("--chain", default="ethereum", help="链名称")
@click.option("--name", default=None, help="代币全称")
def add_token_cmd(symbol: str, chain: str, name: str | None) -> None:
    """添加一个代币。"""
    session, engine = _session()
    init_db(engine)
    upsert(
        session,
        Token,
        [{"symbol": symbol.upper(), "chain": chain, "name": name or symbol.upper()}],
    )
    tid = session.execute(
        select(Token.token_id).where(Token.symbol == symbol.upper(), Token.chain == chain)
    ).scalar_one()
    click.echo(f"Token {symbol.upper()} on {chain} stored (token_id={tid}).")


def _load_offline_candles(offline_path: str, timeframe: str, now: datetime):
    rows = json.loads(Path(offline_path).read_text(encoding="utf-8"))
    return parse_ohlcv(rows, timeframe=timeframe, now=now)


def _resolve_token_id(session, symbol: str, chain: str) -> int | None:
    return session.execute(
        select(Token.token_id).where(Token.symbol == symbol.upper(), Token.chain == chain)
    ).scalar_one_or_none()


def _live_fear_greed() -> float | None:
    """Pull the latest Fear & Greed value (keyless). Returns None on any failure."""
    from crypto_analyze.collectors.sentiment import SentimentCollector, latest_fear_greed

    try:
        return latest_fear_greed(SentimentCollector().fetch(limit=1))
    except Exception:  # noqa: BLE001 - sentiment is optional; degrade quietly
        return None


@cli.group("fetch")
def fetch_group() -> None:
    """从外部数据源采集数据并落库。"""


@fetch_group.command("sentiment")
@click.option("--limit", default=30, help="拉取最近 N 天的 Fear&Greed")
def fetch_sentiment_cmd(limit: int) -> None:
    """采集 Fear & Greed 市场情绪（无需 API key）。"""
    from crypto_analyze.collectors.sentiment import SentimentCollector

    session, engine = _session()
    init_db(engine)
    n = SentimentCollector().run(session, limit=limit)
    click.echo(f"情绪数据写入 {n} 条（来源 alternative.me）。")


@fetch_group.command("onchain")
@click.argument("symbol")
@click.option("--chain", default="ethereum")
@click.option("--contract", "contract", required=True, help="代币合约地址")
def fetch_onchain_cmd(symbol: str, chain: str, contract: str) -> None:
    """采集链上指标（需 ETHERSCAN_API_KEY）。"""
    from crypto_analyze.collectors.onchain import MissingApiKey, OnchainCollector

    session, engine = _session()
    init_db(engine)
    token_id = _resolve_token_id(session, symbol, chain)
    if token_id is None:
        raise click.ClickException(f"未找到代币 {symbol}（先 add-token）。")
    try:
        n = OnchainCollector(
            token_id=token_id, contract_address=contract, chain=chain
        ).run(session, token_id=token_id)
        click.echo(f"链上数据写入 {n} 条。")
    except MissingApiKey as exc:
        raise click.ClickException(str(exc)) from exc


@fetch_group.command("news")
@click.argument("symbol")
@click.option("--chain", default="ethereum")
@click.option("--source", "src", type=click.Choice(["rss", "cryptopanic"]), default="rss",
              help="新闻源：rss（免费默认）或 cryptopanic（需付费 key）")
@click.option("--keyword", "keywords", multiple=True,
              help="额外过滤关键词（默认用代币符号/名称）")
def fetch_news_cmd(symbol: str, chain: str, src: str, keywords: tuple[str, ...]) -> None:
    """采集相关新闻（默认免费 RSS，无需 key；可选 --source cryptopanic）。"""
    from crypto_analyze.collectors.news import NewsCollector, RSSNewsCollector
    from crypto_analyze.collectors.onchain import MissingApiKey

    session, engine = _session()
    init_db(engine)
    token_id = _resolve_token_id(session, symbol, chain)
    try:
        if src == "rss":
            kw = list(keywords) or [symbol.upper()]
            n = RSSNewsCollector(token_id=token_id, keywords=kw).run(
                session, token_id=token_id or 0
            )
            click.echo(f"新闻写入 {n} 条（免费 RSS，关键词过滤: {', '.join(kw)}）。")
        else:
            n = NewsCollector(token_id=token_id, currencies=symbol.upper()).run(
                session, token_id=token_id or 0
            )
            click.echo(f"新闻写入 {n} 条（CryptoPanic）。")
    except MissingApiKey as exc:
        raise click.ClickException(str(exc)) from exc


@fetch_group.command("wallet")
@click.argument("address")
@click.option("--chain", default="ethereum")
@click.option("--contract", "contract", default=None, help="只采集指定代币的转账")
def fetch_wallet_cmd(address: str, chain: str, contract: str | None) -> None:
    """采集钱包 ERC-20 转账历史（需 ETHERSCAN_API_KEY）。"""
    from crypto_analyze.collectors.onchain import MissingApiKey
    from crypto_analyze.collectors.wallets import WalletCollector
    from crypto_analyze.db.models import TrackedWallet

    session, engine = _session()
    init_db(engine)
    upsert(session, TrackedWallet, [{"chain": chain, "wallet_address": address.lower()}])
    try:
        n = WalletCollector(
            wallet_address=address, chain=chain, contract_address=contract
        ).run(session, token_id=0)
        click.echo(f"钱包交易写入 {n} 条。")
    except MissingApiKey as exc:
        raise click.ClickException(str(exc)) from exc


@cli.command("analyze")
@click.argument("symbol")
@click.option("--offline", "offline_path", default=None, help="离线 OHLCV fixture 路径")
@click.option("--timeframe", default="1h")
@click.option("--with-sentiment", is_flag=True, help="实时拉取 Fear&Greed 接入评分（无需 key）")
def analyze_cmd(symbol: str, offline_path: str | None, timeframe: str, with_sentiment: bool) -> None:
    """分析代币并输出评分摘要。"""
    now = datetime.now(UTC)
    if not offline_path:
        raise click.ClickException(
            "MVP: 请用 --offline <fixture.json> 提供行情数据（在线行情采集稍后接入）。"
        )
    candles = _load_offline_candles(offline_path, timeframe, now)
    fg = _live_fear_greed() if with_sentiment else None
    ctx = analyze_candles(candles, token={"symbol": symbol.upper()}, now=now, fear_greed=fg)
    score = ctx.score
    click.echo(f"{symbol.upper()}: 评分 {score.total:.1f}/100, 风险 {score.risk_level}, "
               f"完整度 {score.data_completeness:.0%}")


@cli.command("report")
@click.argument("symbol")
@click.option("--offline", "offline_path", default=None, help="离线 OHLCV fixture 路径")
@click.option("--timeframe", default="1h")
@click.option("--with-sentiment", is_flag=True, help="实时拉取 Fear&Greed 接入评分（无需 key）")
@click.option("--format", "fmt", type=click.Choice(["markdown", "html"]), default="markdown")
@click.option("--out", "out_path", default=None, help="输出文件路径（默认打印到终端）")
def report_cmd(
    symbol: str, offline_path: str | None, timeframe: str, with_sentiment: bool,
    fmt: str, out_path: str | None,
) -> None:
    """生成完整分析报告。"""
    now = datetime.now(UTC)
    if not offline_path:
        raise click.ClickException(
            "MVP: 请用 --offline <fixture.json> 提供行情数据（在线行情采集稍后接入）。"
        )
    candles = _load_offline_candles(offline_path, timeframe, now)
    fg = _live_fear_greed() if with_sentiment else None
    ctx = analyze_candles(candles, token={"symbol": symbol.upper()}, now=now, fear_greed=fg)
    output = render_markdown(ctx) if fmt == "markdown" else render_html(ctx)
    if out_path:
        Path(out_path).write_text(output, encoding="utf-8")
        click.echo(f"Report written to {out_path}")
    else:
        click.echo(output)


@cli.command("status")
def status_cmd() -> None:
    """查看采集任务的成功/失败统计。"""
    session, engine = _session()
    init_db(engine)
    rows = session.execute(
        select(IngestionRun.data_type, IngestionRun.source, IngestionRun.status, func.count())
        .group_by(IngestionRun.data_type, IngestionRun.source, IngestionRun.status)
    ).all()
    if not rows:
        click.echo("暂无采集记录。")
        return
    for data_type, source, status, count in rows:
        click.echo(f"{data_type:10} {source:12} {status:10} {count}")


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
