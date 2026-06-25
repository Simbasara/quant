# Quant Research MVP

当前 MVP 已支持从 Tushare 拉取比亚迪 A 股 `002594.SZ`、当前沪深 300 成分股的日线数据和财务数据，并写入本地 PostgreSQL。

## 本地环境

- Python: 使用 `.venv`
- PostgreSQL: Homebrew `postgresql@17`
- 数据库: `quant_research`
- 日线表: `fact_stock_daily`
- 指数成分权重表: `dim_index_weight`
- 利润表: `fact_income_statement`
- 资产负债表: `fact_balance_sheet`
- 现金流量表: `fact_cash_flow`
- 业绩预告: `fact_forecast`
- 业绩快报: `fact_express`
- 分红送股数据: `fact_dividend`
- 财务指标数据: `fact_fina_indicator`
- 财务审计意见: `fact_fina_audit`
- 主营业务构成: `fact_fina_mainbz`
- 财报披露日期表: `fact_disclosure_date`
- 同步批次表: `ingestion_runs`

## 安装依赖

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## 配置

不要把真实 token 提交到 Git。可以参考 `.env.example` 设置本地环境变量：

```bash
export TUSHARE_TOKEN="your-token"
export QUANT_DATABASE_URL="postgresql://simba@localhost:5432/quant_research"
```

定时任务会优先读取环境变量，其次读取项目 `.env`，最后读取 macOS Keychain 中的 `quant_research_tushare_token`。

## 入库比亚迪日线

```bash
PYTHONPATH=src .venv/bin/python -m quant_research.ingest_byd_daily \
  --start-date 20110101 \
  --end-date 20260625
```

默认股票代码是 `002594.SZ`。

## 入库当前沪深 300 成分股日线

该任务先通过 Tushare `index_weight` 获取最近一期沪深 300 成分股和权重，写入 `dim_index_weight`，然后逐只循环拉取 `daily` 并写入 `fact_stock_daily`。

```bash
PYTHONPATH=src .venv/bin/python -m quant_research.ingest_hs300_daily \
  --start-date 20110101 \
  --end-date 20260625 \
  --sleep-seconds 0.05
```

可用 `--max-constituents 5` 做小规模试跑。

## 入库比亚迪财务三大表

三大表分别存储：

- 利润表：`fact_income_statement`，数据源接口为 `income_vip`
- 资产负债表：`fact_balance_sheet`，数据源接口为 `balancesheet_vip`
- 现金流量表：`fact_cash_flow`，数据源接口为 `cashflow_vip`

Tushare 返回字段会展开为物理列，方便 Navicat 查看、SQL 查询和后续因子计算；完整原始字段也会保存在各表的 `payload JSONB` 里作为兜底。旧版统一表 `fact_financial_statement` 不再由当前入库流程写入。

当前比亚迪样例入库后的列规模：

- `fact_income_statement`: 95 列
- `fact_balance_sheet`: 163 列
- `fact_cash_flow`: 108 列

```bash
PYTHONPATH=src .venv/bin/python -m quant_research.ingest_byd_financials \
  --start-date 20110101 \
  --end-date 20260625
```

## 入库当前沪深 300 成分股财务数据

该任务先获取最近一期沪深 300 成分股，然后逐只股票循环拉取财务数据并分表写入。当前覆盖 `income_vip`、`balancesheet_vip`、`cashflow_vip`、`forecast_vip`、`express_vip`、`dividend`、`fina_indicator_vip`、`fina_audit`、`fina_mainbz`、`disclosure_date`。单只股票或单个接口失败时不会中断全部任务，会在批次记录中标记 `completed_with_errors` 并写入失败详情。

```bash
PYTHONPATH=src .venv/bin/python -m quant_research.ingest_hs300_financials \
  --start-date 20110101 \
  --end-date 20260625 \
  --sleep-seconds 0.05
```

可用 `--max-constituents 3` 做小规模试跑。

## 沪深 300 每日增量同步

统一增量入口会先同步日线，再同步财务数据：

- 日线：读取 `fact_stock_daily` 最大 `trade_date`，从下一天拉到当天。
- 财务：默认重拉最近 730 天报告期数据并 upsert，用于覆盖后续披露、修正和补充数据。

手动执行：

```bash
scripts/run_hs300_incremental_sync.sh
```

或直接执行 Python 模块：

```bash
PYTHONPATH=src .venv/bin/python -m quant_research.ingest_hs300_incremental \
  --financial-lookback-days 730 \
  --sleep-seconds 0.2
```

已创建 Codex 自动化任务 `HS300 daily and financial incremental sync`，状态为 `ACTIVE`，运行时间为每天中午 12:00，工作目录为 `/Users/simba/quant`。任务日志写入 `logs/hs300_incremental_sync.log`。

## 验证入库结果

```bash
/opt/homebrew/opt/postgresql@17/bin/psql \
  'postgresql://simba@localhost:5432/quant_research' \
  -c "select count(*), min(trade_date), max(trade_date) from fact_stock_daily where ts_code='002594.SZ';"
```

```bash
/opt/homebrew/opt/postgresql@17/bin/psql \
  'postgresql://simba@localhost:5432/quant_research' \
  -c "with latest as (select max(trade_date) as trade_date from dim_index_weight where index_code='000300.SH'), cons as (select con_code from dim_index_weight, latest where index_code='000300.SH' and dim_index_weight.trade_date=latest.trade_date) select count(distinct d.ts_code) as stocks_with_daily, count(*) as daily_rows, min(d.trade_date), max(d.trade_date) from fact_stock_daily d join cons on cons.con_code=d.ts_code;"
```

```bash
/opt/homebrew/opt/postgresql@17/bin/psql \
  'postgresql://simba@localhost:5432/quant_research' \
  -c "select 'fact_income_statement' as table_name, source_api, count(*), min(end_date), max(end_date) from fact_income_statement where ts_code='002594.SZ' group by source_api union all select 'fact_balance_sheet', source_api, count(*), min(end_date), max(end_date) from fact_balance_sheet where ts_code='002594.SZ' group by source_api union all select 'fact_cash_flow', source_api, count(*), min(end_date), max(end_date) from fact_cash_flow where ts_code='002594.SZ' group by source_api order by table_name;"
```

```bash
/opt/homebrew/opt/postgresql@17/bin/psql \
  'postgresql://simba@localhost:5432/quant_research' \
  -c "with latest as (select max(trade_date) as trade_date from dim_index_weight where index_code='000300.SH'), cons as (select con_code from dim_index_weight, latest where index_code='000300.SH' and dim_index_weight.trade_date=latest.trade_date) select 'income' as table_name, count(distinct ts_code) as stocks, count(*) as rows, min(end_date), max(end_date) from fact_income_statement join cons on con_code=ts_code union all select 'balancesheet', count(distinct ts_code), count(*), min(end_date), max(end_date) from fact_balance_sheet join cons on con_code=ts_code union all select 'cashflow', count(distinct ts_code), count(*), min(end_date), max(end_date) from fact_cash_flow join cons on con_code=ts_code order by table_name;"
```

示例：直接查询利润表展开字段：

```bash
/opt/homebrew/opt/postgresql@17/bin/psql \
  'postgresql://simba@localhost:5432/quant_research' \
  -c "select end_date, oth_compr_income, total_revenue, n_income from fact_income_statement where ts_code='002594.SZ' order by end_date desc limit 5;"
```
