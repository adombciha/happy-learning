/**
 * Meow Quest Offline — Pure-JS Rule-Based Reasoning Puzzle Engine
 * Mirrors `app/services/puzzle_engine.py` for `tower_hanoi_v1`, `rule_grid_v1`, and `math_path_v1`.
 */

export const MAX_UNDO_STACK_LEN = 50;
export const MAX_VISIT_COUNTS_KEYS = 100;

export const DEFAULT_RULE_FEEDBACK_CATALOG = Object.freeze({
  RULE_BIG_ON_SMALL: {
    rule_id: "RULE_BIG_ON_SMALL",
    rule_badge_id: "badge_big_on_small",
    cue: {
      cue_role: "feedback",
      audio: { asset_id: "aud_rule_big_on_small", locale: "en-US", duration_ms: 0 },
      transcript: {
        en: "Smaller goes on top.",
        zh_tw: { plain: "大的不能壓小的", ivs: "大的不能壓小的" },
      },
      zh_display_mode: "ivs_required",
    },
  },
  RULE_TOP_ONLY: {
    rule_id: "RULE_TOP_ONLY",
    rule_badge_id: "badge_top_only",
    cue: {
      cue_role: "feedback",
      audio: { asset_id: "aud_rule_top_only", locale: "en-US", duration_ms: 0 },
      transcript: {
        en: "Take the top ring.",
        zh_tw: { plain: "只能拿最上面的", ivs: "只能拿最上面的" },
      },
      zh_display_mode: "ivs_required",
    },
  },
  RULE_ROW_DUP: {
    rule_id: "RULE_ROW_DUP",
    rule_badge_id: "badge_row_dup",
    cue: {
      cue_role: "feedback",
      audio: { asset_id: "aud_rule_row_dup", locale: "en-US", duration_ms: 0 },
      transcript: {
        en: "Same item in this row.",
        zh_tw: {
          plain: "這橫行有重複了",
          ivs: "這橫行\u{E01E1}有重\u{E01E1}複了",
        },
      },
      zh_display_mode: "ivs_required",
    },
  },
  RULE_COL_DUP: {
    rule_id: "RULE_COL_DUP",
    rule_badge_id: "badge_col_dup",
    cue: {
      cue_role: "feedback",
      audio: { asset_id: "aud_rule_col_dup", locale: "en-US", duration_ms: 0 },
      transcript: {
        en: "Same item in column.",
        zh_tw: {
          plain: "這直行有重複了",
          ivs: "這直行\u{E01E1}有重\u{E01E1}複了",
        },
      },
      zh_display_mode: "ivs_required",
    },
  },
  RULE_BOX_DUP: {
    rule_id: "RULE_BOX_DUP",
    rule_badge_id: "badge_box_dup",
    cue: {
      cue_role: "feedback",
      audio: { asset_id: "aud_rule_box_dup", locale: "en-US", duration_ms: 0 },
      transcript: {
        en: "Same item in box.",
        zh_tw: { plain: "小宮格有重複了", ivs: "小宮格有重\u{E01E1}複了" },
      },
      zh_display_mode: "ivs_required",
    },
  },
  RULE_CELL_BLOCKED: {
    rule_id: "RULE_CELL_BLOCKED",
    rule_badge_id: "badge_cell_blocked",
    cue: {
      cue_role: "feedback",
      audio: { asset_id: "aud_rule_cell_blocked", locale: "en-US", duration_ms: 0 },
      transcript: {
        en: "Blocked rock cell.",
        zh_tw: { plain: "石頭格不能放喔", ivs: "石頭格不能放喔" },
      },
      zh_display_mode: "ivs_required",
    },
  },
  RULE_GIVEN_LOCKED: {
    rule_id: "RULE_GIVEN_LOCKED",
    rule_badge_id: "badge_given_locked",
    cue: {
      cue_role: "feedback",
      audio: { asset_id: "aud_rule_given_locked", locale: "en-US", duration_ms: 0 },
      transcript: {
        en: "Locked clue cell.",
        zh_tw: { plain: "這格鎖住不能改", ivs: "這格鎖住不能改" },
      },
      zh_display_mode: "ivs_required",
    },
  },
  RULE_DEAD_END: {
    rule_id: "RULE_DEAD_END",
    rule_badge_id: "badge_dead_end",
    cue: {
      cue_role: "feedback",
      audio: { asset_id: "aud_rule_dead_end", locale: "en-US", duration_ms: 0 },
      transcript: {
        en: "Stuck, step back once.",
        zh_tw: { plain: "卡住了退一步試", ivs: "卡住了退一步試" },
      },
      zh_display_mode: "ivs_required",
    },
  },
});

const RULE_BADGE_MAP = Object.fromEntries(
  Object.entries(DEFAULT_RULE_FEEDBACK_CATALOG).map(([ruleId, entry]) => [
    ruleId,
    String(entry.rule_badge_id),
  ])
);

const STATEFUL_TYPES = new Set(["tower_hanoi_v1", "rule_grid_v1", "math_path_v1"]);

function deepClone(val) {
  if (val === null || val === undefined) {
    return val;
  }
  if (typeof globalThis.structuredClone === "function") {
    return globalThis.structuredClone(val);
  }
  return JSON.parse(JSON.stringify(val));
}

function parseStrictInt(val, fieldName = "value") {
  if (typeof val === "boolean" || val === null || val === undefined) {
    throw new Error(`${fieldName} must be an integer.`);
  }
  if (typeof val === "number") {
    if (!Number.isFinite(val)) {
      throw new Error(`${fieldName} must be a finite integer.`);
    }
    return Math.trunc(val);
  }
  if (typeof val === "string") {
    const trimmed = val.trim();
    if (!/^[+-]?\d+$/.test(trimmed)) {
      throw new Error(`${fieldName} must be an integer string.`);
    }
    return Number.parseInt(trimmed, 10);
  }
  throw new Error(`${fieldName} must be an integer.`);
}

function arraysEqual(a, b) {
  if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) {
    return false;
  }
  for (let i = 0; i < a.length; i += 1) {
    if (a[i] !== b[i]) {
      return false;
    }
  }
  return true;
}

function gridsEqual(a, b) {
  if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) {
    return false;
  }
  for (let r = 0; r < a.length; r += 1) {
    if (!arraysEqual(a[r], b[r])) {
      return false;
    }
  }
  return true;
}

function inferInteractionType(variant) {
  const explicit = variant?.interaction_type;
  if (typeof explicit === "string" && STATEFUL_TYPES.has(explicit)) {
    return explicit;
  }
  const payload = variant?.payload;
  if (payload && typeof payload === "object") {
    if ("initial_pegs" in payload || "disk_count" in payload) {
      return "tower_hanoi_v1";
    }
    if ("grid_size" in payload || "given_cells" in payload) {
      return "rule_grid_v1";
    }
    if ("layers" in payload && "boss_target" in payload) {
      return "math_path_v1";
    }
  }
  throw new Error("Unable to infer stateful puzzle interaction_type from variant.");
}

function resolveRuleCue(ruleId, ruleCatalog = null) {
  if (ruleCatalog && typeof ruleCatalog === "object") {
    const entry = ruleCatalog[ruleId];
    if (entry && typeof entry === "object") {
      return deepClone(entry);
    }
  }
  const fallback = DEFAULT_RULE_FEEDBACK_CATALOG[ruleId];
  if (fallback) {
    return deepClone(fallback);
  }
  return {
    rule_id: ruleId,
    rule_badge_id: RULE_BADGE_MAP[ruleId] || "",
    cue: {
      cue_role: "feedback",
      audio: { asset_id: "", locale: "en-US", duration_ms: 0 },
      transcript: { en: ruleId, zh_tw: { plain: ruleId, ivs: ruleId } },
      zh_display_mode: "plain_fallback",
    },
  };
}

function makeStepResult({
  step_status,
  is_correct,
  board_state,
  board_step_seq,
  puzzle_state,
  violated_rule_id = null,
  conflict_targets = [],
  rule_explanation_cue = null,
  rule_check_prompt = null,
  hint_spec = null,
  board_solvable = null,
  scaffold_level = "L0",
  slot_score = null,
}) {
  return {
    step_status,
    is_correct,
    board_state,
    board_step_seq,
    puzzle_state,
    violated_rule_id,
    conflict_targets,
    rule_explanation_cue,
    rule_check_prompt,
    hint_spec,
    board_solvable,
    scaffold_level,
    slot_score,
  };
}

/**
 * Deep-copy a variant and strip private answer fields such as `rule_grid_v1.solution_grid`.
 */
export function sanitizeVariantForClient(variant) {
  const cleaned = deepClone(variant);
  if (cleaned && typeof cleaned.payload === "object" && cleaned.payload !== null) {
    if ("solution_grid" in cleaned.payload) {
      delete cleaned.payload.solution_grid;
    }
  }
  return cleaned;
}

/**
 * Deterministic string key representing the puzzle board state.
 */
export function canonicalStateHash(interactionType, boardState) {
  if (interactionType === "tower_hanoi_v1") {
    const pegs = boardState?.pegs || [];
    return pegs.map((peg) => peg.map((d) => String(d)).join(",")).join("|");
  }
  if (interactionType === "math_path_v1") {
    const chosen = boardState?.chosen_nodes || [];
    const curVal = boardState?.current_value ?? 0;
    return `math_path:${chosen.map((n) => String(n)).join(",")}=${curVal}`;
  }
  const cells = boardState?.cells || [];
  return cells
    .map((row) => row.map((cell) => (cell !== null && cell !== undefined ? String(cell) : ".")).join(","))
    .join("|");
}

function initialBoardState(interactionType, payload) {
  if (interactionType === "tower_hanoi_v1") {
    return { pegs: (payload.initial_pegs || []).map((peg) => [...peg]) };
  }
  if (interactionType === "math_path_v1") {
    const startVal = parseStrictInt(payload.start_value, "start_value");
    return {
      current_value: startVal,
      chosen_nodes: [],
      layer_values: [startVal],
      boss_target: parseStrictInt(payload.boss_target, "boss_target"),
    };
  }
  const gridSize = parseStrictInt(payload.grid_size, "grid_size");
  const cells = Array.from({ length: gridSize }, () => Array(gridSize).fill(null));
  for (const given of payload.given_cells || []) {
    const r = parseStrictInt(given.row, "given.row");
    const c = parseStrictInt(given.col, "given.col");
    cells[r][c] = String(given.symbol);
  }
  return { cells };
}

function applyMathOp(val, op, operand) {
  let res;
  if (op === "add") {
    res = val + operand;
  } else if (op === "sub") {
    res = val - operand;
  } else if (op === "mul") {
    res = val * operand;
  } else if (op === "div") {
    if (operand <= 0 || val % operand !== 0) {
      return null;
    }
    res = Math.trunc(val / operand);
  } else {
    return null;
  }
  return res >= 0 ? res : null;
}

export function evaluateMathPathPayload(payload) {
  const errors = [];
  const layers = payload?.layers || [];
  if (!Array.isArray(layers) || layers.length < 2 || layers.length > 3) {
    return {
      valid_setup: false,
      total_paths: 0,
      winning_paths: [],
      losing_paths: [],
      errors: ["math_path_v1 requires 2 or 3 layers."],
    };
  }

  for (let lIdx = 0; lIdx < layers.length; lIdx += 1) {
    const layer = layers[lIdx];
    if (!Array.isArray(layer) || layer.length < 2 || layer.length > 3) {
      errors.push(`Layer ${lIdx} must contain 2 or 3 nodes.`);
    } else {
      const seenIds = new Set();
      for (const node of layer) {
        const nid = String(node?.node_id ?? "");
        if (!nid || seenIds.has(nid)) {
          errors.push(`Duplicate or empty node_id '${nid}' in layer ${lIdx}.`);
        }
        seenIds.add(nid);
        if (parseStrictInt(node?.operand ?? 0, "operand") < 1) {
          errors.push(`Node '${nid}' operand must be >= 1.`);
        }
      }
    }
  }

  if (errors.length > 0) {
    return {
      valid_setup: false,
      total_paths: 0,
      winning_paths: [],
      losing_paths: [],
      errors,
    };
  }

  const startVal = parseStrictInt(payload.start_value, "start_value");
  const bossTarget = parseStrictInt(payload.boss_target, "boss_target");
  const winning = [];
  const losing = [];

  function dfs(lIdx, curVal, chosen) {
    if (lIdx === layers.length) {
      if (curVal > bossTarget) {
        winning.push([[...chosen], curVal]);
      } else {
        losing.push([[...chosen], curVal]);
      }
      return;
    }
    for (const node of layers[lIdx]) {
      const nid = String(node.node_id);
      const nxt = applyMathOp(curVal, String(node.op), parseStrictInt(node.operand, "operand"));
      if (nxt === null) {
        errors.push(
          `Invalid intermediate value along path ${JSON.stringify([...chosen, nid])} (${curVal} ${node.op} ${node.operand}).`
        );
        continue;
      }
      chosen.push(nid);
      dfs(lIdx + 1, nxt, chosen);
      chosen.pop();
    }
  }

  dfs(0, startVal, []);
  return {
    valid_setup: errors.length === 0,
    total_paths: winning.length + losing.length,
    winning_paths: winning,
    losing_paths: losing,
    errors,
  };
}

function mathPathBestNextNode(payload, chosenNodes, currentValue) {
  const layers = payload?.layers || [];
  const startLayer = chosenNodes.length;
  if (startLayer >= layers.length) {
    return null;
  }
  const bossTarget = parseStrictInt(payload.boss_target, "boss_target");

  function canWin(lIdx, val) {
    if (lIdx === layers.length) {
      return val > bossTarget;
    }
    for (const node of layers[lIdx]) {
      const nxt = applyMathOp(val, String(node.op), parseStrictInt(node.operand, "operand"));
      if (nxt !== null && canWin(lIdx + 1, nxt)) {
        return true;
      }
    }
    return false;
  }

  for (const node of layers[startLayer]) {
    const nxt = applyMathOp(currentValue, String(node.op), parseStrictInt(node.operand, "operand"));
    if (nxt !== null && canWin(startLayer + 1, nxt)) {
      return String(node.node_id);
    }
  }
  return null;
}

/**
 * Construct fresh puzzle_state for boss_frame_json v2.
 */
export function initPuzzleState(variant) {
  const interactionType = inferInteractionType(variant);
  const payload = variant?.payload || {};
  const boardState = initialBoardState(interactionType, payload);
  const initHash = canonicalStateHash(interactionType, boardState);
  return {
    board_step_seq: 0,
    board_state: boardState,
    undo_stack: [],
    visit_counts: { [initHash]: 1 },
    move_history: [],
    oscillation_count: 0,
    legal_moves_since_reset: 0,
    consecutive_violations_on_step: 0,
    total_violations: 0,
    max_scaffold_used: "L0",
    stagnation_steps_since_hint: 0,
    reached_milestones: [],
    pending_rule_check: null,
  };
}

export const initial_puzzle_state = initPuzzleState;

/**
 * Compute scoped 4-tier discrete logic_challenge slot score in {1.0, 0.8, 0.5, 0.25}.
 */
export function computeLogicSlotScore(puzzleState) {
  const maxScaffold = String(puzzleState?.max_scaffold_used ?? "L0");
  const totalViolations = Number(puzzleState?.total_violations ?? 0) || 0;
  if (maxScaffold === "guided_step") {
    return 0.25;
  }
  if (maxScaffold === "L2") {
    return 0.5;
  }
  if (totalViolations >= 2) {
    return 0.8;
  }
  return 1.0;
}

function pushUndoSnapshot(state, boardState) {
  if (!Array.isArray(state.undo_stack)) {
    state.undo_stack = [];
  }
  state.undo_stack.push(deepClone(boardState));
  while (state.undo_stack.length > MAX_UNDO_STACK_LEN) {
    state.undo_stack.shift();
  }
}

function recordVisit(state, stateHash) {
  if (!state.visit_counts || typeof state.visit_counts !== "object") {
    state.visit_counts = {};
  }
  const visitCounts = state.visit_counts;
  visitCounts[stateHash] = (Number(visitCounts[stateHash]) || 0) + 1;
  let keys = Object.keys(visitCounts);
  while (keys.length > MAX_VISIT_COUNTS_KEYS) {
    const evictKey = keys.find((k) => k !== stateHash);
    if (evictKey === undefined) {
      break;
    }
    delete visitCounts[evictKey];
    keys = Object.keys(visitCounts);
  }
}

function hanoiShortestPath(pegs, diskCount, goalPeg) {
  const targetStack = Array.from({ length: diskCount }, (_, idx) => diskCount - idx);
  const startState = pegs.map((p) => [...p]);
  if (startState.length !== 3) {
    return [0, null];
  }
  if (arraysEqual(startState[goalPeg], targetStack)) {
    return [0, null];
  }

  const encode = (st) => st.map((p) => p.join(",")).join("|");
  const queue = [{ state: startState, firstMove: null, dist: 0 }];
  let head = 0;
  const visited = new Set([encode(startState)]);

  while (head < queue.length) {
    const { state: curState, firstMove, dist } = queue[head];
    head += 1;
    if (visited.size > 256) {
      break;
    }
    for (let src = 0; src < 3; src += 1) {
      if (curState[src].length === 0) {
        continue;
      }
      const disk = curState[src][curState[src].length - 1];
      for (let dst = 0; dst < 3; dst += 1) {
        if (src === dst) {
          continue;
        }
        const dstPeg = curState[dst];
        if (dstPeg.length > 0 && disk > dstPeg[dstPeg.length - 1]) {
          continue;
        }
        const nextPegs = curState.map((p) => [...p]);
        nextPegs[src].pop();
        nextPegs[dst].push(disk);
        const key = encode(nextPegs);
        if (visited.has(key)) {
          continue;
        }
        const fm = firstMove !== null ? firstMove : [src, dst];
        if (arraysEqual(nextPegs[goalPeg], targetStack)) {
          return [dist + 1, fm];
        }
        visited.add(key);
        queue.push({ state: nextPegs, firstMove: fm, dist: dist + 1 });
      }
    }
  }
  return [0, null];
}

function subgridBounds(row, col, subgridShape) {
  if (!Array.isArray(subgridShape) || subgridShape.length < 2) {
    return null;
  }
  const bh = parseStrictInt(subgridShape[0], "subgridShape[0]");
  const bw = parseStrictInt(subgridShape[1], "subgridShape[1]");
  if (bh <= 0 || bw <= 0) {
    return null;
  }
  const r0 = Math.trunc(row / bh) * bh;
  const c0 = Math.trunc(col / bw) * bw;
  return [r0, r0 + bh, c0, c0 + bw];
}

function candidatesForCell(cells, row, col, gridSize, symbolSet, subgridShape) {
  const used = new Set();
  for (let c = 0; c < gridSize; c += 1) {
    if (c !== col && cells[row][c] !== null && cells[row][c] !== undefined) {
      used.add(String(cells[row][c]));
    }
  }
  for (let r = 0; r < gridSize; r += 1) {
    if (r !== row && cells[r][col] !== null && cells[r][col] !== undefined) {
      used.add(String(cells[r][col]));
    }
  }
  const bounds = subgridBounds(row, col, subgridShape);
  if (bounds !== null) {
    const [r0, r1, c0, c1] = bounds;
    for (let r = r0; r < r1; r += 1) {
      for (let c = c0; c < c1; c += 1) {
        if ((r !== row || c !== col) && cells[r][c] !== null && cells[r][c] !== undefined) {
          used.add(String(cells[r][c]));
        }
      }
    }
  }
  return symbolSet.filter((sym) => !used.has(sym));
}

export function solveRuleGridUniqueNakedSingle(payload, currentCells = null, maxNodes = 2000) {
  const errors = [];
  const gridSize = parseStrictInt(payload.grid_size, "grid_size");
  const symbolSet = (payload.symbol_set || []).map((s) => String(s));
  const subgridShape = payload.subgrid_shape || null;

  if (![3, 4, 5, 6].includes(gridSize)) {
    errors.push(`Unsupported grid_size=${gridSize}`);
  }
  if (symbolSet.length !== gridSize || new Set(symbolSet).size !== gridSize) {
    errors.push("symbol_set must contain grid_size unique symbols.");
  }
  if (gridSize === 4 && (!Array.isArray(subgridShape) || subgridShape[0] !== 2 || subgridShape[1] !== 2)) {
    errors.push("4x4 rule_grid_v1 requires subgrid_shape=[2, 2].");
  }
  if (gridSize === 6 && (!Array.isArray(subgridShape) || subgridShape[0] !== 2 || subgridShape[1] !== 3)) {
    errors.push("6x6 rule_grid_v1 requires subgrid_shape=[2, 3].");
  }

  const coordKey = (r, c) => `${r},${c}`;
  const blockedSet = new Set();
  for (const blk of payload.blocked_cells || []) {
    const r = parseStrictInt(blk.row, "blocked.row");
    const c = parseStrictInt(blk.col, "blocked.col");
    const ck = coordKey(r, c);
    if (!(r >= 0 && r < gridSize && c >= 0 && c < gridSize)) {
      errors.push(`blocked_cell out of bounds: (${r}, ${c})`);
    } else if (blockedSet.has(ck)) {
      errors.push(`duplicate blocked_cell: (${r}, ${c})`);
    } else {
      blockedSet.add(ck);
    }
  }

  const givenMap = new Map();
  for (const g of payload.given_cells || []) {
    const r = parseStrictInt(g.row, "given.row");
    const c = parseStrictInt(g.col, "given.col");
    const sym = String(g.symbol);
    const ck = coordKey(r, c);
    if (!(r >= 0 && r < gridSize && c >= 0 && c < gridSize)) {
      errors.push(`given_cell out of bounds: (${r}, ${c})`);
    } else if (blockedSet.has(ck)) {
      errors.push(`given_cell overlaps blocked_cell: (${r}, ${c})`);
    } else if (givenMap.has(ck)) {
      errors.push(`duplicate given_cell: (${r}, ${c})`);
    } else if (!symbolSet.includes(sym)) {
      errors.push(`given_cell symbol '${sym}' not in symbol_set`);
    } else {
      givenMap.set(ck, sym);
    }
  }

  let workGrid;
  if (currentCells !== null && currentCells !== undefined) {
    workGrid = deepClone(currentCells);
  } else {
    workGrid = Array.from({ length: gridSize }, () => Array(gridSize).fill(null));
    for (const [ck, sym] of givenMap.entries()) {
      const [r, c] = ck.split(",").map(Number);
      workGrid[r][c] = sym;
    }
  }

  if (errors.length === 0) {
    for (let r = 0; r < gridSize; r += 1) {
      for (let c = 0; c < gridSize; c += 1) {
        const val = workGrid[r][c];
        const ck = coordKey(r, c);
        if (blockedSet.has(ck) && val !== null && val !== undefined) {
          errors.push(`blocked_cell (${r}, ${c}) is occupied.`);
        }
        if (givenMap.has(ck) && val !== givenMap.get(ck)) {
          errors.push(`given_cell (${r}, ${c}) modified.`);
        }
        if (val !== null && val !== undefined) {
          if (!symbolSet.includes(val)) {
            errors.push(`Unknown symbol '${val}' at (${r}, ${c}).`);
          } else if (!candidatesForCell(workGrid, r, c, gridSize, symbolSet, subgridShape).includes(val)) {
            errors.push(`Conflict at (${r}, ${c}) with symbol '${val}'.`);
          }
        }
      }
    }
  }

  if (errors.length > 0) {
    return {
      valid_setup: false,
      solution_count: 0,
      naked_single_solvable: false,
      board_solvable: false,
      search_truncated: false,
      solution_grid: null,
      dead_end_cells: [],
      naked_single_hint: null,
      errors,
    };
  }

  const deadEndCells = [];
  let firstNakedSingle = null;
  for (let r = 0; r < gridSize; r += 1) {
    for (let c = 0; c < gridSize; c += 1) {
      const ck = coordKey(r, c);
      if (blockedSet.has(ck) || workGrid[r][c] !== null) {
        continue;
      }
      const cands = candidatesForCell(workGrid, r, c, gridSize, symbolSet, subgridShape);
      if (cands.length === 0) {
        deadEndCells.push({ row: r, col: c });
      } else if (cands.length === 1 && firstNakedSingle === null) {
        firstNakedSingle = { row: r, col: c, symbol: cands[0] };
      }
    }
  }

  // Naked-single propagation
  const nsGrid = deepClone(workGrid);
  let nsStuck = false;
  while (true) {
    let progressed = false;
    for (let r = 0; r < gridSize; r += 1) {
      for (let c = 0; c < gridSize; c += 1) {
        const ck = coordKey(r, c);
        if (blockedSet.has(ck) || nsGrid[r][c] !== null) {
          continue;
        }
        const cands = candidatesForCell(nsGrid, r, c, gridSize, symbolSet, subgridShape);
        if (cands.length === 0) {
          nsStuck = true;
          break;
        }
        if (cands.length === 1) {
          nsGrid[r][c] = cands[0];
          progressed = true;
        }
      }
      if (nsStuck) {
        break;
      }
    }
    if (nsStuck || !progressed) {
      break;
    }
  }

  let nakedSingleSolvable = !nsStuck;
  if (nakedSingleSolvable) {
    for (let r = 0; r < gridSize; r += 1) {
      for (let c = 0; c < gridSize; c += 1) {
        if (!blockedSet.has(coordKey(r, c)) && nsGrid[r][c] === null) {
          nakedSingleSolvable = false;
          break;
        }
      }
      if (!nakedSingleSolvable) {
        break;
      }
    }
  }

  // Bounded backtracking up to 2 solutions
  const btGrid = deepClone(workGrid);
  const solutions = [];
  let nodesVisited = 0;
  let searchTruncated = false;

  function backtrack() {
    if (solutions.length >= 2 || searchTruncated) {
      return;
    }
    nodesVisited += 1;
    if (maxNodes > 0 && nodesVisited > maxNodes) {
      searchTruncated = true;
      return;
    }
    let bestCell = null;
    let bestCands = null;
    for (let r = 0; r < gridSize; r += 1) {
      for (let c = 0; c < gridSize; c += 1) {
        if (blockedSet.has(coordKey(r, c)) || btGrid[r][c] !== null) {
          continue;
        }
        const cands = candidatesForCell(btGrid, r, c, gridSize, symbolSet, subgridShape);
        if (cands.length === 0) {
          return;
        }
        if (bestCands === null || cands.length < bestCands.length) {
          bestCell = [r, c];
          bestCands = cands;
          if (bestCands.length === 1) {
            break;
          }
        }
      }
      if (bestCands !== null && bestCands.length === 1) {
        break;
      }
    }

    if (bestCell === null) {
      solutions.push(deepClone(btGrid));
      return;
    }

    const [rr, cc] = bestCell;
    for (const cand of bestCands) {
      btGrid[rr][cc] = cand;
      backtrack();
      btGrid[rr][cc] = null;
      if (solutions.length >= 2 || searchTruncated) {
        return;
      }
    }
  }

  if (deadEndCells.length === 0) {
    backtrack();
  }

  const solutionCount = solutions.length;
  const firstSol = solutions.length > 0 ? solutions[0] : null;
  let boardSolvable;
  if (currentCells !== null && searchTruncated && solutionCount === 0 && deadEndCells.length === 0) {
    boardSolvable = true;
  } else {
    boardSolvable = solutionCount >= 1;
  }

  if (firstNakedSingle === null && firstSol !== null) {
    for (let r = 0; r < gridSize; r += 1) {
      for (let c = 0; c < gridSize; c += 1) {
        if (!blockedSet.has(coordKey(r, c)) && workGrid[r][c] === null) {
          firstNakedSingle = { row: r, col: c, symbol: firstSol[r][c] };
          break;
        }
      }
      if (firstNakedSingle !== null) {
        break;
      }
    }
  }

  if (currentCells === null && "solution_grid" in payload) {
    const declaredSol = payload.solution_grid;
    if (solutionCount !== 1 || !gridsEqual(firstSol, declaredSol)) {
      errors.push("Declared solution_grid does not match unique valid solution.");
    }
  }

  return {
    valid_setup: errors.length === 0,
    solution_count: solutionCount,
    naked_single_solvable: nakedSingleSolvable,
    board_solvable: boardSolvable,
    search_truncated: searchTruncated,
    solution_grid: firstSol,
    dead_end_cells: deadEndCells,
    naked_single_hint: firstNakedSingle,
    errors,
  };
}

function selectRuleCheckPrompt(ruleId, payload, ruleCatalog) {
  const templates = payload?.rule_check_templates;
  if (Array.isArray(templates)) {
    for (const tpl of templates) {
      if (tpl && typeof tpl === "object" && tpl.rule_id === ruleId) {
        return deepClone(tpl);
      }
    }
    for (const tpl of templates) {
      if (tpl && typeof tpl === "object") {
        return deepClone(tpl);
      }
    }
  }

  const cueEntry = resolveRuleCue(ruleId, ruleCatalog);
  return {
    check_id: `chk_${ruleId.toLowerCase()}`,
    rule_id: ruleId,
    prompt_cue: deepClone(cueEntry.cue),
    options: [
      {
        option_id: "opt_rule_ok",
        visual_kind: "rule_badge",
        visual_payload: { rule_id: ruleId, valid: true },
        is_correct: true,
      },
      {
        option_id: "opt_rule_bad",
        visual_kind: "rule_badge",
        visual_payload: { rule_id: ruleId, valid: false },
        is_correct: false,
      },
    ],
  };
}

function buildViolationResult(
  state,
  payload,
  ruleCatalog,
  { ruleId, conflictTargets, boardSolvable = null }
) {
  state.consecutive_violations_on_step = (Number(state.consecutive_violations_on_step) || 0) + 1;
  state.total_violations = (Number(state.total_violations) || 0) + 1;
  const cueEntry = resolveRuleCue(ruleId, ruleCatalog);

  if (state.consecutive_violations_on_step >= 2) {
    const prompt = selectRuleCheckPrompt(ruleId, payload, ruleCatalog);
    state.pending_rule_check = deepClone(prompt);
    return makeStepResult({
      step_status: "rule_check_required",
      is_correct: false,
      board_state: deepClone(state.board_state),
      board_step_seq: Number(state.board_step_seq),
      puzzle_state: state,
      violated_rule_id: ruleId,
      conflict_targets: conflictTargets,
      rule_explanation_cue: cueEntry,
      rule_check_prompt: prompt,
      board_solvable: boardSolvable,
      scaffold_level: String(state.max_scaffold_used ?? "L0"),
    });
  }

  return makeStepResult({
    step_status: "illegal_reverted",
    is_correct: false,
    board_state: deepClone(state.board_state),
    board_step_seq: Number(state.board_step_seq),
    puzzle_state: state,
    violated_rule_id: ruleId,
    conflict_targets: conflictTargets,
    rule_explanation_cue: cueEntry,
    board_solvable: boardSolvable,
    scaffold_level: String(state.max_scaffold_used ?? "L0"),
  });
}

/**
 * Validate and apply one puzzle action on puzzle_state.
 */
export function applyPuzzleMove(variant, puzzleState, actionPayload, ruleCatalog = null) {
  if (!actionPayload || typeof actionPayload !== "object" || !("action" in actionPayload)) {
    throw new Error("action_payload must be an object containing 'action'.");
  }

  const interactionType = inferInteractionType(variant);
  const payload = variant?.payload || {};
  const state = deepClone(puzzleState);
  const action = String(actionPayload.action).trim();

  const pending = state.pending_rule_check;
  if (pending !== null && pending !== undefined && ["move", "place", "choose_node", "hint", "undo"].includes(action)) {
    const rid = String(pending.rule_id || "");
    return makeStepResult({
      step_status: "rule_check_required",
      is_correct: false,
      board_state: deepClone(state.board_state),
      board_step_seq: Number(state.board_step_seq),
      puzzle_state: state,
      violated_rule_id: rid || null,
      rule_explanation_cue: rid ? resolveRuleCue(rid, ruleCatalog) : null,
      rule_check_prompt: deepClone(pending),
      scaffold_level: String(state.max_scaffold_used ?? "L0"),
    });
  }

  if (action === "rule_check_answer") {
    const checkId = actionPayload.check_id;
    const selectedOpt = actionPayload.selected_option_id;
    if (!pending || String(pending.check_id) !== String(checkId)) {
      const rid = pending && typeof pending === "object" ? String(pending.rule_id || "") : "";
      return makeStepResult({
        step_status: "rule_check_required",
        is_correct: false,
        board_state: deepClone(state.board_state),
        board_step_seq: Number(state.board_step_seq),
        puzzle_state: state,
        violated_rule_id: rid || null,
        rule_explanation_cue: rid ? resolveRuleCue(rid, ruleCatalog) : null,
        rule_check_prompt: pending && typeof pending === "object" ? deepClone(pending) : null,
        scaffold_level: String(state.max_scaffold_used ?? "L0"),
      });
    }

    let matchedCorrect = false;
    for (const opt of pending.options || []) {
      if (
        opt &&
        typeof opt === "object" &&
        String(opt.option_id) === String(selectedOpt) &&
        Boolean(opt.is_correct)
      ) {
        matchedCorrect = true;
        break;
      }
    }

    if (!matchedCorrect) {
      const rid = String(pending.rule_id || "");
      return makeStepResult({
        step_status: "rule_check_required",
        is_correct: false,
        board_state: deepClone(state.board_state),
        board_step_seq: Number(state.board_step_seq),
        puzzle_state: state,
        violated_rule_id: rid || null,
        rule_explanation_cue: rid ? resolveRuleCue(rid, ruleCatalog) : null,
        rule_check_prompt: deepClone(pending),
        scaffold_level: String(state.max_scaffold_used ?? "L0"),
      });
    }

    state.pending_rule_check = null;
    state.consecutive_violations_on_step = 0;
    state.board_step_seq = Number(state.board_step_seq) + 1;
    return makeStepResult({
      step_status: "applied",
      is_correct: true,
      board_state: deepClone(state.board_state),
      board_step_seq: Number(state.board_step_seq),
      puzzle_state: state,
      scaffold_level: String(state.max_scaffold_used ?? "L0"),
    });
  }

  if (action === "reset") {
    const freshBoard = initialBoardState(interactionType, payload);
    const initHash = canonicalStateHash(interactionType, freshBoard);
    state.board_state = freshBoard;
    state.board_step_seq = Number(state.board_step_seq) + 1;
    state.undo_stack = [];
    state.visit_counts = { [initHash]: 1 };
    state.move_history = [];
    state.oscillation_count = 0;
    state.legal_moves_since_reset = 0;
    state.stagnation_steps_since_hint = 0;
    state.consecutive_violations_on_step = 0;
    state.pending_rule_check = null;
    delete state.last_hint_distance;
    return makeStepResult({
      step_status: "applied",
      is_correct: true,
      board_state: deepClone(freshBoard),
      board_step_seq: Number(state.board_step_seq),
      puzzle_state: state,
      board_solvable: interactionType === "rule_grid_v1" || interactionType === "math_path_v1" ? true : null,
      scaffold_level: String(state.max_scaffold_used ?? "L0"),
    });
  }

  if (action === "undo") {
    const undoStack = state.undo_stack || [];
    if (undoStack.length > 0) {
      state.board_state = undoStack.pop();
      state.board_step_seq = Number(state.board_step_seq) + 1;
      state.consecutive_violations_on_step = 0;
    }
    let solvable = null;
    if (interactionType === "rule_grid_v1") {
      const sol = solveRuleGridUniqueNakedSingle(payload, state.board_state.cells);
      solvable = Boolean(sol.board_solvable);
    } else if (interactionType === "math_path_v1") {
      const bs = state.board_state;
      solvable =
        bs.chosen_nodes.length >= (payload.layers || []).length
          ? Number(bs.current_value) > Number(payload.boss_target)
          : mathPathBestNextNode(payload, bs.chosen_nodes, Number(bs.current_value)) !== null;
    }
    return makeStepResult({
      step_status: "applied",
      is_correct: true,
      board_state: deepClone(state.board_state),
      board_step_seq: Number(state.board_step_seq),
      puzzle_state: state,
      board_solvable: solvable,
      scaffold_level: String(state.max_scaffold_used ?? "L0"),
    });
  }

  if (action === "hint") {
    const curScaffold = String(state.max_scaffold_used ?? "L0");
    if (curScaffold === "L0") {
      state.max_scaffold_used = "L2";
    } else if (curScaffold === "L2") {
      state.max_scaffold_used = "guided_step";
    }
    state.stagnation_steps_since_hint = 0;
    const newScaffold = String(state.max_scaffold_used);

    let hintSpec = null;
    let solvable = null;
    if (interactionType === "tower_hanoi_v1") {
      const pegs = state.board_state.pegs;
      const [dist, nextMove] = hanoiShortestPath(
        pegs,
        parseStrictInt(payload.disk_count, "disk_count"),
        parseStrictInt(payload.goal_peg, "goal_peg")
      );
      state.last_hint_distance = dist;
      if (nextMove !== null) {
        const [fp, tp] = nextMove;
        hintSpec = {
          kind: "hanoi_move",
          from_peg: fp,
          to_peg: tp,
          disk: pegs[fp][pegs[fp].length - 1],
          remaining_steps: dist,
          scaffold_level: newScaffold,
        };
      }
    } else if (interactionType === "math_path_v1") {
      const bs = state.board_state;
      const chosen = [...(bs.chosen_nodes || [])];
      const curVal = parseStrictInt(bs.current_value, "current_value");
      const bestNid = mathPathBestNextNode(payload, chosen, curVal);
      solvable = bestNid !== null;
      if (bestNid !== null) {
        hintSpec = {
          kind: "path_node",
          layer_index: chosen.length,
          node_id: bestNid,
          scaffold_level: newScaffold,
        };
      } else {
        hintSpec = {
          kind: "dead_end_undo",
          rule_id: "RULE_DEAD_END",
          suggest_action: "undo",
          current_value: curVal,
          boss_target: parseStrictInt(payload.boss_target, "boss_target"),
          cue: resolveRuleCue("RULE_DEAD_END", ruleCatalog),
          scaffold_level: newScaffold,
        };
      }
    } else {
      const cells = state.board_state.cells;
      const sol = solveRuleGridUniqueNakedSingle(payload, cells);
      solvable = Boolean(sol.board_solvable);
      if (!solvable) {
        hintSpec = {
          kind: "dead_end_undo",
          rule_id: "RULE_DEAD_END",
          suggest_action: "undo",
          dead_end_cells: sol.dead_end_cells,
          cue: resolveRuleCue("RULE_DEAD_END", ruleCatalog),
          scaffold_level: newScaffold,
        };
      } else if (sol.naked_single_hint !== null) {
        const ns = sol.naked_single_hint;
        hintSpec = {
          kind: "grid_cell",
          row: ns.row,
          col: ns.col,
          symbol: ns.symbol,
          scaffold_level: newScaffold,
        };
      }
    }

    return makeStepResult({
      step_status: "applied",
      is_correct: true,
      board_state: deepClone(state.board_state),
      board_step_seq: Number(state.board_step_seq),
      puzzle_state: state,
      hint_spec: hintSpec,
      board_solvable: solvable,
      scaffold_level: newScaffold,
    });
  }

  if (action === "move") {
    if (interactionType !== "tower_hanoi_v1") {
      throw new Error("Action 'move' is only valid for tower_hanoi_v1.");
    }
    if (!("from_peg" in actionPayload) || !("to_peg" in actionPayload)) {
      throw new Error("move requires integer from_peg and to_peg.");
    }
    const fromPeg = parseStrictInt(actionPayload.from_peg, "from_peg");
    const toPeg = parseStrictInt(actionPayload.to_peg, "to_peg");
    const rawSelected = actionPayload.selected_disk;
    const selectedDisk =
      rawSelected !== null && rawSelected !== undefined
        ? parseStrictInt(rawSelected, "selected_disk")
        : null;
    const pegs = state.board_state.pegs;

    if (
      !(fromPeg >= 0 && fromPeg < 3 && toPeg >= 0 && toPeg < 3) ||
      fromPeg === toPeg ||
      pegs[fromPeg].length === 0 ||
      (selectedDisk !== null && selectedDisk !== pegs[fromPeg][pegs[fromPeg].length - 1])
    ) {
      return buildViolationResult(state, payload, ruleCatalog, {
        ruleId: "RULE_TOP_ONLY",
        conflictTargets: [
          { kind: "peg", peg: fromPeg },
          { kind: "badge", rule_badge_id: RULE_BADGE_MAP.RULE_TOP_ONLY },
        ],
      });
    }

    const movingDisk = pegs[fromPeg][pegs[fromPeg].length - 1];
    if (pegs[toPeg].length > 0 && movingDisk > pegs[toPeg][pegs[toPeg].length - 1]) {
      return buildViolationResult(state, payload, ruleCatalog, {
        ruleId: "RULE_BIG_ON_SMALL",
        conflictTargets: [
          { kind: "disk", peg: fromPeg, disk: movingDisk },
          { kind: "disk", peg: toPeg, disk: pegs[toPeg][pegs[toPeg].length - 1] },
          { kind: "badge", rule_badge_id: RULE_BADGE_MAP.RULE_BIG_ON_SMALL },
        ],
      });
    }

    pushUndoSnapshot(state, state.board_state);
    pegs[fromPeg].pop();
    pegs[toPeg].push(movingDisk);
    state.board_step_seq = Number(state.board_step_seq) + 1;
    state.consecutive_violations_on_step = 0;
    state.legal_moves_since_reset = (Number(state.legal_moves_since_reset) || 0) + 1;

    if (!Array.isArray(state.move_history)) {
      state.move_history = [];
    }
    const moveHistory = state.move_history;
    if (
      moveHistory.length > 0 &&
      moveHistory[moveHistory.length - 1][0] === toPeg &&
      moveHistory[moveHistory.length - 1][1] === fromPeg
    ) {
      state.oscillation_count = (Number(state.oscillation_count) || 0) + 1;
    }
    moveHistory.push([fromPeg, toPeg]);
    if (moveHistory.length > MAX_UNDO_STACK_LEN) {
      moveHistory.shift();
    }

    const h = canonicalStateHash("tower_hanoi_v1", state.board_state);
    recordVisit(state, h);

    const diskCount = parseStrictInt(payload.disk_count, "disk_count");
    const goalPeg = parseStrictInt(payload.goal_peg, "goal_peg");
    const targetStack = Array.from({ length: diskCount }, (_, idx) => diskCount - idx);

    if (arraysEqual(pegs[goalPeg], targetStack)) {
      return makeStepResult({
        step_status: "solved",
        is_correct: true,
        board_state: deepClone(state.board_state),
        board_step_seq: Number(state.board_step_seq),
        puzzle_state: state,
        scaffold_level: String(state.max_scaffold_used ?? "L0"),
        slot_score: computeLogicSlotScore(state),
      });
    }

    if (!Array.isArray(state.reached_milestones)) {
      state.reached_milestones = [];
    }
    const reached = state.reached_milestones;
    let milestoneHit = false;
    if (diskCount === 4) {
      for (const m of payload.milestone_thresholds || []) {
        if (!m || typeof m !== "object") {
          continue;
        }
        const mid = m.id;
        if (reached.includes(mid)) {
          continue;
        }
        if (m.kind === "goal_prefix") {
          const prefix = (m.disks || []).map((x) => parseStrictInt(x, "milestone.disk"));
          if (
            pegs[goalPeg].length >= prefix.length &&
            arraysEqual(pegs[goalPeg].slice(0, prefix.length), prefix)
          ) {
            reached.push(mid);
            milestoneHit = true;
          }
        }
      }
    }

    if (milestoneHit) {
      return makeStepResult({
        step_status: "milestone_reached",
        is_correct: true,
        board_state: deepClone(state.board_state),
        board_step_seq: Number(state.board_step_seq),
        puzzle_state: state,
        scaffold_level: String(state.max_scaffold_used ?? "L0"),
      });
    }

    const optimalSteps = parseStrictInt(payload.optimal_steps ?? 1, "optimal_steps");
    const visitCount = Number(state.visit_counts[h] || 0);
    const isLooping =
      visitCount >= 3 ||
      (Number(state.oscillation_count) || 0) >= 2 ||
      (Number(state.legal_moves_since_reset) || 0) > 2 * optimalSteps;

    const curMaxScaffold = String(state.max_scaffold_used ?? "L0");
    if (curMaxScaffold === "L2" || curMaxScaffold === "guided_step") {
      state.stagnation_steps_since_hint = (Number(state.stagnation_steps_since_hint) || 0) + 1;
    }

    let hintSpec = null;
    if (
      isLooping ||
      (curMaxScaffold === "L2" && (Number(state.stagnation_steps_since_hint) || 0) >= 2)
    ) {
      const [dist, nextMove] = hanoiShortestPath(pegs, diskCount, goalPeg);
      if (curMaxScaffold === "L0") {
        state.max_scaffold_used = "L2";
        state.stagnation_steps_since_hint = 0;
        state.last_hint_distance = dist;
      } else if (
        curMaxScaffold === "L2" &&
        (Number(state.stagnation_steps_since_hint) || 0) >= 2
      ) {
        const prevDist = state.last_hint_distance;
        if (prevDist === undefined || prevDist === null || dist >= Number(prevDist)) {
          state.max_scaffold_used = "guided_step";
        }
        state.stagnation_steps_since_hint = 0;
        state.last_hint_distance = dist;
      }

      if (nextMove !== null) {
        const [fp, tp] = nextMove;
        hintSpec = {
          kind: "hanoi_move",
          from_peg: fp,
          to_peg: tp,
          disk: pegs[fp][pegs[fp].length - 1],
          remaining_steps: dist,
          scaffold_level: String(state.max_scaffold_used),
        };
      }
    }

    return makeStepResult({
      step_status: "applied",
      is_correct: true,
      board_state: deepClone(state.board_state),
      board_step_seq: Number(state.board_step_seq),
      puzzle_state: state,
      hint_spec: hintSpec,
      scaffold_level: String(state.max_scaffold_used ?? "L0"),
    });
  }

  if (action === "place") {
    if (interactionType !== "rule_grid_v1") {
      throw new Error("Action 'place' is only valid for rule_grid_v1.");
    }
    if (!("row" in actionPayload) || !("col" in actionPayload)) {
      throw new Error("place requires integer row and col.");
    }
    const row = parseStrictInt(actionPayload.row, "row");
    const col = parseStrictInt(actionPayload.col, "col");
    const gridSize = parseStrictInt(payload.grid_size, "grid_size");
    if (!(row >= 0 && row < gridSize && col >= 0 && col < gridSize)) {
      throw new Error(`Cell (${row}, ${col}) out of bounds for ${gridSize}x${gridSize} grid.`);
    }

    const rawSymbol = actionPayload.symbol;
    const symbol = rawSymbol !== null && rawSymbol !== undefined ? String(rawSymbol) : null;
    const symbolSet = (payload.symbol_set || []).map((s) => String(s));
    if (symbol !== null && !symbolSet.includes(symbol)) {
      throw new Error(`Symbol '${symbol}' is not in variant symbol_set.`);
    }

    const givenCoords = new Set(
      (payload.given_cells || []).map(
        (g) => `${parseStrictInt(g.row, "g.row")},${parseStrictInt(g.col, "g.col")}`
      )
    );
    const blockedCoords = new Set(
      (payload.blocked_cells || []).map(
        (b) => `${parseStrictInt(b.row, "b.row")},${parseStrictInt(b.col, "b.col")}`
      )
    );
    const cells = state.board_state.cells;
    const ck = `${row},${col}`;

    if (givenCoords.has(ck)) {
      return buildViolationResult(state, payload, ruleCatalog, {
        ruleId: "RULE_GIVEN_LOCKED",
        conflictTargets: [
          { kind: "cell", row, col },
          { kind: "badge", rule_badge_id: RULE_BADGE_MAP.RULE_GIVEN_LOCKED },
        ],
      });
    }
    if (blockedCoords.has(ck)) {
      return buildViolationResult(state, payload, ruleCatalog, {
        ruleId: "RULE_CELL_BLOCKED",
        conflictTargets: [
          { kind: "cell", row, col },
          { kind: "badge", rule_badge_id: RULE_BADGE_MAP.RULE_CELL_BLOCKED },
        ],
      });
    }

    if (symbol !== null) {
      for (let c = 0; c < gridSize; c += 1) {
        if (c !== col && cells[row][c] === symbol) {
          return buildViolationResult(state, payload, ruleCatalog, {
            ruleId: "RULE_ROW_DUP",
            conflictTargets: [
              { kind: "cell", row, col },
              { kind: "cell", row, col: c },
              { kind: "row", row },
              { kind: "badge", rule_badge_id: RULE_BADGE_MAP.RULE_ROW_DUP },
            ],
          });
        }
      }
      for (let r = 0; r < gridSize; r += 1) {
        if (r !== row && cells[r][col] === symbol) {
          return buildViolationResult(state, payload, ruleCatalog, {
            ruleId: "RULE_COL_DUP",
            conflictTargets: [
              { kind: "cell", row, col },
              { kind: "cell", row: r, col },
              { kind: "col", col },
              { kind: "badge", rule_badge_id: RULE_BADGE_MAP.RULE_COL_DUP },
            ],
          });
        }
      }
      const bounds = subgridBounds(row, col, payload.subgrid_shape);
      if (bounds !== null) {
        const [r0, r1, c0, c1] = bounds;
        for (let r = r0; r < r1; r += 1) {
          for (let c = c0; c < c1; c += 1) {
            if ((r !== row || c !== col) && cells[r][c] === symbol) {
              return buildViolationResult(state, payload, ruleCatalog, {
                ruleId: "RULE_BOX_DUP",
                conflictTargets: [
                  { kind: "cell", row, col },
                  { kind: "cell", row: r, col: c },
                  { kind: "box", r0, r1, c0, c1 },
                  { kind: "badge", rule_badge_id: RULE_BADGE_MAP.RULE_BOX_DUP },
                ],
              });
            }
          }
        }
      }
    }

    if (cells[row][col] === symbol) {
      const sol = solveRuleGridUniqueNakedSingle(payload, cells);
      return makeStepResult({
        step_status: "applied",
        is_correct: true,
        board_state: deepClone(state.board_state),
        board_step_seq: Number(state.board_step_seq),
        puzzle_state: state,
        board_solvable: Boolean(sol.board_solvable),
        scaffold_level: String(state.max_scaffold_used ?? "L0"),
      });
    }

    pushUndoSnapshot(state, state.board_state);
    cells[row][col] = symbol;
    state.board_step_seq = Number(state.board_step_seq) + 1;
    state.consecutive_violations_on_step = 0;
    state.legal_moves_since_reset = (Number(state.legal_moves_since_reset) || 0) + 1;

    const h = canonicalStateHash("rule_grid_v1", state.board_state);
    recordVisit(state, h);

    let allFilled = true;
    for (let r = 0; r < gridSize; r += 1) {
      for (let c = 0; c < gridSize; c += 1) {
        if (!blockedCoords.has(`${r},${c}`) && cells[r][c] === null) {
          allFilled = false;
          break;
        }
      }
      if (!allFilled) {
        break;
      }
    }

    const solutionGrid = payload.solution_grid ?? null;
    if (allFilled && (solutionGrid === null || gridsEqual(cells, solutionGrid))) {
      return makeStepResult({
        step_status: "solved",
        is_correct: true,
        board_state: deepClone(state.board_state),
        board_step_seq: Number(state.board_step_seq),
        puzzle_state: state,
        board_solvable: true,
        scaffold_level: String(state.max_scaffold_used ?? "L0"),
        slot_score: computeLogicSlotScore(state),
      });
    }

    const sol = solveRuleGridUniqueNakedSingle(payload, cells);
    const boardSolvable = Boolean(sol.board_solvable);
    let hintSpec = null;
    if (!boardSolvable) {
      hintSpec = {
        kind: "dead_end_undo",
        rule_id: "RULE_DEAD_END",
        suggest_action: "undo",
        dead_end_cells: sol.dead_end_cells,
        cue: resolveRuleCue("RULE_DEAD_END", ruleCatalog),
      };
    }

    return makeStepResult({
      step_status: "applied",
      is_correct: true,
      board_state: deepClone(state.board_state),
      board_step_seq: Number(state.board_step_seq),
      puzzle_state: state,
      hint_spec: hintSpec,
      board_solvable: boardSolvable,
      scaffold_level: String(state.max_scaffold_used ?? "L0"),
    });
  }

  if (action === "choose_node") {
    if (interactionType !== "math_path_v1") {
      throw new Error("Action 'choose_node' is only valid for math_path_v1.");
    }
    if (!("layer_index" in actionPayload) || !("node_id" in actionPayload)) {
      throw new Error("choose_node requires integer layer_index and node_id.");
    }
    const layerIndex = parseStrictInt(actionPayload.layer_index, "layer_index");
    const nodeId = String(actionPayload.node_id);

    const layers = payload.layers || [];
    const bs = state.board_state;
    const chosenNodes = [...(bs.chosen_nodes || [])];
    if (layerIndex !== chosenNodes.length || !(layerIndex >= 0 && layerIndex < layers.length)) {
      return buildViolationResult(state, payload, ruleCatalog, {
        ruleId: "RULE_TOP_ONLY",
        conflictTargets: [
          { kind: "path_node", layer_index: layerIndex, node_id: nodeId },
          { kind: "badge", rule_badge_id: RULE_BADGE_MAP.RULE_TOP_ONLY },
        ],
      });
    }

    const node = (layers[layerIndex] || []).find((n) => String(n.node_id) === nodeId) || null;
    if (node === null) {
      throw new Error(`Unknown node_id '${nodeId}' in layer ${layerIndex}.`);
    }

    const curVal = parseStrictInt(bs.current_value, "current_value");
    const operand = parseStrictInt(node.operand, "node.operand");
    const newVal = applyMathOp(curVal, String(node.op), operand);
    if (newVal === null) {
      throw new Error(`Invalid operation for math_path_v1: ${curVal} ${node.op} ${node.operand}`);
    }

    pushUndoSnapshot(state, bs);
    chosenNodes.push(nodeId);
    const layerValues = [...(bs.layer_values || [parseStrictInt(payload.start_value, "start_value")])];
    layerValues.push(newVal);
    bs.current_value = newVal;
    bs.chosen_nodes = chosenNodes;
    bs.layer_values = layerValues;
    state.board_step_seq = Number(state.board_step_seq) + 1;
    state.consecutive_violations_on_step = 0;
    state.legal_moves_since_reset = (Number(state.legal_moves_since_reset) || 0) + 1;

    const h = canonicalStateHash("math_path_v1", bs);
    recordVisit(state, h);

    const bossTarget = parseStrictInt(payload.boss_target, "boss_target");
    if (chosenNodes.length === layers.length) {
      if (newVal > bossTarget) {
        return makeStepResult({
          step_status: "solved",
          is_correct: true,
          board_state: deepClone(bs),
          board_step_seq: Number(state.board_step_seq),
          puzzle_state: state,
          board_solvable: true,
          scaffold_level: String(state.max_scaffold_used ?? "L0"),
          slot_score: computeLogicSlotScore(state),
        });
      }
      return makeStepResult({
        step_status: "applied",
        is_correct: true,
        board_state: deepClone(bs),
        board_step_seq: Number(state.board_step_seq),
        puzzle_state: state,
        hint_spec: {
          kind: "dead_end_undo",
          rule_id: "RULE_DEAD_END",
          suggest_action: "undo",
          current_value: newVal,
          boss_target: bossTarget,
          cue: resolveRuleCue("RULE_DEAD_END", ruleCatalog),
        },
        board_solvable: false,
        scaffold_level: String(state.max_scaffold_used ?? "L0"),
      });
    }

    const solvableMid = mathPathBestNextNode(payload, chosenNodes, newVal) !== null;
    let midHint = null;
    if (!solvableMid) {
      midHint = {
        kind: "dead_end_undo",
        rule_id: "RULE_DEAD_END",
        suggest_action: "undo",
        current_value: newVal,
        boss_target: bossTarget,
        cue: resolveRuleCue("RULE_DEAD_END", ruleCatalog),
      };
    }

    return makeStepResult({
      step_status: "applied",
      is_correct: true,
      board_state: deepClone(bs),
      board_step_seq: Number(state.board_step_seq),
      puzzle_state: state,
      hint_spec: midHint,
      board_solvable: solvableMid,
      scaffold_level: String(state.max_scaffold_used ?? "L0"),
    });
  }

  throw new Error(`Unsupported puzzle action '${action}'.`);
}
