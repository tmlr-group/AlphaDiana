"""Finite JSON values for the concrete EvoX candidate RPC interfaces.

This file is copied verbatim into the candidate sandbox. No pickle, object
constructor name, executable source or import path is accepted from its output.
"""

from __future__ import annotations

import math
from types import SimpleNamespace

_ARRAY_DTYPES = {
    "bool",
    "int8",
    "int16",
    "int32",
    "int64",
    "uint8",
    "uint16",
    "uint32",
    "uint64",
    "float16",
    "float32",
    "float64",
}
_MODEL_FIELDS = ("model_name", "model_size", "req_rate", "slo", "cur_gpu_id")


class WireError(ValueError):
    """The peer returned a value outside the fixed data-only protocol."""


class BroadcastRecord:
    """The four fields consumed by the unmodified Cloudcast verifier."""

    def __init__(self, src, dsts, num_partitions, paths):
        self.src, self.dsts = src, dsts
        self.num_partitions, self.paths = num_partitions, paths

    def set_num_partitions(self, count):
        self.num_partitions = count


class Codec:
    def __init__(self):
        self.models = {}
        self.model_ids = {}

    def encode(self, value, depth=0):
        if depth > 64:
            raise WireError("RPC value exceeds nesting bound")

        def encode(item):
            return self.encode(item, depth + 1)

        if value is None or type(value) in (bool, str, int):
            return value
        if type(value) is float:
            if math.isfinite(value):
                return value
            return {
                "kind": "float",
                "value": "nan" if math.isnan(value) else str(value),
            }
        if isinstance(value, tuple):
            return {"kind": "tuple", "items": [encode(item) for item in value]}
        if isinstance(value, list):
            return [encode(item) for item in value]
        if isinstance(value, dict):
            return {
                "kind": "mapping",
                "items": [[encode(k), encode(v)] for k, v in value.items()],
            }
        if id(value) in self.model_ids:
            return {"kind": "model_ref", "id": self.model_ids[id(value)]}
        module = type(value).__module__.split(".")[0]
        if module == "numpy":
            import numpy as np

            if isinstance(value, np.generic):
                return encode(value.item())
            if isinstance(value, np.ndarray) and str(value.dtype) in _ARRAY_DTYPES:
                return {
                    "kind": "ndarray",
                    "dtype": str(value.dtype),
                    "data": encode(value.tolist()),
                }
        if module == "torch":
            import torch

            if isinstance(value, torch.Tensor):
                dtype = str(value.dtype).removeprefix("torch.")
                if dtype in _ARRAY_DTYPES:
                    return {
                        "kind": "tensor",
                        "dtype": dtype,
                        "data": encode(value.detach().cpu().tolist()),
                    }
        if module == "pandas":
            import pandas as pd

            if isinstance(value, pd.DataFrame):
                return {
                    "kind": "dataframe",
                    "columns": encode(value.columns.tolist()),
                    "index": encode(value.index.tolist()),
                    "data": encode(value.values.tolist()),
                    "dtypes": [str(dtype) for dtype in value.dtypes],
                }
        if module == "networkx":
            import networkx as nx

            if isinstance(value, nx.Graph) and not value.is_multigraph():
                return {
                    "kind": "graph",
                    "directed": value.is_directed(),
                    "attrs": encode(value.graph),
                    "nodes": encode(list(value.nodes(data=True))),
                    "edges": encode(list(value.edges(data=True))),
                }
        if type(value).__name__ == "Model" and all(
            hasattr(value, key) for key in _MODEL_FIELDS
        ):
            token = str(len(self.models))
            self.models[token], self.model_ids[id(value)] = value, token
            return {
                "kind": "model",
                "id": token,
                "fields": {key: encode(getattr(value, key)) for key in _MODEL_FIELDS},
            }
        if all(
            hasattr(value, key) for key in ("src", "dsts", "num_partitions", "paths")
        ):
            return {
                "kind": "broadcast",
                "fields": {
                    key: encode(getattr(value, key))
                    for key in ("src", "dsts", "num_partitions", "paths")
                },
            }
        raise WireError(f"Unsupported RPC data type: {type(value).__name__}")

    def decode(self, value, depth=0):
        if depth > 64:
            raise WireError("RPC value exceeds nesting bound")

        def decode(item):
            return self.decode(item, depth + 1)

        if value is None or type(value) in (bool, str, int):
            return value
        if type(value) is float and math.isfinite(value):
            return value
        if isinstance(value, list):
            return [decode(item) for item in value]
        if not isinstance(value, dict) or not isinstance(value.get("kind"), str):
            raise WireError("Malformed typed RPC value")
        kind = value["kind"]
        if kind == "float" and set(value) == {"kind", "value"}:
            if value["value"] in {"nan", "inf", "-inf"}:
                return float(value["value"])
        if kind in {"tuple", "mapping"} and set(value) == {"kind", "items"}:
            if not isinstance(value["items"], list):
                raise WireError("RPC collection requires an item list")
            if kind == "tuple":
                return tuple(decode(item) for item in value["items"])
            result = {}
            for pair in value["items"]:
                if not isinstance(pair, list) or len(pair) != 2:
                    raise WireError("RPC mapping requires key/value pairs")
                key, item = decode(pair[0]), decode(pair[1])
                if type(key) not in (str, int, float, bool, tuple) or key in result:
                    raise WireError("RPC mapping key is unsupported or duplicated")
                result[key] = item
            return result
        if kind in {"ndarray", "tensor"} and set(value) == {"kind", "dtype", "data"}:
            if value["dtype"] not in _ARRAY_DTYPES:
                raise WireError("RPC array dtype is not allowlisted")
            data = decode(value["data"])
            if kind == "ndarray":
                import numpy as np

                return np.asarray(data, dtype=value["dtype"])
            import torch

            return torch.tensor(
                data, dtype=getattr(torch, value["dtype"]), device="cpu"
            )
        if kind == "dataframe" and set(value) == {
            "kind",
            "columns",
            "index",
            "data",
            "dtypes",
        }:
            import pandas as pd

            frame = pd.DataFrame(
                decode(value["data"]),
                columns=decode(value["columns"]),
                index=decode(value["index"]),
            )
            if not isinstance(value["dtypes"], list) or len(value["dtypes"]) != len(
                frame.columns
            ):
                raise WireError("RPC dataframe dtype count differs from columns")
            for index, dtype in enumerate(value["dtypes"]):
                if dtype not in _ARRAY_DTYPES | {"object", "string", "str"}:
                    raise WireError("RPC dataframe dtype is not allowlisted")
                frame[frame.columns[index]] = frame.iloc[:, index].astype(dtype)
            return frame
        if kind == "graph" and set(value) == {
            "kind",
            "directed",
            "attrs",
            "nodes",
            "edges",
        }:
            import networkx as nx

            if type(value["directed"]) is not bool:
                raise WireError("RPC graph direction must be boolean")
            graph = nx.DiGraph() if value["directed"] else nx.Graph()
            graph.graph.update(decode(value["attrs"]))
            graph.add_nodes_from(decode(value["nodes"]))
            graph.add_edges_from(decode(value["edges"]))
            return graph
        if kind == "model" and set(value) == {"kind", "id", "fields"}:
            token, fields = value["id"], value["fields"]
            if (
                not isinstance(token, str)
                or not isinstance(fields, dict)
                or set(fields) != set(_MODEL_FIELDS)
            ):
                raise WireError("RPC Model fields differ from its public contract")
            if token in self.models:
                raise WireError("RPC Model identity is duplicated")
            model = SimpleNamespace(
                **{key: decode(item) for key, item in fields.items()}
            )
            self.models[token], self.model_ids[id(model)] = model, token
            return model
        if kind == "model_ref" and set(value) == {"kind", "id"}:
            if isinstance(value["id"], str) and value["id"] in self.models:
                return self.models[value["id"]]
            raise WireError("RPC Model reference is not an input object")
        if kind == "broadcast" and set(value) == {"kind", "fields"}:
            fields = value["fields"]
            if isinstance(fields, dict) and set(fields) == {
                "src",
                "dsts",
                "num_partitions",
                "paths",
            }:
                return BroadcastRecord(
                    **{key: decode(item) for key, item in fields.items()}
                )
        raise WireError("Unsupported or malformed typed RPC value")


def dispatch(candidate_module, request):
    """Called only inside the untrusted candidate process by the native runner."""
    if not isinstance(request, dict) or set(request) != {"function", "args", "kwargs"}:
        raise WireError("Candidate RPC requires function, args and kwargs")
    path = request["function"]
    if not isinstance(path, str) or any(
        not part.isidentifier() or part.startswith("_") for part in path.split(".")
    ):
        raise WireError("Candidate RPC function must be a public name")
    codec = Codec()
    args, kwargs = codec.decode(request["args"]), codec.decode(request["kwargs"])
    if not isinstance(args, tuple) or not isinstance(kwargs, dict):
        raise WireError("Candidate RPC arguments have the wrong shape")
    parts = path.split(".")
    if len(parts) == 1:
        function = getattr(candidate_module, path)
    elif parts == ["Evolved", "reorder"]:
        function = candidate_module.Evolved().reorder
    else:
        raise WireError("Candidate RPC class method is not allowlisted")
    return codec.encode(function(*args, **kwargs))
