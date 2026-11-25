from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.llm_call_log import LLMCallLog
from app.models.student import Student
from app.schemas.model_analytics import ModelAnalyticsSummary, ProviderStats, RecentFailure

router = APIRouter(prefix="/model-analytics", tags=["model-analytics"])

RECENT_LOG_LIMIT = 2000
RECENT_FAILURES_LIMIT = 10


@router.get("/summary", response_model=ModelAnalyticsSummary)
def get_summary(
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> ModelAnalyticsSummary:
    logs = (
        db.query(LLMCallLog)
        .order_by(LLMCallLog.created_at.desc())
        .limit(RECENT_LOG_LIMIT)
        .all()
    )

    total_calls = len(logs)
    successful_calls = sum(1 for log in logs if log.success)
    overall_success_rate = round((successful_calls / total_calls) * 100, 1) if total_calls else 0.0

    by_provider_logs: dict[str, list[LLMCallLog]] = {}
    for log in logs:
        by_provider_logs.setdefault(log.provider, []).append(log)

    by_provider = []
    for provider, provider_logs in sorted(by_provider_logs.items()):
        total = len(provider_logs)
        successes = sum(1 for log in provider_logs if log.success)
        latencies = [log.latency_ms for log in provider_logs if log.latency_ms is not None]
        by_provider.append(
            ProviderStats(
                provider=provider,
                total_calls=total,
                successful_calls=successes,
                failed_calls=total - successes,
                success_rate=round((successes / total) * 100, 1) if total else 0.0,
                avg_latency_ms=round(sum(latencies) / len(latencies), 0) if latencies else None,
            )
        )

    recent_failures = [
        RecentFailure(
            provider=log.provider,
            method=log.method,
            error_message=log.error_message,
            created_at=log.created_at,
        )
        for log in logs
        if not log.success
    ][:RECENT_FAILURES_LIMIT]

    return ModelAnalyticsSummary(
        total_calls=total_calls,
        overall_success_rate=overall_success_rate,
        by_provider=by_provider,
        recent_failures=recent_failures,
    )
