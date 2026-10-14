from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from enum import Enum

from game import LegalMove, State, WIN_LIFE, initial_state, is_terminal, legal_moves
from policy_advisor import PolicyAdvice, PolicyAdvisor


HAND_NAMES = ("左手", "右手")
OUTCOME_NAMES = {
    "WIN": "必胜",
    "LOSE": "必败",
    "DRAW": "可守和",
    "UNKNOWN_FRONTIER": "结果未知",
}
REASON_NAMES = {
    "force opponent loss": "争取最快获胜",
    "preserve draw": "保持和局",
    "delay loss": "尽量延缓失败",
}
LINE_STOP_NAMES = {
    "terminal": "到达终局",
    "cycle": "检测到重复局面",
    "missing_policy": "policy 中没有后续提示",
}
InputFunction = Callable[[str], str]
OutputFunction = Callable[[str], None]


class InputCommand(Enum):
    """表示不执行碰数动作的命令行指令。"""

    QUIT = "quit"
    UNDO = "undo"


def format_state(state: State) -> list[str]:
    """按当前行动方视角生成局面说明。"""

    current = state.current_player
    opponent = 1 - current
    return [
        f"轮到玩家 {current + 1}",
        f"  对方（玩家 {opponent + 1}）：{format_player(state, opponent, facing=True)}",
        f"  本方（玩家 {current + 1}）：{format_player(state, current)}",
    ]


def format_player(state: State, player_index: int, *, facing: bool = False) -> str:
    """生成一名玩家的手牌和生命信息。"""

    player = state.players[player_index]
    if facing:
        hands = f"右手={player.hands[1]}，左手={player.hands[0]}"
    else:
        hands = f"左手={player.hands[0]}，右手={player.hands[1]}"
    return (
        f"{hands}，生命={player.life}/{player.max_life}"
    )


def display_moves(state: State) -> list[LegalMove]:
    """按面对面游玩时的视觉顺序排列动作。"""

    return sorted(
        legal_moves(state),
        key=lambda item: (
            item.move.touches_self,
            item.move.own_hand,
            -item.move.touched_hand,
        ),
    )


def describe_move(state: State, legal_move: LegalMove) -> str:
    """把一次具体动作及其效果转换成人类可读文字。"""

    move = legal_move.move
    current = state.current_player
    touched_player = current if move.touches_self else 1 - current
    current_player = state.players[current]
    touched = state.players[touched_player]
    next_current = legal_move.next_state.players[current]
    target = "自己的" if move.touches_self else "对方的"
    description = (
        f"用{HAND_NAMES[move.own_hand]}({current_player.hands[move.own_hand]})"
        f"碰{target}{HAND_NAMES[move.touched_hand]}({touched.hands[move.touched_hand]})"
        f" -> {HAND_NAMES[move.own_hand]}变为{next_current.hands[move.own_hand]}"
    )

    effects = describe_stat_changes(state, legal_move.next_state, current)
    if effects:
        description += "；" + "；".join(effects)
    return description


def describe_stat_changes(before: State, after: State, viewer: int) -> list[str]:
    """描述动作造成的生命和生命上限变化。"""

    changes = []
    for player_index, label in ((viewer, "本方"), (1 - viewer, "对方")):
        old_player = before.players[player_index]
        new_player = after.players[player_index]
        if old_player.life != new_player.life:
            changes.append(f"{label}生命 {old_player.life}->{new_player.life}")
        if old_player.max_life != new_player.max_life:
            changes.append(f"{label}生命上限 {old_player.max_life}->{new_player.max_life}")
    return changes


def describe_advice(state: State, advice: PolicyAdvice, option_number: int) -> str:
    """生成当前局面的最佳行动提示。"""

    move_text = describe_move(state, advice.legal_move)
    return (
        f"{describe_position(advice)}\n"
        f"最佳行动：操作 {option_number}"
        f"：{move_text}"
    )


def describe_position(advice: PolicyAdvice) -> str:
    """为单步建议和候选评估生成相同的当前局面摘要。"""

    outcome = OUTCOME_NAMES.get(advice.state_outcome, advice.state_outcome)
    reason = REASON_NAMES.get(advice.reason, advice.reason)
    distance = describe_terminal_distance(advice)
    return f"局面：{outcome}；策略：{reason}{distance}"


def describe_terminal_distance(advice: PolicyAdvice) -> str:
    """描述必胜或必败局面在最优对抗下的终局距离。"""

    return describe_distance(advice.state_outcome, advice.terminal_distance)


def describe_distance(outcome: str, distance: int | None) -> str:
    """格式化指定视角的终局距离，和局不显示有限手数。"""

    if outcome == "WIN":
        return f"；终局距离：最短 {distance} 手制胜" if distance is not None else "；终局距离：未知"
    if outcome == "LOSE":
        return f"；终局距离：最长 {distance} 手后落败" if distance is not None else "；终局距离：未知"
    return ""


def format_candidate_ranking(
    state: State,
    advisor: PolicyAdvisor,
    options: Sequence[LegalMove],
) -> list[str]:
    """输出候选排名，保留玩家实际输入的操作编号。"""

    lines = ["候选行动评估："]
    for rank, item in enumerate(advisor.rank_moves(state, options), start=1):
        move_text = describe_move(state, item.legal_move)
        if is_terminal(item.evaluated_state):
            result_text = "本方获胜" if item.outcome == "WIN" else "本方落败"
            if item.outcome == "DRAW":
                result_text = "和局"
            result_text = f"{result_text}（{item.simulated_plies} 手结束）"
        else:
            outcome = OUTCOME_NAMES.get(item.outcome, item.outcome)
            label = "回应后本方局面" if item.reply is not None else "本方局面"
            result_text = f"{label}：{outcome}{describe_distance(item.outcome, item.remaining_distance)}"
        if item.reply is None:
            reply_text = "直接终局" if is_terminal(item.evaluated_state) else "对手最佳回应未知"
        else:
            reply_text = f"对手最佳回应：{describe_move(item.legal_move.next_state, item.reply)}"
        lines.extend([
            f"  {rank}. 操作{item.option_number}：{move_text}",
            f"      {reply_text}",
            f"      {result_text}",
        ])
    return lines


def format_policy_line(
    advisor: PolicyAdvisor,
    start_state: State,
    max_plies: int,
) -> list[str]:
    """生成采用当前建议之后的双方最佳变化线。"""

    policy_line = advisor.principal_variation(start_state, max_plies)
    lines = ["后续最佳变化："]
    for index, step in enumerate(policy_line.steps, start=1):
        move_text = describe_move(step.state, step.advice.legal_move)
        lines.append(f"  {index}. 玩家 {step.player_index + 1}：{move_text}")
    if policy_line.stop_reason is not None:
        reason = LINE_STOP_NAMES.get(policy_line.stop_reason, policy_line.stop_reason)
        lines.append(f"  （变化线停止：{reason}）")
    return lines


def winner_index(state: State) -> int | None:
    """返回终局胜者编号；非终局返回 None。"""

    if not is_terminal(state):
        return None
    for player_index, player in enumerate(state.players):
        if player.life >= WIN_LIFE:
            return player_index
    for player_index, player in enumerate(state.players):
        if player.life <= 0:
            return 1 - player_index
    return state.current_player


def format_game_over(state: State, winner: int) -> list[str]:
    """生成不含下一回合提示的终局摘要。"""

    loser = 1 - winner
    return [
        f"游戏结束，玩家 {winner + 1} 获胜！",
        "最终局面：",
        f"  败方（玩家 {loser + 1}）：{format_player(state, loser, facing=True)}",
        f"  胜方（玩家 {winner + 1}）：{format_player(state, winner)}",
        f"获胜理由：{describe_win_reason(state, winner)}",
    ]


def describe_win_reason(state: State, winner: int) -> str:
    """根据终局生命值说明获胜条件。"""

    loser = 1 - winner
    reasons = []
    if state.players[loser].life <= 0:
        reasons.append(f"玩家 {loser + 1} 的生命降至 0")
    if state.players[winner].life >= WIN_LIFE:
        reasons.append(f"玩家 {winner + 1} 的生命达到胜利值 {WIN_LIFE}")
    if not reasons:
        return "已满足终局条件。"
    return "；".join(reasons) + "。"


def choose_move(
    options: Sequence[LegalMove],
    *,
    input_func: InputFunction,
    output_func: OutputFunction,
) -> LegalMove | InputCommand:
    """读取玩家的动作、退出或悔棋指令。"""

    while True:
        raw_choice = input_func(
            f"请选择操作（1-{len(options)}，z 返回上一局面，q 退出）："
        ).strip().lower()
        if raw_choice == "q":
            return InputCommand.QUIT
        if raw_choice == "z":
            return InputCommand.UNDO
        try:
            choice = int(raw_choice)
        except ValueError:
            output_func("请输入操作编号，或输入 z 悔棋、q 退出。")
            continue
        if 1 <= choice <= len(options):
            return options[choice - 1]
        output_func(f"请输入 1 到 {len(options)} 之间的编号。")


def run_game(
    *,
    start_state: State | None = None,
    advisor: PolicyAdvisor | None = None,
    line_plies: int = 0,
    rank_actions: bool = False,
    input_func: InputFunction = input,
    output_func: OutputFunction = print,
) -> State:
    """运行一局本地双人命令行游戏，并返回退出时的局面。"""

    if rank_actions and (advisor is None or line_plies > 0):
        raise ValueError("candidate ranking requires an advisor and cannot be combined with a policy line")
    state = start_state or initial_state()
    history: list[State] = []
    output_func("Child Game 命令行演示")
    output_func("两名玩家轮流输入操作编号；输入 z 悔棋，输入 q 退出。")

    while True:
        winner = winner_index(state)
        if winner is not None:
            output_func("")
            for line in format_game_over(state, winner):
                output_func(line)
            return state

        output_func("")
        for line in format_state(state):
            output_func(line)

        options = display_moves(state)
        output_func("")
        if advisor is not None:
            advice = advisor.advice_for(state, options)
            if rank_actions:
                output_func(describe_position(advice) if advice is not None else "局面：结果未知")
                output_func("")
                for line in format_candidate_ranking(state, advisor, options):
                    output_func(line)
            elif advice is None:
                output_func("最佳行动：当前 policy 中没有可用提示。")
            else:
                option_number = options.index(advice.legal_move) + 1
                output_func(describe_advice(state, advice, option_number))
                if line_plies > 0:
                    output_func("")
                    for line in format_policy_line(advisor, advice.legal_move.next_state, line_plies):
                        output_func(line)
            output_func("")

        output_func("可选操作：")
        for index, legal_move in enumerate(options, start=1):
            output_func(f"  操作{index}. {describe_move(state, legal_move)}")

        output_func("")
        selected = choose_move(options, input_func=input_func, output_func=output_func)
        if selected is InputCommand.QUIT:
            output_func("已退出本局游戏。")
            return state
        if selected is InputCommand.UNDO:
            if history:
                state = history.pop()
                output_func("已返回上一局面。")
            else:
                output_func("当前已经是本局起始局面，无法返回。")
            continue
        history.append(state)
        state = selected.next_state


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """读取命令行参数。"""

    parser = argparse.ArgumentParser(description="Play a local two-player Child Game match.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--advice", action="store_true", help="Show the optimal action for each turn.")
    modes.add_argument("--rank", action="store_true", help="Rank all actions after the opponent's optimal reply.")
    parser.add_argument(
        "--policy",
        default=".artifacts/policy_full.pkl",
        help="Policy artifact used by --advice or --rank.",
    )
    parser.add_argument(
        "--line",
        type=int,
        default=0,
        metavar="N",
        help="With --advice, show N optimal replies after the recommended move.",
    )
    args = parser.parse_args(argv)
    if args.line < 0:
        parser.error("--line must be zero or greater")
    if args.rank and args.line > 0:
        parser.error("--rank cannot be combined with --line")
    if args.line > 0 and not args.advice:
        parser.error("--line requires --advice")
    return args


def main() -> None:
    """命令行入口。"""

    args = parse_args()
    advisor = None
    if args.advice or args.rank:
        print(f"正在加载策略：{args.policy}")
        try:
            advisor = PolicyAdvisor.from_artifact(args.policy)
        except (OSError, ValueError) as error:
            raise SystemExit(f"无法加载策略：{error}") from error
        print("策略加载完成。")
    run_game(advisor=advisor, line_plies=args.line, rank_actions=args.rank)


if __name__ == "__main__":
    main()
