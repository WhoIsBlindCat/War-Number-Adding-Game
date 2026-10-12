from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from enum import Enum
from typing import Callable
import argparse
import tracemalloc

from game import State, WIN_LIFE, initial_state, is_terminal
from graph_build import ProgressReporter, build_graph, decode_state, encode_state


AnalysisProgress = Callable[[str, int, int, str], None]


class Outcome(Enum):
    """表示一个 canonical state 中 player0 的博弈结果。"""

    WIN = "WIN"
    LOSE = "LOSE"
    DRAW = "DRAW"
    UNKNOWN_FRONTIER = "UNKNOWN_FRONTIER"


@dataclass
class SolverStats:
    """保存一次 Win/Lose/Draw 分析的统计信息。"""

    graph_nodes: int
    total_states_seen: int
    frontier_states: int
    iterations: int
    changed_states: int
    graph_is_closed: bool
    counts: Counter[Outcome]
    initial_result: Outcome


def terminal_outcome(state: State) -> Outcome | None:
    """如果 state 是终局，返回 canonical player0 的胜负结果。"""

    if not is_terminal(state):
        return None

    p0, p1 = state.players
    p0_wins = p1.life <= 0 or p0.life >= WIN_LIFE
    p1_wins = p0.life <= 0 or p1.life >= WIN_LIFE

    if p0_wins and not p1_wins:
        return Outcome.WIN
    if p1_wins and not p0_wins:
        return Outcome.LOSE
    return Outcome.DRAW


def child_outcome_for_parent(child_key: int, child_outcome: Outcome) -> Outcome:
    """把 child 的结果转换成 parent 当前行动方看到的结果。"""

    child_state = decode_state(child_key)

    # 终局后没有切换行动方；child 的 player0 仍是刚刚行动的人。
    # 因此终局 child 的 WIN/LOSE 可以直接从 parent 角度读取。
    if is_terminal(child_state):
        return child_outcome

    # 非终局 child 已经切换到对手视角：
    # child WIN = 对手能赢 = parent LOSE。
    if child_outcome == Outcome.WIN:
        return Outcome.LOSE
    if child_outcome == Outcome.LOSE:
        return Outcome.WIN
    return child_outcome


def solve_graph(
    graph: dict[int, tuple[int, ...]],
    progress: AnalysisProgress | None = None,
    progress_every: int = 500_000,
) -> tuple[dict[int, Outcome], SolverStats]:
    """对 adjacency 图做逆向胜负分析，返回每个状态的结果。"""

    progress_every = max(1, progress_every)
    all_states = collect_state_keys(graph, progress, progress_every)
    frontier_states = all_states - set(graph)
    graph_is_closed = not frontier_states
    outcomes: dict[int, Outcome] = {}

    # 终局状态可以立刻定性；即使它只出现在 frontier 里，也不需要继续展开。
    total_states = len(all_states)
    for index, key in enumerate(all_states, start=1):
        outcome = terminal_outcome(decode_state(key))
        if outcome is not None:
            outcomes[key] = outcome
        report_analysis_progress(progress, "scan terminals", index, total_states, progress_every)

    iterations = 0
    changed_states = 0

    while True:
        iterations += 1
        changed_this_round = 0

        for index, (key, successors) in enumerate(graph.items(), start=1):
            report_analysis_progress(
                progress, f"solve iteration {iterations}", index, len(graph), progress_every
            )
            if key in outcomes:
                continue

            outcome = infer_state_outcome(successors, outcomes)
            if outcome is None:
                continue

            outcomes[key] = outcome
            changed_this_round += 1

        changed_states += changed_this_round
        if progress is not None:
            progress(
                f"solve iteration {iterations}",
                len(graph),
                len(graph),
                f"newly solved={changed_this_round:,}, known={len(outcomes):,}",
            )
        if changed_this_round == 0:
            break

    # 闭合图中，反推后仍无法定性的状态就是循环和棋。
    # 截断图中，剩余未知状态可能通向未展开 frontier，不能武断算 Draw。
    fallback = Outcome.DRAW if graph_is_closed else Outcome.UNKNOWN_FRONTIER
    for index, key in enumerate(all_states, start=1):
        outcomes.setdefault(key, fallback)
        report_analysis_progress(progress, "classify unresolved", index, total_states, progress_every)

    counts = Counter(outcomes.values())
    initial_result = outcomes.get(encode_state(initial_state()), Outcome.UNKNOWN_FRONTIER)
    stats = SolverStats(
        graph_nodes=len(graph),
        total_states_seen=len(all_states),
        frontier_states=len(frontier_states),
        iterations=iterations,
        changed_states=changed_states,
        graph_is_closed=graph_is_closed,
        counts=counts,
        initial_result=initial_result,
    )
    return outcomes, stats


def collect_state_keys(
    graph: dict[int, tuple[int, ...]],
    progress: AnalysisProgress | None = None,
    progress_every: int = 500_000,
) -> set[int]:
    """收集 graph 中的节点，以及所有被边指向的 successor 节点。"""

    keys = set(graph)
    for index, successors in enumerate(graph.values(), start=1):
        keys.update(successors)
        report_analysis_progress(progress, "collect state keys", index, len(graph), progress_every)
    return keys


def report_analysis_progress(
    progress: AnalysisProgress | None,
    phase: str,
    current: int,
    total: int,
    progress_every: int,
) -> None:
    """在阶段起点、固定间隔和终点通知进度回调。"""

    if progress is None:
        return
    if current == 1 or current == total or current % progress_every == 0:
        progress(phase, current, total, "")


def infer_state_outcome(
    successors: tuple[int, ...],
    outcomes: dict[int, Outcome],
) -> Outcome | None:
    """根据已知 successor 结果推断一个非终局状态的结果。"""

    if not successors:
        return Outcome.LOSE

    has_unknown = False
    parent_results: list[Outcome] = []

    for child_key in successors:
        child_outcome = outcomes.get(child_key)
        if child_outcome is None:
            has_unknown = True
            continue
        parent_results.append(child_outcome_for_parent(child_key, child_outcome))

    # 只要有一步能让当前行动方赢，这个状态就是 WIN。
    if Outcome.WIN in parent_results:
        return Outcome.WIN

    # 所有后继都已知，且每一步都会输，这个状态才是 LOSE。
    if not has_unknown and parent_results and all(result == Outcome.LOSE for result in parent_results):
        return Outcome.LOSE

    return None


def print_solver_stats(stats: SolverStats) -> None:
    """输出 solver 关心的核心统计。"""

    print("Solver finished.")
    print(f"Graph nodes: {stats.graph_nodes:,}")
    print(f"Total states seen: {stats.total_states_seen:,}")
    print(f"Frontier states: {stats.frontier_states:,}")
    print(f"Graph is closed: {stats.graph_is_closed}")
    print(f"Iterations: {stats.iterations:,}")
    print(f"Changed states: {stats.changed_states:,}")
    print(f"Win states: {stats.counts[Outcome.WIN]:,}")
    print(f"Lose states: {stats.counts[Outcome.LOSE]:,}")
    print(f"Draw states: {stats.counts[Outcome.DRAW]:,}")
    print(f"Unknown frontier states: {stats.counts[Outcome.UNKNOWN_FRONTIER]:,}")
    print(f"initial_state result: {stats.initial_result.value}")
    if not stats.graph_is_closed:
        print("Note: UNKNOWN_FRONTIER is not DRAW; it means the graph was truncated before those states were expanded.")


def parse_args() -> argparse.Namespace:
    """读取命令行参数，并复用 graph_build 的小规模构图能力。"""

    parser = argparse.ArgumentParser(description="Solve Win/Lose/Draw outcomes on a stored adjacency graph.")
    parser.add_argument("--max-states", type=int, default=10_000, help="Stop graph building after this many states.")
    parser.add_argument("--time-limit", type=float, default=30, help="Stop graph building after this many seconds.")
    parser.add_argument(
        "--progress-every",
        type=int,
        default=10_000,
        help="Print graph-building progress every N expanded states.",
    )
    parser.add_argument("--quiet", action="store_true", help="Disable graph-building progress output.")
    return parser.parse_args()


def main() -> None:
    """构图后立刻运行 Win/Lose/Draw 分析。"""

    args = parse_args()
    tracemalloc.start()
    progress = ProgressReporter(enabled=not args.quiet, every_states=max(1, args.progress_every))
    _graph_stats, graph, _moves = build_graph(
        max_states=args.max_states,
        time_limit=args.time_limit,
        store_graph=True,
        store_moves=False,
        progress=progress,
    )

    if graph is None:
        raise RuntimeError("solver requires store_graph=True")

    _outcomes, solver_stats = solve_graph(graph)
    print_solver_stats(solver_stats)


if __name__ == "__main__":
    main()
