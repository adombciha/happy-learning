"""Black-box unit tests for the pure-Python rule-based reasoning puzzle engine."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from app.schemas import RuleGridPayload, TowerHanoiPayload
from app.services.puzzle_engine import (
    DEFAULT_RULE_FEEDBACK_CATALOG,
    MAX_UNDO_STACK_LEN,
    MAX_VISIT_COUNTS_KEYS,
    apply_action,
    canonical_state_hash,
    compute_logic_slot_score,
    initial_puzzle_state,
    sanitize_variant_for_client,
    solve_rule_grid_unique_naked_single,
)


def _make_hanoi_variant(
    disk_count: int = 2,
    start_peg: int = 0,
    goal_peg: int = 2,
    *,
    milestones: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    pegs: list[list[int]] = [[], [], []]
    pegs[start_peg] = list(range(disk_count, 0, -1))
    optimal_steps = (1 << disk_count) - 1
    if milestones is None and disk_count == 4:
        milestones = [
            {"id": 1, "kind": "goal_prefix", "disks": [4]},
            {"id": 2, "kind": "goal_prefix", "disks": [4, 3]},
            {"id": 3, "kind": "goal_prefix", "disks": [4, 3, 2]},
        ]
    payload = TowerHanoiPayload(
        disk_count=disk_count,  # type: ignore[arg-type]
        start_peg=start_peg,  # type: ignore[arg-type]
        goal_peg=goal_peg,  # type: ignore[arg-type]
        initial_pegs=pegs,
        optimal_steps=optimal_steps,
        milestone_thresholds=milestones or [],
        rule_badge_ids=["badge_big_on_small", "badge_top_only"],
        rule_check_templates=[
            {
                "check_id": "chk_big_on_small",
                "rule_id": "RULE_BIG_ON_SMALL",
                "prompt_cue": DEFAULT_RULE_FEEDBACK_CATALOG["RULE_BIG_ON_SMALL"]["cue"],
                "options": [
                    {
                        "option_id": "opt_correct",
                        "visual_kind": "hanoi_pair",
                        "visual_payload": {"top": 1, "bottom": 2},
                        "is_correct": True,
                    },
                    {
                        "option_id": "opt_wrong",
                        "visual_kind": "hanoi_pair",
                        "visual_payload": {"top": 2, "bottom": 1},
                        "is_correct": False,
                    },
                ],
            },
            {
                "check_id": "chk_top_only",
                "rule_id": "RULE_TOP_ONLY",
                "prompt_cue": DEFAULT_RULE_FEEDBACK_CATALOG["RULE_TOP_ONLY"]["cue"],
                "options": [
                    {
                        "option_id": "opt_correct",
                        "visual_kind": "hanoi_pair",
                        "visual_payload": {"take_top": True},
                        "is_correct": True,
                    },
                    {
                        "option_id": "opt_wrong",
                        "visual_kind": "hanoi_pair",
                        "visual_payload": {"take_top": False},
                        "is_correct": False,
                    },
                ],
            },
        ],
    )
    return {
        "variant_id": f"v_hanoi_{disk_count}d_{start_peg}_{goal_peg}",
        "interaction_type": "tower_hanoi_v1",
        "payload": payload.model_dump(),
    }


def _hanoi_optimal_moves(n: int, src: int, dst: int, aux: int) -> list[tuple[int, int]]:
    if n == 0:
        return []
    return (
        _hanoi_optimal_moves(n - 1, src, aux, dst)
        + [(src, dst)]
        + _hanoi_optimal_moves(n - 1, aux, dst, src)
    )


def _make_grid3_variant(*, with_blocked: bool = False) -> dict[str, Any]:
    solution = [
        ["fish", "apple", "star"],
        ["apple", None if with_blocked else "star", "fish"],
        ["star", "fish", "apple"],
    ]
    blocked = [{"row": 1, "col": 1}] if with_blocked else []
    payload = RuleGridPayload(
        grid_size=3,
        subgrid_shape=None,
        symbol_set=["fish", "apple", "star"],
        given_cells=[
            {"row": 0, "col": 0, "symbol": "fish"},
            {"row": 0, "col": 1, "symbol": "apple"},
            {"row": 1, "col": 0, "symbol": "apple"},
            {"row": 2, "col": 1, "symbol": "fish"},
        ],
        blocked_cells=blocked,
        solution_grid=solution,
        optimal_steps=4 if with_blocked else 5,
        rule_badge_ids=["badge_row_dup", "badge_col_dup", "badge_cell_blocked"],
        rule_check_templates=[
            {
                "check_id": "chk_row_dup",
                "rule_id": "RULE_ROW_DUP",
                "prompt_cue": DEFAULT_RULE_FEEDBACK_CATALOG["RULE_ROW_DUP"]["cue"],
                "options": [
                    {"option_id": "opt_ok", "is_correct": True},
                    {"option_id": "opt_bad", "is_correct": False},
                ],
            }
        ],
    )
    return {
        "variant_id": "v_grid3_blocked" if with_blocked else "v_grid3_easy",
        "interaction_type": "rule_grid_v1",
        "payload": payload.model_dump(),
    }


def _make_grid4_variant() -> dict[str, Any]:
    solution = [
        ["fish", "apple", "star", "bell"],
        ["star", "bell", "fish", "apple"],
        ["apple", "fish", "bell", "star"],
        ["bell", "star", "apple", "fish"],
    ]
    payload = RuleGridPayload(
        grid_size=4,
        subgrid_shape=(2, 2),
        symbol_set=["fish", "apple", "star", "bell"],
        given_cells=[
            {"row": 0, "col": 0, "symbol": "fish"},
            {"row": 0, "col": 1, "symbol": "apple"},
            {"row": 0, "col": 2, "symbol": "star"},
            {"row": 1, "col": 0, "symbol": "star"},
            {"row": 1, "col": 2, "symbol": "fish"},
            {"row": 2, "col": 0, "symbol": "apple"},
            {"row": 2, "col": 3, "symbol": "star"},
            {"row": 3, "col": 2, "symbol": "apple"},
        ],
        blocked_cells=[],
        solution_grid=solution,
        optimal_steps=8,
        rule_badge_ids=["badge_row_dup", "badge_col_dup", "badge_box_dup"],
        rule_check_templates=[],
    )
    return {
        "variant_id": "v_grid4_easy",
        "interaction_type": "rule_grid_v1",
        "payload": payload.model_dump(),
    }


# ---------------------------------------------------------------------------
# Tower of Hanoi (tower_hanoi_v1)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("disk_count,expected_steps", [(2, 3), (3, 7), (4, 15)])
def test_hanoi_optimal_solve_and_milestones(disk_count: int, expected_steps: int) -> None:
    variant = _make_hanoi_variant(disk_count=disk_count, start_peg=0, goal_peg=2)
    state = initial_puzzle_state(variant)
    moves = _hanoi_optimal_moves(disk_count, 0, 2, 1)
    assert len(moves) == expected_steps

    statuses: list[str] = []
    res = None
    for src, dst in moves:
        res = apply_action(
            variant,
            state,
            {"action": "move", "from_peg": src, "to_peg": dst},
            DEFAULT_RULE_FEEDBACK_CATALOG,
        )
        state = res.puzzle_state
        statuses.append(res.step_status)
        assert res.is_correct is True

    assert res is not None
    assert res.board_step_seq == expected_steps
    # Final step must resolve as solved (checked before milestone_thresholds)
    assert statuses[-1] == "solved"
    assert res.slot_score == 1.0
    assert res.board_state["pegs"][2] == list(range(disk_count, 0, -1))

    if disk_count == 4:
        # Milestones [4], [4,3], [4,3,2] are reached along the 15-step optimal path
        assert statuses.count("milestone_reached") == 3
        assert state["reached_milestones"] == [1, 2, 3]


def test_hanoi_milestones_do_not_lock_undo_or_retrigger() -> None:
    variant = _make_hanoi_variant(disk_count=4, start_peg=0, goal_peg=2)
    state = initial_puzzle_state(variant)
    moves = _hanoi_optimal_moves(4, 0, 2, 1)

    milestone_step_idx = None
    for idx, (src, dst) in enumerate(moves):
        res = apply_action(variant, state, {"action": "move", "from_peg": src, "to_peg": dst})
        state = res.puzzle_state
        if res.step_status == "milestone_reached":
            milestone_step_idx = idx
            break

    assert milestone_step_idx is not None
    assert state["reached_milestones"] == [1]

    # Undo immediately after reaching milestone 1 must succeed
    undo_res = apply_action(variant, state, {"action": "undo"})
    assert undo_res.step_status == "applied"
    assert undo_res.is_correct is True
    assert undo_res.puzzle_state["reached_milestones"] == [1]

    # Re-applying the same move must NOT re-trigger milestone 1
    src, dst = moves[milestone_step_idx]
    reapply = apply_action(
        variant,
        undo_res.puzzle_state,
        {"action": "move", "from_peg": src, "to_peg": dst},
    )
    assert reapply.step_status == "applied"
    assert reapply.puzzle_state["reached_milestones"] == [1]


@pytest.mark.parametrize(
    "move_action",
    [
        {"action": "move", "from_peg": 1, "to_peg": 2},  # empty peg
        {"action": "move", "from_peg": 0, "to_peg": 0},  # same peg
        {"action": "move", "from_peg": 0, "to_peg": 2, "selected_disk": 3},  # non-top disk
    ],
)
def test_hanoi_rule_top_only_violations(move_action: dict[str, Any]) -> None:
    variant = _make_hanoi_variant(disk_count=3, start_peg=0, goal_peg=2)
    state = initial_puzzle_state(variant)

    res = apply_action(variant, state, move_action, DEFAULT_RULE_FEEDBACK_CATALOG)
    assert res.step_status == "illegal_reverted"
    assert res.is_correct is False
    assert res.violated_rule_id == "RULE_TOP_ONLY"
    assert res.board_step_seq == 0
    assert res.puzzle_state["total_violations"] == 1
    assert res.rule_explanation_cue is not None
    assert res.rule_explanation_cue["rule_id"] == "RULE_TOP_ONLY"


def test_hanoi_rule_big_on_small_and_two_consecutive_rule_check_guard() -> None:
    variant = _make_hanoi_variant(disk_count=3, start_peg=0, goal_peg=2)
    state = initial_puzzle_state(variant)

    # Legal first move: disk 1 from peg 0 -> peg 2
    r1 = apply_action(variant, state, {"action": "move", "from_peg": 0, "to_peg": 2})
    assert r1.step_status == "applied"
    state = r1.puzzle_state

    # Violation 1: disk 2 onto disk 1 -> illegal_reverted
    v1 = apply_action(
        variant,
        state,
        {"action": "move", "from_peg": 0, "to_peg": 2},
        DEFAULT_RULE_FEEDBACK_CATALOG,
    )
    assert v1.step_status == "illegal_reverted"
    assert v1.is_correct is False
    assert v1.violated_rule_id == "RULE_BIG_ON_SMALL"
    assert v1.board_step_seq == 1
    assert any(t.get("kind") == "disk" for t in v1.conflict_targets)
    state = v1.puzzle_state

    # Violation 2 on same step -> rule_check_required
    v2 = apply_action(
        variant,
        state,
        {"action": "move", "from_peg": 0, "to_peg": 2},
        DEFAULT_RULE_FEEDBACK_CATALOG,
    )
    assert v2.step_status == "rule_check_required"
    assert v2.is_correct is False
    assert v2.rule_check_prompt is not None
    assert v2.puzzle_state["pending_rule_check"] is not None
    assert v2.puzzle_state["total_violations"] == 2
    state = v2.puzzle_state

    # Guard blocks move, place, hint, and undo while pending_rule_check is active
    for blocked_act in (
        {"action": "move", "from_peg": 0, "to_peg": 1},
        {"action": "place", "row": 0, "col": 0, "symbol": "fish"},
        {"action": "hint"},
        {"action": "undo"},
    ):
        blk = apply_action(variant, state, blocked_act, DEFAULT_RULE_FEEDBACK_CATALOG)
        assert blk.step_status == "rule_check_required"
        assert blk.is_correct is False
        assert blk.board_step_seq == 1
        state = blk.puzzle_state

    # Wrong rule_check_answer keeps pending_rule_check active
    wrong_ans = apply_action(
        variant,
        state,
        {
            "action": "rule_check_answer",
            "check_id": state["pending_rule_check"]["check_id"],
            "selected_option_id": "opt_wrong",
        },
        DEFAULT_RULE_FEEDBACK_CATALOG,
    )
    assert wrong_ans.step_status == "rule_check_required"
    assert wrong_ans.is_correct is False
    assert wrong_ans.puzzle_state["pending_rule_check"] is not None

    # Correct rule_check_answer clears guard and unlocks legal moves
    right_ans = apply_action(
        variant,
        wrong_ans.puzzle_state,
        {
            "action": "rule_check_answer",
            "check_id": wrong_ans.puzzle_state["pending_rule_check"]["check_id"],
            "selected_option_id": "opt_correct",
        },
        DEFAULT_RULE_FEEDBACK_CATALOG,
    )
    assert right_ans.step_status == "applied"
    assert right_ans.is_correct is True
    assert right_ans.puzzle_state["pending_rule_check"] is None
    assert right_ans.puzzle_state["consecutive_violations_on_step"] == 0
    assert right_ans.board_step_seq == 2

    next_move = apply_action(
        variant,
        right_ans.puzzle_state,
        {"action": "move", "from_peg": 0, "to_peg": 1},
    )
    assert next_move.step_status == "applied"
    assert next_move.is_correct is True


def test_hanoi_bfs_loop_and_stagnation_escalation() -> None:
    variant = _make_hanoi_variant(disk_count=3, start_peg=0, goal_peg=2)
    state = initial_puzzle_state(variant)

    # Oscillate disk 1 between peg 0 and peg 1 to trigger loop detection (L0 -> L2)
    r1 = apply_action(variant, state, {"action": "move", "from_peg": 0, "to_peg": 1})
    r2 = apply_action(variant, r1.puzzle_state, {"action": "move", "from_peg": 1, "to_peg": 0})
    r3 = apply_action(variant, r2.puzzle_state, {"action": "move", "from_peg": 0, "to_peg": 1})

    # r3 triggers oscillation_count == 2 -> L0 -> L2 with BFS hanoi_move hint
    assert r3.scaffold_level == "L2"
    assert r3.puzzle_state["max_scaffold_used"] == "L2"
    assert r3.hint_spec is not None
    assert r3.hint_spec["kind"] == "hanoi_move"

    # Two non-progressing legal moves after L2 escalate L2 -> guided_step
    s1 = apply_action(variant, r3.puzzle_state, {"action": "move", "from_peg": 1, "to_peg": 0})
    assert s1.scaffold_level == "L2"
    s2 = apply_action(variant, s1.puzzle_state, {"action": "move", "from_peg": 0, "to_peg": 1})
    assert s2.scaffold_level == "guided_step"
    assert s2.puzzle_state["max_scaffold_used"] == "guided_step"
    assert s2.hint_spec is not None
    assert s2.hint_spec["scaffold_level"] == "guided_step"


def test_hanoi_reset_preserves_metrics_and_clears_pending_check() -> None:
    variant = _make_hanoi_variant(disk_count=4, start_peg=0, goal_peg=2)
    state = initial_puzzle_state(variant)

    # Trigger milestone 1 (moves 1..8 of 4-disk optimal path place disk 4 on goal peg)
    for src, dst in _hanoi_optimal_moves(4, 0, 2, 1)[:8]:
        res = apply_action(variant, state, {"action": "move", "from_peg": src, "to_peg": dst})
        state = res.puzzle_state
    assert state["reached_milestones"] == [1]

    # Explicit hint upgrades scaffold to L2; two RULE_BIG_ON_SMALL violations set pending_rule_check
    hint_res = apply_action(variant, state, {"action": "hint"})
    assert hint_res.puzzle_state["max_scaffold_used"] == "L2"
    v1 = apply_action(
        variant,
        hint_res.puzzle_state,
        {"action": "move", "from_peg": 2, "to_peg": 1},
    )
    v2 = apply_action(
        variant,
        v1.puzzle_state,
        {"action": "move", "from_peg": 2, "to_peg": 1},
    )
    assert v2.step_status == "rule_check_required"
    seq_before_reset = v2.board_step_seq

    # Reset is allowed during pending_rule_check, increments board_step_seq, preserves stats
    reset_res = apply_action(variant, v2.puzzle_state, {"action": "reset"})
    assert reset_res.step_status == "applied"
    assert reset_res.is_correct is True
    assert reset_res.board_step_seq == seq_before_reset + 1
    assert reset_res.board_state == {"pegs": [[4, 3, 2, 1], [], []]}
    assert reset_res.puzzle_state["pending_rule_check"] is None
    assert reset_res.puzzle_state["undo_stack"] == []
    assert reset_res.puzzle_state["total_violations"] == 2
    assert reset_res.puzzle_state["max_scaffold_used"] == "L2"
    assert reset_res.puzzle_state["reached_milestones"] == [1]


def test_undo_stack_cap_50_and_empty_undo_noop() -> None:
    variant = _make_hanoi_variant(disk_count=3, start_peg=0, goal_peg=2)
    state = initial_puzzle_state(variant)

    # Empty undo is a no-op with unchanged board_step_seq
    empty_undo = apply_action(variant, state, {"action": "undo"})
    assert empty_undo.step_status == "applied"
    assert empty_undo.board_step_seq == 0

    # Perform 60 alternating legal moves: undo_stack must be capped at 50
    for i in range(60):
        src, dst = (0, 1) if i % 2 == 0 else (1, 0)
        res = apply_action(variant, state, {"action": "move", "from_peg": src, "to_peg": dst})
        state = res.puzzle_state
    assert len(state["undo_stack"]) == MAX_UNDO_STACK_LEN == 50


# ---------------------------------------------------------------------------
# Rule Grid (rule_grid_v1)
# ---------------------------------------------------------------------------
def test_grid3_and_grid4_legal_solve() -> None:
    # 3x3 with blocked cell
    v3 = _make_grid3_variant(with_blocked=True)
    s3 = initial_puzzle_state(v3)
    steps_3 = [(0, 2, "star"), (1, 2, "fish"), (2, 0, "star"), (2, 2, "apple")]
    res3 = None
    for row, col, sym in steps_3:
        res3 = apply_action(
            v3,
            s3,
            {"action": "place", "row": row, "col": col, "symbol": sym},
            DEFAULT_RULE_FEEDBACK_CATALOG,
        )
        s3 = res3.puzzle_state
        assert res3.is_correct is True
    assert res3 is not None
    assert res3.step_status == "solved"
    assert res3.slot_score == 1.0

    # 4x4 with 2x2 subgrids
    v4 = _make_grid4_variant()
    s4 = initial_puzzle_state(v4)
    steps_4 = [
        (0, 3, "bell"),
        (1, 1, "bell"),
        (1, 3, "apple"),
        (2, 1, "fish"),
        (2, 2, "bell"),
        (3, 0, "bell"),
        (3, 1, "star"),
        (3, 3, "fish"),
    ]
    res4 = None
    for row, col, sym in steps_4:
        res4 = apply_action(v4, s4, {"action": "place", "row": row, "col": col, "symbol": sym})
        s4 = res4.puzzle_state
        assert res4.is_correct is True
    assert res4 is not None
    assert res4.step_status == "solved"
    assert res4.slot_score == 1.0


def test_grid_idempotent_noop_placements() -> None:
    variant = _make_grid3_variant()
    state = initial_puzzle_state(variant)

    # Clearing an already-empty cell (0, 2) -> no-op
    clear_empty = apply_action(
        variant, state, {"action": "place", "row": 0, "col": 2, "symbol": None}
    )
    assert clear_empty.step_status == "applied"
    assert clear_empty.is_correct is True
    assert clear_empty.board_step_seq == 0
    assert clear_empty.puzzle_state["undo_stack"] == []

    # Place "star" at (0, 2), then re-place identical "star" at (0, 2) -> no-op
    placed = apply_action(
        variant, clear_empty.puzzle_state, {"action": "place", "row": 0, "col": 2, "symbol": "star"}
    )
    assert placed.board_step_seq == 1
    assert len(placed.puzzle_state["undo_stack"]) == 1

    same_place = apply_action(
        variant, placed.puzzle_state, {"action": "place", "row": 0, "col": 2, "symbol": "star"}
    )
    assert same_place.step_status == "applied"
    assert same_place.is_correct is True
    assert same_place.board_step_seq == 1
    assert len(same_place.puzzle_state["undo_stack"]) == 1


@pytest.mark.parametrize(
    "variant_kind,action,expected_rule",
    [
        (
            "grid3_blocked",
            {"action": "place", "row": 0, "col": 0, "symbol": "star"},
            "RULE_GIVEN_LOCKED",
        ),
        (
            "grid3_blocked",
            {"action": "place", "row": 1, "col": 1, "symbol": "star"},
            "RULE_CELL_BLOCKED",
        ),
        ("grid4", {"action": "place", "row": 0, "col": 3, "symbol": "fish"}, "RULE_ROW_DUP"),
        ("grid4", {"action": "place", "row": 3, "col": 0, "symbol": "fish"}, "RULE_COL_DUP"),
        ("grid4_box", {"action": "place", "row": 3, "col": 3, "symbol": "bell"}, "RULE_BOX_DUP"),
    ],
)
def test_grid_rule_violations(
    variant_kind: str, action: dict[str, Any], expected_rule: str
) -> None:
    variant = (
        _make_grid3_variant(with_blocked=True)
        if variant_kind == "grid3_blocked"
        else _make_grid4_variant()
    )
    state = initial_puzzle_state(variant)
    if variant_kind == "grid4_box":
        setup = apply_action(
            variant,
            state,
            {"action": "place", "row": 2, "col": 2, "symbol": "bell"},
        )
        assert setup.step_status == "applied"
        state = setup.puzzle_state
    expected_seq = state["board_step_seq"]

    res = apply_action(variant, state, action, DEFAULT_RULE_FEEDBACK_CATALOG)
    assert res.step_status == "illegal_reverted"
    assert res.is_correct is False
    assert res.violated_rule_id == expected_rule
    assert res.board_step_seq == expected_seq
    assert res.puzzle_state["total_violations"] == 1
    assert res.rule_explanation_cue is not None
    assert res.rule_explanation_cue["rule_id"] == expected_rule


def test_grid_dead_end_sets_board_solvable_false_without_upgrading_scaffold() -> None:
    variant = _make_grid3_variant(with_blocked=False)
    state = initial_puzzle_state(variant)

    # Locally legal placement (2,2)="star" leaves (2,0) with 0 valid candidates
    res = apply_action(
        variant,
        state,
        {"action": "place", "row": 2, "col": 2, "symbol": "star"},
        DEFAULT_RULE_FEEDBACK_CATALOG,
    )
    assert res.step_status == "applied"
    assert res.is_correct is True
    assert res.board_solvable is False
    assert res.hint_spec is not None
    assert res.hint_spec["kind"] == "dead_end_undo"
    assert res.hint_spec["rule_id"] == "RULE_DEAD_END"
    assert res.puzzle_state["max_scaffold_used"] == "L0"
    assert res.scaffold_level == "L0"

    # Undo restores board_solvable=True
    undone = apply_action(variant, res.puzzle_state, {"action": "undo"})
    assert undone.board_solvable is True


def test_grid_explicit_hint_upgrades_scaffold() -> None:
    variant = _make_grid3_variant(with_blocked=False)
    state = initial_puzzle_state(variant)

    h1 = apply_action(variant, state, {"action": "hint"}, DEFAULT_RULE_FEEDBACK_CATALOG)
    assert h1.step_status == "applied"
    assert h1.is_correct is True
    assert h1.puzzle_state["max_scaffold_used"] == "L2"
    assert h1.scaffold_level == "L2"
    assert h1.hint_spec is not None
    assert h1.hint_spec["kind"] == "grid_cell"

    h2 = apply_action(variant, h1.puzzle_state, {"action": "hint"}, DEFAULT_RULE_FEEDBACK_CATALOG)
    assert h2.puzzle_state["max_scaffold_used"] == "guided_step"
    assert h2.scaffold_level == "guided_step"


def test_visit_counts_cap_100_via_grid_actions() -> None:
    variant = _make_grid4_variant()
    state = initial_puzzle_state(variant)

    # Generate > 100 distinct board states by cycling legal symbols/clears across empty cells
    empty_cells = [
        (r, c)
        for r in range(4)
        for c in range(4)
        if state["board_state"]["cells"][r][c] is None
    ]
    distinct_actions = 0
    # Use valid combinations on independent cells to create > 105 unique state hashes
    # Vary (0,3)="bell"|None, (1,1)="bell"|None, (1,3)="apple"|None, (2,1)="fish"|None,
    # (2,2)="bell"|None, (3,0)="bell"|None, (3,1)="star"|None, (3,3)="fish"|None (2^8 = 256 states)
    target_assignments = [
        (0, 3, "bell"),
        (1, 1, "bell"),
        (1, 3, "apple"),
        (2, 1, "fish"),
        (2, 2, "bell"),
        (3, 0, "bell"),
        (3, 1, "star"),
        (3, 3, "fish"),
    ]
    assert len(empty_cells) == len(target_assignments)

    current_bits = 0
    # Gray-code single-bit flips over 7 cells (up to 128 states, never filling all 8)
    for mask in range(1, 115):
        gray = mask ^ (mask >> 1)
        diff = gray ^ current_bits
        bit = (diff & -diff).bit_length() - 1
        row, col, sym = target_assignments[bit]
        val = sym if (gray >> bit) & 1 else None
        res = apply_action(
            variant,
            state,
            {"action": "place", "row": row, "col": col, "symbol": val},
        )
        assert res.step_status == "applied"
        state = res.puzzle_state
        current_bits = gray
        distinct_actions += 1

    assert distinct_actions >= 110
    assert len(state["visit_counts"]) <= MAX_VISIT_COUNTS_KEYS == 100


def test_solve_rule_grid_unique_naked_single_validation() -> None:
    # Valid unique 3x3 and 4x4 payloads pass
    v3 = _make_grid3_variant(with_blocked=True)
    res3 = solve_rule_grid_unique_naked_single(v3["payload"])
    assert res3["valid_setup"] is True
    assert res3["solution_count"] == 1
    assert res3["naked_single_solvable"] is True
    assert res3["board_solvable"] is True

    v4 = _make_grid4_variant()
    res4 = solve_rule_grid_unique_naked_single(v4["payload"])
    assert res4["valid_setup"] is True
    assert res4["solution_count"] == 1
    assert res4["naked_single_solvable"] is True

    # Under-constrained grid with multiple solutions must fail uniqueness
    ambiguous = copy.deepcopy(v3["payload"])
    ambiguous["given_cells"] = [{"row": 0, "col": 0, "symbol": "fish"}]
    res_ambig = solve_rule_grid_unique_naked_single(ambiguous)
    assert res_ambig["solution_count"] == 2
    assert res_ambig["valid_setup"] is False

    # Conflicting / unsolvable setup must be rejected
    unsolvable = copy.deepcopy(v3["payload"])
    unsolvable["given_cells"].append({"row": 0, "col": 2, "symbol": "fish"})
    res_bad = solve_rule_grid_unique_naked_single(unsolvable)
    assert res_bad["valid_setup"] is False
    assert res_bad["solution_count"] == 0
    assert res_bad["board_solvable"] is False


def test_sanitize_variant_for_client_strips_solution_grid() -> None:
    variant = _make_grid4_variant()
    assert "solution_grid" in variant["payload"]

    sanitized = sanitize_variant_for_client(variant)
    assert "solution_grid" not in sanitized["payload"]
    # Original dict must remain unmutated
    assert "solution_grid" in variant["payload"]


# ---------------------------------------------------------------------------
# Scoring & Canonical Hashing
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "max_scaffold_used,total_violations,expected_score",
    [
        ("L0", 0, 1.0),
        ("L0", 1, 1.0),
        ("L0", 2, 0.8),
        ("L0", 5, 0.8),
        ("L2", 0, 0.5),
        ("L2", 4, 0.5),
        ("guided_step", 0, 0.25),
        ("guided_step", 3, 0.25),
    ],
)
def test_compute_logic_slot_score_four_tiers(
    max_scaffold_used: str, total_violations: int, expected_score: float
) -> None:
    score = compute_logic_slot_score(
        {
            "max_scaffold_used": max_scaffold_used,
            "total_violations": total_violations,
        }
    )
    assert score == expected_score


def test_canonical_state_hash_determinism() -> None:
    h1 = canonical_state_hash("tower_hanoi_v1", {"pegs": [[3, 2], [1], []]})
    h2 = canonical_state_hash("tower_hanoi_v1", {"pegs": [[3, 2], [1], []]})
    h3 = canonical_state_hash("tower_hanoi_v1", {"pegs": [[3], [1], [2]]})
    assert h1 == h2 == "3,2|1|"
    assert h1 != h3

    g1 = canonical_state_hash(
        "rule_grid_v1",
        {"cells": [["fish", None, "star"], [None, "star", None], ["star", "fish", None]]},
    )
    g2 = canonical_state_hash(
        "rule_grid_v1",
        {"cells": [["fish", None, "star"], [None, "star", None], ["star", "fish", None]]},
    )
    g3 = canonical_state_hash(
        "rule_grid_v1",
        {"cells": [["fish", "apple", "star"], [None, "star", None], ["star", "fish", None]]},
    )
    assert g1 == g2 == "fish,.,star|.,star,.|star,fish,."
    assert g1 != g3


def test_rule_grid_5x5_and_6x6_zone_zoom_and_truncation_safety() -> None:
    # 5x5 Latin square (no subgrid), leave 3 blanks solvable by naked single
    sol_5 = [
        ["a", "b", "c", "d", "e"],
        ["b", "c", "d", "e", "a"],
        ["c", "d", "e", "a", "b"],
        ["d", "e", "a", "b", "c"],
        ["e", "a", "b", "c", "d"],
    ]
    given_5 = [
        {"row": r, "col": c, "symbol": sol_5[r][c]}
        for r in range(5)
        for c in range(5)
        if (r, c) not in {(0, 0), (1, 1), (2, 2)}
    ]
    payload_5 = {
        "grid_size": 5,
        "subgrid_shape": None,
        "focus_mode": "zone_zoom",
        "symbol_set": ["a", "b", "c", "d", "e"],
        "given_cells": given_5,
        "blocked_cells": [],
        "solution_grid": sol_5,
        "optimal_steps": 3,
    }
    res_5 = solve_rule_grid_unique_naked_single(payload_5)
    assert res_5["valid_setup"] is True
    assert res_5["solution_count"] == 1
    assert res_5["naked_single_solvable"] is True
    assert res_5["search_truncated"] is False

    # 6x6 with 2x3 subgrids
    sol_6 = [
        ["a", "b", "c", "d", "e", "f"],
        ["d", "e", "f", "a", "b", "c"],
        ["b", "c", "a", "e", "f", "d"],
        ["e", "f", "d", "b", "c", "a"],
        ["c", "a", "b", "f", "d", "e"],
        ["f", "d", "e", "c", "a", "b"],
    ]
    given_6 = [
        {"row": r, "col": c, "symbol": sol_6[r][c]}
        for r in range(6)
        for c in range(6)
        if (r, c) not in {(0, 0), (0, 1), (1, 3), (2, 2)}
    ]
    payload_6 = {
        "grid_size": 6,
        "subgrid_shape": [2, 3],
        "focus_mode": "zone_zoom",
        "symbol_set": ["a", "b", "c", "d", "e", "f"],
        "given_cells": given_6,
        "blocked_cells": [],
        "solution_grid": sol_6,
        "optimal_steps": 4,
    }
    res_6 = solve_rule_grid_unique_naked_single(payload_6)
    assert res_6["valid_setup"] is True
    assert res_6["solution_count"] == 1
    assert res_6["naked_single_solvable"] is True

    # Invalid 6x6 subgrid_shape rejected
    bad_6 = {**payload_6, "subgrid_shape": [3, 2]}
    res_bad = solve_rule_grid_unique_naked_single(bad_6)
    assert res_bad["valid_setup"] is False

    # Verify RULE_BOX_DUP on 6x6 2x3 box (remove row/col conflict for 'e' at (0,0) first)
    var_6 = {"interaction_type": "rule_grid_v1", "payload": payload_6}
    st_6 = initial_puzzle_state(var_6)
    st_6["board_state"]["cells"][0][4] = None  # remove 'e' from row 0
    st_6["board_state"]["cells"][3][0] = None  # remove 'e' from col 0
    dup_box = apply_action(
        var_6,
        st_6,
        {"action": "place", "row": 0, "col": 0, "symbol": "e"},
        DEFAULT_RULE_FEEDBACK_CATALOG,
    )
    assert dup_box.step_status == "illegal_reverted"
    assert dup_box.violated_rule_id == "RULE_BOX_DUP"

    # sanitize_variant_for_client strips solution_grid
    sanitized = sanitize_variant_for_client(var_6)
    assert "solution_grid" not in sanitized["payload"]
    assert "solution_grid" in var_6["payload"]

    # Truncated runtime backtracking conservatively returns board_solvable=True
    partial_6 = [[None for _ in range(6)] for _ in range(6)]
    for g in payload_6["given_cells"]:
        partial_6[g["row"]][g["col"]] = g["symbol"]
    trunc = solve_rule_grid_unique_naked_single(payload_6, current_cells=partial_6, max_nodes=1)
    assert trunc["search_truncated"] is True
    assert trunc["board_solvable"] is True

    # Explicit zero-candidate cell still marks RULE_DEAD_END even with max_nodes=1
    dead_grid = [[None for _ in range(6)] for _ in range(6)]
    for g in payload_6["given_cells"]:
        dead_grid[g["row"]][g["col"]] = g["symbol"]
    dead_grid[0][1] = "b"
    dead_grid[1][3] = "a"
    dead_grid[2][2] = "a"
    # Build minimal dead-end payload where row/col/box eliminates all 6 symbols at (0, 0)
    dead_payload = {
        "grid_size": 6,
        "subgrid_shape": [2, 3],
        "focus_mode": "zone_zoom",
        "symbol_set": ["a", "b", "c", "d", "e", "f"],
        "given_cells": [],
        "blocked_cells": [],
        "optimal_steps": 6,
    }
    dead_only = [[None for _ in range(6)] for _ in range(6)]
    for sym, (r, c) in zip(
        ["a", "b", "c", "d", "e", "f"],
        [(0, 1), (0, 2), (0, 3), (0, 4), (0, 5), (1, 0)],
        strict=True,
    ):
        dead_only[r][c] = sym
    dead = solve_rule_grid_unique_naked_single(dead_payload, current_cells=dead_only, max_nodes=1)
    assert dead["board_solvable"] is False
    assert {"row": 0, "col": 0} in dead["dead_end_cells"]


def test_math_path_v1_winning_losing_undo_hints_and_validation() -> None:
    from app.services.puzzle_engine import evaluate_math_path_payload

    payload = {
        "start_value": 4,
        "boss_target": 20,
        "layers": [
            [
                {"node_id": "a1", "op": "add", "operand": 4, "label": "＋4"},
                {"node_id": "a2", "op": "sub", "operand": 1, "label": "－1"},
            ],
            [
                {"node_id": "b1", "op": "mul", "operand": 3, "label": "×3"},
                {"node_id": "b2", "op": "add", "operand": 5, "label": "＋5"},
            ],
            [
                {"node_id": "c1", "op": "add", "operand": 2, "label": "＋2"},
                {"node_id": "c2", "op": "sub", "operand": 1, "label": "－1"},
            ],
        ],
        "optimal_steps": 3,
    }
    ev = evaluate_math_path_payload(payload)
    assert ev["valid_setup"] is True
    assert ev["total_paths"] == 8
    assert len(ev["winning_paths"]) >= 1
    assert len(ev["losing_paths"]) >= 1

    variant = {"interaction_type": "math_path_v1", "payload": payload}
    state = initial_puzzle_state(variant)

    # Out-of-order layer tap -> illegal_reverted (RULE_TOP_ONLY)
    bad_order = apply_action(
        variant,
        state,
        {"action": "choose_node", "layer_index": 1, "node_id": "b1"},
        DEFAULT_RULE_FEEDBACK_CATALOG,
    )
    assert bad_order.step_status == "illegal_reverted"
    assert bad_order.violated_rule_id == "RULE_TOP_ONLY"
    state = bad_order.puzzle_state

    # Second consecutive out-of-order tap -> rule_check_required
    bad_order2 = apply_action(
        variant,
        state,
        {"action": "choose_node", "layer_index": 2, "node_id": "c1"},
        DEFAULT_RULE_FEEDBACK_CATALOG,
    )
    assert bad_order2.step_status == "rule_check_required"
    assert bad_order2.rule_check_prompt is not None
    state = bad_order2.puzzle_state

    # Pass rule check
    ok_opt = next(
        o["option_id"] for o in bad_order2.rule_check_prompt["options"] if o["is_correct"]
    )
    cleared_rc = apply_action(
        variant,
        state,
        {
            "action": "rule_check_answer",
            "check_id": bad_order2.rule_check_prompt["check_id"],
            "selected_option_id": ok_opt,
        },
        DEFAULT_RULE_FEEDBACK_CATALOG,
    )
    assert cleared_rc.step_status == "applied"
    state = cleared_rc.puzzle_state

    # Choose losing branch: 4 -> 3 (a2) -> 8 (b2) -> 10 (c1) <= 20 (zero Game Over!)
    r1 = apply_action(variant, state, {"action": "choose_node", "layer_index": 0, "node_id": "a2"})
    assert r1.step_status == "applied" and r1.board_state["current_value"] == 3
    # Prefix (3) can never beat 20 even with *3 + 2 = 11
    assert r1.board_solvable is False
    assert r1.hint_spec is not None and r1.hint_spec["kind"] == "dead_end_undo"

    # Undo restores start_value 4 and board_solvable True
    u1 = apply_action(variant, r1.puzzle_state, {"action": "undo"})
    assert u1.step_status == "applied"
    assert u1.board_state["current_value"] == 4
    assert u1.board_solvable is True

    # Hint points to winning path node a1
    h1 = apply_action(variant, u1.puzzle_state, {"action": "hint"})
    assert h1.hint_spec is not None
    assert h1.hint_spec["kind"] == "path_node"
    assert h1.hint_spec["node_id"] == "a1"

    # Complete winning path: 4 -> 8 (a1) -> 24 (b1) -> 26 (c1) > 20
    w1 = apply_action(
        variant, h1.puzzle_state, {"action": "choose_node", "layer_index": 0, "node_id": "a1"}
    )
    w2 = apply_action(
        variant, w1.puzzle_state, {"action": "choose_node", "layer_index": 1, "node_id": "b1"}
    )
    w3 = apply_action(
        variant, w2.puzzle_state, {"action": "choose_node", "layer_index": 2, "node_id": "c1"}
    )
    assert w3.step_status == "solved"
    assert w3.board_state["current_value"] == 26
    assert w3.slot_score == 0.5  # L2 hint used

    # Reject non-integer division in evaluate_math_path_payload
    bad_div = {
        "start_value": 5,
        "boss_target": 10,
        "layers": [
            [
                {"node_id": "d1", "op": "div", "operand": 2, "label": "÷2"},
                {"node_id": "d2", "op": "add", "operand": 2, "label": "＋2"},
            ],
            [
                {"node_id": "e1", "op": "mul", "operand": 2, "label": "×2"},
                {"node_id": "e2", "op": "add", "operand": 1, "label": "＋1"},
            ],
        ],
        "optimal_steps": 2,
    }
    ev_bad = evaluate_math_path_payload(bad_div)
    assert ev_bad["valid_setup"] is False
    assert ev_bad["errors"]
