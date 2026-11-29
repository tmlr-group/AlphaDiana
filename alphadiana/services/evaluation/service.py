"""Evaluation dashboard operations independent of HTTP presentation.

The service owns configuration restoration, credential references and job operations.
Each instance has its own result and job managers; transport owns no evaluation policy.
"""

from __future__ import annotations

import copy
import os
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from alphadiana.services.evaluation.data_loader import DataLoader
from alphadiana.services.evaluation.job_manager import JobManager
from alphadiana.services.evaluation.models import CreateJobRequest, DeployAndRunRequest
from alphadiana.services.evaluation.sandbox_manager import SandboxManager


class DashboardError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


_API_HOST_CREDENTIALS = {
    "openrouter.ai": "OPENROUTER_API_KEY",
    "api.openai.com": "OPENAI_API_KEY",
    "api.siliconflow.cn": "SILICONFLOW_API_KEY",
    "ark.cn-beijing.volces.com": "ARK_API_KEY",
    "api.deepseek.com": "DEEPSEEK_API_KEY",
    "api.anthropic.com": "ANTHROPIC_API_KEY",
    "api.moonshot.cn": "MOONSHOT_API_KEY",
    "dashscope.aliyuncs.com": "DASHSCOPE_API_KEY",
    "api.together.xyz": "TOGETHER_API_KEY",
}


class DashboardService:
    def __init__(
        self,
        results_dir: str | Path,
        configs_dir: str | Path,
        *,
        dotenv_path: Path | None = None,
    ):
        self.results_dir = Path(results_dir).expanduser().resolve()
        self.loader = DataLoader(str(results_dir), str(configs_dir))
        self.job_manager = JobManager(str(results_dir), str(configs_dir))
        self.sandbox_manager = SandboxManager()
        self.dotenv_path = (
            dotenv_path
            if dotenv_path is not None
            else Path(__file__).resolve().parents[3] / ".env"
        )

    def close(self, timeout: float | None = None) -> None:
        """Drain owned evaluation workers before releasing directory ownership."""
        self.job_manager.close(timeout=timeout)

    def _get_loader(self) -> DataLoader:
        if self.loader is None:
            raise RuntimeError("DataLoader not initialized")
        return self.loader

    def _get_job_manager(self) -> JobManager:
        if self.job_manager is None:
            raise RuntimeError("JobManager not initialized")
        return self.job_manager

    def _get_sandbox_manager(self) -> SandboxManager:
        if self.sandbox_manager is None:
            raise RuntimeError("SandboxManager not initialized")
        return self.sandbox_manager

    def list_runs(self):
        """List all evaluation runs with summary statistics."""
        return self._get_loader().list_runs()

    def get_run(self, run_id: str):
        """Get full detail for a single evaluation run."""
        detail = self._get_loader().get_run(run_id)
        if detail is None:
            raise DashboardError(status_code=404, detail=f"Run '{run_id}' not found")
        return detail

    def get_workflow(self, run_id: str):
        result = self._get_loader().get_workflow(run_id)
        if result is None:
            raise DashboardError(404, f"Run '{run_id}' not found")
        return result

    def get_information_flow(self, run_id: str, task_id: str, sample_index: int = 0,
                             attempt_id: str | None = None, execution_index: int | None = None):
        result = self._get_loader().get_information_flow(
            run_id, task_id, sample_index, attempt_id, execution_index
        )
        if result is None:
            raise DashboardError(404, "Workflow attempt not found")
        return result

    def get_run_config(self, run_id: str):
        """Get the saved YAML config for a run (used by NewJobPage to auto-fill form on resume)."""
        dl = self._get_loader()
        config = dl.load_config(run_id)
        if config is None:
            raise DashboardError(
                status_code=404, detail=f"No config found for run '{run_id}'"
            )
        return config

    def get_task(self, run_id: str, task_id: str):
        """Get a single task result with full trajectory."""
        result = self._get_loader().get_task(run_id, task_id)
        if result is None:
            raise DashboardError(
                status_code=404, detail=f"Task '{task_id}' not found in run '{run_id}'"
            )
        return result

    def compare_runs(self, runs: str):
        """Compare multiple evaluation runs side by side."""
        run_ids = [r.strip() for r in runs.split(",") if r.strip()]
        if len(run_ids) < 2:
            raise DashboardError(
                status_code=400, detail="At least 2 run IDs required for comparison"
            )
        return self._get_loader().compare_runs(run_ids)

    def _load_dotenv(self) -> dict[str, str]:
        """Read .env file from project root and return key-value pairs."""
        env_path = self.dotenv_path
        result: dict[str, str] = {}
        if not env_path.exists():
            return result
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            if (value.startswith('"') and value.endswith('"')) or (
                value.startswith("'") and value.endswith("'")
            ):
                value = value[1:-1]
            if key:
                result[key] = value
        return result

    def resolve_env_ref(self, value: str) -> str:
        """If value starts with '$', resolve it from .env or os.environ."""
        if not value.startswith("$"):
            return value
        var_name = value[1:]
        dotenv = self._load_dotenv()
        resolved = dotenv.get(var_name) or os.environ.get(var_name) or ""
        return resolved

    def _resolve_key_from_api_base(self, api_base: str) -> str:
        """Restore an implicit provider key only for its known HTTPS endpoint."""
        if not isinstance(api_base, str):
            return ""
        try:
            endpoint = urlsplit(api_base)
            if (
                endpoint.scheme != "https"
                or endpoint.username is not None
                or endpoint.port not in (None, 443)
            ):
                return ""
            env_var = _API_HOST_CREDENTIALS.get(endpoint.hostname)
        except ValueError:
            return ""
        if env_var is None:
            return ""
        return self._load_dotenv().get(env_var) or os.environ.get(env_var) or ""

    def _stash_env_refs(self, req: CreateJobRequest) -> None:
        """Save $VAR_NAME references in metadata before they get resolved.

        This allows the resume endpoint to re-resolve env vars from .env/os.environ
        instead of storing the actual secret values.
        """
        env_refs: dict[str, str] = {}
        for key in ("api_key", "gateway_token"):
            val = req.agent_config.get(key)
            if isinstance(val, str) and val.startswith("$"):
                env_refs[key] = val
        if env_refs:
            req.metadata["_env_refs"] = env_refs

    def _validate_openclaw_submission_mode(self, req: CreateJobRequest) -> None:
        """No-op: kept for API compatibility. OpenClaw now always uses deploy-and-run."""
        pass

    def backup_job_snapshot(self, run_ids):
        return self._get_job_manager().backup_job_snapshot(run_ids)

    def backup_job_files(self, run_ids):
        return self._get_job_manager().backup_job_files(run_ids)

    def list_env_keys(self):
        """List environment variable names from .env that look like API keys/tokens.

        Only reads from the project .env file (not all of os.environ) to avoid
        leaking unrelated system variable names. Returns only names, never values.
        """
        dotenv = self._load_dotenv()
        key_names: list[str] = []
        for name in dotenv:
            upper = name.upper()
            if any(kw in upper for kw in ("KEY", "TOKEN", "SECRET")):
                key_names.append(name)
        key_names.sort()
        return {"keys": key_names}

    def list_jobs(self):
        """List all evaluation jobs (running and completed).

        Excludes original_request from the response to keep the payload small.
        Use GET /jobs/{job_id} to get the full job details including original_request.
        """
        mgr = self._get_job_manager()
        for job in mgr.list_jobs():
            if job.status in ("running", "pending"):
                mgr.refresh_progress(job.job_id)
        jobs = mgr.list_jobs()
        return [job.model_dump(exclude={"original_request"}) for job in jobs]

    def _bind_studio_workspace(self, req):
        # Frozen model inputs are path independent. A restored operational
        # case-store location always comes from this service's owned root.
        if req.agent_name == "studio_llm" and req.benchmark_name == "review_cases":
            req.benchmark_config = {**req.benchmark_config, "results_dir": str(self.results_dir)}

    def _restore_managed_gateway_auth(
        self, req: CreateJobRequest, *, restore_masked: bool = False,
    ) -> None:
        if req.agent_name != "openclaw":
            return
        configured = req.agent_config.get("gateway_token")
        masked = restore_masked and isinstance(configured, str) and (
            configured == "***" or "..." in configured
        )
        if configured and not masked:
            return
        endpoints = req.agent_config.get("gateway_pool") or []
        if not endpoints and req.agent_config.get("api_base"):
            endpoints = [req.agent_config["api_base"]]
        try:
            token = self._get_sandbox_manager()._gateway_token_for_endpoints(endpoints)
        except ValueError as exc:
            raise DashboardError(400, str(exc)) from exc
        if token:
            req.agent_config["gateway_token"] = token
        elif masked:
            raise DashboardError(
                400,
                "Cannot resume: the masked gateway token could not be restored. "
                "Resubmit with an explicit gateway credential reference.",
            )

    def create_job(self, req: CreateJobRequest):
        """Create and start a new evaluation job."""
        self._validate_openclaw_submission_mode(req)
        self._bind_studio_workspace(req)
        # Stash original $VAR_NAME references before resolution (for resume)
        self._stash_env_refs(req)
        # Resolve $ENV_VAR references in agent config
        for key in ("api_key", "gateway_token"):
            if key in req.agent_config and isinstance(req.agent_config[key], str):
                req.agent_config[key] = self.resolve_env_ref(req.agent_config[key])
        self._restore_managed_gateway_auth(req)
        return self._get_job_manager().create_job(req)

    def get_job(self, job_id: str):
        """Get status of a specific job."""
        mgr = self._get_job_manager()
        mgr.refresh_progress(job_id)
        job = mgr.get_job(job_id)
        if job is None:
            raise DashboardError(status_code=404, detail=f"Job '{job_id}' not found")
        return job

    def cancel_job(self, job_id: str):
        """Cancel a running job."""
        if not self._get_job_manager().cancel_job(job_id):
            raise DashboardError(status_code=400, detail="Job cannot be cancelled")
        return {"status": "cancelled"}

    def resume_job(self, job_id: str):
        """Resume an interrupted or failed job using its saved config.

        Creates a new job with the same config and run_id, which will
        automatically pick up where the previous run left off (checkpoint resume).
        Tries original_request first, then falls back to the saved YAML config.
        """
        mgr = self._get_job_manager()
        dl = self._get_loader()
        old_job = mgr.get_job(job_id)
        if old_job is None:
            raise DashboardError(status_code=404, detail=f"Job '{job_id}' not found")
        mgr._require_known_deployment(old_job)
        if old_job.status not in ("interrupted", "failed", "completed"):
            raise DashboardError(
                status_code=400, detail=f"Job is {old_job.status}, cannot resume"
            )

        req_data: dict | None = None

        if old_job.original_request:
            req_data = copy.deepcopy(old_job.original_request)
            # Restore $VAR_NAME references from stashed env_refs
            env_refs = req_data.get("metadata", {}).get("_env_refs", {})
            agent_cfg = req_data.get("agent_config", {})
            for key, var_ref in env_refs.items():
                agent_cfg[key] = var_ref
        else:
            # Fall back to saved YAML config
            req_data = self._reconstruct_request_from_yaml(dl, old_job.run_id)

        if not req_data:
            raise DashboardError(
                status_code=400,
                detail="No saved config for this job. Please re-submit manually.",
            )

        # Force the same run_id and disable redo_all for resume
        req_data["run_id"] = old_job.run_id
        req_data["redo_all"] = False

        # If api_key is masked (contains '...'), try to auto-resolve from .env
        agent_cfg = req_data.get("agent_config", {})
        api_key = agent_cfg.get("api_key", "")
        if isinstance(api_key, str) and "..." in api_key:
            resolved = self._resolve_key_from_api_base(agent_cfg.get("api_base", ""))
            if resolved:
                agent_cfg["api_key"] = resolved
            else:
                raise DashboardError(
                    status_code=400,
                    detail=(
                        "Cannot resume: the masked API key could not be restored for this endpoint. "
                        "Resubmit with an explicit credential reference or configure the key "
                        "for a supported HTTPS provider."
                    ),
                )

        req = CreateJobRequest(**req_data)
        self._bind_studio_workspace(req)

        # Stash env refs again for the new job, then resolve
        self._stash_env_refs(req)
        for key in ("api_key", "gateway_token"):
            if key in req.agent_config and isinstance(req.agent_config[key], str):
                req.agent_config[key] = self.resolve_env_ref(req.agent_config[key])

        # Capture old logs before the atomic replacement so they can be carried over.
        old_logs = mgr.get_raw_log_content(job_id)

        # For OpenClaw deploy-and-run jobs, always re-deploy sandboxes.
        # The original sandbox may no longer be alive after an interruption,
        # and if interrupted during deploy (pending state), agent_config won't
        # have api_base / gateway_pool at all — running create_job directly would fail.
        meta = req.metadata if isinstance(req.metadata, dict) else {}
        if req.agent_name == "openclaw" and meta.get("deploy_and_run"):
            model_api_base = str(meta.get("model_api_base", ""))
            model_name = str(meta.get("base_model", ""))
            # 1 sandbox per task (CONCURRENCY_PER_SANDBOX = 1)
            num_sandboxes = max(1, req.max_concurrent)

            # Automatic recovery is limited to known HTTPS provider endpoints.
            model_api_key = self._resolve_key_from_api_base(model_api_base)
            if not model_api_key:
                raise DashboardError(
                    status_code=400,
                    detail=(
                        "Cannot resume: the sandbox model API key could not be restored. "
                        "Resubmit with an explicit model credential or configure the key "
                        "for a supported HTTPS provider."
                    ),
                )

            # Strip stale gateway info — new sandboxes will be deployed
            req.agent_config.pop("api_base", None)
            req.agent_config.pop("gateway_pool", None)
            # Remove old deploy_id; it will be replaced by the new deploy
            req.metadata.pop("deploy_id", None)

            sandbox_mgr = self._get_sandbox_manager()
            deploy_id = uuid.uuid4().hex[:12]
            req.metadata["deploy_id"] = deploy_id

            new_job = mgr.create_job_after_deploy(
                req=req,
                sandbox_manager=sandbox_mgr,
                deploy_id=deploy_id,
                replace_job_id=job_id,
                deployment_options={
                    "model_api_base": model_api_base,
                    "model_api_key": model_api_key,
                    "model_name": model_name,
                    "num_sandboxes": num_sandboxes,
                },
            )
        else:
            self._restore_managed_gateway_auth(req, restore_masked=True)
            new_job = mgr.create_job(req, replace_job_id=job_id)

        # Carry over old logs with a separator so history is preserved
        if old_logs:
            from datetime import datetime as _dt

            now_str = _dt.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
            separator = (
                "\n" + "─" * 64 + f"\n  Resumed at {now_str}\n" + "─" * 64 + "\n\n"
            )
            mgr.set_log_prefix(new_job.job_id, old_logs + separator)

        return new_job

    def delete_job(self, job_id: str):
        """Delete a job entry (not the run data). Only non-running jobs can be deleted."""
        mgr = self._get_job_manager()
        job = mgr.get_job(job_id)
        if job is None:
            raise DashboardError(status_code=404, detail=f"Job '{job_id}' not found")
        if job.status in ("running", "pending"):
            raise DashboardError(
                status_code=400,
                detail=f"Cannot delete a {job.status} job. Cancel it first.",
            )
        mgr.remove_job(job_id)
        return {"status": "deleted", "job_id": job_id}

    def delete_run(self, run_id: str, confirm: bool = False):
        """Delete a run and all its data (JSONL, YAML, associated jobs, logs).

        Requires ?confirm=true to proceed.
        """
        if not confirm:
            raise DashboardError(
                status_code=400, detail="Pass ?confirm=true to confirm deletion"
            )
        mgr = self._get_job_manager()
        try:
            result = mgr.delete_run_data(run_id)
        except ValueError as e:
            raise DashboardError(status_code=400, detail=str(e))
        return result

    def _reconstruct_request_from_yaml(
        self, dl: DataLoader, run_id: str
    ) -> dict | None:
        """Reconstruct a CreateJobRequest dict from a saved YAML config file."""
        config = dl.load_config(run_id)
        if not config:
            return None
        agent_cfg = config.get("agent", {})
        bench_cfg = config.get("benchmark", {})
        scorer_cfg = config.get("scorer", {})
        return {
            "run_id": run_id,
            "agent_name": agent_cfg.get("name", ""),
            "agent_version": agent_cfg.get("version", ""),
            "agent_config": agent_cfg.get("config", {}),
            "benchmark_name": bench_cfg.get("name", ""),
            "benchmark_config": bench_cfg.get("config", {}),
            "scorer_name": scorer_cfg.get("name", ""),
            "scorer_config": scorer_cfg.get("config", {}),
            "max_concurrent": config.get("max_concurrent", 1),
            "task_retries": config.get("task_retries", 1),
            "num_samples": config.get("num_samples", 1),
            "redo_all": False,
            "metadata": config.get("metadata", {}),
        }

    def get_job_logs(self, job_id: str):
        """Get captured log output for a job."""
        logs = self._get_job_manager().get_job_logs(job_id)
        if logs is None:
            raise DashboardError(status_code=404, detail=f"Job '{job_id}' not found")
        return {"job_id": job_id, "logs": logs}

    async def list_sandboxes(self):
        """List existing ROCK sandboxes."""
        mgr = self._get_sandbox_manager()
        sandboxes = await mgr.list_sandboxes()
        return [s.to_dict() for s in sandboxes]

    async def probe_sandbox(self, sandbox_id: str):
        """Probe a sandbox for gateway health and model info (slow, on-demand)."""
        mgr = self._get_sandbox_manager()
        return await mgr.probe_sandbox(sandbox_id)

    def deploy_sandbox(
        self,
        model_api_base: str = "",
        model_api_key: str = "",
        model_name: str = "",
        agent_config_path: str | None = None,
        auto_clear_seconds: int = 28800,
    ):
        """Start a new sandbox deployment."""
        model_api_key = self.resolve_env_ref(model_api_key)
        mgr = self._get_sandbox_manager()
        job = mgr.deploy_sandbox(
            agent_config_path=agent_config_path,
            model_api_base=model_api_base,
            model_api_key=model_api_key,
            model_name=model_name,
            auto_clear_seconds=auto_clear_seconds,
        )
        return job.to_dict()

    def get_deploy_status(self, deploy_id: str):
        """Get status of a sandbox deployment."""
        mgr = self._get_sandbox_manager()
        job = mgr.get_deploy_job(deploy_id)
        if job is None:
            raise DashboardError(
                status_code=404, detail=f"Deploy job '{deploy_id}' not found"
            )
        return job.to_dict()

    def get_deploy_logs(self, deploy_id: str):
        """Get logs from a sandbox deployment."""
        mgr = self._get_sandbox_manager()
        logs = mgr.get_deploy_logs(deploy_id)
        if logs is None:
            raise DashboardError(
                status_code=404, detail=f"Deploy job '{deploy_id}' not found"
            )
        return {"deploy_id": deploy_id, "logs": logs}

    def list_deploys(self):
        """List all sandbox deploy jobs."""
        mgr = self._get_sandbox_manager()
        return mgr.list_deploy_jobs()

    def deploy_and_run(self, req: DeployAndRunRequest):
        """Deploy a sandbox and automatically start an evaluation when ready.

        Returns a job_id immediately. The job stays in "pending" while the sandbox
        is being deployed, then transitions to "running" once the eval starts.
        """
        sandbox_mgr = self._get_sandbox_manager()
        job_mgr = self._get_job_manager()

        # Resolve $ENV_VAR references
        req.model_api_key = self.resolve_env_ref(req.model_api_key)
        for key in ("api_key", "gateway_token"):
            if key in req.agent_config and isinstance(req.agent_config[key], str):
                req.agent_config[key] = self.resolve_env_ref(req.agent_config[key])

        # Reserve an identity only; required job admission precedes dispatch.
        deploy_id = uuid.uuid4().hex[:12]

        # Create eval job in pending state — it will wait for deploy to finish
        job_req = CreateJobRequest(
            run_id=req.run_id,
            agent_name="openclaw",
            agent_version=req.agent_version,
            agent_config=req.agent_config,
            benchmark_name=req.benchmark_name,
            benchmark_config=req.benchmark_config,
            scorer_name=req.scorer_name,
            scorer_config=req.scorer_config,
            max_concurrent=req.max_concurrent,
            redo_all=req.redo_all,
            num_samples=req.num_samples,
            metadata={
                **req.metadata,
                "deploy_id": deploy_id,
                "deploy_and_run": True,
                "base_model": req.model_name,
                "model_api_base": req.model_api_base,
            },
        )

        job_status = job_mgr.create_job_after_deploy(
            req=job_req,
            sandbox_manager=sandbox_mgr,
            deploy_id=deploy_id,
            deployment_options={
                "model_api_base": req.model_api_base,
                "model_api_key": req.model_api_key,
                "model_name": req.model_name,
                "auto_clear_seconds": req.auto_clear_seconds,
                "num_sandboxes": max(1, req.num_sandboxes),
            },
        )

        return {
            "job_id": job_status.job_id,
            "run_id": job_status.run_id,
            "deploy_id": deploy_id,
            "status": job_status.status,
        }
