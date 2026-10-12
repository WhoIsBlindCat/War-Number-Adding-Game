from game import Player, State
from graph_build import encode_state
from solver import Outcome, solve_graph, terminal_outcome


def test_terminal_outcome_win_for_canonical_player_zero() -> None:
    state = State(players=(Player((1, 1), 3), Player((1, 1), 0)), current_player=0)

    assert terminal_outcome(state) == Outcome.WIN


def test_terminal_outcome_lose_for_canonical_player_zero() -> None:
    state = State(players=(Player((1, 1), 0), Player((1, 1), 3)), current_player=0)

    assert terminal_outcome(state) == Outcome.LOSE


def test_solver_marks_parent_win_when_it_can_move_to_terminal_win() -> None:
    parent = encode_state(State(players=(Player((1, 1), 3), Player((1, 1), 3)), current_player=0))
    terminal_child = encode_state(State(players=(Player((1, 1), 3), Player((1, 1), 0)), current_player=0))

    outcomes, stats = solve_graph({parent: (terminal_child,), terminal_child: ()})

    assert outcomes[parent] == Outcome.WIN
    assert stats.counts[Outcome.WIN] == 2


def test_solver_keeps_truncated_frontier_unknown_instead_of_draw() -> None:
    parent = encode_state(State(players=(Player((1, 1), 3), Player((1, 1), 3)), current_player=0))
    frontier_child = encode_state(State(players=(Player((1, 2), 3), Player((1, 1), 3)), current_player=0))

    outcomes, stats = solve_graph({parent: (frontier_child,)})

    assert outcomes[parent] == Outcome.UNKNOWN_FRONTIER
    assert outcomes[frontier_child] == Outcome.UNKNOWN_FRONTIER
    assert stats.counts[Outcome.DRAW] == 0
