"""Deterministic template expansion, 4-way consistency, Role-Callsign Linter, and Boss check."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

DEFAULT_CONTENT_SRC = Path("content_src")
DEFAULT_WORLD_DIR = Path("world_registry")

CJK_RE = re.compile(r"[\u4e00-\u9fff\u3100-\u312f]")
PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")
PLURAL_CATEGORIES: frozenset[str] = frozenset(
    {"zero", "one", "two", "few", "many", "other"}
)

REQUIRED_RULE_FEEDBACK_IDS: frozenset[str] = frozenset(
    {
        "RULE_BIG_ON_SMALL",
        "RULE_TOP_ONLY",
        "RULE_ROW_DUP",
        "RULE_COL_DUP",
        "RULE_BOX_DUP",
        "RULE_CELL_BLOCKED",
        "RULE_GIVEN_LOCKED",
        "RULE_DEAD_END",
    }
)

EXPECTED_FOUR_DISK_MILESTONES: list[dict[str, Any]] = [
    {"id": 1, "kind": "goal_prefix", "disks": [4]},
    {"id": 2, "kind": "goal_prefix", "disks": [4, 3]},
    {"id": 3, "kind": "goal_prefix", "disks": [4, 3, 2]},
]

# Forbidden proper names in English cues/transcripts (Role-Callsign Linter)
FORBIDDEN_PROPER_NAMES: tuple[str, ...] = (
    "milo",
    "bobo",
    "akamaru",
    "jubao",
    "taotao",
    "yaya",
    "ryder",
    "chase",
    "marshall",
    "skye",
    "rubble",
    "rocky",
    "zuma",
    "米樂",
    "波波",
    "赤丸",
    "橘寶",
    "桃桃",
    "芽芽",
)

ENGLISH_NUMBER_WORDS: dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}

TENS_NUMBER_WORDS: dict[str, int] = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}

ONES_NUMBER_WORDS: dict[str, int] = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
}


class ContentValidationError(ValueError):
    """Raised when deterministic template expansion or content validation fails."""


def compute_math_answer(op: str, a: int, b: int, c: int | None = None) -> int:
    """Explicit arithmetic evaluation without eval()."""
    if op == "add":
        return a + b
    if op == "sub":
        return a - b
    if op == "cmp_diff":
        return abs(a - b)
    if op == "mul":
        return a * b
    if op == "div":
        if b < 2 or a % b != 0:
            raise ContentValidationError(f"Invalid exact division: {a} / {b}")
        return a // b
    if op == "m_to_cm":
        if not (1 <= a <= 9) or not (1 <= b <= 99):
            raise ContentValidationError(f"Invalid m_to_cm bounds: {a}m {b}cm")
        return a * 100 + b
    if op == "missing_mul":
        if not (2 <= b <= 9) or a % b != 0 or not (1 <= a // b <= 9):
            raise ContentValidationError(f"Invalid missing_mul: ? * {b} = {a}")
        return a // b
    if op == "mul_add":
        if c is None or c < 1:
            raise ContentValidationError(f"Invalid mul_add third operand c={c!r}")
        return a * b + c
    if op == "mul_sub":
        if c is None or not (1 <= c < a * b):
            raise ContentValidationError(
                f"Invalid mul_sub third operand c={c!r} for {a}*{b}"
            )
        return a * b - c
    if op == "div_rem":
        if b < 2 or a <= b or a % b == 0:
            raise ContentValidationError(f"Invalid div_rem: {a} % {b}")
        return a % b
    raise ContentValidationError(f"Unsupported math operation: {op!r}")


def canonical_signature(op: str, operands: list[int]) -> tuple[str, list[int]]:
    """Compute canonical signature; addition normalizes operand order."""
    if op == "clock_read":
        if len(operands) != 3:
            raise ContentValidationError(f"Expected 3 operands for clock_read, got {operands}")
        return ("clock_read", [int(x) for x in operands])
    if op == "fraction_identify":
        if len(operands) != 2:
            raise ContentValidationError(
                f"Expected 2 operands for fraction_identify, got {operands}"
            )
        return ("fraction_identify", [int(x) for x in operands])
    if op == "fraction_compare":
        if len(operands) != 3:
            raise ContentValidationError(
                f"Expected 3 operands for fraction_compare, got {operands}"
            )
        return ("fraction_compare", [int(x) for x in operands])
    if op in {"mul_add", "mul_sub"}:
        if len(operands) != 3:
            raise ContentValidationError(f"Expected 3 operands for {op}, got {operands}")
        return (op, [int(x) for x in operands])
    if len(operands) != 2:
        raise ContentValidationError(f"Expected 2 operands, got {operands}")
    if op == "add":
        return ("add", sorted(operands))
    if op in {"sub", "cmp_diff", "mul", "div", "m_to_cm", "missing_mul", "div_rem"}:
        return (op, list(operands))
    raise ContentValidationError(f"Unsupported op for canonical_signature: {op!r}")


def make_audio_asset_id(text: str) -> str:
    """Deterministic audio asset ID derived from normalized English text."""
    normalized = " ".join(text.strip().split())
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]
    return f"aud_{digest}"


def extract_numbers_from_english(text: str) -> list[int]:
    """Extract digits, H:MM clock literals, and English number words (including compound tens)."""
    tokens = re.findall(r"\d+:\d+|[A-Za-z]+|\d+", text.lower())
    found: list[int] = []
    idx = 0
    while idx < len(tokens):
        token = tokens[idx]
        if ":" in token:
            parts = token.split(":", 1)
            found.append(int(parts[0]))
            found.append(int(parts[1]))
            idx += 1
        elif token.isdigit():
            found.append(int(token))
            idx += 1
        elif (
            token in TENS_NUMBER_WORDS
            and idx + 1 < len(tokens)
            and tokens[idx + 1] in ONES_NUMBER_WORDS
        ):
            found.append(TENS_NUMBER_WORDS[token] + ONES_NUMBER_WORDS[tokens[idx + 1]])
            idx += 2
        elif token in ENGLISH_NUMBER_WORDS:
            found.append(ENGLISH_NUMBER_WORDS[token])
            idx += 1
        else:
            idx += 1
    return found


def extract_numbers_from_zh(text: str) -> list[int]:
    """Extract numeric literals (including H點MM分 clock notation) from Traditional Chinese."""
    return [int(m) for m in re.findall(r"\d+", text)]


def lint_role_callsign(text: str, *, context: str) -> None:
    """Assert that English cues contain no proper names and use only role callsigns."""
    lowered = text.lower()
    for name in FORBIDDEN_PROPER_NAMES:
        if name.isascii():
            pattern = rf"\b{re.escape(name)}\b"
            if re.search(pattern, lowered):
                raise ContentValidationError(
                    f"Role-Callsign Linter violation in {context}: "
                    f"forbidden proper name {name!r} in {text!r}"
                )
        elif name in text:
            raise ContentValidationError(
                f"Role-Callsign Linter violation in {context}: "
                f"forbidden proper name {name!r} in {text!r}"
            )


def lint_singular_plural(
    text: str,
    count: int,
    singular: str,
    plural: str,
    *,
    context: str,
) -> None:
    """Validate singular/plural item phrase paired with count in English text."""
    expected_word = singular if count == 1 else plural
    if f"{count} {expected_word}" not in text:
        raise ContentValidationError(
            f"Singular/plural mismatch in {context}: expected '{count} {expected_word}' in {text!r}"
        )


def _deterministic_shuffle_options(options: list[Any], seed_key: str) -> list[Any]:
    """Deterministically permute 4 options based on SHA-256 seed bytes."""
    digest = hashlib.sha256(seed_key.encode("utf-8")).digest()
    indexed = sorted(
        enumerate(options),
        key=lambda item: (digest[item[0] % len(digest)], str(item[1])),
    )
    return [val for _, val in indexed]


def _generate_distractors(
    answer: int,
    max_val: int,
    seed_key: str,
    *,
    op: str = "add",
    operands: tuple[int, ...] | None = None,
) -> list[int]:
    """Deterministically generate 4 unique non-negative lock2_options including answer."""
    ops = operands if operands is not None else (answer, 1)
    a = ops[0]
    b = ops[1] if len(ops) > 1 else 1
    c = ops[2] if len(ops) > 2 else 0

    if op == "mul":
        candidates = [
            a * max(1, b - 1),
            a * (b + 1),
            a + b,
            answer + 2,
            answer - 2,
            answer + 10,
            answer + 1,
            answer - 1,
        ]
        min_bound = 0
        upper_bound = max(100, max_val + 10)
    elif op == "div":
        candidates = [
            answer + 1,
            answer - 1,
            b,
            answer + 2,
            max(1, answer - 2),
            answer + 3,
        ]
        min_bound = 1
        upper_bound = max(20, max_val + 4)
    elif op == "missing_mul":
        candidates = [
            answer + 1,
            answer - 1,
            b,
            answer + 2,
            max(1, answer - 2),
            answer + 3,
            1,
            2,
            3,
        ]
        min_bound = 1
        upper_bound = max(12, max_val + 2)
    elif op == "div_rem":
        candidates = [
            answer + 1,
            answer - 1,
            b - answer,
            answer + 2,
            max(0, answer - 2),
            1,
            2,
            3,
            0,
        ]
        min_bound = 1 if b >= 5 else 0
        upper_bound = max(3, b - 1)
    elif op == "m_to_cm":
        candidates = [
            a + b,
            a * 10 + b,
            answer + 10,
            answer - 10,
            answer + 100,
            answer - 100,
            answer + 1,
            answer - 1,
        ]
        min_bound = 0
        upper_bound = max(999, max_val + 100)
    elif op in {"mul_add", "mul_sub"}:
        prod = a * b
        candidates = [
            prod,
            prod - c if op == "mul_add" else prod + c,
            a + b + c,
            answer + 1,
            answer - 1,
            answer + 2,
            answer - 2,
            answer + 10,
        ]
        min_bound = 0
        upper_bound = max(100, max_val + 10)
    elif answer >= 100 or max_val >= 100:
        candidates = [
            answer + 100,
            answer - 100,
            answer + 10,
            answer - 10,
            answer + 1,
            answer - 1,
            answer + 2,
            answer - 2,
        ]
        min_bound = 0
        upper_bound = max(999, max_val)
    else:
        candidates = [
            answer - 1,
            answer + 1,
            answer - 2,
            answer + 2,
            answer + 3,
            answer - 3,
            answer + 10,
            answer - 10,
        ]
        min_bound = 0
        upper_bound = max(20, max_val + 4)

    distractors: list[int] = []
    for cand in candidates:
        if cand != answer and min_bound <= cand <= upper_bound and cand not in distractors:
            distractors.append(cand)
        if len(distractors) == 3:
            break
    probe = min_bound
    while len(distractors) < 3:
        if probe != answer and probe not in distractors:
            distractors.append(probe)
        probe += 1

    options = [answer, *distractors[:3]]
    return [int(v) for v in _deterministic_shuffle_options(options, seed_key)]


def _compute_clock_target(hour: int, minute: int, elapsed_minutes: int) -> tuple[int, int]:
    """Deterministically wrap 12-hour clock target (hour, minute) after elapsed_minutes."""
    total_min = ((hour % 12) * 60) + minute + elapsed_minutes
    wrapped = total_min % (12 * 60)
    target_hour = wrapped // 60
    if target_hour == 0:
        target_hour = 12
    target_minute = wrapped % 60
    return target_hour, target_minute


def _generate_clock_lock1_options(hour: int, seed_key: str) -> list[int]:
    """Generate 4 unique hour choices in 1..12 including the target hour."""
    candidates = [
        hour,
        (hour % 12) + 1,
        ((hour - 2) % 12) + 1,
        ((hour + 5) % 12) + 1,
        ((hour + 2) % 12) + 1,
    ]
    unique: list[int] = []
    for c in candidates:
        if c not in unique:
            unique.append(c)
        if len(unique) == 4:
            break
    return [int(v) for v in _deterministic_shuffle_options(unique, f"{seed_key}:l1")]


def _generate_clock_lock2_options(
    *,
    minute: int,
    elapsed_minutes: int,
    target_hour: int,
    target_minute: int,
    half_only: bool,
    quarter_only: bool = False,
    seed_key: str,
) -> list[int | str]:
    """Generate 4 unique Lock 2 options (minutes int or 'H:MM' string for elapsed time)."""
    if elapsed_minutes == 0:
        if (half_only and minute in (0, 30)) or (
            quarter_only and minute in (0, 15, 30, 45)
        ):
            unique_mins = [0, 15, 30, 45]
        else:
            candidates = [
                minute,
                (minute + 5) % 60,
                (minute + 15) % 60,
                (minute + 30) % 60,
                (minute + 10) % 60,
                (minute + 45) % 60,
            ]
            unique_mins = []
            for m in candidates:
                if m not in unique_mins:
                    unique_mins.append(m)
                if len(unique_mins) == 4:
                    break
        return [int(v) for v in _deterministic_shuffle_options(unique_mins, f"{seed_key}:l2")]

    answer_str = f"{target_hour}:{target_minute:02d}"
    unique_times: list[str] = [answer_str]
    for offset in (15, -15, 30, 5, -5, 10, 20):
        cand_h, cand_m = _compute_clock_target(target_hour, target_minute, offset)
        cand_str = f"{cand_h}:{cand_m:02d}"
        if cand_str not in unique_times:
            unique_times.append(cand_str)
        if len(unique_times) == 4:
            break
    return [str(v) for v in _deterministic_shuffle_options(unique_times, f"{seed_key}:l2")]


def _render_math_case(
    template: dict[str, Any],
    case: dict[str, Any],
    index: int,
    concept_contract: dict[str, Any] | None,
) -> dict[str, Any]:
    pool_id = str(template["pool_id"])
    op = str(case.get("op", template["op"]))
    layout_frame = str(case.get("layout_frame", template["layout_frame"]))
    a = int(case["a"])
    b = int(case["b"])
    c = int(case["c"]) if "c" in case and case["c"] is not None else None

    allow_carry = bool(
        concept_contract["allow_carry"] if concept_contract else template.get("allow_carry", True)
    )
    allow_borrow = bool(
        concept_contract["allow_borrow"] if concept_contract else template.get("allow_borrow", True)
    )
    max_sum = int(concept_contract["max_sum"] if concept_contract else template.get("max_sum", 20))
    min_sum = int(template.get("min_sum", 0))

    answer = compute_math_answer(op, a, b, c)

    if op == "add":
        has_carry = ((a % 10) + (b % 10) >= 10) or (((a // 10) % 10) + ((b // 10) % 10) >= 10)
        if not allow_carry and has_carry:
            raise ContentValidationError(f"{pool_id} case {a}+{b}: unexpected carry")
        if template.get("require_carry") and not has_carry:
            raise ContentValidationError(f"{pool_id} case {a}+{b}: expected carry")
        if answer > max_sum or answer < min_sum:
            raise ContentValidationError(
                f"{pool_id} case {a}+{b}={answer} out of bounds [{min_sum}, {max_sum}]"
            )
    elif op == "sub":
        if a < b or b < 0 or a > max_sum or answer < min_sum:
            raise ContentValidationError(f"{pool_id} case {a}-{b}={answer} out of bounds")
        has_borrow = ((a % 10) < (b % 10)) or (((a // 10) % 10) < ((b // 10) % 10))
        if not allow_borrow and has_borrow:
            raise ContentValidationError(f"{pool_id} case {a}-{b}: unexpected borrow")
        if template.get("require_borrow") and not has_borrow:
            raise ContentValidationError(f"{pool_id} case {a}-{b}: expected borrow")
    elif op == "cmp_diff" and (a <= 0 or b <= 0 or max(a, b) > max_sum or answer < 1):
        raise ContentValidationError(f"{pool_id} case cmp({a},{b}) invalid")
    elif op == "mul":
        max_factor = int(template.get("max_factor", 9))
        if not (1 <= a <= max_factor and 1 <= b <= max_factor):
            raise ContentValidationError(f"{pool_id} case {a}*{b}: factor out of 1..{max_factor}")
        if answer > max_sum or answer < min_sum:
            raise ContentValidationError(
                f"{pool_id} case {a}*{b}={answer} out of bounds [{min_sum}, {max_sum}]"
            )
    elif op == "div" and (
        b < 2 or a < b or a % b != 0 or answer < max(1, min_sum) or answer > max_sum
    ):
        raise ContentValidationError(f"{pool_id} case {a}/{b}={answer} invalid division")
    elif op == "m_to_cm":
        if not (1 <= a <= 9) or not (1 <= b <= 99) or answer < min_sum or answer > max_sum:
            raise ContentValidationError(f"{pool_id} case {a}m {b}cm={answer} invalid")
    elif op == "missing_mul":
        if not (2 <= b <= 9) or a % b != 0 or not (1 <= answer <= 9):
            raise ContentValidationError(f"{pool_id} case ?*{b}={a} invalid missing_mul")
        if answer < min_sum or answer > max_sum:
            raise ContentValidationError(f"{pool_id} case ?*{b}={a} out of bounds")
    elif op in {"mul_add", "mul_sub"}:
        if c is None or not (1 <= a <= 9) or not (1 <= b <= 9):
            raise ContentValidationError(f"{pool_id} case {op}({a},{b},{c}) invalid")
        if answer < min_sum or answer > max_sum:
            raise ContentValidationError(
                f"{pool_id} case {op}({a},{b},{c})={answer} out of bounds [{min_sum}, {max_sum}]"
            )
    elif op == "div_rem" and (
        b < 2 or a <= b or a % b == 0 or answer < min_sum or answer > max_sum
    ):
        raise ContentValidationError(f"{pool_id} case {a}%{b}={answer} invalid div_rem")

    singular = str(case.get("item_singular", template["item_singular"]))
    plural = str(case.get("item_plural", template["item_plural"]))
    singular_a = str(
        template.get("item_a_singular_by_op", {}).get(
            op, template.get("item_a_singular", singular)
        )
    )
    plural_a = str(
        template.get("item_a_plural_by_op", {}).get(
            op, template.get("item_a_plural", plural)
        )
    )
    singular_b = str(
        template.get("item_b_singular_by_op", {}).get(
            op, template.get("item_b_singular", singular)
        )
    )
    plural_b = str(
        template.get("item_b_plural_by_op", {}).get(
            op, template.get("item_b_plural", plural)
        )
    )
    singular_c = str(
        template.get("item_c_singular_by_op", {}).get(
            op, template.get("item_c_singular", singular)
        )
    )
    plural_c = str(
        template.get("item_c_plural_by_op", {}).get(
            op, template.get("item_c_plural", plural)
        )
    )
    item_a = singular_a if a == 1 else plural_a
    item_b = singular_b if b == 1 else plural_b
    fmt_ctx: dict[str, Any] = {"a": a, "b": b, "item_a": item_a, "item_b": item_b}
    if c is not None:
        item_c = singular_c if c == 1 else plural_c
        fmt_ctx["c"] = c
        fmt_ctx["item_c"] = item_c

    if "panel_templates" in case:
        panel_specs = case["panel_templates"]
    elif "panel_templates_by_op" in template:
        panel_specs = template["panel_templates_by_op"][op]
    else:
        panel_specs = template["panel_templates"]

    if "payload_en_template" in case and "payload_zh_template" in case:
        en_tpl = str(case["payload_en_template"])
        zh_tpl = str(case["payload_zh_template"])
    elif "payload_en_templates_by_op" in template:
        en_tpl = str(template["payload_en_templates_by_op"][op])
        zh_tpl = str(template["payload_zh_templates_by_op"][op])
    else:
        en_tpl = str(template["payload_en_template"])
        zh_tpl = str(template["payload_zh_template"])

    payload_en = en_tpl.format(**fmt_ctx)
    payload_zh = zh_tpl.format(**fmt_ctx)

    partner_id = str(template["partner_id"])
    item_id = str(case.get("item_id", template["item_id"]))
    operands = [a, b, c] if c is not None else [a, b]
    story_panels: list[dict[str, Any]] = []
    for p_idx, p_spec in enumerate(panel_specs):
        p_en = str(p_spec["en"]).format(**fmt_ctx)
        p_zh_plain = str(p_spec["zh_plain"]).format(**fmt_ctx)
        p_zh_ivs = str(p_spec["zh_ivs"]).format(**fmt_ctx)
        lint_role_callsign(p_en, context=f"{pool_id}[{index}].panel[{p_idx}]")
        story_panels.append(
            {
                "partner_id": partner_id,
                "item_id": str(p_spec.get("item_id", item_id)),
                "count": operands[p_idx],
                "cue": {
                    "cue_role": "narration",
                    "audio": {
                        "asset_id": make_audio_asset_id(p_en),
                        "locale": "en-US",
                        "duration_ms": 0,
                    },
                    "transcript": {
                        "en": p_en,
                        "zh_tw": {
                            "plain": p_zh_plain,
                            "ivs": p_zh_ivs,
                        },
                    },
                    "zh_display_mode": "ivs_required",
                },
            }
        )

    variant_id = f"v_{template['template_id']}_{index + 1:03d}"
    lock2_options = _generate_distractors(
        answer,
        max_sum,
        f"{pool_id}:{variant_id}:{answer}",
        op=op,
        operands=tuple(operands),
    )
    sig = canonical_signature(op, operands)

    variant = {
        "variant_id": variant_id,
        "pool_id": pool_id,
        "active": True,
        "canonical_signature": [sig[0], sig[1]],
        "layout_frame": layout_frame,
        "story_panels": story_panels,
        "payload": {
            "op": op,
            "operands": operands,
            "answer": answer,
            "lock1_options": list(template["lock1_options"]),
            "lock1_answer": op,
            "lock2_options": lock2_options,
            "lock2_answer": answer,
            "visual_groups": list(operands),
            "en_text": payload_en,
            "zh_tw": payload_zh,
        },
    }
    validate_math_variant(
        variant,
        singular_a=singular_a,
        plural_a=plural_a,
        singular_b=singular_b,
        plural_b=plural_b,
        singular_c=singular_c if c is not None else None,
        plural_c=plural_c if c is not None else None,
    )
    return variant


def _render_clock_case(
    template: dict[str, Any],
    case: dict[str, Any],
    index: int,
) -> dict[str, Any]:
    pool_id = str(template["pool_id"])
    hour = int(case["hour"])
    minute = int(case["minute"])
    elapsed_minutes = int(case.get("elapsed_minutes", 0))
    half_only = bool(template.get("half_only", False))
    quarter_only = bool(template.get("quarter_only", False))

    if not (1 <= hour <= 12) or not (0 <= minute < 60) or minute % 5 != 0:
        raise ContentValidationError(f"{pool_id}[{index}]: invalid clock time {hour}:{minute:02d}")
    if half_only and (minute not in (0, 30) or elapsed_minutes != 0):
        raise ContentValidationError(
            f"{pool_id}[{index}]: half_only template requires minute in {{0,30}} and elapsed=0"
        )
    if quarter_only and (minute not in (0, 15, 30, 45) or elapsed_minutes not in (0, 15, 30, 45)):
        raise ContentValidationError(
            f"{pool_id}[{index}]: quarter_only template requires 15-min steps"
        )
    if not (0 <= elapsed_minutes <= 120) or elapsed_minutes % 5 != 0:
        raise ContentValidationError(
            f"{pool_id}[{index}]: invalid elapsed_minutes {elapsed_minutes}"
        )

    target_hour, target_minute = _compute_clock_target(hour, minute, elapsed_minutes)
    variant_id = f"v_{template['template_id']}_{index + 1:03d}"
    seed_key = f"{pool_id}:{variant_id}:{hour}:{minute}:{elapsed_minutes}"
    lock1_options = _generate_clock_lock1_options(hour, seed_key)
    lock2_answer: int | str = (
        minute if elapsed_minutes == 0 else f"{target_hour}:{target_minute:02d}"
    )
    lock2_options = _generate_clock_lock2_options(
        minute=minute,
        elapsed_minutes=elapsed_minutes,
        target_hour=target_hour,
        target_minute=target_minute,
        half_only=half_only,
        quarter_only=quarter_only,
        seed_key=seed_key,
    )

    time_en = f"{hour}:{minute:02d}"
    time_zh = f"{hour}點{minute:02d}分"
    fmt_ctx = {
        "hour": hour,
        "minute": minute,
        "minute_pad": f"{minute:02d}",
        "elapsed": elapsed_minutes,
        "time_en": time_en,
        "time_zh": time_zh,
    }
    if elapsed_minutes > 0 and "payload_en_template_elapsed" in template:
        en_tpl = str(template["payload_en_template_elapsed"])
        zh_tpl = str(template["payload_zh_template_elapsed"])
    else:
        en_tpl = str(template["payload_en_template"])
        zh_tpl = str(template["payload_zh_template"])
    payload_en = en_tpl.format(**fmt_ctx)
    payload_zh = zh_tpl.format(**fmt_ctx)
    partner_id = str(template["partner_id"])
    item_id = str(template.get("item_id", "clock"))

    if elapsed_minutes > 0 and "panel_templates_elapsed" in template:
        panel_specs = template["panel_templates_elapsed"]
    else:
        panel_specs = template["panel_templates"]

    story_panels: list[dict[str, Any]] = []
    for p_idx, p_spec in enumerate(panel_specs):
        p_en = str(p_spec["en"]).format(**fmt_ctx)
        p_zh_plain = str(p_spec["zh_plain"]).format(**fmt_ctx)
        p_zh_ivs = str(p_spec["zh_ivs"]).format(**fmt_ctx)
        lint_role_callsign(p_en, context=f"{pool_id}[{index}].panel[{p_idx}]")
        story_panels.append(
            {
                "partner_id": partner_id,
                "item_id": item_id,
                "count": 1,
                "cue": {
                    "cue_role": "narration",
                    "audio": {
                        "asset_id": make_audio_asset_id(p_en),
                        "locale": "en-US",
                        "duration_ms": 0,
                    },
                    "transcript": {
                        "en": p_en,
                        "zh_tw": {
                            "plain": p_zh_plain,
                            "ivs": p_zh_ivs,
                        },
                    },
                    "zh_display_mode": "ivs_required",
                },
            }
        )

    visual_groups = (
        [hour, minute] if elapsed_minutes == 0 else [hour, minute, elapsed_minutes]
    )
    sig = canonical_signature("clock_read", [hour, minute, elapsed_minutes])
    variant = {
        "variant_id": variant_id,
        "pool_id": pool_id,
        "active": True,
        "canonical_signature": [sig[0], sig[1]],
        "layout_frame": "clock_face_v1",
        "story_panels": story_panels,
        "payload": {
            "op": "clock_read",
            "hour": hour,
            "minute": minute,
            "elapsed_minutes": elapsed_minutes,
            "target_hour": target_hour,
            "target_minute": target_minute,
            "lock1_options": lock1_options,
            "lock1_answer": hour,
            "lock2_options": lock2_options,
            "lock2_answer": lock2_answer,
            "visual_groups": visual_groups,
            "en_text": payload_en,
            "zh_tw": payload_zh,
        },
    }
    validate_clock_variant(variant)
    return variant


def validate_clock_variant(variant: dict[str, Any]) -> None:
    """Validate clock_read target math, Lock 1/Lock 2 options, 4-way match, and role callsigns."""
    variant_id = str(variant["variant_id"])
    payload = variant["payload"]
    if str(payload.get("op")) != "clock_read":
        raise ContentValidationError(f"{variant_id}: expected op == 'clock_read'")

    hour = int(payload["hour"])
    minute = int(payload["minute"])
    elapsed_minutes = int(payload.get("elapsed_minutes", 0))
    target_hour = int(payload["target_hour"])
    target_minute = int(payload["target_minute"])

    if not (1 <= hour <= 12) or not (0 <= minute < 60) or minute % 5 != 0:
        raise ContentValidationError(f"{variant_id}: invalid clock time {hour}:{minute:02d}")
    if not (0 <= elapsed_minutes <= 120) or elapsed_minutes % 5 != 0:
        raise ContentValidationError(f"{variant_id}: invalid elapsed_minutes {elapsed_minutes}")

    exp_h, exp_m = _compute_clock_target(hour, minute, elapsed_minutes)
    if (target_hour, target_minute) != (exp_h, exp_m):
        raise ContentValidationError(
            f"{variant_id}: target time ({target_hour}:{target_minute:02d}) != "
            f"expected ({exp_h}:{exp_m:02d})"
        )

    lock1_options = [int(x) for x in payload["lock1_options"]]
    if len(lock1_options) != 4 or len(set(lock1_options)) != 4:
        raise ContentValidationError(f"{variant_id}: invalid lock1_options {lock1_options}")
    if any(not (1 <= h <= 12) for h in lock1_options):
        raise ContentValidationError(f"{variant_id}: out-of-range hour in {lock1_options}")
    if int(payload["lock1_answer"]) != hour or hour not in lock1_options:
        raise ContentValidationError(f"{variant_id}: lock1_answer mismatch for hour {hour}")

    lock2_options = list(payload["lock2_options"])
    lock2_answer = payload["lock2_answer"]
    if len(lock2_options) != 4 or len(set(lock2_options)) != 4:
        raise ContentValidationError(f"{variant_id}: invalid lock2_options {lock2_options}")
    if lock2_answer not in lock2_options:
        raise ContentValidationError(f"{variant_id}: lock2_answer {lock2_answer!r} missing")
    if elapsed_minutes == 0:
        if int(lock2_answer) != minute:
            raise ContentValidationError(f"{variant_id}: lock2_answer != minute {minute}")
        if any(not isinstance(opt, int) or not (0 <= opt <= 59) for opt in lock2_options):
            raise ContentValidationError(f"{variant_id}: invalid minute options {lock2_options}")
    else:
        exp_str = f"{target_hour}:{target_minute:02d}"
        if str(lock2_answer) != exp_str:
            raise ContentValidationError(f"{variant_id}: lock2_answer != {exp_str!r}")
        if any(not re.fullmatch(r"\d{1,2}:\d{2}", str(opt)) for opt in lock2_options):
            raise ContentValidationError(f"{variant_id}: invalid time options {lock2_options}")

    en_text = str(payload["en_text"])
    zh_tw = str(payload["zh_tw"])
    visual_groups = [int(x) for x in payload["visual_groups"]]
    expected_nums = [hour, minute] if elapsed_minutes == 0 else [hour, minute, elapsed_minutes]

    lint_role_callsign(en_text, context=f"{variant_id}.payload.en_text")
    panels = variant.get("story_panels", [])
    if not (1 <= len(panels) <= 2):
        raise ContentValidationError(f"{variant_id}: clock story_panels count must be 1 or 2")
    for p_idx, panel in enumerate(panels):
        if panel.get("item_id") != "clock" or int(panel.get("count", -1)) < 0:
            raise ContentValidationError(f"{variant_id}.story_panels[{p_idx}]: invalid clock panel")
        lint_role_callsign(
            str(panel["cue"]["transcript"]["en"]),
            context=f"{variant_id}.story_panels[{p_idx}]",
        )

    en_nums = extract_numbers_from_english(en_text)
    zh_nums = extract_numbers_from_zh(zh_tw)
    if elapsed_minutes == 0:
        if en_nums or zh_nums:
            raise ContentValidationError(
                f"{variant_id}: clock read prompt must not reveal time answer "
                f"(en_nums={en_nums}, zh_nums={zh_nums})"
            )
        if f"{hour}:{minute:02d}" in en_text or f"{hour}點" in zh_tw:
            raise ContentValidationError(
                f"{variant_id}: clock read prompt must not reveal time answer "
                f"({hour}:{minute:02d})"
            )
        for p_idx, panel in enumerate(panels):
            p_en = str(panel["cue"]["transcript"]["en"])
            p_zh = str(panel["cue"]["transcript"]["zh_tw"]["plain"])
            p_en_nums = extract_numbers_from_english(p_en)
            p_zh_nums = extract_numbers_from_zh(p_zh)
            if (
                p_en_nums
                or p_zh_nums
                or f"{hour}:{minute:02d}" in p_en
                or f"{hour}點" in p_zh
            ):
                raise ContentValidationError(
                    f"{variant_id}.story_panels[{p_idx}]: clock read prompt must not reveal "
                    f"time answer (en_nums={p_en_nums}, zh_nums={p_zh_nums})"
                )
    else:
        target_en = f"{target_hour}:{target_minute:02d}"
        target_zh = f"{target_hour}點{target_minute:02d}分"
        if target_en in en_text or target_zh in zh_tw:
            raise ContentValidationError(
                f"{variant_id}: elapsed clock prompt must not reveal target time "
                f"({target_en} / {target_zh})"
            )
        for p_idx, panel in enumerate(panels):
            p_en = str(panel["cue"]["transcript"]["en"])
            p_zh = str(panel["cue"]["transcript"]["zh_tw"]["plain"])
            if target_en in p_en or target_zh in p_zh:
                raise ContentValidationError(
                    f"{variant_id}.story_panels[{p_idx}]: elapsed clock prompt must not reveal "
                    f"target time ({target_en} / {target_zh})"
                )
        if en_nums != expected_nums:
            raise ContentValidationError(
                f"{variant_id}: 4-way mismatch en_text nums {en_nums} != {expected_nums}"
            )
        if zh_nums != expected_nums:
            raise ContentValidationError(
                f"{variant_id}: 4-way mismatch zh_tw nums {zh_nums} != {expected_nums}"
            )
    if visual_groups != expected_nums:
        raise ContentValidationError(
            f"{variant_id}: 4-way mismatch visual_groups {visual_groups} != {expected_nums}"
        )


def validate_math_variant(
    variant: dict[str, Any],
    *,
    singular: str | None = None,
    plural: str | None = None,
    singular_a: str | None = None,
    plural_a: str | None = None,
    singular_b: str | None = None,
    plural_b: str | None = None,
    singular_c: str | None = None,
    plural_c: str | None = None,
) -> None:
    """Validate arithmetic, 4-way numeric match, options, and role-callsign linting."""
    variant_id = str(variant["variant_id"])
    payload = variant["payload"]
    op = str(payload["op"])
    operands = [int(x) for x in payload["operands"]]
    if len(operands) == 3:
        if op not in {"mul_add", "mul_sub"}:
            raise ContentValidationError(
                f"{variant_id}: 3 operands only supported for mul_add/mul_sub, got {op!r}"
            )
        a, b, c = operands
        expected_answer = compute_math_answer(op, a, b, c)
    elif len(operands) == 2:
        a, b = operands
        c = None
        expected_answer = compute_math_answer(op, a, b)
    else:
        raise ContentValidationError(f"{variant_id}: expected 2 or 3 operands")

    if int(payload["answer"]) != expected_answer:
        raise ContentValidationError(
            f"{variant_id}: arithmetic mismatch, expected {expected_answer}, "
            f"got {payload['answer']}"
        )
    if int(payload["lock2_answer"]) != expected_answer:
        raise ContentValidationError(f"{variant_id}: lock2_answer mismatch")
    if str(payload["lock1_answer"]) != op:
        raise ContentValidationError(f"{variant_id}: lock1_answer mismatch")
    if op not in payload["lock1_options"]:
        raise ContentValidationError(f"{variant_id}: lock1_answer not in lock1_options")

    lock2_options = [int(x) for x in payload["lock2_options"]]
    if len(set(lock2_options)) != len(lock2_options):
        raise ContentValidationError(f"{variant_id}: duplicate lock2_options: {lock2_options}")
    if any(opt < 0 for opt in lock2_options):
        raise ContentValidationError(f"{variant_id}: negative distractor in {lock2_options}")
    if expected_answer not in lock2_options:
        raise ContentValidationError(f"{variant_id}: answer missing from lock2_options")

    en_text = str(payload["en_text"])
    zh_tw = str(payload["zh_tw"])
    visual_groups = [int(x) for x in payload["visual_groups"]]

    lint_role_callsign(en_text, context=f"{variant_id}.payload.en_text")
    for p_idx, panel in enumerate(variant.get("story_panels", [])):
        lint_role_callsign(
            str(panel["cue"]["transcript"]["en"]),
            context=f"{variant_id}.story_panels[{p_idx}]",
        )

    # 4-way numeric match:
    # (a) payload operands & answer
    # (b) en_text numbers
    # (c) zh_tw numbers
    # (d) visual_groups
    en_nums = extract_numbers_from_english(en_text)
    zh_nums = extract_numbers_from_zh(zh_tw)
    if op in {"add", "cmp_diff"}:
        if sorted(en_nums) != sorted(operands):
            raise ContentValidationError(
                f"{variant_id}: 4-way mismatch en_text nums {en_nums} != operands {operands}"
            )
        if sorted(zh_nums) != sorted(operands):
            raise ContentValidationError(
                f"{variant_id}: 4-way mismatch zh_tw nums {zh_nums} != operands {operands}"
            )
    else:
        if en_nums != operands:
            raise ContentValidationError(
                f"{variant_id}: 4-way mismatch en_text nums {en_nums} != operands {operands}"
            )
        if zh_nums != operands:
            raise ContentValidationError(
                f"{variant_id}: 4-way mismatch zh_tw nums {zh_nums} != operands {operands}"
            )
    if visual_groups != operands:
        raise ContentValidationError(
            f"{variant_id}: 4-way mismatch visual_groups {visual_groups} != operands {operands}"
        )
    if op == "add" and sum(visual_groups) != expected_answer:
        raise ContentValidationError(
            f"{variant_id}: sum(visual_groups)={sum(visual_groups)} != answer={expected_answer}"
        )
    if op == "mul" and (visual_groups[0] * visual_groups[1]) != expected_answer:
        raise ContentValidationError(
            f"{variant_id}: visual_groups product != answer={expected_answer}"
        )
    if op == "div" and (
        visual_groups[1] < 2
        or visual_groups[0] % visual_groups[1] != 0
        or (visual_groups[0] // visual_groups[1]) != expected_answer
    ):
        raise ContentValidationError(
            f"{variant_id}: visual_groups quotient != answer={expected_answer}"
        )
    if op == "m_to_cm" and (
        not (1 <= visual_groups[0] <= 9)
        or not (1 <= visual_groups[1] <= 99)
        or (visual_groups[0] * 100 + visual_groups[1]) != expected_answer
    ):
        raise ContentValidationError(
            f"{variant_id}: visual_groups m_to_cm != answer={expected_answer}"
        )
    if op == "missing_mul" and (
        not (2 <= visual_groups[1] <= 9)
        or visual_groups[0] % visual_groups[1] != 0
        or (visual_groups[0] // visual_groups[1]) != expected_answer
    ):
        raise ContentValidationError(
            f"{variant_id}: visual_groups missing_mul != answer={expected_answer}"
        )
    if op == "div_rem" and (
        visual_groups[1] < 2
        or visual_groups[0] <= visual_groups[1]
        or (visual_groups[0] % visual_groups[1]) != expected_answer
        or expected_answer == 0
    ):
        raise ContentValidationError(
            f"{variant_id}: visual_groups div_rem != answer={expected_answer}"
        )

    eff_sing_a = singular_a or singular
    eff_plur_a = plural_a or plural
    eff_sing_b = singular_b or singular
    eff_plur_b = plural_b or plural
    eff_sing_c = singular_c or singular
    eff_plur_c = plural_c or plural
    if eff_sing_a and eff_plur_a:
        lint_singular_plural(
            en_text, a, eff_sing_a, eff_plur_a, context=f"{variant_id}.payload.en_text[0]"
        )
    if eff_sing_b and eff_plur_b:
        lint_singular_plural(
            en_text, b, eff_sing_b, eff_plur_b, context=f"{variant_id}.payload.en_text[1]"
        )
    if c is not None and eff_sing_c and eff_plur_c:
        lint_singular_plural(
            en_text, c, eff_sing_c, eff_plur_c, context=f"{variant_id}.payload.en_text[2]"
        )

    panels = variant.get("story_panels", [])
    if len(panels) != len(operands) or [int(p["count"]) for p in panels] != operands:
        raise ContentValidationError(
            f"{variant_id}: story_panels counts {[p.get('count') for p in panels]} != {operands}"
        )


def _generate_fraction_lock2_options(
    *,
    required: list[str],
    denominator: int,
    seed_key: str,
) -> list[str]:
    """Generate 4 unique fraction strings in 'N/D' form including required answers."""
    unique: list[str] = []
    for item in required:
        if item not in unique:
            unique.append(item)
    same_denom = [f"{n}/{denominator}" for n in range(1, denominator + 1)]
    other_fracs = [
        "1/2",
        "2/2",
        "1/3",
        "2/3",
        "3/3",
        "1/4",
        "2/4",
        "3/4",
        "4/4",
    ]
    for cand in [*same_denom, *other_fracs]:
        if cand not in unique:
            unique.append(cand)
        if len(unique) == 4:
            break
    return [str(v) for v in _deterministic_shuffle_options(unique, f"{seed_key}:l2")]


def _render_fraction_case(
    template: dict[str, Any],
    case: dict[str, Any],
    index: int,
) -> dict[str, Any]:
    pool_id = str(template["pool_id"])
    mode = str(case.get("mode", template["mode"]))
    if mode not in {"identify", "compare"}:
        raise ContentValidationError(f"{pool_id}[{index}]: unsupported fraction mode {mode!r}")

    op = "fraction_identify" if mode == "identify" else "fraction_compare"
    layout_frame = str(case.get("layout_frame", template.get("layout_frame", "fraction_pie_v1")))
    numerator = int(case["numerator"])
    denominator = int(case["denominator"])
    if denominator not in {2, 3, 4} or not (1 <= numerator <= denominator):
        raise ContentValidationError(
            f"{pool_id}[{index}]: invalid fraction {numerator}/{denominator}"
        )

    variant_id = f"v_{template['template_id']}_{index + 1:03d}"
    seed_key = f"{pool_id}:{variant_id}:{mode}:{numerator}:{denominator}"
    lock1_options = [
        str(v)
        for v in _deterministic_shuffle_options(
            ["equal_2", "equal_3", "equal_4", "unequal"], f"{seed_key}:l1"
        )
    ]
    lock1_answer = f"equal_{denominator}"

    compare_numerator: int | None = None
    compare_goal: str | None = None
    if mode == "identify":
        lock2_answer = f"{numerator}/{denominator}"
        lock2_options = _generate_fraction_lock2_options(
            required=[lock2_answer],
            denominator=denominator,
            seed_key=seed_key,
        )
        visual_groups = [numerator, denominator]
        sig = canonical_signature(op, [numerator, denominator])
    else:
        compare_numerator = int(case["compare_numerator"])
        compare_goal = str(case.get("compare_goal", template.get("compare_goal", "bigger")))
        if not (1 <= compare_numerator <= denominator) or compare_numerator == numerator:
            raise ContentValidationError(
                f"{pool_id}[{index}]: invalid compare_numerator {compare_numerator} "
                f"for denom {denominator}"
            )
        if compare_goal not in {"bigger", "smaller"}:
            raise ContentValidationError(
                f"{pool_id}[{index}]: invalid compare_goal {compare_goal!r}"
            )
        f1 = f"{numerator}/{denominator}"
        f2 = f"{compare_numerator}/{denominator}"
        target_num = (
            max(numerator, compare_numerator)
            if compare_goal == "bigger"
            else min(numerator, compare_numerator)
        )
        lock2_answer = f"{target_num}/{denominator}"
        lock2_options = _generate_fraction_lock2_options(
            required=[f1, f2],
            denominator=denominator,
            seed_key=seed_key,
        )
        visual_groups = [numerator, compare_numerator, denominator]
        sig = canonical_signature(op, [numerator, compare_numerator, denominator])

    goal_zh = "比較大" if compare_goal == "bigger" else "比較小"
    goal_en = "bigger" if compare_goal == "bigger" else "smaller"
    fmt_ctx: dict[str, Any] = {
        "n": numerator,
        "d": denominator,
        "frac_en": f"{numerator}/{denominator}",
        "frac_zh": f"{denominator}分之{numerator}",
        "cn": compare_numerator if compare_numerator is not None else numerator,
        "cfrac_en": (
            f"{compare_numerator}/{denominator}"
            if compare_numerator is not None
            else f"{numerator}/{denominator}"
        ),
        "cfrac_zh": (
            f"{denominator}分之{compare_numerator}"
            if compare_numerator is not None
            else f"{denominator}分之{numerator}"
        ),
        "goal_en": goal_en,
        "goal_zh": goal_zh,
    }

    if "panel_templates_by_mode" in template:
        panel_specs = template["panel_templates_by_mode"][mode]
    else:
        panel_specs = template["panel_templates"]

    if "payload_en_templates_by_mode" in template:
        en_tpl = str(template["payload_en_templates_by_mode"][mode])
        zh_tpl = str(template["payload_zh_templates_by_mode"][mode])
    else:
        en_tpl = str(template["payload_en_template"])
        zh_tpl = str(template["payload_zh_template"])

    payload_en = en_tpl.format(**fmt_ctx)
    payload_zh = zh_tpl.format(**fmt_ctx)

    partner_id = str(template["partner_id"])
    item_id = str(case.get("item_id", template.get("item_id", "pizza")))
    story_panels: list[dict[str, Any]] = []
    for p_idx, p_spec in enumerate(panel_specs):
        p_en = str(p_spec["en"]).format(**fmt_ctx)
        p_zh_plain = str(p_spec["zh_plain"]).format(**fmt_ctx)
        p_zh_ivs = str(p_spec["zh_ivs"]).format(**fmt_ctx)
        lint_role_callsign(p_en, context=f"{pool_id}[{index}].panel[{p_idx}]")
        story_panels.append(
            {
                "partner_id": partner_id,
                "item_id": str(p_spec.get("item_id", item_id)),
                "count": int(p_spec.get("count", numerator)),
                "cue": {
                    "cue_role": "narration",
                    "audio": {
                        "asset_id": make_audio_asset_id(p_en),
                        "locale": "en-US",
                        "duration_ms": 0,
                    },
                    "transcript": {
                        "en": p_en,
                        "zh_tw": {
                            "plain": p_zh_plain,
                            "ivs": p_zh_ivs,
                        },
                    },
                    "zh_display_mode": "ivs_required",
                },
            }
        )

    variant = {
        "variant_id": variant_id,
        "pool_id": pool_id,
        "active": True,
        "canonical_signature": [sig[0], sig[1]],
        "layout_frame": layout_frame,
        "story_panels": story_panels,
        "payload": {
            "op": op,
            "mode": mode,
            "numerator": numerator,
            "denominator": denominator,
            "compare_numerator": compare_numerator,
            "compare_goal": compare_goal,
            "lock1_options": lock1_options,
            "lock1_answer": lock1_answer,
            "lock2_options": lock2_options,
            "lock2_answer": lock2_answer,
            "visual_groups": visual_groups,
            "en_text": payload_en,
            "zh_tw": payload_zh,
        },
    }
    validate_fraction_variant(variant)
    return variant


def validate_fraction_variant(variant: dict[str, Any]) -> None:
    """Validate fraction_v1 payload, Mandarin 'X分之Y' 4-way consistency, and options."""
    variant_id = str(variant["variant_id"])
    payload = variant["payload"]
    mode = str(payload["mode"])
    op = str(payload["op"])
    numerator = int(payload["numerator"])
    denominator = int(payload["denominator"])
    if denominator not in {2, 3, 4} or not (1 <= numerator <= denominator):
        raise ContentValidationError(f"{variant_id}: invalid fraction {numerator}/{denominator}")

    expected_op = "fraction_identify" if mode == "identify" else "fraction_compare"
    if op != expected_op:
        raise ContentValidationError(f"{variant_id}: expected op {expected_op!r}, got {op!r}")

    lock1_options = list(payload["lock1_options"])
    if len(lock1_options) != 4 or len(set(lock1_options)) != 4:
        raise ContentValidationError(
            f"{variant_id}: invalid fraction lock1_options {lock1_options}"
        )
    expected_l1 = f"equal_{denominator}"
    if str(payload["lock1_answer"]) != expected_l1 or expected_l1 not in lock1_options:
        raise ContentValidationError(f"{variant_id}: fraction lock1_answer mismatch")

    lock2_options = list(payload["lock2_options"])
    lock2_answer = str(payload["lock2_answer"])
    if len(lock2_options) != 4 or len(set(lock2_options)) != 4:
        raise ContentValidationError(
            f"{variant_id}: invalid fraction lock2_options {lock2_options}"
        )
    if lock2_answer not in lock2_options:
        raise ContentValidationError(f"{variant_id}: lock2_answer {lock2_answer!r} missing")

    visual_groups = [int(x) for x in payload["visual_groups"]]
    en_text = str(payload["en_text"])
    zh_tw = str(payload["zh_tw"])
    lint_role_callsign(en_text, context=f"{variant_id}.payload.en_text")
    panels = variant.get("story_panels", [])
    if not (1 <= len(panels) <= 2):
        raise ContentValidationError(f"{variant_id}: fraction story_panels must have 1 or 2 panels")
    for p_idx, panel in enumerate(panels):
        lint_role_callsign(
            str(panel["cue"]["transcript"]["en"]),
            context=f"{variant_id}.story_panels[{p_idx}]",
        )

    en_fracs = [(int(n), int(d)) for n, d in re.findall(r"(\d+)/(\d+)", en_text)]
    zh_fracs = [(int(n), int(d)) for d, n in re.findall(r"(\d+)分之(\d+)", zh_tw)]

    if mode == "identify":
        if lock2_answer != f"{numerator}/{denominator}":
            raise ContentValidationError(f"{variant_id}: lock2_answer mismatch for identify")
        if visual_groups != [numerator, denominator]:
            raise ContentValidationError(
                f"{variant_id}: visual_groups {visual_groups} != {[numerator, denominator]}"
            )
        if en_fracs or zh_fracs:
            raise ContentValidationError(
                f"{variant_id}: identify prompt must not reveal fraction answer "
                f"(en={en_fracs}, zh={zh_fracs})"
            )
    else:
        compare_numerator = int(payload["compare_numerator"])
        compare_goal = str(payload["compare_goal"])
        if not (1 <= compare_numerator <= denominator) or compare_numerator == numerator:
            raise ContentValidationError(f"{variant_id}: invalid compare_numerator")
        if compare_goal not in {"bigger", "smaller"}:
            raise ContentValidationError(f"{variant_id}: invalid compare_goal")
        expected_fracs = [(numerator, denominator), (compare_numerator, denominator)]
        f1_str = f"{numerator}/{denominator}"
        f2_str = f"{compare_numerator}/{denominator}"
        if f1_str not in lock2_options or f2_str not in lock2_options:
            raise ContentValidationError(
                f"{variant_id}: compare fractions missing from lock2_options"
            )
        target_num = (
            max(numerator, compare_numerator)
            if compare_goal == "bigger"
            else min(numerator, compare_numerator)
        )
        if lock2_answer != f"{target_num}/{denominator}":
            raise ContentValidationError(f"{variant_id}: compare lock2_answer mismatch")
        if visual_groups != [numerator, compare_numerator, denominator]:
            raise ContentValidationError(
                f"{variant_id}: visual_groups {visual_groups} != "
                f"{[numerator, compare_numerator, denominator]}"
            )
        if en_fracs != zh_fracs or en_fracs != expected_fracs:
            raise ContentValidationError(
                f"{variant_id}: fraction 4-way mismatch en={en_fracs}, "
                f"zh={zh_fracs}, expected={expected_fracs}"
            )


def validate_boss_convergence(curriculum: dict[str, Any], pools: dict[str, dict[str, Any]]) -> None:
    """Verify S5 boss_armor slots converge to boss_hp=0 under pure L0 and pure L2/recharge paths."""
    boss_stages = [
        stage
        for stage in curriculum["stages"]
        if any(slot["slot_kind"] == "boss_armor" for slot in stage["slots"])
    ]
    if not boss_stages:
        raise ContentValidationError("No boss stage with boss_armor slots found in curriculum.")

    for stage in boss_stages:
        armor_slots = [s for s in stage["slots"] if s["slot_kind"] == "boss_armor"]
        boss_hp_max = sum(int(s.get("boss_damage_weight", 1)) for s in armor_slots)
        if boss_hp_max != 4:
            raise ContentValidationError(
                f"Boss stage {stage['stage_id']} must have boss_hp_max == 4, got {boss_hp_max}"
            )
        for slot in armor_slots:
            if not slot.get("recharge_pool_ref"):
                raise ContentValidationError(
                    f"Boss slot {slot['slot_id']} missing recharge_pool_ref"
                )
            if slot["recharge_pool_ref"] not in pools:
                raise ContentValidationError(
                    f"Boss slot {slot['slot_id']} references unknown recharge_pool_ref "
                    f"{slot['recharge_pool_ref']!r}"
                )
            if pools[slot["recharge_pool_ref"]]["interaction_type"] != "two_lock_math_v1":
                raise ContentValidationError(
                    f"Boss slot {slot['slot_id']} recharge_pool_ref {slot['recharge_pool_ref']!r} "
                    "must have interaction_type 'two_lock_math_v1'"
                )

        # Path 1: pure independent L0 passes (1 HP damage per slot)
        hp_l0 = boss_hp_max
        for slot in armor_slots:
            hp_l0 = max(0, hp_l0 - int(slot.get("boss_damage_weight", 1)))
        if hp_l0 != 0:
            raise ContentValidationError(f"Boss stage {stage['stage_id']} L0 path did not converge")

        # Path 2: pure L2 + RECHARGE_SUBROUND (2 charges -> -1 HP, reset charges=0)
        hp_l2 = boss_hp_max
        charges = 0
        steps = 0
        while hp_l2 > 0 and steps < 32:
            charges += 1
            if charges >= 2:
                hp_l2 -= 1
                charges = 0
            steps += 1
        if hp_l2 != 0:
            raise ContentValidationError(f"Boss stage {stage['stage_id']} L2 path did not converge")


def validate_mission_dispatch_cues(dispatch_data: dict[str, Any]) -> None:
    """Lint all dispatch_cue and victory_cue English strings for role callsigns."""
    for beat_id, beat in dispatch_data.items():
        for cue_key in ("dispatch_cue", "victory_cue"):
            cue = beat.get(cue_key)
            if not isinstance(cue, dict):
                raise ContentValidationError(f"Mission dispatch {beat_id} missing {cue_key}")
            en_str = str(cue["transcript"]["en"])
            lint_role_callsign(en_str, context=f"mission_dispatch.{beat_id}.{cue_key}")


def validate_world_asset_references(
    curriculum: dict[str, Any],
    pools: dict[str, dict[str, Any]],
    world_dir: Path,
) -> None:
    """Verify every biome_id, boss_id, dispatch_beat_id, reward_part_id, and item_id exists."""
    biomes = json.loads((world_dir / "biomes.json").read_text(encoding="utf-8"))
    bosses = json.loads((world_dir / "bosses.json").read_text(encoding="utf-8"))
    dispatch = json.loads((world_dir / "mission_dispatch.json").read_text(encoding="utf-8"))
    parts = json.loads((world_dir / "avatar_parts.json").read_text(encoding="utf-8"))

    stage_ids = {str(s["stage_id"]) for s in curriculum["stages"]}
    for stage in curriculum["stages"]:
        sid = str(stage["stage_id"])
        biome_id = str(stage["biome_id"])
        if biome_id not in biomes:
            raise ContentValidationError(f"Stage {sid} references unknown biome_id {biome_id!r}")
        boss_id = stage.get("boss_id")
        if boss_id is not None and str(boss_id) not in bosses:
            raise ContentValidationError(f"Stage {sid} references unknown boss_id {boss_id!r}")
        beat_id = str(stage["dispatch_beat_id"])
        if beat_id not in dispatch:
            raise ContentValidationError(
                f"Stage {sid} references unknown dispatch_beat_id {beat_id!r}"
            )
        for part_id in stage.get("reward_part_ids", []):
            if str(part_id) not in parts:
                raise ContentValidationError(
                    f"Stage {sid} references unknown reward_part_id {part_id!r}"
                )

    assets_dir = world_dir / "assets"
    for part_id, part in parts.items():
        unlock_source = str(part.get("unlock_source") or "stage")
        if unlock_source == "stage":
            unlock_stage_id = part.get("unlock_stage_id")
            if not unlock_stage_id or str(unlock_stage_id) not in stage_ids:
                raise ContentValidationError(
                    f"Avatar part {part_id} references unknown unlock_stage_id "
                    f"{unlock_stage_id!r}"
                )
        elif unlock_source == "star_milestone":
            star_cost = part.get("star_cost")
            if isinstance(star_cost, bool) or not isinstance(star_cost, int) or star_cost < 1:
                raise ContentValidationError(
                    f"Avatar part {part_id} with unlock_source='star_milestone' "
                    f"requires integer star_cost >= 1, got {star_cost!r}"
                )
        elif unlock_source == "daily_gift":
            pass
        else:
            raise ContentValidationError(
                f"Avatar part {part_id} has invalid unlock_source {unlock_source!r}"
            )

        asset_rel = str(part.get("asset_path") or "")
        if not asset_rel or not (assets_dir / asset_rel).is_file():
            raise ContentValidationError(
                f"Avatar part {part_id} missing SVG asset {asset_rel!r}"
            )

    for ch in curriculum.get("chapters", []):
        c_biome = str(ch.get("biome_id", ""))
        if c_biome not in biomes:
            raise ContentValidationError(
                f"Chapter {ch.get('chapter_index')} references unknown biome_id {c_biome!r}"
            )

    items_dir = world_dir / "assets" / "items"
    for pool_id, pool in pools.items():
        for variant in pool["variants"]:
            vid = str(variant["variant_id"])
            for panel in variant.get("story_panels", []):
                item_id = str(panel.get("item_id", ""))
                if not item_id or not (items_dir / f"{item_id}.svg").is_file():
                    raise ContentValidationError(
                        f"{pool_id}.{vid} story_panel references missing item SVG {item_id!r}"
                    )
            if pool["interaction_type"] == "micro_comic_v1":
                payload = variant["payload"]
                for panel in payload.get("panels", []):
                    item_id = str(panel.get("item_id", ""))
                    if not item_id or not (items_dir / f"{item_id}.svg").is_file():
                        raise ContentValidationError(
                            f"{pool_id}.{vid} comic panel references missing item SVG {item_id!r}"
                        )
                for opt in payload.get("options", []):
                    icon_id = str(opt.get("icon_item_id", ""))
                    if icon_id and not (items_dir / f"{icon_id}.svg").is_file():
                        raise ContentValidationError(
                            f"{pool_id}.{vid} comic option references missing item SVG {icon_id!r}"
                        )
            elif pool["interaction_type"] == "rule_grid_v1":
                for sym in variant.get("payload", {}).get("symbol_set", []):
                    sym_str = str(sym)
                    if not sym_str or not (items_dir / f"{sym_str}.svg").is_file():
                        raise ContentValidationError(
                            f"{pool_id}.{vid} rule_grid symbol_set missing SVG {sym_str!r}"
                        )
            elif pool["interaction_type"] == "english_quest_v1":
                payload = variant.get("payload", {})
                target_item_id = payload.get("target_item_id")
                if target_item_id:
                    tid_str = str(target_item_id)
                    if not (items_dir / f"{tid_str}.svg").is_file():
                        raise ContentValidationError(
                            f"{pool_id}.{vid} english_quest target_item_id missing SVG "
                            f"{tid_str!r}"
                        )
                for opt in payload.get("options", []):
                    icon_id = opt.get("icon_item_id")
                    if icon_id and not (items_dir / f"{icon_id}.svg").is_file():
                        raise ContentValidationError(
                            f"{pool_id}.{vid} english_quest option missing item SVG {icon_id!r}"
                        )
            elif pool["interaction_type"] == "chinese_quest_v1":
                payload = variant.get("payload", {})
                scene_item_id = payload.get("scene_item_id")
                if scene_item_id and not (items_dir / f"{scene_item_id}.svg").is_file():
                    raise ContentValidationError(
                        f"{pool_id}.{vid} chinese_quest scene_item_id missing SVG "
                        f"{scene_item_id!r}"
                    )
                for blk in payload.get("blocks", []):
                    icon_id = blk.get("icon_item_id")
                    if icon_id and not (items_dir / f"{icon_id}.svg").is_file():
                        raise ContentValidationError(
                            f"{pool_id}.{vid} chinese_quest block missing item SVG {icon_id!r}"
                        )
                for ablk in payload.get("anchor_blocks", []):
                    icon_id = ablk.get("icon_item_id")
                    if icon_id and not (items_dir / f"{icon_id}.svg").is_file():
                        raise ContentValidationError(
                            f"{pool_id}.{vid} chinese_quest anchor missing item SVG {icon_id!r}"
                        )


def load_dynamic_forbidden_local_names(world_dir: Path) -> set[str]:
    """Load personal/local names dynamically from world_registry/local/names.json if present."""
    names: set[str] = set()
    local_names_path = world_dir / "local" / "names.json"
    if not local_names_path.is_file():
        return names
    try:
        data = json.loads(local_names_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return names
    if not isinstance(data, dict):
        return names

    def _collect_str(val: Any) -> None:
        if isinstance(val, str) and val.strip():
            names.add(val.strip().lower())
        elif isinstance(val, dict):
            for sub in val.values():
                _collect_str(sub)

    for key in ("hq_name", "hq_name_en", "hq_name_i18n"):
        _collect_str(data.get(key))
    chars = data.get("characters")
    if isinstance(chars, dict):
        for entry in chars.values():
            if isinstance(entry, dict):
                for key in ("display_name", "display_name_en", "zh_ivs", "i18n"):
                    _collect_str(entry.get(key))
    return names


def validate_clean_en_text(
    value: Any,
    *,
    context: str,
    forbidden_local_names: set[str] | None = None,
    check_proper_names: bool = False,
) -> None:
    """Validate a non-empty English field free of CJK characters and personal names."""
    if not isinstance(value, str) or not value.strip():
        raise ContentValidationError(f"Missing or empty English field: {context}")
    if CJK_RE.search(value):
        raise ContentValidationError(
            f"CJK character leaked into English field {context}: {value!r}"
        )
    if check_proper_names:
        lint_role_callsign(value, context=context)
    if forbidden_local_names:
        lowered = value.lower()
        for bad in forbidden_local_names:
            if len(bad) < 2:
                continue
            if bad.isascii():
                if re.search(rf"\b{re.escape(bad)}\b", lowered):
                    raise ContentValidationError(
                        f"Personal/local name leaked into {context}: {value!r}"
                    )
            elif bad in value:
                raise ContentValidationError(
                    f"Personal/local name leaked into {context}: {value!r}"
                )


def _iter_registry_entries(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, dict):
        return [v for v in raw.values() if isinstance(v, dict)]
    if isinstance(raw, list):
        return [v for v in raw if isinstance(v, dict)]
    return []


def validate_world_bilingual(
    world_dir: Path,
    forbidden_local_names: set[str],
) -> None:
    """Validate required *_en fields across public world_registry/*.json files."""
    parts_raw = json.loads((world_dir / "avatar_parts.json").read_text(encoding="utf-8"))
    for idx, item in enumerate(_iter_registry_entries(parts_raw)):
        pid = item.get("part_id", idx)
        validate_clean_en_text(
            item.get("name_en"),
            context=f"avatar_parts[{pid}].name_en",
            forbidden_local_names=forbidden_local_names,
        )

    biomes_raw = json.loads((world_dir / "biomes.json").read_text(encoding="utf-8"))
    for idx, item in enumerate(_iter_registry_entries(biomes_raw)):
        bid = item.get("biome_id", idx)
        validate_clean_en_text(
            item.get("name_en"),
            context=f"biomes[{bid}].name_en",
            forbidden_local_names=forbidden_local_names,
        )

    bosses_raw = json.loads((world_dir / "bosses.json").read_text(encoding="utf-8"))
    for idx, item in enumerate(_iter_registry_entries(bosses_raw)):
        bid = item.get("boss_id", idx)
        validate_clean_en_text(
            item.get("name_en"),
            context=f"bosses[{bid}].name_en",
            forbidden_local_names=forbidden_local_names,
        )

    chars_raw = json.loads((world_dir / "characters.json").read_text(encoding="utf-8"))
    for idx, item in enumerate(_iter_registry_entries(chars_raw)):
        cid = item.get("character_id", idx)
        validate_clean_en_text(
            item.get("display_name_en"),
            context=f"characters[{cid}].display_name_en",
            forbidden_local_names=forbidden_local_names,
            check_proper_names=True,
        )

    vehicles_raw = json.loads((world_dir / "vehicles.json").read_text(encoding="utf-8"))
    for idx, item in enumerate(_iter_registry_entries(vehicles_raw)):
        vid = item.get("vehicle_id", idx)
        validate_clean_en_text(
            item.get("name_en"),
            context=f"vehicles[{vid}].name_en",
            forbidden_local_names=forbidden_local_names,
        )

    rewards_path = world_dir / "rewards_copy.json"
    if not rewards_path.is_file():
        raise ContentValidationError(f"Missing required {rewards_path}")
    rewards_copy = json.loads(rewards_path.read_text(encoding="utf-8"))
    missions = rewards_copy.get("missions")
    if not isinstance(missions, dict) or not missions:
        raise ContentValidationError("rewards_copy.json missing missions group")
    for kind, entry in missions.items():
        if not isinstance(entry, dict):
            raise ContentValidationError(f"rewards_copy.missions[{kind}] must be an object")
        validate_clean_en_text(
            entry.get("title_en"),
            context=f"rewards_copy.missions[{kind}].title_en",
            forbidden_local_names=forbidden_local_names,
        )
    hints = rewards_copy.get("unlock_hints")
    if not isinstance(hints, dict) or not hints:
        raise ContentValidationError("rewards_copy.json missing unlock_hints group")
    for kind, entry in hints.items():
        if not isinstance(entry, dict):
            raise ContentValidationError(f"rewards_copy.unlock_hints[{kind}] must be an object")
        validate_clean_en_text(
            entry.get("text_en"),
            context=f"rewards_copy.unlock_hints[{kind}].text_en",
            forbidden_local_names=forbidden_local_names,
        )
    gift_unbox = rewards_copy.get("gift_unbox")
    if not isinstance(gift_unbox, dict):
        raise ContentValidationError("rewards_copy.json missing gift_unbox group")
    for key in (
        "heading_en",
        "title_en",
        "subtitle_en",
        "collected_all_en",
        "equip_btn_en",
        "stash_btn_en",
        "done_btn_en",
    ):
        validate_clean_en_text(
            gift_unbox.get(key),
            context=f"rewards_copy.gift_unbox.{key}",
            forbidden_local_names=forbidden_local_names,
        )


def validate_curriculum_bilingual(
    curriculum: dict[str, Any],
    forbidden_local_names: set[str],
) -> None:
    """Validate title_en on all chapters and stages in curriculum_v1.json."""
    for ch in curriculum.get("chapters", []):
        validate_clean_en_text(
            ch.get("title_en"),
            context=f"curriculum.chapters[{ch.get('chapter_index')}].title_en",
            forbidden_local_names=forbidden_local_names,
        )
    for stg in curriculum.get("stages", []):
        validate_clean_en_text(
            stg.get("title_en"),
            context=f"curriculum.stages[{stg.get('stage_id')}].title_en",
            forbidden_local_names=forbidden_local_names,
        )


def _flatten_locale_dict(obj: Any, prefix: str = "") -> dict[str, str]:
    if not isinstance(obj, dict):
        raise ContentValidationError(f"Locale resource must be a JSON object at {prefix or 'root'}")
    out: dict[str, str] = {}
    for k, v in obj.items():
        full = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            out.update(_flatten_locale_dict(v, full))
        elif isinstance(v, str):
            out[full] = v
        else:
            raise ContentValidationError(
                f"Locale resource value must be string or object at {full}: {v!r}"
            )
    return out


def _group_plural_keys(flat: dict[str, str]) -> dict[str, dict[str, str]]:
    grouped: dict[str, dict[str, str]] = {}
    for key, val in flat.items():
        if "." in key:
            base, suffix = key.rsplit(".", 1)
            if suffix in PLURAL_CATEGORIES:
                grouped.setdefault(base, {})[suffix] = val
                continue
        grouped.setdefault(key, {})["_exact"] = val
    return grouped


def validate_locales_manifest(
    locales_dir: Path,
    forbidden_local_names: set[str],
) -> None:
    """Validate web/locales/index.json capabilities, fallback cycles, and dictionary symmetry."""
    index_path = locales_dir / "index.json"
    if not index_path.is_file():
        raise ContentValidationError(f"Missing locale manifest: {index_path}")
    try:
        manifest = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as exc:
        raise ContentValidationError(f"Invalid locale manifest {index_path}: {exc}") from exc

    if not isinstance(manifest, dict):
        raise ContentValidationError("web/locales/index.json must be a JSON object")

    languages = manifest.get("languages")
    voices = manifest.get("voices")
    if not isinstance(languages, list) or not languages:
        raise ContentValidationError("web/locales/index.json languages[] must be non-empty")
    if not isinstance(voices, list) or not voices:
        raise ContentValidationError("web/locales/index.json voices[] must be non-empty")

    by_lang: dict[str, dict[str, Any]] = {}
    for entry in languages:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("code"), str)
            or not entry["code"].strip()
        ):
            raise ContentValidationError(f"Invalid language entry in index.json: {entry!r}")
        code = entry["code"]
        if code in by_lang:
            raise ContentValidationError(f"Duplicate language code {code!r} in index.json")
        by_lang[code] = entry

    by_voice: dict[str, dict[str, Any]] = {}
    for entry in voices:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("code"), str)
            or not entry["code"].strip()
        ):
            raise ContentValidationError(f"Invalid voice entry in index.json: {entry!r}")
        code = entry["code"]
        if code in by_voice:
            raise ContentValidationError(f"Duplicate voice code {code!r} in index.json")
        by_voice[code] = entry

    default_lang = manifest.get("default_language")
    default_voice = manifest.get("default_voice")
    if default_lang not in by_lang:
        raise ContentValidationError(f"Invalid default_language {default_lang!r} in index.json")
    if default_voice not in by_voice:
        raise ContentValidationError(f"Invalid default_voice {default_voice!r} in index.json")

    locales_root = locales_dir.resolve()
    resource_files: dict[str, list[dict[str, Any]]] = {}
    for code, entry in by_lang.items():
        if not isinstance(entry.get("show_en_subtitle"), bool):
            raise ContentValidationError(
                f"Language {code!r} must define boolean show_en_subtitle"
            )
        if code in {"zh-TW-bpmf", "zh-TW"} and entry["show_en_subtitle"] is not False:
            raise ContentValidationError(
                f"Language {code!r} must set show_en_subtitle to false"
            )

        res_file = entry.get("resource_file")
        if not isinstance(res_file, str) or not res_file.strip():
            raise ContentValidationError(f"Language {code!r} missing resource_file")
        res_path = (locales_root / res_file).resolve()
        if locales_root not in res_path.parents or not res_path.is_file():
            raise ContentValidationError(
                f"Language {code!r} resource_file missing or escapes locales dir: {res_file!r}"
            )
        resource_files.setdefault(res_file, []).append(entry)

        overlay_file = entry.get("content_overlay_file")
        if overlay_file is not None:
            if not isinstance(overlay_file, str) or not overlay_file.strip():
                raise ContentValidationError(
                    f"Language {code!r} has invalid content_overlay_file {overlay_file!r}"
                )
            ov_path = (locales_root / overlay_file).resolve()
            if locales_root not in ov_path.parents or not ov_path.is_file():
                raise ContentValidationError(
                    f"Language {code!r} content_overlay_file missing/invalid: {overlay_file!r}"
                )

        seen: set[str] = {code}
        cur = entry.get("fallback_language")
        while cur is not None:
            if cur not in by_lang:
                raise ContentValidationError(
                    f"Language {code!r} references unknown fallback_language {cur!r}"
                )
            if cur in seen:
                raise ContentValidationError(
                    f"Cycle detected in fallback_language chain at {cur!r}"
                )
            seen.add(cur)
            cur = by_lang[cur].get("fallback_language")

    grouped_dicts: dict[str, dict[str, dict[str, str]]] = {}
    for res_file, lang_entries in resource_files.items():
        res_path = locales_root / res_file
        try:
            raw = json.loads(res_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError) as exc:
            raise ContentValidationError(f"Invalid locale dictionary {res_file}: {exc}") from exc
        flat = _flatten_locale_dict(raw)
        is_english_only = any(
            e.get("base_locale") == "en-US" or e.get("hide_zh_hints") is True
            for e in lang_entries
        )
        for k, val in flat.items():
            if not val.strip():
                raise ContentValidationError(f"Empty locale value at {res_file}:{k}")
            if is_english_only and CJK_RE.search(val):
                raise ContentValidationError(
                    f"CJK character leaked into English locale {res_file}:{k}: {val!r}"
                )
            if forbidden_local_names:
                lowered = val.lower()
                for bad in forbidden_local_names:
                    if len(bad) < 2:
                        continue
                    if bad.isascii():
                        if re.search(rf"\b{re.escape(bad)}\b", lowered):
                            raise ContentValidationError(
                                f"Personal/local name leaked into {res_file}:{k}"
                            )
                    elif bad in val:
                        raise ContentValidationError(
                            f"Personal/local name leaked into {res_file}:{k}"
                        )
        grouped_dicts[res_file] = _group_plural_keys(flat)

    ref_file = languages[0]["resource_file"]
    ref_grouped = grouped_dicts[ref_file]
    ref_keys = set(ref_grouped.keys())
    for res_file, grp in grouped_dicts.items():
        cur_keys = set(grp.keys())
        if cur_keys != ref_keys:
            missing = sorted(ref_keys - cur_keys)[:5]
            extra = sorted(cur_keys - ref_keys)[:5]
            raise ContentValidationError(
                f"Locale key mismatch ({ref_file} vs {res_file}): "
                f"missing={missing}, extra={extra}"
            )
        for base_key in sorted(ref_keys):
            ref_ph = {
                tuple(sorted(PLACEHOLDER_RE.findall(txt))) for txt in ref_grouped[base_key].values()
            }
            cur_ph = {
                tuple(sorted(PLACEHOLDER_RE.findall(txt))) for txt in grp[base_key].values()
            }
            if ref_ph != cur_ph:
                raise ContentValidationError(
                    f"Placeholder mismatch at {base_key} ({ref_file} vs {res_file}): "
                    f"{ref_ph} != {cur_ph}"
                )


def _lint_logic_cues(payload: dict[str, Any], ctx: str) -> None:
    """Validate onboarding_cues and rule_check_templates inside logic puzzle payloads."""
    for ob_idx, cue in enumerate(payload.get("onboarding_cues", [])):
        en_str = str(cue["transcript"]["en"])
        lint_role_callsign(en_str, context=f"{ctx}.onboarding_cues[{ob_idx}]")
    for rc_idx, rc in enumerate(payload.get("rule_check_templates", [])):
        prompt_cue = rc.get("prompt_cue", {})
        lint_role_callsign(
            str(prompt_cue["transcript"]["en"]),
            context=f"{ctx}.rule_check_templates[{rc_idx}].prompt_cue",
        )
        options = rc.get("options", [])
        if len(options) != 2:
            raise ContentValidationError(
                f"{ctx}.rule_check_templates[{rc_idx}] must have exactly 2 options"
            )
        correct_count = sum(1 for opt in options if bool(opt.get("is_correct", False)))
        if correct_count != 1:
            raise ContentValidationError(
                f"{ctx}.rule_check_templates[{rc_idx}] must have exactly 1 correct option"
            )
        for o_idx, opt in enumerate(options):
            if opt.get("label_en"):
                lint_role_callsign(
                    str(opt["label_en"]),
                    context=f"{ctx}.rule_check_templates[{rc_idx}].options[{o_idx}]",
                )


def validate_tower_hanoi_pool(
    pool_id: str,
    variants: list[dict[str, Any]],
    *,
    min_k: int,
) -> None:
    """Validate tower_hanoi_v1 pool: 6 (start, goal) permutations, shortest path, milestones."""
    from app.services.puzzle_engine import _hanoi_shortest_path

    if len(variants) < min_k:
        raise ContentValidationError(
            f"Pool {pool_id} has {len(variants)} variants, requires >= {min_k}"
        )

    seen_perms: set[tuple[int, int]] = set()
    for v_idx, var in enumerate(variants):
        vid = str(var["variant_id"])
        payload = var["payload"]
        disk_count = int(payload["disk_count"])
        sp = int(payload["start_peg"])
        gp = int(payload["goal_peg"])
        if disk_count not in {2, 3, 4}:
            raise ContentValidationError(f"{pool_id}.{vid}: invalid disk_count={disk_count}")
        if sp == gp or not (0 <= sp < 3 and 0 <= gp < 3):
            raise ContentValidationError(
                f"{pool_id}.{vid}: invalid (start_peg, goal_peg)=({sp}, {gp})"
            )
        seen_perms.add((sp, gp))

        pegs = payload["initial_pegs"]
        if len(pegs) != 3:
            raise ContentValidationError(f"{pool_id}.{vid}: initial_pegs must have 3 pegs")
        all_disks: list[int] = []
        for p_idx, peg in enumerate(pegs):
            for idx_in_peg in range(len(peg) - 1):
                if int(peg[idx_in_peg]) <= int(peg[idx_in_peg + 1]):
                    raise ContentValidationError(
                        f"{pool_id}.{vid}: peg[{p_idx}] invalid disk stack {peg}"
                    )
            all_disks.extend(int(d) for d in peg)
        if sorted(all_disks) != list(range(1, disk_count + 1)):
            raise ContentValidationError(
                f"{pool_id}.{vid}: initial_pegs disks {sorted(all_disks)} != 1..{disk_count}"
            )

        dist, _ = _hanoi_shortest_path(pegs, disk_count, gp)
        if dist < 1 or int(payload["optimal_steps"]) != dist:
            raise ContentValidationError(
                f"{pool_id}.{vid}: optimal_steps {payload['optimal_steps']} != BFS {dist}"
            )

        is_full_four = disk_count == 4 and len(pegs[sp]) == 4
        milestones = payload.get("milestone_thresholds", [])
        if is_full_four:
            if milestones != EXPECTED_FOUR_DISK_MILESTONES:
                raise ContentValidationError(
                    f"{pool_id}.{vid}: 4-disk full requires exact 3 goal_prefix milestones"
                )
        elif milestones:
            raise ContentValidationError(
                f"{pool_id}.{vid}: non-full Hanoi must have empty milestone_thresholds"
            )

        _lint_logic_cues(payload, f"{pool_id}[{v_idx}]")

    expected_perms = {(s, g) for s in range(3) for g in range(3) if s != g}
    if seen_perms != expected_perms:
        raise ContentValidationError(
            f"Pool {pool_id} must cover all 6 (start_peg, goal_peg) permutations; "
            f"missing={sorted(expected_perms - seen_perms)}"
        )


def validate_rule_grid_pool(
    pool_id: str,
    variants: list[dict[str, Any]],
    *,
    min_k: int,
) -> None:
    """Validate rule_grid_v1 pool via unique naked-single solver and cue linting."""
    from app.services.puzzle_engine import solve_rule_grid_unique_naked_single

    if len(variants) < min_k:
        raise ContentValidationError(
            f"Pool {pool_id} has {len(variants)} variants, requires >= {min_k}"
        )

    for v_idx, var in enumerate(variants):
        vid = str(var["variant_id"])
        payload = var["payload"]
        res = solve_rule_grid_unique_naked_single(payload)
        if not res["valid_setup"]:
            raise ContentValidationError(f"{pool_id}.{vid}: invalid grid setup {res['errors']}")
        if res["solution_count"] != 1:
            raise ContentValidationError(
                f"{pool_id}.{vid}: expected unique solution, got {res['solution_count']}"
            )
        if not res["naked_single_solvable"]:
            raise ContentValidationError(
                f"{pool_id}.{vid}: grid is not naked-single solvable without guessing"
            )
        grid_size = int(payload["grid_size"])
        expected_empty = (
            grid_size * grid_size
            - len(payload.get("given_cells", []))
            - len(payload.get("blocked_cells", []))
        )
        if int(payload["optimal_steps"]) != expected_empty:
            raise ContentValidationError(
                f"{pool_id}.{vid}: optimal_steps {payload['optimal_steps']} != {expected_empty}"
            )
        _lint_logic_cues(payload, f"{pool_id}[{v_idx}]")


def validate_math_path_pool(
    pool_id: str,
    variants: list[dict[str, Any]],
    *,
    min_k: int,
    forbidden_local_names: set[str] | None = None,
) -> None:
    """Validate math_path_v1 pool: valid integer ops, >=1 winning and >=1 losing path."""
    from app.services.puzzle_engine import evaluate_math_path_payload

    if len(variants) < min_k:
        raise ContentValidationError(
            f"Pool {pool_id} has {len(variants)} variants, requires >= {min_k}"
        )

    for v_idx, var in enumerate(variants):
        vid = str(var["variant_id"])
        payload = var["payload"]
        res = evaluate_math_path_payload(payload)
        if not res["valid_setup"]:
            raise ContentValidationError(f"{pool_id}.{vid}: invalid math path {res['errors']}")
        if not res["winning_paths"]:
            raise ContentValidationError(
                f"{pool_id}.{vid}: math path must have at least one winning path (> boss_target)"
            )
        if not res["losing_paths"]:
            raise ContentValidationError(
                f"{pool_id}.{vid}: math path must have at least one losing path (<= boss_target)"
            )
        expected_steps = len(payload["layers"])
        if int(payload["optimal_steps"]) != expected_steps:
            raise ContentValidationError(
                f"{pool_id}.{vid}: optimal_steps {payload['optimal_steps']} != {expected_steps}"
            )
        for rc_idx, rc in enumerate(payload.get("rule_check_templates", [])):
            for o_idx, opt in enumerate(rc.get("options", [])):
                validate_clean_en_text(
                    opt.get("label_en"),
                    context=f"{pool_id}.{vid}.rule_check_templates[{rc_idx}].options[{o_idx}].label_en",
                    forbidden_local_names=forbidden_local_names,
                    check_proper_names=True,
                )
        _lint_logic_cues(payload, f"{pool_id}[{v_idx}]")


def validate_rule_feedback_catalog(catalog: dict[str, Any]) -> None:
    """Validate closed-set 8-rule feedback catalog and English callsign rules."""
    if set(catalog.keys()) != REQUIRED_RULE_FEEDBACK_IDS:
        raise ContentValidationError(
            f"rule_feedback_catalog.json keys {sorted(catalog.keys())} != "
            f"{sorted(REQUIRED_RULE_FEEDBACK_IDS)}"
        )
    for rule_id, entry in catalog.items():
        cue = entry.get("cue", {})
        lint_role_callsign(
            str(cue["transcript"]["en"]),
            context=f"rule_feedback_catalog.{rule_id}",
        )


def validate_chapters_and_frozen_s1_s50(curriculum: dict[str, Any]) -> None:
    """Validate chapters[] coverage and S1-S50 structural freeze + logic challenge rules."""
    chapters = curriculum.get("chapters", [])
    stages = curriculum["stages"]

    if chapters:
        chapter_indices = [int(c["chapter_index"]) for c in chapters]
        if len(set(chapter_indices)) != len(chapter_indices):
            raise ContentValidationError("Duplicate chapter_index in curriculum chapters[]")
        valid_chapters = set(chapter_indices)
        for stg in stages:
            ch_val = stg.get("chapter")
            if ch_val is None or int(ch_val) not in valid_chapters:
                raise ContentValidationError(
                    f"Stage {stg['stage_id']} has chapter={ch_val!r} not in chapters[]"
                )

    core_stages = sorted(
        (s for s in stages if s.get("stage_track", "core") == "core"),
        key=lambda s: int(s["order"]),
    )
    if len(core_stages) < 50 or [int(s["order"]) for s in core_stages] != list(
        range(1, len(core_stages) + 1)
    ):
        raise ContentValidationError(
            "Core stages must start with S1-S50 and use contiguous orders 1..N"
        )
    if core_stages[49]["stage_id"] != "stg_math_boss_halfway_050":
        raise ContentValidationError(
            "Frozen S1-S50 anchor mismatch: order 50 must be stg_math_boss_halfway_050"
        )
    if (
        len(core_stages) > 50
        and core_stages[50].get("unlock_after_stage_id") != "stg_math_boss_halfway_050"
    ):
        raise ContentValidationError(
            "Stage order 51 must unlock after stg_math_boss_halfway_050"
        )

    logic_stages = [s for s in stages if s.get("stage_track") == "logic_challenge"]
    max_logic_order = 100 + max(10, len(chapters))
    seen_logic_orders: set[int] = set()
    for stg in logic_stages:
        if stg.get("boss_id") is not None:
            raise ContentValidationError(
                f"Logic stage {stg['stage_id']} must have boss_id=null"
            )
        logic_order = int(stg["order"])
        if not (101 <= logic_order <= max_logic_order):
            raise ContentValidationError(
                f"Logic stage {stg['stage_id']} order {logic_order} outside 101..{max_logic_order}"
            )
        if logic_order in seen_logic_orders:
            raise ContentValidationError(
                f"Duplicate logic stage order {logic_order} on {stg['stage_id']}"
            )
        seen_logic_orders.add(logic_order)
        for sl in stg["slots"]:
            if int(sl.get("boss_damage_weight", 0)) != 0:
                raise ContentValidationError(
                    f"Logic slot {sl['slot_id']} must have boss_damage_weight=0"
                )

    english_stages = [s for s in stages if s.get("stage_track") == "english_quest"]
    max_eng_order = 200 + max(10, len(chapters))
    seen_eng_orders: set[int] = set()
    for stg in english_stages:
        if stg.get("boss_id") is not None:
            raise ContentValidationError(
                f"English stage {stg['stage_id']} must have boss_id=null"
            )
        eng_order = int(stg["order"])
        if not (201 <= eng_order <= max_eng_order):
            raise ContentValidationError(
                f"English stage {stg['stage_id']} order {eng_order} outside 201..{max_eng_order}"
            )
        if eng_order in seen_eng_orders:
            raise ContentValidationError(
                f"Duplicate english stage order {eng_order} on {stg['stage_id']}"
            )
        seen_eng_orders.add(eng_order)
        for sl in stg["slots"]:
            if int(sl.get("boss_damage_weight", 0)) != 0:
                raise ContentValidationError(
                    f"English slot {sl['slot_id']} must have boss_damage_weight=0"
                )
            if sl.get("subject_id") != "english":
                raise ContentValidationError(
                    f"English slot {sl['slot_id']} must have subject_id='english'"
                )
            if sl.get("interaction_type") != "english_quest_v1":
                raise ContentValidationError(
                    f"English slot {sl['slot_id']} must have interaction_type='english_quest_v1'"
                )

    chinese_stages = [s for s in stages if s.get("stage_track") == "chinese_quest"]
    max_zh_order = 300 + max(10, len(chapters))
    seen_zh_orders: set[int] = set()
    for stg in chinese_stages:
        if stg.get("boss_id") is not None:
            raise ContentValidationError(
                f"Chinese stage {stg['stage_id']} must have boss_id=null"
            )
        zh_order = int(stg["order"])
        if not (301 <= zh_order <= max_zh_order):
            raise ContentValidationError(
                f"Chinese stage {stg['stage_id']} order {zh_order} outside 301..{max_zh_order}"
            )
        if zh_order in seen_zh_orders:
            raise ContentValidationError(
                f"Duplicate chinese stage order {zh_order} on {stg['stage_id']}"
            )
        seen_zh_orders.add(zh_order)
        for sl in stg["slots"]:
            if int(sl.get("boss_damage_weight", 0)) != 0:
                raise ContentValidationError(
                    f"Chinese slot {sl['slot_id']} must have boss_damage_weight=0"
                )
            if sl.get("subject_id") != "chinese":
                raise ContentValidationError(
                    f"Chinese slot {sl['slot_id']} must have subject_id='chinese'"
                )
            if sl.get("interaction_type") != "chinese_quest_v1":
                raise ContentValidationError(
                    f"Chinese slot {sl['slot_id']} must have interaction_type='chinese_quest_v1'"
                )


def validate_english_quest_pool(
    pool_id: str,
    variants: list[dict[str, Any]],
    *,
    min_k: int = 6,
) -> None:
    """Validate english_quest_v1 pool size, uniqueness, options, callsigns, and anti-spoiler."""
    if len(variants) < min_k:
        raise ContentValidationError(
            f"English pool {pool_id} has {len(variants)} variants, requires >= {min_k}"
        )
    seen_sigs: set[tuple[str, tuple[str, ...]]] = set()
    for v_idx, var in enumerate(variants):
        vid = str(var.get("variant_id", f"idx_{v_idx}"))
        sig = var.get("canonical_signature")
        if not isinstance(sig, (list, tuple)) or len(sig) != 2:
            raise ContentValidationError(f"{pool_id}.{vid}: invalid canonical_signature")
        sig_key = (str(sig[0]), tuple(str(x) for x in sig[1]))
        if sig_key in seen_sigs:
            raise ContentValidationError(f"Duplicate canonical_signature {sig_key} in {pool_id}")
        seen_sigs.add(sig_key)

        payload = var.get("payload", {})
        mode = str(payload.get("mode", ""))
        if mode not in {"listen_picture", "phonics_letter", "sentence_scene"}:
            raise ContentValidationError(f"{pool_id}.{vid}: invalid english mode {mode!r}")

        target_en = str(payload.get("target_en", "")).strip()
        if not target_en:
            raise ContentValidationError(f"{pool_id}.{vid}: target_en is required")
        lint_role_callsign(target_en, context=f"{pool_id}.{vid}.target_en")

        prompt_cue = payload.get("prompt_cue", {})
        prompt_en = str(prompt_cue.get("transcript", {}).get("en", "")).strip()
        closure_cue = payload.get("closure_cue", {})
        closure_en = str(closure_cue.get("transcript", {}).get("en", "")).strip()
        lint_role_callsign(prompt_en, context=f"{pool_id}.{vid}.prompt_cue")
        lint_role_callsign(closure_en, context=f"{pool_id}.{vid}.closure_cue")

        options = payload.get("options", [])
        if not (3 <= len(options) <= 4):
            raise ContentValidationError(
                f"{pool_id}.{vid}: english options count {len(options)} must be 3 or 4"
            )
        opt_ids: set[str] = set()
        icon_ids: set[str] = set()
        correct_opt: dict[str, Any] | None = None
        correct_id = str(payload.get("correct_option_id", ""))
        for o_idx, opt in enumerate(options):
            oid = str(opt.get("option_id", ""))
            if not oid or oid in opt_ids:
                raise ContentValidationError(
                    f"{pool_id}.{vid}.options[{o_idx}]: duplicate or empty option_id {oid!r}"
                )
            opt_ids.add(oid)
            lint_role_callsign(
                str(opt.get("label_en", "")),
                context=f"{pool_id}.{vid}.options[{o_idx}]",
            )
            if oid == correct_id:
                correct_opt = opt
            if mode in {"listen_picture", "sentence_scene"}:
                icon_id = str(opt.get("icon_item_id") or "").strip()
                if not icon_id or icon_id in icon_ids:
                    raise ContentValidationError(
                        f"{pool_id}.{vid}.options[{o_idx}]: unique icon_item_id required"
                    )
                icon_ids.add(icon_id)

        if correct_opt is None:
            raise ContentValidationError(
                f"{pool_id}.{vid}: correct_option_id {correct_id!r} missing from options"
            )

        if mode == "phonics_letter":
            if not str(payload.get("target_item_id") or "").strip():
                raise ContentValidationError(
                    f"{pool_id}.{vid}: phonics_letter requires target_item_id"
                )
            badge = str(correct_opt.get("letter_badge") or "").strip().upper()
            if len(badge) != 1 or not badge.isalpha():
                raise ContentValidationError(
                    f"{pool_id}.{vid}: phonics correct option needs single-letter badge"
                )
            if not target_en[0].upper() == badge:
                raise ContentValidationError(
                    f"{pool_id}.{vid}: target_en {target_en!r} does not start with {badge!r}"
                )
            low_prompt = prompt_en.lower()
            bl = badge.lower()
            if (
                re.search(rf"\b{re.escape(bl)}\s+is\s+for\b", low_prompt)
                or re.search(rf"\bletter\s+{re.escape(bl)}\b", low_prompt)
            ):
                raise ContentValidationError(
                    f"{pool_id}.{vid}: phonics prompt must not reveal answer letter {badge!r}"
                )


VALID_CHINESE_ACTION_CODES = frozenset(
    {
        "nod_yes",
        "shake_no",
        "look_left",
        "look_right",
        "look_up",
        "open_mouth",
        "smile_big",
        "thumb_up",
        "open_palm",
        "victory",
        "point_up",
        "closed_fist",
    }
)


def validate_chinese_quest_pool(
    pool_id: str,
    variants: list[dict[str, Any]],
    *,
    min_k: int = 6,
    forbidden_local_names: set[str] | None = None,
) -> None:
    """Validate chinese_quest_v1 pool size, uniqueness, mode invariants, and callsigns."""
    if len(variants) < min_k:
        raise ContentValidationError(
            f"Chinese pool {pool_id} has {len(variants)} variants, requires >= {min_k}"
        )
    seen_sigs: set[tuple[str, tuple[str, ...]]] = set()
    for v_idx, var in enumerate(variants):
        vid = str(var.get("variant_id", f"idx_{v_idx}"))
        sig = var.get("canonical_signature")
        if not isinstance(sig, (list, tuple)) or len(sig) != 2:
            raise ContentValidationError(f"{pool_id}.{vid}: invalid canonical_signature")
        sig_key = (str(sig[0]), tuple(str(x) for x in sig[1]))
        if sig_key in seen_sigs:
            raise ContentValidationError(f"Duplicate canonical_signature {sig_key} in {pool_id}")
        seen_sigs.add(sig_key)

        payload = var.get("payload", {})
        mode = str(payload.get("mode", ""))
        if mode not in {"block_build", "order_blocks", "condition_pick", "body_action"}:
            raise ContentValidationError(f"{pool_id}.{vid}: invalid chinese mode {mode!r}")

        story_lines = payload.get("story_lines_ivs", [])
        if not (1 <= len(story_lines) <= 3):
            raise ContentValidationError(f"{pool_id}.{vid}: story_lines_ivs must have 1..3 lines")
        if len(payload.get("story_lines_zh", [])) != len(story_lines):
            raise ContentValidationError(f"{pool_id}.{vid}: story_lines_zh/ivs length mismatch")
        if not str(payload.get("question_ivs", "")).strip():
            raise ContentValidationError(f"{pool_id}.{vid}: question_ivs required")

        story_lines_en = payload.get("story_lines_en")
        if not isinstance(story_lines_en, list) or len(story_lines_en) != len(
            payload.get("story_lines_zh", [])
        ):
            raise ContentValidationError(
                f"{pool_id}.{vid}: story_lines_en must match story_lines_zh length"
            )
        for s_idx, line_en in enumerate(story_lines_en):
            validate_clean_en_text(
                line_en,
                context=f"{pool_id}.{vid}.story_lines_en[{s_idx}]",
                forbidden_local_names=forbidden_local_names,
            )
        for field in ("question_en", "clue_label_en", "evidence_en"):
            validate_clean_en_text(
                payload.get(field),
                context=f"{pool_id}.{vid}.{field}",
                forbidden_local_names=forbidden_local_names,
            )

        for ab_idx, ab in enumerate(payload.get("anchor_blocks", [])):
            validate_clean_en_text(
                ab.get("label_en"),
                context=f"{pool_id}.{vid}.anchor_blocks[{ab_idx}].label_en",
                forbidden_local_names=forbidden_local_names,
            )
        for b_idx, blk in enumerate(payload.get("blocks", [])):
            validate_clean_en_text(
                blk.get("label_en"),
                context=f"{pool_id}.{vid}.blocks[{b_idx}].label_en",
                forbidden_local_names=forbidden_local_names,
            )
        for a_idx, opt in enumerate(payload.get("action_options", [])):
            validate_clean_en_text(
                opt.get("label_en"),
                context=f"{pool_id}.{vid}.action_options[{a_idx}].label_en",
                forbidden_local_names=forbidden_local_names,
            )

        prompt_cue = payload.get("prompt_cue", {})
        closure_cue = payload.get("closure_cue", {})
        lint_role_callsign(
            str(prompt_cue.get("transcript", {}).get("en", "")),
            context=f"{pool_id}.{vid}.prompt_cue",
        )
        lint_role_callsign(
            str(closure_cue.get("transcript", {}).get("en", "")),
            context=f"{pool_id}.{vid}.closure_cue",
        )

        blocks = payload.get("blocks", [])
        block_ids = [str(b.get("block_id", "")) for b in blocks]
        if len(block_ids) != len(set(block_ids)):
            raise ContentValidationError(f"{pool_id}.{vid}: duplicate block_id")

        if mode == "block_build":
            rows = int(payload.get("grid_rows", 2))
            cols = int(payload.get("grid_cols", 3))
            anchors = payload.get("anchor_blocks", [])
            occupied: set[tuple[int, int]] = set()
            for ab in anchors:
                ar, ac = int(ab["row"]), int(ab["col"])
                if not (0 <= ar < rows and 0 <= ac < cols):
                    raise ContentValidationError(f"{pool_id}.{vid}: anchor out of bounds")
                occupied.add((ar, ac))
            exp_place = payload.get("expected_placements", {})
            if len(blocks) < 1 or set(exp_place.keys()) != set(block_ids):
                raise ContentValidationError(
                    f"{pool_id}.{vid}: expected_placements keys must match blocks"
                )
            for bid, pos in exp_place.items():
                if not isinstance(pos, list) or len(pos) != 2:
                    raise ContentValidationError(f"{pool_id}.{vid}: invalid placement for {bid}")
                rr, cc = int(pos[0]), int(pos[1])
                if not (0 <= rr < rows and 0 <= cc < cols):
                    raise ContentValidationError(f"{pool_id}.{vid}: placement out of bounds")
                if (rr, cc) in occupied:
                    raise ContentValidationError(
                        f"{pool_id}.{vid}: placement {(rr, cc)} collides with anchor/block"
                    )
                occupied.add((rr, cc))
        elif mode == "order_blocks":
            exp_order = [str(x) for x in payload.get("expected_order", [])]
            if not (2 <= len(exp_order) <= 3):
                raise ContentValidationError(f"{pool_id}.{vid}: expected_order must be 2..3 items")
            if len(exp_order) != len(set(exp_order)) or not set(exp_order).issubset(set(block_ids)):
                raise ContentValidationError(
                    f"{pool_id}.{vid}: invalid expected_order references"
                )
        elif mode == "condition_pick":
            exp_ids = [str(x) for x in payload.get("expected_ids", [])]
            if len(blocks) < 3 or not (1 <= len(exp_ids) <= 3):
                raise ContentValidationError(f"{pool_id}.{vid}: invalid condition_pick counts")
            if not set(exp_ids).issubset(set(block_ids)):
                raise ContentValidationError(f"{pool_id}.{vid}: expected_ids missing from blocks")
        elif mode == "body_action":
            exp_act = str(payload.get("expected_action") or "")
            if exp_act not in VALID_CHINESE_ACTION_CODES:
                raise ContentValidationError(
                    f"{pool_id}.{vid}: invalid expected_action {exp_act!r}"
                )
            aopts = payload.get("action_options", [])
            if not (3 <= len(aopts) <= 4):
                raise ContentValidationError(f"{pool_id}.{vid}: action_options must be 3..4")
            codes = [str(o.get("action_code", "")) for o in aopts]
            if len(codes) != len(set(codes)) or exp_act not in codes:
                raise ContentValidationError(
                    f"{pool_id}.{vid}: action_options must uniquely contain expected_action"
                )


def _validate_with_pydantic(
    curriculum: dict[str, Any],
    pools: dict[str, dict[str, Any]],
    dispatch_data: dict[str, Any],
    rule_catalog: dict[str, Any] | None = None,
) -> None:
    """Run app.schemas Pydantic v2 validation when pydantic is installed in the environment."""
    try:
        from app.schemas import (
            ChineseVariant,
            ClockVariant,
            CurriculumGraph,
            EcoVariant,
            EnglishVariant,
            FractionVariant,
            MathPathPayload,
            MathVariant,
            MissionDispatchBeat,
            RuleFeedbackCue,
            RuleGridPayload,
            TowerHanoiPayload,
            VariantPool,
        )
    except ImportError:
        return

    CurriculumGraph.model_validate(
        {
            "schema_version": curriculum["schema_version"],
            "chapters": curriculum.get("chapters", []),
            "stages": curriculum["stages"],
        }
    )
    for pool in pools.values():
        VariantPool.model_validate(pool)
        for variant in pool["variants"]:
            if pool["interaction_type"] == "two_lock_math_v1":
                MathVariant.model_validate(variant)
            elif pool["interaction_type"] == "micro_comic_v1":
                EcoVariant.model_validate(variant)
            elif pool["interaction_type"] == "clock_face_v1":
                ClockVariant.model_validate(variant)
            elif pool["interaction_type"] == "fraction_v1":
                FractionVariant.model_validate(variant)
            elif pool["interaction_type"] == "tower_hanoi_v1":
                TowerHanoiPayload.model_validate(variant["payload"])
            elif pool["interaction_type"] == "rule_grid_v1":
                RuleGridPayload.model_validate(variant["payload"])
            elif pool["interaction_type"] == "math_path_v1":
                MathPathPayload.model_validate(variant["payload"])
            elif pool["interaction_type"] == "english_quest_v1":
                EnglishVariant.model_validate(variant)
            elif pool["interaction_type"] == "chinese_quest_v1":
                ChineseVariant.model_validate(variant)
    for beat in dispatch_data.values():
        MissionDispatchBeat.model_validate(beat)
    if rule_catalog:
        for rule_id, entry in rule_catalog.items():
            normalized = {"rule_id": rule_id, **entry} if "rule_id" not in entry else entry
            RuleFeedbackCue.model_validate(normalized)


def expand_and_validate_all(
    content_src_dir: Path = DEFAULT_CONTENT_SRC,
    world_dir: Path = DEFAULT_WORLD_DIR,
) -> dict[str, Any]:
    """Expand all templates and run full deterministic validation gates."""
    curriculum_path = content_src_dir / "curriculum_v1.json"
    curriculum = json.loads(curriculum_path.read_text(encoding="utf-8"))
    forbidden_local_names = load_dynamic_forbidden_local_names(world_dir)
    validate_world_bilingual(world_dir, forbidden_local_names)
    validate_curriculum_bilingual(curriculum, forbidden_local_names)
    locales_dir = world_dir.parent / "web" / "locales"
    if locales_dir.is_dir():
        validate_locales_manifest(locales_dir, forbidden_local_names)
    concepts = curriculum.get("concepts", {})
    templates_dir = content_src_dir / "templates"
    template_files = sorted(templates_dir.glob("*.json"))
    if len(template_files) < 13:
        raise ContentValidationError(
            f"Expected at least 13 template files in {templates_dir}, found {len(template_files)}"
        )

    pools: dict[str, dict[str, Any]] = {}
    for tpl_path in template_files:
        tpl = json.loads(tpl_path.read_text(encoding="utf-8"))
        pool_id = str(tpl["pool_id"])
        if pool_id in pools:
            raise ContentValidationError(f"Duplicate pool_id {pool_id!r} in {tpl_path}")
        concept_id = str(tpl["concept_id"])
        interaction_type = str(tpl["interaction_type"])
        concept_contract = concepts.get(concept_id)

        if interaction_type == "two_lock_math_v1":
            cases = tpl["cases"]
            variants = [
                _render_math_case(tpl, case, idx, concept_contract)
                for idx, case in enumerate(cases)
            ]
            min_k = (
                int(concept_contract["min_pool_k"])
                if concept_contract
                else int(tpl.get("min_pool_k", 4))
            )
            min_k = max(4, min_k)
            if len(variants) < min_k:
                raise ContentValidationError(
                    f"Pool {pool_id} has {len(variants)} variants, requires >= {min_k}"
                )
            seen_sigs: set[tuple[str, tuple[int, ...]]] = set()
            for var in variants:
                sig_op = str(var["canonical_signature"][0])
                sig_ops = tuple(int(x) for x in var["canonical_signature"][1])
                key = (sig_op, sig_ops)
                if key in seen_sigs:
                    raise ContentValidationError(
                        f"Duplicate canonical_signature {key} in pool {pool_id}"
                    )
                seen_sigs.add(key)

            pools[pool_id] = {
                "pool_id": pool_id,
                "interaction_type": interaction_type,
                "concept_id": concept_id,
                "variants": variants,
            }
        elif interaction_type == "clock_face_v1":
            cases = tpl["cases"]
            variants = [
                _render_clock_case(tpl, case, idx)
                for idx, case in enumerate(cases)
            ]
            min_k = (
                int(concept_contract["min_pool_k"])
                if concept_contract
                else int(tpl.get("min_pool_k", 4))
            )
            min_k = max(4, min_k)
            if len(variants) < min_k:
                raise ContentValidationError(
                    f"Pool {pool_id} has {len(variants)} variants, requires >= {min_k}"
                )
            seen_clock_sigs: set[tuple[str, tuple[int, ...]]] = set()
            for var in variants:
                sig_op = str(var["canonical_signature"][0])
                sig_ops = tuple(int(x) for x in var["canonical_signature"][1])
                key = (sig_op, sig_ops)
                if key in seen_clock_sigs:
                    raise ContentValidationError(
                        f"Duplicate canonical_signature {key} in pool {pool_id}"
                    )
                seen_clock_sigs.add(key)

            pools[pool_id] = {
                "pool_id": pool_id,
                "interaction_type": interaction_type,
                "concept_id": concept_id,
                "variants": variants,
            }
        elif interaction_type == "fraction_v1":
            cases = tpl["cases"]
            variants = [
                _render_fraction_case(tpl, case, idx)
                for idx, case in enumerate(cases)
            ]
            min_k = (
                int(concept_contract["min_pool_k"])
                if concept_contract
                else int(tpl.get("min_pool_k", 4))
            )
            min_k = max(4, min_k)
            if len(variants) < min_k:
                raise ContentValidationError(
                    f"Pool {pool_id} has {len(variants)} variants, requires >= {min_k}"
                )
            seen_frac_sigs: set[tuple[str, tuple[int, ...]]] = set()
            for var in variants:
                sig_op = str(var["canonical_signature"][0])
                sig_ops = tuple(int(x) for x in var["canonical_signature"][1])
                key = (sig_op, sig_ops)
                if key in seen_frac_sigs:
                    raise ContentValidationError(
                        f"Duplicate canonical_signature {key} in pool {pool_id}"
                    )
                seen_frac_sigs.add(key)

            pools[pool_id] = {
                "pool_id": pool_id,
                "interaction_type": interaction_type,
                "concept_id": concept_id,
                "variants": variants,
            }
        elif interaction_type == "micro_comic_v1":
            variants = tpl["variants"]
            if not variants:
                raise ContentValidationError(f"Pool {pool_id} must contain >= 1 comic variant")
            for v_idx, var in enumerate(variants):
                for p_idx, panel in enumerate(var.get("story_panels", [])):
                    lint_role_callsign(
                        str(panel["cue"]["transcript"]["en"]),
                        context=f"{pool_id}[{v_idx}].story_panels[{p_idx}]",
                    )
                payload = var["payload"]
                lint_role_callsign(
                    str(payload["question_cue"]["transcript"]["en"]),
                    context=f"{pool_id}[{v_idx}].question_cue",
                )
                lint_role_callsign(
                    str(payload["closure_cue"]["transcript"]["en"]),
                    context=f"{pool_id}[{v_idx}].closure_cue",
                )
                for o_idx, opt in enumerate(payload.get("options", [])):
                    lint_role_callsign(
                        str(opt.get("label_en", "")),
                        context=f"{pool_id}[{v_idx}].options[{o_idx}]",
                    )
                if payload.get("theme_badge"):
                    validate_clean_en_text(
                        payload.get("theme_badge_en"),
                        context=f"{pool_id}[{v_idx}].payload.theme_badge_en",
                        forbidden_local_names=forbidden_local_names,
                        check_proper_names=True,
                    )
                option_ids = {opt["option_id"] for opt in payload["options"]}
                if payload["correct_option_id"] not in option_ids:
                    raise ContentValidationError(
                        f"{pool_id}[{v_idx}]: correct_option_id missing from options"
                    )
            pools[pool_id] = {
                "pool_id": pool_id,
                "interaction_type": interaction_type,
                "concept_id": concept_id,
                "variants": variants,
            }
        elif interaction_type == "tower_hanoi_v1":
            variants = tpl["variants"]
            min_k = (
                int(concept_contract["min_pool_k"])
                if concept_contract
                else int(tpl.get("min_pool_k", 6))
            )
            min_k = max(6, min_k)
            validate_tower_hanoi_pool(pool_id, variants, min_k=min_k)
            pools[pool_id] = {
                "pool_id": pool_id,
                "interaction_type": interaction_type,
                "concept_id": concept_id,
                "variants": variants,
            }
        elif interaction_type == "rule_grid_v1":
            variants = tpl["variants"]
            min_k = (
                int(concept_contract["min_pool_k"])
                if concept_contract
                else int(tpl.get("min_pool_k", 6))
            )
            min_k = max(6, min_k)
            validate_rule_grid_pool(pool_id, variants, min_k=min_k)
            pools[pool_id] = {
                "pool_id": pool_id,
                "interaction_type": interaction_type,
                "concept_id": concept_id,
                "variants": variants,
            }
        elif interaction_type == "math_path_v1":
            variants = tpl["variants"]
            min_k = (
                int(concept_contract["min_pool_k"])
                if concept_contract
                else int(tpl.get("min_pool_k", 6))
            )
            min_k = max(4, min_k)
            validate_math_path_pool(
                pool_id,
                variants,
                min_k=min_k,
                forbidden_local_names=forbidden_local_names,
            )
            pools[pool_id] = {
                "pool_id": pool_id,
                "interaction_type": interaction_type,
                "concept_id": concept_id,
                "variants": variants,
            }
        elif interaction_type == "english_quest_v1":
            variants = tpl["variants"]
            min_k = (
                int(concept_contract["min_pool_k"])
                if concept_contract
                else int(tpl.get("min_pool_k", 6))
            )
            min_k = max(6, min_k)
            validate_english_quest_pool(pool_id, variants, min_k=min_k)
            pools[pool_id] = {
                "pool_id": pool_id,
                "interaction_type": interaction_type,
                "concept_id": concept_id,
                "variants": variants,
            }
        elif interaction_type == "chinese_quest_v1":
            variants = tpl["variants"]
            min_k = (
                int(concept_contract["min_pool_k"])
                if concept_contract
                else int(tpl.get("min_pool_k", 6))
            )
            min_k = max(6, min_k)
            validate_chinese_quest_pool(
                pool_id,
                variants,
                min_k=min_k,
                forbidden_local_names=forbidden_local_names,
            )
            pools[pool_id] = {
                "pool_id": pool_id,
                "interaction_type": interaction_type,
                "concept_id": concept_id,
                "variants": variants,
            }
        else:
            raise ContentValidationError(f"Unsupported interaction_type: {interaction_type!r}")

    # Verify every curriculum slot references a valid pool & stage dependency exists
    stage_ids = {stage["stage_id"] for stage in curriculum["stages"]}
    slots_by_id: dict[str, dict[str, Any]] = {}
    for stage in curriculum["stages"]:
        unlock_after = stage.get("unlock_after_stage_id")
        if unlock_after is not None and unlock_after not in stage_ids:
            raise ContentValidationError(
                f"Stage {stage['stage_id']} references unknown "
                f"unlock_after_stage_id {unlock_after!r}"
            )
        for slot in stage["slots"]:
            slot_id = str(slot["slot_id"])
            if slot["pool_ref"] not in pools:
                raise ContentValidationError(
                    f"Slot {slot_id} references missing pool {slot['pool_ref']!r}"
                )
            recharge_ref = slot.get("recharge_pool_ref")
            if recharge_ref is not None and recharge_ref not in pools:
                raise ContentValidationError(
                    f"Slot {slot_id} references missing recharge_pool_ref {recharge_ref!r}"
                )
            slots_by_id[slot_id] = slot

    # Verify S4 requires both math bar-compare and ethics_eco_01
    s4 = next(
        (s for s in curriculum["stages"] if s["stage_id"] == "stg_math_cmp_eco_004"),
        None,
    )
    if s4 is None:
        raise ContentValidationError("Missing S4 stage stg_math_cmp_eco_004")
    s4_pools = {slot["pool_ref"] for slot in s4["slots"]}
    if "pool_ethics_eco_01" not in s4_pools:
        raise ContentValidationError("S4 must include pool_ethics_eco_01")

    validate_chapters_and_frozen_s1_s50(curriculum)
    validate_boss_convergence(curriculum, pools)
    validate_world_asset_references(curriculum, pools, world_dir)

    catalog_path = content_src_dir / "rule_feedback_catalog.json"
    rule_catalog: dict[str, Any] = {}
    has_logic_pools = any(
        p["interaction_type"] in {"tower_hanoi_v1", "rule_grid_v1", "math_path_v1"}
        for p in pools.values()
    )
    if catalog_path.is_file():
        rule_catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        validate_rule_feedback_catalog(rule_catalog)
    elif has_logic_pools:
        raise ContentValidationError(f"Missing required {catalog_path}")

    dispatch_path = world_dir / "mission_dispatch.json"
    dispatch_data = json.loads(dispatch_path.read_text(encoding="utf-8"))
    validate_mission_dispatch_cues(dispatch_data)

    _validate_with_pydantic(curriculum, pools, dispatch_data, rule_catalog)

    return {
        "curriculum_graph": {
            "schema_version": curriculum["schema_version"],
            "chapters": curriculum.get("chapters", []),
            "stages": curriculum["stages"],
        },
        "slots": slots_by_id,
        "pools": pools,
        "mission_dispatch": dispatch_data,
        "rule_feedback_catalog": rule_catalog,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tools.expand_and_validate",
        description="Expand templates and run deterministic 4-way validation.",
    )
    parser.add_argument("--content-src", type=Path, default=DEFAULT_CONTENT_SRC)
    parser.add_argument("--world-dir", type=Path, default=DEFAULT_WORLD_DIR)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    expanded = expand_and_validate_all(args.content_src, args.world_dir)
    variant_count = sum(len(p["variants"]) for p in expanded["pools"].values())
    print(
        json.dumps(
            {
                "status": "ok",
                "stages": len(expanded["curriculum_graph"]["stages"]),
                "slots": len(expanded["slots"]),
                "pools": len(expanded["pools"]),
                "variants": variant_count,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
