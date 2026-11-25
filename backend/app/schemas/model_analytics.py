from datetime import datetime

from pydantic import BaseModel


class ProviderStats(BaseModel):
    provider: str
    total_calls: int
    successful_calls: int
    failed_calls: int
    success_rate: float
    avg_latency_ms: float | None


class RecentFailure(BaseModel):
    provider: str
    method: str
    error_message: str | None
    created_at: datetime


class ModelAnalyticsSummary(BaseModel):
    total_calls: int
    overall_success_rate: float
    by_provider: list[ProviderStats]
    recent_failures: list[RecentFailure]
