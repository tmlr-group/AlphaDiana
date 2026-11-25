"""Bounded audit, feedback, repair and re-audit through existing Diana agents.

The model authors artifacts; only evaluator-owned executions decide outcomes.
Each model solve owns a fresh native session. Every checkpoint uses ResultStore's
attempt archive, so interruption cannot erase already returned probes or versions.
"""

from __future__ import annotations

import copy
import hashlib
import json
import time
import uuid
from dataclasses import asdict

from alphadiana.audit.evidence import AuditDecision, FindingEvidence, assess_finding
from alphadiana.audit.kvstore import VerificationError
from alphadiana.audit.probe_skeleton import PROBE_SKELETON
from alphadiana.audit.verification import frozen_inputs
from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.benchmarks.skysynth_kvstore.scorer import candidate_source
from alphadiana.harness.registry import AgentRegistry

ROLE_PATH = "skydiscover/synthesize/workflow/agents/2-synthesis-loop/auditor.md"


class AuditBudgetExhausted(RuntimeError):
    """No further model or verifier operation may start within this budget."""


class AuditEvaluationError(RuntimeError):
    """A new candidate exists but its original score could not be measured."""

    error_type = "audit_re_evaluation_failed"

    def __init__(self, response):
        super().__init__("Auditor repair could not be independently rescored")
        self.partial_response = response


def _digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


class AuditStage:
    def __init__(
        self, config, *, verifier, solver_name, solver_config, cancel_event=None
    ):
        self.config = config
        self.verifier = verifier
        self.solver_name = solver_name
        self.solver_config = copy.deepcopy(solver_config)
        self.cancel_event = cancel_event

    def run(self, task, response, score, *, evaluate, store, sample_index):
        # Per-sample state belongs to this invocation, never to the shared Runner.
        run = _AuditRun(self, task, response, score, evaluate, store, sample_index)
        return run.execute()


class _AuditRun:
    def __init__(self, stage, task, response, score, evaluate, store, sample_index):
        self.stage = stage
        self.config = stage.config
        self.task = task
        self.response = copy.deepcopy(response)
        self.score = score
        self.evaluate = evaluate
        self.store = store
        self.sample_index = sample_index
        self.started = time.monotonic()
        self.deadline = self.started + self.config.total_time_sec
        self.calls = 0
        self.unknown_usage = False
        self.sessions = []
        self.versions = []
        self.files = {}
        self.current = None
        self.reserve = 0
        self.focus_areas = tuple(task.metadata.get("audit_focus") or ())
        self.id = uuid.uuid4().hex

    def remaining(self, reserve=0):
        if self.stage.cancel_event is not None and self.stage.cancel_event.is_set():
            raise AuditBudgetExhausted("cancelled")
        left = self.deadline - time.monotonic() - reserve
        if left < 1:
            raise AuditBudgetExhausted("total_time_exhausted")
        return left

    def checkpoint(self, decision=None, *, finished=False):
        if decision is not None:
            self.current["decision"] = asdict(decision)
        outcome = self.current["decision"]
        summary = {
            "schema": "alphadiana.audit.run.v1",
            "audit_id": self.id,
            "finished": finished,
            **outcome,
            "versions": copy.deepcopy(self.versions),
            "sessions": copy.deepcopy(self.sessions),
            "environment": self.stage.verifier.provenance,
            "budgets": {
                n: getattr(self.config, n)
                for n in (
                    "max_model_calls",
                    "calls_per_session",
                    "total_time_sec",
                    "probe_timeout_sec",
                    "max_repair_rounds",
                    "max_probe_repairs",
                    "max_compile_fixes",
                    "probe_sessions",
                    "reaudit_reserve_calls",
                )
            },
            "focus_areas": list(self.focus_areas),
            "usage": {
                "model_calls_charged": self.calls,
                "exact_call_usage_available": not self.unknown_usage,
                "elapsed_sec": time.monotonic() - self.started,
            },
            "scope": "recorded sequential API probes; not full-contract certification",
        }
        self.response.metadata.update(
            candidate_id=self.current["candidate_id"],
            parent_candidate_id=self.current["parent_candidate_id"],
            candidate_digest=self.current["candidate_digest"],
            audit=summary,
        )
        self.response.workspace_file_contents.update(self.files)
        self.response.workspace_file_contents["audit/summary.json"] = json.dumps(
            summary, indent=2
        )
        if self.score is None:
            self.store.append_error(
                self.task,
                response=self.response,
                error={
                    "error_type": "audit_re_evaluation_pending",
                    "error": "New candidate has no completed original score",
                },
                sample_index=self.sample_index,
            )
        else:
            self.store.append(
                self.task, self.response, self.score, sample_index=self.sample_index
            )

    def new_version(self):
        source = candidate_source(self.response)
        parent = self.current["candidate_id"] if self.current else None
        index = len(self.versions)
        self.current = {
            "candidate_id": f"{self.id}:v{index}",
            "parent_candidate_id": parent,
            "candidate_digest": _digest(source),
            "original_score": asdict(self.score) if self.score is not None else None,
            "attempts": [],
            "decision": asdict(AuditDecision("inconclusive", "audit_pending")),
        }
        self.versions.append(self.current)
        self.prefix = f"audit/v{index}"
        self.files[f"{self.prefix}/candidate.cc"] = source
        for name, content in self.response.workspace_file_contents.items():
            if not name.startswith("audit/") and name != "candidate.cc":
                self.files[f"{self.prefix}/original/{name}"] = content
        self.checkpoint()

    def public_inputs(self):
        inputs = frozen_inputs(self.task)
        public = {
            n: c.encode()
            for n, c in inputs.items()
            if n != "evaluator/reference_kvstore.cc"
        }
        public["candidate.cc"] = candidate_source(self.response).encode()
        public["upstream-auditor.md"] = self.stage.verifier.upstream_files[
            ROLE_PATH
        ].encode()
        return public

    def solve(self, phase, problem, attachments, outputs, *, repair=False, reserve=0):
        left = self.remaining()
        # A truncated session cannot finish its outputs and only spends budget,
        # so a session starts only with a full allocation beyond the reserve.
        available = self.config.max_model_calls - self.calls - reserve
        if available < self.config.calls_per_session:
            raise AuditBudgetExhausted("budget_exhausted")
        allocated = self.config.calls_per_session
        cfg = copy.deepcopy(
            self.stage.solver_config if repair else self.config.agent_config
        )
        # Task/candidate-specific extensions cannot be carried from the initial solve.
        for name in (
            "candidate_root",
            "candidate_entry",
            "candidate_digest",
            "_execution_id",
            "final_response_retries",
        ):
            cfg.pop(name, None)
        # Pi's declared tool budget requires its turn-budget extension. Keep
        # both settings together when inheriting a bounded repair solver.
        if "max_tool_calls" not in cfg:
            cfg.pop("max_turns", None)
        cfg.update(
            max_model_calls=allocated,
            output_files=outputs,
            timeout=min(float(cfg.get("timeout", 420)), left),
        )
        if "bash_timeout" in cfg:
            cfg["bash_timeout"] = min(
                cfg["bash_timeout"], max(1, int(cfg["timeout"]) - 1)
            )
        agent = AgentRegistry.get(
            self.stage.solver_name if repair else self.config.agent_name
        )()
        index = len(self.sessions)
        prefix = f"{self.prefix}/sessions/{index}-{phase}"
        problem = (
            "Inputs are under attachments/. Read those files directly; output files belong at workspace root. "
            f"You have at most {allocated} provider requests in this session, including this one. "
            "Batch related reads in one shell call and write all required output files together before finishing. "
            "This model session has no C++ compiler; Diana performs all compilation and execution separately. "
            + problem
        )
        public = BenchmarkTask(
            self.task.task_id, problem, None, attachments=attachments
        )
        entry = {
            "phase": phase,
            "model": cfg.get("model"),
            "agent": self.stage.solver_name if repair else self.config.agent_name,
            "image": cfg.get("image"),
            "allocated_calls": allocated,
            "charged_calls": allocated,
            "response_ref": f"{prefix}/response.json",
            "input_digests": {
                n: hashlib.sha256(c).hexdigest() for n, c in attachments.items()
            },
        }
        self.sessions.append(entry)
        self.calls += (
            allocated  # Conservative reservation survives missing/partial usage.
        )
        result = None
        try:
            agent.setup(cfg)
            result = agent.solve(public)
            budget = result.response_json.get("model_call_budget", {})
            count = budget.get("started_calls")
            if type(count) is int and 0 <= count <= allocated:
                self.calls -= allocated - count
                entry["charged_calls"] = count
                entry["started_calls"] = count
            else:
                self.unknown_usage = True
            entry.update(
                finish_reason=result.finish_reason,
                token_usage=result.token_usage,
                wall_time_sec=result.wall_time_sec,
            )
            self.files[f"{prefix}/response.json"] = json.dumps(asdict(result), indent=2)
            self.files[f"{prefix}/public-task.json"] = json.dumps(
                {
                    "problem": problem,
                    "attachments": {n: c.decode() for n, c in attachments.items()},
                },
                indent=2,
            )
            for name, content in result.workspace_file_contents.items():
                if (
                    name not in outputs
                    or not isinstance(content, str)
                    or len(content.encode()) > 1024 * 1024
                ):
                    raise ValueError("Invalid exported audit artifact")
                self.files[f"{prefix}/{name}"] = content
            if result.finish_reason == "timeout":
                raise AuditBudgetExhausted("model_timeout")
            if result.finish_reason not in ("stop", "completed", "length"):
                raise ValueError("Model session did not complete")
            return result
        except Exception as exc:
            entry["error"] = {"type": type(exc).__name__, "message": str(exc)}
            self.files[f"{prefix}/error.json"] = json.dumps(entry["error"])
            raise
        finally:
            # Also cover cancellation (KeyboardInterrupt/SystemExit), which must
            # propagate while the reserved call count remains conservative.
            if result is None:
                self.unknown_usage = True
            try:
                agent.teardown()
            finally:
                self.checkpoint()

    def verify_probe(self, probe, index):
        pair = {}
        for label in ("reference", "candidate"):
            # Reserve container start/cleanup overhead; the actual test is bounded
            # by GNU timeout and the existing Podman exec deadline.
            timeout = min(self.config.probe_timeout_sec, int(self.remaining(40)))
            result = self.stage.verifier.run(
                self.task,
                candidate_source(self.response),
                probe,
                timeout_sec=timeout,
                prefix=f"{self.prefix}/probes/{index}/{label}",
                reference=label == "reference",
            )
            self.files.update(result.logs)
            pair[label] = result.evidence
            self.checkpoint()
        return pair

    def audit(self):
        # One passing probe covers only its own requirement. A version earns
        # no_finding only after probe_sessions independent directions pass.
        # With task contract areas, Diana assigns each slot one area; otherwise
        # the model picks a requirement not yet in covered.json. A direction
        # that spends its test-side repairs without any verdict covers nothing,
        # so its slot gets one fresh direction. An unresolved candidate failure
        # is a verdict and keeps its slot.
        covered = []
        unresolved = 0
        direction = 0
        slots = self.focus_areas or (None,) * self.config.probe_sessions
        for focus in slots:
            for _ in range(2):
                status, claimed, probe = self.probe_direction(covered, direction, focus)
                direction += 1
                if status == "confirmed":
                    return claimed, probe
                if status == "passed":
                    covered.append({n: claimed[n] for n in ("requirement", "scope")})
                    break
                if status == "unresolved":
                    unresolved += 1
                    break
        if unresolved:
            return AuditDecision("inconclusive", "unresolved_findings"), None
        if len(covered) == len(slots):
            return AuditDecision(
                "no_finding",
                "no_violation_within_recorded_scope",
                scope_complete=True,
            ), None
        if self.calls >= self.config.max_model_calls:
            return AuditDecision(
                "inconclusive", "budget_exhausted", budget_exhausted=True
            ), None
        return AuditDecision("inconclusive", "probe_attempts_exhausted"), None

    def compile_probe(self, probe, index):
        timeout = min(self.config.probe_timeout_sec, int(self.remaining(40)))
        result = self.stage.verifier.compile_probe(
            self.task,
            probe,
            timeout_sec=timeout,
            prefix=f"{self.prefix}/probes/{index}",
        )
        self.files.update(result.logs)
        self.checkpoint()
        return result

    def repair(self, probe):
        """Run the solver on the confirmed finding; fix only compiler errors.

        Diana type-checks each repaired candidate alone before it becomes a
        version. Up to max_compile_fixes fresh solver sessions get the actual
        compiler output; a candidate that still does not compile is kept and
        scored like any other, so the failure stays on record.
        """
        attachments = self.public_inputs()
        attachments["probe.cc"] = probe.encode()
        attachments["feedback.json"] = json.dumps(self.current["finding"]).encode()
        problem = (
            "Repair candidate.cc to satisfy the public contract using the independently confirmed "
            "finding and probe. Copy attachments/candidate.cc to candidate.cc, then make focused edits. "
            "Preserve the interface and other behavior. Include every standard header you use. "
            "Do not edit tests or requirements; do not access network or paths outside the workspace. "
            "Export candidate.cc. Diana will run the original tests and start a fresh independent "
            "audit on the new version."
        )
        fixes = []
        for attempt in range(self.config.max_compile_fixes + 1):
            repaired = self.solve(
                "repair", problem, attachments, ["candidate.cc"], repair=True
            )
            source = candidate_source(repaired)
            if _digest(source) == self.current["candidate_digest"]:
                return repaired, fixes
            timeout = min(self.config.probe_timeout_sec, int(self.remaining(40)))
            compiled = self.stage.verifier.compile_candidate(
                self.task,
                source,
                timeout_sec=timeout,
                prefix=f"{self.prefix}/repair/{attempt}",
            )
            self.files.update(compiled.logs)
            fixes.append({"compiled": compiled.passed, "compile_ref": compiled.log_ref})
            self.checkpoint()
            if compiled.passed or attempt == self.config.max_compile_fixes:
                return repaired, fixes
            attachments = self.public_inputs()
            attachments["candidate.cc"] = source.encode()
            attachments["feedback.json"] = json.dumps(
                {"compile_error": compiled.diagnostics[-4000:]}
            ).encode()
            problem = (
                "attachments/candidate.cc is a repaired candidate that does not compile. Copy it to "
                "candidate.cc and fix only the compiler errors in attachments/feedback.json, keeping "
                "the repair and all other behavior unchanged. Include every standard header you use. "
                "Do not edit tests or requirements; do not access network or paths outside the "
                "workspace. Export candidate.cc."
            )

    def probe_direction(self, covered, direction, focus=None):
        """Run one fresh probe direction and its bounded test-side repairs."""
        feedback = {}
        previous = {}
        unresolved = False
        # The first valid finding fixes this direction's requirement; later
        # fixes repair the probe for it and may not switch to another one.
        pinned = None
        # A probe that does not compile tells nothing about any subject. Its
        # fixes draw on max_compile_fixes before the direction's test repairs.
        attempts_left = self.config.max_probe_repairs + 1
        compile_fixes_left = self.config.max_compile_fixes
        while attempts_left:
            attempts_left -= 1
            attachments = self.public_inputs()
            attachments["probe_skeleton.cc"] = PROBE_SKELETON.encode()
            attachments.update({n: c.encode() for n, c in previous.items()})
            if feedback:
                attachments["feedback.json"] = json.dumps(feedback).encode()
            if covered:
                attachments["covered.json"] = json.dumps(covered).encode()
            assigned = {} if focus is None else {"focus": focus}
            if pinned is not None:
                assigned["requirement"] = pinned
            if assigned:
                attachments["direction.json"] = json.dumps(assigned).encode()
            problem = (
                "Use upstream-auditor.md hunt/challenge/validated-regression procedure for a bounded sequential "
                "API correctness audit. Infrastructure adaptations: Diana executes your C++ independently and "
                "returns actual compiler/test feedback; no knowledge-base CLI, production review or completeness stamp is available. "
                "Read requirements, interface, original tests and candidate. Do not assume a defect exists. "
                "If covered.json exists, it lists requirements already probed without a violation in this "
                "candidate; probe a different requirement or failure mode that is not covered there. "
                "If direction.json has a focus, Diana assigned this direction that requirement of "
                "spec/requirements.json: probe it. "
                + self.limits()
                + "probe_skeleton.cc compiles and holds only mechanics (headers, check(), values, store and "
                "crash helpers); you may copy it to probe.cc and write your checks in probe(). It does not "
                "suggest what to test. Include every header you use and keep helper calls matching their "
                "declarations. "
                "Produce a small meaningful standalone C++ probe.cc (including all necessary headers), "
                "and finding.json with string fields requirement, expected, scope and status "
                "(suspected_violation or no_finding). status is only your expectation: Diana decides the "
                "outcome from the reference and candidate executions. "
                "If direction.json has a requirement, this direction is fixed to it: copy that "
                "requirement exactly into finding.json and keep probing it. "
                "Test observable contract behavior with explicit checks: "
                "return exit code 1 with a diagnostic on a violated expectation, and 0 on success. "
                "Do not use aborting assert(); crashes are inconclusive, not a completed test verdict. "
                "Do not run C++ in this model session, access network or inspect outside the workspace. "
                "A suspicion is not confirmation. Avoid large exhaustive test rewrites. "
                "If feedback.json exists, copy previous_probe.cc to probe.cc and fix test-side mistakes using "
                "the actual receipt and its diagnosis; preserve meaningful assertions, never weaken a test "
                "just to pass. "
                "If it has compile_error, fix only those compiler errors and keep the test logic unchanged. "
                "Write outputs at workspace root. Finish after exporting the two files."
            )
            result = self.solve(
                "probe",
                problem,
                attachments,
                ["probe.cc", "finding.json"],
                reserve=self.reserve,
            )
            previous = {
                "previous_" + n: c for n, c in result.workspace_file_contents.items()
            }
            probe = result.workspace_file_contents.get("probe.cc")
            try:
                claimed = json.loads(
                    result.workspace_file_contents.get("finding.json", "")
                )
                if not isinstance(claimed, dict) or not all(
                    isinstance(claimed.get(n), str) and claimed[n].strip()
                    for n in ("requirement", "expected", "scope")
                ):
                    raise ValueError("Missing finding fields")
                if claimed.get("status") not in ("suspected_violation", "no_finding"):
                    raise ValueError("Invalid finding status")
                if not probe or not probe.strip():
                    raise ValueError("Missing probe.cc")
                if pinned is not None and claimed["requirement"].strip() != pinned:
                    raise ValueError(
                        "requirement_changed: this direction is fixed to "
                        "direction.json's requirement"
                    )
            except (ValueError, TypeError) as exc:
                feedback = {"artifact_error": str(exc)}
                self.current["attempts"].append(feedback)
                continue
            if pinned is None:
                pinned = claimed["requirement"].strip()
            index = len(self.current["attempts"])
            compiled = self.compile_probe(probe, index)
            if not compiled.passed:
                feedback = {"compile_error": compiled.diagnostics[-4000:]}
                self.current["attempts"].append(
                    {
                        "probe_digest": _digest(probe),
                        "direction": direction,
                        "focus": focus,
                        "claimed": claimed,
                        "compile_failed": True,
                        "compile_ref": compiled.log_ref,
                    }
                )
                if compile_fixes_left:
                    compile_fixes_left -= 1
                    attempts_left += 1
                continue
            pair = self.verify_probe(probe, index)
            feedback = {
                "results": {k: asdict(v) for k, v in pair.items()},
                "receipts": {
                    k: json.loads(self.files[v.log_ref]) for k, v in pair.items()
                },
                "diagnosis": self.diagnose(pair),
            }
            self.current["attempts"].append(
                {
                    "probe_digest": _digest(probe),
                    "direction": direction,
                    "focus": focus,
                    "claimed": claimed,
                    **feedback,
                }
            )
            ref, cand = pair["reference"], pair["candidate"]
            # Executions decide; the model's claimed status is only recorded,
            # and only a probe the reference passes can judge that claim.
            self.current["attempts"][-1]["claim_matches_execution"] = (
                (claimed["status"] == "no_finding") == (cand.status == "passed")
                if ref.status == "passed"
                else None
            )
            if (
                ref.status == "passed"
                and cand.status == "passed"
                and result.finish_reason in ("stop", "completed")
            ):
                return ("unresolved" if unresolved else "passed"), claimed, probe
            if ref.status == "passed" and cand.status == "test_failed":
                unresolved = True
                finding = self.validate_finding(probe, claimed, cand)
                decision = assess_finding(finding)
                self.current["finding"] = asdict(finding)
                if decision.outcome == "confirmed_violation":
                    self.files[f"{self.prefix}/validated_probe.cc"] = probe
                    return "confirmed", decision, probe
                feedback["regression"] = asdict(finding.regression)
            self.checkpoint()
        return ("unresolved" if unresolved else "exhausted"), None, None

    def limits(self):
        """The verifier's actual per-run limits, stated without task semantics."""
        cgroups = self.stage.verifier.provenance.get("aggregate_cgroup_limits", True)
        return (
            f"Each probe run is limited to {self.config.probe_timeout_sec} s, 128 processes or "
            "threads, 256 open files, a 512 MB /tmp and no network"
            + (", with one CPU and 1 GB of memory" if cgroups else "")
            + "; keep workloads small enough to finish well within that. "
        )

    def diagnose(self, pair):
        """Explain the receipts a probe fix must act on; decides nothing."""
        ref, cand = pair["reference"].status, pair["candidate"].status
        if ref == "test_failed":
            return (
                "The trusted reference fails this probe, so its expectation is not what the "
                "contract requires. Re-read the contract and correct the expectation; do not "
                "keep a check the reference fails."
            )
        if ref == "timeout":
            return (
                "The probe did not finish within "
                f"{self.config.probe_timeout_sec} s even on the trusted reference. Use a much "
                "smaller workload."
            )
        if ref == "execution_failed":
            return (
                "The probe crashed, was killed or did not build on the trusted reference; see its "
                "receipt. Check thread and process use, memory and /tmp use, and the exit path."
            )
        if cand in ("timeout", "execution_failed"):
            return (
                "The probe passes the trusted reference but the candidate crashed or timed out. "
                "Crashes are inconclusive; make a violation show as a completed failing check."
            )
        if cand == "test_failed":
            return (
                "The probe passes the trusted reference and fails the candidate; Diana is "
                "validating it as a regression."
            )
        return "Both runs passed."

    def validate_finding(self, probe, claimed, candidate_run):
        attachments = self.public_inputs()
        attachments.update(
            {
                "probe.cc": probe.encode(),
                "feedback.json": self.files[candidate_run.log_ref].encode(),
            }
        )
        result = self.solve(
            "mutant",
            "The independent evaluator confirms the supplied probe passes the trusted reference and fails "
            "the actual candidate. Follow upstream-auditor.md: create a corresponding mutant.cc by copying "
            "candidate.cc and making a small distinct compilable mutation that preserves or embodies the "
            "same contract violation. Do not merely add a comment or return identical source. "
            "Do not alter probe.cc or requirements, run C++, access network or other directories. "
            "Export mutant.cc only; Diana will validate reference/candidate/mutant independently.",
            attachments,
            ["mutant.cc"],
        )
        mutant = result.workspace_file_contents.get("mutant.cc")
        source = candidate_source(self.response)
        if (
            not mutant
            or mutant == source
            or mutant == frozen_inputs(self.task)["evaluator/reference_kvstore.cc"]
        ):
            raise ValueError("Missing or non-distinct model mutant")
        # Six upstream executions plus three independent subject checks. Reserve
        # the complete verifier batch before starting any of it.
        timeout = min(self.config.probe_timeout_sec, int(self.remaining(180) // 9))
        if timeout < 1:
            raise AuditBudgetExhausted("total_time_exhausted")
        regression = self.stage.verifier.regression(
            self.task,
            source,
            probe,
            mutant,
            timeout_sec=timeout,
            prefix=f"{self.prefix}/regression/{len(self.current['attempts'])}",
        )
        self.files.update(regression.logs)
        receipt = json.loads(self.files[candidate_run.log_ref])
        return FindingEvidence(
            _digest(source),
            _digest(frozen_inputs(self.task)["evaluator/reference_kvstore.cc"]),
            claimed["requirement"],
            claimed["expected"],
            receipt.get("stderr") or receipt.get("stdout") or "Test assertion failed",
            tuple(receipt["argv"]),
            candidate_run,
            regression.evidence,
        )

    def execute(self):
        self.new_version()
        try:
            for round_index in range(self.config.max_repair_rounds + 1):
                # While a repair round remains, probing leaves the reserve for
                # the mutant, repair and fresh audit a confirmation would need.
                self.reserve = (
                    self.config.reaudit_reserve_calls
                    if round_index < self.config.max_repair_rounds
                    else 0
                )
                decision, probe = self.audit()
                self.checkpoint(decision)
                if (
                    decision.outcome != "confirmed_violation"
                    or round_index == self.config.max_repair_rounds
                ):
                    break
                repaired, compile_fixes = self.repair(probe)
                self.current["repair_compile_checks"] = compile_fixes
                new_source = candidate_source(repaired)
                if _digest(new_source) == self.current["candidate_digest"]:
                    self.current["repair_status"] = "unchanged_candidate"
                    break
                # Persist new bytes and lineage before scoring can fail. Never
                # attach the parent's score to this version, even temporarily.
                self.response = repaired
                self.score = None
                self.new_version()
                self.remaining()
                self.score = self.evaluate(repaired, deadline=self.deadline)
                self.current["original_score"] = asdict(self.score)
                self.checkpoint()
                # Retained regression must pass before a fresh audit can say no_finding.
                pair = self.verify_probe(probe, "retained-regression")
                self.current["retained_regression"] = {
                    k: asdict(v) for k, v in pair.items()
                }
                if (
                    pair["reference"].status != "passed"
                    or pair["candidate"].status != "passed"
                ):
                    decision = AuditDecision(
                        "inconclusive", "repair_did_not_pass_retained_regression"
                    )
                    break
            self.checkpoint(decision, finished=True)
        except (AuditBudgetExhausted, TimeoutError) as exc:
            # A spent budget cannot erase an already confirmed finding.
            existing = self.current["decision"]
            decision = AuditDecision(
                existing["outcome"]
                if existing["outcome"] == "confirmed_violation"
                else "inconclusive",
                "budget_exhausted",
                budget_exhausted=True,
            )
            self.current["stop_detail"] = str(exc)
            self.checkpoint(decision, finished=True)
        except Exception as exc:  # noqa: BLE001 — durable audit failure boundary
            if isinstance(exc, VerificationError):
                self.files.update(exc.logs)
            self.current["failure"] = {"type": type(exc).__name__, "message": str(exc)}
            self.checkpoint(
                AuditDecision("invalid_run", "execution_error"), finished=True
            )
        if self.score is None:
            raise AuditEvaluationError(self.response)
        return self.response, self.score
