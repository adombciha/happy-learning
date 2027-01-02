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


def _part_svg(part_id: str, layer: str | None = None) -> str:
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
        "badge_aqua_drop": (
            '<g id="chest_badge">'
            '<path d="M256 370 Q288 408 276 428 Q256 444 236 428 Q224 408 256 370 Z" '
            'fill="#06B6D4" stroke="#334155" stroke-width="6"/>'
            "</g>"
        ),
        "goggles_aqua_clear": (
            '<g id="eyewear">'
            '<rect x="166" y="210" width="76" height="48" rx="22" '
            'fill="#CFFAFE" fill-opacity="0.72" stroke="#0891B2" stroke-width="8"/>'
            '<rect x="270" y="210" width="76" height="48" rx="22" '
            'fill="#CFFAFE" fill-opacity="0.72" stroke="#0891B2" stroke-width="8"/>'
            '<line x1="242" y1="234" x2="270" y2="234" stroke="#334155" stroke-width="8"/>'
            "</g>"
        ),
        "vest_aqua_saver": (
            '<g id="uniform_body">'
            '<path d="M150 472 L176 346 Q256 364 336 346 L362 472 Z" '
            'fill="#06B6D4" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<path d="M180 426 Q256 406 332 426" fill="none" stroke="#ECFEFF" stroke-width="6"/>'
            "</g>"
        ),
        "cape_aqua_wave": (
            '<g id="cape_back">'
            '<path d="M164 334 Q98 416 84 488 L428 488 Q414 416 348 334 Z" '
            'fill="#0284C7" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            "</g>"
        ),
        "hat_aqua_captain": (
            '<g id="headgear">'
            '<path d="M156 158 Q256 80 356 158 L368 184 Q256 164 144 184 Z" '
            'fill="#0891B2" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<circle cx="256" cy="136" r="15" fill="#A5F3FC" stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "frame_aqua_hydro": (
            '<g id="vehicle_frame">'
            '<path d="M50 382 L94 468 Q256 504 418 468 L462 382 Q256 414 50 382 Z" '
            'fill="#06B6D4" fill-opacity="0.9" stroke="#334155" stroke-width="8"/>'
            '<circle cx="148" cy="436" r="14" fill="#ECFEFF" stroke="#334155" stroke-width="4"/>'
            '<circle cx="364" cy="436" r="14" fill="#ECFEFF" stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "badge_coin_star": (
            '<g id="chest_badge">'
            '<circle cx="256" cy="404" r="32" fill="#FACC15" stroke="#854D0E" stroke-width="6"/>'
            '<rect x="246" y="392" width="20" height="24" rx="4" fill="#FEF9C3" '
            'stroke="#854D0E" stroke-width="3"/>'
            "</g>"
        ),
        "goggles_gold_scanner": (
            '<g id="eyewear">'
            '<circle cx="204" cy="234" r="32" fill="#FEF9C3" fill-opacity="0.72" '
            'stroke="#CA8A04" stroke-width="8"/>'
            '<circle cx="308" cy="234" r="32" fill="#FEF9C3" fill-opacity="0.72" '
            'stroke="#CA8A04" stroke-width="8"/>'
            '<line x1="236" y1="234" x2="276" y2="234" stroke="#334155" stroke-width="8"/>'
            "</g>"
        ),
        "vest_market_helper": (
            '<g id="uniform_body">'
            '<path d="M150 472 L176 346 Q256 364 336 346 L362 472 Z" '
            'fill="#EAB308" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<rect x="216" y="408" width="80" height="34" rx="8" fill="#FEF9C3" '
            'stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "cape_honest_gold": (
            '<g id="cape_back">'
            '<path d="M164 334 Q96 416 82 488 L430 488 Q416 416 348 334 Z" '
            'fill="#D97706" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            "</g>"
        ),
        "hat_coin_knight": (
            '<g id="headgear">'
            '<path d="M154 160 L182 88 L256 110 L330 88 L358 160 Z" '
            'fill="#EAB308" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<circle cx="256" cy="126" r="16" fill="#FEF08A" stroke="#854D0E" stroke-width="4"/>'
            "</g>"
        ),
        "frame_coin_wagon": (
            '<g id="vehicle_frame">'
            '<path d="M52 384 L96 468 Q256 500 416 468 L460 384 Q256 414 52 384 Z" '
            'fill="#FBBF24" fill-opacity="0.9" stroke="#334155" stroke-width="8"/>'
            '<circle cx="144" cy="440" r="16" fill="#92400E"/>'
            '<circle cx="368" cy="440" r="16" fill="#92400E"/>'
            "</g>"
        ),
        "badge_ruler_pro": (
            '<g id="chest_badge">'
            '<rect x="220" y="388" width="72" height="32" rx="8" fill="#10B981" '
            'stroke="#334155" stroke-width="6"/>'
            '<line x1="238" y1="388" x2="238" y2="402" stroke="#FFFFFF" stroke-width="4"/>'
            '<line x1="256" y1="388" x2="256" y2="406" stroke="#FFFFFF" stroke-width="4"/>'
            '<line x1="274" y1="388" x2="274" y2="402" stroke="#FFFFFF" stroke-width="4"/>'
            "</g>"
        ),
        "goggles_measure_zoom": (
            '<g id="eyewear">'
            '<rect x="164" y="208" width="80" height="50" rx="14" '
            'fill="#D1FAE5" fill-opacity="0.72" stroke="#059669" stroke-width="8"/>'
            '<rect x="268" y="208" width="80" height="50" rx="14" '
            'fill="#D1FAE5" fill-opacity="0.72" stroke="#059669" stroke-width="8"/>'
            '<line x1="244" y1="234" x2="268" y2="234" stroke="#334155" stroke-width="8"/>'
            "</g>"
        ),
        "vest_team_orange": (
            '<g id="uniform_body">'
            '<path d="M150 472 L176 346 Q256 364 336 346 L362 472 Z" '
            'fill="#F97316" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<circle cx="256" cy="404" r="18" fill="#FEF08A" stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "cape_team_banner": (
            '<g id="cape_back">'
            '<path d="M164 334 Q96 416 82 488 L430 488 Q416 416 348 334 Z" '
            'fill="#10B981" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            "</g>"
        ),
        "hat_measure_master": (
            '<g id="headgear">'
            '<path d="M156 160 Q256 84 356 160 L368 184 Q256 166 144 184 Z" '
            'fill="#10B981" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<rect x="218" y="120" width="76" height="22" rx="6" fill="#FDE047" '
            'stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "frame_ruler_rover": (
            '<g id="vehicle_frame">'
            '<path d="M52 384 L92 468 Q256 502 420 468 L460 384 Q256 414 52 384 Z" '
            'fill="#10B981" fill-opacity="0.9" stroke="#334155" stroke-width="8"/>'
            '<rect x="190" y="426" width="132" height="20" rx="6" fill="#FDE047" '
            'stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "badge_breeze_calm": (
            '<g id="chest_badge">'
            '<circle cx="256" cy="404" r="30" fill="#7DD3FC" stroke="#334155" stroke-width="6"/>'
            '<path d="M236 400 Q256 386 276 400 M238 412 Q256 402 274 412" fill="none" '
            'stroke="#FFFFFF" stroke-width="5" stroke-linecap="round"/>'
            "</g>"
        ),
        "goggles_cloud_zen": (
            '<g id="eyewear">'
            '<ellipse cx="204" cy="234" rx="40" ry="26" fill="#E0F2FE" fill-opacity="0.72" '
            'stroke="#38BDF8" stroke-width="8"/>'
            '<ellipse cx="308" cy="234" rx="40" ry="26" fill="#E0F2FE" fill-opacity="0.72" '
            'stroke="#38BDF8" stroke-width="8"/>'
            '<line x1="244" y1="234" x2="268" y2="234" stroke="#334155" stroke-width="8"/>'
            "</g>"
        ),
        "vest_sky_calm": (
            '<g id="uniform_body">'
            '<path d="M150 472 L176 346 Q256 364 336 346 L362 472 Z" '
            'fill="#38BDF8" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<circle cx="256" cy="404" r="20" fill="#FCE7F3" stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "cape_rainbow_breath": (
            '<g id="cape_back">'
            '<path d="M164 334 Q92 416 78 488 L434 488 Q420 416 348 334 Z" '
            'fill="#F472B6" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<path d="M130 462 Q256 420 382 462" fill="none" stroke="#FDE047" stroke-width="8"/>'
            "</g>"
        ),
        "hat_calm_navigator": (
            '<g id="headgear">'
            '<path d="M154 162 Q256 76 358 162 L368 188 Q256 170 144 188 Z" '
            'fill="#0284C7" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<circle cx="256" cy="134" r="16" fill="#FCE7F3" stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "frame_cloud_glider": (
            '<g id="vehicle_frame">'
            '<path d="M40 386 L92 466 Q256 502 420 466 L472 386 Q256 416 40 386 Z" '
            'fill="#7DD3FC" fill-opacity="0.9" stroke="#334155" stroke-width="8"/>'
            "</g>"
        ),
        "badge_cyber_shield": (
            '<g id="chest_badge">'
            '<path d="M226 376 L286 376 L282 412 L256 432 L230 412 Z" '
            'fill="#3B82F6" stroke="#334155" stroke-width="6" stroke-linejoin="round"/>'
            "</g>"
        ),
        "goggles_chrono_amber": (
            '<g id="eyewear">'
            '<rect x="166" y="210" width="76" height="48" rx="18" fill="#FEF3C7" '
            'fill-opacity="0.72" stroke="#F59E0B" stroke-width="8"/>'
            '<rect x="270" y="210" width="76" height="48" rx="18" fill="#FEF3C7" '
            'fill-opacity="0.72" stroke="#F59E0B" stroke-width="8"/>'
            '<line x1="242" y1="234" x2="270" y2="234" stroke="#334155" stroke-width="8"/>'
            "</g>"
        ),
        "vest_cyber_guard": (
            '<g id="uniform_body">'
            '<path d="M150 472 L176 346 Q256 364 336 346 L362 472 Z" '
            'fill="#1D4ED8" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<rect x="236" y="388" width="40" height="40" rx="10" fill="#93C5FD" '
            'stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "cape_chrono_blue": (
            '<g id="cape_back">'
            '<path d="M164 334 Q96 416 82 488 L430 488 Q416 416 348 334 Z" '
            'fill="#2563EB" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            "</g>"
        ),
        "hat_cyber_guardian": (
            '<g id="headgear">'
            '<path d="M154 162 Q256 74 358 162 L368 188 Q256 168 144 188 Z" '
            'fill="#1E40AF" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<circle cx="256" cy="132" r="16" fill="#60A5FA" stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "frame_chrono_hover": (
            '<g id="vehicle_frame">'
            '<path d="M46 384 L92 468 Q256 504 420 468 L466 384 Q256 416 46 384 Z" '
            'fill="#3B82F6" fill-opacity="0.9" stroke="#334155" stroke-width="8"/>'
            '<ellipse cx="144" cy="462" rx="34" ry="12" fill="#93C5FD"/>'
            '<ellipse cx="368" cy="462" rx="34" ry="12" fill="#93C5FD"/>'
            "</g>"
        ),
        "badge_prism_half": (
            '<g id="chest_badge">'
            '<circle cx="256" cy="404" r="30" fill="#E879F9" stroke="#334155" stroke-width="6"/>'
            '<path d="M256 374 A30 30 0 0 1 256 434 Z" fill="#FDE047"/>'
            "</g>"
        ),
        "goggles_prism_focus": (
            '<g id="eyewear">'
            '<polygon points="164,234 186,208 228,208 244,234 228,258 186,258" '
            'fill="#FAE8FF" fill-opacity="0.72" stroke="#A855F7" stroke-width="7"/>'
            '<polygon points="268,234 284,208 326,208 348,234 326,258 284,258" '
            'fill="#FAE8FF" fill-opacity="0.72" stroke="#A855F7" stroke-width="7"/>'
            '<line x1="244" y1="234" x2="268" y2="234" stroke="#334155" stroke-width="7"/>'
            "</g>"
        ),
        "vest_inclusion_mint": (
            '<g id="uniform_body">'
            '<path d="M150 472 L176 346 Q256 364 336 346 L362 472 Z" '
            'fill="#34D399" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<circle cx="256" cy="404" r="20" fill="#FAE8FF" stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "cape_harmony_prism": (
            '<g id="cape_back">'
            '<path d="M164 334 Q94 416 80 488 L432 488 Q418 416 348 334 Z" '
            'fill="#A855F7" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            "</g>"
        ),
        "hat_legend_prism": (
            '<g id="headgear">'
            '<path d="M144 162 L170 72 L218 116 L256 58 L294 116 L342 72 L368 162 Z" '
            'fill="#A855F7" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<rect x="140" y="156" width="232" height="24" rx="10" fill="#FDE047" '
            'stroke="#334155" stroke-width="6"/>'
            '<polygon points="256,92 272,118 256,140 240,118" fill="#38BDF8" '
            'stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "goggles_legend_prism": (
            '<g id="eyewear">'
            '<polygon points="162,234 184,206 230,206 246,234 230,260 184,260" '
            'fill="#E0F2FE" fill-opacity="0.75" stroke="#EC4899" stroke-width="8"/>'
            '<polygon points="266,234 282,206 328,206 350,234 328,260 282,260" '
            'fill="#E0F2FE" fill-opacity="0.75" stroke="#8B5CF6" stroke-width="8"/>'
            '<line x1="246" y1="234" x2="266" y2="234" stroke="#FDE047" stroke-width="8"/>'
            "</g>"
        ),
        "vest_legend_prism": (
            '<g id="uniform_body">'
            '<path d="M146 474 L174 344 Q256 364 338 344 L366 474 Z" '
            'fill="#7C3AED" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<polygon points="256,368 274,398 256,432 238,398" fill="#FDE047" '
            'stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "cape_legend_prism": (
            '<g id="cape_back">'
            '<path d="M156 332 Q84 416 68 492 L444 492 Q428 416 356 332 Z" '
            'fill="#EC4899" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<path d="M112 464 Q256 410 400 464" fill="none" stroke="#FDE047" stroke-width="8"/>'
            "</g>"
        ),
        "badge_legend_prism": (
            '<g id="chest_badge">'
            '<polygon points="256,370 286,396 274,432 238,432 226,396" '
            'fill="#38BDF8" stroke="#334155" stroke-width="6"/>'
            '<circle cx="256" cy="404" r="14" fill="#FDE047" stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "frame_legend_prism": (
            '<g id="vehicle_frame">'
            '<path d="M36 378 L86 472 Q256 508 426 472 L476 378 Q256 416 36 378 Z" '
            'fill="#A855F7" fill-opacity="0.92" stroke="#334155" stroke-width="8" '
            'stroke-linejoin="round"/>'
            '<polygon points="256,418 274,448 256,472 238,448" fill="#38BDF8" '
            'stroke="#334155" stroke-width="4"/>'
            '<circle cx="122" cy="436" r="15" fill="#FDE047" stroke="#334155" stroke-width="4"/>'
            '<circle cx="390" cy="436" r="15" fill="#FDE047" stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "badge_logic_bronze": (
            '<g id="chest_badge">'
            '<circle cx="256" cy="404" r="32" fill="#D97706" stroke="#334155" stroke-width="6"/>'
            '<polygon points="256,384 274,404 256,424 238,404" fill="#FDE68A" '
            'stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "goggles_logic_lens": (
            '<g id="eyewear">'
            '<circle cx="204" cy="234" r="34" fill="#CCFBF1" fill-opacity="0.72" '
            'stroke="#0D9488" stroke-width="8"/>'
            '<circle cx="308" cy="234" r="34" fill="#CCFBF1" fill-opacity="0.72" '
            'stroke="#0D9488" stroke-width="8"/>'
            '<line x1="238" y1="234" x2="274" y2="234" stroke="#334155" stroke-width="8"/>'
            '<circle cx="192" cy="224" r="7" fill="#FFFFFF"/>'
            '<circle cx="296" cy="224" r="7" fill="#FFFFFF"/>'
            "</g>"
        ),
        "hat_logic_beret": (
            '<g id="headgear">'
            '<ellipse cx="256" cy="144" rx="116" ry="44" fill="#8B5CF6" '
            'stroke="#334155" stroke-width="7"/>'
            '<path d="M256 96 L264 114" stroke="#334155" stroke-width="7" '
            'stroke-linecap="round"/>'
            '<circle cx="294" cy="142" r="14" fill="#FDE047" stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "cape_logic_compass": (
            '<g id="cape_back">'
            '<path d="M164 334 Q92 416 78 488 L434 488 Q420 416 348 334 Z" '
            'fill="#0EA5E9" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<polygon points="256,396 270,436 256,474 242,436" fill="#FEF08A" '
            'stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "vest_logic_grid": (
            '<g id="uniform_body">'
            '<path d="M150 472 L176 346 Q256 364 336 346 L362 472 Z" '
            'fill="#14B8A6" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<rect x="226" y="384" width="60" height="56" rx="8" fill="#CCFBF1" '
            'stroke="#334155" stroke-width="4"/>'
            '<line x1="256" y1="384" x2="256" y2="440" stroke="#334155" stroke-width="4"/>'
            '<line x1="226" y1="412" x2="286" y2="412" stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "frame_logic_rover": (
            '<g id="vehicle_frame">'
            '<path d="M48 384 L92 468 Q256 502 420 468 L464 384 Q256 414 48 384 Z" '
            'fill="#0D9488" fill-opacity="0.9" stroke="#334155" stroke-width="8"/>'
            '<circle cx="138" cy="442" r="16" fill="#FEF08A" stroke="#334155" stroke-width="4"/>'
            '<circle cx="256" cy="452" r="16" fill="#38BDF8" stroke="#334155" stroke-width="4"/>'
            '<circle cx="374" cy="442" r="16" fill="#FEF08A" stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "badge_logic_silver": (
            '<g id="chest_badge">'
            '<circle cx="256" cy="404" r="32" fill="#E2E8F0" stroke="#334155" stroke-width="6"/>'
            '<polygon points="256,380 264,398 282,400 268,412 272,428 '
            '256,418 240,428 244,412 230,400 248,398" '
            'fill="#38BDF8" stroke="#334155" stroke-width="3"/>'
            "</g>"
        ),
        "hat_logic_crown": (
            '<g id="headgear">'
            '<path d="M150 160 L176 86 L220 124 L256 72 L292 124 L336 86 L362 160 Z" '
            'fill="#38BDF8" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<rect x="146" y="156" width="220" height="22" rx="10" fill="#FDE047" '
            'stroke="#334155" stroke-width="6"/>'
            '<circle cx="256" cy="122" r="14" fill="#F472B6" stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
        "cape_logic_aurora": (
            '<g id="cape_back">'
            '<path d="M158 334 Q88 416 74 490 L438 490 Q424 416 354 334 Z" '
            'fill="#7C3AED" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
            '<path d="M120 458 Q256 418 392 458" fill="none" stroke="#34D399" stroke-width="8"/>'
            "</g>"
        ),
        "badge_logic_grandmaster": (
            '<g id="chest_badge">'
            '<polygon points="256,370 288,396 276,434 236,434 224,396" '
            'fill="#FACC15" stroke="#334155" stroke-width="6"/>'
            '<polygon points="256,384 264,400 280,402 268,412 271,426 '
            '256,418 241,426 244,412 232,402 248,400" '
            'fill="#F43F5E" stroke="#334155" stroke-width="3"/>'
            "</g>"
        ),
        "frame_logic_airship": (
            '<g id="vehicle_frame">'
            '<path d="M38 380 L88 470 Q256 508 424 470 L474 380 Q256 418 38 380 Z" '
            'fill="#F59E0B" fill-opacity="0.92" stroke="#334155" stroke-width="8" '
            'stroke-linejoin="round"/>'
            '<ellipse cx="256" cy="444" rx="58" ry="18" fill="#BAE6FD" '
            'stroke="#334155" stroke-width="4"/>'
            '<circle cx="128" cy="436" r="14" fill="#FEF08A" stroke="#334155" stroke-width="4"/>'
            '<circle cx="384" cy="436" r="14" fill="#FEF08A" stroke="#334155" stroke-width="4"/>'
            "</g>"
        ),
    }
    if part_id in layers:
        body = layers[part_id]
    else:
        if "_eng_" in part_id:
            palette = [
                ("#0D9488", "#99F6E4", "#FDE047"),
                ("#14B8A6", "#CCFBF1", "#FB7185"),
                ("#0284C7", "#BAE6FD", "#FACC15"),
                ("#F97316", "#FED7AA", "#5EEAD4"),
                ("#0F766E", "#5EEAD4", "#FEF08A"),
                ("#EC4899", "#FBCFE8", "#5EEAD4"),
            ]
        elif "_zh_" in part_id:
            palette = [
                ("#E11D48", "#FFE4E6", "#FDE047"),
                ("#D95D39", "#FFEDD5", "#FEF08A"),
                ("#BE185D", "#FCE7F3", "#FCD34D"),
                ("#F43F5E", "#FECDD3", "#FBBF24"),
                ("#EA580C", "#FED7AA", "#FFF7ED"),
                ("#9F1239", "#FFE4E6", "#FACC15"),
            ]
        else:
            palette = [
                ("#3B82F6", "#93C5FD", "#FEF08A"),
                ("#EC4899", "#F9A8D4", "#FEF08A"),
                ("#10B981", "#6EE7B7", "#FDE047"),
                ("#8B5CF6", "#C4B5FD", "#FBCFE8"),
                ("#F59E0B", "#FDE68A", "#BAE6FD"),
                ("#06B6D4", "#67E8F9", "#FDE047"),
                ("#EF4444", "#FCA5A5", "#FEF08A"),
                ("#0D9488", "#5EEAD4", "#FEF08A"),
            ]
        digest = hashlib.sha256(part_id.encode("utf-8")).digest()
        primary, secondary, accent = palette[digest[0] % len(palette)]
        eff_layer = (layer or "").strip()
        if eff_layer == "headgear":
            body = (
                f'<g id="headgear">'
                f'<path d="M150 158 L178 88 L226 124 L256 72 L286 124 L334 88 L362 158 Z" '
                f'fill="{primary}" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
                f'<rect x="148" y="154" width="216" height="22" rx="10" '
                f'fill="{accent}" stroke="#334155" stroke-width="6"/>'
                f'<circle cx="256" cy="126" r="14" fill="{secondary}" '
                f'stroke="#334155" stroke-width="4"/>'
                f"</g>"
            )
        elif eff_layer == "eyewear":
            body = (
                f'<g id="eyewear">'
                f'<rect x="164" y="208" width="78" height="50" rx="20" '
                f'fill="{secondary}" fill-opacity="0.72" stroke="{primary}" stroke-width="8"/>'
                f'<rect x="270" y="208" width="78" height="50" rx="20" '
                f'fill="{secondary}" fill-opacity="0.72" stroke="{primary}" stroke-width="8"/>'
                f'<line x1="242" y1="233" x2="270" y2="233" '
                f'stroke="#334155" stroke-width="8" stroke-linecap="round"/>'
                f"</g>"
            )
        elif eff_layer == "uniform_body":
            body = (
                f'<g id="uniform_body">'
                f'<path d="M150 472 L176 346 Q256 364 336 346 L362 472 Z" '
                f'fill="{primary}" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
                f'<path d="M232 354 L256 410 L280 354" '
                f'fill="{accent}" stroke="#334155" stroke-width="5"/>'
                f'<circle cx="256" cy="426" r="14" fill="{secondary}" '
                f'stroke="#334155" stroke-width="4"/>'
                f"</g>"
            )
        elif eff_layer == "cape_back":
            body = (
                f'<g id="cape_back">'
                f'<path d="M160 334 Q92 416 76 490 L436 490 Q420 416 352 334 Z" '
                f'fill="{primary}" stroke="#334155" stroke-width="7" stroke-linejoin="round"/>'
                f'<path d="M126 456 Q256 420 386 456" fill="none" '
                f'stroke="{accent}" stroke-width="8" stroke-linecap="round"/>'
                f"</g>"
            )
        elif eff_layer == "vehicle_frame":
            body = (
                f'<g id="vehicle_frame">'
                f'<path d="M44 382 L90 470 Q256 506 422 470 L468 382 Q256 416 44 382 Z" '
                f'fill="{primary}" fill-opacity="0.9" stroke="#334155" '
                f'stroke-width="8" stroke-linejoin="round"/>'
                f'<circle cx="136" cy="436" r="15" fill="{accent}" '
                f'stroke="#334155" stroke-width="4"/>'
                f'<circle cx="376" cy="436" r="15" fill="{accent}" '
                f'stroke="#334155" stroke-width="4"/>'
                f'<ellipse cx="256" cy="444" rx="46" ry="14" fill="{secondary}" '
                f'stroke="#334155" stroke-width="4"/>'
                f"</g>"
            )
        else:
            body = (
                f'<g id="chest_badge">'
                f'<polygon points="256,372 286,396 274,432 238,432 226,396" '
                f'fill="{primary}" stroke="#334155" stroke-width="6" stroke-linejoin="round"/>'
                f'<polygon points="256,386 263,401 279,403 267,413 271,426 '
                f'256,419 241,426 245,413 233,403 249,401" '
                f'fill="{accent}" stroke="#334155" stroke-width="3"/>'
                f"</g>"
            )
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
        out = assets_dir / str(char_obj["asset_path"])
        out.parent.mkdir(parents=True, exist_ok=True)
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
