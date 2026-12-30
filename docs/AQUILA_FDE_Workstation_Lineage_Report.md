# AQUILA 美股量化与 AI 投研工作台：对《AI 商业与金融研究工作站》的借鉴、重构与工程化演进报告

- **报告版本：** v1.0（对应 AQUILA v1.2.1）
- **编制日期：** 2026-12-17
- **源参考文档：** `AI_Business_Finance_FDE_Workstation.md`（《AI 商业与金融研究工作站 / FDE 实战工具地图》，2026-12-03 版）
- **目标工程仓库：** `d:\量化金融工作台`（GitHub: `cqian7145-cyber/quant-finance-workbench`）

---

## 1. 执行摘要（Executive Summary）

《AI 商业与金融研究工作站》（以下简称**“原 FDE 手册”**）是一份面向个人研究者与前线部署工程师（Forward Deployed Engineer, FDE）的工具选型地图、方法论纲领与八周学习手册。原手册深刻洞察了金融与商业研究中的核心矛盾：**工具碎片化、数据口径失真、AI 幻觉缺乏审计、量化回测易受未来函数污染**，并提出了以十款专业软件构建个人实验室的建议蓝图；但原手册亦明确指出其架构图属于*“建议设计，非现成产品集成”*，尚未在本地 Windows 环境中完成跨软件代码打通与自动化验证。

**AQUILA（AI-Powered US Equity Research & Quantitative Workstation）**完整继承了原 FDE 手册的**工具生态基因、中心化数据底座思想、L1–L3 AI 受控协作范式与严苛的研究合规红线**，并将其从一份“概念与学习指南”全面工程化落地为一套 **21,000+ 行代码、涵盖十大交互模块、16 项后端契约/量化/安全测试与 5 项前端测试全通过的 Local-first 生产级工作台**。

| 演进维度 | 原 FDE 手册（`AI_Business_Finance_FDE_Workstation.md`） | AQUILA 工作台工程实现（v1.2.1） | 演进本质 |
| :--- | :--- | :--- | :--- |
| **形态定位** | 十款独立桌面/开源软件的学习指南与组合建议 | 模块化单体 Web 工作台 + FastAPI + 湖仓一体 + 隔离计算 Worker | 从“分散操作手册”升级为“统一软件系统” |
| **十款工具关系** | 手工导出 CSV 或待编写适配器的松散组合 | 统一 `adapters/*` 隔离层 + `/api/v1/integrations` 实时健康探针 | 从“假设可用”升级为“实测状态驱动” |
| **数据存储底座** | 建议从 CSV 过渡至 PostgreSQL 的 7 张概念草表 | 六层逻辑 Schema（27 张表 + 3 个 `mart` 视图）+ Bronze/Silver/Gold Parquet + DuckDB | 从“草表设计”升级为“可迁移湖仓架构” |
| **量化防偏差** | 强调披露时间、复权、滑点、幸存者偏差与标签泄漏风险 | 代码级强制 `available_at <= t`、ALFRED Vintage、Purge/Embargo 切分、`next_open` 含成本成交 | 从“口头原则”升级为“算法约束与单测断言” |
| **AI 与 Gemini** | 区分 Google AI Pro 会员与 API Key，提倡只读 MCP 与事实/假设分离 | 原生 Google Gemini 4/3.5 REST 适配器、脱敏密钥保险箱、11 个只读工具与 SHA-256 证据账本 | 从“提示词模板”升级为“可审计证据工程” |
| **实战闭环** | 项目 A/B/C/D 四个分阶段手工实验与八周清单 | 十大常态化一级模块（Company、Factor Lab、Model Lab、Backtest、Portfolio、AI Research 等） | 从“一次性练习”升级为“可持续复利工作流” |

---

## 2. 十款软件生态的继承与工程职责重构（对应原手册 §01 & §02）

原手册 §01 与 §02 梳理了十款核心软件，并按商业与 FDE 学习价值划分为 `S / A / B` 三档优先级。AQUILA 完整保留了“**复用专业底层引擎，而非重复造十套轮子**”的核心策略，同时根据系统运行耦合度将其重构为 `P0（核心底座）/ P1（研究闭环增强）/ P2（外围专题交换）` 三级工程适配器：

| 原手册工具（原优先级） | 原手册核心思想与痛点洞察 | AQUILA 工程优先级与落点 | AQUILA 具体实现与升级细节 |
| :--- | :--- | :--- | :--- |
| **1. OpenBB ODP** (`S`) | 数据集成与服务框架而非行情商本身；不同 provider 延迟、字段与授权各异，需查实际 `/docs` 并记录复权与时间戳（§2.1） | **P0** · `adapters/openbb/` | 实现 `version_probe.py` 动态探测 `/openapi.json` 与本机 Conda 包版本；同时直连官方 SEC EDGAR 与 FRED，确保 OpenBB 未装扩展或离线时主系统零故障运行。 |
| **2. Metabase** (`S`) | 自托管 BI 与只读 MCP 数据探索；**严禁为重建容器删除已有数据**，应用库与业务库必须分离（§2.9, §4.3, §08） | **P0** · `adapters/metabase/` + `mart.*` | 遵守零破坏铁律，不触碰已有容器；在数据库中建立独立 `mart` 只读视图层与 `aquila_bi_readonly` 角色，并提供 `/api/health` 探针与 JWT Guest Embed 签名器。 |
| **3. Qlib** (`A`) | 专注数值特征、LightGBM 训练与统计回测（区别于 LLM 叙事）；首个任务要求输出 IC、Rank IC、年化收益与最大回撤（§2.10） | **P0** · `workers/qlib/` | 通过独立子进程调用本机隔离 `qlib` Conda 环境（`pyqlib==0.9.7`, `lightgbm==4.7.0`），彻底规避与主 API 的依赖冲突，自动导出 OOS 预测 Parquet 与特征重要性。 |
| **4. Fincept Terminal** (`S`) | 图形化多维金融终端；首个任务要求分析微软（MSFT）营收增长、利润率、现金流、估值及所属财报期间（§2.2） | **P1** · `CompanyPage.tsx` + `adapters/fincept/` | 将其综合研究体验内化为 AQUILA 原生 **Company 八大子页**（含 XBRL 报表与 5 年 DCF 估值假设沙盒，实测入库 MSFT 766 条财务事实），保留桌面版作外部交叉核验。 |
| **5. TradingView** (`A`) | K 线、20/60 日均线交叉观察、手续费滑点核对与 Paper Trading；明确指出**网站不是可随意抓取的公共行情 API**（§2.7） | **P1** · `CandlestickChart.tsx` | 采用开源 **TradingView Lightweight Charts** 构建原生 K 线组件，内置 SMA 20/60、成交量柱、十字准星实时 OHLCV HUD 与官方合规署名，数据完全由自有 API 驱动。 |
| **6. TradingAgents** (`A`) | 多角色投研辩论与风险审查；**精准指出 npm 版不支持原生 Windows，建议核查 Python `v0.7.1`**，要求区分事实、假设与未知（§2.8） | **P1** · `adapters/tradingagents/` | 实测定位本机 `tradingagents==0.7.1` 独立 CLI（`Scripts\tradingagents.exe`），封装无阻塞子进程调用与 Markdown 结构化解析器，输出强制标记为 `DRAFT` 待人工复核。 |
| **7. KNIME** (`A`) | 可视化 ETL（类型转换、缺失值、去重）；明确指出**不要用节点重写 Qlib，Python 更适合版本控制与自动测试**（§2.6, §3.4） | **P1** · `adapters/knime/` + `data_pipeline.py` | 复杂量化与自动化质量门禁由 Python + Pytest 承担；同时为本机 `knime-workspace` 生成带版本哈希的 Parquet/CSV 交换清单（`workflow_runner.py`）。 |
| **8. Power BI Desktop** (`A`) | 擅长星型模型与 DAX 指标；与 Metabase **只需共享底层数据源与统一指标口径，无需强行互相嵌入**（§2.3, §3.3） | **P2** · `adapters/powerbi/` | 通过只读 PostgreSQL `mart.*` 视图与 `data/gold/*.parquet` 开放标准语义契约，供本机 Power BI Desktop 直接建模。 |
| **9. GnuCash** (`A`) | 复式记账（资产=负债+权益）、区分资本支出与费用、CSV 导出；**严禁 AI 自动改写正式账簿**（§2.4） | **P2** · `portfolio_ledger.py` + `adapters/gnucash/` | 构建确定性重算的模拟组合账本（支持买/卖/分红/拆股/现金调整，强制 `simulation=true`），并提供多借贷分录 GnuCash CSV 导出器，绝不触碰正式账簿文件。 |
| **10. Moomoo** (`B`) | 建立科技股观察池（记录主营与核心逻辑）；OpenAPI/OpenD 权限因账户而异，**严禁泄露密码且仅限只读行情**（§2.5） | **P2** · `adapters/moomoo/` + `Watchlist` | 在 Dashboard 落地带投资逻辑标签（`thesis_tag`）的核心观察池；实现 OpenD `11111` 端口只读连通探针，系统级硬编码 `trading_enabled = False`。 |

---

## 3. 数据架构与表结构血缘：从「7 张建议表」到「六层 Schema 湖仓一体」（对应原手册 §01 架构图 & §3.2）

### 3.1 中心辐射式（Hub-and-Spoke）数据总线思想
原手册 §01 全局架构图与 §3.2 提出了一条极具工程远见的准则：**“用统一数据库连接工具，而不是让它们两两连接。最简单的共同语言是 CSV / JSON / SQL，其次才是 API 和 MCP。”**

AQUILA 完全遵循这一拓扑结构，消除了十款工具两两耦合带来的 $O(N^2)$ 脆弱性：
- **关系与事务中枢（PostgreSQL + SQLite `schema_translate_map` 双引擎）：** 承载证券主数据（内部不可变 UUID `security_id` 应对 `FB` → `META` 等代码变更）、申报索引、后台任务锁、模拟账本与 AI 证据链。
- **大规模分析数据湖（Bronze / Silver / Gold Parquet + DuckDB）：** 承载数万条历史 OHLCV 日线、特征矩阵与模型样本外预测，由 DuckDB 执行零拷贝分析扫描，避免将大宽表塞入关系型 JSONB。

### 3.2 核心数据库表的一一映射与扩展
原手册 §3.2 提出了 7 张概念草表及两条关键批注。AQUILA 对其进行了精确的取舍与规范化扩充（拆分为 3 个带完整升降级策略的 Alembic 迁移脚本 `0001`–`0003`，共 27 张业务表 + 3 张只读 BI 视图）：

1. `market_prices`（原手册） → **`market.daily_bars` & `market.corporate_actions`（AQUILA）**：保留原手册 `symbol, trade_date, close, volume, currency, adjustment, source`，新增 `open_raw/high_raw/low_raw/close_raw`、`adjusted_close`、`session_type`、`delay_status`（如 `EOD_DELAYED`）与拆股/分红公司行动表。
2. `company_financials`（原手册） → **`market.filings` & `market.financial_facts`（AQUILA）**：直接采纳原手册第 279 行核心警示——*“`published_at` 不能用财报期末日期代替，否则可能出现未来数据泄漏”*，严格拆分 `period_end`（财报期末）与 `filed_at` / `available_at`（SEC 实际接收披露时间戳，建立 `idx_financial_facts_pit` 复合索引）。
3. `account_entries`（原手册） → **`research.portfolios` & `research.portfolio_transactions`（AQUILA）**：保留交易号、科目/类型、精确 `NUMERIC(20,8)` 金额与币种，增加 `CHECK (simulation = TRUE)` 数据库级物理约束。
4. `quant_predictions`（原手册） → **`research.datasets`、`research.factor_values`、`research.factor_evaluations` & `research.experiments`（AQUILA）**：绑定数据集 SHA-256 `content_hash`、Git `code_commit`、环境指纹与随机种子，并将大规模预测分值落盘为 `data/artifacts/predictions/*.parquet`。
5. `quant_daily_returns`（原手册） → **`research.strategies`、`research.backtest_runs`、`research.backtest_metrics`、`research.daily_returns` & `research.simulated_fills`（AQUILA）**：完整记录毛收益、净收益、基准收益、换手率、成本拖累（`cost_drag`）与水下回撤序列。
6. `research_reports` + 原手册第 279 行建议的 `research_evidence` → **`ai.agent_runs`、`ai.tool_calls`、`ai.research_reports` & `ai.research_evidence`（AQUILA）**：原手册仅用一句话建议*“多证据研究报告宜额外建立 `research_evidence` 一对多表”*，AQUILA 将其完整落地为带 `claim_id`、数据源 URL、查询参数与 SHA-256 内容摘要的一对多证据溯源表。
7. `business_orders`（原手册模拟零售订单表） → **主动裁剪**：为保持 AQUILA 对“美股与 ETF 投研工作台”的纯粹边界，主动剔除了线下门店 CRM 订单表，避免产品定位发散。

---

## 4. AI 协作等级、Google Gemini 集成与受控提示词工程（对应原手册 §04）

原手册 §04 对 AI 在金融系统中的定位给出了三项极具实战价值的指导，AQUILA 将其全部转化为代码级机制：

1. **从 L1 人工粘贴迈向 L2 原生模型 + L3 受控工具调用（§4.1）：**
   - **L3 受控工具箱（`ReadOnlyResearchToolbox`）：** 实现了 `get_company_profile`、`get_sec_filings`、`get_financial_facts`、`get_macro_series`、`get_price_bars`、`get_backtest_report`、`search_research_notes` 等 11 个只读受控函数，每次调用自动记录耗时与脱敏参数至 `ai.tool_calls`，AI **完全不拥有直接执行任意 SQL 或修改原始行情的权限**。
   - **L2 原生 Google Gemini API 深度集成（`adapters/llm/gemini_client.py`）：** 原生对接 Google Gemini REST `v1beta` 接口，支持按任务难度分级切换 **Gemini 4 Hydrogen**（日常 Agent 与项目分析）、**Gemini 4 Neon / Carbon**（复杂数学与深度金融研究）及 **Gemini 3.5 Flash-Lite**（高吞吐批量任务），并自动过滤 `thought: true` 内部思考分片。
2. **严格区分“个人会员”与“开发者 API Key”及密钥安全（§4.2 第 314 行）：**
   - 原手册特别提醒：*“会员与 API 是两回事。Google AI Pro 不代表任意第三方应用都可以直接用 Google 登录获得模型额度……不要把 API Key 写入 Markdown、Git 仓库或聊天截图。”*
   - AQUILA 据此设计了专门的 `AiConfigModal` 与本地密钥保险箱（`data/ai_provider_config.json`，已列入 `.gitignore`）：通过 `x-goog-api-key` HTTP 头传输密钥（绝不拼接在 URL 中），前端状态接口全程掩码（如 `AIza••••9xQ2`），工具日志自动执行 `redact_secrets()` 脱敏。
3. **两大经典提示词的算法化固化（§4.4 第 347–362 行）：**
   - 原手册中的**《企业投研提示词》**（要求逐项注明来源、财报期间、币种；严格区分已披露事实、推断和待核实事项；缺少数据时不编造；不提供买卖指令）被直接编译为 AQUILA 的 `RESEARCH_SYSTEM_INSTRUCTION` 与 `ResearchReport` 结构化输出契约（强制分离 `facts`、`calculations`、`hypotheses`、`bull_case`、`bear_case`、`risks`、`unknowns`）。
   - 原手册中的**《量化代码审查提示词》**（检查标签定义、训练/验证/测试时间边界、财报披露时间、复权、交易成本、幸存者偏差和数据泄漏）被固化为 Factor Lab 与 Model Lab 每次运行自动输出的 `leakage_audit` 与 `split_audit` 诊断面板。

---

## 5. 从「四个实战项目与八周路线」到「十大常态化工作台模块」（对应原手册 §05, §06 & §07）

原手册 §05 设计的四个递进式实战项目与 §06 的八周交付物，构成了 AQUILA 前端十大一级模块的直接原型：

- **原手册「项目 A：一家科技公司（如微软）的商业与资本研究」**
  → 演化为 **Module 3 `Company`（八大子页）+ Module 9 `AI Research`**：自动拉取微软（CIK `0000789019`）官方 SEC 10-K/10-Q 申报与 XBRL 事实，同币种展示营收、毛利率、净利率、ROE 与经营现金流，内置交互式 5 年 DCF 估值假设沙盒，并由 Research Director 生成带 `[CLAIM-XBRL-...]` 证据引用的多空对照简报。
- **原手册「项目 B：模拟公司账务与多口径 KPI 核对」**
  → 演化为 **Module 8 `Portfolio` + Module 4 `Screener`**：吸收了原手册“账务平衡、分母为零或缺失时标为不可计算（前端严格渲染 `N/A`，绝不伪造静态假数字）、每个 KPI 附明确公式说明”的严谨作风。
- **原手册「项目 C：第一份 AI 量化研究报告（Qlib LightGBM 基线）」**
  → 演化为 **Module 5 `Factor Lab` + Module 6 `Model Lab` + Module 7 `Backtest`**：完整实现了时间序列切分、跨边界标签泄漏隔离（Purge & Embargo）、9 类技术与 PIT 基本面因子 IC/Rank IC/分层年化收益评估、隔离 Qlib LightGBM 训练，以及扣除佣金与滑点后与 `SPY` 基准对比的净值曲线与水下回撤图。
- **原手册「项目 D：FDE 级交付规范（权限控制、审计留痕、越权测试与验收文档）」**
  → 演化为 **AQUILA 全局安全护栏与自动化验收体系**：参数化白名单 Screener（拦截 SQL 注入）、后台长任务心跳锁与崩溃恢复（`job_manager.py`）、`README.md` / `INVENTORY.md` / PowerShell 一键运维备份脚本，以及 `tests/security/` 与 `tests/e2e/` 自动化测试套件。

---

## 6. 数据治理、防偏差与安全红线的代码级兑现（对应原手册 §08）

原手册 §08 提出的六条《数据、安全与研究规范》，在 AQUILA 中均拥有对应的代码防线与自动化测试：

1. **时点对齐防前视偏差（Point-in-Time Enforcement）：** `test_04_point_in_time_filing_disclosure_and_macro_vintage_filter` 专门构造了“9 月 30 日财季结束、11 月 5 日才披露 10-Q”的经典测试场景，证明 10 月 15 日的历史决策完全无法读取三季报数据，且 2026 年的宏观修订值不会泄漏进 2018 年的决策时点。
2. **标签窗口隔离与成交真实性：** `test_08` 与 `test_10` 强制验证了信号在 `t` 日收盘产生后只能在 `t+1` 日开盘（`next_open`）含滑点与手续费成交（拒绝同根 K 线收盘无成本成交），并在训练/验证/测试边界自动剔除重叠的前向收益标签窗口。
3. **幸存者偏差透明披露：** 使用静态 50 只观察股构建的数据集在回测界面顶部自动挂载醒目的黄色 `SURVIVORSHIP_BIAS_NOTICE` 风险提示条，明确区分“当前存续观察池”与“历史时点成分股池”。
4. **AI 默认只读与物理级禁绝实盘交易：** `test_zero_live_trading_endpoints_exist` 扫描整个 FastAPI 路由表，确保系统中不存在任何 `/orders`、`/place-order`、`/broker/trade` 接口；`ReadOnlyResearchToolbox` 对任何写库或交易伪造工具名直接抛出 `403 AI_PERMISSION_DENIED`。
5. **研究资产留痕（失败也是资产）：** 失败的量化实验与报错堆栈完整保留在 `research.experiments` 表中不被静默覆盖；向本地 Obsidian 知识库导出 Markdown 报告时默认强制 `overwrite=False`，防止误覆写人工研究笔记。

---

## 7. AQUILA 相比原手册的战略演进与增量创新

在忠实继承原手册精髓的基础上，AQUILA 结合美股量化工程实践做出了四项关键升级：

1. **权威官方数据源的一等公民化：** 在 OpenBB 之外，新增了内置 Fair Access 限流（`< 8 req/s`）与本地 Bronze 缓存的 **SEC EDGAR 官方直连适配器**及 **FRED / ALFRED 宏观适配器**，使核心基本面与宏观数据摆脱对第三方聚合插件的单一依赖。
2. **本地知识库（Obsidian + LanceDB / Okapi-BM25 RAG）闭环：** 原手册推荐使用云端 NotebookLM 管理教材与笔记；AQUILA 进一步打通了本机 `D:\Economics-Finance` 知识库的混合向量/词法检索引擎（`adapters/knowledge_rag/obsidian_rag.py`），实现“外部数据采集 → 量化实验 → AI 证据简报 → 人工审核 → 回写本地 Obsidian 知识库并可被后续检索”的全本地闭环。
3. **零守护进程开箱即用的双模数据库引擎：** 针对个人研究者本机 Docker 未启动或 PostgreSQL 凭据待配置的常见痛点，利用 SQLAlchemy 2 `schema_translate_map` 实现了 **PostgreSQL 六层 Schema 与本地单文件 SQLite 的无缝兼容**，既保留了企业级多 Schema 迁移结构，又做到了克隆即跑。
4. **高密度金融终端交互体验（`shadcn/ui` + Framer Motion）：** 通过 `Ctrl+K` 全局命令面板、十字准星实时 OHLCV HUD、鼠标追踪聚光卡片与右侧可折叠 Research Copilot 证据抽屉，将原本分散在十个软件窗口中的割裂操作浓缩进一个高信息密度、深浅双主题的现代化 Web 工作台。

---

## 8. 结论

如果说《AI 商业与金融研究工作站》绘制了**“个人研究者如何像 FDE 一样思考，并用十款专业工具理解商业、会计、数据工程、量化与 AI”**的思想蓝图，那么 **AQUILA** 就是这份蓝图在美股投研领域的**完整工程实体**。它没有试图用华丽的 AI 话术替代扎实的数据工程，而是把原手册中最宝贵的资产——**统一数据契约、时点防泄漏纪律、工具职责边界、只读可审计 AI 与实事求是的研究伦理**——铸造进了每一张数据表、每一个适配器与每一条自动化测试之中。
