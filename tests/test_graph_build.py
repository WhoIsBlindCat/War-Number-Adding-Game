from game import Player, State, next_states
from graph_build import ProgressReporter, build_graph, canonical_state, encode_state, decode_state


def canonical_successor_keys(state: State) -> set[int]:
    return {encode_state(next_state) for next_state in next_states(state)}


def test_canonical_state_sorts_symmetric_hands() -> None:
    state = State(
        players=(Player((2, 1), life=3), Player((4, 3), life=3, max_life=4)),
        current_player=0,
    )

    canonical = canonical_state(state)

    assert canonical.players[0].hands == (1, 2)
    assert canonical.players[1].hands == (3, 4)
    assert canonical.current_player == 0


def test_canonical_state_uses_current_player_perspective() -> None:
    state = State(
        players=(Player((1, 2), life=2), Player((8, 7), life=4, max_life=5)),
        current_player=1,
    )

    canonical = canonical_state(state)

    assert canonical.players[0] == Player((7, 8), life=4, max_life=5)
    assert canonical.players[1] == Player((1, 2), life=2)
    assert canonical.current_player == 0


def test_canonical_state_preserves_successor_semantics() -> None:
    state = State(
        players=(Player((4, 1), life=3, max_life=4), Player((3, 0), life=2, max_life=3)),
        current_player=1,
    )

    assert canonical_successor_keys(state) == canonical_successor_keys(canonical_state(state))


def test_encoded_state_round_trips_through_canonical_form() -> None:
    state = State(
        players=(Player((9, 1), life=3), Player((2, 8), life=5, max_life=6)),
        current_player=1,
    )

    assert decode_state(encode_state(state)) == canonical_state(state)


def test_build_graph_can_store_canonical_adjacency() -> None:
    progress = ProgressReporter(enabled=False, every_states=1)

    stats, graph, moves = build_graph(
        max_states=1,
        time_limit=None,
        store_graph=True,
        store_moves=False,
        progress=progress,
    )

    assert graph is not None
    assert moves is None
    assert stats.graph_nodes == 1
    assert stats.graph_edges == 1
    assert stats.graph_dangling_successors == 1
    assert not stats.graph_is_closed
    assert graph[encode_state(State((Player((1, 1), 3), Player((1, 1), 3)), 0))]
