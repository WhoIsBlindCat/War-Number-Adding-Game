import pytest

from game import Player, State, initial_state, legal_moves
from graph_build import encode_state
from policy_advisor import PolicyAdvisor


def policy_record(next_key: int) -> tuple[int, str, str, str, str, int]:
    return (next_key, "WIN", "LOSE", "WIN", "force opponent loss", 4)


def test_advice_maps_canonical_policy_to_player_two_real_move() -> None:
    state = State(
        players=(Player((4, 3), life=3), Player((2, 1), life=3)),
        current_player=1,
    )
    expected = legal_moves(state)[0]
    advisor = PolicyAdvisor(
        policy={encode_state(state): policy_record(encode_state(expected.next_state))}
    )

    advice = advisor.advice_for(state)

    assert advice is not None
    assert advice.legal_move == expected
    assert advice.state_outcome == "WIN"
    assert advice.terminal_distance == 5


def test_advice_chooses_first_equivalent_concrete_move() -> None:
    state = initial_state()
    first_move = legal_moves(state)[0]
    advisor = PolicyAdvisor(
        policy={encode_state(state): policy_record(encode_state(first_move.next_state))}
    )

    advice = advisor.advice_for(state)

    assert advice is not None
    assert advice.legal_move == first_move


def test_advice_respects_caller_candidate_order_for_equivalent_moves() -> None:
    state = initial_state()
    moves = legal_moves(state)
    advisor = PolicyAdvisor(
        policy={encode_state(state): policy_record(encode_state(moves[0].next_state))}
    )

    advice = advisor.advice_for(state, [moves[1], moves[0], moves[2], moves[3]])

    assert advice is not None
    assert advice.legal_move == moves[1]


def test_advice_returns_none_for_missing_policy_state() -> None:
    assert PolicyAdvisor(policy={}).advice_for(initial_state()) is None


def test_principal_variation_follows_both_players_real_states() -> None:
    state0 = initial_state()
    move0 = legal_moves(state0)[0]
    state1 = move0.next_state
    move1 = legal_moves(state1)[0]
    state2 = move1.next_state
    move2 = legal_moves(state2)[0]
    advisor = PolicyAdvisor(
        policy={
            encode_state(state1): policy_record(encode_state(move1.next_state)),
            encode_state(state2): policy_record(encode_state(move2.next_state)),
        }
    )

    line = advisor.principal_variation(state1, 2)

    assert [step.player_index for step in line.steps] == [1, 0]
    assert [step.advice.legal_move for step in line.steps] == [move1, move2]
    assert line.stop_reason is None


def test_principal_variation_stops_at_terminal_state() -> None:
    terminal = State(
        players=(Player((1, 1), life=3), Player((7, 8), life=0)),
        current_player=0,
    )

    line = PolicyAdvisor(policy={}).principal_variation(terminal, 3)

    assert line.steps == ()
    assert line.stop_reason == "terminal"


@pytest.mark.parametrize("viewer", [0, 1])
@pytest.mark.parametrize(
    "results, distances, order",
    [
        (["WIN", "WIN", "DRAW", "LOSE"], [5, 1, None, 12], [2, 1, 3, 4]),
        (["LOSE", "LOSE", "LOSE", "LOSE"], [2, 8, 4, 1], [2, 3, 1, 4]),
        (["WIN", "WIN", "DRAW", "UNKNOWN_FRONTIER"], [None, 3, None, None], [2, 1, 3, 4]),
    ],
)
def test_rank_moves_compares_results_and_distances_from_original_player(
    viewer: int, results: list[str], distances: list[int | None], order: list[int],
) -> None:
    own, opponent = Player((1, 2), life=3), Player((3, 4), life=3)
    state = State(players=(own, opponent) if viewer == 0 else (opponent, own), current_player=viewer)
    options = legal_moves(state)
    policy = {}
    for move, outcome, distance in zip(options, results, distances):
        reply = legal_moves(move.next_state)[0]
        opposite = {"WIN": "LOSE", "LOSE": "WIN"}.get(outcome, outcome)
        policy[encode_state(move.next_state)] = (
            encode_state(reply.next_state), opposite, outcome, opposite, "candidate", distance,
        )

    ranked = PolicyAdvisor(policy=policy).rank_moves(state, options)

    assert [item.option_number for item in ranked] == order
    for item in ranked:
        index = item.option_number - 1
        assert item.outcome == results[index]
        assert item.remaining_distance == distances[index]
        assert item.total_distance == (distances[index] + 2 if distances[index] is not None else None)
        assert item.reply is not None
        assert item.evaluated_state.current_player == viewer


@pytest.mark.parametrize("viewer", [0, 1])
def test_rank_moves_handles_immediate_win_without_policy(viewer: int) -> None:
    own, opponent = Player((3, 8), life=2, max_life=4), Player((3, 4), life=1)
    state = State(players=(own, opponent) if viewer == 0 else (opponent, own), current_player=viewer)

    ranked = PolicyAdvisor(policy={}).rank_moves(state)

    assert ranked[0].outcome == "WIN"
    assert ranked[0].reply is None
    assert ranked[0].remaining_distance == 0
    assert ranked[0].total_distance == 1
    assert len(ranked) == 6
    assert len({item.option_number for item in ranked}) == 6


@pytest.mark.parametrize("viewer", [0, 1])
def test_rank_moves_handles_opponent_winning_reply(viewer: int) -> None:
    own, opponent = Player((1, 2), life=1), Player((4, 6), life=3)
    state = State(players=(own, opponent) if viewer == 0 else (opponent, own), current_player=viewer)
    move = legal_moves(state)[1]
    reply = legal_moves(move.next_state)[3]
    advisor = PolicyAdvisor(policy={
        encode_state(move.next_state): (
            encode_state(reply.next_state), "WIN", "WIN", "WIN", "force opponent loss", 0,
        ),
    })

    item = advisor.rank_moves(state, [move])[0]

    assert item.evaluated_state.current_player == 1 - viewer
    assert item.outcome == "LOSE"
    assert item.remaining_distance == 0
    assert item.total_distance == 2


def test_rank_moves_preserves_duplicate_actions_and_missing_policy_is_unknown() -> None:
    state = initial_state()

    ranked = PolicyAdvisor(policy={}).rank_moves(state)

    assert [item.option_number for item in ranked] == [1, 2, 3, 4]
    assert all(item.outcome == "UNKNOWN_FRONTIER" and item.remaining_distance is None for item in ranked)
    assert all(item.reply is None for item in ranked)
