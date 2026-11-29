"""One scoped native operation contract for GUI, Python, CLI and MCP clients."""

from __future__ import annotations

import inspect
import json
from functools import partial

from alphacore.access import AccessDenied, Principal
from alphacore.callouts import CalloutTargets
from alphacore.objectstores import ObjectStoreTargets

from alphadiana.results.review import contracts
from alphadiana.results.review.storage import WorkspaceStore
from alphadiana.results.review.workspace import ReviewWorkspace
from alphadiana.services.observations.queue import ObservationQueue
from alphadiana.services.observations.run_index import ObservationIndex
from alphadiana.services.observations.store import WorkspaceObservationIndex
from alphadiana.services.research.assistant import AssistantWorkspace
from alphadiana.services.research.delivery import WorkspaceDelivery
from alphadiana.services.research.discussions import Discussions
from alphadiana.services.research.evaluation_lifecycle import EvaluationLifecycle
from alphadiana.services.research.evaluators import EvaluatorWorkspace
from alphadiana.services.research.executions import NativeExecutions
from alphadiana.services.research.experiments import ExperimentWorkspace
from alphadiana.services.research.export_schedules import ExportSchedules
from alphadiana.services.research.exports import ExportJobs
from alphadiana.services.research.gates import GateWorkspace
from alphadiana.services.research.governance import GovernanceWorkspace
from alphadiana.services.research.inspection import WorkflowInspection
from alphadiana.services.research.investigation import READ_OPERATIONS
from alphadiana.services.research.media import MediaWorkspace
from alphadiana.services.research.monitoring import MonitoringWorkspace
from alphadiana.services.research.payloads import PayloadReader
from alphadiana.services.research.pricing import PriceWorkspace
from alphadiana.services.research.publications import ExportPublications
from alphadiana.services.research.schedulers import (
    EvaluationScheduler,
    ExportScheduler,
    MonitorScheduler,
    ObservationScheduler,
)
from alphadiana.services.research.score_analysis import ScoreAnalysis
from alphadiana.services.research.studio import StudioWorkspace

RESEARCH_API_VERSION = 1


class ResearchService:
    def __init__(
        self,
        results_dir,
        *,
        workspace_id="local",
        dashboard=None,
        resolve_credential=None,
        targets=None,
        identity_path=None,
        local_mode=True,
        provider_grants=None,
        monitor_interval=0,
        monitor_actor_provider=None,
        deliver_alerts=False,
        people_provider=None,
        object_targets=None,
        export_interval=0,
        export_actor_provider=None,
        observation_interval=0,
        observation_actor_provider=None,
        evaluation_interval=0,
        evaluation_actor_provider=None,
    ):
        for interval in (
            monitor_interval,
            export_interval,
            observation_interval,
            evaluation_interval,
        ):
            if interval and (
                type(interval) not in {int, float} or not 0 < interval <= 3600
            ):
                raise ValueError("polling interval must be in (0,3600] seconds")
        if export_interval and export_actor_provider is None and not local_mode:
            raise ValueError(
                "authenticated export polling requires a fresh service-principal resolver"
            )
        if (
            observation_interval
            and observation_actor_provider is None
            and not local_mode
        ):
            raise ValueError(
                "authenticated observation polling requires a fresh service-principal resolver"
            )
        if evaluation_interval and evaluation_actor_provider is None and not local_mode:
            raise ValueError(
                "Authenticated evaluation polling requires a fresh service-principal resolver"
            )
        self.root = GovernanceWorkspace(results_dir).root
        self.workspace_id = workspace_id
        self.dashboard = dashboard
        self.resolve_credential = resolve_credential or (lambda _: "")
        self.targets = targets or CalloutTargets()
        self.object_targets = object_targets or ObjectStoreTargets()
        self.observation_targets = WorkspaceObservationIndex(WorkspaceStore(self.root))
        self.identity_path = identity_path
        self.local_mode = local_mode
        self.provider_grants = provider_grants
        self.people_provider = people_provider or (
            lambda actor: [
                {"subject": actor.subject, "username": actor.label, "role": actor.role}
            ]
        )
        self.exports = ExportJobs(self.root, mask_factory=self._projection_policy)
        self.scheduler = None
        self.export_scheduler = None
        self.observation_scheduler = None
        self.evaluation_scheduler = None
        self.runtime = NativeExecutions(
            self.root,
            resolve_credential=self.resolve_credential,
            validate_connection=provider_grants.require_connection
            if provider_grants
            else None,
            validate_actor=self._execution_principal,
            assistant_query=self._assistant_query,
        )

        if monitor_interval:
            if monitor_actor_provider is None and not local_mode:
                self.close()
                raise ValueError(
                    "authenticated monitoring requires a fresh service-principal resolver"
                )
            self.scheduler = MonitorScheduler(
                self,
                interval=monitor_interval,
                actor_provider=monitor_actor_provider
                or (lambda: Principal.local(workspace_id)),
                deliver=deliver_alerts,
            )

        if export_interval:
            self.export_scheduler = ExportScheduler(
                self,
                interval=export_interval,
                actor_provider=export_actor_provider
                or (lambda: Principal.local(workspace_id)),
            )

        if observation_interval:
            self.observation_scheduler = ObservationScheduler(
                self,
                interval=observation_interval,
                actor_provider=observation_actor_provider
                or (lambda: Principal.local(workspace_id)),
            )
        if evaluation_interval:
            self.evaluation_scheduler = EvaluationScheduler(
                self,
                interval=evaluation_interval,
                actor_provider=evaluation_actor_provider
                or (lambda: Principal.local(workspace_id)),
            )

    def close(self):
        if self.evaluation_scheduler is not None:
            self.evaluation_scheduler.close()
        if self.observation_scheduler is not None:
            self.observation_scheduler.close()
        if self.export_scheduler is not None:
            self.export_scheduler.close()
        if self.scheduler is not None:
            self.scheduler.close()
        self.runtime.close()
        if self.observation_scheduler is not None:
            self.observation_scheduler.finish()
        self.exports.close()

    def _execution_principal(self, context):
        if context.get("profile") == "local" and self.local_mode:
            return Principal.local(self.workspace_id)
        if not self.identity_path or context.get("profile") != "authenticated":
            raise AccessDenied("Background assistant credentials cannot be refreshed")
        actor = Principal(
            context["subject"],
            context["label"],
            context["workspace_id"],
            context["role"],
            frozenset(context["scopes"]),
            context["credential_id"],
        )
        return self._refresh_actor(actor, scope="trial")

    def _refresh_observation_actor(self, actor):
        return self._refresh_actor(actor, scope="manage")

    def _refresh_actor(self, actor, *, scope):
        from pathlib import Path

        from alphacore.access import AccessStore

        if actor.profile == "local" and self.local_mode:
            actor = Principal.local(self.workspace_id)
        elif actor.profile != "authenticated" or not self.identity_path:
            raise AccessDenied("Background workspace credentials cannot be refreshed")
        else:
            authority = AccessStore(Path(self.identity_path).parent)
            actor = authority.refresh(actor)
            if (
                actor.workspace_id != self.workspace_id
                or Path(authority.root_for(actor.workspace_id)).resolve() != self.root
            ):
                raise AccessDenied("Background workspace binding changed")
        actor.require(scope)
        actor.require("read")
        return actor

    def _assistant_query(self, query, context):
        actor = self._execution_principal(context)
        return self.execute("assistant.evidence", {"queries": [query]}, actor=actor)[0]

    def _operations(self, actor, cancellation=None):
        mask = self._projection_policy()
        reviews = ReviewWorkspace(self.root, actor=actor, mask=mask)
        inspection = WorkflowInspection(self.root, mask=mask)
        media = MediaWorkspace(self.root, actor=actor, mask=mask)
        payloads = PayloadReader(self.root, mask=mask)
        prices = PriceWorkspace(self.root, actor=actor, mask=mask)
        index = ObservationIndex(self.root, actor=actor, mask=mask)
        observations = ObservationQueue(
            self.root,
            targets=self.observation_targets,
            actor=actor,
            mask_factory=self._projection_policy,
            validate_actor=lambda: self._refresh_observation_actor(actor),
        )
        discussions = Discussions(
            self.root,
            actor=actor,
            mask=mask,
            people=lambda: self.people_provider(actor),
        )
        studio = StudioWorkspace(self.root, actor=actor, mask=mask)
        experiments = ExperimentWorkspace(self.root, actor=actor)
        assistant = AssistantWorkspace(
            self.root,
            actor=actor,
            mask=lambda value: self._source_namespace(
                mask(value), actor, incoming=False
            ),
        )
        evaluators = EvaluatorWorkspace(self.root, actor=actor, mask=mask)
        evaluation_lifecycle = EvaluationLifecycle(
            self.root,
            runtime=self.runtime,
            actor=actor,
            mask=mask,
            refresh_actor=lambda: self._refresh_actor(actor, scope="experiment"),
        )
        analysis = ScoreAnalysis(self.root, actor=actor)
        gates = GateWorkspace(self.root, actor=actor)
        monitoring = MonitoringWorkspace(self.root, actor=actor, targets=self.targets)
        governance = GovernanceWorkspace(
            self.root,
            actor=actor,
            identity_path=self.identity_path,
            mask=mask,
            snapshot_jobs=getattr(self.dashboard, "backup_job_snapshot", None),
        )
        delivery = WorkspaceDelivery(self.root, actor=actor, targets=self.targets)
        publications = ExportPublications(
            self.root, exports=self.exports, targets=self.object_targets, actor=actor
        )
        schedules = ExportSchedules(
            self.root, exports=self.exports, targets=self.object_targets, actor=actor
        )
        operations = {
            "evaluation.activations": ("read", evaluation_lifecycle.activations),
            "evaluation.activation": ("read", evaluation_lifecycle.activation),
            "evaluation.activate": ("experiment", evaluation_lifecycle.activate),
            "evaluation.activation_state": (
                "experiment",
                evaluation_lifecycle.change_state,
            ),
            "evaluation.step": ("experiment", evaluation_lifecycle.step),
            "evaluation.abandon_pending": (
                "experiment",
                evaluation_lifecycle.abandon_pending,
            ),
            "evaluation.tick": ("experiment", evaluation_lifecycle.tick),
            "pricing.catalogs": ("read", prices.catalogs),
            "pricing.save": ("manage", prices.save_catalog),
            "pricing.estimate": ("read", prices.estimate),
            "pricing.freeze": ("edit", prices.freeze_report),
            "pricing.report": ("read", prices.report),
            "media.list": ("read", media.media),
            "media.read": ("read", media.read_media),
            "media.upload": ("edit", media.upload_media),
            "payload.read": ("read", payloads.read),
            "payload.compare": ("read", payloads.compare),
            "mirror.destinations": ("read", self.observation_targets.available),
            "mirror.streams": ("read", observations.streams),
            "mirror.stream": ("read", observations.stream),
            "mirror.batches": ("read", observations.batches),
            "observation.query": ("read", observations.query),
            "mirror.prepare": ("manage", observations.prepare),
            "mirror.collect": ("manage", observations.collect),
            "mirror.advance": ("manage", observations.advance),
            "mirror.reconcile": ("manage", observations.reconcile),
            "mirror.audit": ("manage", observations.audit),
            "mirror.quiesce": ("manage", observations.quiesce),
            "mirror.resume": ("manage", observations.resume),
            "mirror.flush": ("manage", observations.flush),
            "mirror.purge": ("manage", observations.purge),
            "help.read": ("read", self.usage_guidance),
            "people.list": ("read", partial(self.people_provider, actor)),
            "queue.assignment": ("read", discussions.queue_assignment),
            "queue.assign": ("edit", discussions.assign_queue),
            "discussion.list": ("read", discussions.threads),
            "discussion.get": ("read", discussions.discussion),
            "discussion.create": ("review", discussions.create_thread),
            "discussion.reply": ("review", discussions.reply),
            "discussion.update": ("review", discussions.update_thread),
            "discussion.react": ("review", discussions.react),
            "observe": ("read", reviews.observe),
            "inspect": ("read", reviews.inspect),
            "inspect.summary": ("read", reviews.inspect_summary),
            "workflow.graph": ("read", inspection.graph),
            "workflow.report": ("read", inspection.report),
            "index.status": ("read", index.status),
            "index.step": ("edit", index.step),
            "index.query": ("read", index.query),
            "index.views": ("read", index.views),
            "index.view_save": ("edit", index.save_view),
            "list_rubrics": ("read", reviews.list_rubrics),
            "put_rubric": ("edit", reviews.put_rubric),
            "list_queues": ("read", reviews.list_queues),
            "create_queue": ("edit", reviews.create_queue),
            "queue_item": ("read", reviews.queue_item),
            "save_review": ("review", reviews.save_review),
            "list_cases": ("read", reviews.list_cases),
            "create_case": ("edit", reviews.create_case),
            "revise_case": ("edit", reviews.revise_case),
            "case_history": ("read", reviews.case_history),
            "import_cases": ("edit", reviews.import_cases),
            "freeze": ("edit", reviews.freeze),
            "list_freezes": ("read", reviews.list_freezes),
            "frozen": ("read", reviews.frozen),
            "gate.list": ("read", gates.policies),
            "gate.save": ("edit", gates.save_policy),
            "gate.evaluate": ("read", gates.evaluate_gate),
            "gate.record": ("experiment", gates.record_gate),
            "gate.decisions": ("read", gates.decisions),
            "baseline.list": ("read", gates.baselines),
            "baseline.approve": ("manage", gates.approve_baseline),
            "scores.compare": ("read", analysis.compare_scores),
            "calibration.report": ("manage", analysis.calibration_report),
            "evaluator.list": ("read", evaluators.evaluators),
            "evaluator.save": ("edit", evaluators.save_evaluator),
            "evaluation.rules": ("read", evaluators.rules),
            "evaluation.rule_save": ("edit", evaluators.save_rule),
            "evaluation.preview": ("read", evaluators.preview_rule),
            "evaluation.run": ("experiment", evaluators.run_rule),
            "evaluation.scores": ("read", evaluators.scores),
            "calibration.save": ("manage", evaluators.save_calibration),
            "assistant.prepare": ("trial", assistant.prepare_assistant),
            "assistant.evidence": ("read", assistant.evidence),
            "assistant.conversation": ("read", assistant.conversation),
            "assistant.continue": ("trial", assistant.continue_conversation),
            "assistant.action_approve": ("edit", self._action_approval_schema),
            "assistant.action_preview": ("edit", assistant.preview_action),
            "studio.open": ("read", studio.open_generation),
            "trial.selections": ("read", studio.trial_selections),
            "trial.select": ("edit", studio.select_trial_variant),
            "assets.events": ("read", studio.asset_events),
            "assets.webhook_plan": ("notify", delivery.plan_asset_webhook),
            "assets.list": ("read", studio.assets),
            "assets.save": ("edit", studio.save_asset),
            "assets.history": ("read", studio.asset_history),
            "assets.diff": ("read", studio.asset_diff),
            "assets.resolve": ("read", studio.resolve_assets),
            "skills.import": ("edit", studio.import_skill),
            "labels.move": ("edit", studio.label_asset),
            "connections.profiles": (
                "read",
                self.connection_profiles,
            ),
            "connections.list": ("read", studio.connections),
            "connections.save": ("manage", studio.save_connection),
            "trial.prepare": ("trial", studio.prepare_trial),
            "execution.get": ("read", self.runtime.get_execution),
            "execution.list": ("read", self.runtime.list_executions),
            "execution.events": ("read", self.runtime.execution_events),
            "execution.start": (
                "trial",
                partial(self.runtime.start_execution, actor=actor),
            ),
            "execution.cancel": (
                "trial",
                partial(self.runtime.cancel_execution, actor=actor),
            ),
            "execution.recover": ("trial", self.runtime.recover_execution),
            "metrics.query": (
                "read",
                partial(monitoring.query_metrics, cancellation=cancellation),
            ),
            "dashboard.list": ("read", monitoring.dashboards),
            "dashboard.save": ("edit", monitoring.save_dashboard),
            "alert.list": ("read", monitoring.alerts),
            "alert.save": ("notify", monitoring.save_alert),
            "alert.evaluate": (
                "notify",
                partial(monitoring.evaluate_alert, cancellation=cancellation),
            ),
            "inbox.list": ("read", monitoring.inbox),
            "delivery.plan": ("notify", delivery.plan_callout),
            "delivery.send": ("notify", delivery.deliver),
            "delivery.reconcile": ("notify", delivery.reconcile_delivery),
            "monitor.status": ("read", self.monitor_status),
            "governance.doctor": (
                "read",
                partial(self.observation_doctor, governance),
            ),
            "history.list": ("manage", governance.operation_history),
            "export.prepare": (
                "read",
                partial(self.exports.prepare_export, actor=actor),
            ),
            "export.start": ("read", partial(self.exports.start_export, actor=actor)),
            "export.cancel": ("read", partial(self.exports.cancel_export, actor=actor)),
            "export.recover": (
                "read",
                partial(self.exports.recover_export, actor=actor),
            ),
            "export.get": ("read", self.exports.get_export),
            "export.page": ("read", self.exports.export_page),
            "export.cohort": ("read", governance.export_cohort),
            "export.targets": ("manage", self.object_targets.available),
            "export.publications": ("read", publications.publications),
            "export.publish_prepare": ("manage", publications.prepare_publication),
            "export.publish_get": ("read", publications.publication),
            "export.publish_step": ("manage", publications.advance_publication),
            "export.publish_cancel": ("manage", publications.cancel_publication),
            "export.schedules": ("read", schedules.schedules),
            "export.schedule_save": ("manage", schedules.save_schedule),
            "export.schedule_status": ("read", schedules.schedule_status),
            "export.schedule_cancel": ("manage", schedules.cancel_window),
            "export.schedule_tick": (
                "manage",
                partial(schedules.tick, cancellation=cancellation),
            ),
            "export.scheduler_status": ("read", self.export_scheduler_status),
            "backup.create": ("private_export", governance.backup_workspace),
            "backup.download": ("private_export", governance.backup_bundle),
            "retention.preview": ("retain", governance.retention_preview),
            "retention.apply": ("retain", governance.apply_retention),
            "callouts.targets": ("notify", self.targets.available),
        }
        operations["experiment.list"] = ("read", experiments.experiments)
        operations["experiment.population"] = ("read", experiments.populations)
        operations["experiment.prepare"] = (
            "experiment",
            experiments.prepare_experiment,
        )
        operations["experiment.compare"] = ("read", experiments.comparison_gate)
        if self.dashboard is not None:
            operations["experiment.submit"] = (
                "experiment",
                partial(experiments.submit_experiment, dashboard=self.dashboard),
            )
            operations["experiment.cancel"] = (
                "experiment",
                partial(experiments.cancel_experiment, dashboard=self.dashboard),
            )
            operations["experiment.status"] = (
                "read",
                partial(experiments.experiment_status, dashboard=self.dashboard),
            )
            operations["runs.list"] = ("read", self.dashboard.list_runs)
        return operations

    def observation_doctor(self, governance):
        report = governance.doctor()
        destinations = self.observation_targets.available()
        with self.runtime._read() as db:
            states = [
                json.loads(row[0])["status"]
                for row in db.execute(
                    "SELECT o.body FROM objects o JOIN (SELECT id,MAX(version) v FROM objects WHERE kind='observation_batch' GROUP BY id) latest "
                    "ON o.kind='observation_batch' AND o.id=latest.id AND o.version=latest.v"
                )
            ]
        return {
            **report,
            "observations": {
                "destinations": destinations,
                "polling_enabled": self.observation_scheduler is not None,
                "queued_batches": states.count("queued"),
                "visible_batches": states.count("visible"),
                "awaiting_reconciliation": sum(
                    state not in {"queued", "visible"} for state in states
                ),
                "job_completion": "independent",
            },
        }

    def monitor_status(self):
        if self.scheduler is None:
            return {"state": "disabled", "autostart": False}
        rows = self.runtime.objects("monitor_status")
        return {
            **(rows[0]["content"] if rows else {"state": "starting"}),
            "interval_seconds": self.scheduler.interval,
        }

    def connection_profiles(self):
        return self.provider_grants.public_profiles() if self.provider_grants else []

    def export_scheduler_status(self):
        if self.export_scheduler is None:
            return {"state": "disabled", "autostart": False}
        rows = self.runtime.objects("export_scheduler_status")
        return {
            **(rows[0]["content"] if rows else {"state": "starting"}),
            "autostart": True,
            "interval_seconds": self.export_scheduler.interval,
        }

    @staticmethod
    def usage_guidance():
        from importlib.resources import files

        return {
            "schema": "diana.workspace-help.v1",
            "markdown": (
                files("alphadiana.services.research")
                / "skills/research-workspace/SKILL.md"
            ).read_text(encoding="utf-8"),
        }

    def _projection_policy(self):
        with self.runtime._read() as db:
            refs = {
                json.loads(row["body"])["credential_ref"]
                for row in db.execute(
                    "SELECT body FROM objects WHERE kind='connection'"
                )
            }
        secrets = tuple(
            secret
            for ref in refs
            if isinstance(secret := self.resolve_credential(ref), str)
            and len(secret) >= 8
        )

        def mask(value):
            if isinstance(value, str):
                for secret in secrets:
                    value = value.replace(secret, "<redacted>")
                return value
            if isinstance(value, list):
                return [mask(item) for item in value]
            if isinstance(value, dict):
                return {key: mask(item) for key, item in value.items()}
            return value

        object_mask = self.object_targets.projection_policy()
        return lambda value: object_mask(mask(value))

    @staticmethod
    def _action_approval_schema(*, action_id, approved):
        raise RuntimeError("Action approval is dispatched through its canonical owner")

    def _principal(self, actor):
        if actor is None:
            if not self.local_mode:
                raise AccessDenied("Authenticated workspace identity is required")
            actor = Principal.local(self.workspace_id)
        if not isinstance(actor, Principal) or actor.workspace_id != self.workspace_id:
            raise AccessDenied("Principal belongs to another workspace")
        return actor

    @staticmethod
    def _mcp_annotations(name, scope):
        """Describe side effects beside the application-owned operation registry."""
        read_mutations = {
            "export.prepare",
            "export.start",
            "export.cancel",
            "export.recover",
        }
        return {
            "readOnlyHint": scope == "read" and name not in read_mutations,
            "destructiveHint": scope == "retain",
            "idempotentHint": True,
            "openWorldHint": scope in {"notify", "trial", "experiment"}
            or name in {"export.publish_step", "export.schedule_tick"},
        }

    def capabilities(self, actor=None):
        actor = self._principal(actor)
        operations = self._operations(actor)
        return {
            "version": RESEARCH_API_VERSION,
            "workspace": actor.public(),
            "operations": [
                {
                    "name": name,
                    "scope": scope,
                    "permitted": scope in actor.scopes,
                    "input_schema": self._schema(handler),
                    "description": (
                        f"Native Diana operation {name}; "
                        "workspace-scoped canonical receipt and permissions."
                    ),
                    "annotations": self._mcp_annotations(name, scope),
                }
                for name, (scope, handler) in operations.items()
            ],
            "provider_execution": "explicit_budget_required",
            "assistant_conversation": "canonical_execution_events",
            "assistant_read_tools": sorted(READ_OPERATIONS),
            "gateway": "operator_configured_beta_connection",
            "provider_protocols": ["openai_chat_completions"],
            "response_identity": "bounded_provider_request_identifiers",
            "halo_engine": "separately_configured_optional_profile",
            "sso": "external_provider_required",
            "python_execution": "requires_admitted_sandbox",
            "notification_effects": "server_configured_destinations_only",
        }

    @staticmethod
    def _schema(handler):
        if getattr(handler, "__name__", None) == "observe":
            return {
                "type": "object",
                "properties": {
                    "run_id": {"type": "string"},
                    "cursor": {"type": ["string", "null"]},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                    "search": {"type": "string"},
                },
                "required": ["run_id"],
                "additionalProperties": False,
            }
        parameters = inspect.signature(handler).parameters
        properties, required = {}, []
        for name, parameter in parameters.items():
            if name in {
                "actor",
                "scoring",
                "cancellation",
                "dashboard",
            } or parameter.kind in {
                inspect.Parameter.VAR_KEYWORD,
                inspect.Parameter.VAR_POSITIONAL,
            }:
                continue
            properties[name] = {}
            if parameter.default is inspect.Parameter.empty:
                required.append(name)
        return {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }

    def _source_namespace(self, value, actor, *, incoming):
        if isinstance(value, list):
            return [self._source_namespace(v, actor, incoming=incoming) for v in value]
        if not isinstance(value, dict):
            return value
        source_keys = {"run_id", "line", "sha256"}
        if set(value) in (source_keys, source_keys | {"workspace_id"}):
            if incoming:
                namespace = value.get("workspace_id")
                if actor.profile != "local" and namespace != actor.workspace_id:
                    raise AccessDenied(
                        "Source link does not belong to the authenticated workspace"
                    )
                if namespace is not None and namespace != actor.workspace_id:
                    raise AccessDenied("Source link belongs to another workspace")
                return {k: v for k, v in value.items() if k != "workspace_id"}
            if actor.profile != "local":
                return {**value, "workspace_id": actor.workspace_id}
            return value
        return {
            k: self._source_namespace(v, actor, incoming=incoming)
            for k, v in value.items()
        }

    def execute(self, operation, arguments=None, *, actor=None, cancellation=None):
        actor = self._principal(actor)
        arguments = {} if arguments is None else arguments
        if not isinstance(arguments, dict) or set(arguments) & {
            "actor",
            "scoring",
            "cancellation",
            "results_dir",
            "identity_path",
            "dashboard",
            "mask",
        }:
            raise ValueError(
                "operation contains non-public context/projection arguments"
            )
        contracts.canonical(arguments)
        arguments = self._source_namespace(arguments, actor, incoming=True)
        operations = self._operations(actor, cancellation)
        if operation == "assistant.action_approve":
            if (
                set(arguments) != {"action_id", "approved"}
                or arguments["approved"] is not True
            ):
                raise ValueError(
                    "assistant action requires an explicit approved preview"
                )
            actor.require("edit")
            with WorkspaceStore(self.root)._read() as db:
                action = WorkspaceStore._object(
                    db, "assistant_action", arguments["action_id"]
                )["content"]
            if action["owner"] != actor.subject:
                actor.require("manage")
            return self.execute(
                action["operation"],
                {
                    **self._source_namespace(
                        action["arguments"], actor, incoming=False
                    ),
                    "request_id": "assistant-action-" + arguments["action_id"],
                },
                actor=actor,
            )
        if operation not in operations:
            raise ValueError("unknown native workspace operation")
        scope, handler = operations[operation]
        actor.require(scope)
        if operation != "observe":
            inspect.signature(handler).bind(**arguments)
        if operation == "connections.save" and self.provider_grants is not None:
            self.provider_grants.require_connection(arguments["content"])
        if operation == "experiment.submit" and self.provider_grants is not None:
            with self.runtime._read() as db:
                content = WorkspaceStore._object(
                    db, "experiment", arguments["experiment_id"]
                )["content"]
            for request in content["requests"]:
                for manifest in request["agent_config"]["manifests"].values():
                    self.provider_grants.require_connection(
                        manifest["content"]["connection"]["content"]
                    )
        # Descriptive client text never becomes authenticated attribution.
        if operation == "save_review" and actor.profile != "local":
            arguments = {
                **arguments,
                "review": {**arguments["review"], "reviewer": actor.label},
            }
        if operation == "frozen":
            result = handler(**arguments, scoring=False)
        elif operation == "observe":
            result = handler(**arguments)
        else:
            signature = inspect.signature(handler)
            signature.bind(**arguments)
            result = handler(**arguments)
        if hasattr(result, "model_dump"):
            result = result.model_dump(mode="json")
        elif isinstance(result, list):
            result = [
                value.model_dump(mode="json") if hasattr(value, "model_dump") else value
                for value in result
            ]
        contracts.canonical(result)
        return self._projection_policy()(
            self._source_namespace(result, actor, incoming=False)
        )
