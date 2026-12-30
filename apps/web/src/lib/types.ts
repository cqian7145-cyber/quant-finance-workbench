export type ModuleId =
  | "dashboard"
  | "market"
  | "company"
  | "screener"
  | "factor-lab"
  | "model-lab"
  | "backtest"
  | "portfolio"
  | "ai-research"
  | "data-center";

export interface GeminiModelOption {
  id: string;
  label: string;
  tier: string;
  description: string;
}

export interface AiEngineStatus {
  provider: "gemini" | "openai_compatible" | "local_deterministic";
  model: string;
  api_base: string;
  configured: boolean;
  masked_key: string | null;
  key_source: string;
  encrypted_at_rest?: boolean;
  mode_label: string;
  supported_gemini_models: GeminiModelOption[];
}

export interface MarketSessionInfo {
  utc_now?: string;
  new_york_now?: string;
  timezone_display: string;
  session_state: string;
  live_trading_enabled?: boolean;
  data_feed_mode?: string;
}

export interface HealthResponse {
  status: string;
  product?: string;
  version?: string;
  session_token?: string;
  market_session?: MarketSessionInfo;
  database?: {
    dialect: string;
    wal_enabled?: boolean;
    fallback_active?: boolean;
    fallback_reason?: string | null;
  };
  ai_engine?: AiEngineStatus;
  counts?: {
    securities: number;
    daily_bars: number;
    financial_facts: number;
    filing_sections?: number;
    datasets: number;
  };
}

export interface SnapshotMetrics {
  security_id: string;
  symbol: string;
  company_name: string;
  asset_type: string;
  exchange_code: string | null;
  sector: string | null;
  industry: string | null;
  latest_date: string | null;
  price_source: string | null;
  latest_close: number | null;
  unadjusted_close?: number | null;
  dollar_volume: number | null;
  return_20d: number | null;
  return_60d: number | null;
  volatility_20d: number | null;
  market_cap: number | null;
  pe_ratio: number | null;
  pb_ratio: number | null;
  roe: number | null;
  revenue_growth_yoy: number | null;
  gross_margin: number | null;
  net_margin: number | null;
  ttm_revenue?: number | null;
  ttm_net_income?: number | null;
  ttm_operating_cash_flow?: number | null;
  ttm_capex?: number | null;
  ttm_free_cash_flow?: number | null;
  ttm_flow_basis?: string | null;
  cash_and_equivalents?: number | null;
  total_debt?: number | null;
  net_debt?: number | null;
  shares_diluted_aligned?: number | null;
}

export interface CompanyOverviewResponse {
  security_id: string;
  canonical_symbol: string;
  company_name: string;
  cik: string | null;
  exchange_code: string | null;
  asset_type: string;
  sector: string | null;
  industry: string | null;
  currency: string;
  status: string;
  in_watchlist: boolean;
  symbol_history: { symbol: string; valid_from: string; valid_to: string | null }[];
  snapshot_metrics: SnapshotMetrics;
  metric_definitions: Record<string, string>;
  notes: {
    note_id: string;
    title: string;
    markdown_body: string;
    tags: string[];
    updated_at: string;
  }[];
  recent_reports: {
    report_id: string;
    title: string;
    as_of_date: string | null;
    status: string;
    created_at: string;
  }[];
}

export interface XbrlFactRow {
  fact_id: string;
  taxonomy: string;
  concept: string;
  canonical_metric: string | null;
  period_kind?: string | null;
  duration_days?: number | null;
  unit: string;
  value: number;
  period_start: string | null;
  period_end: string;
  fiscal_year: number | null;
  fiscal_period: string | null;
  filed_at: string | null;
  available_at: string;
  accession_no: string | null;
  form: string | null;
  source_url: string;
}

export interface CompanyFinancialsResponse {
  security_id: string;
  symbol: string;
  cik: string | null;
  pit_cutoff: string | null;
  total_facts: number;
  ttm_summary?: {
    ttm_revenue: number | null;
    ttm_net_income: number | null;
    ttm_operating_cash_flow: number | null;
    ttm_capex: number | null;
    ttm_free_cash_flow: number | null;
    ttm_basis: string | null;
  };
  statements: Record<string, XbrlFactRow[]>;
}

export interface FilingSectionItem {
  section_id: string;
  accession_no: string;
  form_type: string;
  section_code: string;
  section_title: string;
  chunk_index: number;
  report_date: string | null;
  available_at: string;
  text_content: string;
  source_url: string;
}

export interface PortfolioPosition {
  symbol: string;
  security_id: string | null;
  company_name: string;
  sector: string;
  quantity: number;
  average_cost: number;
  market_price: number;
  price_as_of: string | null;
  price_source: string;
  market_value: number;
  cost_basis: number;
  unrealized_pnl: number;
  unrealized_return: number;
  weight: number;
}

export interface PortfolioLedger {
  portfolio_id: string;
  name: string;
  description: string | null;
  base_currency: string;
  simulation: boolean;
  return_methodology?: string;
  initial_cash: number;
  net_external_cash_flow?: number;
  net_invested_capital?: number;
  units_outstanding?: number;
  unit_nav?: number;
  cash_balance: number;
  positions_market_value: number;
  total_equity: number;
  total_return: number;
  twr_return?: number;
  economic_profit?: number;
  realized_pnl: number;
  unrealized_pnl: number;
  dividend_income: number;
  total_fees: number;
  positions: PortfolioPosition[];
  sector_exposure: { sector: string; market_value: number; weight: number }[];
  nav_history?: { date: string; total_equity: number; unit_nav: number; twr_cumulative: number }[];
  transactions: {
    transaction_id: string;
    trade_date: string;
    transaction_type: string;
    symbol: string | null;
    quantity: number | null;
    price: number | null;
    split_ratio: number | null;
    fees: number;
    cash_amount: number;
    note: string | null;
    simulation: boolean;
  }[];
}

export interface CitationAudit {
  verifier_version: string;
  registered_claim_count: number;
  verified_claims_cited: string[];
  hallucinated_claims_stripped: string[];
  integrity_passed: boolean;
}

export interface ResearchEvidenceItem {
  evidence_id: string;
  claim_id: string;
  claim_category: string;
  claim_text: string;
  source_type: string;
  source_url: string | null;
  source_document_id: string | null;
  dataset_id: string | null;
  query_parameters: Record<string, unknown>;
  content_hash: string | null;
  verification_status: string;
}

export interface ToolCallAuditItem {
  tool_name: string;
  arguments_summary: Record<string, unknown>;
  result_summary: Record<string, unknown>;
  status: string;
  duration_ms: number;
}

export interface ResearchReportDetail {
  report_id: string;
  agent_run_id: string | null;
  title: string;
  report_type: string;
  subject_symbol: string | null;
  as_of_date: string | null;
  status: string;
  structured_payload: {
    title?: string;
    as_of_date?: string;
    question?: string;
    ai_engine?: string;
    llm_warning?: string | null;
    citation_audit?: CitationAudit;
    summary?: string;
    facts?: { claim_id: string; text: string; evidence_id: string; source_url?: string | null }[];
    calculations?: { claim_id: string; text: string; evidence_id: string }[];
    hypotheses?: string[];
    bull_case?: string[];
    bear_case?: string[];
    risks?: string[];
    unknowns?: string[];
  };
  markdown_content: string;
  markdown_uri: string | null;
  obsidian_path: string | null;
  created_at: string;
  reviewed_at: string | null;
  evidence: ResearchEvidenceItem[];
  tool_calls: ToolCallAuditItem[];
}

export interface JobStatusPayload {
  job_id: string;
  job_type: string;
  status: "QUEUED" | "RUNNING" | "SUCCEEDED" | "FAILED" | "CANCEL_REQUESTED" | "CANCELLED";
  progress: number;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  result_uri: string | null;
  result: Record<string, unknown>;
  error?: {
    code: string;
    message: string;
    stderr_excerpt?: string | null;
  } | null;
}
