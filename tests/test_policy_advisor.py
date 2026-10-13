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
