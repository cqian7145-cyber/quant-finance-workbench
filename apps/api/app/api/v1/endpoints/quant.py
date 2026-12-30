from __future__ import annotations

from datetime import date
from typing import Any
from fastapi import APIRouter, Depends
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.v1.endpoints.deps import get_active_settings
from app.api.v1.schemas import (
    BacktestCreateRequest,
    DatasetBuildRequest,
    ExperimentCreateRequest,
    FactorEvaluateRequest,
    ScreenerRunRequest,
)
from app.core.errors import AquilaError
from app.core.security import SCREENER_ALLOWED_FIELDS, SCREENER_ALLOWED_OPERATORS
from app.db.session import get_db, get_session_factory
from app.models.entities import (
    BacktestMetric,
    BacktestRun,
    DailyReturn,
    Dataset,
    Experiment,
    FactorDefinition,
    FactorEvaluation,
    SavedScreener,
    SimulatedFill,
    Strategy,
)
from app.services.backtest_engine import run_backtest
from app.services.data_pipeline import build_research_dataset, query_parquet_summary_duckdb
from app.services.factor_engine import compute_factor_correlation_matrix, evaluate_factor
from app.services.job_manager import JobContext, job_manager, serialize_job
from app.services.model_engine import run_model_experiment
from app.services.screener_service import execute_screener

router = APIRouter()


@router.get("/screeners")
def list_screeners_and_schema(db: Session = Depends(get_db)) -> dict[str, Any]:
    saved = db.scalars(select(SavedScreener).order_by(desc(SavedScreener.created_at))).all()
    return {
        "allowed_fields": SCREENER_ALLOWED_FIELDS,
        "allowed_operators": sorted(SCREENER_ALLOWED_OPERATORS),
        "saved_screeners": [
            {
                "screener_id": s.screener_id,
                "name": s.name,
                "universe_code": s.universe_code,
                "criteria": s.criteria_json,
                "last_match_count": s.last_match_count,
                "last_run_at": s.last_run_at.isoformat() if s.last_run_at else None,
            }
            for s in saved
        ],
    }


@router.post("/screeners")
def run_screener_endpoint(req: ScreenerRunRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    return execute_screener(
        db=db,
        rules=[r.model_dump() for r in req.rules],
        logic=req.logic,
        universe_code=req.universe_code,
        only_with_prices=req.only_with_prices,
        save_name=req.save_name,
    )


@router.get("/datasets")
def list_datasets(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.scalars(select(Dataset).order_by(desc(Dataset.created_at))).all()
    return {
        "count": len(rows),
        "datasets": [
            {
                "dataset_id": d.dataset_id,
                "name": d.name,
                "version": d.version,
                "universe_code": d.universe_code,
                "adjustment_method": d.adjustment_method,
                "is_pit_universe": d.is_pit_universe,
                "date_start": d.date_start.isoformat() if d.date_start else None,
                "date_end": d.date_end.isoformat() if d.date_end else None,
                "row_count": d.row_count,
                "security_count": d.security_count,
                "content_hash": d.content_hash,
                "source_manifest": d.source_manifest,
                "storage_uri": d.storage_uri,
                "created_at": d.created_at.isoformat(),
            }
            for d in rows
        ],
    }


@router.post("/datasets")
def create_dataset_endpoint(req: DatasetBuildRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    cfg = get_active_settings()
    ds = build_research_dataset(
        db=db,
        name=req.name,
        symbols=req.symbols,
        adjustment_method=req.adjustment_method,
        universe_code=req.universe_code,
        settings=cfg,
    )
    return {
        "dataset_id": ds.dataset_id,
        "name": ds.name,
        "version": ds.version,
        "content_hash": ds.content_hash,
        "row_count": ds.row_count,
        "security_count": ds.security_count,
        "date_start": ds.date_start.isoformat() if ds.date_start else None,
        "date_end": ds.date_end.isoformat() if ds.date_end else None,
        "storage_uri": ds.storage_uri,
    }


@router.get("/datasets/{dataset_id}/summary")
def get_dataset_duckdb_summary(dataset_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise AquilaError("DATASET_NOT_FOUND", f"Dataset '{dataset_id}' not found.", status_code=404)
    return {
        "dataset_id": ds.dataset_id,
        "name": ds.name,
        "version": ds.version,
        "duckdb_symbol_summary": query_parquet_summary_duckdb(ds.storage_uri),
    }


@router.get("/factors")
def list_factors(db: Session = Depends(get_db)) -> dict[str, Any]:
    factors = db.scalars(select(FactorDefinition).order_by(FactorDefinition.category.asc())).all()
    evals = db.scalars(select(FactorEvaluation).order_by(desc(FactorEvaluation.created_at)).limit(25)).all()
    factor_map = {f.factor_id: f for f in factors}
    return {
        "factors": [
            {
                "factor_id": f.factor_id,
                "factor_name": f.factor_name,
                "display_name": f.display_name,
                "category": f.category,
                "description": f.description,
                "formula": f.formula,
                "input_fields": f.input_fields,
                "lookback_spec": f.lookback_spec,
                "pit_required": f.pit_required,
                "code_version": f.code_version,
            }
            for f in factors
        ],
        "recent_evaluations": [
            {
                "evaluation_id": e.evaluation_id,
                "factor_id": e.factor_id,
                "factor_name": factor_map[e.factor_id].factor_name if e.factor_id in factor_map else e.factor_id,
                "display_name": factor_map[e.factor_id].display_name if e.factor_id in factor_map else e.factor_id,
                "dataset_id": e.dataset_id,
                "horizon_days": e.horizon_days,
                "start_date": e.start_date.isoformat(),
                "end_date": e.end_date.isoformat(),
                "sample_count": e.sample_count,
                "date_count": e.date_count,
                "missing_rate": e.missing_rate,
                "ic_mean": e.ic_mean,
                "ic_ir": e.ic_ir,
                "ic_tstat": e.ic_tstat,
                "ic_positive_ratio": e.ic_positive_ratio,
                "rank_ic_mean": e.rank_ic_mean,
                "rank_ic_ir": e.rank_ic_ir,
                "rank_ic_tstat": e.rank_ic_tstat,
                "rank_ic_positive_ratio": e.rank_ic_positive_ratio,
                "turnover_mean": e.turnover_mean,
                "long_short_spread_annualized": e.long_short_spread_annualized,
                "distribution_stats": e.distribution_stats,
                "quantile_returns": e.quantile_returns,
                "ic_series": e.ic_series,
                "split_stability": e.split_stability,
                "leakage_audit": e.leakage_audit,
                "created_at": e.created_at.isoformat(),
            }
            for e in evals
        ],
    }


@router.post("/factors/{factor_id}/evaluate")
def evaluate_factor_endpoint(
    factor_id: str,
    req: FactorEvaluateRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cfg = get_active_settings()
    e = evaluate_factor(
        db=db,
        factor_id_or_name=factor_id,
        dataset_id=req.dataset_id,
        horizon_days=req.horizon_days,
        quantiles=req.quantiles,
        start_date=req.start_date,
        end_date=req.end_date,
        settings=cfg,
    )
    f = db.get(FactorDefinition, e.factor_id)
    return {
        "evaluation_id": e.evaluation_id,
        "factor_id": e.factor_id,
        "factor_name": f.factor_name if f else factor_id,
        "display_name": f.display_name if f else factor_id,
        "dataset_id": e.dataset_id,
        "horizon_days": e.horizon_days,
        "start_date": e.start_date.isoformat(),
        "end_date": e.end_date.isoformat(),
        "sample_count": e.sample_count,
        "date_count": e.date_count,
        "missing_rate": e.missing_rate,
        "ic_mean": e.ic_mean,
        "ic_std": e.ic_std,
        "ic_ir": e.ic_ir,
        "ic_tstat": e.ic_tstat,
        "ic_positive_ratio": e.ic_positive_ratio,
        "rank_ic_mean": e.rank_ic_mean,
        "rank_ic_std": e.rank_ic_std,
        "rank_ic_ir": e.rank_ic_ir,
        "rank_ic_tstat": e.rank_ic_tstat,
        "rank_ic_positive_ratio": e.rank_ic_positive_ratio,
        "turnover_mean": e.turnover_mean,
        "long_short_spread_annualized": e.long_short_spread_annualized,
        "distribution_stats": e.distribution_stats,
        "quantile_returns": e.quantile_returns,
        "ic_series": e.ic_series,
        "split_stability": e.split_stability,
        "leakage_audit": e.leakage_audit,
    }


@router.get("/factors/correlation")
def get_factor_correlations(dataset_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    cfg = get_active_settings()
    return compute_factor_correlation_matrix(db=db, dataset_id=dataset_id, settings=cfg)


def _serialize_experiment(e: Experiment) -> dict[str, Any]:
    return {
        "experiment_id": e.experiment_id,
        "dataset_id": e.dataset_id,
        "name": e.name,
        "engine": e.engine,
        "model_type": e.model_type,
        "features": e.features,
        "parameters": e.parameters,
        "label_spec": e.label_spec,
        "train_range": [e.train_start.isoformat(), e.train_end.isoformat()],
        "valid_range": [e.valid_start.isoformat(), e.valid_end.isoformat()],
        "test_range": [e.test_start.isoformat(), e.test_end.isoformat()],
        "purge_days": e.purge_days,
        "embargo_days": e.embargo_days,
        "random_seed": e.random_seed,
        "code_commit": e.code_commit,
        "environment_lock_hash": e.environment_lock_hash,
        "metrics": e.metrics,
        "feature_importance": e.feature_importance,
        "predictions_uri": e.predictions_uri,
        "artifact_uri": e.artifact_uri,
        "error_log": e.error_log,
        "status": e.status,
        "created_at": e.created_at.isoformat(),
    }


@router.get("/experiments")
def list_experiments(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.scalars(select(Experiment).order_by(desc(Experiment.created_at))).all()
    return {
        "count": len(rows),
        "experiments": [_serialize_experiment(e) for e in rows],
    }


@router.get("/experiments/{experiment_id}")
def get_experiment(experiment_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    e = db.get(Experiment, experiment_id)
    if e is None:
        raise AquilaError("EXPERIMENT_NOT_FOUND", f"Experiment '{experiment_id}' not found.", status_code=404)
    return _serialize_experiment(e)


@router.post("/experiments")
def create_experiment_endpoint(req: ExperimentCreateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    payload = req.model_dump(mode="json")
    cfg = get_active_settings()

    def _runner(ctx: JobContext, p: dict[str, Any]) -> dict[str, Any]:
        ctx.update_progress(20, stage="Running cross-sectional alpha preprocessing & purged model training")
        with get_session_factory()() as worker_db:
            exp = run_model_experiment(
                db=worker_db,
                dataset_id=p["dataset_id"],
                name=p["name"],
                model_type=p["model_type"],
                features=p["features"],
                train_start=date.fromisoformat(p["train_start"]),
                train_end=date.fromisoformat(p["train_end"]),
                valid_start=date.fromisoformat(p["valid_start"]),
                valid_end=date.fromisoformat(p["valid_end"]),
                test_start=date.fromisoformat(p["test_start"]),
                test_end=date.fromisoformat(p["test_end"]),
                horizon_days=int(p["horizon_days"]),
                purge_days=int(p["purge_days"]),
                embargo_days=int(p["embargo_days"]),
                parameters=p.get("parameters"),
                engine=p["engine"],
                random_seed=int(p["random_seed"]),
                settings=cfg,
                job_ctx=ctx,
            )
            ctx.update_progress(95, stage="Persisting OOS predictions & experiment metrics")
            return {"experiment_id": exp.experiment_id, "artifact_uri": exp.artifact_uri}

    job = job_manager.submit(
        db=db,
        job_type="MODEL_EXPERIMENT",
        payload=payload,
        runner=_runner,
        idempotency_key=req.idempotency_key,
        run_inline=not req.run_async,
    )
    if job.status == "FAILED":
        raise AquilaError(job.error_code or "EXPERIMENT_FAILED", job.error_message or "Experiment failed.", status_code=400)
    exp_id = (job.result_json or {}).get("experiment_id")
    exp_obj = db.get(Experiment, exp_id) if exp_id else None
    return {
        "job": serialize_job(job),
        "experiment": _serialize_experiment(exp_obj) if exp_obj else None,
    }


@router.get("/strategies")
def list_strategies(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.scalars(select(Strategy)).all()
    return {
        "strategies": [
            {
                "strategy_id": s.strategy_id,
                "name": s.name,
                "description": s.description,
                "config": s.config,
                "code_version": s.code_version,
            }
            for s in rows
        ]
    }


@router.get("/backtests")
def list_backtests(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.scalars(select(BacktestRun).order_by(desc(BacktestRun.created_at))).all()
    return {
        "count": len(rows),
        "backtests": [
            {
                "backtest_id": b.backtest_id,
                "name": b.name,
                "dataset_id": b.dataset_id,
                "experiment_id": b.experiment_id,
                "factor_id": b.factor_id,
                "benchmark_symbol": b.benchmark_symbol,
                "start_date": b.start_date.isoformat(),
                "end_date": b.end_date.isoformat(),
                "rebalance_frequency": b.rebalance_frequency,
                "execution_rule": b.execution_rule,
                "corporate_action_policy": b.corporate_action_policy,
                "commission_bps": float(b.commission_bps),
                "slippage_bps": float(b.slippage_bps),
                "top_k": b.top_k,
                "status": b.status,
                "metrics": (b.summary_json or {}).get("metrics", {}),
                "survivorship_bias_note": b.survivorship_bias_note,
                "created_at": b.created_at.isoformat(),
            }
            for b in rows
        ],
    }


@router.get("/backtests/{backtest_id}")
def get_backtest_detail(backtest_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    b = db.get(BacktestRun, backtest_id)
    if b is None:
        raise AquilaError("BACKTEST_NOT_FOUND", f"Backtest '{backtest_id}' not found.", status_code=404)
    daily = db.scalars(
        select(DailyReturn)
        .where(DailyReturn.backtest_id == b.backtest_id)
        .order_by(DailyReturn.trade_date.asc())
    ).all()
    fills = db.scalars(
        select(SimulatedFill)
        .where(SimulatedFill.backtest_id == b.backtest_id)
        .order_by(desc(SimulatedFill.trade_date))
        .limit(200)
    ).all()
    metrics_rows = db.scalars(
        select(BacktestMetric).where(BacktestMetric.backtest_id == b.backtest_id)
    ).all()
    return {
        "backtest_id": b.backtest_id,
        "name": b.name,
        "dataset_id": b.dataset_id,
        "experiment_id": b.experiment_id,
        "factor_id": b.factor_id,
        "strategy_id": b.strategy_id,
        "benchmark_symbol": b.benchmark_symbol,
        "start_date": b.start_date.isoformat(),
        "end_date": b.end_date.isoformat(),
        "initial_cash": float(b.initial_cash),
        "top_k": b.top_k,
        "commission_bps": float(b.commission_bps),
        "slippage_bps": float(b.slippage_bps),
        "rebalance_frequency": b.rebalance_frequency,
        "execution_rule": b.execution_rule,
        "corporate_action_policy": b.corporate_action_policy,
        "survivorship_bias_note": b.survivorship_bias_note,
        "code_commit": b.code_commit,
        "engine_version": b.engine_version,
        "status": b.status,
        "artifact_uri": b.artifact_uri,
        "metrics": {m.metric_name: m.metric_value for m in metrics_rows} or (b.summary_json or {}).get("metrics", {}),
        "monthly_returns": (b.summary_json or {}).get("monthly_returns", []),
        "annual_returns": (b.summary_json or {}).get("annual_returns", []),
        "daily_series": [
            {
                "date": d.trade_date.isoformat(),
                "net_return": d.net_return,
                "gross_return": d.gross_return,
                "benchmark_return": d.benchmark_return,
                "equity_value": d.equity_value,
                "benchmark_value": d.benchmark_value,
                "drawdown": d.drawdown,
                "turnover": d.turnover,
            }
            for d in daily
        ],
        "simulated_fills": [
            {
                "fill_id": f.fill_id,
                "signal_date": f.signal_date.isoformat() if f.signal_date else None,
                "trade_date": f.trade_date.isoformat(),
                "symbol": f.symbol,
                "side": f.side,
                "quantity": round(float(f.quantity), 4),
                "fill_price": round(float(f.fill_price), 4),
                "commission": round(float(f.commission), 4),
                "slippage": round(float(f.slippage), 4),
                "execution_rule": f.execution_rule,
                "simulation": True,
            }
            for f in fills
        ],
    }


@router.post("/backtests")
def create_backtest_endpoint(req: BacktestCreateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    payload = req.model_dump(mode="json")
    cfg = get_active_settings()

    def _runner(ctx: JobContext, p: dict[str, Any]) -> dict[str, Any]:
        ctx.update_progress(25, stage="Simulating cost-aware Total-Return next_open execution")
        with get_session_factory()() as worker_db:
            bt = run_backtest(
                db=worker_db,
                dataset_id=p["dataset_id"],
                strategy_id=p.get("strategy_id"),
                experiment_id=p.get("experiment_id"),
                factor_id=p.get("factor_id"),
                name=p["name"],
                benchmark_symbol=p["benchmark_symbol"],
                start_date=date.fromisoformat(p["start_date"]) if p.get("start_date") else None,
                end_date=date.fromisoformat(p["end_date"]) if p.get("end_date") else None,
                initial_cash=float(p["initial_cash"]),
                top_k=int(p["top_k"]),
                commission_bps=float(p["commission_bps"]),
                slippage_bps=float(p["slippage_bps"]),
                rebalance_frequency=p["rebalance_frequency"],
                execution_rule=p["execution_rule"],
                settings=cfg,
            )
            return {"backtest_id": bt.backtest_id, "artifact_uri": bt.artifact_uri}

    job = job_manager.submit(
        db=db,
        job_type="BACKTEST",
        payload=payload,
        runner=_runner,
        idempotency_key=req.idempotency_key,
        run_inline=not req.run_async,
    )
    if job.status == "FAILED":
        raise AquilaError(job.error_code or "BACKTEST_FAILED", job.error_message or "Backtest failed.", status_code=400)
    bt_id = (job.result_json or {}).get("backtest_id")
    return {
        "job": serialize_job(job),
        "backtest": get_backtest_detail(bt_id, db) if bt_id else None,
    }
