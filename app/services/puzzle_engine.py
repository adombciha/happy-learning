"""Pure Python rule-based reasoning puzzle engine (Tower of Hanoi & Rule Grid).

IMPORTANT: Zero FastAPI or SQLite imports. Shared by runtime encounter_service
and build-time AOT validation tools.
"""

from __future__ import annotations

import copy
from collections import deque
from dataclasses import dataclass, field
from typing import Any

MAX_UNDO_STACK_LEN = 50
MAX_VISIT_COUNTS_KEYS = 100

# Built-in fallback catalog when a pack or test fixture omits rule_feedback_catalog.json.
DEFAULT_RULE_FEEDBACK_CATALOG: dict[str, dict[str, Any]] = {
    "RULE_BIG_ON_SMALL": {
        "rule_id": "RULE_BIG_ON_SMALL",
        "rule_badge_id": "badge_big_on_small",
        "cue": {
            "cue_role": "feedback",
            "audio": {"asset_id": "aud_rule_big_on_small", "locale": "en-US", "duration_ms": 0},
            "transcript": {
                "en": "Smaller goes on top.",
                "zh_tw": {"plain": "大的不能壓小的", "ivs": "大的不能壓小的"},
            },
            "zh_display_mode": "ivs_required",
        },
    },
    "RULE_TOP_ONLY": {
        "rule_id": "RULE_TOP_ONLY",
        "rule_badge_id": "badge_top_only",
        "cue": {
            "cue_role": "feedback",
            "audio": {"asset_id": "aud_rule_top_only", "locale": "en-US", "duration_ms": 0},
            "transcript": {
                "en": "Take the top ring.",
                "zh_tw": {"plain": "只能拿最上面的", "ivs": "只能拿最上面的"},
            },
            "zh_display_mode": "ivs_required",
        },
    },
    "RULE_ROW_DUP": {
        "rule_id": "RULE_ROW_DUP",
        "rule_badge_id": "badge_row_dup",
        "cue": {
            "cue_role": "feedback",
            "audio": {"asset_id": "aud_rule_row_dup", "locale": "en-US", "duration_ms": 0},
            "transcript": {
                "en": "Same item in this row.",
                "zh_tw": {
                    "plain": "這橫行有重複了",
                    "ivs": "這橫行\U000E01E1有重\U000E01E1複了",
                },
            },
            "zh_display_mode": "ivs_required",
        },
    },
    "RULE_COL_DUP": {
        "rule_id": "RULE_COL_DUP",
        "rule_badge_id": "badge_col_dup",
        "cue": {
            "cue_role": "feedback",
            "audio": {"asset_id": "aud_rule_col_dup", "locale": "en-US", "duration_ms": 0},
            "transcript": {
                "en": "Same item in column.",
                "zh_tw": {
                    "plain": "這直行有重複了",
                    "ivs": "這直行\U000E01E1有重\U000E01E1複了",
                },
            },
            "zh_display_mode": "ivs_required",
        },
    },
    "RULE_BOX_DUP": {
        "rule_id": "RULE_BOX_DUP",
        "rule_badge_id": "badge_box_dup",
        "cue": {
            "cue_role": "feedback",
            "audio": {"asset_id": "aud_rule_box_dup", "locale": "en-US", "duration_ms": 0},
            "transcript": {
                "en": "Same item in box.",
                "zh_tw": {"plain": "小宮格有重複了", "ivs": "小宮格有重\U000E01E1複了"},
            },
            "zh_display_mode": "ivs_required",
        },
    },
    "RULE_CELL_BLOCKED": {
        "rule_id": "RULE_CELL_BLOCKED",
        "rule_badge_id": "badge_cell_blocked",
        "cue": {
            "cue_role": "feedback",
            "audio": {"asset_id": "aud_rule_cell_blocked", "locale": "en-US", "duration_ms": 0},
            "transcript": {
                "en": "Blocked rock cell.",
                "zh_tw": {"plain": "石頭格不能放喔", "ivs": "石頭格不能放喔"},
            },
            "zh_display_mode": "ivs_required",
        },
    },
    "RULE_GIVEN_LOCKED": {
        "rule_id": "RULE_GIVEN_LOCKED",
        "rule_badge_id": "badge_given_locked",
        "cue": {
            "cue_role": "feedback",
            "audio": {"asset_id": "aud_rule_given_locked", "locale": "en-US", "duration_ms": 0},
            "transcript": {
                "en": "Locked clue cell.",
                "zh_tw": {"plain": "這格鎖住不能改", "ivs": "這格鎖住不能改"},
            },
            "zh_display_mode": "ivs_required",
        },
    },
    "RULE_DEAD_END": {
        "rule_id": "RULE_DEAD_END",
        "rule_badge_id": "badge_dead_end",
        "cue": {
            "cue_role": "feedback",
            "audio": {"asset_id": "aud_rule_dead_end", "locale": "en-US", "duration_ms": 0},
            "transcript": {
                "en": "Stuck, step back once.",
                "zh_tw": {"plain": "卡住了退一步試", "ivs": "卡住了退一步試"},
            },
            "zh_display_mode": "ivs_required",
        },
    },
}

_RULE_BADGE_MAP: dict[str, str] = {
    rule_id: str(entry["rule_badge_id"])
    for rule_id, entry in DEFAULT_RULE_FEEDBACK_CATALOG.items()
}


@dataclass
class PuzzleStepResult:
    """Authoritative output of applying one puzzle action."""

    step_status: str
    is_correct: bool
    board_state: dict[str, Any]
    board_step_seq: int
    puzzle_state: dict[str, Any]
    violated_rule_id: str | None = None
    conflict_targets: list[dict[str, Any]] = field(default_factory=list)
    rule_explanation_cue: dict[str, Any] | None = None
    rule_check_prompt: dict[str, Any] | None = None
    hint_spec: dict[str, Any] | None = None
    board_solvable: bool | None = None
    scaffold_level: str = "L0"
    slot_score: float | None = None


def _infer_interaction_type(variant: dict[str, Any]) -> str:
    explicit = variant.get("interaction_type")
    if isinstance(explicit, str) and explicit in {"tower_hanoi_v1", "rule_grid_v1", "math_path_v1"}:
        return explicit
    payload = variant.get("payload", {})
    if isinstance(payload, dict):
        if "initial_pegs" in payload or "disk_count" in payload:
            return "tower_hanoi_v1"
        if "grid_size" in payload or "given_cells" in payload:
            return "rule_grid_v1"
        if "layers" in payload and "boss_target" in payload:
            return "math_path_v1"
    raise ValueError("Unable to infer stateful puzzle interaction_type from variant.")


def _resolve_rule_cue(
    rule_id: str,
    rule_catalog: dict[str, Any] | None,
) -> dict[str, Any]:
    if isinstance(rule_catalog, dict):
        entry = rule_catalog.get(rule_id)
        if isinstance(entry, dict):
            return copy.deepcopy(entry)
    fallback = DEFAULT_RULE_FEEDBACK_CATALOG.get(rule_id)
    if fallback is not None:
        return copy.deepcopy(fallback)
    return {
        "rule_id": rule_id,
        "rule_badge_id": _RULE_BADGE_MAP.get(rule_id, ""),
        "cue": {
            "cue_role": "feedback",
            "audio": {"asset_id": "", "locale": "en-US", "duration_ms": 0},
            "transcript": {"en": rule_id, "zh_tw": {"plain": rule_id, "ivs": rule_id}},
            "zh_display_mode": "plain_fallback",
        },
    }


def sanitize_variant_for_client(variant: dict[str, Any]) -> dict[str, Any]:
    """Deep-copy variant and strip private answer fields such as rule_grid_v1.solution_grid."""
    cleaned = copy.deepcopy(variant)
    payload = cleaned.get("payload")
    if isinstance(payload, dict) and "solution_grid" in payload:
        payload.pop("solution_grid", None)
    return cleaned


def canonical_state_hash(interaction_type: str, board_state: dict[str, Any]) -> str:
    """Return deterministic string key representing the puzzle board."""
    if interaction_type == "tower_hanoi_v1":
        pegs = board_state.get("pegs", [])
        return "|".join(",".join(str(d) for d in peg) for peg in pegs)
    if interaction_type == "math_path_v1":
        chosen = board_state.get("chosen_nodes", [])
        cur_val = board_state.get("current_value", 0)
        return "math_path:" + ",".join(str(n) for n in chosen) + f"={cur_val}"
    cells = board_state.get("cells", [])
    return "|".join(
        ",".join(str(cell) if cell is not None else "." for cell in row)
        for row in cells
    )


def _initial_board_state(interaction_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    if interaction_type == "tower_hanoi_v1":
        return {"pegs": [list(peg) for peg in payload["initial_pegs"]]}
    if interaction_type == "math_path_v1":
        start_val = int(payload["start_value"])
        return {
            "current_value": start_val,
            "chosen_nodes": [],
            "layer_values": [start_val],
            "boss_target": int(payload["boss_target"]),
        }

    grid_size = int(payload["grid_size"])
    cells: list[list[str | None]] = [[None for _ in range(grid_size)] for _ in range(grid_size)]
    for given in payload.get("given_cells", []):
        r = int(given["row"])
        c = int(given["col"])
        cells[r][c] = str(given["symbol"])
    return {"cells": cells}


def _apply_math_op(val: int, op: str, operand: int) -> int | None:
    """Apply arithmetic op returning non-negative exact integer, or None if invalid."""
    if op == "add":
        res = val + operand
    elif op == "sub":
        res = val - operand
    elif op == "mul":
        res = val * operand
    elif op == "div":
        if operand <= 0 or val % operand != 0:
            return None
        res = val // operand
    else:
        return None
    return res if res >= 0 else None


def evaluate_math_path_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Exhaustively validate all paths in a 2- or 3-layer math_path_v1 payload (<= 27 paths)."""
    errors: list[str] = []
    layers = payload.get("layers", [])
    if not isinstance(layers, list) or not (2 <= len(layers) <= 3):
        return {
            "valid_setup": False,
            "total_paths": 0,
            "winning_paths": [],
            "losing_paths": [],
            "errors": ["math_path_v1 requires 2 or 3 layers."],
        }
    for l_idx, layer in enumerate(layers):
        if not isinstance(layer, list) or not (2 <= len(layer) <= 3):
            errors.append(f"Layer {l_idx} must contain 2 or 3 nodes.")
        else:
            seen_ids: set[str] = set()
            for node in layer:
                nid = str(node.get("node_id", ""))
                if not nid or nid in seen_ids:
                    errors.append(f"Duplicate or empty node_id '{nid}' in layer {l_idx}.")
                seen_ids.add(nid)
                if int(node.get("operand", 0)) < 1:
                    errors.append(f"Node '{nid}' operand must be >= 1.")

    if errors:
        return {
            "valid_setup": False,
            "total_paths": 0,
            "winning_paths": [],
            "losing_paths": [],
            "errors": errors,
        }

    start_val = int(payload["start_value"])
    boss_target = int(payload["boss_target"])
    winning: list[tuple[list[str], int]] = []
    losing: list[tuple[list[str], int]] = []

    def _dfs(l_idx: int, cur_val: int, chosen: list[str]) -> None:
        if l_idx == len(layers):
            if cur_val > boss_target:
                winning.append((list(chosen), cur_val))
            else:
                losing.append((list(chosen), cur_val))
            return
        for node in layers[l_idx]:
            nid = str(node["node_id"])
            nxt = _apply_math_op(cur_val, str(node["op"]), int(node["operand"]))
            if nxt is None:
                errors.append(
                    f"Invalid intermediate value along path {chosen + [nid]} "
                    f"({cur_val} {node['op']} {node['operand']})."
                )
                continue
            chosen.append(nid)
            _dfs(l_idx + 1, nxt, chosen)
            chosen.pop()

    _dfs(0, start_val, [])
    return {
        "valid_setup": len(errors) == 0,
        "total_paths": len(winning) + len(losing),
        "winning_paths": winning,
        "losing_paths": losing,
        "errors": errors,
    }


def _math_path_best_next_node(
    payload: dict[str, Any],
    chosen_nodes: list[str],
    current_value: int,
) -> str | None:
    """Return the first node_id in the next layer that can still beat boss_target, or None."""
    layers = payload.get("layers", [])
    start_layer = len(chosen_nodes)
    if start_layer >= len(layers):
        return None
    boss_target = int(payload["boss_target"])

    def _can_win(l_idx: int, val: int) -> bool:
        if l_idx == len(layers):
            return val > boss_target
        for node in layers[l_idx]:
            nxt = _apply_math_op(val, str(node["op"]), int(node["operand"]))
            if nxt is not None and _can_win(l_idx + 1, nxt):
                return True
        return False

    for node in layers[start_layer]:
        nxt = _apply_math_op(current_value, str(node["op"]), int(node["operand"]))
        if nxt is not None and _can_win(start_layer + 1, nxt):
            return str(node["node_id"])
    return None


def initial_puzzle_state(variant: dict[str, Any]) -> dict[str, Any]:
    """Construct fresh server-authoritative puzzle_state for boss_frame_json v2."""
    interaction_type = _infer_interaction_type(variant)
    payload = variant.get("payload", {})
    board_state = _initial_board_state(interaction_type, payload)
    init_hash = canonical_state_hash(interaction_type, board_state)
    return {
        "board_step_seq": 0,
        "board_state": board_state,
        "undo_stack": [],
        "visit_counts": {init_hash: 1},
        "move_history": [],
        "oscillation_count": 0,
        "legal_moves_since_reset": 0,
        "consecutive_violations_on_step": 0,
        "total_violations": 0,
        "max_scaffold_used": "L0",
        "stagnation_steps_since_hint": 0,
        "reached_milestones": [],
        "pending_rule_check": None,
    }


def compute_logic_slot_score(puzzle_state: dict[str, Any]) -> float:
    """Compute scoped 4-tier discrete logic_challenge slot score in {1.0, 0.8, 0.5, 0.25}."""
    max_scaffold = str(puzzle_state.get("max_scaffold_used", "L0"))
    total_violations = int(puzzle_state.get("total_violations", 0))
    if max_scaffold == "guided_step":
        return 0.25
    if max_scaffold == "L2":
        return 0.5
    if total_violations >= 2:
        return 0.8
    return 1.0


def _push_undo_snapshot(state: dict[str, Any], board_state: dict[str, Any]) -> None:
    undo_stack: list[dict[str, Any]] = state.setdefault("undo_stack", [])
    undo_stack.append(copy.deepcopy(board_state))
    while len(undo_stack) > MAX_UNDO_STACK_LEN:
        undo_stack.pop(0)


def _record_visit(state: dict[str, Any], state_hash: str) -> None:
    visit_counts: dict[str, int] = state.setdefault("visit_counts", {})
    visit_counts[state_hash] = int(visit_counts.get(state_hash, 0)) + 1
    while len(visit_counts) > MAX_VISIT_COUNTS_KEYS:
        evict_key = next((k for k in visit_counts if k != state_hash), None)
        if evict_key is None:
            break
        del visit_counts[evict_key]


def _hanoi_shortest_path(
    pegs: list[list[int]],
    disk_count: int,
    goal_peg: int,
) -> tuple[int, tuple[int, int] | None]:
    """Bounded BFS solver for Tower of Hanoi (<= 3^4 = 81 states)."""
    target_stack = tuple(range(disk_count, 0, -1))
    start_state = tuple(tuple(peg) for peg in pegs)
    if len(start_state) != 3:
        return 0, None
    if start_state[goal_peg] == target_stack:
        return 0, None

    queue: deque[tuple[tuple[tuple[int, ...], ...], tuple[int, int] | None, int]] = deque(
        [(start_state, None, 0)]
    )
    visited: set[tuple[tuple[int, ...], ...]] = {start_state}

    while queue:
        cur_state, first_move, dist = queue.popleft()
        if len(visited) > 256:
            break
        for src in range(3):
            if not cur_state[src]:
                continue
            disk = cur_state[src][-1]
            for dst in range(3):
                if src == dst:
                    continue
                if cur_state[dst] and disk > cur_state[dst][-1]:
                    continue
                next_pegs = [list(p) for p in cur_state]
                next_pegs[src].pop()
                next_pegs[dst].append(disk)
                nxt = tuple(tuple(p) for p in next_pegs)
                if nxt in visited:
                    continue
                fm = first_move if first_move is not None else (src, dst)
                if nxt[goal_peg] == target_stack:
                    return dist + 1, fm
                visited.add(nxt)
                queue.append((nxt, fm, dist + 1))

    return 0, None


def _subgrid_bounds(
    row: int,
    col: int,
    subgrid_shape: tuple[int, int] | list[int] | None,
) -> tuple[int, int, int, int] | None:
    if not subgrid_shape:
        return None
    bh, bw = int(subgrid_shape[0]), int(subgrid_shape[1])
    if bh <= 0 or bw <= 0:
        return None
    r0 = (row // bh) * bh
    c0 = (col // bw) * bw
    return r0, r0 + bh, c0, c0 + bw


def _candidates_for_cell(
    cells: list[list[str | None]],
    row: int,
    col: int,
    grid_size: int,
    symbol_set: list[str],
    subgrid_shape: tuple[int, int] | list[int] | None,
) -> list[str]:
    used: set[str] = set()
    for c in range(grid_size):
        if c != col and cells[row][c] is not None:
            used.add(str(cells[row][c]))
    for r in range(grid_size):
        if r != row and cells[r][col] is not None:
            used.add(str(cells[r][col]))
    bounds = _subgrid_bounds(row, col, subgrid_shape)
    if bounds is not None:
        r0, r1, c0, c1 = bounds
        for r in range(r0, r1):
            for c in range(c0, c1):
                if (r != row or c != col) and cells[r][c] is not None:
                    used.add(str(cells[r][c]))
    return [sym for sym in symbol_set if sym not in used]


def solve_rule_grid_unique_naked_single(
    payload: dict[str, Any],
    current_cells: list[list[str | None]] | None = None,
    max_nodes: int = 2000,
) -> dict[str, Any]:
    """Validate/solve rule_grid_v1 via naked-single propagation and bounded uniqueness search."""
    errors: list[str] = []
    grid_size = int(payload["grid_size"])
    symbol_set = [str(s) for s in payload.get("symbol_set", [])]
    subgrid_shape = payload.get("subgrid_shape")
    if grid_size not in (3, 4, 5, 6):
        errors.append(f"Unsupported grid_size={grid_size}")
    if len(symbol_set) != grid_size or len(set(symbol_set)) != grid_size:
        errors.append("symbol_set must contain grid_size unique symbols.")
    if grid_size == 4 and tuple(subgrid_shape or ()) != (2, 2):
        errors.append("4x4 rule_grid_v1 requires subgrid_shape=[2, 2].")
    if grid_size == 6 and tuple(subgrid_shape or ()) != (2, 3):
        errors.append("6x6 rule_grid_v1 requires subgrid_shape=[2, 3].")

    blocked_set: set[tuple[int, int]] = set()
    for blk in payload.get("blocked_cells", []):
        r, c = int(blk["row"]), int(blk["col"])
        if not (0 <= r < grid_size and 0 <= c < grid_size):
            errors.append(f"blocked_cell out of bounds: ({r}, {c})")
        elif (r, c) in blocked_set:
            errors.append(f"duplicate blocked_cell: ({r}, {c})")
        else:
            blocked_set.add((r, c))

    given_map: dict[tuple[int, int], str] = {}
    for g in payload.get("given_cells", []):
        r, c, sym = int(g["row"]), int(g["col"]), str(g["symbol"])
        if not (0 <= r < grid_size and 0 <= c < grid_size):
            errors.append(f"given_cell out of bounds: ({r}, {c})")
        elif (r, c) in blocked_set:
            errors.append(f"given_cell overlaps blocked_cell: ({r}, {c})")
        elif (r, c) in given_map:
            errors.append(f"duplicate given_cell: ({r}, {c})")
        elif sym not in symbol_set:
            errors.append(f"given_cell symbol '{sym}' not in symbol_set")
        else:
            given_map[(r, c)] = sym

    if current_cells is not None:
        work_grid = copy.deepcopy(current_cells)
    else:
        work_grid = [[None for _ in range(grid_size)] for _ in range(grid_size)]
        for (r, c), sym in given_map.items():
            work_grid[r][c] = sym

    # Verify all already-placed cells satisfy row/col/subgrid/blocked/given rules
    if not errors:
        for r in range(grid_size):
            for c in range(grid_size):
                val = work_grid[r][c]
                if (r, c) in blocked_set and val is not None:
                    errors.append(f"blocked_cell ({r}, {c}) is occupied.")
                if (r, c) in given_map and val != given_map[(r, c)]:
                    errors.append(f"given_cell ({r}, {c}) modified.")
                if val is not None:
                    if val not in symbol_set:
                        errors.append(f"Unknown symbol '{val}' at ({r}, {c}).")
                    elif val not in _candidates_for_cell(
                        work_grid, r, c, grid_size, symbol_set, subgrid_shape
                    ):
                        errors.append(f"Conflict at ({r}, {c}) with symbol '{val}'.")

    if errors:
        return {
            "valid_setup": False,
            "solution_count": 0,
            "naked_single_solvable": False,
            "board_solvable": False,
            "search_truncated": False,
            "solution_grid": None,
            "dead_end_cells": [],
            "naked_single_hint": None,
            "errors": errors,
        }

    # Check dead-end cells and first naked single on current board
    dead_end_cells: list[dict[str, int]] = []
    first_naked_single: dict[str, Any] | None = None
    for r in range(grid_size):
        for c in range(grid_size):
            if (r, c) in blocked_set or work_grid[r][c] is not None:
                continue
            cands = _candidates_for_cell(work_grid, r, c, grid_size, symbol_set, subgrid_shape)
            if not cands:
                dead_end_cells.append({"row": r, "col": c})
            elif len(cands) == 1 and first_naked_single is None:
                first_naked_single = {"row": r, "col": c, "symbol": cands[0]}

    # Naked-single propagation copy
    ns_grid = copy.deepcopy(work_grid)
    ns_stuck = False
    while True:
        progressed = False
        for r in range(grid_size):
            for c in range(grid_size):
                if (r, c) in blocked_set or ns_grid[r][c] is not None:
                    continue
                cands = _candidates_for_cell(ns_grid, r, c, grid_size, symbol_set, subgrid_shape)
                if not cands:
                    ns_stuck = True
                    break
                if len(cands) == 1:
                    ns_grid[r][c] = cands[0]
                    progressed = True
            if ns_stuck:
                break
        if ns_stuck or not progressed:
            break

    naked_single_solvable = (not ns_stuck) and all(
        (r, c) in blocked_set or ns_grid[r][c] is not None
        for r in range(grid_size)
        for c in range(grid_size)
    )

    # Bounded backtracking up to 2 solutions (capped at max_nodes)
    bt_grid = copy.deepcopy(work_grid)
    solutions: list[list[list[str | None]]] = []
    nodes_visited = 0
    search_truncated = False

    def _backtrack() -> None:
        nonlocal nodes_visited, search_truncated
        if len(solutions) >= 2 or search_truncated:
            return
        nodes_visited += 1
        if max_nodes > 0 and nodes_visited > max_nodes:
            search_truncated = True
            return
        best_cell: tuple[int, int] | None = None
        best_cands: list[str] | None = None
        for r in range(grid_size):
            for c in range(grid_size):
                if (r, c) in blocked_set or bt_grid[r][c] is not None:
                    continue
                cands = _candidates_for_cell(bt_grid, r, c, grid_size, symbol_set, subgrid_shape)
                if not cands:
                    return
                if best_cands is None or len(cands) < len(best_cands):
                    best_cell = (r, c)
                    best_cands = cands
                    if len(best_cands) == 1:
                        break
            if best_cands is not None and len(best_cands) == 1:
                break

        if best_cell is None:
            solutions.append(copy.deepcopy(bt_grid))
            return

        assert best_cands is not None
        rr, cc = best_cell
        for cand in best_cands:
            bt_grid[rr][cc] = cand
            _backtrack()
            bt_grid[rr][cc] = None
            if len(solutions) >= 2 or search_truncated:
                return

    if not dead_end_cells:
        _backtrack()

    solution_count = len(solutions)
    first_sol = solutions[0] if solutions else None
    if (
        current_cells is not None
        and search_truncated
        and solution_count == 0
        and not dead_end_cells
    ):
        # Conservatively avoid false-positive dead-end warnings on truncated runtime searches
        board_solvable = True
    else:
        board_solvable = solution_count >= 1

    # If no immediate naked single exists on partial board but board is solvable,
    # pick the first empty non-blocked cell from the solution for explicit hint requests.
    if first_naked_single is None and first_sol is not None:
        for r in range(grid_size):
            for c in range(grid_size):
                if (r, c) not in blocked_set and work_grid[r][c] is None:
                    first_naked_single = {"row": r, "col": c, "symbol": first_sol[r][c]}
                    break
            if first_naked_single is not None:
                break

    if current_cells is None and "solution_grid" in payload:
        declared_sol = payload["solution_grid"]
        if solution_count != 1 or first_sol != declared_sol:
            errors.append("Declared solution_grid does not match unique valid solution.")

    return {
        "valid_setup": len(errors) == 0,
        "solution_count": solution_count,
        "naked_single_solvable": naked_single_solvable,
        "board_solvable": board_solvable,
        "search_truncated": search_truncated,
        "solution_grid": first_sol,
        "dead_end_cells": dead_end_cells,
        "naked_single_hint": first_naked_single,
        "errors": errors,
    }


def _select_rule_check_prompt(
    rule_id: str,
    payload: dict[str, Any],
    rule_catalog: dict[str, Any] | None,
) -> dict[str, Any]:
    templates = payload.get("rule_check_templates", [])
    if isinstance(templates, list):
        for tpl in templates:
            if isinstance(tpl, dict) and tpl.get("rule_id") == rule_id:
                return copy.deepcopy(tpl)
        for tpl in templates:
            if isinstance(tpl, dict):
                return copy.deepcopy(tpl)

    # Built-in fallback prompt when a minimal test omits rule_check_templates
    cue_entry = _resolve_rule_cue(rule_id, rule_catalog)
    return {
        "check_id": f"chk_{rule_id.lower()}",
        "rule_id": rule_id,
        "prompt_cue": copy.deepcopy(cue_entry["cue"]),
        "options": [
            {
                "option_id": "opt_rule_ok",
                "visual_kind": "rule_badge",
                "visual_payload": {"rule_id": rule_id, "valid": True},
                "is_correct": True,
            },
            {
                "option_id": "opt_rule_bad",
                "visual_kind": "rule_badge",
                "visual_payload": {"rule_id": rule_id, "valid": False},
                "is_correct": False,
            },
        ],
    }


def _build_violation_result(
    state: dict[str, Any],
    payload: dict[str, Any],
    rule_catalog: dict[str, Any] | None,
    *,
    rule_id: str,
    conflict_targets: list[dict[str, Any]],
    board_solvable: bool | None = None,
) -> PuzzleStepResult:
    state["consecutive_violations_on_step"] = (
        int(state.get("consecutive_violations_on_step", 0)) + 1
    )
    state["total_violations"] = int(state.get("total_violations", 0)) + 1
    cue_entry = _resolve_rule_cue(rule_id, rule_catalog)

    if int(state["consecutive_violations_on_step"]) >= 2:
        prompt = _select_rule_check_prompt(rule_id, payload, rule_catalog)
        state["pending_rule_check"] = copy.deepcopy(prompt)
        return PuzzleStepResult(
            step_status="rule_check_required",
            is_correct=False,
            board_state=copy.deepcopy(state["board_state"]),
            board_step_seq=int(state["board_step_seq"]),
            puzzle_state=state,
            violated_rule_id=rule_id,
            conflict_targets=conflict_targets,
            rule_explanation_cue=cue_entry,
            rule_check_prompt=prompt,
            board_solvable=board_solvable,
            scaffold_level=str(state.get("max_scaffold_used", "L0")),
        )

    return PuzzleStepResult(
        step_status="illegal_reverted",
        is_correct=False,
        board_state=copy.deepcopy(state["board_state"]),
        board_step_seq=int(state["board_step_seq"]),
        puzzle_state=state,
        violated_rule_id=rule_id,
        conflict_targets=conflict_targets,
        rule_explanation_cue=cue_entry,
        board_solvable=board_solvable,
        scaffold_level=str(state.get("max_scaffold_used", "L0")),
    )


def apply_action(
    variant: dict[str, Any],
    puzzle_state: dict[str, Any],
    action_payload: dict[str, Any],
    rule_catalog: dict[str, Any] | None = None,
) -> PuzzleStepResult:
    """Validate and apply one puzzle action on server-authoritative puzzle_state."""
    if not isinstance(action_payload, dict) or "action" not in action_payload:
        raise ValueError("action_payload must be an object containing 'action'.")

    interaction_type = _infer_interaction_type(variant)
    payload = variant.get("payload", {})
    state = copy.deepcopy(puzzle_state)
    action = str(action_payload["action"]).strip()

    pending = state.get("pending_rule_check")
    if pending is not None and action in {"move", "place", "choose_node", "hint", "undo"}:
        rid = str(pending.get("rule_id", ""))
        return PuzzleStepResult(
            step_status="rule_check_required",
            is_correct=False,
            board_state=copy.deepcopy(state["board_state"]),
            board_step_seq=int(state["board_step_seq"]),
            puzzle_state=state,
            violated_rule_id=rid or None,
            rule_explanation_cue=_resolve_rule_cue(rid, rule_catalog) if rid else None,
            rule_check_prompt=copy.deepcopy(pending),
            scaffold_level=str(state.get("max_scaffold_used", "L0")),
        )

    if action == "rule_check_answer":
        check_id = action_payload.get("check_id")
        selected_opt = action_payload.get("selected_option_id")
        if pending is None or str(pending.get("check_id")) != str(check_id):
            rid = str(pending.get("rule_id", "")) if isinstance(pending, dict) else ""
            return PuzzleStepResult(
                step_status="rule_check_required",
                is_correct=False,
                board_state=copy.deepcopy(state["board_state"]),
                board_step_seq=int(state["board_step_seq"]),
                puzzle_state=state,
                violated_rule_id=rid or None,
                rule_explanation_cue=_resolve_rule_cue(rid, rule_catalog) if rid else None,
                rule_check_prompt=copy.deepcopy(pending) if isinstance(pending, dict) else None,
                scaffold_level=str(state.get("max_scaffold_used", "L0")),
            )

        matched_correct = False
        for opt in pending.get("options", []):
            if (
                isinstance(opt, dict)
                and str(opt.get("option_id")) == str(selected_opt)
                and bool(opt.get("is_correct", False))
            ):
                matched_correct = True
                break

        if not matched_correct:
            rid = str(pending.get("rule_id", ""))
            return PuzzleStepResult(
                step_status="rule_check_required",
                is_correct=False,
                board_state=copy.deepcopy(state["board_state"]),
                board_step_seq=int(state["board_step_seq"]),
                puzzle_state=state,
                violated_rule_id=rid or None,
                rule_explanation_cue=_resolve_rule_cue(rid, rule_catalog) if rid else None,
                rule_check_prompt=copy.deepcopy(pending),
                scaffold_level=str(state.get("max_scaffold_used", "L0")),
            )

        state["pending_rule_check"] = None
        state["consecutive_violations_on_step"] = 0
        state["board_step_seq"] = int(state["board_step_seq"]) + 1
        return PuzzleStepResult(
            step_status="applied",
            is_correct=True,
            board_state=copy.deepcopy(state["board_state"]),
            board_step_seq=int(state["board_step_seq"]),
            puzzle_state=state,
            scaffold_level=str(state.get("max_scaffold_used", "L0")),
        )

    if action == "reset":
        fresh_board = _initial_board_state(interaction_type, payload)
        init_hash = canonical_state_hash(interaction_type, fresh_board)
        state["board_state"] = fresh_board
        state["board_step_seq"] = int(state["board_step_seq"]) + 1
        state["undo_stack"] = []
        state["visit_counts"] = {init_hash: 1}
        state["move_history"] = []
        state["oscillation_count"] = 0
        state["legal_moves_since_reset"] = 0
        state["stagnation_steps_since_hint"] = 0
        state["consecutive_violations_on_step"] = 0
        state["pending_rule_check"] = None
        state.pop("last_hint_distance", None)
        # Preserve total_violations, max_scaffold_used, and reached_milestones across reset.
        return PuzzleStepResult(
            step_status="applied",
            is_correct=True,
            board_state=copy.deepcopy(fresh_board),
            board_step_seq=int(state["board_step_seq"]),
            puzzle_state=state,
            board_solvable=(
                True if interaction_type in {"rule_grid_v1", "math_path_v1"} else None
            ),
            scaffold_level=str(state.get("max_scaffold_used", "L0")),
        )

    if action == "undo":
        undo_stack: list[dict[str, Any]] = state.get("undo_stack", [])
        if undo_stack:
            restored = undo_stack.pop()
            state["board_state"] = restored
            state["board_step_seq"] = int(state["board_step_seq"]) + 1
            state["consecutive_violations_on_step"] = 0
        solvable: bool | None = None
        if interaction_type == "rule_grid_v1":
            sol = solve_rule_grid_unique_naked_single(
                payload, current_cells=state["board_state"]["cells"]
            )
            solvable = bool(sol["board_solvable"])
        elif interaction_type == "math_path_v1":
            bs = state["board_state"]
            solvable = (
                int(bs["current_value"]) > int(payload["boss_target"])
                if len(bs["chosen_nodes"]) >= len(payload["layers"])
                else _math_path_best_next_node(
                    payload, list(bs["chosen_nodes"]), int(bs["current_value"])
                )
                is not None
            )
        return PuzzleStepResult(
            step_status="applied",
            is_correct=True,
            board_state=copy.deepcopy(state["board_state"]),
            board_step_seq=int(state["board_step_seq"]),
            puzzle_state=state,
            board_solvable=solvable,
            scaffold_level=str(state.get("max_scaffold_used", "L0")),
        )

    if action == "hint":
        cur_scaffold = str(state.get("max_scaffold_used", "L0"))
        if cur_scaffold == "L0":
            state["max_scaffold_used"] = "L2"
        elif cur_scaffold == "L2":
            state["max_scaffold_used"] = "guided_step"
        state["stagnation_steps_since_hint"] = 0
        new_scaffold = str(state["max_scaffold_used"])

        hint_spec: dict[str, Any] | None = None
        solvable = None
        if interaction_type == "tower_hanoi_v1":
            pegs = state["board_state"]["pegs"]
            dist, next_move = _hanoi_shortest_path(
                pegs, int(payload["disk_count"]), int(payload["goal_peg"])
            )
            state["last_hint_distance"] = dist
            if next_move is not None:
                fp, tp = next_move
                hint_spec = {
                    "kind": "hanoi_move",
                    "from_peg": fp,
                    "to_peg": tp,
                    "disk": pegs[fp][-1],
                    "remaining_steps": dist,
                    "scaffold_level": new_scaffold,
                }
        elif interaction_type == "math_path_v1":
            bs = state["board_state"]
            chosen = list(bs["chosen_nodes"])
            cur_val = int(bs["current_value"])
            best_nid = _math_path_best_next_node(payload, chosen, cur_val)
            solvable = best_nid is not None
            if best_nid is not None:
                hint_spec = {
                    "kind": "path_node",
                    "layer_index": len(chosen),
                    "node_id": best_nid,
                    "scaffold_level": new_scaffold,
                }
            else:
                hint_spec = {
                    "kind": "dead_end_undo",
                    "rule_id": "RULE_DEAD_END",
                    "suggest_action": "undo",
                    "current_value": cur_val,
                    "boss_target": int(payload["boss_target"]),
                    "cue": _resolve_rule_cue("RULE_DEAD_END", rule_catalog),
                    "scaffold_level": new_scaffold,
                }
        else:
            cells = state["board_state"]["cells"]
            sol = solve_rule_grid_unique_naked_single(payload, current_cells=cells)
            solvable = bool(sol["board_solvable"])
            if not solvable:
                hint_spec = {
                    "kind": "dead_end_undo",
                    "rule_id": "RULE_DEAD_END",
                    "suggest_action": "undo",
                    "dead_end_cells": sol["dead_end_cells"],
                    "cue": _resolve_rule_cue("RULE_DEAD_END", rule_catalog),
                    "scaffold_level": new_scaffold,
                }
            elif sol["naked_single_hint"] is not None:
                ns = sol["naked_single_hint"]
                hint_spec = {
                    "kind": "grid_cell",
                    "row": ns["row"],
                    "col": ns["col"],
                    "symbol": ns["symbol"],
                    "scaffold_level": new_scaffold,
                }

        return PuzzleStepResult(
            step_status="applied",
            is_correct=True,
            board_state=copy.deepcopy(state["board_state"]),
            board_step_seq=int(state["board_step_seq"]),
            puzzle_state=state,
            hint_spec=hint_spec,
            board_solvable=solvable,
            scaffold_level=new_scaffold,
        )

    if action == "move":
        if interaction_type != "tower_hanoi_v1":
            raise ValueError("Action 'move' is only valid for tower_hanoi_v1.")
        try:
            from_peg = int(action_payload["from_peg"])
            to_peg = int(action_payload["to_peg"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("move requires integer from_peg and to_peg.") from exc

        selected_disk_raw = action_payload.get("selected_disk")
        selected_disk = int(selected_disk_raw) if selected_disk_raw is not None else None
        pegs: list[list[int]] = state["board_state"]["pegs"]

        if (
            not (0 <= from_peg < 3 and 0 <= to_peg < 3)
            or from_peg == to_peg
            or not pegs[from_peg]
            or (selected_disk is not None and selected_disk != pegs[from_peg][-1])
        ):
            return _build_violation_result(
                state,
                payload,
                rule_catalog,
                rule_id="RULE_TOP_ONLY",
                conflict_targets=[
                    {"kind": "peg", "peg": from_peg},
                    {"kind": "badge", "rule_badge_id": _RULE_BADGE_MAP["RULE_TOP_ONLY"]},
                ],
            )

        moving_disk = pegs[from_peg][-1]
        if pegs[to_peg] and moving_disk > pegs[to_peg][-1]:
            return _build_violation_result(
                state,
                payload,
                rule_catalog,
                rule_id="RULE_BIG_ON_SMALL",
                conflict_targets=[
                    {"kind": "disk", "peg": from_peg, "disk": moving_disk},
                    {"kind": "disk", "peg": to_peg, "disk": pegs[to_peg][-1]},
                    {"kind": "badge", "rule_badge_id": _RULE_BADGE_MAP["RULE_BIG_ON_SMALL"]},
                ],
            )

        _push_undo_snapshot(state, state["board_state"])
        pegs[from_peg].pop()
        pegs[to_peg].append(moving_disk)
        state["board_step_seq"] = int(state["board_step_seq"]) + 1
        state["consecutive_violations_on_step"] = 0
        state["legal_moves_since_reset"] = int(state.get("legal_moves_since_reset", 0)) + 1

        move_history: list[list[int]] = state.setdefault("move_history", [])
        if move_history and move_history[-1] == [to_peg, from_peg]:
            state["oscillation_count"] = int(state.get("oscillation_count", 0)) + 1
        move_history.append([from_peg, to_peg])
        if len(move_history) > MAX_UNDO_STACK_LEN:
            move_history.pop(0)

        h = canonical_state_hash("tower_hanoi_v1", state["board_state"])
        _record_visit(state, h)

        disk_count = int(payload["disk_count"])
        goal_peg = int(payload["goal_peg"])

        # Check solved BEFORE milestone_thresholds so final step always resolves as solved.
        if pegs[goal_peg] == list(range(disk_count, 0, -1)):
            slot_score = compute_logic_slot_score(state)
            return PuzzleStepResult(
                step_status="solved",
                is_correct=True,
                board_state=copy.deepcopy(state["board_state"]),
                board_step_seq=int(state["board_step_seq"]),
                puzzle_state=state,
                scaffold_level=str(state.get("max_scaffold_used", "L0")),
                slot_score=slot_score,
            )

        # Check 4-disk goal_prefix milestones monotonically without locking undo.
        reached: list[Any] = state.setdefault("reached_milestones", [])
        milestone_hit = False
        if disk_count == 4:
            for m in payload.get("milestone_thresholds", []):
                if not isinstance(m, dict):
                    continue
                mid = m.get("id")
                if mid in reached:
                    continue
                if m.get("kind") == "goal_prefix":
                    prefix = [int(x) for x in m.get("disks", [])]
                    if (
                        len(pegs[goal_peg]) >= len(prefix)
                        and pegs[goal_peg][: len(prefix)] == prefix
                    ):
                        reached.append(mid)
                        milestone_hit = True

        if milestone_hit:
            return PuzzleStepResult(
                step_status="milestone_reached",
                is_correct=True,
                board_state=copy.deepcopy(state["board_state"]),
                board_step_seq=int(state["board_step_seq"]),
                puzzle_state=state,
                scaffold_level=str(state.get("max_scaffold_used", "L0")),
            )

        # Loop / stagnation detection with bounded BFS (<= 81 states)
        optimal_steps = int(payload.get("optimal_steps", 1))
        visit_count = int(state["visit_counts"].get(h, 0))
        is_looping = (
            visit_count >= 3
            or int(state.get("oscillation_count", 0)) >= 2
            or int(state.get("legal_moves_since_reset", 0)) > 2 * optimal_steps
        )
        if str(state.get("max_scaffold_used", "L0")) in {"L2", "guided_step"}:
            state["stagnation_steps_since_hint"] = (
                int(state.get("stagnation_steps_since_hint", 0)) + 1
            )

        hint_spec = None
        if is_looping or (
            str(state.get("max_scaffold_used", "L0")) == "L2"
            and int(state.get("stagnation_steps_since_hint", 0)) >= 2
        ):
            dist, next_move = _hanoi_shortest_path(pegs, disk_count, goal_peg)
            cur_scaffold = str(state.get("max_scaffold_used", "L0"))
            if cur_scaffold == "L0":
                state["max_scaffold_used"] = "L2"
                state["stagnation_steps_since_hint"] = 0
                state["last_hint_distance"] = dist
            elif cur_scaffold == "L2" and int(state.get("stagnation_steps_since_hint", 0)) >= 2:
                prev_dist = state.get("last_hint_distance")
                if prev_dist is None or dist >= int(prev_dist):
                    state["max_scaffold_used"] = "guided_step"
                state["stagnation_steps_since_hint"] = 0
                state["last_hint_distance"] = dist

            if next_move is not None:
                fp, tp = next_move
                hint_spec = {
                    "kind": "hanoi_move",
                    "from_peg": fp,
                    "to_peg": tp,
                    "disk": pegs[fp][-1],
                    "remaining_steps": dist,
                    "scaffold_level": str(state["max_scaffold_used"]),
                }

        return PuzzleStepResult(
            step_status="applied",
            is_correct=True,
            board_state=copy.deepcopy(state["board_state"]),
            board_step_seq=int(state["board_step_seq"]),
            puzzle_state=state,
            hint_spec=hint_spec,
            scaffold_level=str(state.get("max_scaffold_used", "L0")),
        )

    if action == "place":
        if interaction_type != "rule_grid_v1":
            raise ValueError("Action 'place' is only valid for rule_grid_v1.")
        try:
            row = int(action_payload["row"])
            col = int(action_payload["col"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("place requires integer row and col.") from exc

        grid_size = int(payload["grid_size"])
        if not (0 <= row < grid_size and 0 <= col < grid_size):
            raise ValueError(f"Cell ({row}, {col}) out of bounds for {grid_size}x{grid_size} grid.")

        raw_symbol = action_payload.get("symbol")
        symbol = str(raw_symbol) if raw_symbol is not None else None
        symbol_set = [str(s) for s in payload.get("symbol_set", [])]
        if symbol is not None and symbol not in symbol_set:
            raise ValueError(f"Symbol '{symbol}' is not in variant symbol_set.")

        given_coords = {
            (int(g["row"]), int(g["col"])) for g in payload.get("given_cells", [])
        }
        blocked_coords = {
            (int(b["row"]), int(b["col"])) for b in payload.get("blocked_cells", [])
        }
        cells: list[list[str | None]] = state["board_state"]["cells"]

        if (row, col) in given_coords:
            return _build_violation_result(
                state,
                payload,
                rule_catalog,
                rule_id="RULE_GIVEN_LOCKED",
                conflict_targets=[
                    {"kind": "cell", "row": row, "col": col},
                    {"kind": "badge", "rule_badge_id": _RULE_BADGE_MAP["RULE_GIVEN_LOCKED"]},
                ],
            )
        if (row, col) in blocked_coords:
            return _build_violation_result(
                state,
                payload,
                rule_catalog,
                rule_id="RULE_CELL_BLOCKED",
                conflict_targets=[
                    {"kind": "cell", "row": row, "col": col},
                    {"kind": "badge", "rule_badge_id": _RULE_BADGE_MAP["RULE_CELL_BLOCKED"]},
                ],
            )

        if symbol is not None:
            for c in range(grid_size):
                if c != col and cells[row][c] == symbol:
                    return _build_violation_result(
                        state,
                        payload,
                        rule_catalog,
                        rule_id="RULE_ROW_DUP",
                        conflict_targets=[
                            {"kind": "cell", "row": row, "col": col},
                            {"kind": "cell", "row": row, "col": c},
                            {"kind": "row", "row": row},
                            {"kind": "badge", "rule_badge_id": _RULE_BADGE_MAP["RULE_ROW_DUP"]},
                        ],
                    )
            for r in range(grid_size):
                if r != row and cells[r][col] == symbol:
                    return _build_violation_result(
                        state,
                        payload,
                        rule_catalog,
                        rule_id="RULE_COL_DUP",
                        conflict_targets=[
                            {"kind": "cell", "row": row, "col": col},
                            {"kind": "cell", "row": r, "col": col},
                            {"kind": "col", "col": col},
                            {"kind": "badge", "rule_badge_id": _RULE_BADGE_MAP["RULE_COL_DUP"]},
                        ],
                    )
            bounds = _subgrid_bounds(row, col, payload.get("subgrid_shape"))
            if bounds is not None:
                r0, r1, c0, c1 = bounds
                for r in range(r0, r1):
                    for c in range(c0, c1):
                        if (r != row or c != col) and cells[r][c] == symbol:
                            return _build_violation_result(
                                state,
                                payload,
                                rule_catalog,
                                rule_id="RULE_BOX_DUP",
                                conflict_targets=[
                                    {"kind": "cell", "row": row, "col": col},
                                    {"kind": "cell", "row": r, "col": c},
                                    {"kind": "box", "r0": r0, "r1": r1, "c0": c0, "c1": c1},
                                    {
                                        "kind": "badge",
                                        "rule_badge_id": _RULE_BADGE_MAP["RULE_BOX_DUP"],
                                    },
                                ],
                            )

        # Idempotent no-op when clearing an already empty cell or placing identical symbol.
        if cells[row][col] == symbol:
            sol = solve_rule_grid_unique_naked_single(payload, current_cells=cells)
            return PuzzleStepResult(
                step_status="applied",
                is_correct=True,
                board_state=copy.deepcopy(state["board_state"]),
                board_step_seq=int(state["board_step_seq"]),
                puzzle_state=state,
                board_solvable=bool(sol["board_solvable"]),
                scaffold_level=str(state.get("max_scaffold_used", "L0")),
            )

        _push_undo_snapshot(state, state["board_state"])
        cells[row][col] = symbol
        state["board_step_seq"] = int(state["board_step_seq"]) + 1
        state["consecutive_violations_on_step"] = 0
        state["legal_moves_since_reset"] = int(state.get("legal_moves_since_reset", 0)) + 1

        h = canonical_state_hash("rule_grid_v1", state["board_state"])
        _record_visit(state, h)

        all_filled = all(
            (r, c) in blocked_coords or cells[r][c] is not None
            for r in range(grid_size)
            for c in range(grid_size)
        )
        solution_grid = payload.get("solution_grid")
        if all_filled and (solution_grid is None or cells == solution_grid):
            slot_score = compute_logic_slot_score(state)
            return PuzzleStepResult(
                step_status="solved",
                is_correct=True,
                board_state=copy.deepcopy(state["board_state"]),
                board_step_seq=int(state["board_step_seq"]),
                puzzle_state=state,
                board_solvable=True,
                scaffold_level=str(state.get("max_scaffold_used", "L0")),
                slot_score=slot_score,
            )

        sol = solve_rule_grid_unique_naked_single(payload, current_cells=cells)
        board_solvable = bool(sol["board_solvable"])
        hint_spec = None
        if not board_solvable:
            # Dead-end warning does NOT upgrade max_scaffold_used.
            hint_spec = {
                "kind": "dead_end_undo",
                "rule_id": "RULE_DEAD_END",
                "suggest_action": "undo",
                "dead_end_cells": sol["dead_end_cells"],
                "cue": _resolve_rule_cue("RULE_DEAD_END", rule_catalog),
            }

        return PuzzleStepResult(
            step_status="applied",
            is_correct=True,
            board_state=copy.deepcopy(state["board_state"]),
            board_step_seq=int(state["board_step_seq"]),
            puzzle_state=state,
            hint_spec=hint_spec,
            board_solvable=board_solvable,
            scaffold_level=str(state.get("max_scaffold_used", "L0")),
        )

    if action == "choose_node":
        if interaction_type != "math_path_v1":
            raise ValueError("Action 'choose_node' is only valid for math_path_v1.")
        try:
            layer_index = int(action_payload["layer_index"])
            node_id = str(action_payload["node_id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("choose_node requires integer layer_index and node_id.") from exc

        layers = payload.get("layers", [])
        bs = state["board_state"]
        chosen_nodes: list[str] = list(bs.get("chosen_nodes", []))
        if layer_index != len(chosen_nodes) or not (0 <= layer_index < len(layers)):
            return _build_violation_result(
                state,
                payload,
                rule_catalog,
                rule_id="RULE_TOP_ONLY",
                conflict_targets=[
                    {"kind": "path_node", "layer_index": layer_index, "node_id": node_id},
                    {"kind": "badge", "rule_badge_id": _RULE_BADGE_MAP["RULE_TOP_ONLY"]},
                ],
            )

        node = next(
            (n for n in layers[layer_index] if str(n.get("node_id")) == node_id),
            None,
        )
        if node is None:
            raise ValueError(f"Unknown node_id '{node_id}' in layer {layer_index}.")

        cur_val = int(bs["current_value"])
        new_val = _apply_math_op(cur_val, str(node["op"]), int(node["operand"]))
        if new_val is None:
            raise ValueError(
                f"Invalid operation for math_path_v1: {cur_val} {node['op']} {node['operand']}"
            )

        _push_undo_snapshot(state, bs)
        chosen_nodes.append(node_id)
        layer_values = list(bs.get("layer_values", [int(payload["start_value"])]))
        layer_values.append(new_val)
        bs["current_value"] = new_val
        bs["chosen_nodes"] = chosen_nodes
        bs["layer_values"] = layer_values
        state["board_step_seq"] = int(state["board_step_seq"]) + 1
        state["consecutive_violations_on_step"] = 0
        state["legal_moves_since_reset"] = int(state.get("legal_moves_since_reset", 0)) + 1

        h = canonical_state_hash("math_path_v1", bs)
        _record_visit(state, h)

        boss_target = int(payload["boss_target"])
        if len(chosen_nodes) == len(layers):
            if new_val > boss_target:
                return PuzzleStepResult(
                    step_status="solved",
                    is_correct=True,
                    board_state=copy.deepcopy(bs),
                    board_step_seq=int(state["board_step_seq"]),
                    puzzle_state=state,
                    board_solvable=True,
                    scaffold_level=str(state.get("max_scaffold_used", "L0")),
                    slot_score=compute_logic_slot_score(state),
                )
            return PuzzleStepResult(
                step_status="applied",
                is_correct=True,
                board_state=copy.deepcopy(bs),
                board_step_seq=int(state["board_step_seq"]),
                puzzle_state=state,
                hint_spec={
                    "kind": "dead_end_undo",
                    "rule_id": "RULE_DEAD_END",
                    "suggest_action": "undo",
                    "current_value": new_val,
                    "boss_target": boss_target,
                    "cue": _resolve_rule_cue("RULE_DEAD_END", rule_catalog),
                },
                board_solvable=False,
                scaffold_level=str(state.get("max_scaffold_used", "L0")),
            )

        solvable_mid = _math_path_best_next_node(payload, chosen_nodes, new_val) is not None
        mid_hint = None
        if not solvable_mid:
            mid_hint = {
                "kind": "dead_end_undo",
                "rule_id": "RULE_DEAD_END",
                "suggest_action": "undo",
                "current_value": new_val,
                "boss_target": boss_target,
                "cue": _resolve_rule_cue("RULE_DEAD_END", rule_catalog),
            }
        return PuzzleStepResult(
            step_status="applied",
            is_correct=True,
            board_state=copy.deepcopy(bs),
            board_step_seq=int(state["board_step_seq"]),
            puzzle_state=state,
            hint_spec=mid_hint,
            board_solvable=solvable_mid,
            scaffold_level=str(state.get("max_scaffold_used", "L0")),
        )

    raise ValueError(f"Unsupported puzzle action '{action}'.")
