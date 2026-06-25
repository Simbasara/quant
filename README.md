# Quant Research MVP

当前 MVP 已支持从 Tushare 拉取比亚迪 A 股 `002594.SZ` 日线数据，并写入本地 PostgreSQL。

## 本地环境

- Python: 使用 `.venv`
- PostgreSQL: Homebrew `postgresql@17`
- 数据库: `quant_research`
- 日线表: `fact_stock_daily`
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

## 验证入库结果

```bash
/opt/homebrew/opt/postgresql@17/bin/psql \
  'postgresql://simba@localhost:5432/quant_research' \
  -c "select count(*), min(trade_date), max(trade_date) from fact_stock_daily where ts_code='002594.SZ';"
```
