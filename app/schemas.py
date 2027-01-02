"""Shared Pydantic v2 schemas for build-time content packs and runtime REST APIs.

IMPORTANT: This module MUST import only stdlib and pydantic (zero [build] or [vision] deps).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Common Enums & Type Aliases
# ---------------------------------------------------------------------------
LocaleCode = Literal["en-US", "zh-TW"]
CueRole = Literal["narration", "prompt", "feedback", "dispatch"]
ZhDisplayMode = Literal["ivs_required", "plain_fallback", "hidden"]
MathOp = Literal[
    "add",
    "sub",
    "cmp_diff",
    "mul",
    "div",
    "m_to_cm",
    "missing_mul",
    "mul_add",
    "mul_sub",
    "div_rem",
]
LayoutFrame = Literal[
    "ten_frame_single_v1",
    "ten_frame_merge_v1",
    "ten_frame_take_v1",
    "bar_compare_v1",
    "place_value_blocks_v1",
    "group_array_v1",
    "group_array_5split_v1",
    "group_basket_div_v1",
    "clock_face_v1",
    "coin_purse_v1",
    "ruler_measure_v1",
    "group_array_missing_v1",
    "group_array_2step_v1",
    "group_basket_rem_v1",
    "fraction_pie_v1",
    "fraction_bar_v1",
]
InteractionType = Literal[
    "two_lock_math_v1",
    "micro_comic_v1",
    "clock_face_v1",
    "fraction_v1",
    "tower_hanoi_v1",
    "rule_grid_v1",
    "math_path_v1",
    "english_quest_v1",
    "chinese_quest_v1",
]
STATEFUL_PUZZLE_INTERACTION_TYPES = frozenset(
    {"tower_hanoi_v1", "rule_grid_v1", "math_path_v1"}
)
SlotKind = Literal[
    "drill",
    "boss_armor",
    "story_beat",
    "diagnostic_recharge",
    "logic_challenge",
    "english_quest",
    "chinese_quest",
]
StageTrack = Literal["core", "logic_challenge", "english_quest", "chinese_quest"]
EnglishMode = Literal["listen_picture", "phonics_letter", "sentence_scene"]
ChineseMode = Literal["block_build", "order_blocks", "condition_pick", "body_action"]
BodyActionCode = Literal[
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
]
PuzzleStepStatus = Literal[
    "applied",
    "illegal_reverted",
    "rule_check_required",
    "milestone_reached",
    "solved",
    "stale_seq_sync",
]
FontSource = Literal["BpmfGenSenRounded-Regular", "fallback_stub"]
LayerName = Literal[
    "scene_bg",
    "vehicle_frame",
    "cape_back",
    "uniform_body",
    "eyewear",
    "headgear",
    "chest_badge",
    "hand_prop",
    "pet_companion",
]
EquippedPartsMap = dict[LayerName, str]
UnlockSource = Literal["stage", "daily_gift", "star_milestone"]
PartRarity = Literal["common", "cute", "special"]
MissionReasonCode = Literal[
    "expression_puzzled",
    "low_mastery",
    "spaced_review",
    "track_variety",
]

UIStatus = Literal[
    "LOGIN",
    "STAGE_MAP",
    "GEAR_LOCKER",
    "ENCOUNTER",
    "REWARD_EQUIP",
    "LOCKED",
]
ProfileStatus = Literal[
    "available",
    "active_same_device",
    "active_other_device",
    "turn_cooldown",
    "single_rest",
    "daily_locked",
]
LedgerStatus = Literal[
    "active",
    "twilight",
    "grace",
    "turn_cooldown",
    "single_rest",
    "daily_locked",
]
AvatarStyle = Literal["cartoon", "original", "default_partner"]
AttentionState = Literal[
    "ENGAGED",
    "THINKING_DOWN",
    "OFF_AXIS",
    "AWAY",
    "SIGNAL_LOST",
]
FaceScanDecision = Literal[
    "match",
    "ambiguous",
    "no_face",
    "multi_face",
    "dark",
    "unavailable",
]
TelemetryEventType = Literal[
    "face_scan_audit",
    "attempt_lock1",
    "attempt_lock2",
    "rapid_tap_burst",
    "position_bias",
    "attention_summary",
    "client_health",
    "puzzle_step_violation",
    "puzzle_rule_check",
    "puzzle_loop_rescue",
    "expression_reaction",
]


# ---------------------------------------------------------------------------
# Content Pack & World Registry Schemas (SPEC.md §4.2)
# ---------------------------------------------------------------------------
class AudioCueRef(BaseModel):
    asset_id: str
    locale: LocaleCode = "en-US"
    duration_ms: int = Field(0, ge=0)


class ZhTextCue(BaseModel):
    plain: str
    ivs: str


class TranscriptCue(BaseModel):
    en: str
    zh_tw: ZhTextCue


class LocalizedRichCue(BaseModel):
    cue_role: CueRole
    audio: AudioCueRef
    transcript: TranscriptCue
    zh_display_mode: ZhDisplayMode = "ivs_required"


class StoryPanel(BaseModel):
    partner_id: str
    item_id: str
    count: int = Field(..., ge=0)
    cue: LocalizedRichCue


class TwoLockMathPayload(BaseModel):
    op: MathOp
    operands: list[int]
    answer: int
    lock1_options: list[MathOp]
    lock1_answer: MathOp
    lock2_options: list[int]
    lock2_answer: int
    visual_groups: list[int]
    en_text: str
    zh_tw: str
    i18n: dict[str, dict[str, Any]] | None = None


class EcoComicBeat(BaseModel):
    beat_index: int = Field(..., ge=0)
    partner_id: str
    scene_id: str
    cue: LocalizedRichCue


class EcoComicPayload(BaseModel):
    panels: list[StoryPanel]
    question_cue: LocalizedRichCue
    options: list[dict[str, Any]]
    correct_option_id: str
    closure_cue: LocalizedRichCue
    theme_badge: str | None = None
    theme_badge_en: str | None = None
    i18n: dict[str, dict[str, Any]] | None = None


class MathVariant(BaseModel):
    variant_id: str
    pool_id: str
    active: bool = True
    canonical_signature: tuple[str, list[int]]
    layout_frame: LayoutFrame
    story_panels: list[StoryPanel]
    payload: TwoLockMathPayload


class ClockReadPayload(BaseModel):
    op: Literal["clock_read"] = "clock_read"
    hour: int = Field(..., ge=1, le=12)
    minute: int = Field(..., ge=0, le=59)
    elapsed_minutes: int = Field(0, ge=0, le=120)
    target_hour: int = Field(..., ge=1, le=12)
    target_minute: int = Field(..., ge=0, le=59)
    lock1_options: list[int]
    lock1_answer: int
    lock2_options: list[int | str]
    lock2_answer: int | str
    visual_groups: list[int]
    en_text: str
    zh_tw: str
    i18n: dict[str, dict[str, Any]] | None = None


class ClockVariant(BaseModel):
    variant_id: str
    pool_id: str
    active: bool = True
    canonical_signature: tuple[str, list[int]]
    layout_frame: Literal["clock_face_v1"] = "clock_face_v1"
    story_panels: list[StoryPanel]
    payload: ClockReadPayload


class FractionPayload(BaseModel):
    op: Literal["fraction_identify", "fraction_compare"]
    mode: Literal["identify", "compare"]
    numerator: int = Field(..., ge=1, le=4)
    denominator: int = Field(..., ge=2, le=4)
    compare_numerator: int | None = Field(None, ge=1, le=4)
    compare_goal: Literal["bigger", "smaller"] | None = None
    lock1_options: list[str]
    lock1_answer: str
    lock2_options: list[str]
    lock2_answer: str
    visual_groups: list[int]
    en_text: str
    zh_tw: str
    i18n: dict[str, dict[str, Any]] | None = None


class FractionVariant(BaseModel):
    variant_id: str
    pool_id: str
    active: bool = True
    canonical_signature: tuple[str, list[int]]
    layout_frame: Literal["fraction_pie_v1", "fraction_bar_v1"] = "fraction_pie_v1"
    story_panels: list[StoryPanel]
    payload: FractionPayload


class EcoVariant(BaseModel):
    variant_id: str
    pool_id: str
    active: bool = True
    story_panels: list[StoryPanel] = Field(default_factory=list)
    payload: EcoComicPayload


class EnglishOption(BaseModel):
    option_id: str
    label_en: str
    label_zh: str = ""
    label_ivs: str = ""
    icon_item_id: str | None = None
    letter_badge: str | None = None
    i18n: dict[str, dict[str, Any]] | None = None


class EnglishQuestPayload(BaseModel):
    mode: EnglishMode
    target_en: str
    target_phonics: str | None = None
    target_item_id: str | None = None
    prompt_cue: LocalizedRichCue
    hint_zh: str = ""
    options: list[EnglishOption]
    correct_option_id: str
    closure_cue: LocalizedRichCue
    i18n: dict[str, dict[str, Any]] | None = None


class EnglishVariant(BaseModel):
    variant_id: str
    pool_id: str
    active: bool = True
    canonical_signature: tuple[str, list[str]]
    story_panels: list[StoryPanel] = Field(default_factory=list)
    payload: EnglishQuestPayload


class ChineseBlockItem(BaseModel):
    block_id: str
    label_zh: str
    label_ivs: str
    label_en: str | None = None
    icon_item_id: str | None = None
    color: str | None = None
    i18n: dict[str, dict[str, Any]] | None = None


class ChineseAnchorBlock(BaseModel):
    block_id: str
    label_zh: str
    label_ivs: str
    label_en: str | None = None
    row: int = Field(..., ge=0, le=3)
    col: int = Field(..., ge=0, le=3)
    icon_item_id: str | None = None
    color: str | None = None
    i18n: dict[str, dict[str, Any]] | None = None


class ChineseActionOption(BaseModel):
    action_code: BodyActionCode
    label_zh: str
    label_ivs: str
    label_en: str | None = None
    icon_glyph: str = ""
    i18n: dict[str, dict[str, Any]] | None = None


class ChineseQuestPayload(BaseModel):
    mode: ChineseMode
    difficulty_tier: Literal[1, 2, 3, 4] = 1
    story_lines_zh: list[str]
    story_lines_ivs: list[str]
    story_lines_en: list[str] = Field(default_factory=list)
    question_zh: str
    question_ivs: str
    question_en: str = ""
    scene_item_id: str | None = None
    clue_label_zh: str = ""
    clue_label_en: str = ""
    evidence_zh: str = ""
    evidence_ivs: str = ""
    evidence_en: str = ""
    prompt_cue: LocalizedRichCue
    closure_cue: LocalizedRichCue
    grid_rows: int = Field(2, ge=1, le=3)
    grid_cols: int = Field(3, ge=2, le=3)
    anchor_blocks: list[ChineseAnchorBlock] = Field(default_factory=list)
    blocks: list[ChineseBlockItem] = Field(default_factory=list)
    expected_placements: dict[str, list[int]] = Field(default_factory=dict)
    expected_order: list[str] = Field(default_factory=list)
    expected_ids: list[str] = Field(default_factory=list)
    expected_action: BodyActionCode | None = None
    action_options: list[ChineseActionOption] = Field(default_factory=list)
    i18n: dict[str, dict[str, Any]] | None = None


class ChineseVariant(BaseModel):
    variant_id: str
    pool_id: str
    active: bool = True
    canonical_signature: tuple[str, list[str]]
    story_panels: list[StoryPanel] = Field(default_factory=list)
    payload: ChineseQuestPayload


class VisionActionResponse(BaseModel):
    ml_available: bool = False
    gesture_available: bool = False
    detected_action: BodyActionCode | None = None
    matched: bool = False
    progress: float = Field(0.0, ge=0.0, le=1.0)
    feedback_zh: str = ""
    feedback_code: str | None = None


class RuleFeedbackCue(BaseModel):
    rule_id: str
    rule_badge_id: str
    cue: LocalizedRichCue


class TowerHanoiPayload(BaseModel):
    disk_count: Literal[2, 3, 4]
    start_peg: Literal[0, 1, 2]
    goal_peg: Literal[0, 1, 2]
    initial_pegs: list[list[int]]
    optimal_steps: int = Field(..., ge=1)
    milestone_thresholds: list[dict[str, Any]] = Field(default_factory=list)
    rule_badge_ids: list[str] = Field(default_factory=list)
    rule_check_templates: list[dict[str, Any]] = Field(default_factory=list)
    onboarding_cues: list[LocalizedRichCue] = Field(default_factory=list)
    i18n: dict[str, dict[str, Any]] | None = None


class RuleGridPayload(BaseModel):
    grid_size: Literal[3, 4, 5, 6]
    subgrid_shape: tuple[int, int] | None = None
    focus_mode: Literal["none", "zone_zoom"] = "none"
    symbol_set: list[str]
    given_cells: list[dict[str, Any]] = Field(default_factory=list)
    blocked_cells: list[dict[str, int]] = Field(default_factory=list)
    solution_grid: list[list[str | None]]
    optimal_steps: int = Field(..., ge=1)
    rule_badge_ids: list[str] = Field(default_factory=list)
    rule_check_templates: list[dict[str, Any]] = Field(default_factory=list)
    onboarding_cues: list[LocalizedRichCue] = Field(default_factory=list)
    i18n: dict[str, dict[str, Any]] | None = None


class MathPathNode(BaseModel):
    node_id: str
    op: Literal["add", "sub", "mul", "div"]
    operand: int = Field(..., ge=1)
    label: str
    i18n: dict[str, dict[str, Any]] | None = None


class MathPathPayload(BaseModel):
    start_value: int = Field(..., ge=0)
    boss_target: int = Field(..., ge=1)
    layers: list[list[MathPathNode]]
    optimal_steps: int = Field(..., ge=2, le=3)
    rule_badge_ids: list[str] = Field(default_factory=list)
    rule_check_templates: list[dict[str, Any]] = Field(default_factory=list)
    onboarding_cues: list[LocalizedRichCue] = Field(default_factory=list)
    i18n: dict[str, dict[str, Any]] | None = None


class ChapterSpec(BaseModel):
    chapter_index: int = Field(..., ge=1)
    title_zh: str
    title_ivs: str
    title_en: str | None = None
    biome_id: str
    i18n: dict[str, dict[str, Any]] | None = None


class VariantPool(BaseModel):
    pool_id: str
    interaction_type: InteractionType
    concept_id: str
    variants: list[dict[str, Any]]


class ConceptContract(BaseModel):
    concept_id: str
    min_pool_k: int = Field(4, ge=1)
    allow_carry: bool = True
    allow_borrow: bool = True
    max_sum: int = Field(20, ge=1)


class ChallengeSlot(BaseModel):
    slot_id: str
    stage_id: str
    slot_kind: SlotKind
    subject_id: str
    concept_id: str
    interaction_type: InteractionType
    pool_ref: str
    recharge_pool_ref: str | None = None
    boss_damage_weight: int = Field(1, ge=0)


class StageSpec(BaseModel):
    stage_id: str
    order: int = Field(..., ge=1)
    title_zh: str
    title_ivs: str
    title_en: str | None = None
    biome_id: str
    dispatch_beat_id: str
    unlock_after_stage_id: str | None = None
    boss_id: str | None = None
    chapter: int | None = None
    stage_track: StageTrack = "core"
    onboarding_demo_id: str | None = None
    reward_part_ids: list[str]
    slots: list[ChallengeSlot]
    i18n: dict[str, dict[str, Any]] | None = None


class CurriculumGraph(BaseModel):
    schema_version: str
    chapters: list[ChapterSpec] = Field(default_factory=list)
    stages: list[StageSpec]


class ContentPackManifest(BaseModel):
    content_schema_version: str
    pack_version: str
    font_file: str
    font_sha256: str
    font_source: FontSource
    ivs_verified: bool
    base_codepoints: list[int]
    ivs_pairs: list[tuple[int, int]]
    files_sha256: dict[str, str]
    created_at: str


class AvatarAnchor(BaseModel):
    cx: float = Field(0.50, ge=0.0, le=1.0)
    cy: float = Field(0.48, ge=0.0, le=1.0)
    scale: float = Field(1.0, ge=0.6, le=1.5)
    rot_deg: float = Field(0.0, ge=-20.0, le=20.0)


class AvatarPartSpec(BaseModel):
    part_id: str
    layer: LayerName
    name_zh: str
    name_ivs: str
    name_en: str | None = None
    asset_path: str
    unlock_stage_id: str | None = None
    unlock_source: UnlockSource = "stage"
    star_cost: int | None = None
    rarity: PartRarity = "common"
    i18n: dict[str, dict[str, Any]] | None = None


class DailyMissionItem(BaseModel):
    mission_id: str
    kind: Literal["explore_new", "animal_helper_review", "earn_stars"]
    title_zh: str
    title_ivs: str
    title_en: str | None = None
    target_count: int = Field(..., ge=1)
    current_count: int = Field(0, ge=0)
    completed: bool = False
    target_stage_id: str | None = None
    i18n: dict[str, dict[str, Any]] | None = None


class DailyMissionsSnapshot(BaseModel):
    local_date: str
    missions: list[DailyMissionItem]
    completed_count: int = Field(0, ge=0, le=3)
    gift_earned: bool = False
    gift_claimed: bool = False


class DailyGiftClaimResponse(BaseModel):
    claimed_part_id: str | None = None
    claimed_date: str | None = None
    already_claimed: bool = False
    already_collected_all: bool = False
    remaining_unclaimed_gifts: int = Field(0, ge=0)
    unlocked_parts: list[str] = Field(default_factory=list)
    reward_days_completed: int = Field(0, ge=0)


class ParentDailyMissionItem(BaseModel):
    mission_id: str
    kind: Literal["explore_new", "animal_helper_review", "earn_stars"]
    title_zh: str
    title_en: str | None = None
    target_count: int = Field(..., ge=1)
    current_count: int = Field(0, ge=0)
    completed: bool = False
    target_stage_id: str | None = None
    reason_code: MissionReasonCode | None = None
    i18n: dict[str, dict[str, Any]] | None = None


class ParentDailyMissionSummary(BaseModel):
    local_date: str
    missions: list[ParentDailyMissionItem]
    completed_count: int = Field(0, ge=0, le=3)
    gift_earned: bool = False
    gift_claimed: bool = False
    reward_days_completed: int = Field(0, ge=0)
    unclaimed_gift_count: int = Field(0, ge=0)


class OutfitSlot(BaseModel):
    slot_index: int = Field(..., ge=1, le=3)
    label: str
    partner_id: str
    equipped_parts: dict[str, str] = Field(default_factory=dict)
    updated_at: int = 0


class OutfitSaveRequest(BaseModel):
    label: str = Field(..., min_length=1, max_length=40)
    partner_id: str = Field(..., min_length=1, max_length=64)
    equipped_parts: dict[str, str] = Field(default_factory=dict)
    source: Literal["gear_locker", "reward_equip"] = "gear_locker"


class SecretBasePlacedItem(BaseModel):
    part_id: str = Field(..., min_length=1, max_length=64)
    slot_index: int = Field(..., ge=0, le=4)


class SecretBaseUpdateRequest(BaseModel):
    scene_bg_part_id: str | None = None
    placed_items: list[SecretBasePlacedItem] = Field(default_factory=list, max_length=5)


class SecretBaseState(BaseModel):
    scene_bg_part_id: str | None = None
    placed_items: list[SecretBasePlacedItem] = Field(default_factory=list)
    updated_at: int = 0


class MissionDispatchBeat(BaseModel):
    beat_id: str
    stage_id: str
    partner_id: str
    dispatch_cue: LocalizedRichCue
    victory_cue: LocalizedRichCue
    i18n: dict[str, dict[str, Any]] | None = None


class CharacterNameOverride(BaseModel):
    display_name: str
    zh_ivs: str | None = None
    display_name_en: str | None = None
    i18n: dict[str, dict[str, str]] | dict[str, str] | None = None


class LocalNameOverrides(BaseModel):
    characters: dict[str, CharacterNameOverride] = Field(default_factory=dict)
    hq_name: str | None = None
    hq_name_en: str | None = None
    hq_name_i18n: dict[str, str] | None = None


class WorldRegistry(BaseModel):
    characters: list[dict[str, Any]] | dict[str, Any]
    vehicles: list[dict[str, Any]] | dict[str, Any]
    bosses: list[dict[str, Any]] | dict[str, Any]
    biomes: list[dict[str, Any]] | dict[str, Any]
    sfx: list[dict[str, Any]] | dict[str, Any]
    mission_dispatch: list[MissionDispatchBeat] | dict[str, MissionDispatchBeat]
    avatar_parts: list[AvatarPartSpec] | dict[str, AvatarPartSpec]


# ---------------------------------------------------------------------------
# REST API Request / Response Schemas (SPEC.md §4.2 & §4.3)
# ---------------------------------------------------------------------------
class HealthResponse(BaseModel):
    core_ready: bool
    vision_ready: bool
    active_pack_version: str | None = None
    font_source: FontSource | None = None
    ivs_verified: bool = False
    tls_cert_days_remaining: int | None = None


class PairDeviceRequest(BaseModel):
    pair_code: str = Field(..., min_length=4, max_length=16)
    ua_family: str = Field(..., min_length=1, max_length=128)


class PairDeviceResponse(BaseModel):
    device_id: str
    paired: bool = True
    ua_family: str


class ProfileSummary(BaseModel):
    profile_id: str
    display_name: str
    theme_color: str
    partner_id: str
    avatar_style: AvatarStyle
    avatar_url: str | None = None
    avatar_anchor: AvatarAnchor | None = None
    status: ProfileStatus
    rest_remaining_sec: int = Field(0, ge=0)
    unlocked_parts: list[str] = Field(default_factory=list)
    equipped_parts: EquippedPartsMap = Field(default_factory=dict)
    show_zhuyin: bool = True
    zh_speech_mode: Literal["off", "on_tap", "auto"] = "off"
    ui_language: str | None = None
    voice_locale: str | None = None


class ProfilesResponse(BaseModel):
    profiles: list[ProfileSummary]


class FaceScanResponse(BaseModel):
    decision: FaceScanDecision
    matched_profile_id: str | None = None
    top1_cosine: float = 0.0
    margin: float = 0.0
    faces_count: int = 0
    baseline_yaw: float | None = None
    baseline_pitch: float | None = None
    luma: float = 0.0


class QuotaSnapshot(BaseModel):
    active_remaining_sec: int = Field(..., ge=0)
    turn_remaining_sec: int = Field(..., ge=0)
    wall_remaining_sec: int = Field(..., ge=0)
    ledger_status: LedgerStatus
    rest_remaining_sec: int = Field(0, ge=0)
    locker_visits_this_turn: int = Field(0, ge=0)


class SessionStartRequest(BaseModel):
    profile_id: str
    login_method: Literal["face_scan", "fallback_tap"]
    baseline_yaw: float | None = None
    baseline_pitch: float | None = None


class SessionStartResponse(BaseModel):
    session_id: str
    ui_phase: UIStatus
    checkpoint: dict[str, Any] | None = None
    stage_manifest: dict[str, Any]
    world_manifest: dict[str, Any]
    quota: QuotaSnapshot
    display_prefs: dict[str, Any] = Field(default_factory=dict)
    daily_missions: DailyMissionsSnapshot | None = None
    unclaimed_gift_count: int = 0
    total_stars: int = 0
    retroactive_star_unlocks: list[str] = Field(default_factory=list)
    reward_days_completed: int = 0
    sfx_enabled: bool = True
    outfits: list[OutfitSlot] = Field(default_factory=list)
    secret_base: SecretBaseState | None = None


class SessionEndResponse(BaseModel):
    session_id: str
    status: Literal["ended"] = "ended"


class HeartbeatRequest(BaseModel):
    last_touch_age_sec: float = Field(..., ge=0.0)
    client_state: str = "active"


class HeartbeatResponse(BaseModel):
    active_remaining_sec: int = Field(..., ge=0)
    turn_remaining_sec: int = Field(..., ge=0)
    wall_remaining_sec: int = Field(..., ge=0)
    ui_phase: UIStatus
    ledger_status: LedgerStatus
    nudge_ready: bool = False
    rest_remaining_sec: int = Field(0, ge=0)


class LockerStatusResponse(BaseModel):
    locker_visits_this_turn: int = Field(..., ge=0)
    locker_remaining_sec: int = Field(..., ge=0)
    active: bool


class EncounterStartRequest(BaseModel):
    stage_id: str
    resume: bool = True


class EncounterStartResponse(BaseModel):
    checkpoint: dict[str, Any]
    variant: dict[str, Any]
    ui_phase: UIStatus = "ENCOUNTER"


class ClosureSpec(BaseModel):
    mode: Literal[
        "merge_demo",
        "take_demo",
        "compare_demo",
        "group_demo",
        "share_demo",
        "clock_demo",
        "coin_demo",
        "ruler_demo",
        "fraction_demo",
        "english_demo",
        "chinese_demo",
    ]
    highlight_groups: list[int]
    duration_ms: int = Field(2000, ge=0)


class EncounterAttemptRequest(BaseModel):
    attempt_id: str
    turn_seq: int = Field(..., ge=0)
    stage_id: str
    slot_id: str
    variant_id: str
    lock_step: Literal[1, 2] | None = None
    expected_step_seq: int | None = Field(None, ge=0)
    answer_payload: dict[str, Any] | str | int
    latency_ms: int = Field(..., ge=0)


class EncounterAttemptResponse(BaseModel):
    is_correct: bool
    boss_hp_current: int = Field(0, ge=0)
    boss_hp_max: int = Field(0, ge=0)
    recharge_charges: int = Field(0, ge=0)
    scaffold_level: Literal["L0", "L2", "guided_completion", "guided_step"] = "L0"
    closure_spec: ClosureSpec | None = None
    next_variant: dict[str, Any] | None = None
    stage_cleared: bool = False
    newly_unlocked_parts: list[str] = Field(default_factory=list)
    ui_phase: UIStatus = "ENCOUNTER"
    stars: int = Field(0, ge=0, le=3)
    ledger_status: LedgerStatus | None = None
    rest_remaining_sec: int = Field(0, ge=0)
    step_status: PuzzleStepStatus | None = None
    board_state: dict[str, Any] | None = None
    board_step_seq: int | None = None
    client_sync_needed: bool = False
    violated_rule_id: str | None = None
    conflict_targets: list[dict[str, Any]] = Field(default_factory=list)
    rule_explanation_cue: dict[str, Any] | None = None
    rule_check_prompt: dict[str, Any] | None = None
    hint_spec: dict[str, Any] | None = None
    board_solvable: bool | None = None
    daily_missions: DailyMissionsSnapshot | None = None
    newly_unlocked_star_parts: list[str] = Field(default_factory=list)
    daily_gift_ready: bool = False
    unclaimed_gift_count: int = 0
    reward_days_completed: int = 0


class EquipmentUpdateRequest(BaseModel):
    equipped_parts: EquippedPartsMap
    source: Literal["reward_equip", "gear_locker", "daily_gift"]


class EquipmentUpdateResponse(BaseModel):
    profile_id: str
    equipped_parts: EquippedPartsMap


class VisionFrameResponse(BaseModel):
    ml_available: bool
    attention_state: AttentionState
    retry_after_sec: int | None = None


class TelemetryEventIn(BaseModel):
    event_uuid: str
    ts_ms: int
    profile_id: str | None = None
    stage_id: str | None = None
    slot_id: str | None = None
    variant_id: str | None = None
    event_type: TelemetryEventType
    payload: dict[str, Any]


class TelemetryBatchRequest(BaseModel):
    events: list[TelemetryEventIn]


class TelemetryBatchResponse(BaseModel):
    accepted: int = Field(..., ge=0)


class ParentLoginRequest(BaseModel):
    pin: str = Field(..., min_length=4, max_length=32)


class ParentLoginResponse(BaseModel):
    authenticated: bool = True
    expires_in_sec: int = 900


class PairCodeResponse(BaseModel):
    pair_code: str
    expires_in_sec: int = 300


class UnlockTodayRequest(BaseModel):
    profile_id: str
    extra_active_seconds: int = Field(600, ge=60, le=3600)
    reset_cooldown: bool = True


class ParentSettingsResponse(BaseModel):
    settings: dict[str, Any]


class ParentSettingsUpdate(BaseModel):
    vision_enabled: bool | None = None
    turn_soft_cap_seconds: int | None = Field(None, ge=300, le=1800)
    turn_cooldown_seconds: int | None = Field(None, ge=60, le=1800)
    single_child_rest_seconds: int | None = Field(None, ge=60, le=600)
    daily_active_quota_seconds: int | None = Field(None, ge=300, le=7200)
    daily_wall_cap_seconds: int | None = Field(None, ge=600, le=10800)
    calibration_mode: bool | None = None
    unlock_today: UnlockTodayRequest | None = None
    timezone: str | None = None
    sface_top1_threshold: float | None = Field(None, ge=0.1, le=0.95)
    sface_margin_threshold: float | None = Field(None, ge=0.0, le=0.5)
    telemetry_ttl_days: int | None = Field(None, ge=7, le=365)
    show_zhuyin: bool | None = None
    zh_speech_mode: Literal["off", "on_tap", "auto"] | None = None
    ui_language: str | None = None
    voice_locale: str | None = None
    sfx_enabled: bool | None = None


class StageProgressSummary(BaseModel):
    stage_id: str
    order: int
    title_zh: str
    title_en: str | None = None
    status: Literal["locked", "available", "in_progress", "cleared"]
    stars: int = Field(0, ge=0, le=3)
    independent_rate: float = Field(0.0, ge=0.0, le=1.0)
    stage_track: StageTrack = "core"
    i18n: dict[str, dict[str, Any]] | None = None


class ChapterDiagnostics(BaseModel):
    chapter_index: int = Field(..., ge=1)
    title_zh: str
    title_en: str | None = None
    stages_total: int = Field(0, ge=0)
    stages_cleared: int = Field(0, ge=0)
    stars_earned: int = Field(0, ge=0)
    stars_max: int = Field(0, ge=0)
    mean_independent_rate: float = Field(0.0, ge=0.0, le=1.0)
    stages: list[StageProgressSummary] = Field(default_factory=list)
    i18n: dict[str, dict[str, Any]] | None = None


class ReasoningDiagnostics(BaseModel):
    total_violations: int = 0
    violation_by_rule: dict[str, int] = Field(default_factory=dict)
    rule_check_total: int = 0
    rule_check_first_try_correct: int = 0
    rule_check_accuracy: float = 0.0
    loop_rescue_count: int = 0
    dead_end_count: int = 0


ZhSpeechMode = Literal["off", "on_tap", "auto"]
ZhuyinOverride = Literal["inherit", "on", "off"]
ZhSpeechOverride = Literal["inherit", "off", "on_tap", "auto"]


class ProfileCreateRequest(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=24)
    theme_color: str = Field("#3B82F6", pattern=r"^#[0-9A-Fa-f]{6}$")
    partner_id: str = Field(..., min_length=1, max_length=64)
    profile_id: str | None = Field(None, pattern=r"^[a-z0-9][a-z0-9_-]{1,31}$")
    show_zhuyin_override: ZhuyinOverride = "inherit"
    zh_speech_mode_override: ZhSpeechOverride = "inherit"
    ui_language_override: str | None = None
    voice_locale_override: str | None = None


class ProfileUpdateRequest(BaseModel):
    display_name: str | None = Field(None, min_length=1, max_length=24)
    theme_color: str | None = Field(None, pattern=r"^#[0-9A-Fa-f]{6}$")
    partner_id: str | None = Field(None, min_length=1, max_length=64)
    is_active: bool | None = None
    sort_order: int | None = Field(None, ge=0, le=999)
    show_zhuyin_override: ZhuyinOverride | None = None
    zh_speech_mode_override: ZhSpeechOverride | None = None
    ui_language_override: str | None = None
    voice_locale_override: str | None = None


class ProfileManageResponse(BaseModel):
    profile_id: str
    display_name: str
    theme_color: str
    partner_id: str
    is_active: bool = True
    sort_order: int = 0
    show_zhuyin_override: ZhuyinOverride = "inherit"
    zh_speech_mode_override: ZhSpeechOverride = "inherit"
    ui_language_override: str = "inherit"
    voice_locale_override: str = "inherit"


ExpressionLabel = Literal["FOCUSED", "HAPPY", "PUZZLED", "DISCOURAGED", "NEUTRAL"]
CalibratableExpressionLabel = Literal["FOCUSED", "HAPPY", "PUZZLED", "DISCOURAGED"]


class ExpressionEnrollResponse(BaseModel):
    profile_id: str
    sample_id: str
    label: CalibratableExpressionLabel
    label_count: int = Field(..., ge=0)
    counts_by_label: dict[str, int] = Field(default_factory=dict)


class StageExpressionHotspot(BaseModel):
    stage_id: str
    title_zh: str
    title_en: str | None = None
    puzzled_count: int = 0
    discouraged_count: int = 0
    total_samples: int = 0
    i18n: dict[str, dict[str, Any]] | None = None


class ExpressionDiagnostics(BaseModel):
    total_samples: int = 0
    calibrated_counts: dict[str, int] = Field(default_factory=dict)
    distribution: dict[str, float] = Field(default_factory=dict)
    top_challenging_stages: list[StageExpressionHotspot] = Field(default_factory=list)


class TwinDiagnostics(BaseModel):
    profile_id: str
    display_name: str
    theme_color: str = "#3B82F6"
    is_active: bool = True
    sort_order: int = 0
    show_zhuyin_override: ZhuyinOverride = "inherit"
    zh_speech_mode_override: ZhSpeechOverride = "inherit"
    ui_language_override: str = "inherit"
    voice_locale_override: str = "inherit"
    lock1_first_attempt_rate: float
    lock2_mean_sec: float
    lock2_median_sec: float
    attention_score: float
    attention_breakdown: dict[str, float]
    rapid_tap_burst_count: int
    position_bias_count: int
    face_scan_audit: dict[str, Any]
    quota: dict[str, Any]
    chapter_progress: list[ChapterDiagnostics] = Field(default_factory=list)
    reasoning_diagnostics: ReasoningDiagnostics = Field(default_factory=ReasoningDiagnostics)
    expression_diagnostics: ExpressionDiagnostics = Field(default_factory=ExpressionDiagnostics)
    partner_id: str = "patrol_blue"
    avatar_style: AvatarStyle = "default_partner"
    avatar_url: str | None = None
    avatar_anchor: AvatarAnchor | None = None
    daily_missions_summary: ParentDailyMissionSummary | None = None


class ParentOverviewResponse(BaseModel):
    twins: list[TwinDiagnostics]
    system_health: dict[str, Any]
    available_partners: dict[str, Any] = Field(default_factory=dict)
    archived_profiles: list[ProfileManageResponse] = Field(default_factory=list)
    rewards_copy: dict[str, Any] = Field(default_factory=dict)


class PartnerUpdateRequest(BaseModel):
    partner_id: str = Field(..., min_length=1, max_length=64)


class PartnerUpdateResponse(BaseModel):
    profile_id: str
    partner_id: str
    theme_color: str


class AvatarAutoAnchorResponse(BaseModel):
    detected: bool
    anchor: AvatarAnchor


class EnrollResponse(BaseModel):
    profile_id: str
    embedding_id: str
    total_embeddings: int = Field(..., ge=0)
    lighting_tag: str


class AvatarUploadResponse(BaseModel):
    profile_id: str
    avatar_style: AvatarStyle
    avatar_url: str
    anchor: AvatarAnchor
