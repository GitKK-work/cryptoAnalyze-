# crypto-analyze

加密资产多维度分析工具：采集行情、链上、钱包、新闻、情绪数据，计算技术指标与可解释评分，输出带证据链的研究报告（Markdown/HTML）。设计见 `方案.md`。

## 快速开始

```bash
# 安装（开发模式，含测试依赖）
pip install -e ".[dev]"

# 初始化数据库（默认 SQLite，可在 .env 切到 PostgreSQL）
crypto-analyze init-db

# 添加代币
crypto-analyze add-token ETH --chain ethereum

# 离线样例：用内置 fixture 跑通 行情→指标→评分→报告（无需网络/key）
crypto-analyze report ETH --offline tests/fixtures/eth_ohlcv.json --format markdown

# 实时情绪接入评分（Fear&Greed，无需 key）
crypto-analyze report ETH --offline tests/fixtures/eth_ohlcv.json --with-sentiment
```

> 安装后入口点为 `crypto-analyze`。未安装时也可用 `python -m crypto_analyze.cli`（但需保证 `src` 在 PYTHONPATH，推荐直接 `pip install -e .`）。

## 命令清单

| 命令 | 作用 | 是否需要 key / 网络 |
| --- | --- | --- |
| `init-db` | 创建全部数据表 | 否 |
| `add-token SYMBOL --chain CHAIN` | 登记代币 | 否 |
| `analyze SYMBOL --offline <fixture.json>` | 输出评分摘要 | 否（`--with-sentiment` 需联网，免 key） |
| `report SYMBOL --offline <fixture.json> [--format markdown\|html] [--out FILE]` | 生成完整报告 | 同上 |
| `status` | 查看各数据源采集成功/失败统计 | 否 |
| `fetch sentiment [--limit N]` | 采集 Fear & Greed 情绪 | 联网，**免 key** |
| `fetch onchain SYMBOL --contract 0x..` | 采集链上指标（总供应量等） | 需 `ETHERSCAN_API_KEY` |
| `fetch wallet ADDRESS [--contract 0x..]` | 采集钱包 ERC-20 转账历史 | 需 `ETHERSCAN_API_KEY` |
| `fetch news SYMBOL [--source rss\|cryptopanic] [--keyword K]` | 采集相关新闻 | 默认 RSS **免 key**；`cryptopanic` 需付费 key |

## 配置 API Key

复制 `.env.example` 为 `.env`，按需填写：

```ini
# 链上 / 钱包采集（Etherscan，多链通用 v2 接口）
ETHERSCAN_API_KEY=你的key
# 新闻：默认用免费 RSS（CoinDesk/CoinTelegraph），无需 key。
# 仅当用 --source cryptopanic（付费）时才需要：
CRYPTOPANIC_API_KEY=
# 数据库（默认 SQLite，无需改）
DATABASE_URL=sqlite:///./crypto_analyze.db
```

未配置 key 时，依赖 key 的 `fetch` 命令会**优雅降级**：记录一条 `status=failed` 的采集审计、打印明确的"请设置 key"提示并退出，不会污染其它数据。

配好 key 后即可真实采集：

```bash
crypto-analyze fetch onchain ETH --contract 0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2
crypto-analyze fetch wallet 0x28C6c06298d514Db089934071355E5743bf21d60
crypto-analyze fetch news ETH                      # 免费 RSS（默认）
crypto-analyze fetch news ETH --source cryptopanic # 付费源（需 key）
crypto-analyze status   # 核对采集结果
```

## 代理（访问被屏蔽的源）

部分数据源因**地域限制**（如 Binance 返回 HTTP 451）或**网络层屏蔽**（如 CoinGecko、部分新闻 RSS 连接超时）在某些网络下不可达。配置代理即可让这些源走代理出口：

在 `.env` 中：

```ini
# 支持 http://、https://、socks5://（socks 依赖已内置）
PROXY_URL=http://127.0.0.1:7890      # 例：Clash
# PROXY_URL=socks5://127.0.0.1:1080  # 例：V2Ray/SS

# 分源开关：只让被屏蔽的源走代理，可达源直连（仅 PROXY_URL 非空时生效）
PROXY_FOR_MARKET=true       # 交易所/CoinGecko 行情，常被地域封锁
PROXY_FOR_NEWS=true         # 部分新闻 RSS（如 CoinTelegraph）
PROXY_FOR_ONCHAIN=false     # Etherscan 通常可直连
PROXY_FOR_SENTIMENT=false   # alternative.me 可直连
```

留空 `PROXY_URL` 则全部直连（默认）。各数据源的可达性因网络而异，分源开关让你按需精确控制，避免可达源也绕代理。

## 真实行情数据

当前 `analyze`/`report` 的行情来自 `--offline <fixture.json>`（离线 K 线）；在线行情适配器（ccxt）尚未接通到 CLI。要拉真实 K 线：

- **若所在网络无法直连交易所**：先按上面配好 `PROXY_URL`（`PROXY_FOR_MARKET=true`），未来接通在线行情后即可走代理拉取；
- **现在的过渡做法**：用 ccxt（经代理）自行拉 OHLCV，存成 `[[ts_ms,o,h,l,c,v], ...]` 的 JSON，喂给 `--offline`。

> 已实测：本机直连 Binance 返回 HTTP 451、CoinGecko 超时；配置代理是解决办法。免 key 且多数网络可直连的源：alternative.me（情绪）、CoinDesk/CoinTelegraph RSS（新闻）。

## 评分模型

五维加权（技术 25% / 资金 25% / 链上 20% / 情绪 15% / 风险 15%），可解释、可调参（见 `config/scoring.yaml`）。关键设计（方案 §7）：
- **缺失维度权重再归一化**：某数据源不可用时，该维度被剔除、剩余权重重新归一到 100%，而非按 0 分拖低结论。
- **数据完整度**：报告头部标注本次实际可用维度占比；低于 60% 时结论降级为"仅供参考"。
- **流动性惩罚**：低流动性资产总分乘惩罚系数。

报告含 10 个章节（结论/价格/技术/链上/钱包/新闻/风险/触发条件/失效条件/数据来源），缺失维度会显式标注"数据缺失"，避免 LLM 用空值臆测。

## 测试

```bash
pytest -q          # 73 个测试，全部离线（外部 API 经注入 transport / respx mock）
ruff check src tests
```

所有采集器测试不打外网；唯一的真实联网验证是情绪源（alternative.me 免 key 可达）。

## 数据库

- 默认 `sqlite:///./crypto_analyze.db`，开箱即跑、可直接跑测试。
- 生产用 PostgreSQL：在 `.env` 设 `DATABASE_URL`。ORM 用 `JSON`（PG 上即 JSONB）、`DateTime(timezone=True)`（UTC）、`Numeric`，无 PG 专有列类型，两边通用。
- 迁移：`alembic upgrade head`。

## 模块结构

见 `方案.md` §8。核心：
- `contracts.py` — 跨模块 pydantic 数据契约
- `clients/http.py` — 限流 + 重试退避 + 超时 + 缓存的统一客户端
- `db/` — ORM 模型 + 幂等 upsert + 水位 + 采集审计
- `collectors/` — 行情 / 链上 / 钱包 / 新闻 / 情绪采集器（基类 `base.py` 统一 fetch→normalize→upsert→审计）
- `normalizers/` — 各源原始响应归一化（含新闻 URL 规范化 + content_hash 去重）
- `indicators/technical.py` — 纯 pandas/numpy 技术指标
- `analysis/` — 评分、归一化、报告上下文、分析管道
- `reports/` — Markdown / HTML 渲染
