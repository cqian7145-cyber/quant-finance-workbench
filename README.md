# AQUILA — 美股 AI 金融量化研究工作台

> **定位：** 面向个人研究者的 **Local-first 美股基本面、因子量化与证据驱动 AI 投研工作台**。  
> **核心边界：** 严格用于金融数据治理、企业基本面分析、量化因子检验、机器学习实验、含成本历史回测与虚拟模拟组合研究。**系统设计层面永久禁用任何真实券商下单、撤单、改单或资金划转接口。**

---

## 1. 核心架构与工程特性

- **模块化单体 + 隔离计算 Worker（Modular Monolith + Isolated Workers）：**
  - **前端工作台（`apps/web`）：** React 18 + TypeScript + Vite + Tailwind CSS（`shadcn/ui` 语义设计令牌 + 深空微网格与聚光卡片）+ **Framer Motion**（`layoutId` 弹簧滑动标签栏、页面过渡动效、`Ctrl+K` / `⌘K` 全局命令面板）+ **TradingView Lightweight Charts**（带实时十字准星 OHLCV HUD、时间周期切换与官方署名）+ **Apache ECharts**（玻璃拟态提示框、IC 序列、分层收益、相关性矩阵、净值与水下回撤曲线）。覆盖 10 个一级模块与可折叠右侧 Research Copilot 证据抽屉。
  - **后端主服务（`apps/api`）：** FastAPI + SQLAlchemy 2 + Alembic（三阶段拆分迁移，`reference` / `market` / `research` / `ai` / `system` / `mart` 六层逻辑 Schema）+ **DuckDB**（零拷贝 Parquet 分析扫描）。支持 PostgreSQL 主库与本地零配置 SQLite (`schema_translate_map`) 自动无缝降级。
  - **三层本地数据湖（`data/`）：** Bronze（原始报文与 SHA-256 校验）→ Silver（标准化 `security_id`、UTC/纽约时区、复权与公司行动 Parquet）→ Gold（带版本 Manifest 的研究数据集与特征矩阵）。
  - **严格防偏差量化引擎：**
    - **Point-in-Time (PIT) 时点隔离：** 严格区分财报期间结束日 `period_end` 与 SEC 实际披露可得时间 `available_at`；FRED/ALFRED 宏观序列按 `vintage_date <= decision_date` 过滤，杜绝宏观修订值前视偏差。
    - **时间序列 Purge & Embargo：** 训练 / 验证 / 测试集强制时间递增，自动清除跨越切分边界的前向收益标签窗口，标准化与缺失值填充仅在训练集拟合。
    - **真实成交假设：** 默认强制 `execution_rule = "next_open"`（`t` 日收盘后信号 → `t+1` 日开盘含佣金与反向滑点成交），静态观察池回测自动附带幸存者偏差披露提示。
  - **外部十款工具与本地知识库复用（`adapters/` & `workers/`）：**
    - **Microsoft Qlib + LightGBM (`workers/qlib`)：** 通过独立子进程调用隔离 Conda 环境（`pyqlib==0.9.7`, `lightgbm==4.7.0`），避免依赖冲突。
    - **SEC EDGAR / FRED：** 官方直连适配器，内置 Fair Access 限流（`< 8 req/s`）、指数退避重试与本地缓存。
    - **Obsidian + LanceDB / Okapi-BM25 RAG (`adapters/knowledge_rag`)：** 只读检索本地 `D:\Economics-Finance` 知识库；经人工审核的报告可导出 Markdown（默认拒绝覆盖已有笔记）。
    - **TradingAgents / OpenBB ODP / Metabase / KNIME / Moomoo OpenD / Fincept / Power BI / GnuCash：** 全部通过独立 Adapter 隔离探测，如实报告 `AVAILABLE` / `INSTALLED_NOT_VERIFIED` 状态。

---

## 2. 十个一级工作台模块

| 模块 | 路径 / 视图 | 核心能力 |
| :--- | :--- | :--- |
| **1. Dashboard** | 研究总览 | 纽约市场交易时段、数据源健康度、观察股真实行情（无数据显示 `N/A`）、后台任务与近期回测 |
| **2. Market** | 市场情报 | `SPY`/`QQQ`/`DIA`/`IWM` 基准、Lightweight Charts 日线与均线、FRED/ALFRED 宏观序列与 PIT Vintage 过滤 |
| **3. Company** | 企业研究 | 8 个子页：Overview、Financials (XBRL PIT)、Valuation & 5Y DCF 沙盒、Growth & Quality、SEC Filings、Technical (RSI)、AI Research、Notes |
| **4. Screener** | 股票筛选 | 严格字段/运算符白名单、参数化组合筛选（零任意 SQL）、静态股票池说明、CSV 导出 |
| **5. Factor Lab** | 因子实验室 | 9 个内置技术与 PIT 财务因子、横截面 IC / Rank IC / t-Stat、分位数年化收益、换手率、前后半程稳定性与因子相关性矩阵 |
| **6. Model Lab** | 模型实验室 | Baseline / Linear / Ridge / 隔离 Qlib LightGBM 训练、Purge/Embargo 审计、特征重要性、失败实验完整保留 |
| **7. Backtest** | 策略回测 | Top-K 等权周频/月频/日频调仓、`next_open` 成交、佣金与滑点扣除、SPY 基准对比、水下回撤与模拟成交明细 |
| **8. Portfolio** | 模拟组合 | 强制 `simulation=true` 虚拟现金账本、买卖/分红/拆股确定性重算、行业暴露、GnuCash 复式记账 CSV 导出 |
| **9. AI Research** | AI 投研 | 原生接入 **Google Gemini API**（`gemini-2.5-flash` / `gemini-2.5-pro` 等，支持界面内一键配置测速或 `.env` `GEMINI_API_KEY`）与 OpenAI 兼容接口；11 个只读受控工具、区分 Fact / Calculation / Hypothesis / Bull / Bear / Unknown、证据 SHA-256 溯源、TradingAgents CLI 适配、人工审核与 Obsidian 归档 |
| **10. Data & Knowledge** | 数据与知识 | 数据采集任务触发、10+1 工具实时探针、DuckDB Gold Parquet 扫描、自动化数据质量检查记录、Obsidian RAG 检索 |

---

## 3. 本地快速启动指南（Windows 11）

### 3.1 环境准备与配置

```powershell
Copy-Item .env.example .env
# 按需编辑 .env 中的 SEC_USER_AGENT、DATABASE_URL、FRED_API_KEY、OBSIDIAN_VAULT_PATH
# 若暂未配置 PostgreSQL 密码，系统将自动启用 data/aquila_local.sqlite3 (schema_translate_map) 本地持久化模式
```

### 3.2 安装后端与数据库迁移

```powershell
uv venv .venv
uv pip install --python .\.venv\Scripts\python.exe -e "apps/api[dev]"

Push-Location apps/api
..\..\.venv\Scripts\alembic.exe upgrade head
Pop-Location
```

### 3.3 安装前端工作台

```powershell
pnpm install
```

### 3.4 一键启动 / 停止 / 健康检查 / 备份

```powershell
# 启动后端 (http://127.0.0.1:8000) 与前端工作台 (http://127.0.0.1:5173)
.\scripts\powershell\start-dev.ps1

# 执行健康检查与外部工具连接核验
.\scripts\powershell\health-check.ps1

# 备份数据库、Gold 数据集与研究报告产物
.\scripts\powershell\backup.ps1

# 停止本地开发进程
.\scripts\powershell\stop-dev.ps1
```

---

## 4. 运行自动化测试套件

```powershell
# 1. 后端单元测试、契约测试、十项强制量化防偏差验证与安全边界测试
$env:PYTHONPATH = ".;apps/api"
.\.venv\Scripts\pytest.exe -v

# 2. 前端 TypeScript 类型检查、Vitest 组件测试与生产构建检查
pnpm --filter @aquila/web typecheck
pnpm --filter @aquila/web test
pnpm --filter @aquila/web build
```

---

## 5. 合规与免责声明

AQUILA 仅作为个人量化工程学习、数据治理与金融研究工具，不构成任何投资建议、证券经纪服务或交易信号推荐。历史回测与因子统计表现不代表未来真实市场收益。
