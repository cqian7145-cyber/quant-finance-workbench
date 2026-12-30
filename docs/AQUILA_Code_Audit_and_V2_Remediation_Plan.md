# AQUILA v1.2.1 深度代码审计报告与 V2 工程根治方案（零迎合严格版）

- **审计日期：** 2026-12-17
- **审计范围：** `apps/api/`、`adapters/`、`workers/qlib/`、`apps/web/src/`、`tests/` 全量源码
- **审计基准：** 机构级美股量化研究标准（Point-in-Time 无前视偏差、复权与股本口径一致性、统计显著性稳健检验、GIPS 组合收益核算、本地应用安全边界）

---

## 一、 总体审计结论（Executive Verdict）

AQUILA v1.2.1 成功搭建了一个结构清晰、UI 完成度高、具备良好安全意识（无实盘下单接口、双时间轴字段设计、证据表结构完整）的**原型级（Prototype / MVP）全栈工作台**。

但若以**严肃量化研究与生产级金融工程标准**进行逐行代码审计，当前系统存在 **5 项会直接导致因子值、公司估值、回测净值与组合收益率算错的 P0 级量化/会计缺陷**、**2 项高危本地安全边界漏洞（P0）**，以及 **5 项伪集成/性能扩展性/工程架构短板（P1–P2）**。现有的 16 项后端单测之所以全部通过，是因为测试夹具采用了“零分红（`adjusted_close == close_raw`）、无拆股、手工构造宏观 Vintage 字典”的理想化合成数据，掩盖了真实美股数据进入管道后的口径冲突。

---

## 二、 核心缺陷清单（按严重度分级，附精确源码证据）

### 【P0 致命级】量化数学、财务会计与安全边界缺陷（必须最先修复）

#### 缺陷 1：回测引擎「开盘成交价」与「收盘盯市价」复权口径错配，凭空制造虚假跳空损益
- **代码定位：** `apps/api/app/services/backtest_engine.py` 第 `280–338` 行（成交计算） vs 第 `368–372` 行（收盘盯市）；数据源 `adapters/market_data/yahoo_chart_client.py` 第 `96–144` 行。
- **根因分析：**
  1. Yahoo Finance v8 接口的 `quote.open/high/low/close`（被写入 `open_raw..close_raw` 及 Gold 数据集 `open..close`）是**仅拆股复权价（Split-Adjusted Only）**；而 `adjclose`（写入 `adjusted_close`）是**拆股 + 历年现金分红向后折算复权价（Total-Return Backward Adjusted）**。
  2. 回测器在调仓日 `t+1` 开盘按 `open`（不含分红折算，历史价格偏高）买入并扣减现金，却在**同一天收盘**（第 `371` 行 `qty * float(day_frame.loc[sym, "adjusted_close"])`）按含分红后复权价估值；下一次调仓卖出时又按 `open` 换回现金！
- **失真后果：** 对任意过去 5 年有分红的美股（如 `XOM`、`JPM`、`MSFT`、`AAPL`），5 年前 `adjusted_close` 比 `close_raw` 低 `8%–20%`。策略买入当天收盘净值会凭空暴跌 `8%–20%`，卖出当天又凭空暴涨 `9%–25%`，回测的年化收益、波动率、Sharpe 与最大回撤在含息股上全部失真。
- **漏检原因：** `tests/quant/test_quant_validation.py` 第 `252–253` 行构造测试数据时设 `close_raw = close_p, adjusted_close = close_p`，人为消除了分红复权差。

#### 缺陷 2：向后拆股复权股价 × SEC 历史未拆股原始股本，导致历史市值缩小 10–40 倍
- **代码定位：** `apps/api/app/services/factor_engine.py` 第 `98–128` 行；`apps/api/app/services/screener_service.py` 第 `78–86` 行。
- **根因分析：** `mkt_cap = float(row["close"]) * shares`。其中 `row["close"]` 已被行情源按截至今日的拆股比例向后除权（例如 `NVDA` 经历 2021 年 1:4 与 2024 年 1:10 拆股后，2021 年初价格已被除以 `40`），但 `shares` 直接读取 SEC EDGAR 2021 年当期 10-Q 披露的原始未拆股股本。
- **失真后果：** 凡发生过拆股的标的（`NVDA`、`AAPL`、`TSLA`、`AMZN`、`GOOGL`、`AVGO`），拆股前的历史市值被低估 $4\times \sim 40\times$，倒数型基本面因子 `earnings_yield_pit`（EP）与 `book_to_market_pit`（BP）被人为放大 $4\times \sim 40\times$，截面多因子排序严重污染。

#### 缺陷 3：SEC XBRL 抽取未按区间长度（Duration）与维度去重，混同单季（3M）、累计数（6M/9M YTD）与年报（12M），直接击穿 DCF 估值与财务因子
- **代码定位：** `adapters/sec/companyfacts.py` 第 `11–31`、`75–78` 行；`apps/api/app/services/screener_service.py` 第 `67–83` 行；`apps/web/src/features/company/CompanyPage.tsx` 第 `151–168` 行。
- **根因分析：**
  1. `dedup_key = (taxonomy, concept, unit_name, end_dt.isoformat(), acc_no)` **漏掉了 `period_start`**。美股 Q2/Q3 的 `10-Q` 中同时存在“单季 3 个月”和“年初至今 6/9 个月 YTD”两组利润/现金流事实（`end_dt` 与 `acc_no` 相同），当前代码随机保留 JSON 中先出现的一条。
  2. `CANONICAL_CONCEPT_MAP` 将 3 个不同 US-GAAP 营收标签全部映射为 `revenue`，但去重键按原始 `concept` 去重，导致同一财报期可并存多条不同口径 `revenue`。
  3. 前端 `CompanyPage.tsx` 的 5 年 DCF 估值沙盒直接执行 `cfRows.find(r => r.canonical_metric === "operating_cash_flow")`：若最新一期是 `10-Q` 单季数据，**会把 1 个季度的自由现金流当作全年基数推演未来 5 年**（企业价值直接低估约 75%），且未从企业价值（EV）加回现金、扣除总负债并除以稀释股本折算每股内在价值。

#### 缺陷 4：路径穿越（Path Traversal）+ 未审核草稿越权写入知识库 + API Key 外带泄露漏洞
- **代码定位：**
  1. `adapters/knowledge_rag/obsidian_rag.py` 第 `128–141` 行 & `apps/api/app/api/v1/router.py` 第 `1612–1638` 行：`export_markdown_to_obsidian` 仅过滤了 `filename`，**完全未校验客户端传入的 `req.subfolder`**（若传入 `../../...` 或盘符绝对路径，`Path(vault) / subfolder` 会逃逸出 Obsidian 知识库写任意目录）；且接口未校验 `r.status == "APPROVED"`，允许未审核的 `DRAFT` 报告直接污染知识库。
  2. `apps/api/app/api/v1/router.py` 第 `1379–1406` 行：`POST /api/v1/ai/test` 在请求未携带 `api_key` 时自动加载本地保存的真实 `saved.api_key`，同时允许请求体任意指定 `req.api_base`。一旦收到恶意构造的 `api_base` 测试请求，后端会将真实 API Key 主动发送至攻击者服务器。此外 `data/ai_provider_config.json` 为磁盘明文存储，未接入 Windows DPAPI 加密。

#### 缺陷 5：模拟投资组合账本将「模拟出入金（`CASH_ADJUST`）」直接计入投资收益率，且历史补录校验失灵
- **代码定位：** `apps/api/app/services/portfolio_ledger.py` 第 `39–66` 行、第 `241–244` 行。
- **根因分析：**
  1. `total_ret = (total_equity / initial_cash) - 1.0`。若初始资金 \$100,000，用户通过 `CASH_ADJUST` 入金 \$50,000，未做任何交易时账本即显示总收益率 **+50.0%**，违背 GIPS 时间加权收益率（TWR）与份额净值法基本会计准则。
  2. 补录历史交易时仅校验“当前最新现金/持仓余额”，未校验交易发生日在历史时间轴上是否导致中间某天现金或持仓跌破零。

---

### 【P1 高危级】统计严谨性、伪集成、时点穿越与性能瓶颈

#### 缺陷 6：`"qlib"` 引擎实为仅读取版本号的空壳脚本，且缺失每日截面标准化与行业/市值中性化
- **代码定位：** `workers/qlib/subproc_train.py` 第 `48–95` 行；`apps/api/app/services/model_engine.py` 第 `288–327` 行。
- **根因分析：**
  1. `subproc_train.py` 仅 `import qlib` 获取 `qlib.__version__`，未调用任何 Qlib `DataHandlerLP`、`CSZScoreNorm`、`DatasetH` 或 `PortAnaRecord`，实为裸调 `lightgbm.LGBMRegressor`。
  2. 特征与前向收益标签均在跨年全样本上做全局 `StandardScaler` 与 MSE 回归，**缺失每日截面去极值（MAD）、截面 Z-Score/Rank 标准化、行业与对数市值正交中性化，且未对标签 `fwd_ret_H` 做每日截面去均值**，导致模型大量拟合市场整体涨跌（Market Beta）而非截面选股排序能力（Cross-Sectional Alpha）。

#### 缺陷 7：因子重叠周期 $t$ 统计量未做 Newey-West HAC 修正，截面相关性误用混合面板计算
- **代码定位：** `apps/api/app/services/factor_engine.py` 第 `347–358`、`456` 行。
- **根因分析：** `horizon_days = H`（如 5 日或 20 日）时，逐日计算的 `H` 日前向收益 IC 序列存在 $H-1$ 阶强自相关，直接用 $\sqrt{N_{\text{days}}}$ 计算 $t$-stat 会使显著性虚高约 $\sqrt{H}$ 倍（20 日周期虚高逾 4 倍），极易把噪声误判为显著因子；因子相关性矩阵直接对跨年长表算 Spearman，混淆了时间序列趋势与截面共线性。

#### 缺陷 8：FRED 宏观适配器默认模式导致历史 PIT 查询全部返回空集，且忽略宏观指标发布滞后（Release Lag）
- **代码定位：** `adapters/fred/client.py` 第 `52–63`、`144–157` 行；`adapters/fred/vintage.py` 第 `16–20` 行。
- **根因分析：** 无 `FRED_API_KEY` 时所有历史宏观观测值的 `vintage_date` 均被写为拉取当日（如 `2026-12-17`），导致任何历史 `as_of_date`（如 `2023-05-01`）经 `vintage_date <= decision_date` 过滤后变成空列表；即使配置了 Key，代码传入 `realtime_start = realtime_end = today` 也只拉取了今日终值快照而非 ALFRED 全历史初值修订表；同时把月度 CPI/失业率所属月份首日（`2024-03-01`）当作可知日期，忽略了次月中旬才发布的真实 `release_at` 滞后。

#### 缺陷 9：增量行情局部覆写破坏拆股连续性，且 `Dataset.content_hash` 不校验价格内容
- **代码定位：** `apps/api/app/services/data_pipeline.py` 第 `441–453`、`567–570` 行。
- **根因分析：** 增量拉取仅删除 `trade_date >= start_date` 的日线，一旦某股发生拆股，旧日期区间保留旧复权基准而新区间写入新基准，拼接处出现断崖跳空；`Dataset.content_hash` 仅哈希起止日期、行数与股票列表字符串，未对 Parquet 数据帧实际数值做哈希校验。

#### 缺陷 10：AI 投研属于“硬编码 8 步瀑布流”而非真 L3 Agent 工具规划，且缺少 10-K 正文、引文校验与笔记 PIT 过滤
- **代码定位：** `apps/api/app/services/ai_research.py` 第 `349–362`、`510–527`、`633–662` 行；`adapters/llm/gemini_client.py` 第 `218–234` 行。
- **根因分析：**
  1. Gemini 未挂载原生 `tools / functionDeclarations`，Python 固定顺序跑完 8 个查询再一次性塞给模型，无法处理多公司对比、特定因子追问或动态补充检索；11 个声明工具中有 3 个从未被调用。
  2. `get_backtest_report` 不按标的过滤，张冠李戴地把无关回测写入个股报告；`search_research_notes` 未过滤笔记文件时间戳，历史 `as_of_date` 回放会读取未来撰写的 Obsidian 笔记。
  3. 未采集 SEC 10-K/10-Q 文本章节（Item 1A / Item 7），定性分析缺乏一手披露语料；Gemini JSON 输出未启用严格 `responseSchema` 与后置 `[CLAIM-ID]` 数值一致性核查。

---

### 【P1/P2 工程架构级】性能、并发、数据库治理与前端交互短板

#### 缺陷 11：特征缓存“只写不读”+ `iterrows()` 双重循环 + N+1 查询 + 伪异步阻塞 + SQLite 非 WAL 模式
- **代码定位：** `factor_engine.py` 第 `73–97`、`204–211` 行；`screener_service.py` 第 `179–181` 行；`session.py` 第 `78–83`、`127` 行；`schemas.py` 第 `62, 81, 109, 129` 行。
- **根因分析：**
  - `feature_cache` 每次写入 Parquet 后从不读取复用；`_compute_pit_fundamental_panel` 用 `iterrows()` 逐行匹配财报，复杂度 $O(S \cdot T \cdot F \log F)$；Screener 对 $N$ 只股票发起 $2N$ 次 SQL 查询。
  - SQLite 未开启 `PRAGMA journal_mode=WAL;`，并发读写易锁库；启动直接 `Base.metadata.create_all()` 架空 Alembic 迁移版本管理。
  - 所有耗时接口默认 `run_async = False` 同步阻塞 HTTP 请求，前端无任务进度流（SSE/轮询），且 `JobManager` 取消按钮无法终止外部子进程（`qlib` / `tradingagents.exe`）。

#### 缺陷 12：前端无 URL 路由状态、右侧 Copilot 抽屉不随当前标的刷新、缺乏端到端 TypeScript 类型生成
- **代码定位：** `apps/web/src/app/App.tsx`、`apps/web/src/components/ResearchCopilotDrawer.tsx` 第 `32–47` 行、`apps/api/app/api/v1/router.py`（1,806 行单文件路由）。
- **根因分析：** 刷新浏览器即重置回首页与默认股票 `MSFT`；切换到 `NVDA` 时右侧 Copilot 仍显示全局最新一篇（如 `MSFT`）的证据卡片；前后端未通过 `openapi-typescript` 自动同步接口类型，存在大量 `any`；后端 `1,806` 行代码堆叠在单个 `router.py` 中。

---

## 三、 高质量 V2 工程根治与架构升级方案（Actionable Remediation Blueprint）

### Phase 1（第 1 周）：根治量化口径、会计核算与安全红线（修复 P0 缺陷 1–5）

1. **统一回测复权价格体系与现金分红会计（根治缺陷 1 & 9）：**
   - 在 Silver/Gold 数据集显式构建统一的**总回报复权因子** $A_t = \text{adjusted\_close}_t / \text{close\_raw}_t$，派生一致的总回报开高低收序列 `open_tr = open_raw * A_t`、`close_tr = adjusted_close`，或提供第二种精确会计模式：**全程采用未复权真实现货价 + 在 `CorporateAction` 除权除息日（`ex_date`）按持仓精确派发现金股息与拆分股数**，严禁在成交与盯市之间混用两种复权基准。
   - 行情同步检测到新 `SPLIT` 事件时，自动触发该 `security_id` 全历史区间重拉并重算真实数值列 SHA-256（`pd.util.hash_pandas_object(df, index=True)`）作为 `Dataset.content_hash`。
2. **还原未复权历史市值与规范化 SEC XBRL TTM 财务引擎（根治缺陷 2 & 3）：**
   - 利用 `market.corporate_actions` 中的拆股记录计算时点累计拆股乘数 $\Pi_{\tau > t} \text{split\_ratio}_\tau$，将向后拆股复权价还原为当日真实未复权成交价 $P_{t,\text{unadj}}$ 后再乘以 SEC 当期披露股本计算真实历史 `market_cap_pit`（或将历史股本同步向后拆股调整，保持分子分母同基准）。
   - 重构 `adapters/sec/companyfacts.py`：过滤剔除含 `segment` 维度的分部明细行；根据 `(period_end - period_start).days` 严格分类 `Q_SINGLE (75..105d)`、`YTD_6M (165..195d)`、`YTD_9M (255..285d)`、`FY_12M (350..380d)` 与资产负债表时点存量 `INSTANT`；自动由 `FY - (Q1+Q2+Q3)` 或 `YTD_9M - YTD_6M` 推导缺失单季值并合成严格的 **滚动十二个月（TTM）** 指标；按 `canonical_metric` 优先级去重。
   - 升级前端 DCF 沙盒：强制采用最新 PIT TTM 自由现金流为基数，补齐 `Implied Equity Value = Implied EV + Cash - Total Debt` 与 `Implied Value Per Diluted Share`，并自动与当前股价对比安全边际。
3. **封堵路径穿越、强制审核状态机与本地密钥 DPAPI 加密（根治缺陷 4）：**
   - 在 `export_markdown_to_obsidian` 中强制执行：
     ```python
     resolved_vault = vault.resolve()
     resolved_target = (resolved_vault / subfolder / safe_name).resolve()
     if not resolved_target.is_relative_to(resolved_vault):
         raise PermissionError("Path traversal outside Obsidian vault is prohibited.")
     ```
     并在路由层强制校验 `if r.status != "APPROVED": raise AquilaError("REPORT_NOT_APPROVED", ..., status_code=409)`。
   - 在 `POST /api/v1/ai/test` 中：只要请求自定义了非官方白名单 `api_base`，禁止回退读取已保存的 `saved.api_key`（必须随请求重新输入待测 Key）；使用 Windows 原生 `CryptProtectData`（DPAPI）加密 `data/ai_provider_config.json` 中的密钥字段，并为本地写接口增加启动随机生成的 `X-Aquila-Session-Token` 校验防跨站请求伪造。
4. **重构组合账本为 GIPS 份额净值法（Unitized NAV / Time-Weighted Return）（根治缺陷 5）：**
   - 引入组合份额（`units`）与单位净值（`unit_nav`，初始为 `1.0000`）：`CASH_ADJUST` 出入金按当日单位净值申购/赎回组合份额而不改变 `unit_nav`，从而彻底剥离出入金对投资收益率的污染；每次写入或补录历史交易时按时间轴全量回放逐日现金与持仓余额，任一日出现负现金或卖空立即回滚报错，并落盘 `portfolio_snapshots` 生成组合历史净值曲线。

---

### Phase 2（第 2 周）：升级真截面量化流水线与统计稳健检验（修复 P1 缺陷 6–8, 11）

1. **向量化 `merge_asof` 基本面引擎与多级特征缓存（根治缺陷 11）：**
   - 废弃 `_compute_pit_fundamental_panel` 中的 `iterrows()` 循环，改用 DuckDB `ASOF JOIN`（`ASOF LEFT JOIN financial_facts ON bars.security_id = facts.security_id AND bars.decision_ts >= facts.available_at`）或 `pd.merge_asof`，将 500 只股票 × 10 年日线的 PIT 对齐耗时从分钟级降至 **< 300ms**；命中 `(dataset.content_hash, factor_code_version, horizon)` 指纹时直接零拷贝读取 `feature_cache`。
   - Screener 改写为单条 DuckDB / SQL 窗口聚合查询，彻底消除 $2N+1$ 循环查库。
2. **引入截面预处理、行业/市值中性化、真 Qlib Handler 与滚动重训（根治缺陷 6）：**
   - 构建标准每日截面流水线：`MAD 去极值 → 行业中位数填充 → 对数市值 + GICS 行业哑变量 OLS 残差中性化 → 每日截面 Z-Score / Rank 标准化`；将监督学习目标改为**每日截面去均值超额收益**或 LightGBM `lambdarank` 排序损失。
   - 在 `workers/qlib/` 中真正接入 Qlib `DataHandlerLP`、`DatasetH` 与滚动窗口训练器（`RollingRetrainer`：例如每季度/半年滚动重训一次模型，拼接全部纯样本外 OOS 预测再送入回测），消除单次静态切分的时代偏差。
3. **Newey-West HAC 显著性检验与截面相关性均值（根治缺陷 7）：**
   - 为 `FactorEvaluation` 增加滞后阶数 $L = H - 1$ 的 **Newey-West HAC 稳健 $t$ 统计量**、**非重叠周期采样 IC** 以及多因子多重假设检验的 **Deflated Sharpe Ratio / Benjamini-Hochberg FDR 校正提示**；将因子相关性矩阵修正为“每日截面 Spearman 相关矩阵的时间序列均值”。
4. **完善 ALFRED 全历史修订拉取与宏观发布日历滞后模型（根治缺陷 8）：**
   - 有 `FRED_API_KEY` 时拉取 `realtime_start=2015-01-01` 至 `9999-12-31` 全量修订记录及 `fred/release/dates` 真实公布时间戳；无 API Key 降级模式下，为月度/季度指标配置保守法定发布滞后表（如月度 CPI/非农滞后 `+18` 自然日、季度 GDP 初值滞后 `+32` 自然日），并在 UI 明确标记 `ESTIMATED_RELEASE_LAG`（区分于精确 `ALFRED_VINTAGE`），确保无 Key 时历史 PIT 回放既不报错返回空集，也不产生当月 1 日即知月末宏观数据的前视穿越。

---

### Phase 3（第 3 周）：升级真 L3 工具调用 Agent、10-K 文本分块检索与现代化前后端工程（修复缺陷 10, 12）

1. **Gemini 原生 Function Calling 多步推理 + SEC 10-K/10-Q 正文 RAG + 引文核验器（根治缺陷 10）：**
   - 在 `GeminiAdapter` 中接入 Gemini 原生 `tools: [{"functionDeclarations": ...}]` 与 `responseSchema`，设置最多 5 轮受控只读工具调用上限（支持跨公司对比、拉取指定因子/实验详情）；扩展 SEC 采集器提取 10-K/10-Q 的 `Item 1A (Risk Factors)` 与 `Item 7 (MD&A)` 章节分块写入带 `available_at` 元数据的 LanceDB 索引（检索强制附加 `WHERE available_at <= as_of_date`）。
   - 新增**确定性引文校验器（Citation Verifier）**：正则提取模型输出中的所有 `[CLAIM-*]` 标签与关键数值，若引用了不存在的 `claim_id` 或篡改了已核验事实数值，自动标记校验警告或打回重生成。
2. **数据库与异步任务底座加固：**
   - SQLite 连接默认启用 `PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA busy_timeout=30000;`；统一启动流程为 Alembic 编程式 `command.upgrade(alembic_cfg, "head")`；在 `JobManager` 中切换至进程组管理（Windows Job Object / `Popen.terminate()`）并向前端暴露 `/api/v1/jobs/{job_id}/events` SSE 实时进度流。
3. **前后端解耦与类型安全（根治缺陷 12）：**
   - 将 1,806 行的 `router.py` 按领域拆分为 `market.py`、`companies.py`、`quant.py`、`backtests.py`、`portfolios.py`、`ai_research.py`、`data_ops.py` 七个子路由模块。
   - 前端引入 `TanStack Router` 或 `React Router`（将模块、标的、财报 PIT 截止日编码进 URL 如 `/company/NVDA?tab=valuation&pit=2025-12-31`），修复 `ResearchCopilotDrawer` 随 `activeSymbol` 自动联动过滤报告，并接入 `openapi-typescript` 消灭全部手写 `any`。
4. **对抗性量化回归测试集（Adversarial Quant Test Suite）：**
   - 新增专门针对上述真实陷阱的对抗单测：① **高股息股（4% 分红率）跨除息日回测能量守恒测试**；② **1:10 拆股前后市值与 EP/BP 因子连续性测试**；③ **同一 10-Q 内 3M 单季与 9M YTD 并存时的 TTM 抽取精度测试**；④ **补录历史交易与模拟入金 0% 收益率不变性（GIPS TWR）测试**；⑤ **`subfolder="../../"` 路径穿越与 `api_base` 密钥外带拦截安全测试**。
