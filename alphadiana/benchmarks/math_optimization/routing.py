"""Warehouse MAPF generator adapted from AlphaApollo 9d9fc055 (Apache-2.0).

The evaluator replays collisions without blocking robot motion.
"""

from __future__ import annotations
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass

Cell = tuple[int, int]
MOVES = {"U": (0, -1), "D": (0, 1), "L": (-1, 0), "R": (1, 0), "W": (0, 0)}
GENERATOR_VERSION = "warehouse-aisles-lcg-v1"


@dataclass(frozen=True, slots=True)
class GridCase:
    id: str
    width: int
    height: int
    agent_count: int
    seed: int
    max_steps: int


@dataclass(frozen=True, slots=True)
class Agent:
    start: Cell
    goal: Cell


@dataclass(frozen=True, slots=True)
class WarehouseInstance:
    case: GridCase
    obstacles: frozenset[Cell]
    agents: tuple[Agent, ...]


def _lcg(seed: int) -> Iterator[float]:
    state = seed & 0xFFFFFFFF
    while True:
        state = (1664525 * state + 1013904223) & 0xFFFFFFFF
        yield state / 4294967296.0


def _shuffle(values: list[Cell], random_values: Iterator[float]) -> None:
    for index in range(len(values) - 1, 0, -1):
        swap_index = int(next(random_values) * (index + 1))
        values[index], values[swap_index] = values[swap_index], values[index]


def _warehouse_obstacles(case: GridCase) -> frozenset[Cell]:
    spacing = 5 + case.seed % 2
    cross_spacing = 9 + (case.seed // 3) % 4
    x_offset = 3 + (case.seed // 11) % spacing
    y_offset = (case.seed // 17) % cross_spacing
    obstacles: set[Cell] = set()
    for shelf_x in range(x_offset, case.width - 3, spacing):
        for x in (shelf_x, shelf_x + 1):
            if x >= case.width - 2:
                continue
            for y in range(2, case.height - 2):
                cross_position = (y - y_offset) % cross_spacing
                if cross_position in {0, 1}:
                    continue
                obstacles.add((x, y))
    return frozenset(obstacles)


def _reachable_cells(case: GridCase, obstacles: frozenset[Cell]) -> frozenset[Cell]:
    free = {
        (x, y)
        for y in range(case.height)
        for x in range(case.width)
        if (x, y) not in obstacles
    }
    start = next(iter(free))
    reached = {start}
    frontier = [start]
    while frontier:
        x, y = frontier.pop()
        for delta_x, delta_y in MOVES.values():
            neighbor = x + delta_x, y + delta_y
            if (
                0 <= neighbor[0] < case.width
                and 0 <= neighbor[1] < case.height
                and neighbor in free
                and neighbor not in reached
            ):
                reached.add(neighbor)
                frontier.append(neighbor)
    return frozenset(reached)


def generate_instance(case: GridCase) -> WarehouseInstance:
    """Generate one deterministic, connected, bidirectional warehouse flow."""

    random_values = _lcg(case.seed)
    obstacles = _warehouse_obstacles(case)
    reachable = _reachable_cells(case, obstacles)
    free_count = case.width * case.height - len(obstacles)
    if len(reachable) != free_count:
        raise RuntimeError(
            f"generator {GENERATOR_VERSION} produced a disconnected grid"
        )

    left_limit = case.width // 3
    right_limit = case.width - 1 - left_limit
    left = sorted(cell for cell in reachable if cell[0] <= left_limit)
    right = sorted(cell for cell in reachable if cell[0] >= right_limit)
    _shuffle(left, random_values)
    _shuffle(right, random_values)
    if len(left) < case.agent_count or len(right) < case.agent_count:
        raise RuntimeError(
            f"generator {GENERATOR_VERSION} lacks endpoint capacity for {case.id}"
        )

    left_to_right = (case.agent_count + 1) // 2
    right_to_left = case.agent_count - left_to_right
    left_starts = left[:left_to_right]
    left_goals = left[left_to_right : left_to_right + right_to_left]
    right_starts = right[:right_to_left]
    right_goals = right[right_to_left : right_to_left + left_to_right]
    _shuffle(left_goals, random_values)
    _shuffle(right_goals, random_values)
    agents = tuple(
        Agent(start=start, goal=goal)
        for start, goal in zip(
            left_starts + right_starts,
            right_goals + left_goals,
            strict=True,
        )
    )
    starts = {agent.start for agent in agents}
    goals = {agent.goal for agent in agents}
    if len(agents) != case.agent_count or len(starts) != len(agents):
        raise RuntimeError(f"generator {GENERATOR_VERSION} produced duplicate starts")
    if len(goals) != len(agents) or starts.intersection(goals):
        raise RuntimeError(
            f"generator {GENERATOR_VERSION} produced overlapping endpoints"
        )
    return WarehouseInstance(case=case, obstacles=obstacles, agents=agents)


def measure(case: dict, submission: dict) -> tuple[dict, bool]:
    """Count pair-time conflicts over the fixed horizon, including goal waits."""
    if not isinstance(submission, dict) or set(submission) != {"paths"}:
        raise ValueError("submission must contain only paths")
    paths = submission["paths"]
    agents = case["agents"]
    horizon = case["max_steps"]
    if not isinstance(paths, list) or len(paths) != len(agents):
        raise ValueError("one path string is required per robot")
    if any(
        not isinstance(p, str) or len(p) > horizon or set(p) - MOVES.keys()
        for p in paths
    ):
        raise ValueError("paths must use U/D/L/R/W and respect max_steps")
    positions = [tuple(a["start"]) for a in agents]
    goals = [tuple(a["goal"]) for a in agents]
    obstacles = {tuple(c) for c in case["obstacles"]}
    last_non_goal = [-1 if p == g else 0 for p, g in zip(positions, goals)]
    vertex = swaps = 0
    involved: set[int] = set()
    for t in range(1, horizon + 1):
        current = []
        occupants: dict[Cell, list[int]] = defaultdict(list)
        movements: dict[tuple[Cell, Cell], list[int]] = defaultdict(list)
        for i, (x, y) in enumerate(positions):
            dx, dy = MOVES[paths[i][t - 1] if t <= len(paths[i]) else "W"]
            dest = (x + dx, y + dy)
            if (
                not (0 <= dest[0] < case["width"] and 0 <= dest[1] < case["height"])
                or dest in obstacles
            ):
                raise ValueError(f"robot {i} makes an illegal move at step {t}")
            current.append(dest)
            occupants[dest].append(i)
            if dest != positions[i]:
                movements[(positions[i], dest)].append(i)
            if dest != goals[i]:
                last_non_goal[i] = t
        for robots in occupants.values():
            if len(robots) > 1:
                vertex += len(robots) * (len(robots) - 1) // 2
                involved.update(robots)
        for (a, b), robots in movements.items():
            reverse = movements.get((b, a), [])
            if a < b and reverse:
                swaps += len(robots) * len(reverse)
                involved.update(robots)
                involved.update(reverse)
        positions = current
    unfinished = sum(p != g for p, g in zip(positions, goals))
    if unfinished:
        raise ValueError(f"{unfinished} robots did not reach their goals")
    arrivals = [t + 1 for t in last_non_goal]
    metrics = {
        "vertex_conflicts": vertex,
        "edge_swaps": swaps,
        "conflicting_robots": len(involved),
        "makespan": max(arrivals, default=0),
        "total_arrival_time": sum(arrivals),
    }
    return metrics, vertex == 0 and swaps == 0
