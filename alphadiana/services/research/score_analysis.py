"""Offline typed score comparison and protected fixed-manifest calibration."""

from __future__ import annotations

import json
import math
from collections import Counter

from alphadiana.measurement.calibration import CalibrationManifest
from alphadiana.measurement.contracts import JudgmentRequest
from alphadiana.results.review import contracts
from alphadiana.results.review.storage import WorkspaceStore


class ScoreAnalysis(WorkspaceStore):
    def _scores(self, db, identities):
        if (
            not isinstance(identities, list)
            or len(identities) > 1000
            or len(set(identities)) != len(identities)
        ):
            raise ValueError("select at most 1000 unique saved score identities")
        return [
            self._object(db, "evaluation", identity)["content"]
            for identity in identities
        ]

    def compare_scores(self, *, left, right):
        with self._read() as db:
            a, b = self._scores(db, left), self._scores(db, right)
        scales = {(s["rubric_id"], s["dimension"], s["input_scope"]) for s in a + b}
        if len(scales) != 1:
            raise ValueError(
                "score comparison requires one exact rubric, dimension and input scope"
            )

        def indexed(scores):
            result = {}
            for score in scores:
                parent = contracts.digest(score["source"])
                if parent in result:
                    raise ValueError("score selection repeats a parent observation")
                result[parent] = score
            return result

        a, b = indexed(a), indexed(b)
        pairs = [
            (a[k], b[k])
            for k in sorted(a.keys() & b.keys())
            if a[k]["score"]["state"] == b[k]["score"]["state"] == "present"
        ]
        pairs = [(x, y) for x, y in pairs if x["request_digest"] == y["request_digest"]]
        values = [(x["score"]["value"], y["score"]["value"]) for x, y in pairs]
        result = {
            "schema": "diana.score-comparison.v1",
            "state": "complete"
            if values and len(values) == len(a.keys() | b.keys())
            else "partial"
            if values
            else "no_data",
            "matched": len(values),
            "unmatched_left": len(a) - len(values),
            "unmatched_right": len(b) - len(values),
            "scales": [list(s) for s in scales],
            "agreement": sum(x == y for x, y in values) / len(values)
            if values
            else None,
            "sources": [x["source"] for x, _ in pairs],
            "authority": "saved_ancillary_scores",
        }
        if values and all(
            type(x) in {int, float} and type(y) in {int, float} for x, y in values
        ):
            n = len(values)
            mx = sum(x for x, _ in values) / n
            my = sum(y for _, y in values) / n
            denominator = math.sqrt(
                sum((x - mx) ** 2 for x, _ in values)
                * sum((y - my) ** 2 for _, y in values)
            )
            result.update(
                mean_absolute_error=sum(abs(x - y) for x, y in values) / n,
                pearson=sum((x - mx) * (y - my) for x, y in values) / denominator
                if denominator
                else None,
                correlation_state="defined"
                if denominator
                else "undefined_zero_variance",
            )
        else:
            result["confusion"] = [
                {"left": json.loads(x), "right": json.loads(y), "count": count}
                for (x, y), count in Counter(
                    (contracts.canonical(x), contracts.canonical(y)) for x, y in values
                ).items()
            ]
        return result

    def calibration_report(self, *, calibration_id, score_ids):
        with self._read() as db:
            manifest = CalibrationManifest.from_dict(
                self._object(db, "calibration", calibration_id)["content"]
            )
            scores = self._scores(db, score_ids)
        selected = {s.sample_id: s for s in manifest.calibration}
        seen, pairs, failures = set(), [], []
        for score in scores:
            request = JudgmentRequest.from_dict(score["request"])
            label = selected.get(request.sample_id)
            if (
                label is None
                or request.sample_id in seen
                or request.item_id != label.item_id
                or score["request_digest"] != label.request_digest
                or request.dataset_revision != manifest.dataset_revision
                or request.scope != "calibration"
            ):
                raise ValueError(
                    "score differs from the fixed calibration item/request/split"
                )
            seen.add(request.sample_id)
            if score["score"]["state"] != "present":
                failures.append(request.sample_id)
                continue
            predicted = score["score"]["value"]
            if type(predicted) is not bool:
                raise ValueError("correctness calibration requires a boolean dimension")
            pairs.append((label.ground_truth_correct, predicted))
        confusion = [
            {
                "label": label,
                "prediction": predicted,
                "count": sum(a == label and b == predicted for a, b in pairs),
            }
            for label in (False, True)
            for predicted in (False, True)
        ]
        return {
            "schema": "diana.calibration-report.v1",
            "manifest_digest": manifest.digest,
            "split": "calibration",
            "expected": len(selected),
            "observed": len(seen),
            "valid": len(pairs),
            "failed": failures,
            "coverage": len(pairs) / len(selected),
            "agreement": sum(a == b for a, b in pairs) / len(pairs) if pairs else None,
            "confusion": confusion,
            "holdout_executed": False,
            "state": "complete"
            if len(pairs) == len(selected)
            else "partial"
            if pairs
            else "no_data",
        }
