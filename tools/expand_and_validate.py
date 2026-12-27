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
}


class ContentValidationError(ValueError):
    """Raised when deterministic template expansion or content validation fails."""


def compute_math_answer(op: str, a: int, b: int) -> int:
    """Explicit arithmetic evaluation without eval()."""
    if op == "add":
        return a + b
    if op == "sub":
        return a - b
    if op == "cmp_diff":
        return abs(a - b)
    raise ContentValidationError(f"Unsupported math operation: {op!r}")


def canonical_signature(op: str, operands: list[int]) -> tuple[str, list[int]]:
    """Compute canonical signature; addition normalizes operand order."""
    if len(operands) != 2:
        raise ContentValidationError(f"Expected 2 operands, got {operands}")
    if op == "add":
        return ("add", sorted(operands))
    if op in {"sub", "cmp_diff"}:
        return (op, list(operands))
    raise ContentValidationError(f"Unsupported op for canonical_signature: {op!r}")


def make_audio_asset_id(text: str) -> str:
    """Deterministic audio asset ID derived from normalized English text."""
    normalized = " ".join(text.strip().split())
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]
    return f"aud_{digest}"


def extract_numbers_from_english(text: str) -> list[int]:
    """Extract digits and English number words (0-20) in order of appearance."""
    tokens = re.findall(r"[A-Za-z]+|\d+", text.lower())
    found: list[int] = []
    for token in tokens:
        if token.isdigit():
            found.append(int(token))
        elif token in ENGLISH_NUMBER_WORDS:
            found.append(ENGLISH_NUMBER_WORDS[token])
    return found


def extract_numbers_from_zh(text: str) -> list[int]:
    """Extract numeric literals from Traditional Chinese prompt text."""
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


def _generate_distractors(
    answer: int,
    max_val: int,
    seed_key: str,
) -> list[int]:
    """Deterministically generate 4 unique non-negative lock2_options including answer."""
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
    distractors: list[int] = []
    upper_bound = max(20, max_val + 4)
    for cand in candidates:
        if cand != answer and 0 <= cand <= upper_bound and cand not in distractors:
            distractors.append(cand)
        if len(distractors) == 3:
            break
    probe = 0
    while len(distractors) < 3:
        if probe != answer and probe not in distractors:
            distractors.append(probe)
        probe += 1

    options = [answer, *distractors[:3]]
    digest = hashlib.sha256(seed_key.encode("utf-8")).digest()
    # Deterministic permutation of 4 options based on hash bytes
    indexed = sorted(
        enumerate(options),
        key=lambda item: (digest[item[0] % len(digest)], item[1]),
    )
    return [val for _, val in indexed]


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

    allow_carry = bool(
        concept_contract["allow_carry"] if concept_contract else template.get("allow_carry", True)
    )
    allow_borrow = bool(
        concept_contract["allow_borrow"] if concept_contract else template.get("allow_borrow", True)
    )
    max_sum = int(concept_contract["max_sum"] if concept_contract else template.get("max_sum", 20))
    min_sum = int(template.get("min_sum", 0))

    answer = compute_math_answer(op, a, b)

    if op == "add":
        has_carry = (a % 10) + (b % 10) >= 10
        if not allow_carry and has_carry:
            raise ContentValidationError(f"{pool_id} case {a}+{b}: unexpected carry")
        if answer > max_sum or answer < min_sum:
            raise ContentValidationError(
                f"{pool_id} case {a}+{b}={answer} out of bounds [{min_sum}, {max_sum}]"
            )
    elif op == "sub":
        if a < b or b < 0 or a > max_sum or answer < min_sum:
            raise ContentValidationError(f"{pool_id} case {a}-{b}={answer} out of bounds")
        has_borrow = (a % 10) < (b % 10)
        if not allow_borrow and has_borrow:
            raise ContentValidationError(f"{pool_id} case {a}-{b}: unexpected borrow")
    elif op == "cmp_diff" and (a <= 0 or b <= 0 or max(a, b) > max_sum or answer < 1):
        raise ContentValidationError(f"{pool_id} case cmp({a},{b}) invalid")

    singular = str(template["item_singular"])
    plural = str(template["item_plural"])
    item_a = singular if a == 1 else plural
    item_b = singular if b == 1 else plural
    fmt_ctx = {"a": a, "b": b, "item_a": item_a, "item_b": item_b}

    if "panel_templates_by_op" in template:
        panel_specs = template["panel_templates_by_op"][op]
    else:
        panel_specs = template["panel_templates"]

    if "payload_en_templates_by_op" in template:
        en_tpl = str(template["payload_en_templates_by_op"][op])
        zh_tpl = str(template["payload_zh_templates_by_op"][op])
    else:
        en_tpl = str(template["payload_en_template"])
        zh_tpl = str(template["payload_zh_template"])

    payload_en = en_tpl.format(**fmt_ctx)
    payload_zh = zh_tpl.format(**fmt_ctx)

    partner_id = str(template["partner_id"])
    item_id = str(template["item_id"])
    counts = [a, b]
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
                "count": counts[p_idx],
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
    lock2_options = _generate_distractors(answer, max_sum, f"{pool_id}:{variant_id}:{answer}")
    sig = canonical_signature(op, [a, b])

    variant = {
        "variant_id": variant_id,
        "pool_id": pool_id,
        "active": True,
        "canonical_signature": [sig[0], sig[1]],
        "layout_frame": layout_frame,
        "story_panels": story_panels,
        "payload": {
            "op": op,
            "operands": [a, b],
            "answer": answer,
            "lock1_options": list(template["lock1_options"]),
            "lock1_answer": op,
            "lock2_options": lock2_options,
            "lock2_answer": answer,
            "visual_groups": [a, b],
            "en_text": payload_en,
            "zh_tw": payload_zh,
        },
    }
    validate_math_variant(variant, singular=singular, plural=plural)
    return variant


def validate_math_variant(
    variant: dict[str, Any],
    *,
    singular: str | None = None,
    plural: str | None = None,
) -> None:
    """Validate arithmetic, 4-way numeric match, options, and role-callsign linting."""
    variant_id = str(variant["variant_id"])
    payload = variant["payload"]
    op = str(payload["op"])
    operands = [int(x) for x in payload["operands"]]
    if len(operands) != 2:
        raise ContentValidationError(f"{variant_id}: expected 2 operands")
    a, b = operands

    expected_answer = compute_math_answer(op, a, b)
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
    if sorted(en_nums) != sorted(operands):
        raise ContentValidationError(
            f"{variant_id}: 4-way mismatch en_text nums {en_nums} != operands {operands}"
        )
    if sorted(zh_nums) != sorted(operands):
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

    if singular and plural:
        lint_singular_plural(
            en_text, a, singular, plural, context=f"{variant_id}.payload.en_text[0]"
        )
        lint_singular_plural(
            en_text, b, singular, plural, context=f"{variant_id}.payload.en_text[1]"
        )

    panels = variant.get("story_panels", [])
    if len(panels) != 2 or [int(p["count"]) for p in panels] != operands:
        raise ContentValidationError(
            f"{variant_id}: story_panels counts {[p.get('count') for p in panels]} != {operands}"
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


def _validate_with_pydantic(
    curriculum: dict[str, Any],
    pools: dict[str, dict[str, Any]],
    dispatch_data: dict[str, Any],
) -> None:
    """Run app.schemas Pydantic v2 validation when pydantic is installed in the environment."""
    try:
        from app.schemas import (
            CurriculumGraph,
            EcoVariant,
            MathVariant,
            MissionDispatchBeat,
            VariantPool,
        )
    except ImportError:
        return

    CurriculumGraph.model_validate(
        {"schema_version": curriculum["schema_version"], "stages": curriculum["stages"]}
    )
    for pool in pools.values():
        VariantPool.model_validate(pool)
        for variant in pool["variants"]:
            if pool["interaction_type"] == "two_lock_math_v1":
                MathVariant.model_validate(variant)
            elif pool["interaction_type"] == "micro_comic_v1":
                EcoVariant.model_validate(variant)
    for beat in dispatch_data.values():
        MissionDispatchBeat.model_validate(beat)


def expand_and_validate_all(
    content_src_dir: Path = DEFAULT_CONTENT_SRC,
    world_dir: Path = DEFAULT_WORLD_DIR,
) -> dict[str, Any]:
    """Expand all 13 templates and run full deterministic validation gates."""
    curriculum_path = content_src_dir / "curriculum_v1.json"
    curriculum = json.loads(curriculum_path.read_text(encoding="utf-8"))
    concepts = curriculum.get("concepts", {})
    templates_dir = content_src_dir / "templates"
    template_files = sorted(templates_dir.glob("*.json"))
    if len(template_files) != 13:
        raise ContentValidationError(
            f"Expected exactly 13 template files in {templates_dir}, found {len(template_files)}"
        )

    pools: dict[str, dict[str, Any]] = {}
    for tpl_path in template_files:
        tpl = json.loads(tpl_path.read_text(encoding="utf-8"))
        pool_id = str(tpl["pool_id"])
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

    validate_boss_convergence(curriculum, pools)

    dispatch_path = world_dir / "mission_dispatch.json"
    dispatch_data = json.loads(dispatch_path.read_text(encoding="utf-8"))
    validate_mission_dispatch_cues(dispatch_data)

    _validate_with_pydantic(curriculum, pools, dispatch_data)

    return {
        "curriculum_graph": {
            "schema_version": curriculum["schema_version"],
            "stages": curriculum["stages"],
        },
        "slots": slots_by_id,
        "pools": pools,
        "mission_dispatch": dispatch_data,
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
