"""Pydantic response schemas for the dashboard API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class RunSummaryResponse(BaseModel):
    run_id: str
    agent: str
    agent_version: str
    benchmark: str
    total_tasks: int
    completed: int
    failed: int
    accuracy: float | None
    accuracy_total: float | None = 0.0
    mean_score: float | None
    mean_wall_time_sec: float | None
    total_tokens: dict[str, int]
    per_category: dict[str, float | None]
    error_distribution: dict[str, int] = {}
    model: str = ""
    num_samples: int = 1
    samples_independent: bool = True
    pass_at_k: float | None = 0.0
    avg_at_k: float | None = 0.0
    per_category_pass_at_k: dict[str, float] = {}
    per_category_avg_at_k: dict[str, float] = {}
    evaluation_metrics: dict[str, dict[str, Any]] = {}
    # Existing total_tasks/completed/failed remain task counts. New explicit
    # fields expose sample completeness without changing those units.
    expected_sample_count: int = 0
    valid_scored: int = 0
    missing_samples: int = 0
    missing_tasks: int = 0
    strict_report_issues: list[str] = []
    score_contract: dict[str, Any] = {}
    benchmark_metrics: dict[str, dict[str, Any]] = {}
    timestamp: str = ""


class TaskResult(BaseModel):
    task_id: str
    sample_index: int = 0
    problem: str = ""
    ground_truth: Any = None
    predicted: Any = None
    correct: bool | None = None
    score: float | None = None
    rationale: str = ""
    wall_time_sec: float = 0.0
    token_usage: dict[str, int] = {}
    trajectory: list[dict[str, Any]] = []
    raw_output: str = ""
    timestamp: str = ""
    error: dict[str, Any] | None = None
    task_metadata: dict[str, Any] = {}
    finish_reason: str = ""
    evaluation_metrics: dict[str, dict[str, Any]] = {}
    evaluation_metric_errors: dict[str, str] = {}


class RunDetailResponse(BaseModel):
    summary: RunSummaryResponse
    config: dict[str, Any] | None = None
    results: list[TaskResult]


class CompareRunEntry(BaseModel):
    run_id: str
    summary: RunSummaryResponse
    results_by_task: dict[str, TaskResult]


class CreateAnalysisRequest(BaseModel):
    """Saved inputs and export options; annotations require explicit consent."""

    model_config = ConfigDict(extra="forbid")
    run_ids: list[str] = Field(min_length=1, max_length=50)
    formats: list[Literal["png", "svg", "pdf"]] = Field(
        default_factory=lambda: ["png", "svg"], min_length=1
    )
    judge: bool = False
    model: str | None = None
    base_url: str | None = None

    @model_validator(mode="after")
    def validate_options(self):
        if len(set(self.run_ids)) != len(self.run_ids):
            raise ValueError("Select each run only once")
        if any(
            not run or run in {".", ".."} or "/" in run or "\\" in run
            for run in self.run_ids
        ):
            raise ValueError("Run IDs must be saved-run names, not paths")
        if len(set(self.formats)) != len(self.formats):
            raise ValueError("Select each format only once")
        if not self.judge and (self.model is not None or self.base_url is not None):
            raise ValueError("Model settings require judge=true")
        return self


class AnalysisJobStatus(BaseModel):
    job_id: str
    request: CreateAnalysisRequest
    status: Literal["pending", "running", "completed", "failed", "interrupted"]
    phase: str
    created_at: str
    error: str | None = None


class AnalysisOutputFile(BaseModel):
    name: str
    size_bytes: int


# --- Job management models ---


class CreateJobRequest(BaseModel):
    """Request body for creating a new evaluation job."""

    run_id: str = ""
    agent_name: str  # "direct_llm" or "openclaw"
    agent_version: str = ""
    agent_config: dict[str, Any] = {}
    benchmark_name: str  # "aime", "math", "frontier_math", etc.
    benchmark_config: dict[str, Any] = {}
    scorer_name: str = ""  # defaults to benchmark's default scorer
    scorer_config: dict[str, Any] = {}
    sandbox_name: str | None = None
    sandbox_config: dict[str, Any] = {}
    max_concurrent: int = 1
    task_retries: int = Field(default=1, ge=0, strict=True)
    redo_all: bool = False
    num_samples: int = 1
    metadata: dict[str, Any] = {}
    metrics: list[dict[str, Any]] = []


class JobStatus(BaseModel):
    """Status of a running or completed evaluation job."""

    job_id: str
    run_id: str
    status: str  # "pending", "running", "completed", "failed"
    # Describes this service's Python worker, not remote/native descendants.
    worker_state: Literal["not_started", "running", "draining", "drained", "unknown"] = "unknown"
    # Local deployment execution only; finished does not mean remote cleanup.
    deployment_id: str | None = None
    deployment_state: Literal["not_requested", "not_started", "dispatching", "finished", "unknown"] = "not_requested"
    deployment_result: dict[str, Any] | None = None
    agent: str = ""
    benchmark: str = ""
    model: str = ""
    progress: int = 0  # completed tasks
    total_tasks: int = 0
    accuracy: float | None = None
    error: str | None = None
    created_at: str = ""
    # Original request config (persisted for resume/continue)
    original_request: dict[str, Any] | None = None


class DeployAndRunRequest(BaseModel):
    """Request that deploys a sandbox first, then starts an evaluation."""

    # Deploy config
    model_api_base: str = ""
    model_api_key: str = ""
    model_name: str = ""
    auto_clear_seconds: int = 28800
    num_sandboxes: int = 1  # number of sandboxes to deploy in parallel

    # Eval config (same as CreateJobRequest but without api_base)
    run_id: str = ""
    agent_version: str = ""
    agent_config: dict[str, Any] = {}
    benchmark_name: str = "aime"
    benchmark_config: dict[str, Any] = {}
    scorer_name: str = ""
    scorer_config: dict[str, Any] = {}
    max_concurrent: int = 1
    redo_all: bool = False
    num_samples: int = 1
    metadata: dict[str, Any] = {}
    metrics: list[dict[str, Any]] = []
