from ai import best_successor_key, extract_policy
from game import Player, State
from graph_build import encode_state
from solver import Outcome


def key(hands0: tuple[int, int], life0: int, hands1: tuple[int, int], life1: int) -> int:
    return encode_state(State(players=(Player(hands0, life0), Player(hands1, life1)), current_player=0))


def test_best_successor_for_win_moves_to_parent_view_win() -> None:
    parent = key((1, 1), 3, (1, 1), 3)
    losing_child = key((1, 2), 3, (1, 1), 3)
    unknown_child = key((1, 3), 3, (1, 1), 3)
    graph = {parent: (unknown_child, losing_child)}
    outcomes = {
        parent: Outcome.WIN,
        losing_child: Outcome.LOSE,
        unknown_child: Outcome.UNKNOWN_FRONTIER,
    }

    move = best_successor_key(parent, graph, outcomes)

    assert move is not None
    assert move.next_key == losing_child
    assert move.reason == "force opponent loss"


def test_best_successor_for_draw_keeps_draw() -> None:
    parent = key((2, 2), 3, (1, 1), 3)
    draw_child = key((2, 3), 3, (1, 1), 3)
    losing_child = key((2, 4), 3, (1, 1), 3)
    graph = {parent: (losing_child, draw_child)}
    outcomes = {
        parent: Outcome.DRAW,
        draw_child: Outcome.DRAW,
        losing_child: Outcome.WIN,
    }

    move = best_successor_key(parent, graph, outcomes)

    assert move is not None
    assert move.next_key == draw_child
    assert move.reason == "preserve draw"


def test_best_successor_for_loss_delays_loss() -> None:
    parent = key((3, 3), 3, (1, 1), 3)
    fast_loss = key((3, 4), 3, (1, 1), 3)
    slow_loss = key((3, 5), 3, (1, 1), 3)
    graph = {parent: (fast_loss, slow_loss)}
    outcomes = {
        parent: Outcome.LOSE,
        fast_loss: Outcome.WIN,
        slow_loss: Outcome.WIN,
    }
    remoteness = {fast_loss: 1, slow_loss: 5}

    move = best_successor_key(parent, graph, outcomes, remoteness)

    assert move is not None
    assert move.next_key == slow_loss
    assert move.reason == "delay loss"


def test_extract_policy_skips_unknown_states() -> None:
    parent = key((4, 4), 3, (1, 1), 3)
    child = key((4, 5), 3, (1, 1), 3)
    graph = {parent: (child,)}
    outcomes = {parent: Outcome.UNKNOWN_FRONTIER, child: Outcome.UNKNOWN_FRONTIER}

    policy, stats = extract_policy(graph, outcomes)

    assert policy == {}
    assert stats.unknown_skipped == 1
