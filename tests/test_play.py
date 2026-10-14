from game import Player, State, initial_state, legal_moves
from graph_build import encode_state
import pytest

from play import (
    InputCommand,
    choose_move,
    describe_move,
    display_moves,
    format_state,
    parse_args,
    run_game,
    winner_index,
)
from policy_advisor import PolicyAdvisor


def test_format_state_uses_current_player_view() -> None:
    state = State(
        players=(Player((1, 2), life=2), Player((3, 4), life=3, max_life=4)),
        current_player=1,
    )

    lines = format_state(state)

    assert lines[0] == "轮到玩家 2"
    assert "对方（玩家 1）" in lines[1]
    assert "右手=2，左手=1，生命=2/3" in lines[1]
    assert "本方（玩家 2）" in lines[2]
    assert "左手=3，右手=4，生命=3/4" in lines[2]


def test_display_moves_use_facing_order() -> None:
    state = State(players=(Player((1, 2), life=3), Player((3, 4), life=3)), current_player=0)

    moves = [legal_move.move for legal_move in display_moves(state)]

    assert [(move.own_hand, move.touched_hand) for move in moves] == [
        (0, 1),
        (0, 0),
        (1, 1),
        (1, 0),
    ]


def test_describe_move_includes_hand_result() -> None:
    state = initial_state()

    description = describe_move(state, legal_moves(state)[0])

    assert description == "用左手(1)碰对方的左手(1) -> 左手变为2"


def test_describe_self_touch_includes_effect() -> None:
    state = State(players=(Player((3, 4), life=3), Player((1, 1), life=3)), current_player=0)
    self_touch = legal_moves(state)[4]

    description = describe_move(state, self_touch)

    assert description == "用左手(3)碰自己的右手(4) -> 左手变为7；对方生命 3->2"


def test_choose_move_retries_invalid_input() -> None:
    options = legal_moves(initial_state())
    answers = iter(("not-a-number", "9", "2"))
    output = []

    selected = choose_move(options, input_func=lambda _prompt: next(answers), output_func=output.append)

    assert selected == options[1]
    assert output == ["请输入操作编号，或输入 z 悔棋、q 退出。", "请输入 1 到 4 之间的编号。"]


def test_choose_move_accepts_undo_command() -> None:
    selected = choose_move(
        legal_moves(initial_state()),
        input_func=lambda _prompt: "z",
        output_func=lambda _message: None,
    )

    assert selected is InputCommand.UNDO


def test_run_game_can_play_one_move_then_quit() -> None:
    answers = iter(("1", "q"))
    output = []

    final_state = run_game(input_func=lambda _prompt: next(answers), output_func=output.append)

    assert final_state.current_player == 1
    assert final_state.players[0].hands == (2, 1)
    assert any("轮到玩家 2" in line for line in output)
    assert output[-1] == "已退出本局游戏。"


def test_run_game_can_undo_previous_move() -> None:
    answers = iter(("1", "z", "q"))
    output = []

    final_state = run_game(input_func=lambda _prompt: next(answers), output_func=output.append)

    assert final_state == initial_state()
    assert "已返回上一局面。" in output
    assert sum(line == "轮到玩家 1" for line in output) == 2


def test_run_game_rejects_undo_at_start_state() -> None:
    answers = iter(("z", "q"))
    output = []

    final_state = run_game(input_func=lambda _prompt: next(answers), output_func=output.append)

    assert final_state == initial_state()
    assert "当前已经是本局起始局面，无法返回。" in output


def test_run_game_prints_six_options_when_current_player_has_three() -> None:
    state = State(players=(Player((3, 4), life=3), Player((1, 1), life=3)), current_player=0)
    output = []

    run_game(start_state=state, input_func=lambda _prompt: "q", output_func=output.append)

    action_lines = [line for line in output if line.startswith("  ") and ". 用" in line]
    assert len(action_lines) == 6
    assert "碰自己的右手" in action_lines[4]
    assert "碰自己的左手" in action_lines[5]


def test_run_game_prints_policy_advice() -> None:
    state = initial_state()
    best_move = legal_moves(state)[0]
    advisor = PolicyAdvisor(
        policy={
            encode_state(state): (
                encode_state(best_move.next_state),
                "WIN",
                "LOSE",
                "WIN",
                "force opponent loss",
                4,
            )
        }
    )
    output = []

    run_game(advisor=advisor, input_func=lambda _prompt: "q", output_func=output.append)

    assert any(
        line.startswith(
            "局面：必胜；策略：争取最快获胜；终局距离：最短 5 手制胜\n"
            "最佳行动：操作 1：用左手(1)碰对方的右手(1)"
        )
        for line in output
    )


def test_run_game_prints_longest_distance_for_losing_position() -> None:
    state = initial_state()
    best_move = legal_moves(state)[0]
    advisor = PolicyAdvisor(
        policy={
            encode_state(state): (
                encode_state(best_move.next_state),
                "LOSE",
                "WIN",
                "LOSE",
                "delay loss",
                7,
            )
        }
    )
    output = []

    run_game(advisor=advisor, input_func=lambda _prompt: "q", output_func=output.append)

    assert any(
        line.startswith("局面：必败；策略：尽量延缓失败；终局距离：最长 8 手后落败")
        for line in output
    )


def test_run_game_separates_display_modules_with_blank_lines() -> None:
    state = initial_state()
    best_move = legal_moves(state)[0]
    advisor = PolicyAdvisor(
        policy={
            encode_state(state): (
                encode_state(best_move.next_state),
                "WIN",
                "LOSE",
                "WIN",
                "force opponent loss",
                4,
            )
        }
    )
    events = []

    def quit_game(prompt: str) -> str:
        events.append(prompt)
        return "q"

    run_game(advisor=advisor, input_func=quit_game, output_func=events.append)

    state_end = next(index for index, line in enumerate(events) if line.startswith("  本方"))
    advice_index = next(index for index, line in enumerate(events) if line.startswith("局面："))
    option_end = next(index for index, line in enumerate(events) if line.startswith("  操作4. "))
    prompt_index = next(index for index, line in enumerate(events) if line.startswith("请选择操作"))
    assert events[state_end + 1] == ""
    assert events[advice_index + 1] == ""
    assert events[option_end + 1] == ""
    assert prompt_index == option_end + 2


def test_run_game_prints_opponent_first_in_policy_line() -> None:
    state0 = initial_state()
    move0 = legal_moves(state0)[0]
    state1 = move0.next_state
    move1 = legal_moves(state1)[0]
    state2 = move1.next_state
    move2 = legal_moves(state2)[0]
    advisor = PolicyAdvisor(
        policy={
            encode_state(state0): (
                encode_state(state1),
                "WIN",
                "LOSE",
                "WIN",
                "force opponent loss",
                3,
            ),
            encode_state(state1): (
                encode_state(state2),
                "LOSE",
                "WIN",
                "LOSE",
                "delay loss",
                2,
            ),
            encode_state(state2): (
                encode_state(move2.next_state),
                "WIN",
                "LOSE",
                "WIN",
                "force opponent loss",
                1,
            ),
        }
    )
    output = []

    run_game(
        advisor=advisor,
        line_plies=2,
        input_func=lambda _prompt: "q",
        output_func=output.append,
    )

    line_start = output.index("后续最佳变化：")
    assert output[line_start - 1] == ""
    assert output[line_start + 1].startswith("  1. 玩家 2：")
    assert output[line_start + 2].startswith("  2. 玩家 1：")


def test_run_game_prints_terminal_summary_without_next_turn() -> None:
    state = State(
        players=(Player((3, 4), life=1), Player((3, 8), life=2, max_life=4)),
        current_player=1,
    )
    output = []

    final_state = run_game(
        start_state=state,
        input_func=lambda _prompt: "1",
        output_func=output.append,
    )

    game_over = output.index("游戏结束，玩家 2 获胜！")
    assert final_state.players[0].life == 0
    assert not any(line.startswith("轮到玩家") for line in output[game_over:])
    assert output[game_over + 1] == "最终局面："
    assert "  败方（玩家 1）：右手=4，左手=3，生命=0/3" in output
    assert "  胜方（玩家 2）：左手=7，右手=8，生命=2/4" in output
    assert output[game_over + 4] == "获胜理由：玩家 1 的生命降至 0。"


def test_run_game_explains_win_life_victory() -> None:
    state = State(
        players=(Player((1, 2), life=3), Player((3, 4), life=10, max_life=10)),
        current_player=1,
    )
    output = []

    run_game(start_state=state, input_func=lambda _prompt: "q", output_func=output.append)

    assert "获胜理由：玩家 2 的生命达到胜利值 10。" in output


def test_line_argument_requires_advice() -> None:
    with pytest.raises(SystemExit):
        parse_args(["--line", "2"])


@pytest.mark.parametrize("arguments", [["--rank", "--line", "4"], ["--rank", "--advice"]])
def test_rank_mode_rejects_incompatible_arguments(arguments: list[str]) -> None:
    with pytest.raises(SystemExit):
        parse_args(arguments)


def test_rank_mode_can_be_enabled_without_advice() -> None:
    args = parse_args(["--rank"])

    assert args.rank
    assert not args.advice


def test_run_game_ranks_moves_and_keeps_input_numbers_after_undo() -> None:
    state = State(players=(Player((1, 2), life=3), Player((3, 4), life=3)), current_player=0)
    options = display_moves(state)
    # 缺失回应的候选保持未知，第二项则可从已有 policy 完成两手评估。
    after_move = options[1].next_state
    reply = legal_moves(after_move)[0]
    advisor = PolicyAdvisor(policy={
        encode_state(after_move): (
            encode_state(reply.next_state), "LOSE", "WIN", "LOSE", "delay loss", 3,
        ),
    })
    answers = iter(("1", "z", "q"))
    output = []

    final_state = run_game(
        start_state=state, advisor=advisor, rank_actions=True,
        input_func=lambda _prompt: next(answers), output_func=output.append,
    )

    assert final_state == state
    ranking = output.index("候选行动评估：")
    assert output[ranking - 1] == ""
    assert output[ranking + 1].startswith("  1. 操作2：用左手(1)碰对方的左手(3)")
    assert output[ranking + 2].startswith("      对手最佳回应：")
    assert output[ranking + 3] == "      回应后本方局面：必胜；终局距离：最短 3 手制胜"
    assert any(line.startswith("  操作1. 用左手(1)碰对方的右手(4)") for line in output)
    assert not any("最佳行动：操作" in line for line in output)
    assert output.count("候选行动评估：") == 3


def test_run_game_rank_mode_needs_an_advisor() -> None:
    with pytest.raises(ValueError):
        run_game(rank_actions=True)


def test_winner_index_detects_zero_life() -> None:
    state = State(players=(Player((1, 1), life=3), Player((7, 8), life=0)), current_player=0)

    assert winner_index(state) == 0
