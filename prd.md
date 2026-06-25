# A股历史日线数据入库 PRD

版本：v0.1  
日期：2026-06-25  
阶段：需求梳理，不开发具体代码

## 1. 背景

量化因子 Agent 在进入因子生成、去未来函数检查、回测和统计检验前，需要先具备稳定、可追溯、可重复读取的本地行情数据底座。当前项目第一步是把 A 股历史日线数据从 Tushare 批量入库到本机 PostgreSQL，并支持后续定时增量更新。

本 PRD 只定义数据入库产品需求和验收边界，不定义具体代码实现。

## 2. 目标

构建一个本地优先的数据同步能力，支持：

- 从 Tushare 拉取 A 股历史日线行情。
- 将数据标准化写入本机 PostgreSQL。
- 支持历史全量回填、断点续跑和交易日增量更新。
- 记录数据来源、同步批次、拉取参数、运行日志和质量校验结果。
- 为后续量化因子 Agent 提供稳定的数据读取基础。

## 3. 非目标

第一阶段不做以下内容：

- 不开发因子生成、回测、统计检验和报告生成模块。
- 不接入真实交易系统。
- 不处理分钟级行情、Tick、Level 2 或订单簿数据。
- 不承诺 Tushare 数据可直接满足实盘交易用途。
- 不把后复权或前复权价格作为唯一行情底表覆盖未复权原始日线。
- 不在没有校验结果的情况下静默覆盖历史数据。

## 4. 用户与使用场景

### 4.1 用户角色

- 量化研究员：需要按股票、日期区间读取本地日线行情。
- 数据工程/平台工程师：维护 Tushare Token、PostgreSQL、同步任务和数据质量。
- Agent 执行器：后续通过统一数据接口读取行情数据，不直接依赖远程 Tushare。

### 4.2 核心场景

1. 首次初始化：用户配置 Tushare Token、PostgreSQL 连接、同步起止日期，启动历史回填。
2. 日常增量：系统在交易日收盘并等待 Tushare 数据更新后，自动同步当日数据。
3. 缺口修复：发现某些交易日或股票数据缺失后，按日期或股票维度补拉。
4. 数据审计：用户可以查看某次同步任务的参数、耗时、成功行数、失败原因和校验报告。
5. 因子研究读取：后续研究流程按 `trade_date`、`ts_code` 和数据版本读取本地行情。

## 5. 默认假设

在用户进一步确认前，本 PRD 按以下假设推进：

- 市场范围：A 股，优先覆盖沪深京交易所上市股票。
- 数据源：Tushare Pro。
- 调用方式：优先使用 Python SDK，HTTP POST 作为可选备用方案。
- 本地数据库：PostgreSQL 17，部署在本机。
- 同步频率：日频。
- 历史范围：默认从 2005-01-01 开始，可配置。
- 增量更新窗口：默认每个交易日 18:30 后执行，时区为 Asia/Shanghai。
- 数据落库策略：原始日线行情表保存未复权价格；复权因子和衍生复权价格作为独立数据或后续计算层处理。

## 6. 数据源说明

### 6.1 Tushare 调用基础

Tushare 文档说明了两种常用调取方式：

- Python SDK：`import tushare as ts`，设置 token 后通过 `ts.pro_api()` 初始化。
- HTTP：向 `http://api.tushare.pro` 发送 POST JSON，请求体包含 `api_name`、`token`、`params` 和 `fields`。

Tushare 返回结构包含返回码、错误信息和数据字段。其中 `code=2002` 表示权限相关问题。

### 6.2 MVP 必需接口

MVP 至少需要以下接口或等价数据：

| 数据类别 | Tushare 接口 | 用途 | MVP 优先级 |
| --- | --- | --- | --- |
| 股票列表 | `stock_basic` | 获取股票代码、名称、上市状态、上市日期、退市日期 | P0 |
| 交易日历 | `trade_cal` | 判断交易日、补齐应同步日期、增量调度 | P0 |
| A 股日线 | `daily` | 保存未复权 OHLCV 和涨跌幅等核心行情 | P0 |
| 复权因子 | `adj_factor` 或后续等价接口 | 支持后续因子和回测复权处理 | P1 |
| 每日指标 | `daily_basic` | 换手率、市值、PE/PB 等常用因子输入 | P1 |
| 停复牌 | `suspend_d` 或等价接口 | 回测和数据质量检查 | P1 |
| 涨跌停价格 | `stk_limit` | 回测交易约束和异常校验 | P1 |

第一阶段必须保证 `stock_basic`、`trade_cal` 和 `daily` 可用；P1 数据可以先在 PRD 中定义表结构和任务边界，开发时按权限和时间推进。

### 6.3 `daily` 接口约束

根据 Tushare 官方文档，A 股日线接口 `daily`：

- 获取股票行情数据。
- 输出未复权行情。
- 停牌期间不提供数据。
- 支持按 `ts_code`、`trade_date`、`start_date`、`end_date` 查询。
- 典型输出字段包括 `ts_code`、`trade_date`、`open`、`high`、`low`、`close`、`pre_close`、`change`、`pct_chg`、`vol`、`amount`。

系统不得把停牌缺行误判为接口失败，应结合交易日历、停复牌数据和股票上市状态判断。

### 6.4 权限与频率

Tushare Pro 接口受积分和频率限制影响。PRD 要求系统：

- 支持配置每分钟最大请求次数、单次请求行数、失败重试次数和退避时间。
- 在权限不足、频率限制、网络错误、空结果和字段变更时生成明确错误记录。
- 不把权限失败重试为无限循环。
- 在同步报告中记录当前使用的接口、字段列表和拉取参数。

## 7. 数据范围

### 7.1 MVP 范围

MVP 必须覆盖：

- 全市场 A 股股票基础信息。
- A 股交易日历。
- A 股未复权日线行情。
- 当前沪深 300 成分股和权重。
- 当前沪深 300 成分股财务三大表循环入库。
- 同步任务、同步批次和数据质量报告。
- 比亚迪 `002594.SZ` 财务三大表原始入库 MVP。

### 7.2 第二阶段范围

第二阶段建议覆盖：

- 复权因子。
- 每日指标。
- 停复牌数据。
- 涨跌停价格。
- 指数基础信息和指数日线，用于后续基准收益和市场环境分析。

### 7.3 明确排除

- 分钟线、Tick、Level 2。
- 复杂财务公告日对齐、跨表/跨期因子宽表建模和财务因子衍生计算。
- 行业分类和指数成分历史还原。
- 多数据源融合。

这些能力属于量化因子 Agent 后续阶段，不属于本 PRD 的 MVP 交付范围。

### 7.4 财务三大表 MVP

为支持后续基本面因子研究，当前 MVP 按财务数据类型分别建表，用于保存 Tushare 的 `income_vip`、`balancesheet_vip`、`cashflow_vip` 三类 VIP 接口返回数据。用户具备 5000 积分权限，后续财务数据默认使用 VIP 接口。

设计要求：

- 利润表写入 `fact_income_statement`，接口为 `income_vip`。
- 资产负债表写入 `fact_balance_sheet`，接口为 `balancesheet_vip`。
- 现金流量表写入 `fact_cash_flow`，接口为 `cashflow_vip`。
- 各表仍保留 `statement_type` 字段，取值为 `income`、`balancesheet`、`cashflow`，方便统一查询和审计。
- 实际 Tushare 接口名记录在 `source_api`。
- `ts_code`、`ann_date`、`f_ann_date`、`end_date`、`report_type`、`comp_type`、`end_type`、`update_flag` 用于版本识别。
- Tushare 返回字段必须展开成物理列，方便 SQL、Navicat 和因子计算直接使用。
- 完整原始字段同时保存到 `payload JSONB`，用于字段回溯和接口变更兜底。
- 新增字段必须自动补列，不允许只存在于 JSONB 中。
- MVP 只做原始字段展开入库，不做跨表/跨期因子宽表、公告日可得性门禁或财务因子计算。

### 7.5 沪深 300 财务循环任务

当前 MVP 支持按最近一期沪深 300 成分股循环拉取财务三大表：

- `income_vip` -> `fact_income_statement`
- `balancesheet_vip` -> `fact_balance_sheet`
- `cashflow_vip` -> `fact_cash_flow`

任务要求：

- 每次运行先刷新 `dim_index_weight`。
- 只使用最近一期成分股，不做历史成分股回溯。
- 对每只股票逐个拉取三大表。
- 单只股票或单个接口失败不阻断整体任务，失败详情写入同步批次。
- 成功写入行数按三张表分别统计。

## 8. PostgreSQL 数据契约

### 8.1 设计原则

- 表结构必须支持可重复写入和断点续跑。
- 核心行情表必须有唯一键，避免重复数据。
- 所有入库数据必须记录 `ingested_at`、`source`、`source_api`、`sync_batch_id`。
- 日期字段统一保留原始 Tushare `YYYYMMDD` 字符串字段，并增加标准 `DATE` 类型字段，方便查询。
- 金额、成交量和价格字段需要明确单位。
- 原始字段不得被静默覆盖为衍生字段。

### 8.2 核心表

#### `dim_stock`

保存股票基础信息。

关键字段：

- `ts_code`
- `symbol`
- `name`
- `area`
- `industry`
- `market`
- `exchange`
- `list_status`
- `list_date`
- `delist_date`
- `is_hs`
- `source`
- `source_api`
- `sync_batch_id`
- `ingested_at`
- `updated_at`

唯一键：`ts_code`

#### `dim_trade_calendar`

保存交易日历。

关键字段：

- `exchange`
- `cal_date`
- `cal_date_dt`
- `is_open`
- `pretrade_date`
- `source`
- `source_api`
- `sync_batch_id`
- `ingested_at`

唯一键：`exchange, cal_date`

#### `fact_stock_daily`

保存 A 股未复权日线行情。

关键字段：

- `ts_code`
- `trade_date`
- `trade_date_dt`
- `open`
- `high`
- `low`
- `close`
- `pre_close`
- `change`
- `pct_chg`
- `vol`
- `amount`
- `source`
- `source_api`
- `sync_batch_id`
- `ingested_at`
- `updated_at`

唯一键：`ts_code, trade_date`

#### `dim_index_weight`

保存指数成分股和权重。当前 MVP 用于保存最近一期沪深 300 成分股。

关键字段：

- `index_code`
- `con_code`
- `trade_date`
- `trade_date_dt`
- `weight`
- `source`
- `source_api`
- `sync_batch_id`
- `ingested_at`
- `updated_at`

唯一键：`index_code, con_code, trade_date`

建议索引：

- `trade_date_dt, ts_code`
- `ts_code, trade_date_dt`
- `sync_batch_id`

#### `sync_job`

保存同步任务定义。

关键字段：

- `job_id`
- `job_name`
- `api_name`
- `schedule_type`
- `enabled`
- `params_template`
- `fields`
- `rate_limit_config`
- `retry_config`
- `created_at`
- `updated_at`

#### `sync_batch`

保存每次运行批次。

关键字段：

- `sync_batch_id`
- `job_id`
- `api_name`
- `status`
- `start_time`
- `end_time`
- `params_snapshot`
- `fields_snapshot`
- `requested_count`
- `inserted_count`
- `updated_count`
- `skipped_count`
- `failed_count`
- `error_summary`
- `log_path`

#### `data_quality_report`

保存数据质量检查结果。

关键字段：

- `report_id`
- `sync_batch_id`
- `table_name`
- `check_name`
- `severity`
- `passed`
- `affected_dates`
- `affected_assets`
- `evidence`
- `recommendation`
- `created_at`

严重级别：

- `blocker`：阻断后续研究使用。
- `warning`：允许入库但必须进入报告。
- `info`：仅记录。

## 9. 同步策略

### 9.1 历史全量回填

系统需要支持两种回填策略：

1. 按股票回填：遍历 `dim_stock` 中的股票代码，对每只股票按日期范围调用 `daily`。
2. 按交易日回填：遍历交易日，按 `trade_date` 拉取全市场日线。

MVP 推荐优先支持按交易日回填，原因是：

- 与交易日历天然对齐。
- 便于按天检查全市场覆盖率。
- 对断点续跑更直观。

系统仍应保留按股票补拉能力，用于修复单只股票历史缺口。

### 9.2 增量更新

增量同步流程：

1. 读取交易日历，判断当天是否交易日。
2. 等待 Tushare 预期更新时间之后执行。
3. 按 `trade_date` 拉取当日全市场日线。
4. 写入 `fact_stock_daily`，按唯一键 upsert。
5. 执行数据质量检查。
6. 写入同步批次、日志和质量报告。
7. 若失败，按重试策略重跑；多次失败后告警并保留失败批次。

### 9.3 断点续跑

系统必须支持：

- 按日期识别已完成、失败和待执行分片。
- 从最后成功交易日继续。
- 对失败日期单独补跑。
- 对同一日期重复运行时保持幂等。
- 记录每个分片的请求参数、返回行数和写入行数。

### 9.4 重跑与覆盖

重跑规则：

- 默认使用 upsert，不删除历史批次记录。
- 同一 `ts_code, trade_date` 重复出现时，以最新批次数据更新行情字段，同时保留 `updated_at` 和新的 `sync_batch_id`。
- 如后续需要保留多版本历史，应新增版本表或快照表，不在 MVP 中强制实现。

## 10. 定时任务要求

### 10.1 调度能力

系统需要支持：

- 手动触发历史回填。
- 手动触发指定日期或股票补拉。
- 定时触发交易日增量同步。
- 开关单个任务。
- 查看任务最近运行状态。

### 10.2 推荐调度配置

MVP 可使用本地 `cron`、APScheduler 或等价本地调度器。PRD 不强制实现方式，但必须满足：

- 调度配置可审计。
- 任务执行有锁，避免同一任务并发运行。
- 任务超时可配置。
- 调度日志可查询。

推荐默认任务：

| 任务 | 默认时间 | 说明 |
| --- | --- | --- |
| 同步交易日历 | 每日 08:00 | 拉取未来和近期交易日历 |
| 同步股票列表 | 每日 08:10 | 更新上市、退市和状态变化 |
| 同步当日日线 | 交易日 18:30 | 等待 Tushare 盘后更新 |
| 缺口扫描 | 每日 19:00 | 检查近 30 个交易日覆盖率 |

## 11. 数据质量要求

### 11.1 必需检查

每次日线同步后必须执行：

- 主键重复检查：`ts_code, trade_date` 不得重复。
- 日期合法性检查：`trade_date` 必须存在于交易日历。
- OHLC 合理性检查：`high >= max(open, close, low)`，`low <= min(open, close, high)`。
- 空值检查：核心字段 `open/high/low/close/vol/amount` 的空值率。
- 覆盖率检查：当日返回股票数量与应交易股票集合对比。
- 新股/退市边界检查：股票交易日期不得早于上市日期，退市后缺失不应误报。
- 接口空结果检查：非交易日空结果可接受，交易日异常空结果应为 blocker。

### 11.2 质量报告输出

质量报告必须包含：

- 检查名称。
- 严重级别。
- 是否通过。
- 影响日期。
- 影响股票。
- 证据摘要。
- 修复建议。

### 11.3 使用门禁

后续因子研究读取数据时，应能识别质量状态：

- 存在 blocker 的日期不得作为正式研究样本。
- warning 必须进入研究报告。
- info 仅用于审计。

## 12. 错误处理

系统需要区分以下错误：

- 配置错误：缺少 Tushare Token、PostgreSQL 连接失败、日期格式错误。
- 权限错误：Tushare 返回权限不足，例如 `code=2002`。
- 频率限制：请求过快或达到账号限制。
- 网络错误：超时、连接失败、服务不可用。
- 数据错误：字段缺失、类型不匹配、返回空数据。
- 写入错误：唯一键冲突、字段溢出、事务失败。
- 调度错误：任务并发、任务超时、锁未释放。

错误处理要求：

- blocker 错误必须停止当前批次。
- 所有失败都必须写入 `sync_batch`。
- 不允许静默跳过失败日期。
- 可重试错误按配置重试；不可重试错误直接失败并给出建议。
- 入库失败不得丢失已经生成的日志和质量结果。

## 13. 配置要求

系统配置至少包含：

- `TUSHARE_TOKEN`
- PostgreSQL host、port、database、user、password
- 默认市场范围
- 默认历史起始日期和结束日期
- 每分钟请求上限
- 单次请求最大行数
- 重试次数和退避时间
- 调度开关和执行时间
- 日志目录
- 数据质量阈值

敏感信息要求：

- Token 和数据库密码不得硬编码到仓库。
- 本地配置文件如包含密钥，应加入忽略清单。
- 日志不得打印完整 Token。

## 14. 可观测性

系统需要提供以下可观测信息：

- 每个任务的开始时间、结束时间、耗时、状态。
- 每个接口的请求次数、成功次数、失败次数。
- 每个批次的返回行数、插入行数、更新行数、跳过行数。
- 每个交易日的覆盖率和异常数量。
- 最近一次成功同步日期。
- 最近一次失败原因。

MVP 可以通过 PostgreSQL 表和本地日志查看；后续可扩展为 Web UI 或监控面板。

## 15. 与量化因子 Agent 的关系

本数据入库项目是量化因子 Agent 的前置模块，后续将作为 `DataReader` 的数据源。

必须满足以下约束：

- 查询接口能按日期区间和股票列表读取行情矩阵。
- 原始行情、复权因子、每日指标等数据应可追溯到同步批次。
- 数据质量状态应能传递给后续研究流程。
- 不在数据入库阶段执行因子计算和回测逻辑。

## 16. MVP 验收标准

MVP 完成时应满足：

1. 能连接本机 PostgreSQL，并创建或使用所需数据表。
2. 能使用 Tushare Token 初始化数据源。
3. 能拉取股票列表并写入 `dim_stock`。
4. 能拉取交易日历并写入 `dim_trade_calendar`。
5. 能按日期范围回填 A 股日线数据到 `fact_stock_daily`。
6. 能按交易日定时增量同步当日日线。
7. 同一日期重复运行不会产生重复主键数据。
8. 能记录同步批次、运行状态和错误摘要。
9. 能输出数据质量报告。
10. 能发现明显异常，例如交易日全市场空结果、OHLC 不合理、主键重复。
11. 任意已入库日期可以追溯到来源接口、拉取参数和同步批次。
12. 项目文档说明如何配置 Token、PostgreSQL 和定时任务。

## 17. 第二阶段验收方向

第二阶段建议增加：

- 复权因子入库。
- 每日指标入库。
- 停复牌和涨跌停价格入库。
- 指数日线入库。
- 更完整的数据缺口扫描和自动补拉。
- 数据版本快照。
- 本地查询 SDK 或统一 `DataReader` 接口。

## 18. 开放问题

以下问题需要用户确认：

1. 历史回填起始日期是否使用默认 `2005-01-01`？
2. 是否需要第一阶段就入库复权因子和每日指标，还是先只做 `stock_basic`、`trade_cal`、`daily`？
3. 本机 PostgreSQL 是否已经安装，目标版本是否为 PostgreSQL 17？
4. 希望用 `cron`、APScheduler，还是后续引入 Airflow/Prefect 这类调度系统？
5. Tushare 账号积分是否满足 `daily_basic`、`adj_factor`、`stk_limit` 等 P1 接口权限？
6. 日线回填策略优先按交易日拉全市场，还是按股票逐只回填？
7. 是否需要保留历史多版本快照，还是 MVP 采用 upsert 覆盖最新值即可？

## 19. 参考资料

- 本项目 `AGENTS.md`：量化研究 Agent 需求边界。
- `/Users/simba/Downloads/Tushare数据.pdf`：Tushare Pro 数据调取方式文档，生成时间为 2026-06-25 22:38:55 CST。
- Tushare 获取方式文档：https://tushare.pro/document/1?doc_id=40
- Tushare A 股日线行情文档：https://tushare.pro/wctapi/documents/27.md
- Tushare 通用行情接口文档：https://tushare.pro/wctapi/documents/109.md
- Tushare 权限说明文档：https://tushare.pro/document/1?doc_id=108
