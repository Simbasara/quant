# Quant Research MVP

当前 MVP 已支持从 Tushare 拉取比亚迪 A 股 `002594.SZ` 日线数据和财务三大表，并写入本地 PostgreSQL。

## 本地环境

- Python: 使用 `.venv`
- PostgreSQL: Homebrew `postgresql@17`
- 数据库: `quant_research`
- 日线表: `fact_stock_daily`
- 财务三大表统一表: `fact_financial_statement`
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

## 入库比亚迪日线

```bash
PYTHONPATH=src .venv/bin/python -m quant_research.ingest_byd_daily \
  --start-date 20110101 \
  --end-date 20260625
```

默认股票代码是 `002594.SZ`。

## 入库比亚迪财务三大表

三大表使用一张统一表 `fact_financial_statement` 存储：

- `income`，数据源接口为 `income_vip`
- `balancesheet`，数据源接口为 `balancesheet_vip`
- `cashflow`，数据源接口为 `cashflow_vip`

结构化列用于查询和去重，完整 Tushare 原始字段保存在 `payload JSONB`。

```bash
PYTHONPATH=src .venv/bin/python -m quant_research.ingest_byd_financials \
  --start-date 20110101 \
  --end-date 20260625
```

## 验证入库结果

```bash
/opt/homebrew/opt/postgresql@17/bin/psql \
  'postgresql://simba@localhost:5432/quant_research' \
  -c "select count(*), min(trade_date), max(trade_date) from fact_stock_daily where ts_code='002594.SZ';"
```

```bash
/opt/homebrew/opt/postgresql@17/bin/psql \
  'postgresql://simba@localhost:5432/quant_research' \
  -c "select statement_type, source_api, count(*), min(end_date), max(end_date) from fact_financial_statement where ts_code='002594.SZ' group by statement_type, source_api order by statement_type;"
```
