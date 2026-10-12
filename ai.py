from __future__ import annotations

from dataclasses import asdict, dataclass
import argparse
import sys
import time
import tracemalloc

from game import State, WIN_LIFE, initial_state, is_terminal
from graph_build import ProgressReporter, build_graph, decode_state, encode_state
from solver import Outcome, child_outcome_for_parent, solve_graph, terminal_outcome
from tablebase_io import file_size_mb, load_artifact, save_artifact


@dataclass
class AnalysisProgressReporter:
    """输出 solver、remoteness 和 policy extraction 的阶段进度。"""

    enabled: bool = True

    def __post_init__(self) -> None:
        self.started_at = time.monotonic()
        self.phase_started_at = self.started_at
        self.current_phase = ""

    def report(self, phase: str, current: int, total: int, detail: str = "") -> None:
        """输出当前阶段的数量、百分比和耗时。"""

        if not self.enabled:
            return
        now = time.monotonic()
        if phase != self.current_phase:
            self.current_phase = phase
            self.phase_started_at = now
        percent = current / total if total else 1.0
        suffix = f" {detail}" if detail else ""
        print(
            f"[analysis] {phase}: {current:,}/{total:,} ({percent:.1%}) "
            f"phase={now - self.phase_started_at:.1f}s total={now - self.started_at:.1f}s{suffix}",
            file=sys.stderr,
            flush=True,
        )


@dataclass(frozen=True)
class PolicyMove:
    """保存一个状态的策略选择：从 state_key 走到 next_key。"""

    state_key: int
    next_key: int
    state_outcome: Outcome
    child_outcome: Outcome
    parent_view_outcome: Outcome
    reason: str
    remoteness: int | None


@dataclass
class PolicyStats:
    """统计策略表里不同类型的选择数量。"""

    policy_states: int = 0
    win_moves: int = 0
    draw_moves: int = 0
    lose_fallback_moves: int = 0
    unknown_skipped: int = 0
    terminal_skipped: int = 0
    no_move_skipped: int = 0


def compute_remoteness(
    graph: dict[int, tuple[int, ...]],
    outcomes: dict[int, Outcome],
    progress: AnalysisProgressReporter | None = None,
    progress_every: int = 500_000,
) -> dict[int, int]:
    """估算距离终局的步数：赢局越小越快赢，输局越大越能拖。"""

    remoteness: dict[int, int] = {}
    terminal_keys: set[int] = set()

    for key in outcomes:
        if terminal_outcome(decode_state(key)) is not None:
            remoteness[key] = 0
            terminal_keys.add(key)

    changed = True
    iteration = 0
    while changed:
        iteration += 1
        changed = False
        changed_this_round = 0
        for index, (key, successors) in enumerate(graph.items(), start=1):
            report_policy_progress(
                progress, f"remoteness iteration {iteration}", index, len(graph), progress_every
            )
            if key in terminal_keys:
                continue

            outcome = outcomes.get(key)
            if outcome not in (Outcome.WIN, Outcome.LOSE):
                continue

            candidate_distances = [
                remoteness[child_key] + 1
                for child_key in successors
                if child_key in remoteness
                and outcomes.get(child_key) is not None
                and child_outcome_for_parent(child_key, outcomes[child_key]) == outcome
            ]
            if not candidate_distances:
                continue

            # 赢局选最快胜利；输局选最晚失败。
            next_distance = min(candidate_distances) if outcome == Outcome.WIN else max(candidate_distances)
            if remoteness.get(key) != next_distance:
                remoteness[key] = next_distance
                changed = True
                changed_this_round += 1

        if progress is not None:
            progress.report(
                f"remoteness iteration {iteration}",
                len(graph),
                len(graph),
                f"updated={changed_this_round:,}, known={len(remoteness):,}",
            )

    return remoteness


def best_successor_key(
    state_key: int,
    graph: dict[int, tuple[int, ...]],
    outcomes: dict[int, Outcome],
    remoteness: dict[int, int] | None = None,
) -> PolicyMove | None:
    """为一个 canonical state_key 选择最佳后继。"""

    remoteness = remoteness or {}
    state_outcome = outcomes.get(state_key, Outcome.UNKNOWN_FRONTIER)
    successors = graph.get(state_key, ())

    if state_outcome == Outcome.UNKNOWN_FRONTIER or not successors or is_terminal(decode_state(state_key)):
        return None

    ranked = rank_successors(state_key, successors, outcomes, remoteness)

    if state_outcome == Outcome.WIN:
        return pick_ranked_move(ranked, Outcome.WIN, prefer_large_remoteness=False, reason="force opponent loss")

    if state_outcome == Outcome.DRAW:
        return pick_ranked_move(ranked, Outcome.DRAW, prefer_large_remoteness=False, reason="preserve draw")

    if state_outcome == Outcome.LOSE:
        return pick_ranked_move(ranked, Outcome.LOSE, prefer_large_remoteness=True, reason="delay loss")

    return None


def rank_successors(
    state_key: int,
    successors: tuple[int, ...],
    outcomes: dict[int, Outcome],
    remoteness: dict[int, int],
) -> list[PolicyMove]:
    """把后继结果转换为当前行动方视角，并附上 remoteness。"""

    state_outcome = outcomes.get(state_key, Outcome.UNKNOWN_FRONTIER)
    ranked: list[PolicyMove] = []

    for child_key in successors:
        child_outcome = outcomes.get(child_key, Outcome.UNKNOWN_FRONTIER)
        parent_view = child_outcome_for_parent(child_key, child_outcome)
        ranked.append(
            PolicyMove(
                state_key=state_key,
                next_key=child_key,
                state_outcome=state_outcome,
                child_outcome=child_outcome,
                parent_view_outcome=parent_view,
                reason="candidate",
                remoteness=remoteness.get(child_key),
            )
        )

    return ranked


def pick_ranked_move(
    ranked: list[PolicyMove],
    desired_outcome: Outcome,
    *,
    prefer_large_remoteness: bool,
    reason: str,
) -> PolicyMove | None:
    """从候选后继中选出符合目标结果的一步。"""

    candidates = [move for move in ranked if move.parent_view_outcome == desired_outcome]
    if not candidates:
        return None

    def sort_key(move: PolicyMove) -> tuple[int, int]:
        unknown_penalty = 1 if move.remoteness is None else 0
        distance = move.remoteness if move.remoteness is not None else -1
        if not prefer_large_remoteness:
            distance = distance if distance >= 0 else 10**9
        else:
            distance = -distance
        return unknown_penalty, distance

    chosen = min(candidates, key=sort_key)
    return PolicyMove(
        state_key=chosen.state_key,
        next_key=chosen.next_key,
        state_outcome=chosen.state_outcome,
        child_outcome=chosen.child_outcome,
        parent_view_outcome=chosen.parent_view_outcome,
        reason=reason,
        remoteness=chosen.remoteness,
    )


def best_move(
    state: State,
    graph: dict[int, tuple[int, ...]],
    outcomes: dict[int, Outcome],
    remoteness: dict[int, int] | None = None,
) -> State | None:
    """返回当前 state 的最佳后继 State；未知或终局则返回 None。"""

    move = best_successor_key(encode_state(state), graph, outcomes, remoteness)
    if move is None:
        return None
    return decode_state(move.next_key)


def extract_policy(
    graph: dict[int, tuple[int, ...]],
    outcomes: dict[int, Outcome],
    progress: AnalysisProgressReporter | None = None,
    progress_every: int = 500_000,
) -> tuple[dict[int, PolicyMove], PolicyStats]:
    """为图中所有非终局且结果已知的状态提取策略。"""

    remoteness = compute_remoteness(graph, outcomes, progress, progress_every)
    policy: dict[int, PolicyMove] = {}
    stats = PolicyStats()

    for index, key in enumerate(graph, start=1):
        report_policy_progress(progress, "extract policy", index, len(graph), progress_every)
        outcome = outcomes.get(key, Outcome.UNKNOWN_FRONTIER)

        if is_terminal(decode_state(key)):
            stats.terminal_skipped += 1
            continue
        if outcome == Outcome.UNKNOWN_FRONTIER:
            stats.unknown_skipped += 1
            continue

        move = best_successor_key(key, graph, outcomes, remoteness)
        if move is None:
            stats.no_move_skipped += 1
            continue

        policy[key] = move
        stats.policy_states += 1
        if outcome == Outcome.WIN:
            stats.win_moves += 1
        elif outcome == Outcome.DRAW:
            stats.draw_moves += 1
        elif outcome == Outcome.LOSE:
            stats.lose_fallback_moves += 1

    return policy, stats


def report_policy_progress(
    progress: AnalysisProgressReporter | None,
    phase: str,
    current: int,
    total: int,
    progress_every: int,
) -> None:
    """在固定间隔通知 policy 进度打印器。"""

    if progress is None:
        return
    progress_every = max(1, progress_every)
    if current == 1 or current == total or current % progress_every == 0:
        progress.report(phase, current, total)


def print_policy_stats(
    policy: dict[int, PolicyMove],
    stats: PolicyStats,
    graph: dict[int, tuple[int, ...]],
    outcomes: dict[int, Outcome],
    *,
    sample_count: int,
) -> None:
    """输出策略表统计和少量样例，方便小规模验证。"""

    print("Policy extraction finished.")
    print(f"Policy states: {stats.policy_states:,}")
    print(f"WIN moves: {stats.win_moves:,}")
    print(f"DRAW moves: {stats.draw_moves:,}")
    print(f"LOSE fallback moves: {stats.lose_fallback_moves:,}")
    print(f"UNKNOWN skipped: {stats.unknown_skipped:,}")
    print(f"Terminal skipped: {stats.terminal_skipped:,}")
    print(f"No-move skipped: {stats.no_move_skipped:,}")
    print(f"initial_state outcome: {outcomes.get(encode_state(initial_state()), Outcome.UNKNOWN_FRONTIER).value}")
    print(f"initial_state best move: {best_move(initial_state(), graph, outcomes) is not None}")

    if sample_count <= 0:
        return

    print()
    print("Sample policy moves:")
    for index, move in enumerate(policy.values()):
        if index >= sample_count:
            break
        print(
            f"{index + 1}. {move.state_outcome.value} -> {move.reason}, "
            f"child_raw={move.child_outcome.value}, "
            f"parent_view={move.parent_view_outcome.value}, "
            f"remoteness={move.remoteness}"
        )
        print(f"   state: {decode_state(move.state_key)}")
        print(f"   next : {decode_state(move.next_key)}")


def load_graph_from_artifact(path: str) -> dict[int, tuple[int, ...]]:
    """从 graph artifact 中读取 adjacency。"""

    payload = load_artifact(path)
    if payload.get("kind") != "graph":
        raise ValueError(f"artifact is not a graph: {path}")
    if payload.get("win_life") != WIN_LIFE:
        raise ValueError(f"artifact WIN_LIFE={payload.get('win_life')} does not match current WIN_LIFE={WIN_LIFE}")
    graph = payload.get("graph")
    if not isinstance(graph, dict):
        raise ValueError(f"graph artifact does not contain a graph dict: {path}")
    return graph


def print_loaded_policy(path: str) -> dict[str, object]:
    """读取已经保存的 policy artifact，输出摘要并返回内容。"""

    payload = load_artifact(path)
    if payload.get("kind") != "policy":
        raise ValueError(f"artifact is not a policy: {path}")
    stats = payload["policy_stats"]
    outcome_counts = payload["outcome_counts"]
    print("Loaded policy artifact.")
    print(f"Path: {path}")
    print(f"Policy states: {stats['policy_states']:,}")
    print(f"WIN moves: {stats['win_moves']:,}")
    print(f"DRAW moves: {stats['draw_moves']:,}")
    print(f"LOSE fallback moves: {stats['lose_fallback_moves']:,}")
    print(f"UNKNOWN skipped: {stats['unknown_skipped']:,}")
    print(f"Outcome counts: {outcome_counts}")
    total_outcomes = sum(outcome_counts.values())
    if total_outcomes:
        print("Outcome percentages:")
        for name in (Outcome.WIN.value, Outcome.LOSE.value, Outcome.DRAW.value, Outcome.UNKNOWN_FRONTIER.value):
            count = outcome_counts.get(name, 0)
            print(f"  {name}: {count / total_outcomes:.2%}")
    initial_key = encode_state(initial_state())
    initial_result = payload.get("outcomes", {}).get(initial_key, Outcome.UNKNOWN_FRONTIER.value)
    print(f"initial_state result: {initial_result}")
    return payload


def format_demo_state(state: State, current_name: str, waiting_name: str) -> str:
    """把 canonical state 格式化为带实际玩家名的单行文本。"""

    current, waiting = state.players
    return (
        f"{current_name}: hands={current.hands}, life={current.life}/{current.max_life}; "
        f"{waiting_name}: hands={waiting.hands}, life={waiting.life}/{waiting.max_life}"
    )


def show_policy_game(payload: dict[str, object], max_steps: int) -> None:
    """从 initial_state 开始，展示双方都按 policy 行动的一局对战。"""

    policy = payload.get("policy")
    outcomes = payload.get("outcomes")
    if not isinstance(policy, dict) or not isinstance(outcomes, dict):
        raise ValueError("policy artifact is missing policy/outcomes data")

    key = encode_state(initial_state())
    current_name = "Player A"
    waiting_name = "Player B"
    seen: set[tuple[int, str]] = set()

    print()
    print("Policy-vs-policy example:")
    for turn in range(1, max_steps + 1):
        state = decode_state(key)
        result = outcomes.get(key, Outcome.UNKNOWN_FRONTIER.value)
        print(f"Turn {turn} - {current_name} to act - state result: {result}")
        print(f"  {format_demo_state(state, current_name, waiting_name)}")

        if is_terminal(state):
            print(f"  Game over. Winner: {current_name}")
            return

        marker = (key, current_name)
        if marker in seen:
            print("  Repeated state detected. The policy line is a draw cycle.")
            return
        seen.add(marker)

        move = policy.get(key)
        if move is None:
            print("  No policy move is stored for this state.")
            return

        next_key, _state_result, child_result, parent_view, reason, remoteness = move
        next_state = decode_state(next_key)
        print(
            f"  Choice: {reason}; child={child_result}; parent_view={parent_view}; "
            f"remoteness={remoteness}"
        )
        if is_terminal(next_state):
            next_current_name, next_waiting_name = current_name, waiting_name
        else:
            next_current_name, next_waiting_name = waiting_name, current_name
        print(f"  Next: {format_demo_state(next_state, next_current_name, next_waiting_name)}")

        key = next_key
        if not is_terminal(next_state):
            current_name, waiting_name = next_current_name, next_waiting_name

    print(f"Stopped after {max_steps} turns without reaching a terminal state.")


def serialize_policy(policy: dict[int, PolicyMove]) -> dict[int, tuple[int, str, str, str, str, int | None]]:
    """把 PolicyMove 转成只含基础类型的数据，方便长期保存。"""

    return {
        key: (
            move.next_key,
            move.state_outcome.value,
            move.child_outcome.value,
            move.parent_view_outcome.value,
            move.reason,
            move.remoteness,
        )
        for key, move in policy.items()
    }


def parse_args() -> argparse.Namespace:
    """读取命令行参数：先小规模构图，再求解，再提取策略。"""

    parser = argparse.ArgumentParser(description="Extract best_move policy from solved game graph samples.")
    parser.add_argument("--load-graph", type=str, default=None, help="Load graph artifact instead of building one.")
    parser.add_argument("--save-policy", type=str, default=None, help="Save extracted policy artifact to this path.")
    parser.add_argument("--load-policy", type=str, default=None, help="Load and summarize an existing policy artifact.")
    parser.add_argument("--demo-game", action="store_true", help="Show a policy-vs-policy game from initial_state.")
    parser.add_argument("--demo-steps", type=int, default=100, help="Maximum turns printed by --demo-game.")
    parser.add_argument("--max-states", type=int, default=10_000, help="Stop graph building after this many states.")
    parser.add_argument("--time-limit", type=float, default=30, help="Stop graph building after this many seconds.")
    parser.add_argument(
        "--progress-every",
        type=int,
        default=500_000,
        help="Print build/solve/policy progress every N processed states.",
    )
    parser.add_argument("--sample", type=int, default=5, help="Print this many policy examples.")
    parser.add_argument("--quiet", action="store_true", help="Disable graph-building progress output.")
    return parser.parse_args()


def main() -> None:
    """命令行入口：构图、求解、提取 best_move 策略。"""

    args = parse_args()
    if args.load_policy is not None:
        payload = print_loaded_policy(args.load_policy)
        if args.demo_game:
            show_policy_game(payload, max(1, args.demo_steps))
        return

    tracemalloc.start()
    analysis_progress = AnalysisProgressReporter(enabled=not args.quiet)

    if args.load_graph is not None:
        analysis_progress.report("load graph", 0, 1, f"file={file_size_mb(args.load_graph):.2f}MB")
        graph = load_graph_from_artifact(args.load_graph)
        analysis_progress.report("load graph", 1, 1, f"nodes={len(graph):,}")
    else:
        progress = ProgressReporter(enabled=not args.quiet, every_states=max(1, args.progress_every))
        _graph_stats, graph, _moves = build_graph(
            max_states=args.max_states,
            time_limit=args.time_limit,
            store_graph=True,
            store_moves=False,
            progress=progress,
        )
        if graph is None:
            raise RuntimeError("AI policy extraction requires store_graph=True")

    outcomes, _solver_stats = solve_graph(
        graph,
        progress=analysis_progress.report if analysis_progress.enabled else None,
        progress_every=args.progress_every,
    )
    policy, policy_stats = extract_policy(
        graph,
        outcomes,
        progress=analysis_progress if analysis_progress.enabled else None,
        progress_every=args.progress_every,
    )
    print_policy_stats(policy, policy_stats, graph, outcomes, sample_count=args.sample)
    if args.save_policy is not None:
        saved_path = save_artifact(
            args.save_policy,
            {
                "kind": "policy",
                "win_life": WIN_LIFE,
                "policy": serialize_policy(policy),
                "policy_stats": asdict(policy_stats),
                "outcomes": {key: outcome.value for key, outcome in outcomes.items()},
                "outcome_counts": {outcome.value: count for outcome, count in _solver_stats.counts.items()},
                "solver_stats": asdict(_solver_stats),
            },
        )
        print(f"Saved policy artifact: {saved_path}")
        print(f"Policy artifact size: {file_size_mb(saved_path):,.2f} MB")


if __name__ == "__main__":
    main()
