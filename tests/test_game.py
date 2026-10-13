import pytest

from game import Player, State, apply_effect, initial_state, is_terminal, legal_moves, next_states


def test_initial_state() -> None:
    """初始局面应为双方 [1, 1]、生命 3/3、生命上限 3/3、玩家 0 行动。"""

    # 创建初始局面。
    state = initial_state()

    # 初始状态应完全符合规则设定。
    assert state == State(
        players=(
            Player(hands=(1, 1), life=3, max_life=3),
            Player(hands=(1, 1), life=3, max_life=3),
        ),
        current_player=0,
    )


@pytest.mark.parametrize(
    "state",
    [
        State(players=(Player((1, 1), 0), Player((1, 1), 3)), current_player=0),
        State(players=(Player((1, 1), 3), Player((1, 1), 0)), current_player=0),
        State(players=(Player((1, 1), 10, 10), Player((1, 1), 3)), current_player=0),
        State(players=(Player((1, 1), 3), Player((1, 1), 10, 10)), current_player=0),
    ],
)
def test_is_terminal_when_life_reaches_limit(state: State) -> None:
    """任意一方生命为 0 或达到 6 时局面终止。"""

    # 生命触达输赢线时应判定为终局。
    assert is_terminal(state)


def test_is_not_terminal_for_normal_state() -> None:
    """普通局面不应被判定为终局。"""

    # 初始局面还没有分出胜负。
    assert not is_terminal(initial_state())


@pytest.mark.parametrize("digit", [1, 2, 3, 5])
def test_apply_effect_for_unimplemented_or_passive_digits_is_noop(digit: int) -> None:
    """1、2、3、5、0 当前没有立即结算效果。"""

    # 创建一个普通测试局面。
    state = initial_state()

    # 这些数字暂时不直接改变局面。
    assert apply_effect(state, player=0, digit=digit) == state


def test_digit_4_increases_max_life() -> None:
    """数字 4 增加自己的 1 点生命上限。"""

    # 创建一个普通测试局面。
    state = initial_state()

    # 玩家 0 触发数字 4。
    next_state = apply_effect(state, player=0, digit=4)

    # 玩家 0 的生命上限应增加 1。
    assert next_state.players[0].max_life == 4

    # 玩家 0 的当前生命不应被数字 4 直接治疗。
    assert next_state.players[0].life == 3


def test_digit_4_does_not_increase_max_life_above_win_life() -> None:
    """数字 4 不应把生命上限增加到胜利线 6 以上。"""

    # 创建一个生命上限已经达到 6 的测试局面。
    state = State(
        players=(Player((1, 1), life=3, max_life=10), Player((1, 1), life=3)),
        current_player=0,
    )

    # 玩家 0 触发数字 4。
    next_state = apply_effect(state, player=0, digit=4)

    # 玩家 0 的生命上限应保持为 6。
    assert next_state.players[0].max_life == 10


def test_digit_6_heals_without_exceeding_max_life() -> None:
    """数字 6 增加自己的 1 点生命，但不能超过生命上限。"""

    # 创建一个生命低于上限的测试局面。
    state = State(
        players=(Player((1, 1), life=2, max_life=4), Player((1, 1), life=3)),
        current_player=0,
    )

    # 玩家 0 触发数字 6。
    healed_state = apply_effect(state, player=0, digit=6)

    # 玩家 0 应恢复 1 点生命。
    assert healed_state.players[0].life == 3

    # 再次触发数字 6 不能超过上限 4。
    capped_state = apply_effect(healed_state, player=0, digit=6, multiplier=5)

    # 玩家 0 的生命应被生命上限截断。
    assert capped_state.players[0].life == 4


def test_digit_7_attacks_opponent_for_one_life() -> None:
    """数字 7 让对方扣 1 点生命。"""

    # 创建一个普通测试局面。
    state = initial_state()

    # 玩家 0 触发数字 7。
    next_state = apply_effect(state, player=0, digit=7)

    # 玩家 1 应扣 1 点生命。
    assert next_state.players[1].life == 2


def test_digit_8_attacks_opponent_for_two_life() -> None:
    """数字 8 让对方扣 2 点生命。"""

    # 创建一个普通测试局面。
    state = initial_state()

    # 玩家 0 触发数字 8。
    next_state = apply_effect(state, player=0, digit=8)

    # 玩家 1 应扣 2 点生命。
    assert next_state.players[1].life == 1


def test_one_defense_blocks_digit_7_damage() -> None:
    """防守方有一个 5 时，数字 7 的攻击 1 不造成伤害。"""

    # 创建一个防守方有一个 5 的测试局面。
    state = State(players=(Player((1, 1), life=3), Player((5, 1), life=3)), current_player=0)

    # 玩家 0 触发数字 7 攻击玩家 1。
    next_state = apply_effect(state, player=0, digit=7)

    # 玩家 1 有一个 5，因此不应掉血。
    assert next_state.players[1].life == 3


def test_one_defense_reduces_digit_8_damage_to_one() -> None:
    """防守方有一个 5 时，数字 8 的攻击 2 只造成 1 点伤害。"""

    # 创建一个防守方有一个 5 的测试局面。
    state = State(players=(Player((1, 1), life=3), Player((5, 1), life=3)), current_player=0)

    # 玩家 0 触发数字 8 攻击玩家 1。
    next_state = apply_effect(state, player=0, digit=8)

    # 玩家 1 有一个 5，因此只应扣 1 点生命。
    assert next_state.players[1].life == 2


@pytest.mark.parametrize("digit", [7, 8])
def test_two_defenses_block_digit_7_and_digit_8_damage(digit: int) -> None:
    """防守方有两个 5 时，数字 7 和数字 8 都不造成伤害。"""

    # 创建一个防守方有两个 5 的测试局面。
    state = State(players=(Player((1, 1), life=3), Player((5, 5), life=3)), current_player=0)

    # 玩家 0 触发攻击数字。
    next_state = apply_effect(state, player=0, digit=digit)

    # 玩家 1 有两个 5，因此不应掉血。
    assert next_state.players[1].life == 3


def test_digit_9_steals_one_life_from_opponent() -> None:
    """数字 9 从对方窃取 1 点生命。"""

    # 创建一个玩家 0 有回血空间的测试局面。
    state = State(
        players=(Player((1, 1), life=2, max_life=4), Player((1, 1), life=3)),
        current_player=0,
    )

    # 玩家 0 触发数字 9。
    next_state = apply_effect(state, player=0, digit=9)

    # 玩家 0 应获得 1 点生命。
    assert next_state.players[0].life == 3

    # 玩家 1 应失去 1 点生命。
    assert next_state.players[1].life == 2


def test_digit_9_heal_is_limited_by_max_life() -> None:
    """数字 9 增加自己的生命时也不能超过生命上限。"""

    # 创建一个玩家 0 已满血的测试局面。
    state = State(
        players=(Player((1, 1), life=3, max_life=3), Player((1, 1), life=3)),
        current_player=0,
    )

    # 玩家 0 触发数字 9。
    next_state = apply_effect(state, player=0, digit=9)

    # 玩家 0 生命已满，不应超过上限。
    assert next_state.players[0].life == 3

    # 玩家 1 仍然会被窃取 1 点生命。
    assert next_state.players[1].life == 2


def test_digit_0_reduces_opponent_max_life() -> None:
    """数字 0 扣除对方 1 点生命上限。"""

    # 创建一个对方没有满血的测试局面。
    state = State(
        players=(Player((1, 1), life=3), Player((1, 1), life=2, max_life=3)),
        current_player=0,
    )

    # 玩家 0 触发数字 0。
    next_state = apply_effect(state, player=0, digit=0)

    # 玩家 1 的生命上限应减少 1。
    assert next_state.players[1].max_life == 2

    # 玩家 1 没有超过新上限时，当前生命不额外减少。
    assert next_state.players[1].life == 2


def test_digit_0_reduces_life_when_opponent_is_full_life() -> None:
    """数字 0 扣除满血对方的生命上限时，也会同步扣除当前生命。"""

    # 创建一个对方满血的测试局面。
    state = State(
        players=(Player((1, 1), life=3), Player((1, 1), life=3, max_life=3)),
        current_player=0,
    )

    # 玩家 0 触发数字 0。
    next_state = apply_effect(state, player=0, digit=0)

    # 玩家 1 的生命上限应减少 1。
    assert next_state.players[1].max_life == 2

    # 玩家 1 原本满血，因此当前生命也应降到新上限。
    assert next_state.players[1].life == 2


def test_touching_opponent_zero_retriggers_digit_4_effect() -> None:
    """自己的 4 碰向对方的 0 时，应再次触发生命上限增加。"""

    # 创建一个玩家 0 有 4、玩家 1 有 0 的测试局面。
    state = State(players=(Player((4, 1), life=3), Player((0, 1), life=3)), current_player=0)

    # 枚举该局面的所有后继。
    states = next_states(state)

    # 4 加 0 仍为 4，因此玩家 0 应再次增加生命上限。
    assert any(next_state.players[0].hands == (4, 1) and next_state.players[0].max_life == 4 for next_state in states)


def test_touching_opponent_zero_retriggers_digit_6_effect() -> None:
    """自己的 6 碰向对方的 0 时，应再次触发回血。"""

    # 创建一个玩家 0 有 6 且未满血、玩家 1 有 0 的测试局面。
    state = State(
        players=(Player((6, 1), life=2, max_life=3), Player((0, 1), life=3)),
        current_player=0,
    )

    # 枚举该局面的所有后继。
    states = next_states(state)

    # 6 加 0 仍为 6，因此玩家 0 应恢复 1 点生命。
    assert any(next_state.players[0].hands == (6, 1) and next_state.players[0].life == 3 for next_state in states)


def test_touching_opponent_zero_retriggers_digit_7_effect() -> None:
    """自己的 7 碰向对方的 0 时，应再次触发攻击 1。"""

    # 创建一个玩家 0 有 7、玩家 1 有 0 的测试局面。
    state = State(players=(Player((7, 1), life=3), Player((0, 1), life=3)), current_player=0)

    # 枚举该局面的所有后继。
    states = next_states(state)

    # 7 加 0 仍为 7，因此玩家 1 应受到 1 点伤害。
    assert any(next_state.players[0].hands == (7, 1) and next_state.players[1].life == 2 for next_state in states)


def test_touching_opponent_zero_retriggers_digit_8_effect() -> None:
    """自己的 8 碰向对方的 0 时，应再次触发攻击 2。"""

    # 创建一个玩家 0 有 8、玩家 1 有 0 的测试局面。
    state = State(players=(Player((8, 1), life=3), Player((0, 1), life=3)), current_player=0)

    # 枚举该局面的所有后继。
    states = next_states(state)

    # 8 加 0 仍为 8，因此玩家 1 应受到 2 点伤害。
    assert any(next_state.players[0].hands == (8, 1) and next_state.players[1].life == 1 for next_state in states)


def test_touching_opponent_zero_does_not_retrigger_digit_9_effect() -> None:
    """自己的 9 碰向对方的 0 时，不应再次触发窃取生命。"""

    # 创建一个玩家 0 有 9 且有回血空间、玩家 1 有 0 的测试局面。
    state = State(
        players=(Player((9, 1), life=2, max_life=4), Player((0, 1), life=3)),
        current_player=0,
    )

    # 枚举该局面的所有后继。
    states = next_states(state)

    # 9 加 0 仍为 9，但不应触发窃取生命。
    assert any(
        next_state.players[0].hands == (9, 1)
        and next_state.players[0].life == 2
        and next_state.players[1].life == 3
        for next_state in states
    )

    # 同一个 9 碰 0 的结果中，不应出现窃取后的生命变化。
    assert not any(
        next_state.players[0].hands == (9, 1)
        and next_state.players[0].life == 3
        and next_state.players[1].life == 2
        for next_state in states
    )


def test_touching_opponent_zero_does_not_retrigger_digit_0_effect() -> None:
    """自己的 0 碰向对方的 0 时，不应再次触发扣上限。"""

    # 创建一个双方都有 0 的测试局面。
    state = State(players=(Player((0, 1), life=3), Player((0, 1), life=3)), current_player=0)

    # 枚举该局面的所有后继。
    states = next_states(state)

    # 0 加 0 仍为 0，但不应扣除玩家 1 的生命上限。
    assert any(
        next_state.players[0].hands == (0, 1)
        and next_state.players[1].life == 3
        and next_state.players[1].max_life == 3
        for next_state in states
    )


def test_making_zero_without_touching_opponent_zero_triggers_digit_0_effect() -> None:
    """不是碰向对方 0 而产生 0 时，应正常触发数字 0 效果。"""

    # 创建一个 9 加 1 会得到 0 的测试局面。
    state = State(players=(Player((9, 1), life=3), Player((1, 2), life=3)), current_player=0)

    # 枚举该局面的所有后继。
    states = next_states(state)

    # 9 加 1 得到 0，应扣除玩家 1 的生命上限并同步扣血。
    assert any(
        next_state.players[0].hands == (0, 1)
        and next_state.players[1].life == 2
        and next_state.players[1].max_life == 2
        for next_state in states
    )


def test_next_states_from_initial_state() -> None:
    """初始局面有 4 个普通操作，都会把玩家 0 的一只手变为 2。"""

    # 枚举初始局面的所有后继。
    states = next_states(initial_state())

    # 初始局面的四种选择都应被枚举。
    assert len(states) == 4

    # 非终局后应切换到玩家 1。
    assert all(state.current_player == 1 for state in states)

    # 玩家 0 的其中一只手应变为 2。
    assert {state.players[0].hands for state in states} == {(2, 1), (1, 2)}

    # 玩家 1 的手牌不应被普通操作改变。
    assert all(state.players[1].hands == (1, 1) for state in states)

    # 初始操作只触发数字 2，因此双方生命不变。
    assert all(player.life == 3 for state in states for player in state.players)


def test_legal_moves_preserve_next_states_order() -> None:
    """动作层应与原有后继状态接口保持一致。"""

    state = initial_state()

    assert [legal_move.next_state for legal_move in legal_moves(state)] == next_states(state)


def test_legal_moves_describe_normal_hand_choices() -> None:
    """普通动作应记录自己的手和被碰的对手手。"""

    moves = [legal_move.move for legal_move in legal_moves(initial_state())]

    assert [(move.own_hand, move.touched_hand, move.touches_self) for move in moves] == [
        (0, 0, False),
        (0, 1, False),
        (1, 0, False),
        (1, 1, False),
    ]


def test_next_states_includes_self_touch_when_current_player_has_three() -> None:
    """当前玩家有数字 3 时，应额外允许自己左碰右或右碰左。"""

    # 创建一个当前玩家拥有数字 3 的测试局面。
    state = State(players=(Player((3, 4), life=3), Player((1, 1), life=3)), current_player=0)

    # 枚举该局面的所有后继。
    states = next_states(state)

    # 4 个普通操作加 2 个自己碰自己的操作。
    assert len(states) == 6

    # 左手 3 加右手 4 后应变为 7，并触发攻击 1。
    assert any(
        next_state.players[0].hands == (7, 4) and next_state.players[1].life == 2
        for next_state in states
    )

    # 右手 4 加左手 3 后应变为 7，并触发攻击 1。
    assert any(
        next_state.players[0].hands == (3, 7) and next_state.players[1].life == 2
        for next_state in states
    )


def test_legal_moves_describe_self_touch_when_current_player_has_three() -> None:
    """数字 3 解锁的两个动作应标记为自己碰自己。"""

    state = State(players=(Player((3, 4), life=3), Player((1, 1), life=3)), current_player=0)
    moves = [legal_move.move for legal_move in legal_moves(state)]

    assert [(move.own_hand, move.touched_hand) for move in moves if move.touches_self] == [(0, 1), (1, 0)]


def test_next_states_returns_empty_for_terminal_state() -> None:
    """终局不再继续生成后继局面。"""

    # 创建一个已经结束的局面。
    state = State(players=(Player((1, 1), 0), Player((1, 1), 3)), current_player=0)

    # 终局没有后继状态。
    assert next_states(state) == []


def test_next_states_uses_last_digit() -> None:
    """相加结果应取个位数。"""

    # 创建一个会产生两位数相加结果的局面。
    state = State(players=(Player((9, 1), 3), Player((8, 1), 3)), current_player=0)

    # 枚举该局面的所有后继。
    states = next_states(state)

    # 9 加 8 后应取个位得到 7。
    assert any(next_state.players[0].hands == (7, 1) for next_state in states)
