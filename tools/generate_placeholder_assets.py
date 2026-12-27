"""Generate uniform cute storybook placeholder SVGs and minimal WAV SFX in world_registry/assets/.

Pure stdlib implementation so it runs in both M1 dev and CI without optional dependencies.
"""

from __future__ import annotations

import argparse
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


def _boss_svg(name: str, boss_id: str = "boss_litter_mech") -> str:
    palettes: dict[str, tuple[str, str, str, str]] = {
        "boss_litter_mech": ("#EEF2FF", "#C7D2FE", "#94A3B8", "#38BDF8"),
        "boss_noise_bot": ("#FFF7ED", "#FED7AA", "#FB923C", "#FACC15"),
        "boss_maze_drone": ("#F5F3FF", "#DDD6FE", "#8B5CF6", "#F472B6"),
        "boss_time_dragon_mech": ("#FEFCE8", "#FEF08A", "#F59E0B", "#EF4444"),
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


def _part_svg(part_id: str) -> str:
    """Return a 512x512 transparent paper-doll layer SVG aligned to portrait coordinates."""
    layers: dict[str, str] = {
        "badge_rookie": (
            '<g id="chest_badge">'
            '<circle cx="256" cy="404" r="32" fill="#FBBF24" '
            'stroke="#334155" stroke-width="6"/>'
            '<polygon points="256,382 263,397 280,399 267,410 271,426 '
            '256,418 241,426 245,410 232,399 249,397" '
            'fill="#FFFBEB" stroke="#334155" stroke-width="3"/>'
            "</g>"
        ),
        "hat_patrol_blue": (
            '<g id="headgear">'
            '<path d="M160 156 Q256 82 352 156 L364 182 Q256 164 148 182 Z" '
            'fill="#3B82F6" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<path d="M138 180 Q256 156 374 180 Q256 198 138 180 Z" '
            'fill="#1D4ED8" stroke="#334155" stroke-width="6"/>'
            '<circle cx="256" cy="140" r="16" fill="#FDE047" '
            'stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "goggles_fire_red": (
            '<g id="eyewear">'
            '<rect x="166" y="210" width="76" height="48" rx="20" '
            'fill="#BAE6FD" fill-opacity="0.72" stroke="#EF4444" stroke-width="8"/>'
            '<rect x="270" y="210" width="76" height="48" rx="20" '
            'fill="#BAE6FD" fill-opacity="0.72" stroke="#EF4444" stroke-width="8"/>'
            '<line x1="242" y1="234" x2="270" y2="234" '
            'stroke="#334155" stroke-width="8" stroke-linecap="round"/>'
            "</g>"
        ),
        "vest_eco_green": (
            '<g id="uniform_body">'
            '<path d="M150 472 L176 346 Q256 364 336 346 L362 472 Z" '
            'fill="#22C55E" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<path d="M232 354 L256 410 L280 354" '
            'fill="#FEF08A" stroke="#334155" stroke-width="5"/>'
            "</g>"
        ),
        "cape_eco_green": (
            '<g id="cape_back">'
            '<path d="M164 334 Q100 416 86 488 L426 488 Q412 416 348 334 Z" '
            'fill="#16A34A" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            "</g>"
        ),
        "hat_gold_captain": (
            '<g id="headgear">'
            '<path d="M152 158 L178 88 L226 122 L256 76 L286 122 L334 88 L360 158 Z" '
            'fill="#F59E0B" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<rect x="148" y="154" width="216" height="24" rx="10" '
            'fill="#FDE047" stroke="#334155" stroke-width="6"/>'
            '<circle cx="256" cy="126" r="14" fill="#FEF9C3" '
            'stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "frame_rescue_cruiser": (
            '<g id="vehicle_frame">'
            '<path d="M56 382 L94 468 Q256 502 418 468 L456 382 Q256 414 56 382 Z" '
            'fill="#38BDF8" fill-opacity="0.88" stroke="#334155" '
            'stroke-width="8" stroke-linejoin="round"/>'
            '<circle cx="136" cy="434" r="14" fill="#FDE047" '
            'stroke="#334155" stroke-width="4"/>'
            '<circle cx="376" cy="434" r="14" fill="#FDE047" '
            'stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "badge_builder": (
            '<g id="chest_badge">'
            '<polygon points="256,374 284,394 274,428 238,428 228,394" '
            'fill="#F97316" stroke="#334155" stroke-width="6"/>'
            '<rect x="246" y="394" width="20" height="20" rx="4" fill="#FEF08A"/>'
            "</g>"
        ),
        "hat_builder_yellow": (
            '<g id="headgear">'
            '<path d="M152 162 Q256 78 360 162 L374 182 Q256 168 138 182 Z" '
            'fill="#FACC15" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<rect x="242" y="102" width="28" height="44" rx="8" fill="#FEF08A" '
            'stroke="#334155" stroke-width="5"/>'
            "</g>"
        ),
        "goggles_builder_amber": (
            '<g id="eyewear">'
            '<rect x="166" y="210" width="76" height="48" rx="18" '
            'fill="#FEF08A" fill-opacity="0.65" stroke="#D97706" stroke-width="8"/>'
            '<rect x="270" y="210" width="76" height="48" rx="18" '
            'fill="#FEF08A" fill-opacity="0.65" stroke="#D97706" stroke-width="8"/>'
            '<line x1="242" y1="234" x2="270" y2="234" stroke="#334155" stroke-width="8"/>'
            "</g>"
        ),
        "vest_builder_orange": (
            '<g id="uniform_body">'
            '<path d="M150 472 L176 346 Q256 364 336 346 L362 472 Z" '
            'fill="#FB923C" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<rect x="174" y="408" width="164" height="18" rx="6" fill="#FEF08A"/>'
            "</g>"
        ),
        "frame_builder_loader": (
            '<g id="vehicle_frame">'
            '<path d="M56 382 L94 468 Q256 502 418 468 L456 382 Q256 414 56 382 Z" '
            'fill="#F59E0B" fill-opacity="0.9" stroke="#334155" stroke-width="8"/>'
            '<rect x="116" y="420" width="60" height="24" rx="8" fill="#334155"/>'
            '<rect x="336" y="420" width="60" height="24" rx="8" fill="#334155"/>'
            "</g>"
        ),
        "badge_sky_wing": (
            '<g id="chest_badge">'
            '<path d="M204 402 Q230 378 256 402 Q282 378 308 402 L256 430 Z" '
            'fill="#EC4899" stroke="#334155" stroke-width="6" stroke-linejoin="round"/>'
            "</g>"
        ),
        "goggles_sky_pink": (
            '<g id="eyewear">'
            '<ellipse cx="204" cy="234" rx="40" ry="24" '
            'fill="#FCE7F3" fill-opacity="0.7" stroke="#EC4899" stroke-width="8"/>'
            '<ellipse cx="308" cy="234" rx="40" ry="24" '
            'fill="#FCE7F3" fill-opacity="0.7" stroke="#EC4899" stroke-width="8"/>'
            '<line x1="244" y1="234" x2="268" y2="234" stroke="#334155" stroke-width="8"/>'
            "</g>"
        ),
        "cape_sky_pink": (
            '<g id="cape_back">'
            '<path d="M164 334 Q96 416 82 488 L430 488 Q416 416 348 334 Z" '
            'fill="#F472B6" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            "</g>"
        ),
        "hat_sky_pilot": (
            '<g id="headgear">'
            '<path d="M156 164 Q256 76 356 164 L366 190 Q256 172 146 190 Z" '
            'fill="#EC4899" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<circle cx="256" cy="134" r="18" fill="#FFFFFF" stroke="#334155" stroke-width="5"/>'
            "</g>"
        ),
        "frame_sky_jet": (
            '<g id="vehicle_frame">'
            '<path d="M44 388 L94 466 Q256 502 418 466 L468 388 Q256 416 44 388 Z" '
            'fill="#F472B6" fill-opacity="0.88" stroke="#334155" stroke-width="8"/>'
            '<polygon points="48,392 84,368 92,410" fill="#FDE047" '
            'stroke="#334155" stroke-width="4"/>'
            '<polygon points="464,392 428,368 420,410" fill="#FDE047" '
            'stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "badge_time_star": (
            '<g id="chest_badge">'
            '<circle cx="256" cy="404" r="32" fill="#38BDF8" '
            'stroke="#334155" stroke-width="6"/>'
            '<path d="M256 382 L256 404 L274 412" fill="none" stroke="#FFFFFF" '
            'stroke-width="6" stroke-linecap="round"/>'
            "</g>"
        ),
        "goggles_star_chrono": (
            '<g id="eyewear">'
            '<circle cx="204" cy="234" r="32" fill="#E0F2FE" fill-opacity="0.72" '
            'stroke="#0284C7" stroke-width="8"/>'
            '<circle cx="308" cy="234" r="32" fill="#E0F2FE" fill-opacity="0.72" '
            'stroke="#0284C7" stroke-width="8"/>'
            '<line x1="236" y1="234" x2="276" y2="234" stroke="#334155" stroke-width="8"/>'
            "</g>"
        ),
        "vest_rescue_hero": (
            '<g id="uniform_body">'
            '<path d="M150 472 L176 346 Q256 364 336 346 L362 472 Z" '
            'fill="#2563EB" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<polygon points="256,374 266,396 290,398 272,414 278,436 256,424 '
            '234,436 240,414 222,398 246,396" '
            'fill="#FDE047" stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "cape_ultimate_star": (
            '<g id="cape_back">'
            '<path d="M160 334 Q90 416 74 490 L438 490 Q422 416 352 334 Z" '
            'fill="#6366F1" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<circle cx="132" cy="436" r="10" fill="#FDE047"/>'
            '<circle cx="380" cy="436" r="10" fill="#FDE047"/>'
            "</g>"
        ),
        "hat_ultimate_hero": (
            '<g id="headgear">'
            '<path d="M148 160 L174 78 L222 118 L256 64 L290 118 L338 78 L364 160 Z" '
            'fill="#F59E0B" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<rect x="144" y="156" width="224" height="24" rx="10" fill="#FDE047" '
            'stroke="#334155" stroke-width="6"/>'
            '<circle cx="256" cy="116" r="16" fill="#38BDF8" stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "frame_ultimate_skyship": (
            '<g id="vehicle_frame">'
            '<path d="M40 380 L88 470 Q256 506 424 470 L472 380 Q256 416 40 380 Z" '
            'fill="#8B5CF6" fill-opacity="0.9" stroke="#334155" stroke-width="8" '
            'stroke-linejoin="round"/>'
            '<circle cx="128" cy="436" r="16" fill="#FDE047" stroke="#334155" stroke-width="4"/>'
            '<circle cx="256" cy="452" r="18" fill="#38BDF8" stroke="#334155" stroke-width="4"/>'
            '<circle cx="384" cy="436" r="16" fill="#FDE047" stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
    }
    body = layers.get(part_id, '<circle cx="256" cy="256" r="48" fill="#FDE047"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" '
        f'width="512" height="512" role="img" aria-label="{part_id}">\n  {body}\n</svg>\n'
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
    }
    shape = items.get(item_id, items["treat"])
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" '
        f'width="128" height="128" role="img" aria-label="{item_id}">\n  {shape}\n</svg>\n'
    )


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
        fur, accent, hat, badge = char_palette.get(char_id, ("#FDE68A", "#3B82F6", None, "★"))
        out = assets_dir / str(char_obj["asset_path"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            _cat_svg(
                name=str(char_obj.get("display_name", char_id)),
                fur_color=fur,
                accent_color=accent,
                hat_color=hat,
                badge_text=badge,
            ),
            encoding="utf-8",
        )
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
        out.write_text(_part_svg(part_id), encoding="utf-8")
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
