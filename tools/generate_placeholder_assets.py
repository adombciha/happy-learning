"""Generate uniform cute storybook placeholder SVGs and minimal WAV SFX in world_registry/assets/.

Pure stdlib implementation so it runs in both M1 dev and CI without optional dependencies.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import wave
from pathlib import Path
from typing import Any

DEFAULT_WORLD_DIR = Path("world_registry")


def _cat_svg(
    *,
    name: str,
    fur_color: str,
    accent_color: str,
    ear_inner: str = "#FBCFE8",
    hat_color: str | None = None,
    badge_text: str = "★",
) -> str:
    """Return a 512x512 cute Q-version storybook cat SVG."""
    hat_svg = ""
    if hat_color:
        hat_svg = (
            f'<path d="M168 148 Q256 84 344 148 L360 170 Q256 154 152 170 Z" '
            f'fill="{hat_color}" stroke="#334155" stroke-width="6" stroke-linejoin="round"/>'
            f'<circle cx="256" cy="134" r="16" fill="#FEF08A" stroke="#334155" stroke-width="4"/>'
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" '
        f'width="512" height="512" role="img" aria-label="{name}">\n'
        '  <rect width="512" height="512" rx="48" fill="#FFF9EE"/>\n'
        f'  <circle cx="256" cy="272" r="184" fill="{accent_color}" opacity="0.16"/>\n'
        "  <!-- Cat ears -->\n"
        f'  <path d="M148 212 L134 106 L224 166 Z" fill="{fur_color}" '
        'stroke="#334155" stroke-width="8" stroke-linejoin="round"/>\n'
        f'  <path d="M156 194 L148 128 L204 168 Z" fill="{ear_inner}"/>\n'
        f'  <path d="M364 212 L378 106 L288 166 Z" fill="{fur_color}" '
        'stroke="#334155" stroke-width="8" stroke-linejoin="round"/>\n'
        f'  <path d="M356 194 L364 128 L308 168 Z" fill="{ear_inner}"/>\n'
        "  <!-- Body / collar -->\n"
        f'  <path d="M154 446 Q168 352 256 352 Q344 352 358 446 Z" fill="{accent_color}" '
        'stroke="#334155" stroke-width="8" stroke-linejoin="round"/>\n'
        '  <circle cx="256" cy="396" r="26" fill="#FEF08A" stroke="#334155" stroke-width="5"/>\n'
        '  <text x="256" y="405" text-anchor="middle" font-size="24" '
        f'font-weight="bold" fill="#334155">{badge_text}</text>\n'
        "  <!-- Head -->\n"
        f'  <ellipse cx="256" cy="248" rx="122" ry="104" fill="{fur_color}" '
        'stroke="#334155" stroke-width="8"/>\n'
        "  <!-- Eyes & rosy cheeks -->\n"
        '  <circle cx="212" cy="238" r="16" fill="#1E293B"/>\n'
        '  <circle cx="207" cy="233" r="5" fill="#FFFFFF"/>\n'
        '  <circle cx="300" cy="238" r="16" fill="#1E293B"/>\n'
        '  <circle cx="295" cy="233" r="5" fill="#FFFFFF"/>\n'
        '  <ellipse cx="182" cy="264" rx="18" ry="10" fill="#FDA4AF" opacity="0.7"/>\n'
        '  <ellipse cx="330" cy="264" rx="18" ry="10" fill="#FDA4AF" opacity="0.7"/>\n'
        "  <!-- Nose & smile -->\n"
        '  <polygon points="248,256 264,256 256,266" fill="#FB7185"/>\n'
        '  <path d="M236 276 Q246 288 256 274 Q266 288 276 276" fill="none" '
        'stroke="#334155" stroke-width="5" stroke-linecap="round"/>\n'
        "  <!-- Whiskers -->\n"
        '  <path d="M132 246 L176 252 M130 268 L176 266 M380 246 L336 252 '
        'M382 268 L336 266" stroke="#334155" stroke-width="5" stroke-linecap="round"/>\n'
        f"  {hat_svg}\n"
        "</svg>\n"
    )


def _red_panda_svg(
    *,
    name: str,
    accent_color: str = "#D95D39",
) -> str:
    """Return a 512x512 cute Q-version storybook red panda SVG."""
    fur = "#D95D39"
    ear_outer = "#C85A32"
    dark_choc = "#5C2818"
    cream = "#FFF5E6"
    brow = "#FFFDF9"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" '
        f'width="512" height="512" role="img" aria-label="{name}">\n'
        '  <rect width="512" height="512" rx="48" fill="#FFF9EE"/>\n'
        f'  <circle cx="256" cy="272" r="184" fill="{accent_color}" opacity="0.14"/>\n'
        "  <!-- Fluffy ringed tail -->\n"
        f'  <path d="M326 410 Q432 386 446 286 Q456 226 412 222 Q376 220 374 274 '
        f'Q370 332 316 356 Z" fill="{fur}" stroke="#334155" stroke-width="8" '
        'stroke-linejoin="round"/>\n'
        f'  <path d="M372 328 Q402 320 426 334 Q420 356 396 368 Q372 356 362 346 Z" '
        f'fill="{cream}" opacity="0.92"/>\n'
        f'  <path d="M378 278 Q408 266 442 280 Q440 302 414 314 Q388 302 376 294 Z" '
        f'fill="{cream}" opacity="0.92"/>\n'
        f'  <path d="M388 232 Q414 218 438 236 Q430 256 408 262 Q388 252 382 246 Z" '
        f'fill="{dark_choc}" opacity="0.88"/>\n'
        "  <!-- Round ears with cream rims -->\n"
        f'  <circle cx="164" cy="148" r="46" fill="{dark_choc}" '
        'stroke="#334155" stroke-width="8"/>\n'
        f'  <circle cx="166" cy="150" r="34" fill="{ear_outer}"/>\n'
        f'  <circle cx="168" cy="154" r="24" fill="{cream}"/>\n'
        f'  <circle cx="348" cy="148" r="46" fill="{dark_choc}" '
        'stroke="#334155" stroke-width="8"/>\n'
        f'  <circle cx="346" cy="150" r="34" fill="{ear_outer}"/>\n'
        f'  <circle cx="344" cy="154" r="24" fill="{cream}"/>\n'
        "  <!-- Body / collar -->\n"
        f'  <path d="M154 446 Q168 352 256 352 Q344 352 358 446 Z" fill="{accent_color}" '
        'stroke="#334155" stroke-width="8" stroke-linejoin="round"/>\n'
        '  <circle cx="256" cy="396" r="26" fill="#FEF08A" stroke="#334155" stroke-width="5"/>\n'
        '  <polygon points="256,378 262,390 275,392 265,401 268,414 256,407 '
        '244,414 247,401 237,392 250,390" fill="#F59E0B" stroke="#334155" stroke-width="2.5"/>\n'
        "  <!-- Fluffy head -->\n"
        f'  <ellipse cx="256" cy="248" rx="126" ry="104" fill="{fur}" '
        'stroke="#334155" stroke-width="8"/>\n'
        "  <!-- Fluffy cheek tufts -->\n"
        f'  <path d="M132 238 L108 260 L138 274 L120 296 L158 300 Z" fill="{cream}" '
        'stroke="#334155" stroke-width="6" stroke-linejoin="round"/>\n'
        f'  <path d="M380 238 L404 260 L374 274 L392 296 L354 300 Z" fill="{cream}" '
        'stroke="#334155" stroke-width="6" stroke-linejoin="round"/>\n'
        "  <!-- Creamy lower cheeks & muzzle -->\n"
        f'  <ellipse cx="186" cy="284" rx="46" ry="34" fill="{cream}"/>\n'
        f'  <ellipse cx="326" cy="284" rx="46" ry="34" fill="{cream}"/>\n'
        f'  <ellipse cx="256" cy="292" rx="58" ry="40" fill="{cream}"/>\n'
        "  <!-- Signature dark eye tear stripes -->\n"
        f'  <path d="M196 254 Q182 282 198 308 Q214 316 226 296 Q220 274 214 254 Z" '
        f'fill="{dark_choc}" opacity="0.88"/>\n'
        f'  <path d="M316 254 Q330 282 314 308 Q298 316 286 296 Q292 274 298 254 Z" '
        f'fill="{dark_choc}" opacity="0.88"/>\n'
        "  <!-- White eyebrow spots -->\n"
        f'  <ellipse cx="212" cy="198" rx="18" ry="10" transform="rotate(-14 212 198)" '
        f'fill="{brow}"/>\n'
        f'  <ellipse cx="300" cy="198" rx="18" ry="10" transform="rotate(14 300 198)" '
        f'fill="{brow}"/>\n'
        "  <!-- Sparkly eyes & rosy cheeks -->\n"
        '  <circle cx="210" cy="236" r="16" fill="#1E293B"/>\n'
        '  <circle cx="205" cy="230" r="5" fill="#FFFFFF"/>\n'
        '  <circle cx="302" cy="236" r="16" fill="#1E293B"/>\n'
        '  <circle cx="297" cy="230" r="5" fill="#FFFFFF"/>\n'
        '  <ellipse cx="166" cy="272" rx="16" ry="9" fill="#FDA4AF" opacity="0.65"/>\n'
        '  <ellipse cx="346" cy="272" rx="16" ry="9" fill="#FDA4AF" opacity="0.65"/>\n'
        "  <!-- Nose & warm smile -->\n"
        f'  <ellipse cx="256" cy="264" rx="13" ry="9" fill="{dark_choc}"/>\n'
        '  <ellipse cx="252" cy="261" rx="4" ry="2.2" fill="#FFFFFF" opacity="0.7"/>\n'
        '  <path d="M236 284 Q246 296 256 282 Q266 296 276 284" fill="none" '
        'stroke="#334155" stroke-width="5" stroke-linecap="round"/>\n'
        "</svg>\n"
    )


def _boss_svg(name: str, boss_id: str = "boss_litter_mech") -> str:
    palettes: dict[str, tuple[str, str, str, str]] = {
        "boss_litter_mech": ("#EEF2FF", "#C7D2FE", "#94A3B8", "#38BDF8"),
        "boss_noise_bot": ("#FFF7ED", "#FED7AA", "#FB923C", "#FACC15"),
        "boss_maze_drone": ("#F5F3FF", "#DDD6FE", "#8B5CF6", "#F472B6"),
        "boss_time_dragon_mech": ("#FEFCE8", "#FEF08A", "#F59E0B", "#EF4444"),
        "boss_leak_bot": ("#ECFEFF", "#A5F3FC", "#06B6D4", "#3B82F6"),
        "boss_coin_greed_mech": ("#FEF9C3", "#FDE047", "#D97706", "#FACC15"),
        "boss_stretch_mech": ("#ECFDF5", "#A7F3D0", "#10B981", "#F59E0B"),
        "boss_spiral_storm_mech": ("#F0F9FF", "#BAE6FD", "#0284C7", "#EC4899"),
        "boss_screen_static_mech": ("#EFF6FF", "#BFDBFE", "#3B82F6", "#A855F7"),
        "boss_prism_guardian_mech": ("#FDF4FF", "#F5D0FE", "#9333EA", "#F43F5E"),
        "boss_cascade_carry_mech": ("#ECFEFF", "#CFFAFE", "#0891B2", "#FACC15"),
        "boss_borrow_block_mech": ("#FFF7ED", "#FFEDD5", "#EA580C", "#38BDF8"),
        "boss_array_grid_mech": ("#FDF2F8", "#FCE7F3", "#DB2777", "#34D399"),
        "boss_twostep_gear_mech": ("#F0F9FF", "#E0F2FE", "#0369A1", "#F59E0B"),
        "boss_remainder_bot": ("#F0FDF4", "#DCFCE7", "#15803D", "#FB7185"),
        "boss_vault_counter_mech": ("#FEFCE8", "#FEF08A", "#CA8A04", "#3B82F6"),
        "boss_gauge_titan_mech": ("#ECFDF5", "#D1FAE5", "#047857", "#F97316"),
        "boss_chrono_gear_mech": ("#EEF2FF", "#E0E7FF", "#4338CA", "#F472B6"),
        "boss_fraction_mirror_mech": ("#FAF5FF", "#F3E8FF", "#7E22CE", "#22D3EE"),
        "boss_grand_aurora_mech": ("#FFFBEB", "#FDE68A", "#B45309", "#A855F7"),
    }
    bg, halo, chassis, gem = palettes.get(
        boss_id, ("#EEF2FF", "#C7D2FE", "#94A3B8", "#38BDF8")
    )
    extra = ""
    if boss_id == "boss_noise_bot":
        extra = (
            '<path d="M92 210 Q72 240 92 270 M420 210 Q440 240 420 270" '
            'fill="none" stroke="#EA580C" stroke-width="8" stroke-linecap="round"/>'
        )
    elif boss_id == "boss_maze_drone":
        extra = (
            '<ellipse cx="148" cy="112" rx="46" ry="12" fill="#E0E7FF" '
            'stroke="#334155" stroke-width="5"/>'
            '<ellipse cx="364" cy="112" rx="46" ry="12" fill="#E0E7FF" '
            'stroke="#334155" stroke-width="5"/>'
        )
    elif boss_id == "boss_time_dragon_mech":
        extra = (
            '<path d="M110 156 L58 106 L128 210 Z" fill="#FDE047" '
            'stroke="#334155" stroke-width="6"/>'
            '<path d="M402 156 L454 106 L384 210 Z" fill="#FDE047" '
            'stroke="#334155" stroke-width="6"/>'
        )
    elif boss_id == "boss_leak_bot":
        extra = (
            '<path d="M100 220 Q80 260 100 280 Q120 260 100 220 Z" fill="#38BDF8" '
            'stroke="#0284C7" stroke-width="5"/>'
            '<path d="M412 220 Q392 260 412 280 Q432 260 412 220 Z" fill="#38BDF8" '
            'stroke="#0284C7" stroke-width="5"/>'
        )
    elif boss_id == "boss_coin_greed_mech":
        extra = (
            '<circle cx="102" cy="196" r="26" fill="#FDE047" stroke="#92400E" stroke-width="6"/>'
            '<circle cx="410" cy="196" r="26" fill="#FDE047" stroke="#92400E" stroke-width="6"/>'
        )
    elif boss_id == "boss_stretch_mech":
        extra = (
            '<rect x="78" y="210" width="54" height="24" rx="8" fill="#FBBF24" '
            'stroke="#334155" stroke-width="5"/>'
            '<rect x="380" y="210" width="54" height="24" rx="8" fill="#FBBF24" '
            'stroke="#334155" stroke-width="5"/>'
        )
    elif boss_id == "boss_spiral_storm_mech":
        extra = (
            '<circle cx="102" cy="160" r="24" fill="none" stroke="#38BDF8" stroke-width="7"/>'
            '<circle cx="410" cy="160" r="24" fill="none" stroke="#38BDF8" stroke-width="7"/>'
        )
    elif boss_id == "boss_screen_static_mech":
        extra = (
            '<rect x="88" y="160" width="38" height="72" rx="10" fill="#93C5FD" '
            'stroke="#1E3A8A" stroke-width="5"/>'
            '<rect x="386" y="160" width="38" height="72" rx="10" fill="#93C5FD" '
            'stroke="#1E3A8A" stroke-width="5"/>'
        )
    elif boss_id == "boss_prism_guardian_mech":
        extra = (
            '<polygon points="104,132 134,200 74,200" fill="#F472B6" '
            'stroke="#334155" stroke-width="5"/>'
            '<polygon points="408,132 438,200 378,200" fill="#38BDF8" '
            'stroke="#334155" stroke-width="5"/>'
        )
    elif boss_id in {
        "boss_cascade_carry_mech",
        "boss_borrow_block_mech",
        "boss_vault_counter_mech",
    }:
        extra = (
            '<rect x="74" y="168" width="52" height="72" rx="12" fill="#FDE047" '
            'stroke="#334155" stroke-width="6"/>'
            '<rect x="386" y="168" width="52" height="72" rx="12" fill="#FDE047" '
            'stroke="#334155" stroke-width="6"/>'
        )
    elif boss_id in {"boss_array_grid_mech", "boss_twostep_gear_mech", "boss_chrono_gear_mech"}:
        extra = (
            '<circle cx="102" cy="184" r="30" fill="#FBCFE8" '
            'stroke="#334155" stroke-width="6"/>'
            '<circle cx="410" cy="184" r="30" fill="#BAE6FD" '
            'stroke="#334155" stroke-width="6"/>'
        )
    elif boss_id in {"boss_remainder_bot", "boss_gauge_titan_mech"}:
        extra = (
            '<polygon points="98,144 128,224 68,224" fill="#86EFAC" '
            'stroke="#334155" stroke-width="6"/>'
            '<polygon points="414,144 444,224 384,224" fill="#86EFAC" '
            'stroke="#334155" stroke-width="6"/>'
        )
    elif boss_id in {"boss_fraction_mirror_mech", "boss_grand_aurora_mech"}:
        extra = (
            '<path d="M98 140 L52 96 L124 218 Z" fill="#C084FC" '
            'stroke="#334155" stroke-width="6"/>'
            '<path d="M414 140 L460 96 L388 218 Z" fill="#38BDF8" '
            'stroke="#334155" stroke-width="6"/>'
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" '
        f'width="512" height="512" role="img" aria-label="{name}">\n'
        f'  <rect width="512" height="512" rx="48" fill="{bg}"/>\n'
        f'  <circle cx="256" cy="260" r="185" fill="{halo}" opacity="0.5"/>\n'
        f"  {extra}\n"
        "  <!-- Antenna -->\n"
        '  <line x1="256" y1="68" x2="256" y2="118" stroke="#334155" '
        'stroke-width="8" stroke-linecap="round"/>\n'
        '  <circle cx="256" cy="58" r="16" fill="#F43F5E" stroke="#334155" stroke-width="5"/>\n'
        "  <!-- Robot Chassis -->\n"
        f'  <rect x="132" y="122" width="248" height="220" rx="40" '
        f'fill="{chassis}" stroke="#334155" stroke-width="8"/>\n'
        '  <rect x="164" y="162" width="184" height="86" rx="22" fill="#1E293B"/>\n'
        '  <circle cx="212" cy="205" r="18" fill="#FBBF24"/>\n'
        '  <circle cx="300" cy="205" r="18" fill="#FBBF24"/>\n'
        '  <path d="M204 294 L224 282 L244 294 L264 282 L284 294 L304 282" '
        'fill="none" stroke="#334155" stroke-width="7" stroke-linecap="round" '
        'stroke-linejoin="round"/>\n'
        "  <!-- Armor shields -->\n"
        '  <rect x="104" y="348" width="304" height="88" rx="28" '
        'fill="#64748B" stroke="#334155" stroke-width="8"/>\n'
        f'  <circle cx="176" cy="392" r="16" fill="{gem}"/>\n'
        f'  <circle cx="256" cy="392" r="16" fill="{gem}"/>\n'
        f'  <circle cx="336" cy="392" r="16" fill="{gem}"/>\n'
        "</svg>\n"
    )


def _biome_svg(name: str, bg_color: str, accent_color: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" '
        f'width="512" height="512" role="img" aria-label="{name}">\n'
        f'  <rect width="512" height="512" rx="48" fill="{bg_color}"/>\n'
        '  <circle cx="404" cy="112" r="46" fill="#FDE047"/>\n'
        '  <ellipse cx="144" cy="118" rx="58" ry="26" fill="#FFFFFF" opacity="0.9"/>\n'
        '  <ellipse cx="182" cy="108" rx="42" ry="22" fill="#FFFFFF" opacity="0.9"/>\n'
        '  <path d="M0 360 Q140 290 270 350 Q395 400 512 330 L512 512 L0 512 Z" '
        f'fill="{accent_color}" opacity="0.28"/>\n'
        '  <path d="M0 410 Q180 355 340 405 Q435 430 512 395 L512 512 L0 512 Z" '
        f'fill="{accent_color}" opacity="0.55"/>\n'
        '  <circle cx="128" cy="350" r="48" fill="#86EFAC" stroke="#334155" stroke-width="6"/>\n'
        '  <rect x="118" y="378" width="20" height="46" rx="6" fill="#A16207"/>\n'
        "</svg>\n"
    )


def _vehicle_svg(name: str, body_color: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" '
        f'width="512" height="512" role="img" aria-label="{name}">\n'
        '  <rect width="512" height="512" rx="48" fill="#FFF9EE"/>\n'
        '  <path d="M96 310 L134 206 Q152 178 190 178 L322 178 Q360 178 380 210 '
        f'L416 310 Z" fill="{body_color}" stroke="#334155" stroke-width="8" '
        'stroke-linejoin="round"/>\n'
        '  <rect x="164" y="206" width="184" height="72" rx="18" '
        'fill="#E0F2FE" stroke="#334155" stroke-width="6"/>\n'
        f'  <rect x="76" y="294" width="360" height="68" rx="28" fill="{body_color}" '
        'stroke="#334155" stroke-width="8"/>\n'
        '  <circle cx="164" cy="368" r="42" fill="#334155"/>\n'
        '  <circle cx="164" cy="368" r="18" fill="#E2E8F0"/>\n'
        '  <circle cx="348" cy="368" r="42" fill="#334155"/>\n'
        '  <circle cx="348" cy="368" r="18" fill="#E2E8F0"/>\n'
        '  <circle cx="256" cy="156" r="18" fill="#FDE047" stroke="#334155" stroke-width="5"/>\n'
        "</svg>\n"
    )


_OUTLINE_DARK = "#4A3528"
_OUTLINE_SOFT = "#5C4033"

_STORYBOOK_PALETTES: tuple[tuple[str, str, str, str], ...] = (
    ("#FF9EBB", "#FFE4EE", "#FFF9EE", "#FDE047"),  # Blossom Pink & Cream
    ("#7DD3FC", "#E0F2FE", "#FFFDF7", "#FACC15"),  # Sky Blue & Sunbeam
    ("#86EFAC", "#DCFCE7", "#FFFBEB", "#FB923C"),  # Mint Leaf & Apricot
    ("#FCD34D", "#FEF3C7", "#FFFDF7", "#FB7185"),  # Honey Gold & Berry
    ("#C4B5FD", "#EDE9FE", "#FFF9EE", "#38BDF8"),  # Lavender & Mist
    ("#FDBA74", "#FFEDD5", "#FFFDF7", "#F472B6"),  # Peach & Rose
    ("#6EE7B7", "#D1FAE5", "#FFFBEB", "#F59E0B"),  # Seafoam & Buttercup
    ("#FCA5A5", "#FEE2E2", "#FFF9EE", "#FDE047"),  # Strawberry & Cream
    ("#93C5FD", "#DBEAFE", "#FFFDF7", "#F472B6"),  # Periwinkle & Petal
    ("#F9A8D4", "#FCE7F3", "#FFFBEB", "#34D399"),  # Cotton Candy & Mint
)


def _storybook_palette(part_id: str) -> tuple[str, str, str, str, int]:
    """Return deterministic warm pastel palette and archetype index for part_id."""
    digest = hashlib.sha256(part_id.encode("utf-8")).digest()
    idx = digest[0] % len(_STORYBOOK_PALETTES)
    if "_eng_" in part_id:
        idx = (digest[0] % 4) + 1
    elif "_zh_" in part_id:
        idx = (digest[0] % 4) * 2
    primary, light, cream, accent = _STORYBOOK_PALETTES[idx]
    arch = digest[1] % 8
    return primary, light, cream, accent, arch


def _storybook_headgear(
    part_id: str, primary: str, light: str, cream: str, accent: str, arch: int
) -> str:
    """Build 8 warm-outlined storybook headgear archetypes + 7 bespoke animal hoods."""
    o = _OUTLINE_DARK
    bespoke: dict[str, str] = {
        "hood_eagle_feather": (
            f'<g id="headgear">'
            f'<path d="M142 184 Q152 90 256 84 Q360 90 370 184 Q256 154 142 184 Z" '
            f'fill="#B47B48" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<path d="M172 166 Q256 106 340 166 Q256 146 172 166 Z" fill="#FFF7EB"/>'
            f'<path d="M322 98 Q364 60 384 96 Q356 122 326 114 Z" '
            f'fill="#7DD3FC" stroke="{o}" stroke-width="5" stroke-linejoin="round"/>'
            f'<polygon points="242,150 270,150 256,172" '
            f'fill="#FBBF24" stroke="{o}" stroke-width="5" stroke-linejoin="round"/>'
            f'<circle cx="212" cy="136" r="10" fill="{o}"/>'
            f'<circle cx="209" cy="133" r="3.5" fill="#FFFFFF"/>'
            f'<circle cx="300" cy="136" r="10" fill="{o}"/>'
            f'<circle cx="297" cy="133" r="3.5" fill="#FFFFFF"/>'
            f"</g>"
        ),
        "hood_panda_bamboo": (
            f'<g id="headgear">'
            f'<circle cx="164" cy="112" r="34" fill="#4A3528" stroke="{o}" stroke-width="7"/>'
            f'<circle cx="348" cy="112" r="34" fill="#4A3528" stroke="{o}" stroke-width="7"/>'
            f'<path d="M146 184 Q162 96 256 96 Q350 96 366 184 Q256 158 146 184 Z" '
            f'fill="#FFFDF7" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<ellipse cx="214" cy="138" rx="18" ry="13" transform="rotate(-14 214 138)" '
            f'fill="#4A3528"/>'
            f'<ellipse cx="298" cy="138" rx="18" ry="13" transform="rotate(14 298 138)" '
            f'fill="#4A3528"/>'
            f'<path d="M312 110 Q346 84 358 106 Q336 126 312 110 Z" '
            f'fill="#4ADE80" stroke="{o}" stroke-width="4" stroke-linejoin="round"/>'
            f"</g>"
        ),
        "hood_sheep_fluffy": (
            f'<g id="headgear">'
            f'<ellipse cx="144" cy="160" rx="28" ry="14" transform="rotate(-24 144 160)" '
            f'fill="#FDBA74" stroke="{o}" stroke-width="6"/>'
            f'<ellipse cx="368" cy="160" rx="28" ry="14" transform="rotate(24 368 160)" '
            f'fill="#FDBA74" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="182" cy="144" r="36" fill="#FFFDF7" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="222" cy="116" r="40" fill="#FFFDF7" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="290" cy="116" r="40" fill="#FFFDF7" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="330" cy="144" r="36" fill="#FFFDF7" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="256" cy="110" r="42" fill="#FFFDF7" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="256" cy="140" r="34" fill="#FFFDF7"/>'
            f'<ellipse cx="256" cy="150" rx="18" ry="8" fill="#FBCFE8" opacity="0.8"/>'
            f"</g>"
        ),
        "hood_polar_bear_snow": (
            f'<g id="headgear">'
            f'<circle cx="166" cy="114" r="30" fill="#F8FAFC" stroke="{o}" stroke-width="7"/>'
            f'<circle cx="166" cy="114" r="14" fill="#BAE6FD"/>'
            f'<circle cx="346" cy="114" r="30" fill="#F8FAFC" stroke="{o}" stroke-width="7"/>'
            f'<circle cx="346" cy="114" r="14" fill="#BAE6FD"/>'
            f'<path d="M148 184 Q162 98 256 98 Q350 98 364 184 Q256 158 148 184 Z" '
            f'fill="#FFFFFF" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<path d="M150 174 Q256 150 362 174" fill="none" stroke="#7DD3FC" '
            f'stroke-width="14" stroke-linecap="round"/>'
            f'<circle cx="256" cy="134" r="12" fill="#BAE6FD" stroke="{o}" stroke-width="4"/>'
            f"</g>"
        ),
        "hood_penguin_ice": (
            f'<g id="headgear">'
            f'<path d="M148 184 Q160 88 256 88 Q352 88 364 184 Q256 156 148 184 Z" '
            f'fill="#64748B" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<path d="M178 168 Q214 114 256 142 Q298 114 334 168 Q256 148 178 168 Z" '
            f'fill="#FFFDF7"/>'
            f'<polygon points="242,146 270,146 256,164" fill="#FB923C" '
            f'stroke="{o}" stroke-width="4" stroke-linejoin="round"/>'
            f'<circle cx="218" cy="136" r="8" fill="{o}"/>'
            f'<circle cx="294" cy="136" r="8" fill="{o}"/>'
            f"</g>"
        ),
        "hood_black_bear_v": (
            f'<g id="headgear">'
            f'<circle cx="164" cy="112" r="30" fill="#57534E" stroke="{o}" stroke-width="7"/>'
            f'<circle cx="164" cy="112" r="14" fill="#FDBA74"/>'
            f'<circle cx="348" cy="112" r="30" fill="#57534E" stroke="{o}" stroke-width="7"/>'
            f'<circle cx="348" cy="112" r="14" fill="#FDBA74"/>'
            f'<path d="M148 184 Q164 96 256 96 Q348 96 364 184 Q256 156 148 184 Z" '
            f'fill="#57534E" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<path d="M226 138 L256 164 L286 138" fill="none" stroke="#FFFBEB" '
            f'stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>'
            f"</g>"
        ),
        "hood_reindeer_bell": (
            f'<g id="headgear">'
            f'<path d="M190 112 L168 58 M180 86 L154 78 M184 94 L198 70" '
            f'stroke="#8B5A2B" stroke-width="10" stroke-linecap="round"/>'
            f'<path d="M322 112 L344 58 M332 86 L358 78 M328 94 L314 70" '
            f'stroke="#8B5A2B" stroke-width="10" stroke-linecap="round"/>'
            f'<path d="M148 184 Q164 98 256 98 Q348 98 364 184 Q256 158 148 184 Z" '
            f'fill="#D99B66" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<circle cx="256" cy="154" r="16" fill="#FDE047" stroke="{o}" stroke-width="5"/>'
            f'<circle cx="256" cy="134" r="10" fill="#FB7185" stroke="{o}" stroke-width="4"/>'
            f"</g>"
        ),
    }
    if part_id in bespoke:
        return bespoke[part_id]

    if arch == 0:  # Cozy puffy beret with pom-pom
        return (
            f'<g id="headgear">'
            f'<ellipse cx="256" cy="146" rx="118" ry="46" fill="{primary}" '
            f'stroke="{o}" stroke-width="7"/>'
            f'<ellipse cx="236" cy="130" rx="64" ry="18" fill="{light}" opacity="0.55"/>'
            f'<circle cx="256" cy="96" r="18" fill="{accent}" stroke="{o}" stroke-width="5"/>'
            f'<path d="M150 164 Q256 146 362 164" fill="none" stroke="{o}" stroke-width="6"/>'
            f"</g>"
        )
    if arch == 1:  # Rounded storybook crown with pastel gems
        return (
            f'<g id="headgear">'
            f'<path d="M152 162 Q166 96 190 96 Q210 124 226 124 Q242 74 256 74 '
            f'Q270 74 286 124 Q302 124 322 96 Q346 96 360 162 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<rect x="148" y="156" width="216" height="24" rx="12" '
            f'fill="{accent}" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="256" cy="128" r="14" fill="{light}" stroke="{o}" stroke-width="4"/>'
            f'<circle cx="192" cy="138" r="9" fill="{cream}" stroke="{o}" stroke-width="3"/>'
            f'<circle cx="320" cy="138" r="9" fill="{cream}" stroke="{o}" stroke-width="3"/>'
            f"</g>"
        )
    if arch == 2:  # Explorer scout cap with rounded visor
        return (
            f'<g id="headgear">'
            f'<path d="M156 160 Q256 76 356 160 L366 184 Q256 164 146 184 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<path d="M138 182 Q256 154 374 182 Q256 202 138 182 Z" '
            f'fill="{accent}" stroke="{o}" stroke-width="6" stroke-linejoin="round"/>'
            f'<circle cx="256" cy="136" r="18" fill="{cream}" stroke="{o}" stroke-width="5"/>'
            f'<polygon points="256,124 260,132 269,133 262,139 264,148 256,143 '
            f'248,148 250,139 243,133 252,132" fill="{primary}"/>'
            f"</g>"
        )
    if arch == 3:  # Flower & leaf wreath crown
        return (
            f'<g id="headgear">'
            f'<path d="M154 166 Q256 126 358 166" fill="none" stroke="#4ADE80" '
            f'stroke-width="14" stroke-linecap="round"/>'
            f'<circle cx="188" cy="152" r="22" fill="{primary}" stroke="{o}" stroke-width="5"/>'
            f'<circle cx="188" cy="152" r="8" fill="{accent}"/>'
            f'<circle cx="256" cy="138" r="26" fill="{light}" stroke="{o}" stroke-width="5"/>'
            f'<circle cx="256" cy="138" r="10" fill="{accent}"/>'
            f'<circle cx="324" cy="152" r="22" fill="{primary}" stroke="{o}" stroke-width="5"/>'
            f'<circle cx="324" cy="152" r="8" fill="{accent}"/>'
            f"</g>"
        )
    if arch == 4:  # Fluffy bow headband
        return (
            f'<g id="headgear">'
            f'<path d="M156 176 Q256 106 356 176" fill="none" stroke="{o}" stroke-width="12" '
            f'stroke-linecap="round"/>'
            f'<path d="M156 176 Q256 106 356 176" fill="none" stroke="{primary}" '
            f'stroke-width="7" stroke-linecap="round"/>'
            f'<path d="M256 132 L208 102 Q194 128 210 150 Z" '
            f'fill="{accent}" stroke="{o}" stroke-width="5" stroke-linejoin="round"/>'
            f'<path d="M256 132 L304 102 Q318 128 302 150 Z" '
            f'fill="{accent}" stroke="{o}" stroke-width="5" stroke-linejoin="round"/>'
            f'<circle cx="256" cy="132" r="14" fill="{light}" stroke="{o}" stroke-width="5"/>'
            f"</g>"
        )
    if arch == 5:  # Aviator pilot cap with cozy earflaps
        return (
            f'<g id="headgear">'
            f'<path d="M148 186 Q158 92 256 92 Q354 92 364 186 Q256 164 148 186 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<rect x="176" y="128" width="160" height="28" rx="14" '
            f'fill="{light}" stroke="{o}" stroke-width="5"/>'
            f'<circle cx="256" cy="112" r="12" fill="{accent}" stroke="{o}" stroke-width="4"/>'
            f"</g>"
        )
    if arch == 6:  # Knitted cozy striped beanie
        return (
            f'<g id="headgear">'
            f'<path d="M158 170 Q168 88 256 88 Q344 88 354 170 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<path d="M174 138 Q256 122 338 138" fill="none" stroke="{light}" stroke-width="10"/>'
            f'<rect x="150" y="156" width="212" height="28" rx="14" '
            f'fill="{cream}" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="256" cy="78" r="22" fill="{accent}" stroke="{o}" stroke-width="5"/>'
            f"</g>"
        )
    # arch == 7: Starry dreamer cap
    return (
        f'<g id="headgear">'
        f'<path d="M148 174 Q202 152 256 76 Q310 152 364 174 Q256 190 148 174 Z" '
        f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
        f'<polygon points="256,118 263,133 280,135 267,146 271,162 256,154 '
        f'241,162 245,146 232,135 249,133" fill="{accent}" stroke="{o}" stroke-width="4"/>'
        f'<circle cx="256" cy="72" r="14" fill="{light}" stroke="{o}" stroke-width="4"/>'
        f"</g>"
    )


def _storybook_eyewear(
    primary: str, light: str, cream: str, accent: str, arch: int
) -> str:
    """Build 8 warm-outlined storybook eyewear archetypes."""
    o = _OUTLINE_DARK
    if arch == 0:  # Round cozy storybook glasses
        return (
            f'<g id="eyewear">'
            f'<circle cx="204" cy="234" r="36" fill="{light}" fill-opacity="0.62" '
            f'stroke="{primary}" stroke-width="8"/>'
            f'<circle cx="308" cy="234" r="36" fill="{light}" fill-opacity="0.62" '
            f'stroke="{primary}" stroke-width="8"/>'
            f'<path d="M240 232 Q256 224 272 232" fill="none" stroke="{o}" stroke-width="7" '
            f'stroke-linecap="round"/>'
            f'<circle cx="192" cy="222" r="7" fill="#FFFFFF" opacity="0.85"/>'
            f'<circle cx="296" cy="222" r="7" fill="#FFFFFF" opacity="0.85"/>'
            f"</g>"
        )
    if arch == 1:  # Cute heart pastel sunglasses
        return (
            f'<g id="eyewear">'
            f'<path d="M204 260 C172 242 164 214 184 206 C194 202 204 212 204 216 '
            f'C204 212 214 202 224 206 C244 214 236 242 204 260 Z" '
            f'fill="{light}" fill-opacity="0.72" stroke="{primary}" stroke-width="7"/>'
            f'<path d="M308 260 C276 242 268 214 288 206 C298 202 308 212 308 216 '
            f'C308 212 318 202 328 206 C348 214 340 242 308 260 Z" '
            f'fill="{light}" fill-opacity="0.72" stroke="{primary}" stroke-width="7"/>'
            f'<line x1="238" y1="226" x2="274" y2="226" stroke="{o}" stroke-width="7"/>'
            f"</g>"
        )
    if arch == 2:  # Star-rimmed playful glasses
        return (
            f'<g id="eyewear">'
            f'<polygon points="204,196 215,218 240,221 222,238 227,262 204,250 '
            f'181,262 186,238 168,221 193,218" fill="{light}" fill-opacity="0.72" '
            f'stroke="{accent}" stroke-width="7" stroke-linejoin="round"/>'
            f'<polygon points="308,196 319,218 344,221 326,238 331,262 308,250 '
            f'285,262 290,238 272,221 297,218" fill="{light}" fill-opacity="0.72" '
            f'stroke="{accent}" stroke-width="7" stroke-linejoin="round"/>'
            f'<line x1="238" y1="232" x2="274" y2="232" stroke="{o}" stroke-width="7"/>'
            f"</g>"
        )
    if arch == 3:  # Rounded aviator pilot goggles
        return (
            f'<g id="eyewear">'
            f'<rect x="162" y="206" width="84" height="54" rx="24" '
            f'fill="{light}" fill-opacity="0.72" stroke="{o}" stroke-width="7"/>'
            f'<rect x="266" y="206" width="84" height="54" rx="24" '
            f'fill="{light}" fill-opacity="0.72" stroke="{o}" stroke-width="7"/>'
            f'<rect x="168" y="212" width="72" height="42" rx="18" fill="none" '
            f'stroke="{primary}" stroke-width="5"/>'
            f'<rect x="272" y="212" width="72" height="42" rx="18" fill="none" '
            f'stroke="{primary}" stroke-width="5"/>'
            f'<line x1="246" y1="233" x2="266" y2="233" stroke="{o}" stroke-width="8"/>'
            f"</g>"
        )
    if arch == 4:  # Cat-eye pastel frames
        return (
            f'<g id="eyewear">'
            f'<path d="M162 210 Q204 202 242 224 Q240 256 202 256 Q168 254 162 210 Z" '
            f'fill="{light}" fill-opacity="0.68" stroke="{primary}" stroke-width="8" '
            f'stroke-linejoin="round"/>'
            f'<path d="M350 210 Q308 202 270 224 Q272 256 310 256 Q344 254 350 210 Z" '
            f'fill="{light}" fill-opacity="0.68" stroke="{primary}" stroke-width="8" '
            f'stroke-linejoin="round"/>'
            f'<line x1="242" y1="230" x2="270" y2="230" stroke="{o}" stroke-width="7"/>'
            f"</g>"
        )
    if arch == 5:  # Flower-petal sunny glasses
        return (
            f'<g id="eyewear">'
            f'<circle cx="204" cy="234" r="36" fill="{cream}" fill-opacity="0.7" '
            f'stroke="{primary}" stroke-width="10" stroke-dasharray="16 8"/>'
            f'<circle cx="308" cy="234" r="36" fill="{cream}" fill-opacity="0.7" '
            f'stroke="{primary}" stroke-width="10" stroke-dasharray="16 8"/>'
            f'<circle cx="204" cy="234" r="28" fill="none" stroke="{o}" stroke-width="4"/>'
            f'<circle cx="308" cy="234" r="28" fill="none" stroke="{o}" stroke-width="4"/>'
            f'<line x1="240" y1="234" x2="272" y2="234" stroke="{o}" stroke-width="7"/>'
            f"</g>"
        )
    if arch == 6:  # Puffy cloud dreamy goggles
        return (
            f'<g id="eyewear">'
            f'<ellipse cx="204" cy="234" rx="42" ry="28" fill="{light}" fill-opacity="0.72" '
            f'stroke="{primary}" stroke-width="8"/>'
            f'<ellipse cx="308" cy="234" rx="42" ry="28" fill="{light}" fill-opacity="0.72" '
            f'stroke="{primary}" stroke-width="8"/>'
            f'<path d="M246 234 Q256 226 266 234" fill="none" stroke="{o}" stroke-width="7"/>'
            f'<path d="M180 222 Q196 214 214 220" fill="none" stroke="#FFFFFF" stroke-width="5" '
            f'stroke-linecap="round"/>'
            f'<path d="M284 222 Q300 214 318 220" fill="none" stroke="#FFFFFF" stroke-width="5" '
            f'stroke-linecap="round"/>'
            f"</g>"
        )
    # arch == 7: Hex prism explorer lenses
    return (
        f'<g id="eyewear">'
        f'<polygon points="166,234 186,208 226,208 244,234 226,260 186,260" '
        f'fill="{light}" fill-opacity="0.74" stroke="{primary}" stroke-width="7" '
        f'stroke-linejoin="round"/>'
        f'<polygon points="268,234 286,208 326,208 346,234 326,260 286,260" '
        f'fill="{light}" fill-opacity="0.74" stroke="{primary}" stroke-width="7" '
        f'stroke-linejoin="round"/>'
        f'<line x1="244" y1="234" x2="268" y2="234" stroke="{accent}" stroke-width="8"/>'
        f"</g>"
    )


def _storybook_uniform(
    primary: str, light: str, cream: str, accent: str, arch: int
) -> str:
    """Build 8 warm-outlined storybook uniform_body archetypes."""
    o = _OUTLINE_DARK
    if arch == 0:  # Cozy overalls with pocket heart
        return (
            f'<g id="uniform_body">'
            f'<path d="M156 468 Q166 346 256 346 Q346 346 356 468 Q256 482 156 468 Z" '
            f'fill="{light}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<path d="M174 396 L186 348 L216 348 L212 396 L300 396 L296 348 L326 348 '
            f'L338 396 L350 468 Q256 480 162 468 Z" fill="{primary}" stroke="{o}" '
            f'stroke-width="6" stroke-linejoin="round"/>'
            f'<circle cx="198" cy="404" r="8" fill="{accent}" stroke="{o}" stroke-width="3"/>'
            f'<circle cx="314" cy="404" r="8" fill="{accent}" stroke="{o}" stroke-width="3"/>'
            f'<rect x="226" y="422" width="60" height="34" rx="12" fill="{cream}" '
            f'stroke="{o}" stroke-width="4"/>'
            f"</g>"
        )
    if arch == 1:  # Sailor collar tunic with ribbon bow
        return (
            f'<g id="uniform_body">'
            f'<path d="M156 468 Q166 346 256 346 Q346 346 356 468 Q256 482 156 468 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<path d="M192 346 L256 408 L320 346 Z" fill="{cream}" stroke="{o}" '
            f'stroke-width="5" stroke-linejoin="round"/>'
            f'<path d="M256 396 L232 384 L232 408 Z M256 396 L280 384 L280 408 Z" '
            f'fill="{accent}" stroke="{o}" stroke-width="4" stroke-linejoin="round"/>'
            f'<circle cx="256" cy="396" r="9" fill="{light}" stroke="{o}" stroke-width="3"/>'
            f"</g>"
        )
    if arch == 2:  # Starry knitted sweater
        return (
            f'<g id="uniform_body">'
            f'<path d="M156 468 Q166 346 256 346 Q346 346 356 468 Q256 482 156 468 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<path d="M166 444 Q210 432 256 444 Q302 432 346 444" fill="none" '
            f'stroke="{light}" stroke-width="10" stroke-linecap="round"/>'
            f'<polygon points="256,374 265,392 284,394 270,407 274,426 256,416 '
            f'238,426 242,407 228,394 247,392" fill="{accent}" stroke="{o}" stroke-width="4"/>'
            f"</g>"
        )
    if arch == 3:  # Explorer vest with kerchief scarf
        return (
            f'<g id="uniform_body">'
            f'<path d="M156 468 Q166 346 256 346 Q346 346 356 468 Q256 482 156 468 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<path d="M204 348 L256 396 L308 348 Q256 364 204 348 Z" '
            f'fill="{accent}" stroke="{o}" stroke-width="5" stroke-linejoin="round"/>'
            f'<rect x="184" y="416" width="44" height="32" rx="10" fill="{cream}" '
            f'stroke="{o}" stroke-width="4"/>'
            f'<rect x="284" y="416" width="44" height="32" rx="10" fill="{cream}" '
            f'stroke="{o}" stroke-width="4"/>'
            f"</g>"
        )
    if arch == 4:  # Pastel hoodie jacket
        return (
            f'<g id="uniform_body">'
            f'<path d="M156 468 Q166 346 256 346 Q346 346 356 468 Q256 482 156 468 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<line x1="256" y1="354" x2="256" y2="472" stroke="{o}" stroke-width="5"/>'
            f'<ellipse cx="256" cy="436" rx="56" ry="22" fill="{light}" stroke="{o}" '
            f'stroke-width="4"/>'
            f"</g>"
        )
    if arch == 5:  # Hero tunic with belt & buckle
        return (
            f'<g id="uniform_body">'
            f'<path d="M156 468 Q166 346 256 346 Q346 346 356 468 Q256 482 156 468 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<rect x="168" y="422" width="176" height="20" rx="8" fill="{light}" '
            f'stroke="{o}" stroke-width="4"/>'
            f'<circle cx="256" cy="432" r="14" fill="{accent}" stroke="{o}" stroke-width="4"/>'
            f"</g>"
        )
    if arch == 6:  # Flower cardigan with pearl buttons
        return (
            f'<g id="uniform_body">'
            f'<path d="M156 468 Q166 346 256 346 Q346 346 356 468 Q256 482 156 468 Z" '
            f'fill="{light}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<path d="M210 348 L256 468 L302 348 Z" fill="{cream}"/>'
            f'<circle cx="256" cy="382" r="8" fill="{accent}" stroke="{o}" stroke-width="3"/>'
            f'<circle cx="256" cy="414" r="8" fill="{accent}" stroke="{o}" stroke-width="3"/>'
            f'<circle cx="256" cy="446" r="8" fill="{accent}" stroke="{o}" stroke-width="3"/>'
            f"</g>"
        )
    # arch == 7: Ribbon-tie pinafore apron
    return (
        f'<g id="uniform_body">'
        f'<path d="M156 468 Q166 346 256 346 Q346 346 356 468 Q256 482 156 468 Z" '
        f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
        f'<path d="M196 368 Q256 382 316 368 L330 468 Q256 478 182 468 Z" '
        f'fill="{cream}" stroke="{o}" stroke-width="5" stroke-linejoin="round"/>'
        f'<circle cx="256" cy="422" r="18" fill="{accent}" stroke="{o}" stroke-width="4"/>'
        f"</g>"
    )


def _storybook_cape(
    part_id: str, primary: str, light: str, cream: str, accent: str, arch: int
) -> str:
    """Build 8 warm-outlined storybook cape_back archetypes + 2 bespoke wings."""
    o = _OUTLINE_DARK
    if part_id == "cape_butterfly_pastel":
        return (
            f'<g id="cape_back">'
            f'<path d="M242 362 Q132 254 88 334 Q70 398 168 424 Q112 466 154 494 '
            f'Q216 494 246 426 Z" fill="#F9A8D4" stroke="{o}" stroke-width="7" '
            f'stroke-linejoin="round"/>'
            f'<path d="M270 362 Q380 254 424 334 Q442 398 344 424 Q400 466 358 494 '
            f'Q296 494 266 426 Z" fill="#F9A8D4" stroke="{o}" stroke-width="7" '
            f'stroke-linejoin="round"/>'
            f'<circle cx="144" cy="356" r="24" fill="#FEF08A" stroke="{o}" stroke-width="4"/>'
            f'<circle cx="368" cy="356" r="24" fill="#FEF08A" stroke="{o}" stroke-width="4"/>'
            f'<circle cx="174" cy="458" r="14" fill="#BAE6FD" stroke="{o}" stroke-width="4"/>'
            f'<circle cx="338" cy="458" r="14" fill="#BAE6FD" stroke="{o}" stroke-width="4"/>'
            f"</g>"
        )
    if part_id == "cape_angel_cloud":
        return (
            f'<g id="cape_back">'
            f'<path d="M238 358 Q138 274 88 340 Q76 382 126 402 Q88 428 128 452 '
            f'Q174 470 242 424 Z" fill="#FFFDF7" stroke="{o}" stroke-width="7" '
            f'stroke-linejoin="round"/>'
            f'<path d="M274 358 Q374 274 424 340 Q436 382 386 402 Q424 428 384 452 '
            f'Q338 470 270 424 Z" fill="#FFFDF7" stroke="{o}" stroke-width="7" '
            f'stroke-linejoin="round"/>'
            f'<path d="M120 356 Q168 344 218 372" fill="none" stroke="#BAE6FD" stroke-width="7" '
            f'stroke-linecap="round"/>'
            f'<path d="M392 356 Q344 344 294 372" fill="none" stroke="#BAE6FD" stroke-width="7" '
            f'stroke-linecap="round"/>'
            f"</g>"
        )
    if arch == 0:  # Scalloped storybook cloak
        return (
            f'<g id="cape_back">'
            f'<path d="M164 334 Q98 416 84 486 Q140 468 172 488 Q214 466 256 488 '
            f'Q298 466 340 488 Q372 468 428 486 Q414 416 348 334 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<path d="M126 444 Q256 418 386 444" fill="none" stroke="{light}" stroke-width="8" '
            f'stroke-linecap="round"/>'
            f"</g>"
        )
    if arch == 1:  # Star-sprinkled night cape
        return (
            f'<g id="cape_back">'
            f'<path d="M160 334 Q94 416 80 488 L432 488 Q418 416 352 334 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<circle cx="142" cy="436" r="12" fill="{accent}"/>'
            f'<circle cx="370" cy="436" r="12" fill="{accent}"/>'
            f'<circle cx="176" cy="396" r="8" fill="{cream}"/>'
            f'<circle cx="336" cy="396" r="8" fill="{cream}"/>'
            f"</g>"
        )
    if arch == 2:  # Leafy forest mantle
        return (
            f'<g id="cape_back">'
            f'<path d="M162 334 Q92 414 96 486 Q176 456 256 488 Q336 456 416 486 '
            f'Q420 414 350 334 Z" fill="{primary}" stroke="{o}" stroke-width="7" '
            f'stroke-linejoin="round"/>'
            f'<path d="M150 414 Q190 442 224 416" fill="none" stroke="{light}" stroke-width="7" '
            f'stroke-linecap="round"/>'
            f'<path d="M362 414 Q322 442 288 416" fill="none" stroke="{light}" stroke-width="7" '
            f'stroke-linecap="round"/>'
            f"</g>"
        )
    if arch == 3:  # Rainbow arc ribbon cape
        return (
            f'<g id="cape_back">'
            f'<path d="M160 334 Q90 416 78 488 L434 488 Q422 416 352 334 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<path d="M108 468 Q256 414 404 468" fill="none" stroke="{accent}" stroke-width="12"/>'
            f'<path d="M122 478 Q256 432 390 478" fill="none" stroke="{light}" stroke-width="8"/>'
            f"</g>"
        )
    if arch == 4:  # Fluffy cloud-trimmed royal cape
        return (
            f'<g id="cape_back">'
            f'<path d="M162 334 Q92 416 82 486 L430 486 Q420 416 350 334 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<circle cx="116" cy="474" r="18" fill="{cream}" stroke="{o}" stroke-width="5"/>'
            f'<circle cx="156" cy="476" r="18" fill="{cream}" stroke="{o}" stroke-width="5"/>'
            f'<circle cx="356" cy="476" r="18" fill="{cream}" stroke="{o}" stroke-width="5"/>'
            f'<circle cx="396" cy="474" r="18" fill="{cream}" stroke="{o}" stroke-width="5"/>'
            f"</g>"
        )
    if arch == 5:  # Feather-wing hero cape
        return (
            f'<g id="cape_back">'
            f'<path d="M242 350 Q140 310 90 388 Q128 456 242 436 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<path d="M270 350 Q372 310 422 388 Q384 456 270 436 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f"</g>"
        )
    if arch == 6:  # Polka-dot cozy picnic cape
        return (
            f'<g id="cape_back">'
            f'<path d="M162 334 Q94 416 82 488 L430 488 Q418 416 350 334 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<circle cx="136" cy="420" r="12" fill="{cream}"/>'
            f'<circle cx="122" cy="460" r="10" fill="{accent}"/>'
            f'<circle cx="376" cy="420" r="12" fill="{cream}"/>'
            f'<circle cx="390" cy="460" r="10" fill="{accent}"/>'
            f"</g>"
        )
    # arch == 7: Aurora wave cape
    return (
        f'<g id="cape_back">'
        f'<path d="M160 334 Q90 416 78 488 L434 488 Q422 416 352 334 Z" '
        f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
        f'<path d="M114 446 Q186 420 256 446 Q326 472 398 446" fill="none" '
        f'stroke="{light}" stroke-width="9" stroke-linecap="round"/>'
        f"</g>"
    )


def _storybook_vehicle(
    primary: str, light: str, cream: str, accent: str, arch: int
) -> str:
    """Build 8 warm-outlined storybook vehicle_frame archetypes."""
    o = _OUTLINE_DARK
    if arch == 0:  # Rounded rescue cruiser
        return (
            f'<g id="vehicle_frame">'
            f'<path d="M56 382 L94 468 Q256 502 418 468 L456 382 Q256 414 56 382 Z" '
            f'fill="{primary}" fill-opacity="0.92" stroke="{o}" stroke-width="7" '
            f'stroke-linejoin="round"/>'
            f'<circle cx="136" cy="436" r="15" fill="{accent}" stroke="{o}" stroke-width="4"/>'
            f'<circle cx="376" cy="436" r="15" fill="{accent}" stroke="{o}" stroke-width="4"/>'
            f'<ellipse cx="256" cy="444" rx="46" ry="14" fill="{cream}" '
            f'stroke="{o}" stroke-width="4"/>'
            f"</g>"
        )
    if arch == 1:  # Wooden treehouse airship gondola
        return (
            f'<g id="vehicle_frame">'
            f'<path d="M52 384 Q256 418 460 384 L416 472 Q256 504 96 472 Z" '
            f'fill="#D99B66" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<path d="M84 428 Q256 458 428 428" fill="none" stroke="{primary}" stroke-width="10"/>'
            f'<circle cx="144" cy="446" r="13" fill="{accent}" stroke="{o}" stroke-width="4"/>'
            f'<circle cx="368" cy="446" r="13" fill="{accent}" stroke="{o}" stroke-width="4"/>'
            f"</g>"
        )
    if arch == 2:  # Puffy cloud-glider basket
        return (
            f'<g id="vehicle_frame">'
            f'<circle cx="110" cy="442" r="36" fill="{cream}" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="176" cy="454" r="38" fill="{cream}" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="256" cy="458" r="42" fill="{cream}" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="336" cy="454" r="38" fill="{cream}" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="402" cy="442" r="36" fill="{cream}" stroke="{o}" stroke-width="6"/>'
            f'<path d="M126 422 Q256 450 386 422" fill="none" stroke="{primary}" '
            f'stroke-width="12" stroke-linecap="round"/>'
            f"</g>"
        )
    if arch == 3:  # Flower-wagon cart with daisy wheels
        return (
            f'<g id="vehicle_frame">'
            f'<rect x="64" y="392" width="384" height="72" rx="28" fill="{primary}" '
            f'stroke="{o}" stroke-width="7"/>'
            f'<circle cx="142" cy="458" r="30" fill="{cream}" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="142" cy="458" r="12" fill="{accent}"/>'
            f'<circle cx="370" cy="458" r="30" fill="{cream}" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="370" cy="458" r="12" fill="{accent}"/>'
            f"</g>"
        )
    if arch == 4:  # Bubble-pod hovercraft
        return (
            f'<g id="vehicle_frame">'
            f'<path d="M54 394 Q256 426 458 394 Q450 478 256 488 Q62 478 54 394 Z" '
            f'fill="{light}" fill-opacity="0.9" stroke="{o}" stroke-width="7"/>'
            f'<ellipse cx="148" cy="448" rx="34" ry="14" fill="{primary}" '
            f'stroke="{o}" stroke-width="4"/>'
            f'<ellipse cx="364" cy="448" rx="34" ry="14" fill="{primary}" '
            f'stroke="{o}" stroke-width="4"/>'
            f"</g>"
        )
    if arch == 5:  # Star-sled scooter
        return (
            f'<g id="vehicle_frame">'
            f'<path d="M46 400 L102 466 Q256 492 410 466 L466 400 Q256 422 46 400 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="7" stroke-linejoin="round"/>'
            f'<path d="M74 476 Q256 500 438 476" fill="none" stroke="{accent}" '
            f'stroke-width="10" stroke-linecap="round"/>'
            f"</g>"
        )
    if arch == 6:  # Crescent moon boat
        return (
            f'<g id="vehicle_frame">'
            f'<path d="M56 380 Q138 492 256 492 Q374 492 456 380 Q356 444 256 444 '
            f'Q156 444 56 380 Z" fill="{accent}" stroke="{o}" stroke-width="7" '
            f'stroke-linejoin="round"/>'
            f'<circle cx="256" cy="466" r="12" fill="{cream}" stroke="{o}" stroke-width="4"/>'
            f"</g>"
        )
    # arch == 7: Cozy storybook train cab
    return (
        f'<g id="vehicle_frame">'
        f'<rect x="64" y="388" width="384" height="82" rx="26" fill="{primary}" '
        f'stroke="{o}" stroke-width="7"/>'
        f'<rect x="116" y="408" width="280" height="22" rx="10" fill="{cream}" '
        f'stroke="{o}" stroke-width="4"/>'
        f'<circle cx="144" cy="468" r="22" fill="{o}"/>'
        f'<circle cx="368" cy="468" r="22" fill="{o}"/>'
        f"</g>"
    )


def _storybook_badge(
    part_id: str, primary: str, light: str, cream: str, accent: str, arch: int
) -> str:
    """Build 8 warm-outlined storybook chest_badge archetypes + 2 bespoke badges."""
    o = _OUTLINE_DARK
    if part_id == "badge_plush_heart":
        return (
            f'<g id="chest_badge">'
            f'<path d="M256 438 C206 408 202 368 230 358 C244 352 256 368 256 374 '
            f'C256 368 268 352 282 358 C310 368 306 408 256 438 Z" '
            f'fill="#FF8FAB" stroke="{o}" stroke-width="6" stroke-linejoin="round"/>'
            f'<ellipse cx="236" cy="378" rx="9" ry="5" transform="rotate(-24 236 378)" '
            f'fill="#FFFFFF" opacity="0.75"/>'
            f"</g>"
        )
    if part_id == "badge_animal_friend":
        return (
            f'<g id="chest_badge">'
            f'<circle cx="256" cy="402" r="36" fill="#FDE68A" stroke="{o}" stroke-width="6"/>'
            f'<ellipse cx="256" cy="410" rx="14" ry="11" fill="#FF8FAB" stroke="{o}" '
            f'stroke-width="3.5"/>'
            f'<circle cx="238" cy="390" r="6" fill="#FF8FAB" stroke="{o}" stroke-width="3"/>'
            f'<circle cx="256" cy="384" r="6" fill="#FF8FAB" stroke="{o}" stroke-width="3"/>'
            f'<circle cx="274" cy="390" r="6" fill="#FF8FAB" stroke="{o}" stroke-width="3"/>'
            f"</g>"
        )
    if arch == 0:  # Chubby star medallion
        return (
            f'<g id="chest_badge">'
            f'<circle cx="256" cy="404" r="32" fill="{primary}" stroke="{o}" stroke-width="6"/>'
            f'<polygon points="256,380 264,397 282,399 268,410 272,428 256,419 '
            f'240,428 244,410 230,399 248,397" fill="{cream}" stroke="{o}" stroke-width="3.5"/>'
            f"</g>"
        )
    if arch == 1:  # Fluffy heart brooch
        return (
            f'<g id="chest_badge">'
            f'<path d="M256 432 C214 406 212 374 234 366 C246 360 256 374 256 378 '
            f'C256 374 266 360 278 366 C300 374 298 406 256 432 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="240" cy="382" r="5" fill="#FFFFFF" opacity="0.8"/>'
            f"</g>"
        )
    if arch == 2:  # Cute paw pin
        return (
            f'<g id="chest_badge">'
            f'<circle cx="256" cy="404" r="32" fill="{light}" stroke="{o}" stroke-width="6"/>'
            f'<ellipse cx="256" cy="412" rx="12" ry="9" fill="{primary}"/>'
            f'<circle cx="241" cy="395" r="5" fill="{primary}"/>'
            f'<circle cx="256" cy="390" r="5" fill="{primary}"/>'
            f'<circle cx="271" cy="395" r="5" fill="{primary}"/>'
            f"</g>"
        )
    if arch == 3:  # Rounded shield crest
        return (
            f'<g id="chest_badge">'
            f'<path d="M226 374 L286 374 L282 412 L256 434 L230 412 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="6" stroke-linejoin="round"/>'
            f'<circle cx="256" cy="402" r="12" fill="{accent}" stroke="{o}" stroke-width="3"/>'
            f"</g>"
        )
    if arch == 4:  # Five-petal daisy pin
        return (
            f'<g id="chest_badge">'
            f'<circle cx="256" cy="380" r="14" fill="{light}" stroke="{o}" stroke-width="4"/>'
            f'<circle cx="278" cy="398" r="14" fill="{light}" stroke="{o}" stroke-width="4"/>'
            f'<circle cx="270" cy="422" r="14" fill="{light}" stroke="{o}" stroke-width="4"/>'
            f'<circle cx="242" cy="422" r="14" fill="{light}" stroke="{o}" stroke-width="4"/>'
            f'<circle cx="234" cy="398" r="14" fill="{light}" stroke="{o}" stroke-width="4"/>'
            f'<circle cx="256" cy="402" r="13" fill="{accent}" stroke="{o}" stroke-width="4"/>'
            f"</g>"
        )
    if arch == 5:  # Crescent moon charm
        return (
            f'<g id="chest_badge">'
            f'<circle cx="256" cy="404" r="32" fill="{primary}" stroke="{o}" stroke-width="6"/>'
            f'<path d="M264 382 A20 20 0 1 0 274 420 A14 14 0 1 1 264 382 Z" '
            f'fill="{accent}" stroke="{o}" stroke-width="3"/>'
            f"</g>"
        )
    if arch == 6:  # Four-leaf clover lucky pin
        return (
            f'<g id="chest_badge">'
            f'<circle cx="242" cy="390" r="14" fill="{primary}" stroke="{o}" stroke-width="5"/>'
            f'<circle cx="270" cy="390" r="14" fill="{primary}" stroke="{o}" stroke-width="5"/>'
            f'<circle cx="242" cy="416" r="14" fill="{primary}" stroke="{o}" stroke-width="5"/>'
            f'<circle cx="270" cy="416" r="14" fill="{primary}" stroke="{o}" stroke-width="5"/>'
            f'<circle cx="256" cy="403" r="8" fill="{accent}" stroke="{o}" stroke-width="3"/>'
            f"</g>"
        )
    # arch == 7: Pastel ribbon bow brooch
    return (
        f'<g id="chest_badge">'
        f'<path d="M256 404 L218 384 Q212 404 218 424 Z" fill="{primary}" '
        f'stroke="{o}" stroke-width="5" stroke-linejoin="round"/>'
        f'<path d="M256 404 L294 384 Q300 404 294 424 Z" fill="{primary}" '
        f'stroke="{o}" stroke-width="5" stroke-linejoin="round"/>'
        f'<circle cx="256" cy="404" r="11" fill="{accent}" stroke="{o}" stroke-width="4"/>'
        f"</g>"
    )


def _storybook_hand_prop(
    part_id: str, primary: str, light: str, cream: str, accent: str, arch: int
) -> str:
    """Build 10 bespoke cute hand props + 8 fallback archetypes aligned at paw (340, 360)."""
    o = _OUTLINE_DARK
    bespoke: dict[str, str] = {
        "prop_bubble_wand": (
            f'<g id="hand_prop">'
            f'<line x1="340" y1="362" x2="394" y2="274" stroke="{o}" stroke-width="10" '
            f'stroke-linecap="round"/>'
            f'<line x1="340" y1="362" x2="394" y2="274" stroke="#F472B6" stroke-width="5" '
            f'stroke-linecap="round"/>'
            f'<circle cx="404" cy="256" r="24" fill="#E0F2FE" fill-opacity="0.7" '
            f'stroke="{o}" stroke-width="6"/>'
            f'<circle cx="404" cy="256" r="14" fill="none" stroke="#38BDF8" stroke-width="4"/>'
            f'<circle cx="440" cy="212" r="16" fill="#E0F2FE" fill-opacity="0.75" '
            f'stroke="#7DD3FC" stroke-width="4"/>'
            f'<circle cx="384" cy="204" r="11" fill="#FCE7F3" fill-opacity="0.8" '
            f'stroke="#F9A8D4" stroke-width="3.5"/>'
            f"</g>"
        ),
        "prop_star_wand": (
            f'<g id="hand_prop">'
            f'<line x1="336" y1="368" x2="404" y2="262" stroke="{o}" stroke-width="11" '
            f'stroke-linecap="round"/>'
            f'<line x1="336" y1="368" x2="404" y2="262" stroke="#FBBF24" stroke-width="5" '
            f'stroke-linecap="round"/>'
            f'<polygon points="410,218 422,244 450,247 429,266 435,294 410,280 '
            f'385,294 391,266 370,247 398,244" fill="#FDE047" stroke="{o}" '
            f'stroke-width="6" stroke-linejoin="round"/>'
            f'<circle cx="410" cy="260" r="10" fill="#FFFBEB"/>'
            f"</g>"
        ),
        "prop_bamboo_twig": (
            f'<g id="hand_prop">'
            f'<path d="M336 374 Q368 312 406 238" fill="none" stroke="{o}" stroke-width="12" '
            f'stroke-linecap="round"/>'
            f'<path d="M336 374 Q368 312 406 238" fill="none" stroke="#4ADE80" stroke-width="7" '
            f'stroke-linecap="round"/>'
            f'<path d="M388 268 Q436 244 446 266 Q418 286 388 268 Z" fill="#86EFAC" '
            f'stroke="{o}" stroke-width="5" stroke-linejoin="round"/>'
            f'<path d="M372 296 Q328 270 338 248 Q370 264 372 296 Z" fill="#86EFAC" '
            f'stroke="{o}" stroke-width="5" stroke-linejoin="round"/>'
            f'<path d="M404 238 Q424 196 444 214 Q430 242 404 238 Z" fill="#4ADE80" '
            f'stroke="{o}" stroke-width="5" stroke-linejoin="round"/>'
            f"</g>"
        ),
        "prop_ice_cream": (
            f'<g id="hand_prop">'
            f'<polygon points="338,348 394,300 416,326 352,374" fill="#FCD34D" '
            f'stroke="{o}" stroke-width="6" stroke-linejoin="round"/>'
            f'<circle cx="394" cy="290" r="28" fill="#FFFDF7" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="412" cy="264" r="28" fill="#FF9EBB" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="418" cy="234" r="9" fill="#FB7185" stroke="{o}" stroke-width="4"/>'
            f"</g>"
        ),
        "prop_honey_jar": (
            f'<g id="hand_prop">'
            f'<rect x="332" y="294" width="76" height="78" rx="26" fill="#FDE047" '
            f'stroke="{o}" stroke-width="6"/>'
            f'<rect x="342" y="276" width="56" height="20" rx="8" fill="#FB923C" '
            f'stroke="{o}" stroke-width="5"/>'
            f'<path d="M344 316 Q370 334 396 316" fill="none" stroke="#FFFBEB" stroke-width="8" '
            f'stroke-linecap="round"/>'
            f'<circle cx="370" cy="342" r="10" fill="#FFFDF7" stroke="{o}" stroke-width="3"/>'
            f"</g>"
        ),
        "prop_cloud_balloon": (
            f'<g id="hand_prop">'
            f'<path d="M342 364 Q366 320 392 284" fill="none" stroke="{o}" stroke-width="5" '
            f'stroke-linecap="round"/>'
            f'<circle cx="384" cy="248" r="28" fill="#BAE6FD" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="422" cy="248" r="28" fill="#BAE6FD" stroke="{o}" stroke-width="6"/>'
            f'<circle cx="404" cy="224" r="32" fill="#E0F2FE" stroke="{o}" stroke-width="6"/>'
            f'<ellipse cx="404" cy="248" rx="34" ry="18" fill="#E0F2FE"/>'
            f'<ellipse cx="386" cy="252" rx="7" ry="4" fill="#FDA4AF"/>'
            f'<ellipse cx="422" cy="252" rx="7" ry="4" fill="#FDA4AF"/>'
            f"</g>"
        ),
        "prop_lantern_warm": (
            f'<g id="hand_prop">'
            f'<path d="M338 358 L382 286" stroke="{o}" stroke-width="8" stroke-linecap="round"/>'
            f'<line x1="382" y1="286" x2="382" y2="306" stroke="{o}" stroke-width="5"/>'
            f'<rect x="356" y="306" width="52" height="58" rx="18" fill="#FEF08A" '
            f'stroke="{o}" stroke-width="6"/>'
            f'<rect x="364" y="300" width="36" height="12" rx="5" fill="#FB923C" '
            f'stroke="{o}" stroke-width="4"/>'
            f'<circle cx="382" cy="336" r="14" fill="#FFFBEB"/>'
            f"</g>"
        ),
        "prop_pinwheel_spring": (
            f'<g id="hand_prop">'
            f'<line x1="340" y1="364" x2="394" y2="268" stroke="{o}" stroke-width="9" '
            f'stroke-linecap="round"/>'
            f'<path d="M394 268 L366 232 Q398 220 404 256 Z" fill="#FF9EBB" '
            f'stroke="{o}" stroke-width="5" stroke-linejoin="round"/>'
            f'<path d="M394 268 L430 238 Q442 270 406 276 Z" fill="#FDE047" '
            f'stroke="{o}" stroke-width="5" stroke-linejoin="round"/>'
            f'<path d="M394 268 L424 304 Q392 316 386 280 Z" fill="#7DD3FC" '
            f'stroke="{o}" stroke-width="5" stroke-linejoin="round"/>'
            f'<path d="M394 268 L358 296 Q346 264 382 258 Z" fill="#86EFAC" '
            f'stroke="{o}" stroke-width="5" stroke-linejoin="round"/>'
            f'<circle cx="394" cy="268" r="10" fill="#FFFDF7" stroke="{o}" stroke-width="4"/>'
            f"</g>"
        ),
        "prop_flower_bouquet": (
            f'<g id="hand_prop">'
            f'<polygon points="342,374 374,314 414,334 366,386" fill="#FBCFE8" '
            f'stroke="{o}" stroke-width="6" stroke-linejoin="round"/>'
            f'<circle cx="378" cy="292" r="22" fill="#FDE047" stroke="{o}" stroke-width="5"/>'
            f'<circle cx="378" cy="292" r="10" fill="#92400E"/>'
            f'<circle cx="412" cy="304" r="20" fill="#FCD34D" stroke="{o}" stroke-width="5"/>'
            f'<circle cx="412" cy="304" r="9" fill="#92400E"/>'
            f'<circle cx="398" cy="272" r="18" fill="#FF9EBB" stroke="{o}" stroke-width="5"/>'
            f'<circle cx="398" cy="272" r="7" fill="#FEF08A"/>'
            f"</g>"
        ),
        "prop_butterfly_wand": (
            f'<g id="hand_prop">'
            f'<line x1="338" y1="366" x2="396" y2="270" stroke="{o}" stroke-width="10" '
            f'stroke-linecap="round"/>'
            f'<line x1="338" y1="366" x2="396" y2="270" stroke="#C4B5FD" stroke-width="5" '
            f'stroke-linecap="round"/>'
            f'<ellipse cx="376" cy="248" rx="26" ry="20" transform="rotate(-24 376 248)" '
            f'fill="#F9A8D4" stroke="{o}" stroke-width="5"/>'
            f'<ellipse cx="422" cy="248" rx="26" ry="20" transform="rotate(24 422 248)" '
            f'fill="#7DD3FC" stroke="{o}" stroke-width="5"/>'
            f'<ellipse cx="399" cy="256" rx="8" ry="20" fill="#FDE047" '
            f'stroke="{o}" stroke-width="4"/>'
            f"</g>"
        ),
    }
    if part_id in bespoke:
        return bespoke[part_id]

    if arch == 0:  # Star sparkle wand
        return (
            f'<g id="hand_prop">'
            f'<line x1="338" y1="366" x2="396" y2="266" stroke="{o}" stroke-width="10" '
            f'stroke-linecap="round"/>'
            f'<polygon points="402,226 412,248 436,251 418,267 423,290 402,278 '
            f'381,290 386,267 368,251 392,248" fill="{accent}" stroke="{o}" '
            f'stroke-width="5" stroke-linejoin="round"/>'
            f"</g>"
        )
    if arch == 1:  # Heart balloon
        return (
            f'<g id="hand_prop">'
            f'<path d="M342 364 Q366 322 390 286" fill="none" stroke="{o}" stroke-width="5"/>'
            f'<path d="M394 290 C360 268 356 238 374 228 C384 222 394 234 394 238 '
            f'C394 234 404 222 414 228 C432 238 428 268 394 290 Z" '
            f'fill="{primary}" stroke="{o}" stroke-width="6"/>'
            f"</g>"
        )
    if arch == 2:  # Swirl lollipop
        return (
            f'<g id="hand_prop">'
            f'<line x1="340" y1="366" x2="392" y2="274" stroke="{o}" stroke-width="9" '
            f'stroke-linecap="round"/>'
            f'<circle cx="400" cy="252" r="30" fill="{primary}" stroke="{o}" stroke-width="6"/>'
            f'<path d="M400 252 m-14 0 a 14 14 0 1 0 28 0 a 10 10 0 1 0 -20 0" '
            f'fill="none" stroke="{cream}" stroke-width="6" stroke-linecap="round"/>'
            f"</g>"
        )
    if arch == 3:  # Tiny cozy picture book
        return (
            f'<g id="hand_prop">'
            f'<rect x="336" y="294" width="68" height="72" rx="12" fill="{primary}" '
            f'stroke="{o}" stroke-width="6"/>'
            f'<rect x="352" y="310" width="38" height="22" rx="5" fill="{cream}" '
            f'stroke="{o}" stroke-width="3"/>'
            f"</g>"
        )
    if arch == 4:  # Potted sprout
        return (
            f'<g id="hand_prop">'
            f'<polygon points="344,328 402,328 394,372 352,372" fill="#D99B66" '
            f'stroke="{o}" stroke-width="5" stroke-linejoin="round"/>'
            f'<line x1="373" y1="328" x2="373" y2="294" stroke="{o}" stroke-width="5"/>'
            f'<ellipse cx="356" cy="290" rx="16" ry="10" transform="rotate(-24 356 290)" '
            f'fill="#86EFAC" stroke="{o}" stroke-width="4"/>'
            f'<ellipse cx="390" cy="290" rx="16" ry="10" transform="rotate(24 390 290)" '
            f'fill="#86EFAC" stroke="{o}" stroke-width="4"/>'
            f"</g>"
        )
    if arch == 5:  # Musical bell chime
        return (
            f'<g id="hand_prop">'
            f'<line x1="340" y1="366" x2="382" y2="294" stroke="{o}" stroke-width="9" '
            f'stroke-linecap="round"/>'
            f'<path d="M360 296 Q364 252 390 252 Q416 252 420 296 Z" fill="{accent}" '
            f'stroke="{o}" stroke-width="5" stroke-linejoin="round"/>'
            f'<circle cx="390" cy="304" r="7" fill="{primary}" stroke="{o}" stroke-width="3"/>'
            f"</g>"
        )
    if arch == 6:  # Pastel pennant flag
        return (
            f'<g id="hand_prop">'
            f'<line x1="340" y1="372" x2="380" y2="246" stroke="{o}" stroke-width="8" '
            f'stroke-linecap="round"/>'
            f'<polygon points="380,248 446,272 372,298" fill="{primary}" stroke="{o}" '
            f'stroke-width="5" stroke-linejoin="round"/>'
            f'<circle cx="398" cy="272" r="8" fill="{accent}"/>'
            f"</g>"
        )
    # arch == 7: Round pastel balloon
    return (
        f'<g id="hand_prop">'
        f'<path d="M342 364 Q366 322 390 286" fill="none" stroke="{o}" stroke-width="5"/>'
        f'<circle cx="398" cy="252" r="32" fill="{primary}" stroke="{o}" stroke-width="6"/>'
        f'<ellipse cx="386" cy="238" rx="10" ry="6" transform="rotate(-24 386 238)" '
        f'fill="{cream}" opacity="0.75"/>'
        f"</g>"
    )


def _storybook_scene_bg(
    part_id: str, primary: str, light: str, cream: str, accent: str, arch: int
) -> str:
    """Build 8 dreamy pastel rounded scene_bg backdrops."""
    o = _OUTLINE_SOFT
    bespoke: dict[str, str] = {
        "bg_bamboo_forest": (
            f'<g id="scene_bg">'
            f'<rect width="512" height="512" rx="40" fill="#ECFDF5"/>'
            f'<circle cx="256" cy="220" r="170" fill="#D1FAE5" opacity="0.7"/>'
            f'<rect x="46" y="34" width="24" height="444" rx="12" fill="#86EFAC" '
            f'stroke="{o}" stroke-width="4"/>'
            f'<rect x="442" y="34" width="24" height="444" rx="12" fill="#86EFAC" '
            f'stroke="{o}" stroke-width="4"/>'
            f'<path d="M0 400 Q160 350 320 390 Q420 415 512 380 L512 512 L0 512 Z" '
            f'fill="#A7F3D0" opacity="0.8"/>'
            f'<path d="M70 112 Q118 90 124 118 Q94 134 70 112 Z" fill="#4ADE80"/>'
            f'<path d="M442 132 Q394 110 388 138 Q418 154 442 132 Z" fill="#4ADE80"/>'
            f"</g>"
        ),
        "bg_snowfield_sparkle": (
            '<g id="scene_bg">'
            '<rect width="512" height="512" rx="40" fill="#E0F2FE"/>'
            '<path d="M0 370 Q160 320 320 365 Q420 392 512 355 L512 512 L0 512 Z" '
            'fill="#FFFFFF"/>'
            '<circle cx="98" cy="116" r="8" fill="#FFFFFF"/>'
            '<circle cx="412" cy="96" r="10" fill="#FFFFFF"/>'
            '<circle cx="378" cy="184" r="6" fill="#BAE6FD"/>'
            '<circle cx="136" cy="210" r="7" fill="#FFFFFF"/>'
            "</g>"
        ),
        "bg_aurora_night": (
            '<g id="scene_bg">'
            '<rect width="512" height="512" rx="40" fill="#312E81"/>'
            '<path d="M0 156 Q160 88 300 162 Q410 218 512 130 L512 246 '
            'Q390 300 256 238 Q130 184 0 246 Z" fill="#5EEAD4" opacity="0.45"/>'
            '<path d="M0 210 Q180 152 340 220 Q430 252 512 192 L512 288 '
            'Q370 324 236 270 Q120 228 0 278 Z" fill="#C4B5FD" opacity="0.42"/>'
            '<circle cx="92" cy="84" r="6" fill="#FEF08A"/>'
            '<circle cx="420" cy="78" r="8" fill="#FEF08A"/>'
            '<circle cx="370" cy="144" r="5" fill="#FFFFFF"/>'
            "</g>"
        ),
        "bg_treehouse_picnic": (
            f'<g id="scene_bg">'
            f'<rect width="512" height="512" rx="40" fill="#FFF7EB"/>'
            f'<circle cx="418" cy="92" r="40" fill="#FDE047"/>'
            f'<path d="M0 364 Q160 322 330 364 Q428 388 512 356 L512 512 L0 512 Z" '
            f'fill="#BBF7D0"/>'
            f'<rect x="76" y="408" width="360" height="72" rx="22" fill="#FECDD3" '
            f'stroke="{o}" stroke-width="4" opacity="0.85"/>'
            f"</g>"
        ),
        "bg_rainbow_clouds": (
            '<g id="scene_bg">'
            '<rect width="512" height="512" rx="40" fill="#EBF6FF"/>'
            '<path d="M40 310 A216 216 0 0 1 472 310" fill="none" stroke="#FCA5A5" '
            'stroke-width="20" opacity="0.55"/>'
            '<path d="M62 310 A194 194 0 0 1 450 310" fill="none" stroke="#FDE047" '
            'stroke-width="20" opacity="0.6"/>'
            '<path d="M84 310 A172 172 0 0 1 428 310" fill="none" stroke="#86EFAC" '
            'stroke-width="20" opacity="0.55"/>'
            '<circle cx="98" cy="396" r="44" fill="#FFFFFF"/>'
            '<circle cx="144" cy="404" r="36" fill="#FFFFFF"/>'
            '<circle cx="372" cy="404" r="36" fill="#FFFFFF"/>'
            '<circle cx="416" cy="396" r="44" fill="#FFFFFF"/>'
            "</g>"
        ),
        "bg_cherry_garden": (
            '<g id="scene_bg">'
            '<rect width="512" height="512" rx="40" fill="#FFF1F2"/>'
            '<circle cx="96" cy="96" r="56" fill="#FBCFE8" opacity="0.75"/>'
            '<circle cx="416" cy="108" r="52" fill="#FBCFE8" opacity="0.75"/>'
            '<path d="M0 392 Q170 350 340 392 Q435 414 512 384 L512 512 L0 512 Z" '
            'fill="#DCFCE7"/>'
            '<circle cx="128" cy="212" r="7" fill="#F9A8D4"/>'
            '<circle cx="386" cy="236" r="7" fill="#F9A8D4"/>'
            "</g>"
        ),
        "bg_beach_sunset": (
            '<g id="scene_bg">'
            '<rect width="512" height="512" rx="40" fill="#FFEDD5"/>'
            '<circle cx="256" cy="240" r="108" fill="#FDE047" opacity="0.7"/>'
            '<rect x="0" y="348" width="512" height="68" fill="#7DD3FC" opacity="0.75"/>'
            '<path d="M0 404 Q160 382 320 406 Q420 420 512 396 L512 512 L0 512 Z" '
            'fill="#FDE68A"/>'
            "</g>"
        ),
        "bg_starry_meadow": (
            '<g id="scene_bg">'
            '<rect width="512" height="512" rx="40" fill="#EEF2FF"/>'
            '<circle cx="408" cy="96" r="34" fill="#FEF08A"/>'
            '<path d="M0 374 Q160 330 330 374 Q430 398 512 366 L512 512 L0 512 Z" '
            'fill="#A7F3D0"/>'
            '<circle cx="96" cy="128" r="6" fill="#FDE047"/>'
            '<circle cx="164" cy="78" r="5" fill="#FDE047"/>'
            '<circle cx="330" cy="110" r="6" fill="#FDE047"/>'
            "</g>"
        ),
    }
    if part_id in bespoke:
        return bespoke[part_id]
    if arch == 0:
        return bespoke["bg_rainbow_clouds"]
    if arch == 1:
        return bespoke["bg_treehouse_picnic"]
    if arch == 2:
        return bespoke["bg_cherry_garden"]
    if arch == 3:
        return bespoke["bg_starry_meadow"]
    if arch == 4:
        return bespoke["bg_snowfield_sparkle"]
    if arch == 5:
        return bespoke["bg_bamboo_forest"]
    if arch == 6:
        return bespoke["bg_beach_sunset"]
    return (
        f'<g id="scene_bg">'
        f'<rect width="512" height="512" rx="40" fill="{light}"/>'
        f'<circle cx="256" cy="240" r="168" fill="{cream}" opacity="0.8"/>'
        f'<path d="M0 390 Q170 340 340 388 Q430 412 512 378 L512 512 L0 512 Z" '
        f'fill="{primary}" opacity="0.32"/>'
        f'<circle cx="104" cy="108" r="10" fill="{accent}" opacity="0.65"/>'
        f'<circle cx="410" cy="124" r="8" fill="{accent}" opacity="0.65"/>'
        f"</g>"
    )


def _storybook_pet(
    part_id: str, primary: str, light: str, cream: str, accent: str, arch: int
) -> str:
    """Build 2 bespoke cute pets (pet_bunny_cloud, pet_fox_star) + 8 fallback pets."""
    o = _OUTLINE_DARK
    if part_id == "pet_bunny_cloud":
        return (
            f'<g id="pet_companion">'
            f'<ellipse cx="196" cy="134" rx="34" ry="84" transform="rotate(-12 196 134)" '
            f'fill="#FFFDF7" stroke="{o}" stroke-width="8"/>'
            f'<ellipse cx="198" cy="140" rx="16" ry="52" transform="rotate(-12 198 140)" '
            f'fill="#FBCFE8"/>'
            f'<ellipse cx="316" cy="134" rx="34" ry="84" transform="rotate(12 316 134)" '
            f'fill="#FFFDF7" stroke="{o}" stroke-width="8"/>'
            f'<ellipse cx="314" cy="140" rx="16" ry="52" transform="rotate(12 314 140)" '
            f'fill="#FBCFE8"/>'
            f'<ellipse cx="256" cy="362" rx="108" ry="88" fill="#FFFDF7" '
            f'stroke="{o}" stroke-width="8"/>'
            f'<ellipse cx="256" cy="244" rx="116" ry="96" fill="#FFFDF7" '
            f'stroke="{o}" stroke-width="8"/>'
            f'<circle cx="212" cy="238" r="15" fill="{o}"/>'
            f'<circle cx="207" cy="232" r="5" fill="#FFFFFF"/>'
            f'<circle cx="300" cy="238" r="15" fill="{o}"/>'
            f'<circle cx="295" cy="232" r="5" fill="#FFFFFF"/>'
            f'<ellipse cx="176" cy="264" rx="20" ry="11" fill="#FDA4AF" opacity="0.72"/>'
            f'<ellipse cx="336" cy="264" rx="20" ry="11" fill="#FDA4AF" opacity="0.72"/>'
            f'<ellipse cx="256" cy="256" rx="10" ry="7" fill="#FB7185"/>'
            f'<path d="M238 272 Q247 282 256 270 Q265 282 274 272" fill="none" '
            f'stroke="{o}" stroke-width="5" stroke-linecap="round"/>'
            f'<circle cx="256" cy="348" r="22" fill="#BAE6FD" stroke="{o}" stroke-width="5"/>'
            f"</g>"
        )
    if part_id == "pet_fox_star":
        return (
            f'<g id="pet_companion">'
            f'<path d="M332 418 Q438 400 444 306 Q436 250 388 264 Q366 328 318 368 Z" '
            f'fill="#FB923C" stroke="{o}" stroke-width="8" stroke-linejoin="round"/>'
            f'<path d="M402 268 Q438 266 440 302 Q414 316 392 296 Z" fill="#FFFDF7"/>'
            f'<path d="M148 214 L132 98 L224 156 Z" fill="#FB923C" stroke="{o}" '
            f'stroke-width="8" stroke-linejoin="round"/>'
            f'<path d="M154 192 L146 122 L204 158 Z" fill="#FEF3C7"/>'
            f'<path d="M364 214 L380 98 L288 156 Z" fill="#FB923C" stroke="{o}" '
            f'stroke-width="8" stroke-linejoin="round"/>'
            f'<path d="M358 192 L366 122 L308 158 Z" fill="#FEF3C7"/>'
            f'<ellipse cx="256" cy="368" rx="96" ry="82" fill="#FB923C" '
            f'stroke="{o}" stroke-width="8"/>'
            f'<ellipse cx="256" cy="378" rx="54" ry="56" fill="#FFFDF7"/>'
            f'<ellipse cx="256" cy="244" rx="116" ry="96" fill="#FB923C" '
            f'stroke="{o}" stroke-width="8"/>'
            f'<path d="M146 256 Q196 244 256 294 Q316 244 366 256 Q344 334 256 334 '
            f'Q168 334 146 256 Z" fill="#FFFDF7"/>'
            f'<circle cx="212" cy="236" r="14" fill="{o}"/>'
            f'<circle cx="207" cy="231" r="4.5" fill="#FFFFFF"/>'
            f'<circle cx="300" cy="236" r="14" fill="{o}"/>'
            f'<circle cx="295" cy="231" r="4.5" fill="#FFFFFF"/>'
            f'<ellipse cx="256" cy="264" rx="11" ry="8" fill="{o}"/>'
            f'<polygon points="256,356 263,371 280,373 267,384 271,400 256,392 '
            f'241,400 245,384 232,373 249,371" fill="#FDE047" stroke="{o}" stroke-width="4"/>'
            f"</g>"
        )
    ear_styles = (
        f'<circle cx="170" cy="148" r="36" fill="{primary}" stroke="{o}" stroke-width="8"/>'
        f'<circle cx="342" cy="148" r="36" fill="{primary}" stroke="{o}" stroke-width="8"/>',
        f'<path d="M150 202 L140 104 L218 156 Z" fill="{primary}" stroke="{o}" stroke-width="8" '
        f'stroke-linejoin="round"/>'
        f'<path d="M362 202 L372 104 L294 156 Z" fill="{primary}" stroke="{o}" stroke-width="8" '
        f'stroke-linejoin="round"/>',
        f'<ellipse cx="144" cy="236" rx="28" ry="58" transform="rotate(14 144 236)" '
        f'fill="{primary}" stroke="{o}" stroke-width="8"/>'
        f'<ellipse cx="368" cy="236" rx="28" ry="58" transform="rotate(-14 368 236)" '
        f'fill="{primary}" stroke="{o}" stroke-width="8"/>',
        f'<circle cx="204" cy="146" r="32" fill="{light}" stroke="{o}" stroke-width="8"/>'
        f'<circle cx="308" cy="146" r="32" fill="{light}" stroke="{o}" stroke-width="8"/>',
    )
    ears = ear_styles[arch % len(ear_styles)]
    cheek = (
        '<ellipse cx="174" cy="264" rx="18" ry="10" fill="#FDA4AF" opacity="0.72"/>'
        '<ellipse cx="338" cy="264" rx="18" ry="10" fill="#FDA4AF" opacity="0.72"/>'
    )
    belly = (
        f'<circle cx="256" cy="364" r="24" fill="{accent}" stroke="{o}" stroke-width="4"/>'
        if arch >= 4
        else f'<ellipse cx="256" cy="376" rx="54" ry="52" fill="{cream}"/>'
    )
    return (
        f'<g id="pet_companion">'
        f"{ears}"
        f'<ellipse cx="256" cy="364" rx="96" ry="82" fill="{primary}" '
        f'stroke="{o}" stroke-width="8"/>'
        f"{belly}"
        f'<ellipse cx="256" cy="244" rx="112" ry="94" fill="{primary}" '
        f'stroke="{o}" stroke-width="8"/>'
        f"{cheek}"
        f'<circle cx="214" cy="236" r="14" fill="{o}"/>'
        f'<circle cx="210" cy="231" r="4.5" fill="#FFFFFF"/>'
        f'<circle cx="298" cy="236" r="14" fill="{o}"/>'
        f'<circle cx="294" cy="231" r="4.5" fill="#FFFFFF"/>'
        f'<ellipse cx="256" cy="258" rx="11" ry="8" fill="{o}"/>'
        f"</g>"
    )


def _part_svg(part_id: str, layer: str | None = None) -> str:
    """Return a 512x512 transparent storybook paper-doll layer SVG."""
    primary, light, cream, accent, arch = _storybook_palette(part_id)
    gid = hashlib.sha256(part_id.encode("utf-8")).hexdigest()[:8]
    eff_layer = (layer or "").strip()

    if part_id.startswith("hood_") or eff_layer == "headgear":
        body = _storybook_headgear(part_id, primary, light, cream, accent, arch)
    elif eff_layer == "eyewear":
        body = _storybook_eyewear(primary, light, cream, accent, arch)
    elif eff_layer == "uniform_body":
        body = _storybook_uniform(primary, light, cream, accent, arch)
    elif eff_layer == "cape_back":
        body = _storybook_cape(part_id, primary, light, cream, accent, arch)
    elif eff_layer == "vehicle_frame":
        body = _storybook_vehicle(primary, light, cream, accent, arch)
    elif eff_layer == "hand_prop":
        body = _storybook_hand_prop(part_id, primary, light, cream, accent, arch)
    elif eff_layer == "scene_bg":
        body = _storybook_scene_bg(part_id, primary, light, cream, accent, arch)
    elif eff_layer == "pet_companion":
        body = _storybook_pet(part_id, primary, light, cream, accent, arch)
    else:
        body = _storybook_badge(part_id, primary, light, cream, accent, arch)

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" '
        f'width="512" height="512" role="img" aria-label="{part_id}">\n'
        f"  <defs>\n"
        f'    <linearGradient id="sg_{gid}" x1="0" y1="0" x2="0" y2="1">\n'
        f'      <stop offset="0%" stop-color="{light}"/>\n'
        f'      <stop offset="100%" stop-color="{primary}"/>\n'
        f"    </linearGradient>\n"
        f"  </defs>\n"
        f"  {body}\n</svg>\n"
    )


def _item_svg(item_id: str) -> str:
    """Return a 128x128 cute storybook item SVG."""
    items: dict[str, str] = {
        "treat": (
            '<rect x="24" y="40" width="80" height="48" rx="22" '
            'fill="#F59E0B" stroke="#78350F" stroke-width="5"/>'
            '<circle cx="48" cy="64" r="6" fill="#FEF3C7"/>'
            '<circle cx="80" cy="64" r="6" fill="#FEF3C7"/>'
        ),
        "fish": (
            '<path d="M22 64 Q56 30 92 52 L112 38 L106 64 L112 90 L92 76 Q56 98 22 64 Z" '
            'fill="#38BDF8" stroke="#1E3A8A" stroke-width="5" stroke-linejoin="round"/>'
            '<circle cx="44" cy="58" r="5" fill="#1E293B"/>'
        ),
        "yarn": (
            '<circle cx="64" cy="64" r="36" fill="#F472B6" stroke="#831843" stroke-width="5"/>'
            '<path d="M38 50 Q64 36 90 50 M34 68 Q64 82 94 68 M48 34 Q64 64 48 94" '
            'fill="none" stroke="#FDF2F8" stroke-width="4" stroke-linecap="round"/>'
        ),
        "bottle": (
            '<rect x="46" y="22" width="36" height="14" rx="5" '
            'fill="#3B82F6" stroke="#1E3A8A" stroke-width="4"/>'
            '<rect x="38" y="36" width="52" height="70" rx="14" '
            'fill="#93C5FD" stroke="#1E3A8A" stroke-width="5"/>'
            '<rect x="44" y="56" width="40" height="24" rx="4" fill="#22C55E"/>'
        ),
        "apple": (
            '<path d="M64 36 C44 26 24 44 28 70 C32 96 52 106 64 100 '
            'C76 106 96 96 100 70 C104 44 84 26 64 36 Z" '
            'fill="#EF4444" stroke="#7F1D1D" stroke-width="5"/>'
            '<path d="M64 34 Q76 16 90 22 Q78 36 64 34 Z" '
            'fill="#22C55E" stroke="#14532D" stroke-width="3"/>'
        ),
        "leaf": (
            '<path d="M26 92 Q32 32 98 26 Q94 88 34 94 Z" '
            'fill="#4ADE80" stroke="#14532D" stroke-width="5" stroke-linejoin="round"/>'
            '<path d="M26 94 Q58 62 94 30" fill="none" '
            'stroke="#14532D" stroke-width="4" stroke-linecap="round"/>'
        ),
        "star": (
            '<polygon points="64,18 77,46 108,50 85,72 91,102 64,87 37,102 43,72 20,50 51,46" '
            'fill="#FACC15" stroke="#854D0E" stroke-width="5" stroke-linejoin="round"/>'
        ),
        "cone": (
            '<polygon points="64,20 96,96 32,96" '
            'fill="#FB923C" stroke="#7C2D12" stroke-width="5" stroke-linejoin="round"/>'
            '<rect x="24" y="96" width="80" height="14" rx="5" '
            'fill="#EA580C" stroke="#7C2D12" stroke-width="4"/>'
        ),
        "book": (
            '<rect x="26" y="24" width="76" height="80" rx="10" '
            'fill="#3B82F6" stroke="#1E3A8A" stroke-width="5"/>'
            '<rect x="38" y="24" width="10" height="80" fill="#93C5FD"/>'
            '<rect x="56" y="42" width="34" height="14" rx="4" fill="#FEF08A"/>'
        ),
        "clock": (
            '<circle cx="64" cy="64" r="42" fill="#FFFDF7" stroke="#0284C7" stroke-width="6"/>'
            '<circle cx="64" cy="64" r="5" fill="#334155"/>'
            '<line x1="64" y1="64" x2="64" y2="36" stroke="#4A90E2" '
            'stroke-width="5" stroke-linecap="round"/>'
            '<line x1="64" y1="64" x2="84" y2="64" stroke="#FF8C42" '
            'stroke-width="6" stroke-linecap="round"/>'
        ),
        "cookie": (
            '<circle cx="64" cy="64" r="38" fill="#D97706" stroke="#78350F" stroke-width="5"/>'
            '<circle cx="48" cy="52" r="5" fill="#451A03"/>'
            '<circle cx="76" cy="56" r="5" fill="#451A03"/>'
            '<circle cx="58" cy="78" r="5" fill="#451A03"/>'
        ),
        "cupcake": (
            '<path d="M36 68 L44 104 L84 104 L92 68 Z" fill="#F59E0B" '
            'stroke="#78350F" stroke-width="5"/>'
            '<path d="M28 68 Q32 34 64 34 Q96 34 100 68 Z" fill="#F472B6" '
            'stroke="#831843" stroke-width="5"/>'
            '<circle cx="64" cy="26" r="8" fill="#EF4444" stroke="#7F1D1D" stroke-width="3"/>'
        ),
        "berry": (
            '<circle cx="50" cy="70" r="22" fill="#6366F1" stroke="#312E81" stroke-width="5"/>'
            '<circle cx="78" cy="70" r="22" fill="#4F46E5" stroke="#312E81" stroke-width="5"/>'
            '<path d="M48 48 Q64 24 80 48" fill="none" stroke="#16A34A" '
            'stroke-width="5" stroke-linecap="round"/>'
        ),
        "ribbon": (
            '<path d="M24 42 L64 64 L24 86 Z" fill="#EC4899" stroke="#831843" '
            'stroke-width="5" stroke-linejoin="round"/>'
            '<path d="M104 42 L64 64 L104 86 Z" fill="#EC4899" stroke="#831843" '
            'stroke-width="5" stroke-linejoin="round"/>'
            '<circle cx="64" cy="64" r="12" fill="#FDE047" stroke="#831843" stroke-width="4"/>'
        ),
        "bell": (
            '<path d="M36 86 Q40 34 64 34 Q88 34 92 86 Z" fill="#FACC15" '
            'stroke="#854D0E" stroke-width="5"/>'
            '<rect x="28" y="84" width="72" height="12" rx="6" fill="#EAB308" '
            'stroke="#854D0E" stroke-width="4"/>'
            '<circle cx="64" cy="102" r="8" fill="#854D0E"/>'
        ),
        "ticket": (
            '<rect x="20" y="38" width="88" height="52" rx="10" fill="#38BDF8" '
            'stroke="#0369A1" stroke-width="5"/>'
            '<line x1="82" y1="38" x2="82" y2="90" stroke="#0369A1" '
            'stroke-width="4" stroke-dasharray="6 4"/>'
            '<circle cx="48" cy="64" r="12" fill="#FEF08A"/>'
        ),
        "block": (
            '<rect x="30" y="30" width="68" height="68" rx="12" fill="#FB923C" '
            'stroke="#7C2D12" stroke-width="5"/>'
            '<rect x="44" y="44" width="40" height="40" rx="6" fill="#FFEDD5"/>'
        ),
        "carrot": (
            '<polygon points="36,36 92,56 44,98" fill="#F97316" stroke="#7C2D12" '
            'stroke-width="5" stroke-linejoin="round"/>'
            '<path d="M36 36 L22 22 M36 36 L20 42" stroke="#16A34A" '
            'stroke-width="6" stroke-linecap="round"/>'
        ),
        "helmet": (
            '<path d="M26 78 Q32 30 64 30 Q96 30 102 78 Z" fill="#FACC15" '
            'stroke="#854D0E" stroke-width="5"/>'
            '<rect x="22" y="76" width="84" height="12" rx="6" fill="#EAB308" '
            'stroke="#854D0E" stroke-width="4"/>'
        ),
        "coin": (
            '<circle cx="64" cy="64" r="40" fill="#FACC15" stroke="#854D0E" stroke-width="6"/>'
            '<circle cx="64" cy="64" r="28" fill="none" stroke="#FEF08A" stroke-width="4"/>'
            '<rect x="54" y="48" width="20" height="32" rx="4" fill="#FEF9C3" '
            'stroke="#854D0E" stroke-width="3"/>'
        ),
        "ruler": (
            '<rect x="18" y="44" width="92" height="40" rx="8" fill="#FDE047" '
            'stroke="#854D0E" stroke-width="5"/>'
            '<line x1="36" y1="44" x2="36" y2="62" stroke="#854D0E" stroke-width="4"/>'
            '<line x1="54" y1="44" x2="54" y2="68" stroke="#854D0E" stroke-width="4"/>'
            '<line x1="72" y1="44" x2="72" y2="62" stroke="#854D0E" stroke-width="4"/>'
            '<line x1="90" y1="44" x2="90" y2="68" stroke="#854D0E" stroke-width="4"/>'
        ),
        "pizza": (
            '<circle cx="64" cy="64" r="40" fill="#FCD34D" stroke="#92400E" stroke-width="5"/>'
            '<path d="M64 64 L64 24 A40 40 0 0 1 104 64 Z" fill="#FB7185" '
            'stroke="#92400E" stroke-width="4"/>'
            '<line x1="64" y1="24" x2="64" y2="104" stroke="#92400E" stroke-width="3"/>'
            '<line x1="24" y1="64" x2="104" y2="64" stroke="#92400E" stroke-width="3"/>'
        ),
        "cake": (
            '<rect x="26" y="54" width="76" height="46" rx="10" fill="#FBCFE8" '
            'stroke="#9D174D" stroke-width="5"/>'
            '<path d="M26 66 Q44 78 64 66 Q84 78 102 66" fill="none" '
            'stroke="#F472B6" stroke-width="6"/>'
            '<rect x="59" y="30" width="10" height="24" rx="4" fill="#FDE047" '
            'stroke="#854D0E" stroke-width="3"/>'
        ),
        "waterdrop": (
            '<path d="M64 20 Q96 60 88 86 Q64 108 40 86 Q32 60 64 20 Z" '
            'fill="#38BDF8" stroke="#0369A1" stroke-width="5"/>'
            '<ellipse cx="52" cy="70" rx="6" ry="12" fill="#E0F2FE"/>'
        ),
        "pencil": (
            '<polygon points="28,92 40,66 84,22 102,40 58,84" fill="#FACC15" '
            'stroke="#78350F" stroke-width="5" stroke-linejoin="round"/>'
            '<polygon points="28,92 40,66 58,84" fill="#FDE68A" '
            'stroke="#78350F" stroke-width="4" stroke-linejoin="round"/>'
        ),
        "orange": (
            '<circle cx="64" cy="68" r="36" fill="#FB923C" stroke="#9A3412" stroke-width="5"/>'
            '<path d="M64 32 Q76 18 88 26 Q76 38 64 32 Z" fill="#22C55E" '
            'stroke="#14532D" stroke-width="3"/>'
        ),
        "sticker": (
            '<rect x="24" y="28" width="80" height="72" rx="14" fill="#C084FC" '
            'stroke="#581C87" stroke-width="5"/>'
            '<polygon points="64,42 70,56 86,58 74,68 77,84 64,76 51,84 54,68 42,58 58,56" '
            'fill="#FEF08A"/>'
        ),
        "notebook": (
            '<rect x="28" y="22" width="72" height="84" rx="10" fill="#34D399" '
            'stroke="#065F46" stroke-width="5"/>'
            '<rect x="44" y="38" width="40" height="16" rx="4" fill="#ECFDF5"/>'
            '<line x1="44" y1="70" x2="84" y2="70" stroke="#ECFDF5" stroke-width="5"/>'
        ),
        "eraser": (
            '<rect x="24" y="42" width="80" height="44" rx="10" fill="#F472B6" '
            'stroke="#831843" stroke-width="5"/>'
            '<rect x="24" y="42" width="30" height="44" rx="6" fill="#60A5FA" '
            'stroke="#1E3A8A" stroke-width="4"/>'
        ),
        # ---- 7 Wish-List Animals (expressive storybook icons) ----
        "eagle": (
            '<path d="M12 58 Q30 30 56 48 L72 48 Q98 30 116 58 Q96 74 78 66 L70 96 '
            'Q64 104 58 96 L50 66 Q32 74 12 58 Z" fill="#92400E" stroke="#451A03" '
            'stroke-width="4" stroke-linejoin="round"/>'
            '<circle cx="64" cy="44" r="22" fill="#FFFDF7" stroke="#451A03" stroke-width="4"/>'
            '<path d="M54 46 L74 46 L64 62 Z" fill="#FACC15" stroke="#854D0E" '
            'stroke-width="3" stroke-linejoin="round"/>'
            '<circle cx="55" cy="39" r="4" fill="#1E293B"/>'
            '<circle cx="73" cy="39" r="4" fill="#1E293B"/>'
            '<circle cx="54" cy="38" r="1.4" fill="#FFFFFF"/>'
            '<circle cx="72" cy="38" r="1.4" fill="#FFFFFF"/>'
        ),
        "panda": (
            '<circle cx="34" cy="34" r="15" fill="#1E293B" stroke="#0F172A" stroke-width="3"/>'
            '<circle cx="94" cy="34" r="15" fill="#1E293B" stroke="#0F172A" stroke-width="3"/>'
            '<ellipse cx="64" cy="68" rx="40" ry="36" fill="#FFFFFF" stroke="#1E293B" '
            'stroke-width="5"/>'
            '<ellipse cx="47" cy="64" rx="12" ry="10" transform="rotate(-18 47 64)" '
            'fill="#1E293B"/>'
            '<ellipse cx="81" cy="64" rx="12" ry="10" transform="rotate(18 81 64)" '
            'fill="#1E293B"/>'
            '<circle cx="48" cy="63" r="4" fill="#FFFFFF"/>'
            '<circle cx="80" cy="63" r="4" fill="#FFFFFF"/>'
            '<ellipse cx="64" cy="77" rx="7" ry="5" fill="#1E293B"/>'
            '<path d="M56 85 Q64 92 72 85" fill="none" stroke="#1E293B" stroke-width="3.5" '
            'stroke-linecap="round"/>'
            '<path d="M90 98 L108 76 Q116 88 98 96 Z" fill="#22C55E" stroke="#14532D" '
            'stroke-width="2.5"/>'
        ),
        "sheep": (
            '<circle cx="40" cy="40" r="18" fill="#FFFDF7" stroke="#64748B" stroke-width="3.5"/>'
            '<circle cx="64" cy="30" r="20" fill="#FFFDF7" stroke="#64748B" stroke-width="3.5"/>'
            '<circle cx="88" cy="40" r="18" fill="#FFFDF7" stroke="#64748B" stroke-width="3.5"/>'
            '<circle cx="30" cy="64" r="18" fill="#FFFDF7" stroke="#64748B" stroke-width="3.5"/>'
            '<circle cx="98" cy="64" r="18" fill="#FFFDF7" stroke="#64748B" stroke-width="3.5"/>'
            '<circle cx="44" cy="92" r="17" fill="#FFFDF7" stroke="#64748B" stroke-width="3.5"/>'
            '<circle cx="84" cy="92" r="17" fill="#FFFDF7" stroke="#64748B" stroke-width="3.5"/>'
            '<circle cx="64" cy="96" r="16" fill="#FFFDF7" stroke="#64748B" stroke-width="3.5"/>'
            '<ellipse cx="26" cy="58" rx="14" ry="8" transform="rotate(24 26 58)" '
            'fill="#334155"/>'
            '<ellipse cx="102" cy="58" rx="14" ry="8" transform="rotate(-24 102 58)" '
            'fill="#334155"/>'
            '<ellipse cx="64" cy="66" rx="28" ry="26" fill="#334155" stroke="#1E293B" '
            'stroke-width="4"/>'
            '<circle cx="53" cy="60" r="5" fill="#FFFFFF"/>'
            '<circle cx="75" cy="60" r="5" fill="#FFFFFF"/>'
            '<circle cx="54" cy="60" r="2.2" fill="#0F172A"/>'
            '<circle cx="74" cy="60" r="2.2" fill="#0F172A"/>'
            '<ellipse cx="44" cy="70" rx="6" ry="3.5" fill="#FDA4AF" opacity="0.8"/>'
            '<ellipse cx="84" cy="70" rx="6" ry="3.5" fill="#FDA4AF" opacity="0.8"/>'
            '<path d="M51 74 Q64 88 77 74" fill="#FFFFFF" stroke="#FFFFFF" '
            'stroke-width="2" stroke-linecap="round"/>'
        ),
        "polar_bear": (
            '<circle cx="64" cy="64" r="54" fill="#E0F2FE"/>'
            '<circle cx="36" cy="36" r="13" fill="#FFFFFF" stroke="#64748B" stroke-width="4"/>'
            '<circle cx="92" cy="36" r="13" fill="#FFFFFF" stroke="#64748B" stroke-width="4"/>'
            '<circle cx="36" cy="36" r="6" fill="#BAE6FD"/>'
            '<circle cx="92" cy="36" r="6" fill="#BAE6FD"/>'
            '<ellipse cx="64" cy="68" rx="40" ry="34" fill="#FFFFFF" stroke="#64748B" '
            'stroke-width="5"/>'
            '<ellipse cx="64" cy="76" rx="16" ry="12" fill="#F0F9FF"/>'
            '<circle cx="48" cy="60" r="5" fill="#1E293B"/>'
            '<circle cx="80" cy="60" r="5" fill="#1E293B"/>'
            '<ellipse cx="64" cy="73" rx="7" ry="5" fill="#1E293B"/>'
            '<path d="M56 82 Q64 88 72 82" fill="none" stroke="#334155" stroke-width="3.5" '
            'stroke-linecap="round"/>'
            '<ellipse cx="39" cy="71" rx="7" ry="4" fill="#FBCFE8" opacity="0.8"/>'
            '<ellipse cx="89" cy="71" rx="7" ry="4" fill="#FBCFE8" opacity="0.8"/>'
        ),
        "penguin": (
            '<ellipse cx="50" cy="106" rx="12" ry="6" fill="#FB923C" stroke="#9A3412" '
            'stroke-width="3"/>'
            '<ellipse cx="78" cy="106" rx="12" ry="6" fill="#FB923C" stroke="#9A3412" '
            'stroke-width="3"/>'
            '<ellipse cx="26" cy="70" rx="10" ry="22" transform="rotate(20 26 70)" '
            'fill="#1E293B"/>'
            '<ellipse cx="102" cy="70" rx="10" ry="22" transform="rotate(-20 102 70)" '
            'fill="#1E293B"/>'
            '<ellipse cx="64" cy="64" rx="36" ry="42" fill="#1E293B" stroke="#0F172A" '
            'stroke-width="4"/>'
            '<ellipse cx="64" cy="74" rx="24" ry="28" fill="#FFFFFF"/>'
            '<circle cx="51" cy="46" r="8" fill="#FFFFFF"/>'
            '<circle cx="77" cy="46" r="8" fill="#FFFFFF"/>'
            '<circle cx="52" cy="46" r="4" fill="#0F172A"/>'
            '<circle cx="76" cy="46" r="4" fill="#0F172A"/>'
            '<polygon points="55,55 73,55 64,67" fill="#FB923C" stroke="#9A3412" '
            'stroke-width="2.5" stroke-linejoin="round"/>'
        ),
        "taiwan_black_bear": (
            '<circle cx="36" cy="30" r="12" fill="#1F2937" stroke="#0F172A" stroke-width="4"/>'
            '<circle cx="92" cy="30" r="12" fill="#1F2937" stroke="#0F172A" stroke-width="4"/>'
            '<ellipse cx="64" cy="96" rx="34" ry="22" fill="#1F2937" stroke="#0F172A" '
            'stroke-width="4"/>'
            '<path d="M44 82 L64 106 L84 82" fill="none" stroke="#FFFFFF" '
            'stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/>'
            '<ellipse cx="64" cy="56" rx="34" ry="28" fill="#1F2937" stroke="#0F172A" '
            'stroke-width="4"/>'
            '<ellipse cx="64" cy="65" rx="14" ry="10" fill="#92400E" opacity="0.85"/>'
            '<circle cx="50" cy="50" r="4.5" fill="#FFFFFF"/>'
            '<circle cx="78" cy="50" r="4.5" fill="#FFFFFF"/>'
            '<circle cx="50" cy="50" r="2.2" fill="#0F172A"/>'
            '<circle cx="78" cy="50" r="2.2" fill="#0F172A"/>'
            '<ellipse cx="64" cy="62" rx="6" ry="4" fill="#0F172A"/>'
            '<path d="M57 69 Q64 74 71 69" fill="none" stroke="#FFFBEB" stroke-width="3" '
            'stroke-linecap="round"/>'
        ),
        "reindeer": (
            '<path d="M44 42 L34 14 M38 26 L24 22 M40 32 L46 18" stroke="#78350F" '
            'stroke-width="5" stroke-linecap="round"/>'
            '<path d="M84 42 L94 14 M90 26 L104 22 M88 32 L82 18" stroke="#78350F" '
            'stroke-width="5" stroke-linecap="round"/>'
            '<ellipse cx="28" cy="52" rx="13" ry="7" transform="rotate(-16 28 52)" '
            'fill="#B45309" stroke="#78350F" stroke-width="3"/>'
            '<ellipse cx="100" cy="52" rx="13" ry="7" transform="rotate(16 100 52)" '
            'fill="#B45309" stroke="#78350F" stroke-width="3"/>'
            '<ellipse cx="64" cy="70" rx="36" ry="34" fill="#D97706" stroke="#78350F" '
            'stroke-width="4.5"/>'
            '<ellipse cx="64" cy="82" rx="20" ry="15" fill="#FDE68A"/>'
            '<circle cx="49" cy="62" r="5" fill="#1E293B"/>'
            '<circle cx="79" cy="62" r="5" fill="#1E293B"/>'
            '<circle cx="48" cy="61" r="1.8" fill="#FFFFFF"/>'
            '<circle cx="78" cy="61" r="1.8" fill="#FFFFFF"/>'
            '<circle cx="64" cy="79" r="9" fill="#EF4444" stroke="#991B1B" stroke-width="3"/>'
            '<circle cx="61" cy="76" r="2.8" fill="#FECACA"/>'
            '<path d="M55 90 Q64 96 73 90" fill="none" stroke="#78350F" stroke-width="3.2" '
            'stroke-linecap="round"/>'
        ),
        # ---- Additional English Vocabulary Items ----
        "cat": (
            '<path d="M32 52 L28 22 L54 38 Z" fill="#FB923C" stroke="#7C2D12" stroke-width="4"/>'
            '<path d="M96 52 L100 22 L74 38 Z" fill="#FB923C" stroke="#7C2D12" stroke-width="4"/>'
            '<ellipse cx="64" cy="70" rx="38" ry="32" fill="#FDBA74" stroke="#7C2D12" '
            'stroke-width="4.5"/>'
            '<circle cx="50" cy="64" r="5" fill="#1E293B"/>'
            '<circle cx="78" cy="64" r="5" fill="#1E293B"/>'
            '<polygon points="59,74 69,74 64,80" fill="#FB7185"/>'
            '<path d="M22 68 L40 70 M22 78 L40 76 M106 68 L88 70 M106 78 L88 76" '
            'stroke="#7C2D12" stroke-width="3" stroke-linecap="round"/>'
        ),
        "dog": (
            '<ellipse cx="26" cy="68" rx="12" ry="24" fill="#92400E" stroke="#451A03" '
            'stroke-width="4"/>'
            '<ellipse cx="102" cy="68" rx="12" ry="24" fill="#92400E" stroke="#451A03" '
            'stroke-width="4"/>'
            '<ellipse cx="64" cy="66" rx="36" ry="34" fill="#F59E0B" stroke="#78350F" '
            'stroke-width="4.5"/>'
            '<ellipse cx="64" cy="78" rx="18" ry="13" fill="#FEF3C7"/>'
            '<circle cx="50" cy="58" r="5" fill="#1E293B"/>'
            '<circle cx="78" cy="58" r="5" fill="#1E293B"/>'
            '<ellipse cx="64" cy="74" rx="7" ry="5" fill="#1E293B"/>'
            '<path d="M56 84 Q64 90 72 84" fill="none" stroke="#78350F" stroke-width="3"/>'
        ),
        "bird": (
            '<ellipse cx="62" cy="68" rx="34" ry="28" fill="#38BDF8" stroke="#0369A1" '
            'stroke-width="4.5"/>'
            '<path d="M94 60 L114 66 L94 74 Z" fill="#FACC15" stroke="#854D0E" stroke-width="3"/>'
            '<path d="M36 66 Q58 50 76 68 Q56 84 36 66 Z" fill="#0284C7"/>'
            '<circle cx="76" cy="56" r="5" fill="#1E293B"/>'
            '<circle cx="77" cy="55" r="1.6" fill="#FFFFFF"/>'
        ),
        "duck": (
            '<ellipse cx="60" cy="78" rx="36" ry="24" fill="#FACC15" stroke="#854D0E" '
            'stroke-width="4.5"/>'
            '<circle cx="78" cy="48" r="22" fill="#FDE047" stroke="#854D0E" stroke-width="4.5"/>'
            '<ellipse cx="102" cy="52" rx="13" ry="7" fill="#FB923C" stroke="#9A3412" '
            'stroke-width="3"/>'
            '<circle cx="82" cy="43" r="4.5" fill="#1E293B"/>'
        ),
        "bear": (
            '<circle cx="36" cy="36" r="14" fill="#B45309" stroke="#78350F" stroke-width="4"/>'
            '<circle cx="92" cy="36" r="14" fill="#B45309" stroke="#78350F" stroke-width="4"/>'
            '<ellipse cx="64" cy="68" rx="38" ry="34" fill="#B45309" stroke="#451A03" '
            'stroke-width="4.5"/>'
            '<ellipse cx="64" cy="78" rx="16" ry="12" fill="#FDE68A"/>'
            '<circle cx="49" cy="60" r="5" fill="#1E293B"/>'
            '<circle cx="79" cy="60" r="5" fill="#1E293B"/>'
            '<ellipse cx="64" cy="74" rx="6" ry="4.5" fill="#1E293B"/>'
        ),
        "frog": (
            '<circle cx="42" cy="40" r="15" fill="#4ADE80" stroke="#166534" stroke-width="4"/>'
            '<circle cx="86" cy="40" r="15" fill="#4ADE80" stroke="#166534" stroke-width="4"/>'
            '<ellipse cx="64" cy="70" rx="42" ry="30" fill="#22C55E" stroke="#166534" '
            'stroke-width="4.5"/>'
            '<circle cx="42" cy="40" r="6" fill="#FFFFFF"/>'
            '<circle cx="86" cy="40" r="6" fill="#FFFFFF"/>'
            '<circle cx="42" cy="40" r="3" fill="#0F172A"/>'
            '<circle cx="86" cy="40" r="3" fill="#0F172A"/>'
            '<path d="M44 74 Q64 90 84 74" fill="none" stroke="#166534" stroke-width="4" '
            'stroke-linecap="round"/>'
        ),
        "milk": (
            '<polygon points="40,36 64,20 88,36 88,104 40,104" fill="#FFFFFF" stroke="#0284C7" '
            'stroke-width="5" stroke-linejoin="round"/>'
            '<rect x="40" y="60" width="48" height="24" fill="#BAE6FD"/>'
            '<rect x="48" y="66" width="32" height="12" rx="4" fill="#0284C7"/>'
        ),
        "bread": (
            '<path d="M24 60 Q24 28 64 28 Q104 28 104 60 L98 98 Q98 104 88 104 L40 104 '
            'Q30 104 30 98 Z" fill="#F59E0B" stroke="#78350F" stroke-width="5"/>'
            '<path d="M36 62 Q36 40 64 40 Q92 40 92 62 L88 94 L40 94 Z" fill="#FEF3C7"/>'
        ),
        "egg": (
            '<path d="M64 22 C88 22 98 56 98 76 C98 96 82 106 64 106 C46 106 30 96 30 76 '
            'C30 56 40 22 64 22 Z" fill="#FFFDF7" stroke="#A16207" stroke-width="5"/>'
            '<ellipse cx="52" cy="58" rx="8" ry="14" fill="#FEF3C7" opacity="0.8"/>'
        ),
        "soup": (
            '<path d="M20 62 L108 62 Q100 102 64 102 Q28 102 20 62 Z" fill="#FB923C" '
            'stroke="#7C2D12" stroke-width="5"/>'
            '<ellipse cx="64" cy="62" rx="44" ry="10" fill="#FDE68A" stroke="#7C2D12" '
            'stroke-width="4"/>'
            '<path d="M46 42 Q40 30 48 20 M64 42 Q58 30 66 20 M82 42 Q76 30 84 20" '
            'fill="none" stroke="#94A3B8" stroke-width="4" stroke-linecap="round"/>'
        ),
        "banana": (
            '<path d="M32 30 Q26 84 96 96 Q84 74 64 62 Q48 52 44 26 Z" fill="#FACC15" '
            'stroke="#854D0E" stroke-width="5" stroke-linejoin="round"/>'
        ),
        "sun": (
            '<circle cx="64" cy="64" r="28" fill="#FACC15" stroke="#B45309" stroke-width="5"/>'
            '<path d="M64 14 L64 26 M64 102 L64 114 M14 64 L26 64 M102 64 L114 64 '
            'M28 28 L37 37 M91 91 L100 100 M100 28 L91 37 M37 91 L28 100" '
            'stroke="#F59E0B" stroke-width="6" stroke-linecap="round"/>'
        ),
        "rain": (
            '<path d="M28 62 Q22 40 44 38 Q52 20 76 26 Q98 28 98 52 Q112 58 100 70 L32 70 Z" '
            'fill="#CBD5E1" stroke="#475569" stroke-width="4"/>'
            '<path d="M44 82 L38 98 M64 82 L58 98 M84 82 L78 98" stroke="#38BDF8" '
            'stroke-width="6" stroke-linecap="round"/>'
        ),
        "cloud": (
            '<path d="M26 78 Q16 54 40 50 Q50 26 78 34 Q102 36 102 60 Q116 68 102 82 '
            'L32 82 Z" fill="#FFFFFF" stroke="#60A5FA" stroke-width="5" stroke-linejoin="round"/>'
        ),
        "wind": (
            '<path d="M18 46 L82 46 Q96 46 96 34 Q96 24 84 24" fill="none" stroke="#38BDF8" '
            'stroke-width="7" stroke-linecap="round"/>'
            '<path d="M24 68 L96 68 Q110 68 110 80 Q110 90 98 90" fill="none" stroke="#0284C7" '
            'stroke-width="7" stroke-linecap="round"/>'
            '<path d="M18 88 L64 88" fill="none" stroke="#7DD3FC" stroke-width="7" '
            'stroke-linecap="round"/>'
        ),
        "rainbow": (
            '<path d="M16 94 A48 48 0 0 1 112 94" fill="none" stroke="#EF4444" stroke-width="10"/>'
            '<path d="M26 94 A38 38 0 0 1 102 94" fill="none" stroke="#FACC15" stroke-width="10"/>'
            '<path d="M36 94 A28 28 0 0 1 92 94" fill="none" stroke="#22C55E" stroke-width="10"/>'
            '<path d="M46 94 A18 18 0 0 1 82 94" fill="none" stroke="#3B82F6" stroke-width="10"/>'
        ),
        "moon": (
            '<path d="M78 24 A42 42 0 1 0 100 84 A32 32 0 1 1 78 24 Z" fill="#FDE047" '
            'stroke="#B45309" stroke-width="5" stroke-linejoin="round"/>'
        ),
        "bed": (
            '<rect x="16" y="64" width="96" height="28" rx="6" fill="#60A5FA" '
            'stroke="#1E3A8A" stroke-width="4.5"/>'
            '<rect x="20" y="48" width="26" height="18" rx="6" fill="#FFFFFF" '
            'stroke="#1E3A8A" stroke-width="4"/>'
            '<path d="M16 40 L16 102 M112 58 L112 102" stroke="#92400E" stroke-width="7" '
            'stroke-linecap="round"/>'
        ),
        "chair": (
            '<rect x="34" y="24" width="12" height="48" rx="4" fill="#D97706" '
            'stroke="#78350F" stroke-width="4"/>'
            '<rect x="34" y="64" width="60" height="14" rx="4" fill="#F59E0B" '
            'stroke="#78350F" stroke-width="4"/>'
            '<path d="M40 78 L40 104 M88 78 L88 104" stroke="#78350F" stroke-width="7" '
            'stroke-linecap="round"/>'
        ),
        "cup": (
            '<rect x="28" y="38" width="58" height="58" rx="10" fill="#93C5FD" '
            'stroke="#1E3A8A" stroke-width="5"/>'
            '<path d="M86 50 Q108 50 108 66 Q108 82 86 82" fill="none" stroke="#1E3A8A" '
            'stroke-width="6"/>'
        ),
        "lamp": (
            '<polygon points="36,56 50,24 78,24 92,56" fill="#FDE047" stroke="#854D0E" '
            'stroke-width="4.5" stroke-linejoin="round"/>'
            '<line x1="64" y1="56" x2="64" y2="96" stroke="#78350F" stroke-width="7"/>'
            '<rect x="40" y="94" width="48" height="12" rx="6" fill="#92400E"/>'
        ),
        "key": (
            '<circle cx="42" cy="64" r="22" fill="none" stroke="#FACC15" stroke-width="10"/>'
            '<circle cx="42" cy="64" r="22" fill="none" stroke="#854D0E" stroke-width="3"/>'
            '<path d="M64 64 L108 64 M92 64 L92 80 M104 64 L104 80" stroke="#FACC15" '
            'stroke-width="8" stroke-linecap="round"/>'
        ),
        "bag": (
            '<path d="M44 46 Q44 22 64 22 Q84 22 84 46" fill="none" stroke="#0F766E" '
            'stroke-width="7"/>'
            '<rect x="24" y="44" width="80" height="60" rx="16" fill="#14B8A6" '
            'stroke="#0F766E" stroke-width="5"/>'
            '<rect x="42" y="64" width="44" height="22" rx="6" fill="#99F6E4"/>'
        ),
        "circle": (
            '<circle cx="64" cy="64" r="42" fill="#60A5FA" stroke="#1E3A8A" stroke-width="6"/>'
        ),
        "square": (
            '<rect x="24" y="24" width="80" height="80" rx="8" fill="#4ADE80" '
            'stroke="#166534" stroke-width="6"/>'
        ),
        "triangle": (
            '<polygon points="64,20 108,100 20,100" fill="#FACC15" stroke="#854D0E" '
            'stroke-width="6" stroke-linejoin="round"/>'
        ),
        "heart": (
            '<path d="M64 104 C20 76 18 38 42 28 C54 22 64 36 64 40 C64 36 74 22 86 28 '
            'C110 38 108 76 64 104 Z" fill="#F43F5E" stroke="#881337" stroke-width="5"/>'
        ),
        "hat": (
            '<path d="M26 78 Q34 32 64 32 Q94 32 102 78 Z" fill="#3B82F6" stroke="#1E3A8A" '
            'stroke-width="5"/>'
            '<ellipse cx="64" cy="80" rx="48" ry="12" fill="#1D4ED8" stroke="#1E3A8A" '
            'stroke-width="4"/>'
        ),
        "coat": (
            '<path d="M40 28 L20 58 L36 68 L36 102 L92 102 L92 68 L108 58 L88 28 Z" '
            'fill="#FB7185" stroke="#881337" stroke-width="5" stroke-linejoin="round"/>'
            '<line x1="64" y1="36" x2="64" y2="102" stroke="#881337" stroke-width="4"/>'
        ),
        "shoe": (
            '<path d="M26 42 L56 42 L64 74 L106 78 Q112 96 98 98 L24 98 Z" fill="#38BDF8" '
            'stroke="#0369A1" stroke-width="5" stroke-linejoin="round"/>'
            '<rect x="24" y="88" width="82" height="10" rx="4" fill="#FFFFFF"/>'
        ),
        "sock": (
            '<path d="M46 22 L76 22 L76 74 L100 84 Q104 102 84 104 L52 94 Q44 88 46 74 Z" '
            'fill="#FDE047" stroke="#854D0E" stroke-width="5" stroke-linejoin="round"/>'
            '<rect x="46" y="28" width="30" height="12" fill="#EF4444"/>'
        ),
        "glasses": (
            '<rect x="14" y="46" width="42" height="32" rx="12" fill="#BAE6FD" '
            'stroke="#1E293B" stroke-width="6"/>'
            '<rect x="72" y="46" width="42" height="32" rx="12" fill="#BAE6FD" '
            'stroke="#1E293B" stroke-width="6"/>'
            '<line x1="56" y1="62" x2="72" y2="62" stroke="#1E293B" stroke-width="6"/>'
        ),
        "scarf": (
            '<rect x="24" y="40" width="80" height="24" rx="12" fill="#EF4444" '
            'stroke="#7F1D1D" stroke-width="4.5"/>'
            '<rect x="66" y="54" width="24" height="52" rx="8" fill="#EF4444" '
            'stroke="#7F1D1D" stroke-width="4.5"/>'
            '<line x1="66" y1="78" x2="90" y2="78" stroke="#FDE047" stroke-width="5"/>'
        ),
        "bus": (
            '<rect x="16" y="34" width="96" height="58" rx="12" fill="#FACC15" '
            'stroke="#854D0E" stroke-width="5"/>'
            '<rect x="26" y="44" width="24" height="20" rx="4" fill="#BAE6FD"/>'
            '<rect x="56" y="44" width="24" height="20" rx="4" fill="#BAE6FD"/>'
            '<rect x="86" y="44" width="18" height="20" rx="4" fill="#BAE6FD"/>'
            '<circle cx="38" cy="94" r="11" fill="#1E293B"/>'
            '<circle cx="90" cy="94" r="11" fill="#1E293B"/>'
        ),
        "train": (
            '<rect x="28" y="24" width="72" height="72" rx="16" fill="#3B82F6" '
            'stroke="#1E3A8A" stroke-width="5"/>'
            '<rect x="40" y="38" width="48" height="26" rx="6" fill="#BAE6FD"/>'
            '<circle cx="44" cy="80" r="6" fill="#FDE047"/>'
            '<circle cx="84" cy="80" r="6" fill="#FDE047"/>'
            '<line x1="22" y1="104" x2="106" y2="104" stroke="#475569" stroke-width="6"/>'
        ),
        "bike": (
            '<circle cx="32" cy="82" r="20" fill="none" stroke="#1E293B" stroke-width="6"/>'
            '<circle cx="96" cy="82" r="20" fill="none" stroke="#1E293B" stroke-width="6"/>'
            '<path d="M32 82 L56 54 L84 54 L96 82 M56 54 L64 82 L32 82 M84 54 L80 38" '
            'fill="none" stroke="#EF4444" stroke-width="5" stroke-linecap="round" '
            'stroke-linejoin="round"/>'
        ),
        "boat": (
            '<polygon points="64,22 64,68 96,68" fill="#FFFFFF" stroke="#0369A1" '
            'stroke-width="4" stroke-linejoin="round"/>'
            '<path d="M18 74 L110 74 L94 98 L34 98 Z" fill="#FB923C" stroke="#7C2D12" '
            'stroke-width="5" stroke-linejoin="round"/>'
            '<line x1="64" y1="22" x2="64" y2="74" stroke="#7C2D12" stroke-width="5"/>'
        ),
        "plane": (
            '<path d="M18 64 L54 56 L72 20 L86 24 L76 56 L108 58 L114 66 L76 74 L86 104 '
            'L72 108 L54 72 L18 70 Z" fill="#38BDF8" stroke="#0369A1" stroke-width="4.5" '
            'stroke-linejoin="round"/>'
        ),
        "car": (
            '<path d="M22 64 L34 40 L90 40 L104 64 L110 66 L110 88 L18 88 L18 66 Z" '
            'fill="#EF4444" stroke="#7F1D1D" stroke-width="5" stroke-linejoin="round"/>'
            '<rect x="40" y="46" width="44" height="18" rx="4" fill="#BAE6FD"/>'
            '<circle cx="38" cy="90" r="12" fill="#1E293B"/>'
            '<circle cx="90" cy="90" r="12" fill="#1E293B"/>'
        ),
        "eye": (
            '<path d="M14 64 Q64 20 114 64 Q64 108 14 64 Z" fill="#FFFFFF" stroke="#1E293B" '
            'stroke-width="5"/>'
            '<circle cx="64" cy="64" r="18" fill="#3B82F6"/>'
            '<circle cx="64" cy="64" r="8" fill="#0F172A"/>'
            '<circle cx="58" cy="58" r="4" fill="#FFFFFF"/>'
        ),
        "ear": (
            '<path d="M44 26 Q86 20 88 60 Q88 94 58 102 Q42 104 42 88 Q54 88 54 72 '
            'Q54 58 68 58" fill="#FED7AA" stroke="#9A3412" stroke-width="5" '
            'stroke-linecap="round"/>'
        ),
        "hand": (
            '<path d="M44 96 L44 52 Q44 40 52 40 L52 62 M52 40 L52 28 Q52 18 62 18 L62 60 '
            'M62 24 Q62 14 72 14 L72 60 M72 30 Q72 22 82 22 L82 66 Q94 64 96 76 '
            'L84 96 Q64 108 44 96 Z" fill="#FED7AA" stroke="#9A3412" stroke-width="4.5" '
            'stroke-linejoin="round"/>'
        ),
        "foot": (
            '<path d="M48 22 L76 22 L78 70 Q106 78 102 96 Q96 106 60 100 Q42 96 42 74 Z" '
            'fill="#FED7AA" stroke="#9A3412" stroke-width="5" stroke-linejoin="round"/>'
        ),
        "nose": (
            '<path d="M64 26 L56 76 Q42 88 56 96 Q64 100 72 96 Q86 88 72 76 Z" '
            'fill="#FED7AA" stroke="#9A3412" stroke-width="5" stroke-linejoin="round"/>'
        ),
        "mouth": (
            '<path d="M22 60 Q64 46 106 60 Q90 96 64 96 Q38 96 22 60 Z" fill="#FB7185" '
            'stroke="#881337" stroke-width="5"/>'
            '<path d="M36 62 Q64 56 92 62" fill="none" stroke="#FFFFFF" stroke-width="7"/>'
        ),
        "park": (
            '<rect x="56" y="66" width="16" height="36" rx="4" fill="#92400E"/>'
            '<circle cx="64" cy="48" r="28" fill="#4ADE80" stroke="#166534" stroke-width="5"/>'
            '<rect x="18" y="96" width="92" height="12" rx="6" fill="#22C55E"/>'
        ),
        "school": (
            '<polygon points="64,18 110,48 18,48" fill="#EF4444" stroke="#7F1D1D" '
            'stroke-width="4.5" stroke-linejoin="round"/>'
            '<rect x="24" y="48" width="80" height="56" rx="6" fill="#FEF3C7" '
            'stroke="#78350F" stroke-width="4.5"/>'
            '<rect x="52" y="74" width="24" height="30" rx="4" fill="#92400E"/>'
            '<circle cx="64" cy="36" r="6" fill="#FDE047"/>'
        ),
        "library": (
            '<rect x="22" y="34" width="84" height="70" rx="8" fill="#C4B5FD" '
            'stroke="#4C1D95" stroke-width="5"/>'
            '<rect x="34" y="50" width="14" height="40" rx="3" fill="#EF4444"/>'
            '<rect x="54" y="50" width="14" height="40" rx="3" fill="#3B82F6"/>'
            '<rect x="74" y="50" width="18" height="40" rx="3" fill="#FACC15"/>'
        ),
        "shop": (
            '<rect x="22" y="50" width="84" height="54" rx="6" fill="#FFFBEB" '
            'stroke="#9A3412" stroke-width="5"/>'
            '<path d="M16 50 L24 26 L104 26 L112 50 Z" fill="#FB7185" stroke="#881337" '
            'stroke-width="4.5" stroke-linejoin="round"/>'
            '<rect x="36" y="64" width="32" height="24" rx="4" fill="#BAE6FD"/>'
            '<rect x="76" y="64" width="18" height="40" rx="3" fill="#F59E0B"/>'
        ),
        "bridge": (
            '<rect x="14" y="56" width="100" height="14" rx="4" fill="#92400E" '
            'stroke="#451A03" stroke-width="4"/>'
            '<path d="M22 70 A22 22 0 0 1 62 70 M66 70 A22 22 0 0 1 106 70" '
            'fill="none" stroke="#92400E" stroke-width="7"/>'
            '<path d="M14 96 Q64 84 114 96" fill="none" stroke="#38BDF8" stroke-width="8"/>'
        ),
        "station": (
            '<rect x="20" y="42" width="88" height="60" rx="8" fill="#E0F2FE" '
            'stroke="#0369A1" stroke-width="5"/>'
            '<rect x="16" y="28" width="96" height="18" rx="6" fill="#0284C7"/>'
            '<circle cx="64" cy="64" r="14" fill="#FFFFFF" stroke="#0369A1" stroke-width="4"/>'
            '<line x1="64" y1="64" x2="64" y2="55" stroke="#0369A1" stroke-width="3"/>'
            '<line x1="64" y1="64" x2="72" y2="64" stroke="#0369A1" stroke-width="3"/>'
        ),
    }
    shape = items.get(item_id, items["treat"])
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" '
        f'width="128" height="128" role="img" aria-label="{item_id}">\n  {shape}\n</svg>\n'
    )


def _is_curated_webp_svg(path: Path) -> bool:
    """Return True if path already holds a curated WebP-in-SVG illustration."""
    if not path.is_file():
        return False
    try:
        return "data:image/webp;base64," in path.read_text(encoding="utf-8")
    except OSError:
        return False


def _write_chime_wav(dest: Path, freq_hz: float, duration_sec: float) -> None:
    """Write a gentle 22.05 kHz mono 16-bit PCM WAV chime using stdlib wave."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 22050
    num_samples = max(1, int(sample_rate * duration_sec))
    frames = bytearray()
    for i in range(num_samples):
        t = i / sample_rate
        envelope = math.sin(math.pi * min(1.0, i / num_samples))
        sample = int(0.25 * envelope * math.sin(2.0 * math.pi * freq_hz * t) * 32767)
        frames.extend(struct.pack("<h", sample))
    with wave.open(str(dest), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(bytes(frames))


def _write_equip_pop_wav(dest: Path) -> None:
    """Synthesize a cheerful upward bubble-pop WAV cue using pure stdlib."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 22050
    duration_sec = 0.14
    num_samples = int(sample_rate * duration_sec)
    frames = bytearray()
    phase = 0.0
    for i in range(num_samples):
        progress = i / max(1, num_samples - 1)
        # Rising pitch sweep from 520 Hz to 1080 Hz with soft overtone
        freq = 520.0 + 560.0 * (progress**0.75)
        phase += 2.0 * math.pi * freq / sample_rate
        attack = min(1.0, i / (0.012 * sample_rate))
        decay = (1.0 - progress) ** 1.4
        env = attack * decay
        val = 0.28 * env * (0.8 * math.sin(phase) + 0.2 * math.sin(2.0 * phase))
        frames.extend(struct.pack("<h", max(-32767, min(32767, int(val * 32767)))))
    with wave.open(str(dest), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(bytes(frames))


def _write_gift_open_wav(dest: Path) -> None:
    """Synthesize a sparkling ascending arpeggio chime WAV cue using pure stdlib."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 22050
    duration_sec = 0.68
    num_samples = int(sample_rate * duration_sec)
    notes = [
        (0.00, 523.25),   # C5
        (0.09, 659.25),   # E5
        (0.18, 783.99),   # G5
        (0.27, 1046.50),  # C6
        (0.36, 1318.51),  # E6
    ]
    frames = bytearray()
    for i in range(num_samples):
        t = i / sample_rate
        mix = 0.0
        for start_t, freq in notes:
            if t >= start_t:
                dt = t - start_t
                attack = min(1.0, dt / 0.015)
                decay = math.exp(-dt * 5.2)
                mix += attack * decay * (
                    0.75 * math.sin(2.0 * math.pi * freq * dt)
                    + 0.25 * math.sin(4.0 * math.pi * freq * dt)
                )
        sample = max(-32767, min(32767, int(0.22 * mix * 32767)))
        frames.extend(struct.pack("<h", sample))
    with wave.open(str(dest), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(bytes(frames))


def generate_all_placeholders(world_dir: Path = DEFAULT_WORLD_DIR) -> list[Path]:
    """Generate all placeholder SVGs and WAV SFX under world_registry/assets/."""
    assets_dir = world_dir / "assets"
    written: list[Path] = []

    char_palette: dict[str, tuple[str, str, str | None, str]] = {
        "captain_milo": ("#FDE68A", "#F59E0B", "#F59E0B", "★"),
        "patrol_blue": ("#DBEAFE", "#3B82F6", "#3B82F6", "P"),
        "fire_red": ("#FEE2E2", "#EF4444", "#EF4444", "F"),
        "builder_yellow": ("#FFEDD5", "#F97316", "#F59E0B", "B"),
        "sky_pink": ("#FCE7F3", "#EC4899", "#EC4899", "S"),
        "eco_green": ("#DCFCE7", "#22C55E", "#22C55E", "E"),
    }

    chars_data: dict[str, Any] = json.loads(
        (world_dir / "characters.json").read_text(encoding="utf-8")
    )
    for char_id, char_obj in chars_data.items():
        out = assets_dir / str(char_obj["asset_path"])
        out.parent.mkdir(parents=True, exist_ok=True)
        if _is_curated_webp_svg(out):
            written.append(out)
            continue
        if char_id == "red_panda":
            svg_text = _red_panda_svg(
                name=str(char_obj.get("display_name", char_id)),
                accent_color=str(char_obj.get("theme_color", "#D95D39")),
            )
        else:
            fur, accent, hat, badge = char_palette.get(char_id, ("#FDE68A", "#3B82F6", None, "★"))
            svg_text = _cat_svg(
                name=str(char_obj.get("display_name", char_id)),
                fur_color=fur,
                accent_color=accent,
                hat_color=hat,
                badge_text=badge,
            )
        out.write_text(svg_text, encoding="utf-8")
        written.append(out)

    bosses_data: dict[str, Any] = json.loads(
        (world_dir / "bosses.json").read_text(encoding="utf-8")
    )
    for boss_id, boss_obj in bosses_data.items():
        out = assets_dir / str(boss_obj["asset_path"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            _boss_svg(str(boss_obj.get("name_zh", boss_id)), boss_id),
            encoding="utf-8",
        )
        written.append(out)

    biomes_data: dict[str, Any] = json.loads(
        (world_dir / "biomes.json").read_text(encoding="utf-8")
    )
    for biome_id, biome_obj in biomes_data.items():
        out = assets_dir / str(biome_obj["asset_path"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            _biome_svg(
                str(biome_obj.get("name_zh", biome_id)),
                str(biome_obj.get("bg_color", "#EBF6FF")),
                str(biome_obj.get("accent_color", "#3B82F6")),
            ),
            encoding="utf-8",
        )
        written.append(out)

    vehicles_data: dict[str, Any] = json.loads(
        (world_dir / "vehicles.json").read_text(encoding="utf-8")
    )
    vehicle_colors = {
        "vehicle_patrol_car": "#60A5FA",
        "vehicle_fire_engine": "#F87171",
        "vehicle_eco_glider": "#4ADE80",
        "vehicle_rescue_cruiser": "#FBBF24",
    }
    for vehicle_id, vehicle_obj in vehicles_data.items():
        out = assets_dir / str(vehicle_obj["asset_path"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            _vehicle_svg(
                str(vehicle_obj.get("name_zh", vehicle_id)),
                vehicle_colors.get(vehicle_id, "#60A5FA"),
            ),
            encoding="utf-8",
        )
        written.append(out)

    parts_data: dict[str, Any] = json.loads(
        (world_dir / "avatar_parts.json").read_text(encoding="utf-8")
    )
    for part_id, part_obj in parts_data.items():
        out = assets_dir / str(part_obj["asset_path"])
        out.parent.mkdir(parents=True, exist_ok=True)
        if _is_curated_webp_svg(out):
            written.append(out)
            continue
        out.write_text(
            _part_svg(part_id, layer=str(part_obj.get("layer", ""))),
            encoding="utf-8",
        )
        written.append(out)

    for item_id in (
        "treat",
        "fish",
        "yarn",
        "bottle",
        "apple",
        "leaf",
        "star",
        "cone",
        "book",
        "clock",
        "cookie",
        "cupcake",
        "berry",
        "ribbon",
        "bell",
        "ticket",
        "block",
        "carrot",
        "helmet",
        "coin",
        "ruler",
        "pizza",
        "cake",
        "waterdrop",
        "pencil",
        "orange",
        "sticker",
        "notebook",
        "eraser",
        # 7 wish-list animals
        "eagle",
        "panda",
        "sheep",
        "polar_bear",
        "penguin",
        "taiwan_black_bear",
        "reindeer",
        # Additional English vocab items
        "cat",
        "dog",
        "bird",
        "duck",
        "bear",
        "frog",
        "milk",
        "bread",
        "egg",
        "soup",
        "banana",
        "sun",
        "rain",
        "cloud",
        "wind",
        "rainbow",
        "moon",
        "bed",
        "chair",
        "cup",
        "lamp",
        "key",
        "bag",
        "circle",
        "square",
        "triangle",
        "heart",
        "hat",
        "coat",
        "shoe",
        "sock",
        "glasses",
        "scarf",
        "bus",
        "train",
        "bike",
        "boat",
        "plane",
        "car",
        "eye",
        "ear",
        "hand",
        "foot",
        "nose",
        "mouth",
        "park",
        "school",
        "library",
        "shop",
        "bridge",
        "station",
    ):
        out = assets_dir / "items" / f"{item_id}.svg"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(_item_svg(item_id), encoding="utf-8")
        written.append(out)

    sfx_data: dict[str, Any] = json.loads((world_dir / "sfx.json").read_text(encoding="utf-8"))
    sfx_tones: dict[str, tuple[float, float]] = {
        "sfx_click": (660.0, 0.08),
        "sfx_correct": (880.0, 0.25),
        "sfx_wrong_soft": (330.0, 0.22),
        "sfx_boss_hit": (523.25, 0.28),
        "sfx_stage_clear": (1046.5, 0.45),
        "sfx_nudge": (587.33, 0.20),
    }
    for sfx_id, sfx_obj in sfx_data.items():
        out = assets_dir / str(sfx_obj["asset_path"])
        if sfx_id == "sfx_equip_pop":
            _write_equip_pop_wav(out)
        elif sfx_id == "sfx_gift_open":
            _write_gift_open_wav(out)
        else:
            freq, dur = sfx_tones.get(sfx_id, (440.0, 0.15))
            _write_chime_wav(out, freq, dur)
        written.append(out)

    return written


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tools.generate_placeholder_assets",
        description="Generate uniform placeholder SVGs and WAV SFX in world_registry/assets/.",
    )
    parser.add_argument(
        "--world-dir",
        type=Path,
        default=DEFAULT_WORLD_DIR,
        help="Path to world_registry directory",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    written = generate_all_placeholders(args.world_dir)
    print(json.dumps({"status": "ok", "generated_count": len(written)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
