from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TypeAlias, cast

from game import LegalMove, State, WIN_LIFE, is_terminal, legal_moves
from graph_build import encode_state
from solver import Outcome, terminal_outcome
from tablebase_io import load_artifact


SerializedPolicyMove: TypeAlias = tuple[int, str, str, str, str, int | None]
PolicyTable: TypeAlias = dict[int, SerializedPolicyMove]


@dataclass(frozen=True)
class PolicyAdvice:
    """保存 policy 结果及其对应的具体左右手动作。"""

    legal_move: LegalMove
    state_outcome: str
    child_outcome: str
    parent_view_outcome: str
    reason: str
    remoteness: int | None

    @property
    def terminal_distance(self) -> int | None:
        """返回从当前局面到终局的操作数。"""

        if self.remoteness is None:
            return None
        return self.remoteness + 1


@dataclass(frozen=True)
class PolicyLineStep:
    """保存最佳变化线中的一个实际局面和建议动作。"""

    state: State
    player_index: int
    advice: PolicyAdvice


@dataclass(frozen=True)
class PolicyLine:
    """保存有限长度的最佳变化线和提前停止原因。"""

    steps: tuple[PolicyLineStep, ...]
    stop_reason: str | None = None


@dataclass(frozen=True)
class CandidateEvaluation:
    """保存候选动作、对手最佳回应及原行动方的后续结果。"""

    option_number: int
    legal_move: LegalMove
    reply: LegalMove | None
    evaluated_state: State
    outcome: str
    remaining_distance: int | None
    simulated_plies: int

    @property
    def total_distance(self) -> int | None:
        """排序时从当前局面计数，包含已模拟的操作。"""

        if self.remaining_distance is None:
            return None
        return self.simulated_plies + self.remaining_distance


def terminal_result_for_player(state: State, player_index: int) -> str:
    """把终局结果转换成指定实际玩家的视角。"""

    result = terminal_outcome(state)
    if result is None:
        raise ValueError("state must be terminal")
    if player_index == 1:
        result = {Outcome.WIN: Outcome.LOSE, Outcome.LOSE: Outcome.WIN}.get(result, result)
    return result.value


@dataclass(frozen=True)
class PolicyAdvisor:
    """将规范化 policy 映射回当前棋盘上的具体动作。"""

    policy: PolicyTable

    @classmethod
    def from_artifact(cls, path: str) -> PolicyAdvisor:
        """从已有 policy artifact 创建提示器。"""

        payload = load_artifact(path)
        if payload.get("kind") != "policy":
            raise ValueError(f"artifact is not a policy: {path}")
        if payload.get("win_life") != WIN_LIFE:
            raise ValueError(
                f"artifact WIN_LIFE={payload.get('win_life')} does not match current WIN_LIFE={WIN_LIFE}"
            )
        policy = payload.get("policy")
        if not isinstance(policy, dict):
            raise ValueError(f"policy artifact does not contain a policy dict: {path}")
        return cls(policy=cast(PolicyTable, policy))

    def advice_for(
        self,
        state: State,
        candidates: Sequence[LegalMove] | None = None,
    ) -> PolicyAdvice | None:
        """返回当前实际局面中的最佳具体动作。"""

        stored_move = self.policy.get(encode_state(state))
        if stored_move is None:
            return None

        next_key, state_outcome, child_outcome, parent_view, reason, remoteness = stored_move
        candidate_moves = candidates if candidates is not None else legal_moves(state)
        for legal_move in candidate_moves:
            if encode_state(legal_move.next_state) == next_key:
                return PolicyAdvice(
                    legal_move=legal_move,
                    state_outcome=state_outcome,
                    child_outcome=child_outcome,
                    parent_view_outcome=parent_view,
                    reason=reason,
                    remoteness=remoteness,
                )
        return None

    def rank_moves(
        self,
        state: State,
        candidates: Sequence[LegalMove] | None = None,
    ) -> list[CandidateEvaluation]:
        """逐项模拟对手最佳回应，再按结果与终局距离排序。"""

        options = candidates if candidates is not None else legal_moves(state)
        evaluations = [
            self.evaluate_move(state, move, option_number)
            for option_number, move in enumerate(options, start=1)
        ]

        def sort_key(item: CandidateEvaluation) -> tuple[int, bool, int, int]:
            outcome_order = {"WIN": 0, "DRAW": 1, "LOSE": 2, "UNKNOWN_FRONTIER": 3}
            distance = item.total_distance
            # 必胜越快越好，必败越久越好；未知距离放在同类已知距离之后。
            distance_order = -distance if item.outcome == "LOSE" and distance is not None else distance
            return (
                outcome_order.get(item.outcome, 3),
                distance is None and item.outcome in ("WIN", "LOSE"),
                distance_order if distance_order is not None else 0,
                item.option_number,
            )

        return sorted(evaluations, key=sort_key)

    def evaluate_move(self, state: State, move: LegalMove, option_number: int) -> CandidateEvaluation:
        """评估一次具体操作；即时终局和缺失回应分别处理。"""

        after_move = move.next_state
        viewer = state.current_player
        if is_terminal(after_move):
            return CandidateEvaluation(
                option_number, move, None, after_move,
                terminal_result_for_player(after_move, viewer), 0, 1,
            )

        reply = self.advice_for(after_move)
        if reply is None:
            return CandidateEvaluation(
                option_number, move, None, after_move, "UNKNOWN_FRONTIER", None, 1,
            )

        after_reply = reply.legal_move.next_state
        if is_terminal(after_reply):
            result = terminal_result_for_player(after_reply, viewer)
            distance = 0
        else:
            # 非终局回应已切回本方，policy 的 child_outcome 与本方视角一致。
            result = reply.child_outcome
            distance = reply.remoteness if result in ("WIN", "LOSE") else None
        return CandidateEvaluation(
            option_number, move, reply.legal_move, after_reply, result, distance, 2,
        )

    def principal_variation(self, state: State, max_plies: int) -> PolicyLine:
        """从给定局面开始，沿双方最佳行动生成有限变化线。"""

        if max_plies < 0:
            raise ValueError("max_plies must not be negative")

        current_state = state
        steps = []
        seen = set()
        for _ in range(max_plies):
            if not legal_moves(current_state):
                return PolicyLine(tuple(steps), "terminal")

            marker = (encode_state(current_state), current_state.current_player)
            if marker in seen:
                return PolicyLine(tuple(steps), "cycle")
            seen.add(marker)

            advice = self.advice_for(current_state)
            if advice is None:
                return PolicyLine(tuple(steps), "missing_policy")
            steps.append(
                PolicyLineStep(
                    state=current_state,
                    player_index=current_state.current_player,
                    advice=advice,
                )
            )
            current_state = advice.legal_move.next_state

        return PolicyLine(tuple(steps))
