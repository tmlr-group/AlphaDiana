"""Carry the native layout position between fresh Fast5×50 Direct VLA episodes."""

from __future__ import annotations

from threading import Lock


class OfficialLayoutStreams:
    def __init__(self):
        self._next = {}
        self._lock = Lock()

    @staticmethod
    def _key(expected):
        case = expected["case"]
        return expected["panel_sha256"], case["runtime_task"], case["eval_seed"]

    def begin(self, expected: dict) -> int:
        """Reserve the next nominal rollout, starting at the last verified cursor."""
        key = self._key(expected)
        with self._lock:
            pending = self._next.get(key, (0, 0))
            if pending is None or pending[0] != expected["case"]["layout_id"]:
                raise ValueError(
                    "Official layouts require the preceding rollout's verified reset"
                )
            self._next[key] = None
            return pending[1]

    def advance(self, expected: dict, cursor: int, evidence: dict) -> int:
        case = expected["case"]
        try:
            metadata = evidence["reset"]["info"]["native_reset"]["metadata"]
            identity = metadata["evaluation_case"]
            selected = metadata["layout_id"]
            valid = (
                type(selected) is int
                and selected >= cursor
                and metadata["layout_selection"] == "native_harness"
                and metadata["eval_seed"] == case["eval_seed"]
                and metadata["rollout_index"] == case["rollout_index"]
                and identity["panel_sha256"] == expected["panel_sha256"]
                and identity["case_id"] == case["case_id"]
                and identity["runtime_task"] == case["runtime_task"]
                and identity["layout_id"] == identity["reset_seed"] == selected
            )
        except (KeyError, TypeError) as exc:
            raise ValueError("Missing official native reset identity") from exc
        if not valid:
            raise ValueError(
                "Official native reset differs from the admitted layout stream"
            )
        with self._lock:
            self._next[self._key(expected)] = (case["layout_id"] + 1, selected + 1)
        return selected


def apply_official_cursor(mapping: dict, case: dict, cursor: int) -> None:
    if type(cursor) is not int or cursor < case["layout_id"]:
        raise ValueError("Invalid official layout cursor")
    options = mapping["environment"]["options"]["backend"]["options"]
    command = list(options["worker_command"])
    flag = "--resume-layout-cursor"
    if flag in command:
        # Previously generated per-case recipes included their nominal cursor.
        index = command.index(flag)
        if command.count(flag) != 1 or command[index + 1 : index + 2] != [
            str(case["layout_id"])
        ]:
            raise ValueError("Unexpected cursor in the official-loop recipe")
        del command[index : index + 2]
    if cursor:
        command.extend([flag, str(cursor)])
    options["worker_command"] = command
