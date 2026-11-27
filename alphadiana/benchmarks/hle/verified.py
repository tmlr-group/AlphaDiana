"""HLE-Verified loader and protected hybrid scorer for AlphaDiana."""

from __future__ import annotations

import base64
import io
import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask, public_text_task, load_dataset_with_retry
from alphadiana.benchmarks.registry import BenchmarkRegistry
from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.exact_match import ExactMatchScorer
from alphadiana.scorer.llm_judge import LLMJudgeScorer
from alphadiana.scorer.registry import ScorerRegistry

_DEFAULT_DATASET = "skylenage-ai/HLE-Verified"
_DEFAULT_REVISION = "0bc83643672d4f68a5f89998617a639d85e7318b"
_JUDGE_SYSTEM = """You grade HLE-Verified answers. Compare the candidate answer with the
reference answer for the supplied question. Accept mathematically or semantically equivalent
answers, but reject incomplete, merely related, or contradictory answers. Return only JSON with
keys \"correct\" (boolean) and \"rationale\" (short string)."""


class HLEJudgeUnavailableError(RuntimeError):
    """The semantic judge exhausted its retries without producing a verdict."""

    error_type = "hle_judge_unavailable"

    def __init__(self, metadata: dict[str, Any]) -> None:
        super().__init__("HLE-Verified semantic judge exhausted its retries")
        self.metadata = dict(metadata)


def _string_list(value: Any, *, field: str) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, (list, tuple)):
        return [str(part).strip() for part in value if str(part).strip()]
    raise ValueError(f"{field} must be a list or comma-separated string")


def _selected_rows(dataset: Any, config: dict) -> list[tuple[int, Any]] | Any:
    dataset_index = config.get("dataset_index")
    dataset_indices = config.get("dataset_indices")
    if dataset_index is not None and dataset_indices is not None:
        raise ValueError(
            "HLE-Verified config may set only one of 'dataset_index' or 'dataset_indices'"
        )
    if dataset_indices is not None:
        if not isinstance(dataset_indices, (list, tuple)):
            raise ValueError("dataset_indices must be a list of raw row indices")
        indices = [int(value) for value in dataset_indices]
        if any(index < 0 or index >= len(dataset) for index in indices):
            raise IndexError(f"dataset_indices contains an index outside [0, {len(dataset)})")
        return [(index, dataset[index]) for index in indices]
    if dataset_index is not None:
        index = int(dataset_index)
        if index < 0 or index >= len(dataset):
            raise IndexError(f"dataset_index={index} out of range [0, {len(dataset)})")
        return [(index, dataset[index])]
    return enumerate(dataset)


def _expanded_row(item: Any) -> dict[str, Any]:
    row = dict(item)
    nested = row.get("json")
    if isinstance(nested, str) and nested.strip():
        try:
            nested = json.loads(nested)
        except json.JSONDecodeError as exc:
            raise ValueError("HLE-Verified row contains invalid JSON payload") from exc
    if isinstance(nested, dict):
        merged = dict(nested)
        merged.update({key: value for key, value in row.items() if key != "json"})
        return merged
    return row


def _image_attachment(value: Any, *, row_id: str) -> dict[str, bytes]:
    if value in (None, ""):
        return {}
    if isinstance(value, dict) and isinstance(value.get("bytes"), bytes):
        value = value["bytes"]
    if isinstance(value, bytes):
        return {"image_1": value, "image_1_mime": b"image/png"}
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return {}
        if text.startswith("data:image") and ";base64," in text:
            header, payload = text.split(",", 1)
            mime = header[5:].split(";", 1)[0]
            try:
                content = base64.b64decode(payload, validate=True)
            except ValueError as exc:
                raise ValueError(f"HLE-Verified row {row_id} has invalid base64 image") from exc
            return {"image_1": content, "image_1_mime": mime.encode("ascii")}
        raise ValueError(
            f"HLE-Verified row {row_id} uses an unsupported image reference; "
            "use an embedded data URL or decoded image"
        )
    try:
        from PIL import Image

        if isinstance(value, Image.Image):
            output = io.BytesIO()
            value.save(output, format="PNG")
            return {"image_1": output.getvalue(), "image_1_mime": b"image/png"}
    except ImportError:
        pass
    raise TypeError(f"HLE-Verified row {row_id} has unsupported image type {type(value).__name__}")


class HLEVerifiedBenchmark(Benchmark):
    """Load the audited HLE snapshot without exposing answers to the target agent."""

    name = "hle_verified"

    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        dataset_path = str(config.get("dataset", _DEFAULT_DATASET)).strip()
        local_path = Path(dataset_path).expanduser()
        local_source = local_path.is_dir() or local_path.is_file()
        if local_source:
            dataset_path = str(local_path)
            revision = None
        else:
            default_revision = (
                _DEFAULT_REVISION
                if dataset_path in {_DEFAULT_DATASET, "skylenage/HLE-Verified"}
                else None
            )
            requested_revision = config.get("revision", default_revision)
            revision = str(requested_revision).strip() if requested_revision else None
        split = str(config.get("split", "train")).strip()
        data_config = config.get("data_config")
        streaming = bool(config.get("streaming", False))
        max_tasks = config.get("max_tasks")
        if max_tasks is not None:
            max_tasks = int(max_tasks)
            if max_tasks < 0:
                raise ValueError("max_tasks must be non-negative")
            if max_tasks == 0:
                return []
        verified_classes = _string_list(config.get("verified_classes"), field="verified_classes")
        answer_types = _string_list(config.get("answer_types"), field="answer_types")
        categories = _string_list(config.get("categories"), field="categories")
        if streaming and (
            config.get("dataset_index") is not None or config.get("dataset_indices") is not None
        ):
            raise ValueError("HLE-Verified raw row selection requires streaming=false")

        dataset = load_dataset_with_retry(
            dataset_path,
            data_config,
            split=split,
            revision=revision,
            streaming=streaming,
        )
        source_metadata = {"source": dataset_path, "revision": revision, "split": split}
        if local_source:
            source_metadata["source_kind"] = "local"
            fingerprint = getattr(dataset, "_fingerprint", None)
            if isinstance(fingerprint, str) and fingerprint:
                source_metadata["dataset_fingerprint"] = fingerprint
        tasks: list[BenchmarkTask] = []
        seen_ids: set[str] = set()
        for index, raw_item in _selected_rows(dataset, config):
            item = _expanded_row(raw_item)
            verified_class = str(item.get("Verified_Classes", ""))
            answer_type = str(item.get("answer_type", ""))
            category = str(item.get("category", ""))
            if verified_classes is not None and verified_class not in verified_classes:
                continue
            if answer_types is not None and answer_type not in answer_types:
                continue
            if categories is not None and category not in categories:
                continue

            item_id = str(item.get("id", index)).strip()
            safe_id = re.sub(r"[^A-Za-z0-9_.-]", "-", item_id).strip("-.") or str(index)
            task_id = f"hle_verified_{safe_id}"
            if task_id in seen_ids:
                raise ValueError(f"HLE-Verified dataset contains duplicate task id {task_id!r}")
            seen_ids.add(task_id)
            question = item.get("question")
            answer = item.get("answer")
            if not isinstance(question, str) or not question.strip():
                raise ValueError(f"HLE-Verified row {item_id} has no question")
            if answer is None or not str(answer).strip():
                raise ValueError(f"HLE-Verified row {item_id} has no answer")
            tasks.append(
                BenchmarkTask(
                    task_id=task_id,
                    problem=question,
                    ground_truth=str(answer),
                    metadata={
                        **source_metadata,
                        "dataset_index": index,
                        "item_id": item_id,
                        "answer_type": answer_type,
                        "category": category,
                        "verified_class": verified_class,
                    },
                    attachments=_image_attachment(item.get("image"), row_id=item_id),
                )
            )
            if max_tasks is not None and len(tasks) >= max_tasks:
                break
        return tasks

    def public_task(self, task: BenchmarkTask) -> BenchmarkTask:
        return public_text_task(task)

    def default_scorer(self) -> str:
        return "hle_verified"


class HLEVerifiedScorer(Scorer):
    """Deterministic MCQ grading plus protected LLM semantic grading."""

    def __init__(self) -> None:
        self._api_key = ""
        self._api_base = "https://api.openai.com/v1"
        self._judge_model = "gpt-5-mini"
        self._timeout = 60.0
        self._semantic_scorer = LLMJudgeScorer()

    @property
    def name(self) -> str:
        return "hle_verified"

    def setup(self, config: dict) -> None:
        self._api_key = str(config.get("api_key", ""))
        self._api_base = str(config.get("api_base", self._api_base)).rstrip("/")
        self._judge_model = str(config.get("judge_model", self._judge_model))
        self._timeout = float(config.get("timeout", self._timeout))

    def _judge(self, task: Any, predicted: str) -> ScoreResult:
        if not self._api_key:
            raise RuntimeError(
                "HLE-Verified semantic grading requires scorer_credential_env={'api_key': ...}"
            )
        self._semantic_scorer.setup(
            {
                "api_key": self._api_key,
                "api_base": self._api_base,
                "judge_model": self._judge_model,
                "timeout": self._timeout,
            }
        )

        context = json.dumps(
            {
                "answer_type": task.metadata.get("answer_type", "exactMatch"),
                "category": task.metadata.get("category", ""),
                "question": task.problem,
            },
            ensure_ascii=False,
        )
        judge_task = BenchmarkTask(
            f"{task.task_id}_semantic_judge",
            f"{_JUDGE_SYSTEM}\n\nHLE task context:\n{context}",
            str(task.ground_truth),
            {},
        )
        return self._semantic_scorer.score(
            judge_task,
            SimpleNamespace(answer=predicted),
        )

    def score(self, task: Any, response: Any) -> ScoreResult:
        predicted = None if response.answer is None else str(response.answer)
        expected = str(task.ground_truth)
        if not predicted or not predicted.strip():
            return ScoreResult(False, 0.0, expected, predicted, "No answer was produced")

        answer_type = str(task.metadata.get("answer_type", ""))
        exact_result = ExactMatchScorer().score(task, response)
        if answer_type == "multipleChoice":
            return exact_result
        if exact_result.correct:
            return exact_result
        judge_result = self._judge(task, predicted)
        if judge_result.metadata.get("error"):
            judge_metadata = dict(judge_result.metadata)
            response_metadata = dict(getattr(response, "metadata", None) or {})
            response_metadata["hle_judge"] = {
                "valid_evaluation": False,
                **judge_metadata,
            }
            response.metadata = response_metadata
            error = HLEJudgeUnavailableError(judge_metadata)
            error.partial_response = response
            raise error
        return ScoreResult(
            judge_result.correct,
            judge_result.score,
            expected,
            predicted,
            judge_result.rationale,
            metadata={"grading_method": "llm_judge", "valid_evaluation": True},
        )


BenchmarkRegistry.register("hle_verified", HLEVerifiedBenchmark)
ScorerRegistry.register("hle_verified", HLEVerifiedScorer)
