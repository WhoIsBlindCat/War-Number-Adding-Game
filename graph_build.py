from __future__ import annotations

from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
import argparse
import os
import sys
import time
import tracemalloc

from game import Player, State, WIN_LIFE, initial_state, is_terminal, next_states
from tablebase_io import file_size_mb, save_artifact


BASELINE_FROM_PREVIOUS_RUN = {
    "expanded": 12_809_657,
    "visited": 15_058_840,
    "edges": 49_970_350,
    "terminals": 1_502_484,
    "max_depth": 24,
    "rate": 13_066,
    "rough_space": "17.8211%",
}

UNORDERED_HAND_PAIR_COUNT = 55
LIFE_MAX_PAIR_COUNT = sum(max_life + 1 for max_life in range(1, WIN_LIFE + 1))
CANONICAL_STATE_SPACE_UPPER_BOUND = (UNORDERED_HAND_PAIR_COUNT * LIFE_MAX_PAIR_COUNT) ** 2


@dataclass
class DepthStats:
    """Collect BFS branching statistics for one depth layer."""

    states: int = 0
    raw_successors: int = 0
    unique_successors: int = 0


@dataclass
class GraphStats:
    """Collect global counters from one BFS graph-building run."""

    expanded: int = 0
    visited: int = 0
    queue_size: int = 0
    raw_edges: int = 0
    unique_edges: int = 0
    terminal_states: int = 0
    max_depth: int = 0
    duplicate_successors: int = 0
    graph_nodes: int = 0
    graph_edges: int = 0
    graph_dangling_successors: int = 0
    elapsed_seconds: float = 0.0
    peak_memory_mb: float = 0.0
    truncated_reason: str | None = None
    depth_stats: dict[int, DepthStats] = field(default_factory=lambda: defaultdict(DepthStats))

    @property
    def rate(self) -> float:
        """Return expanded states per second."""

        return self.expanded / max(self.elapsed_seconds, 0.001)

    @property
    def duplicate_ratio(self) -> float:
        """Return how many raw successor branches collapsed during deduplication."""

        return self.duplicate_successors / max(self.raw_edges, 1)

    @property
    def graph_is_closed(self) -> bool:
        """Return whether every stored successor also has stored adjacency."""

        return self.graph_nodes > 0 and self.graph_dangling_successors == 0


@dataclass
class ProgressReporter:
    """Print periodic BFS progress without mixing it into final stdout results."""

    enabled: bool
    every_states: int

    def __post_init__(self) -> None:
        """Initialize progress timing and expanded-state checkpoints."""

        self.started_at = time.monotonic()
        self.last_expanded = 0

    def report(self, stats: GraphStats, *, force: bool = False) -> None:
        """Print one progress line when enough states have been expanded."""

        if not self.enabled:
            return
        enough_states = stats.expanded - self.last_expanded >= self.every_states
        if not force and not enough_states:
            return

        stats.elapsed_seconds = time.monotonic() - self.started_at
        stats.peak_memory_mb = current_memory_mb()
        print(
            "[progress] "
            f"expanded={stats.expanded:,} "
            f"visited={stats.visited:,} "
            f"queue={stats.queue_size:,} "
            f"raw_edges={stats.raw_edges:,} "
            f"unique_edges={stats.unique_edges:,} "
            f"dup_ratio={stats.duplicate_ratio:.2%} "
            f"graph_nodes={stats.graph_nodes:,} "
            f"terminals={stats.terminal_states:,} "
            f"max_depth={stats.max_depth} "
            f"rate={stats.rate:,.0f}/s "
            f"mem={stats.peak_memory_mb:,.1f}MB",
            file=sys.stderr,
            flush=True,
        )
        self.last_expanded = stats.expanded


def canonical_state(state: State) -> State:
    """Return the rule-equivalent state from the current player's perspective.

    The two hand positions are symmetric in the current rules: actions can choose
    either hand, effects depend only on digit values/counts, and no rule names
    left or right specifically. The player order is also symmetric if we always
    view player 0 as the side to move.
    """

    if state.current_player == 0:
        current, waiting = state.players
    else:
        waiting, current = state.players

    return State(
        players=(
            Player(tuple(sorted(current.hands)), current.life, current.max_life),
            Player(tuple(sorted(waiting.hands)), waiting.life, waiting.max_life),
        ),
        current_player=0,
    )


def encode_state(state: State) -> int:
    """Pack a canonical State into one compact integer key."""

    state = canonical_state(state)
    p0, p1 = state.players
    values = (
        p0.hands[0],
        p0.hands[1],
        p0.life,
        p0.max_life,
        p1.hands[0],
        p1.hands[1],
        p1.life,
        p1.max_life,
    )

    key = 0
    for shift, value in enumerate(values):
        key |= value << (shift * 4)
    return key


def decode_state(key: int) -> State:
    """Unpack an integer key back into its canonical State form."""

    values = tuple((key >> (shift * 4)) & 0xF for shift in range(8))
    return State(
        players=(
            Player((values[0], values[1]), values[2], values[3]),
            Player((values[4], values[5]), values[6], values[7]),
        ),
        current_player=0,
    )


def build_graph(
    *,
    max_states: int | None,
    time_limit: float | None,
    store_graph: bool,
    store_moves: bool,
    progress: ProgressReporter,
) -> tuple[GraphStats, dict[int, tuple[int, ...]] | None, dict[int, dict[int, int]] | None]:
    """Run BFS from initial_state() and optionally store canonical adjacency."""

    start_time = time.monotonic()
    start_key = encode_state(initial_state())
    queue = deque([(start_key, 0)])
    visited = {start_key}
    graph: dict[int, tuple[int, ...]] | None = {} if store_graph else None
    moves: dict[int, dict[int, int]] | None = {} if store_moves else None
    stats = GraphStats(visited=1, queue_size=1)

    progress.report(stats, force=True)

    while queue:
        if time_limit is not None and time.monotonic() - start_time >= time_limit:
            stats.truncated_reason = f"time limit reached ({time_limit:g}s)"
            break

        key, depth = queue.popleft()
        state = decode_state(key)
        stats.expanded += 1
        stats.max_depth = max(stats.max_depth, depth)
        stats.depth_stats[depth].states += 1

        if is_terminal(state):
            stats.terminal_states += 1
            if graph is not None:
                graph[key] = ()
                stats.graph_nodes = len(graph)
            stats.queue_size = len(queue)
            progress.report(stats)
            continue

        raw_successors = next_states(state)
        unique_by_key: dict[int, int] = {}
        for move_index, successor in enumerate(raw_successors):
            successor_key = encode_state(successor)
            unique_by_key.setdefault(successor_key, move_index)

        raw_count = len(raw_successors)
        unique_count = len(unique_by_key)
        stats.raw_edges += raw_count
        stats.unique_edges += unique_count
        stats.duplicate_successors += raw_count - unique_count
        stats.depth_stats[depth].raw_successors += raw_count
        stats.depth_stats[depth].unique_successors += unique_count

        if moves is not None:
            moves[key] = unique_by_key

        if graph is not None:
            graph[key] = tuple(unique_by_key)
            stats.graph_nodes = len(graph)
            stats.graph_edges += unique_count

        for successor_key in unique_by_key:
            if successor_key in visited:
                continue
            if max_states is not None and len(visited) >= max_states:
                stats.truncated_reason = f"max states reached ({max_states:,})"
                break

            visited.add(successor_key)
            queue.append((successor_key, depth + 1))

        stats.visited = len(visited)
        stats.queue_size = len(queue)
        progress.report(stats)

        if stats.truncated_reason:
            break

    stats.elapsed_seconds = time.monotonic() - start_time
    stats.peak_memory_mb = current_memory_mb()
    stats.visited = len(visited)
    stats.queue_size = len(queue)
    if graph is not None:
        update_graph_stats(stats, graph)
    progress.report(stats, force=True)
    return stats, graph, moves


def update_graph_stats(stats: GraphStats, graph: dict[int, tuple[int, ...]]) -> None:
    """Refresh stored-graph counters after a BFS run finishes."""

    graph_nodes = set(graph)
    stats.graph_nodes = len(graph)
    stats.graph_edges = sum(len(successors) for successors in graph.values())
    stats.graph_dangling_successors = sum(
        1 for successors in graph.values() for successor in successors if successor not in graph_nodes
    )


def current_memory_mb() -> float:
    """Return the best available estimate of current process memory in MB."""

    _, peak = tracemalloc.get_traced_memory()
    rss = process_rss_mb()
    return max(peak / (1024 * 1024), rss)


def process_rss_mb() -> float:
    """Return process RSS memory in MB when psutil is available."""

    try:
        import psutil  # type: ignore

        return psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
    except Exception:
        return 0.0


def print_stats(
    stats: GraphStats,
    graph: dict[int, tuple[int, ...]] | None,
    moves: dict[int, dict[int, int]] | None,
) -> None:
    """Print final BFS, deduplication, depth, and stored-graph statistics."""

    print("Optimized BFS run finished.")
    print(f"WIN_LIFE / max_life boundary: {WIN_LIFE}")
    print(f"Truncated: {stats.truncated_reason or 'no'}")
    print(f"Expanded states: {stats.expanded:,}")
    print(f"Visited canonical states: {stats.visited:,}")
    print(f"Queue size: {stats.queue_size:,}")
    print(f"Raw successor edges: {stats.raw_edges:,}")
    print(f"Unique successor edges: {stats.unique_edges:,}")
    print(f"Duplicate successors: {stats.duplicate_successors:,}")
    print(f"Duplicate ratio: {stats.duplicate_ratio:.2%}")
    print(f"Terminal states expanded: {stats.terminal_states:,}")
    print(f"Max depth expanded: {stats.max_depth}")
    print(f"Rate: {stats.rate:,.0f} states/s")
    print(f"Peak memory: {stats.peak_memory_mb:,.1f} MB")
    print(f"Stored adjacency graph: {'yes' if graph is not None else 'no'}")
    print(f"Stored representative moves: {'yes' if moves is not None else 'no'}")
    print(f"Canonical state-space upper bound: {CANONICAL_STATE_SPACE_UPPER_BOUND:,}")
    print()

    if graph is not None:
        avg_graph_branch = stats.graph_edges / max(stats.graph_nodes, 1)
        print("Stored graph statistics:")
        print(f"  Graph nodes with adjacency: {stats.graph_nodes:,}")
        print(f"  Graph edges stored: {stats.graph_edges:,}")
        print(f"  Average stored out-degree: {avg_graph_branch:.3f}")
        print(f"  Dangling successor edges: {stats.graph_dangling_successors:,}")
        print(f"  Graph is closed: {stats.graph_is_closed}")
        if stats.truncated_reason:
            print("  Note: truncated runs usually have dangling successors from the frontier.")
        print()

    print("Depth statistics:")
    print("depth, states, raw_successors, unique_successors, avg_raw_branch, avg_unique_branch")
    for depth, depth_stats in sorted(stats.depth_stats.items()):
        avg_raw = depth_stats.raw_successors / max(depth_stats.states, 1)
        avg_unique = depth_stats.unique_successors / max(depth_stats.states, 1)
        print(
            f"{depth}, {depth_stats.states:,}, "
            f"{depth_stats.raw_successors:,}, {depth_stats.unique_successors:,}, "
            f"{avg_raw:.3f}, {avg_unique:.3f}"
        )

    print()
    print("Comparison baseline from your previous uncompressed run:")
    print(f"baseline visited: {BASELINE_FROM_PREVIOUS_RUN['visited']:,}")
    print(f"optimized visited: {stats.visited:,}")
    print(f"baseline edges: {BASELINE_FROM_PREVIOUS_RUN['edges']:,}")
    print(f"optimized raw edges: {stats.raw_edges:,}")
    print(f"optimized unique edges: {stats.unique_edges:,}")
    print("baseline duplicate ratio: not measured in the old script")
    print(f"optimized duplicate ratio: {stats.duplicate_ratio:.2%}")
    print(f"baseline rate: {BASELINE_FROM_PREVIOUS_RUN['rate']:,} states/s")
    print(f"optimized rate: {stats.rate:,.0f} states/s")
    print("baseline memory: not measured in the old script")
    print(f"optimized peak memory: {stats.peak_memory_mb:,.1f} MB")
    print(f"baseline max_depth: {BASELINE_FROM_PREVIOUS_RUN['max_depth']}")
    print(f"optimized max_depth: {stats.max_depth}")
    print()
    print_projection(stats)


def print_projection(stats: GraphStats) -> None:
    """Print rough full-tablebase time and memory projections from this run."""

    if stats.expanded <= 0 or stats.rate <= 0 or stats.peak_memory_mb <= 0:
        return

    projected_seconds = CANONICAL_STATE_SPACE_UPPER_BOUND / stats.rate
    memory_per_visited = stats.peak_memory_mb / max(stats.visited, 1)
    memory_per_expanded = stats.peak_memory_mb / max(stats.expanded, 1)
    low_memory_mb = memory_per_visited * CANONICAL_STATE_SPACE_UPPER_BOUND
    high_memory_mb = memory_per_expanded * CANONICAL_STATE_SPACE_UPPER_BOUND

    print("Rough full-graph projection from this run:")
    print(f"  Upper-bound expand time: {projected_seconds / 60:.1f} minutes")
    print(f"  Peak memory estimate: {low_memory_mb / 1024:.2f} - {high_memory_mb / 1024:.2f} GB")
    print("  Note: this is a rough upper-bound projection, not a guarantee.")


def serialize_graph_stats(stats: GraphStats) -> dict[str, object]:
    """Convert GraphStats into plain pickle-safe containers."""

    return {
        "expanded": stats.expanded,
        "visited": stats.visited,
        "queue_size": stats.queue_size,
        "raw_edges": stats.raw_edges,
        "unique_edges": stats.unique_edges,
        "terminal_states": stats.terminal_states,
        "max_depth": stats.max_depth,
        "duplicate_successors": stats.duplicate_successors,
        "graph_nodes": stats.graph_nodes,
        "graph_edges": stats.graph_edges,
        "graph_dangling_successors": stats.graph_dangling_successors,
        "elapsed_seconds": stats.elapsed_seconds,
        "peak_memory_mb": stats.peak_memory_mb,
        "truncated_reason": stats.truncated_reason,
        "depth_stats": {
            depth: {
                "states": depth_stats.states,
                "raw_successors": depth_stats.raw_successors,
                "unique_successors": depth_stats.unique_successors,
            }
            for depth, depth_stats in stats.depth_stats.items()
        },
    }


def parse_args() -> argparse.Namespace:
    """Parse command-line options for bounded graph-building runs."""

    parser = argparse.ArgumentParser(description="Build an optimized reachable-state BFS sample.")
    parser.add_argument("--max-states", type=int, default=None, help="Stop after discovering this many states.")
    parser.add_argument("--time-limit", type=float, default=None, help="Stop after this many seconds.")
    parser.add_argument(
        "--progress-every",
        type=int,
        default=50_000,
        help="Print progress every N expanded states. Default: 50000.",
    )
    parser.add_argument("--store-moves", action="store_true", help="Store one representative move index per edge.")
    parser.add_argument("--store-graph", action="store_true", help="Store canonical adjacency for expanded states.")
    parser.add_argument("--save-graph", type=str, default=None, help="Save stored graph artifact to this path.")
    parser.add_argument("--quiet", action="store_true", help="Disable progress output.")
    return parser.parse_args()


def main() -> None:
    """Command-line entry point for building and reporting graph statistics."""

    args = parse_args()
    tracemalloc.start()
    progress = ProgressReporter(enabled=not args.quiet, every_states=max(1, args.progress_every))
    stats, graph, moves = build_graph(
        max_states=args.max_states,
        time_limit=args.time_limit,
        store_graph=args.store_graph or args.save_graph is not None,
        store_moves=args.store_moves,
        progress=progress,
    )
    print_stats(stats, graph, moves)
    if args.save_graph is not None:
        if graph is None:
            raise RuntimeError("save_graph requires graph storage")
        saved_path = save_artifact(
            args.save_graph,
            {
                "kind": "graph",
                "win_life": WIN_LIFE,
                "graph": graph,
                "stats": serialize_graph_stats(stats),
                "moves": moves,
            },
        )
        print(f"Saved graph artifact: {saved_path}")
        print(f"Graph artifact size: {file_size_mb(saved_path):,.2f} MB")


if __name__ == "__main__":
    main()
