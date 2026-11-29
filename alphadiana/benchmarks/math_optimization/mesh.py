"""Non-obtuse geometry, adapted from AlphaApollo 9d9fc055 (Apache-2.0).

No Apollo runtime dependency. See NOTICE.md for source attribution.
"""

from __future__ import annotations
import math
from dataclasses import dataclass
from functools import cache
import numpy as np
from scipy.spatial import ConvexHull, Delaunay, QhullError

_WARP_AMPLITUDE = 0.16
_LOCAL_JITTER = 0.14
_OUTPUT_POINT_FACTOR = 3
Point = tuple[float, float]
Triangle = tuple[int, int, int]


class MeshDataError(ValueError):
    """An instance or optimizer output violates the demo contract."""


@dataclass(frozen=True, slots=True)
class MeshCase:
    id: str
    point_count: int
    seed: int
    scaffold_shape: tuple[int, int]

    @property
    def output_point_limit(self) -> int:
        """Runtime guard, not a target or per-run optimization budget."""

        return _OUTPUT_POINT_FACTOR * self.point_count


@dataclass(frozen=True, slots=True)
class MeshGeometry:
    """Public damaged mesh plus a private proof that it can be repaired."""

    fixed_points: tuple[Point, ...]
    domain_polygon: tuple[Point, ...]
    completion_certificate: tuple[Point, ...]


@cache
def generate_geometry(case: MeshCase) -> MeshGeometry:
    """Remove random interior nodes from a warped, locally irregular mesh."""

    rng = np.random.default_rng(case.seed)
    rows, columns = case.scaffold_shape
    row_height = math.sqrt(3.0) / 2.0
    phases = rng.uniform(0.0, 2.0 * math.pi, size=4)
    raw_points: list[Point] = []
    lattice_locations: list[tuple[int, int]] = []
    for row in range(rows):
        v = row / (rows - 1)
        for column in range(columns):
            u = column / (columns - 1)
            envelope = math.sin(math.pi * u) * math.sin(math.pi * v)
            warp_x = (
                _WARP_AMPLITUDE
                * envelope
                * (
                    0.65 * math.sin(2.0 * math.pi * u + phases[0])
                    + 0.45 * math.sin(3.0 * math.pi * v + phases[1])
                )
            )
            warp_y = (
                _WARP_AMPLITUDE
                * envelope
                * (
                    0.65 * math.sin(2.0 * math.pi * v + phases[2])
                    + 0.45 * math.sin(3.0 * math.pi * u + phases[3])
                )
            )
            if envelope:
                warp_x += float(rng.uniform(-_LOCAL_JITTER, _LOCAL_JITTER)) * envelope
                warp_y += float(rng.uniform(-_LOCAL_JITTER, _LOCAL_JITTER)) * envelope
            raw_points.append((column + 0.5 * row + warp_x, row_height * row + warp_y))
            lattice_locations.append((row, column))

    raw = np.asarray(raw_points, dtype=np.float64)
    center = (np.min(raw, axis=0) + np.max(raw, axis=0)) / 2.0
    scale = 0.88 / float(np.max(np.ptp(raw, axis=0)))
    transformed = (raw - center) * scale + 0.5
    all_points = tuple((float(point[0]), float(point[1])) for point in transformed)

    missing_count = len(all_points) - case.point_count
    repair_pool: list[int] = []
    for index, (row, column) in enumerate(lattice_locations):
        if 0 < row < rows - 1 and 0 < column < columns - 1:
            repair_pool.append(index)
    rng.shuffle(repair_pool)
    if len(repair_pool) < missing_count:
        raise MeshDataError(f"{case.id} cannot place enough interior defects")
    missing_indices = set(repair_pool[:missing_count])
    fixed = [
        point for index, point in enumerate(all_points) if index not in missing_indices
    ]
    completion = [all_points[index] for index in repair_pool[:missing_count]]
    coordinates = np.asarray(fixed, dtype=np.float64)
    hull = ConvexHull(coordinates)
    domain = tuple(fixed[int(index)] for index in hull.vertices)
    return MeshGeometry(tuple(fixed), domain, tuple(completion))


def _angles(points: np.ndarray, triangle: Triangle) -> tuple[float, float, float]:
    values: list[float] = []
    for vertex in range(3):
        origin = points[triangle[vertex]]
        left = points[triangle[(vertex + 1) % 3]] - origin
        right = points[triangle[(vertex + 2) % 3]] - origin
        denominator = float(np.linalg.norm(left) * np.linalg.norm(right))
        if denominator <= 1e-15:
            raise MeshDataError("triangulation contains a degenerate edge")
        cosine = float(np.clip(np.dot(left, right) / denominator, -1.0, 1.0))
        values.append(math.degrees(math.acos(cosine)))
    return values[0], values[1], values[2]


def measure(case: dict, submission: dict) -> tuple[dict, bool]:
    """Rebuild Delaunay and measure all triangles; never trust candidate metrics."""
    if not isinstance(submission, dict) or set(submission) != {"added_points"}:
        raise ValueError("submission must contain only added_points")
    added = submission["added_points"]
    if not isinstance(added, list) or len(added) > case["output_point_limit"]:
        raise ValueError("added_points exceeds the fixed limit or is not a list")
    for point in added:
        if (
            not isinstance(point, list)
            or len(point) != 2
            or any(type(x) not in (int, float) or not math.isfinite(x) for x in point)
        ):
            raise ValueError("each added point must contain two finite numbers")
    fixed = np.asarray(case["fixed_points"], dtype=float)
    extra = np.asarray(added, dtype=float).reshape(-1, 2)
    points = np.concatenate((fixed, extra))
    # Reject near duplicates as well as exact duplicates; silently omitted points
    # must not allow a candidate to change the intended geometric problem.
    from scipy.spatial import cKDTree

    if len(points) > 1 and cKDTree(points).query_pairs(1e-10):
        raise ValueError("duplicate or near-duplicate points")
    hull = ConvexHull(fixed)
    if len(extra) and np.any(
        extra @ hull.equations[:, :2].T + hull.equations[:, 2] > 1e-10
    ):
        raise ValueError("added points must lie in the original convex hull")
    # Canonical ordering prevents insertion-order-dependent Qhull tie breaking.
    points = points[np.lexsort((points[:, 1], points[:, 0]))]
    try:
        triangulation = Delaunay(points)
    except QhullError as exc:
        raise ValueError("Delaunay triangulation failed") from exc
    if len(np.unique(triangulation.simplices)) != len(points):
        raise ValueError("triangulation omitted input points")
    maxima = np.array(
        [max(_angles(points, triangle)) for triangle in triangulation.simplices]
    )
    obtuse = maxima > 90.0 + 1e-8
    metrics = {
        "obtuse_triangles": int(obtuse.sum()),
        "total_angle_excess_degrees": float(np.maximum(maxima[obtuse] - 90.0, 0).sum()),
        "max_angle_degrees": float(maxima.max()),
        "added_points": len(added),
    }
    return metrics, metrics["obtuse_triangles"] == 0
