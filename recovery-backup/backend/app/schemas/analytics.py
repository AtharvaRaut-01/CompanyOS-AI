from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class NumericStats(BaseModel):
    observed: int = 0
    total: float | None = None
    average: float | None = None
    p50: float | None = None
    p95: float | None = None


class Envelope(BaseModel):
    availability: Literal['available', 'disabled', 'unavailable']
    start: datetime
    end: datetime
    mode: Literal['general', 'grounded'] | None = None
    requests: int = 0


class Overview(Envelope):
    successes: int = 0
    failures: int = 0
    client_errors: int = 0
    server_errors: int = 0
    success_rate: float | None = None
    latency_ms: NumericStats = Field(default_factory=NumericStats)


class LatencyPoint(BaseModel):
    date: str
    latency_ms: NumericStats


class StageStats(BaseModel):
    stage: str
    requests: int = 0
    latency_ms: NumericStats


class Latency(Envelope):
    daily: list[LatencyPoint] = Field(default_factory=list)
    stages: list[StageStats] = Field(default_factory=list)


class Tokens(Envelope):
    generation_invocations: int = 0
    input_tokens: NumericStats = Field(default_factory=NumericStats)
    output_tokens: NumericStats = Field(default_factory=NumericStats)
    total_tokens: NumericStats = Field(default_factory=NumericStats)
    cached_tokens: NumericStats = Field(default_factory=NumericStats)
    reasoning_tokens: NumericStats = Field(default_factory=NumericStats)


class RetrievalConfig(BaseModel):
    strategy: str | None = None
    top_k: int | None = None
    embedding_model: str | None = None
    dimensions: int | None = None
    distance_cutoff: float | None = None


class RetrievalGroup(BaseModel):
    configuration: RetrievalConfig
    requests: int
    retrieved_chunks: NumericStats
    supplied_chunks: NumericStats


class Retrieval(Envelope):
    not_attempted_requests: int = 0
    groups: list[RetrievalGroup] = Field(default_factory=list)
