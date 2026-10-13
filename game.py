from dataclasses import dataclass, replace


HAND_COUNT = 2
MIN_DIGIT = 0
MAX_DIGIT = 9
INITIAL_LIFE = 3
LOSE_LIFE = 0
WIN_LIFE = 10


@dataclass(frozen=True)
class Player:
    """保存一名玩家的双手数字、当前生命和生命上限。"""

    hands: tuple[int, int]
    life: int
    max_life: int = INITIAL_LIFE

    def __post_init__(self) -> None:
        """检查玩家数据是否满足基础规则。"""

        # 玩家必须始终有左右两只手。
        if len(self.hands) != HAND_COUNT:
            raise ValueError("player must have exactly two hands")

        # 每只手的数字必须保持在 0-9。
        for digit in self.hands:
            _validate_digit(digit)

        # 生命值不能小于 0。
        if self.life < 0:
            raise ValueError("life must not be negative")

        # 生命上限不能小于 1。
        if self.max_life < 1:
            raise ValueError("max_life must be at least 1")


@dataclass(frozen=True)
class State:
    """保存完整局面，包含双方玩家和当前行动方。"""

    players: tuple[Player, Player]
    current_player: int

    def __post_init__(self) -> None:
        """检查局面数据是否满足基础规则。"""

        # 局面必须正好包含两名玩家。
        if len(self.players) != 2:
            raise ValueError("state must have exactly two players")

        # 当前行动方只能是玩家 0 或玩家 1。
        _validate_player_index(self.current_player)


@dataclass(frozen=True)
class Move:
    """描述当前玩家的一次碰数动作。"""

    own_hand: int
    touched_hand: int
    touches_self: bool = False

    def __post_init__(self) -> None:
        """检查动作引用的手是否合法。"""

        _validate_hand_index(self.own_hand)
        _validate_hand_index(self.touched_hand)
        if self.touches_self and self.own_hand == self.touched_hand:
            raise ValueError("a hand cannot touch itself")


@dataclass(frozen=True)
class LegalMove:
    """将一个可选动作和执行后的局面放在一起。"""

    move: Move
    next_state: State


def initial_state() -> State:
    """创建游戏初始局面。"""

    # 初始双方都是 [1, 1]，生命和生命上限都是 3。
    return State(
        players=(
            Player(hands=(1, 1), life=INITIAL_LIFE, max_life=INITIAL_LIFE),
            Player(hands=(1, 1), life=INITIAL_LIFE, max_life=INITIAL_LIFE),
        ),
        current_player=0,
    )


def is_terminal(state: State) -> bool:
    """判断局面是否已经分出胜负。"""

    # 任意一方生命为 0 或生命达到胜利值，游戏结束。
    return any(player.life <= LOSE_LIFE or player.life >= WIN_LIFE for player in state.players)


def apply_effect(state: State, player: int, digit: int, multiplier: int = 1) -> State:
    """根据新数字触发效果，并返回效果结算后的新局面。"""

    # 效果发动者必须是有效玩家。
    _validate_player_index(player)

    # 触发数字必须保持在 0-9。
    _validate_digit(digit)

    # 倍率至少为 1，方便之后扩展连锁或强化效果。
    if multiplier < 1:
        raise ValueError("multiplier must be at least 1")

    # 1、2 没有效果。
    if digit in (1, 2):
        return state

    # 3 的效果体现在 next_states 里：下次行动可选择自己碰自己。
    if digit == 3:
        return state

    # 4 增加自己的 1 点生命上限。
    if digit == 4:
        return _change_max_life(state, player, multiplier)

    # 5 是防御效果，当前阶段先保留为无效果。
    if digit == 5:
        return state

    # 6 增加自己的 1 点生命，但不能超过生命上限。
    if digit == 6:
        return _change_life(state, player, multiplier)

    # 7 对对方造成 1 点伤害。
    if digit == 7:
        return _damage_player(state, 1 - player, multiplier)

    # 8 对对方造成 2 点伤害。
    if digit == 8:
        return _damage_player(state, 1 - player, 2 * multiplier)

    # 9 从对方窃取 1 点生命，并且自己的生命仍受上限限制。
    if digit == 9:
        return _steal_life(state, player, multiplier)

    # 0 扣除对方 1 点生命上限。
    return _change_max_life(state, 1 - player, -multiplier)


def legal_moves(state: State) -> list[LegalMove]:
    """枚举当前玩家的具体动作及其执行后的局面。"""

    # 终局不再生成后继局面。
    if is_terminal(state):
        return []

    # 当前行动方是发起操作和触发效果的玩家。
    current = state.current_player

    # 对手用于普通碰数操作。
    opponent = 1 - current

    # 动作列表保留结果相同的选项，因为左右手对玩家仍是不同选择。
    moves = []

    # 普通操作：选择自己一只手，碰对方一只手。
    for own_hand in range(HAND_COUNT):
        for opponent_hand in range(HAND_COUNT):
            move = Move(own_hand=own_hand, touched_hand=opponent_hand)
            moves.append(
                LegalMove(
                    move=move,
                    next_state=_touch_and_finish_turn(
                        state,
                        current,
                        current,
                        own_hand,
                        opponent,
                        opponent_hand,
                    ),
                )
            )

    # 如果当前玩家有一只手是 3，可以额外选择左手加右手或右手加左手。
    if 3 in state.players[current].hands:
        for own_hand, touched_hand in ((0, 1), (1, 0)):
            move = Move(own_hand=own_hand, touched_hand=touched_hand, touches_self=True)
            moves.append(
                LegalMove(
                    move=move,
                    next_state=_touch_and_finish_turn(
                        state,
                        current,
                        current,
                        own_hand,
                        current,
                        touched_hand,
                    ),
                )
            )

    return moves


def next_states(state: State) -> list[State]:
    """枚举当前玩家所有合法操作后的局面。"""

    return [legal_move.next_state for legal_move in legal_moves(state)]


def _touch_and_finish_turn(
    state: State,
    actor: int,
    target_player: int,
    target_hand: int,
    source_player: int,
    source_hand: int,
) -> State:
    """执行一次碰数操作，触发效果，并在非终局时切换行动方。"""

    # 记录目标手原本的数字，用于判断碰向 0 时是否允许重复触发。
    target_digit = state.players[target_player].hands[target_hand]

    # 记录来源手原本的数字，用于识别“碰向对方的 0”。
    source_digit = state.players[source_player].hands[source_hand]

    # 新数字由目标手和来源手相加后取个位。
    next_digit = (target_digit + source_digit) % 10

    # 先把新数字写回目标手。
    next_state = _replace_hand(state, target_player, target_hand, next_digit)

    # 允许触发时，再由行动者根据新数字结算效果。
    if _should_apply_effect_after_touch(target_player, source_player, source_digit, next_digit):
        next_state = apply_effect(next_state, actor, next_digit)

    # 如果效果已经造成终局，就保留当前行动方便于分析胜负来源。
    if is_terminal(next_state):
        return next_state

    # 普通回合结束后切换到另一名玩家。
    return replace(next_state, current_player=1 - actor)


def _should_apply_effect_after_touch(
    target_player: int,
    source_player: int,
    source_digit: int,
    next_digit: int,
) -> bool:
    """判断一次碰数后是否应该触发数字效果。"""

    # 自己碰向对方的 0 时，只有 4、6、7、8 可以重复触发效果。
    if target_player != source_player and source_digit == 0:
        return next_digit in (4, 6, 7, 8)

    # 其他碰数结果按新数字正常触发效果。
    return True


def _replace_hand(state: State, player: int, hand: int, digit: int) -> State:
    """返回更新指定玩家指定手数字后的新局面。"""

    # 玩家编号必须有效。
    _validate_player_index(player)

    # 手编号必须有效。
    _validate_hand_index(hand)

    # 新手牌数字必须有效。
    _validate_digit(digit)

    # 复制玩家列表，避免修改原局面。
    players = list(state.players)

    # 复制双手数字，避免修改原玩家。
    hands = list(players[player].hands)

    # 更新指定手的数字。
    hands[hand] = digit

    # 替换指定玩家并保留其他字段。
    players[player] = replace(players[player], hands=tuple(hands))

    # 返回新的不可变局面。
    return replace(state, players=tuple(players))


def _change_life(state: State, player: int, amount: int) -> State:
    """返回指定玩家生命变化后的新局面。"""

    # 玩家编号必须有效。
    _validate_player_index(player)

    # 复制玩家列表，避免修改原局面。
    players = list(state.players)

    # 取出需要调整生命的玩家。
    target = players[player]

    # 生命变化后不能小于 0，也不能超过生命上限。
    next_life = min(target.max_life, max(LOSE_LIFE, target.life + amount))

    # 写回生命变化后的玩家。
    players[player] = replace(target, life=next_life)

    # 返回新的不可变局面。
    return replace(state, players=tuple(players))


def _damage_player(state: State, player: int, damage: int) -> State:
    """返回指定玩家受到防御结算后伤害的新局面。"""

    # 玩家编号必须有效。
    _validate_player_index(player)

    # 伤害不能是负数。
    if damage < 0:
        raise ValueError("damage must not be negative")

    # 先根据防守方手上的 5 计算实际伤害。
    actual_damage = _apply_defense(state.players[player], damage)

    # 防御完全抵消伤害时，局面不变。
    if actual_damage == 0:
        return state

    # 按实际伤害扣除防守方生命。
    return _change_life(state, player, -actual_damage)


def _apply_defense(player: Player, damage: int) -> int:
    """根据防守方数字 5 的数量返回实际伤害。"""

    # 防守方手上 5 的数量决定减伤幅度。
    defense_count = player.hands.count(5)

    # 两个 5 可以完全抵消攻击 1 和攻击 2。
    if defense_count >= 2:
        return 0

    # 一个 5 可以让攻击 1 变 0，让攻击 2 变 1。
    if defense_count == 1:
        return max(0, damage - 1)

    # 没有 5 时承受完整伤害。
    return damage


def _change_max_life(state: State, player: int, amount: int) -> State:
    """返回指定玩家生命上限变化后的新局面。"""

    # 玩家编号必须有效。
    _validate_player_index(player)

    # 复制玩家列表，避免修改原局面。
    players = list(state.players)

    # 取出需要调整生命上限的玩家。
    target = players[player]

    # 生命上限变化后保持在有效范围内，避免状态空间无限增长。
    next_max_life = min(WIN_LIFE, max(1, target.max_life + amount))

    # 当前生命不能超过新的生命上限，满血扣上限时会同步扣血。
    next_life = min(target.life, next_max_life)

    # 写回生命上限和可能被压低的当前生命。
    players[player] = replace(target, life=next_life, max_life=next_max_life)

    # 返回新的不可变局面。
    return replace(state, players=tuple(players))


def _steal_life(state: State, player: int, amount: int) -> State:
    """返回指定玩家从对手窃取生命后的新局面。"""

    # 玩家编号必须有效。
    _validate_player_index(player)

    # 对手是被窃取生命的一方。
    opponent = 1 - player

    # 实际可窃取量不能超过对方当前生命。
    stolen = min(amount, state.players[opponent].life)

    # 先扣除对方生命。
    next_state = _change_life(state, opponent, -stolen)

    # 再给自己增加实际窃取到的生命。
    return _change_life(next_state, player, stolen)


def _validate_player_index(player: int) -> None:
    """检查玩家编号是否有效。"""

    # 玩家编号只能是 0 或 1。
    if player not in (0, 1):
        raise ValueError("player must be 0 or 1")


def _validate_hand_index(hand: int) -> None:
    """检查手的编号是否有效。"""

    # 手编号只能是 0 或 1。
    if hand not in (0, 1):
        raise ValueError("hand must be 0 or 1")


def _validate_digit(digit: int) -> None:
    """检查数字是否在 0-9 范围内。"""

    # 手上数字只能在 0-9 范围内。
    if not MIN_DIGIT <= digit <= MAX_DIGIT:
        raise ValueError("digit must be between 0 and 9")
