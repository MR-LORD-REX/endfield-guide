"""The white concise Studio build-card renderer, with count-aware sections."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from math import ceil
from typing import Any

from PIL import Image, ImageDraw, ImageOps
from prydwen.games.endfield.models.builds import CharacterBuild, EquipmentRef
from prydwen.games.endfield.models.teams import TeamComposition, TeamTierList
from prydwen.games.endfield.models.tiers import TierList, TierPlacement

from .data import AssetStore, character_profile, enka_character
from .surface import ACCENT, GOLD, MUTED, Box, Surface, Theme, font


@dataclass
class PieceOption:
    """One distinct gear piece with every loadout and grouped-swap reference."""

    piece: EquipmentRef
    references: list[str] = field(default_factory=list)


def piece_options(build: CharacterBuild) -> list[PieceOption]:
    """Index every piece without losing the grouping of conditional replacements."""
    options: dict[str, PieceOption] = {}

    def add(piece: EquipmentRef, reference: str) -> None:
        key = piece.identifier or piece.name
        option = options.setdefault(key, PieceOption(piece))
        if reference not in option.references:
            option.references.append(reference)

    for index, loadout in enumerate(build.gear_sets, start=1):
        for piece in loadout.pieces:
            add(piece, f"S{index}")
        for number, alternative in enumerate(loadout.alternatives, start=1):
            for piece in alternative.pieces:
                add(piece, f"A{index}.{number}")
    for comparison in build.gear_pieces:
        if comparison.piece:
            add(comparison.piece, "Comparison")
    return list(options.values())


def short_piece(name: str) -> str:
    """Use the set header's abbreviated family name while retaining each distinct piece name."""
    return name.replace("Type 50 Yinglung", "Yinglung").replace("Eternal Xiranite", "Eternal")


def percent(value: Decimal | None) -> str:
    """Preserve a published percentage without adding false decimal precision."""
    return "\u2014" if value is None else f"{value.normalize():f}%"


class BuildCardRenderer:
    """Render the approved Studio composition using guide models and verified source assets."""

    def __init__(self, assets: AssetStore, enka: dict[str, Any]) -> None:
        self.assets = assets
        self.enka = enka
        self.audit: dict[str, Any] = {}
        self.records: dict[str, list[Any]] = {}

    def record(self, category: str, value: Any) -> None:
        """Record each drawn source option so the export can prove its coverage."""
        self.records.setdefault(category, []).append(value)

    def render(
        self, build: CharacterBuild, *, profile: dict[str, Any], theme: Theme = "light"
    ) -> Image.Image:
        """Return a 1920 by 1440 RGB card with complete options and concise labels."""
        self.records = {}
        self.assets.missing.clear()
        self.assets.placeholders.clear()
        self.assets.fallbacks.clear()
        canvas = Surface(self.assets.root, theme=theme)
        options = piece_options(build)
        avatar = enka_character(build.character, self.enka)
        profile = character_profile(profile, avatar)
        self.masthead(canvas)
        self.weapons(canvas, build, (28, 76, 528, 576))
        self.teams(canvas, build, (28, 592, 528, 1116))
        self.identity(canvas, build, profile, avatar, (544, 76, 832, 1116))
        self.gear_sets(canvas, build, (848, 76, 1892, 576))
        self.pieces(canvas, options, (848, 592, 1892, 1116))
        self.synergies(canvas, build, (28, 1132, 578, 1388))
        self.potentials(canvas, build, (594, 1132, 1014, 1388))
        self.damage(canvas, build, (1030, 1132, 1450, 1388))
        self.priority(canvas, build, avatar, (1466, 1132, 1892, 1388))
        self.footer(canvas, build)
        expected = {
            "weapons": len(build.weapons),
            "sets": len(build.gear_sets),
            "alternatives": sum(len(option.alternatives) for option in build.gear_sets),
            "loadout_pieces": sum(len(option.pieces) for option in build.gear_sets),
            "alternative_pieces": sum(
                len(alt.pieces) for option in build.gear_sets for alt in option.alternatives
            ),
            "pieces": len(options),
            "teams": len(build.teams),
            "team_members": sum(len(team.members) for team in build.teams),
            "synergies": len(build.synergies),
            "potentials": len(build.potentials),
            "slices": sum(len(chart.contributions) for chart in build.calculations.charts),
            "skills": sum(len(priority.skills) for priority in build.skill_priority),
            "attributes": len(profile.get("attributes", [])),
            "ratings": len(build.review.ratings),
        }
        actual = {key: len(self.records.get(key, [])) for key in expected}
        if actual != expected:
            raise ValueError(f"Incomplete card coverage: expected {expected}, drew {actual}")
        self.audit = {
            "character": build.character.identifier,
            "design": "white-concise-studio",
            "theme": theme,
            "width": canvas.image.width,
            "height": canvas.image.height,
            "expected_counts": expected,
            "drawn_counts": actual,
            "records": self.records,
            "text": canvas.text_records,
            "images": canvas.image_records,
            "regions": canvas.regions,
            "font_sizes": dict(sorted(Counter(record["size"] for record in canvas.text_records).items())),
            "missing_assets": sorted(self.assets.missing),
            "source_url": str(build.source.url),
            "source_fetched_at": build.source.fetched_at.isoformat(),
            "enka_revision": self.enka["revision"],
            "enka_character": avatar.get("canonical_id"),
            "placeholder_assets": sorted(self.assets.placeholders),
            "fallback_assets": self.assets.fallbacks.copy(),
            "rotations_retained_in_data": sum(len(team.rotations) for team in build.teams),
        }
        return canvas.image.convert("RGB")

    def masthead(self, canvas: Surface) -> None:
        """Label the selected game and design without competing with the build data."""
        canvas.region("masthead", (0, 0, 1920, 76))
        canvas.paste(self.assets.icon("professions", "supporter"), (28, 24, 53, 49), tint=ACCENT)
        canvas.text((65, 24, 210, 51), "ENDFIELD", 26, weight="bold")
        canvas.text((230, 29, 760, 54), "OPERATOR BUILD GUIDE", 20, fill=MUTED)
        canvas.text((1460, 29, 1892, 54), "STUDIO  /  WHITE CONCISE", 20, fill=ACCENT, align="right")
        canvas.line(28, 61, 1892)

    def weapons(self, canvas: Surface, build: CharacterBuild, box: Box) -> None:
        """Draw every weapon row, including duplicate weapons with distinct source comparisons."""
        canvas.region("weapons", box)
        canvas.panel(box)
        canvas.heading(box, "Weapons", "All options  /  solo \u00b7 team", len(build.weapons))
        start_x, top, right, bottom = box
        available_height = bottom - top - 102
        row_height = min(available_height // 4, available_height // max(1, len(build.weapons)))
        density = min(1.0, row_height / 96)
        icon_size = max(28, round(76 * density))
        title_size = max(14, round(26 * density))
        detail_size = max(13, round(20 * density))
        for index, option in enumerate(build.weapons):
            position_y = top + 95 + index * row_height
            content_height = max(icon_size, round(78 * density))
            content_top = position_y + max(0, (row_height - content_height) // 2)
            icon_left = start_x + 53
            canvas.text(
                (start_x + 18, content_top + max(2, (content_height - 29) // 2), start_x + 48, content_top + max(2, (content_height - 29) // 2) + 29),
                f"{index + 1:02}",
                max(13, round(20 * density)),
                fill=MUTED,
            )
            tile = (icon_left, content_top, icon_left + icon_size, content_top + icon_size)
            canvas.item(self.assets.entity(option.weapon), tile, rarity=option.weapon.rarity or 0)
            text_left = icon_left + icon_size + 12
            value_right = right - 101
            title_top = content_top + max(0, (content_height - 60) // 2)
            canvas.text(
                (text_left, title_top, value_right, title_top + max(20, round(31 * density))),
                option.weapon.name,
                title_size,
                weight="bold",
                minimum=max(12, round(16 * density)),
                max_lines=1,
            )
            detail = f"P{option.potential}" if option.potential is not None else ""
            if option.weapon.base_attack is not None:
                detail += f"  \u00b7  ATK {option.weapon.base_attack}"
            canvas.text(
                (text_left, title_top + max(26, round(36 * density)), value_right, title_top + max(44, round(59 * density))),
                detail,
                detail_size,
                fill=MUTED,
            )
            canvas.text(
                (right - 102, title_top, right - 18, title_top + max(20, round(31 * density))),
                percent(option.performance.solo_percent),
                title_size,
                weight="bold",
                align="right",
            )
            canvas.text(
                (right - 102, title_top + max(26, round(36 * density)), right - 18, title_top + max(44, round(59 * density))),
                percent(option.performance.team_percent),
                max(13, round(21 * density)),
                fill=MUTED,
                align="right",
            )
            progress_y = min(position_y + row_height - 4, content_top + content_height + 3)
            canvas.draw.rectangle((text_left, progress_y, right - 120, progress_y + 3), fill=canvas.recess)
            fraction = min(float(option.performance.solo_percent or 0) / 100, 1)
            canvas.draw.rectangle(
                (
                    text_left,
                    progress_y,
                    text_left + int((right - 120 - text_left) * fraction),
                    progress_y + 3,
                ),
                fill=canvas.accent,
            )
            if index < len(build.weapons) - 1:
                canvas.line(start_x + 18, position_y + row_height - 3, right - 18)
            self.record(
                "weapons",
                {
                    "identifier": option.weapon.identifier,
                    "potential": option.potential,
                    "solo": percent(option.performance.solo_percent),
                    "team": percent(option.performance.team_percent),
                },
            )

    def teams(self, canvas: Surface, build: CharacterBuild, box: Box) -> None:
        """Keep every team and every source member; reserve rotation development for later."""
        canvas.region("teams", box)
        canvas.panel(box)
        canvas.heading(box, "Teams", "All compositions  /  rotations separately", len(build.teams))
        start_x, top, right, bottom = box
        available_height = bottom - top - 104
        row_height = min(available_height // 4, available_height // max(1, len(build.teams)))
        baseline_density = min(1.0, ((bottom - top - 104) // 4) / 118)
        for index, team in enumerate(build.teams):
            position_y = top + 99 + index * row_height
            members_left = start_x + 65
            available_width = right - members_left - 16
            member_width = min(available_width // 4, available_width // max(1, len(team.members)))
            density = min(baseline_density, row_height / 118, member_width / 82)
            portrait_size = max(22, round(64 * density))
            label_size = max(11, round(19 * density))
            content_height = portrait_size + max(16, round(27 * density))
            content_top = position_y + max(0, (row_height - content_height) // 2)
            canvas.text(
                (start_x + 18, position_y + max(3, (row_height - 31) // 2), start_x + 53, position_y + max(3, (row_height - 31) // 2) + 31),
                f"{index + 1:02}",
                max(14, round(26 * density)),
                weight="bold",
            )
            for number, member in enumerate(team.members):
                left = members_left + number * member_width
                portrait_left = left + (member_width - portrait_size) // 2
                canvas.portrait(
                    self.assets.entity(member),
                    (
                        portrait_left,
                        content_top,
                        portrait_left + portrait_size,
                        content_top + portrait_size,
                    ),
                    rarity=member.rarity or 0,
                )
                canvas.text(
                    (left, content_top + portrait_size + 2, left + member_width, position_y + row_height - 2),
                    member.name,
                    label_size,
                    align="center",
                    minimum=max(9, round(14 * density)),
                    max_lines=2 if density < 0.8 else 1,
                )
                self.record("team_members", {"team": index + 1, "character": member.identifier})
            self.record(
                "teams",
                {
                    "index": index + 1,
                    "name": team.name,
                    "members": [member.identifier for member in team.members],
                },
            )
            if index < len(build.teams) - 1:
                canvas.line(start_x + 18, position_y + row_height - 3, right - 18)

    def gear_sets(self, canvas: Surface, build: CharacterBuild, box: Box) -> None:
        """Draw complete loadouts and keep the pieces in each replacement group together."""
        canvas.region("gear_sets", box)
        canvas.panel(box)
        canvas.heading(box, "Gear sets", "Complete loadouts  /  grouped alternatives", len(build.gear_sets))
        start_x, top, right, bottom = box
        gap = 16
        available_width = right - start_x - 36
        column_width = (available_width - gap) // 2
        default_piece_width = (column_width - 26) // 4
        width = available_width if len(build.gear_sets) == 1 else min(
            column_width,
            (available_width - gap * max(0, len(build.gear_sets) - 1)) // max(1, len(build.gear_sets)),
        )
        first_left = start_x + 18
        for index, option in enumerate(build.gear_sets):
            left = first_left + index * (width + gap)
            edge = left + width
            inner_top = top + 94
            canvas.panel((left, inner_top, edge, bottom - 18), fill=canvas.palette["inner_panel"], radius=9)
            canvas.text(
                (left + 13, inner_top + 15, left + 47, inner_top + 43),
                f"S{index + 1}",
                21,
                fill=ACCENT,
                weight="bold",
            )
            role_width = 96 if build.character.identifier == "si" else 13
            canvas.text(
                (left + 53, inner_top + 13, edge - role_width, inner_top + 47),
                option.name,
                min(27, max(18, round(27 * min(1, width / 470)))),
                weight="bold",
                minimum=max(10, round(17 * min(1, width / 470))),
                max_lines=1,
            )
            if build.character.identifier == "si":
                role = {"Type 50 Yinglung": "DAMAGE", "Eternal Xiranite": "SUPPORT"}.get(option.name, "")
                canvas.text(
                    (edge - 89, inner_top + 20, edge - 12, inner_top + 45),
                    role,
                    17,
                    fill=ACCENT,
                    align="right",
                )
            piece_width = min((width - 26) // 4, (width - 26) // max(1, len(option.pieces)))
            piece_density = min(1.0, piece_width / 150, default_piece_width / 150)
            kit_number = 0
            if piece_width < 80:
                row_height = 191 // max(1, len(option.pieces))
                density = min(1.0, row_height / 55, width / 230)
                icon_size = max(18, round(52 * density))
                for number, piece in enumerate(option.pieces):
                    row_top = inner_top + 62 + number * row_height
                    icon_top = row_top + max(0, (row_height - icon_size) // 2)
                    tile = (left + 13, icon_top, left + 13 + icon_size, icon_top + icon_size)
                    canvas.panel(
                        tile,
                        fill=canvas.palette["item_tile"],
                        outline=canvas.palette["item_tile"],
                        radius=6,
                    )
                    canvas.paste(
                        self.assets.entity(piece),
                        (tile[0] + 2, tile[1] + 2, tile[2] - 2, tile[3] - 2),
                    )
                    slot = piece.slot or "Gear"
                    if slot == "Kit":
                        kit_number += 1
                        slot = f"Kit {kit_number}"
                    text_left = tile[2] + 6
                    text_right = edge - 8
                    canvas.text(
                        (text_left, row_top, text_right, row_top + 15),
                        slot.upper(),
                        max(8, round(13 * density)),
                        fill=MUTED,
                        minimum=8,
                    )
                    canvas.text(
                        (text_left, row_top + 14, text_right, row_top + row_height - 1),
                        short_piece(piece.name),
                        max(9, round(16 * density)),
                        minimum=8,
                        max_lines=2,
                    )
                    self.record(
                        "loadout_pieces",
                        {"set": index + 1, "slot": slot, "identifier": piece.identifier, "name": piece.name},
                    )
            else:
                for number, piece in enumerate(option.pieces):
                    position_x = left + 13 + number * piece_width
                    tile = (
                        position_x,
                        inner_top + 62,
                        position_x + min(piece_width - 8, default_piece_width - 8, 112),
                        inner_top + 143,
                    )
                    canvas.panel(
                        tile,
                        fill=canvas.palette["item_tile"],
                        outline=canvas.palette["item_tile"],
                        radius=7,
                    )
                    canvas.paste(
                        self.assets.entity(piece), (tile[0] + 5, tile[1] + 5, tile[2] - 5, tile[3] - 5)
                    )
                    slot = piece.slot or "Gear"
                    if slot == "Kit":
                        kit_number += 1
                        slot = f"Kit {kit_number}"
                    canvas.text(
                        (position_x, inner_top + 153, position_x + piece_width - 8, inner_top + 176),
                        slot.upper(),
                        max(9, round(18 * piece_density)),
                        minimum=8,
                        fill=MUTED,
                    )
                    canvas.text(
                        (position_x, inner_top + 182, position_x + piece_width - 8, inner_top + 253),
                        short_piece(piece.name),
                        max(9, round(20 * piece_density)),
                        minimum=max(8, round(14 * piece_density)),
                        max_lines=3,
                    )
                    self.record(
                        "loadout_pieces",
                        {
                            "set": index + 1,
                            "slot": slot,
                            "identifier": piece.identifier,
                            "name": piece.name,
                        },
                    )
            canvas.line(left + 13, inner_top + 258, edge - 13)
            cursor = inner_top + 271
            alternatives = []
            for number, alternative in enumerate(option.alternatives, start=1):
                reference = f"A{index + 1}.{number}"
                label = " + ".join(short_piece(piece.name) for piece in alternative.pieces)
                prose = " ".join(block.text or "" for block in alternative.explanation)
                condition = (
                    "P4+"
                    if "P4 and above" in prose
                    else "Damage"
                    if "extra damage" in prose
                    else "Energy"
                    if "Ultimate Gain Efficiency" in prose or "Energy" in prose
                    else "Alternative"
                )
                alternatives.append((reference, label + "  \u00b7 " + condition, alternative, condition))
            text_width = edge - left - 89
            available_height = bottom - 28 - cursor
            alternative_size = 22
            while alternatives and alternative_size >= 8:
                alternative_gap = max(2, round(10 * alternative_size / 22))
                heights = [
                    canvas.text_height(label, text_width, alternative_size)
                    for _, label, _, _ in alternatives
                ]
                if all(height is not None for height in heights):
                    total_height = sum(heights) + alternative_gap * (len(heights) - 1)
                    if total_height <= available_height:
                        break
                alternative_size -= 1
            if alternatives and alternative_size < 8:
                raise ValueError(f"Gear alternatives cannot fit in the {option.name} loadout")
            for reference, label, alternative, condition in alternatives:
                alternative_height = canvas.text_height(label, text_width, alternative_size)
                canvas.text(
                    (left + 13, cursor, left + 66, cursor + alternative_height),
                    reference,
                    min(18, alternative_size),
                    fill=ACCENT,
                    weight="bold",
                    minimum=8,
                    max_lines=1,
                )
                canvas.text(
                    (left + 75, cursor, edge - 14, cursor + alternative_height),
                    label,
                    alternative_size,
                )
                self.record(
                    "alternatives",
                    {
                        "reference": reference,
                        "pieces": [piece.identifier for piece in alternative.pieces],
                        "condition": condition,
                    },
                )
                for piece in alternative.pieces:
                    self.record(
                        "alternative_pieces", {"reference": reference, "identifier": piece.identifier}
                    )
                cursor += alternative_height + alternative_gap
            self.record("sets", {"index": index + 1, "name": option.name})

    def pieces(self, canvas: Surface, options: list[PieceOption], box: Box) -> None:
        """Show every distinct Armor, Gloves, and Kit option with its exact source references."""
        canvas.region("pieces", box)
        canvas.panel(box)
        canvas.heading(
            box,
            "Piece options",
            "S = loadout  /  A = grouped alternative  /  family names follow the set headers",
            len(options),
        )
        start_x, top, right, bottom = box
        gap = 19
        width = (right - start_x - 38 - gap * 2) // 3
        available_height = bottom - top - 153
        baseline_density = min(1.0, (available_height // 5) / 76, width / 175)
        for column, slot in enumerate(("Armor", "Gloves", "Kit")):
            left = start_x + 19 + column * (width + gap)
            edge = left + width
            entries = [entry for entry in options if entry.piece.slot == slot]
            title = "KITS  \u00d7 2 SLOTS" if slot == "Kit" else slot.upper()
            canvas.text((left, top + 99, edge - 32, top + 126), title, 22, weight="bold")
            canvas.text((edge - 32, top + 100, edge, top + 126), len(entries), 21, fill=ACCENT, align="right")
            canvas.line(left, top + 136, edge)
            subcolumns = 4 if len(entries) > 30 else 3 if len(entries) > 18 else 2 if len(entries) > 9 else 1
            subcolumn_gap = 6
            cell_width = (width - subcolumn_gap * (subcolumns - 1)) // subcolumns
            rows = max(1, (len(entries) + subcolumns - 1) // subcolumns)
            row_height = min(available_height // 5, available_height // rows)
            density = min(baseline_density, row_height / 76, cell_width / 175)
            icon_size = max(16, round(45 * density))
            name_size = max(9, round(21 * density))
            reference_size = max(8, round(17 * density))
            for index, entry in enumerate(entries):
                row, subcolumn = divmod(index, subcolumns)
                row_top = top + 148 + row * row_height
                cell_left = left + subcolumn * (cell_width + subcolumn_gap)
                if cell_width >= 130:
                    content_height = max(icon_size, round(55 * density))
                    position_y = row_top + max(0, (row_height - content_height) // 2)
                    icon_left = cell_left + 3
                    canvas.panel(
                        (icon_left, position_y, icon_left + icon_size, position_y + icon_size),
                        fill=canvas.recess,
                        outline=canvas.recess,
                        radius=6,
                    )
                    canvas.paste(
                        self.assets.entity(entry.piece),
                        (icon_left + 2, position_y + 2, icon_left + icon_size - 2, position_y + icon_size - 2),
                    )
                    text_left = icon_left + icon_size + 5
                    text_right = cell_left + cell_width - 2
                    text_bottom = min(
                        row_top + row_height - reference_size - 7,
                        position_y + content_height - reference_size - 5,
                    )
                    height = canvas.text(
                        (text_left, position_y, text_right, text_bottom),
                        short_piece(entry.piece.name),
                        name_size,
                        minimum=max(8, round(10 * density)),
                        max_lines=2 if text_bottom - position_y >= 24 else 1,
                    )
                    canvas.text(
                        (text_left, position_y + height + 3, text_right, row_top + row_height - 2),
                        " / ".join(entry.references),
                        reference_size,
                        fill=canvas.accent,
                        minimum=7,
                        max_lines=1,
                    )
                else:
                    compact_icon_size = max(14, min(30, round(38 * density)))
                    icon_left = cell_left + (cell_width - compact_icon_size) // 2
                    position_y = row_top + 2
                    canvas.panel(
                        (icon_left, position_y, icon_left + compact_icon_size, position_y + compact_icon_size),
                        fill=canvas.recess,
                        outline=canvas.recess,
                        radius=5,
                    )
                    canvas.paste(
                        self.assets.entity(entry.piece),
                        (
                            icon_left + 2,
                            position_y + 2,
                            icon_left + compact_icon_size - 2,
                            position_y + compact_icon_size - 2,
                        ),
                    )
                    name_top = position_y + compact_icon_size + 2
                    reference_top = row_top + row_height - reference_size - 3
                    canvas.text(
                        (cell_left, name_top, cell_left + cell_width, reference_top - 2),
                        short_piece(entry.piece.name),
                        max(8, round(15 * density)),
                        minimum=7,
                        align="center",
                        max_lines=2,
                    )
                    canvas.text(
                        (cell_left, reference_top, cell_left + cell_width, row_top + row_height - 1),
                        " / ".join(entry.references),
                        max(8, round(13 * density)),
                        minimum=7,
                        fill=canvas.accent,
                        align="center",
                        max_lines=1,
                    )
                if index < len(entries) - 1:
                    canvas.line(left, row_top + row_height - 1, edge, canvas.palette["subtle_line"])
                self.record(
                    "pieces",
                    {
                        "identifier": entry.piece.identifier,
                        "slot": slot,
                        "name": entry.piece.name,
                        "references": entry.references,
                    },
                )

    def identity(self, canvas: Surface, build: CharacterBuild, profile: dict, avatar: dict, box: Box) -> None:
        """Use a narrower artwork column and readable identity, ratings, and base attributes."""
        canvas.region("identity", box)
        start_x, top, right, bottom = box
        canvas.panel(box, fill=canvas.palette["identity"], outline=canvas.palette["identity"])
        canvas.draw.ellipse(
            (start_x + 22, top + 66, right - 22, top + 346), fill=canvas.palette["hero_circle"]
        )
        for offset in range(5):
            canvas.draw.line(
                (start_x, top + 110 + offset * 53, right, top + 12 + offset * 53),
                fill=canvas.palette["hero_line"],
                width=1,
            )
        hero = self.assets.entity(build.character, "portrait", "card")
        if hero is not None:
            hero = ImageOps.fit(hero, (right - start_x, 423), Image.Resampling.LANCZOS, centering=(0.5, 0.5))
            canvas.paste(hero, (start_x, top + 10, right, top + 433))
        else:
            canvas.placeholder((start_x + 40, top + 100, right - 40, top + 350), build.character.name)
        left, edge = start_x + 19, right - 19
        star = self.assets.icon("rarity", "star")
        for index in range(build.character.rarity or 0):
            canvas.paste(star, (left + index * 24, top + 449, left + index * 24 + 19, top + 468), tint=GOLD)
        canvas.text(
            (left - 3, top + 480, edge, top + 576),
            build.character.name,
            94,
            weight="bold",
            minimum=30,
            max_lines=1,
        )
        details = [
            ("elements", (build.character.element or "physical").lower(), build.character.element),
            (
                "professions",
                (build.character.operator_class or "supporter").lower(),
                build.character.operator_class,
            ),
            (
                "weapons",
                (build.character.weapon_type or "greatsword").lower().replace(" ", "-"),
                build.character.weapon_type,
            ),
        ]
        for index, (category, icon, label) in enumerate(details):
            position_y = top + 587 + index * 34
            canvas.paste(
                self.assets.icon(category, icon), (left, position_y, left + 24, position_y + 24), tint=ACCENT
            )
            canvas.text(
                (left + 35, position_y + 1, edge, position_y + 28), label or "Unknown", 23, weight="semibold"
            )
        position_y = top + 696
        rating_width = min(
            (edge - left - 8) // 2,
            (edge - left - 8 * max(0, len(build.review.ratings) - 1)) // max(1, len(build.review.ratings)),
        )
        for index, rating in enumerate(build.review.ratings):
            position_x = left + index * (rating_width + 8)
            canvas.panel(
                (position_x, position_y, position_x + rating_width, position_y + 38),
                fill=canvas.palette["rating_tile"],
                radius=5,
            )
            canvas.text(
                (position_x + 5, position_y + 10, position_x + rating_width - 5, position_y + 35),
                f"{rating.tier} {rating.role}",
                20,
                fill=ACCENT,
                align="center",
                minimum=18,
                max_lines=1,
            )
            self.record("ratings", {"role": rating.role, "tier": rating.tier})
        canvas.line(left, top + 753, edge, canvas.palette["identity_line"])
        level = profile.get("level", 90)
        canvas.text((left, top + 768, edge, top + 793), f"BASE  /  LV. {level}", 19, fill=MUTED)
        base_stats = []
        if avatar.get("base_hp_by_level") and len(avatar["base_hp_by_level"]) >= level:
            base_stats.append(("hp", "HP", avatar["base_hp_by_level"][level - 1]))
        if avatar.get("base_atk_by_level") and len(avatar["base_atk_by_level"]) >= level:
            base_stats.append(("attack", "ATK", avatar["base_atk_by_level"][level - 1]))
        half_width = (edge - left - 12) // 2
        for index, (icon, label, value) in enumerate(base_stats):
            position_x = left + index * (half_width + 12)
            canvas.paste(
                self.assets.icon("stats", icon),
                (position_x, top + 808, position_x + 21, top + 829),
                tint=MUTED,
            )
            canvas.text(
                (position_x + 28, top + 807, position_x + half_width, top + 832), label, 19, fill=MUTED
            )
            canvas.text(
                (position_x, top + 839, position_x + half_width, top + 876),
                f"{int(value):,}",
                31,
                weight="bold",
            )
        canvas.line(left, top + 886, edge, canvas.palette["identity_line"])
        attributes = profile.get("attributes", [])
        for index, attribute in enumerate(attributes[:4]):
            position_x = left + (index % 2) * (half_width + 12)
            position_y = top + 898 + (index // 2) * 50
            color = GOLD if attribute["primary"] else ACCENT if attribute["secondary"] else MUTED
            canvas.paste(
                self.assets.icon("stats", attribute["label"].lower()),
                (position_x, position_y + 1, position_x + 22, position_y + 23),
                tint=color,
            )
            short = {"Strength": "STR", "Agility": "AGI", "Intellect": "INT", "Will": "WILL"}[
                attribute["label"]
            ]
            label = short + (" MAIN" if attribute["primary"] else " SUB" if attribute["secondary"] else "")
            canvas.text(
                (position_x + 29, position_y, position_x + half_width, position_y + 23), label, 17, fill=color
            )
            canvas.text(
                (position_x + 28, position_y + 24, position_x + half_width, min(bottom - 6, position_y + 51)),
                attribute["value"],
                25,
                weight="bold",
                fill=color,
            )
            self.record("attributes", attribute)

    def synergies(self, canvas: Surface, build: CharacterBuild, box: Box) -> None:
        """Grid every recommended partner, adding rows before reducing tile sizes."""
        canvas.region("synergies", box)
        canvas.panel(box)
        canvas.heading(box, "Synergies", "Recommended partners", len(build.synergies))
        start_x, top, right, bottom = box
        columns = min(7, max(1, len(build.synergies)))
        rows = max(1, (len(build.synergies) + columns - 1) // columns)
        width = (right - start_x - 30) // columns
        row_height = (bottom - top - 96) // rows
        baseline_density = min(1.0, ((right - start_x - 30) // 7) / 80)
        density = min(baseline_density, row_height / 100, width / 80)
        portrait_size = max(24, round(58 * density))
        name_size = max(11, round(19 * density))
        for index, synergy in enumerate(build.synergies):
            row, column = divmod(index, columns)
            left = start_x + 15 + column * width
            portrait_top = top + 92 + row * row_height + max(0, (row_height - portrait_size - 36) // 2)
            canvas.portrait(
                self.assets.entity(synergy.character),
                (
                    left + (width - portrait_size) // 2,
                    portrait_top,
                    left + (width + portrait_size) // 2,
                    portrait_top + portrait_size,
                ),
                rarity=synergy.character.rarity or 0,
            )
            canvas.text(
                (left, portrait_top + portrait_size + 3, left + width, top + 92 + (row + 1) * row_height - 2),
                synergy.character.name,
                name_size,
                align="center",
                minimum=max(9, round(10 * density)),
                max_lines=2,
            )
            self.record("synergies", synergy.character.identifier)

    def potentials(self, canvas: Surface, build: CharacterBuild, box: Box) -> None:
        """Keep all five cumulative solo/team comparisons and add the real potential glyphs."""
        canvas.region("potentials", box)
        canvas.panel(box)
        canvas.heading(box, "Potentials", "Cumulative solo  /  team")
        start_x, top, right, _ = box
        width = (right - start_x - 26) // max(5, len(build.potentials))
        baseline_width = (right - start_x - 26) // 5
        baseline_density = min(1.0, baseline_width / 104)
        density = min(baseline_density, width / 104)
        icon_size = max(24, round(46 * density))
        label_size = max(11, round(19 * density))
        for index, potential in enumerate(build.potentials):
            left = start_x + 13 + index * width
            center = left + width // 2
            canvas.icon_tile(
                self.assets.icon("potential", str(potential.potential)),
                (center - icon_size // 2, top + 96, center + icon_size // 2, top + 96 + icon_size),
            )
            canvas.text(
                (left, top + 150, left + width, top + 174),
                f"P{potential.potential}",
                label_size,
                fill=ACCENT,
                align="center",
            )
            canvas.text(
                (left, top + 185, left + width, top + 217),
                percent(potential.performance.solo_percent),
                max(13, round(26 * density)),
                weight="bold",
                align="center",
            )
            canvas.text(
                (left, top + 224, left + width, top + 249),
                percent(potential.performance.team_percent),
                max(12, round(20 * density)),
                fill=MUTED,
                align="center",
            )
            if index:
                canvas.draw.line(
                    (left - 2, top + 100, left - 2, top + 240),
                    fill=canvas.palette["subtle_line"],
                    width=1,
                )
            self.record(
                "potentials",
                {
                    "potential": potential.potential,
                    "name": potential.name,
                    "solo": percent(potential.performance.solo_percent),
                    "team": percent(potential.performance.team_percent),
                },
            )

    def damage(self, canvas: Surface, build: CharacterBuild, box: Box) -> None:
        """Render the original pie values without renormalizing published rounding."""
        canvas.region("damage", box)
        canvas.panel(box)
        canvas.heading(box, "Damage split", "Published damage shares")
        contributions = [
            (chart.title or chart.kind, contribution)
            for chart in build.calculations.charts
            for contribution in chart.contributions
        ]
        start_x, top, right, _ = box
        colors = {
            "Basic Attack": "#D6AE60",
            "Battle Skill": "#D38591",
            "Combo Skill": "#23877A",
            "Other": "#B6C9BB",
        }
        circle = (start_x + 18, top + 103, start_x + 154, top + 239)
        pie = Image.new("RGBA", (544, 544))
        pie_draw = ImageDraw.Draw(pie)
        angle = -90.0
        for chart_name, contribution in contributions:
            end = angle + float(contribution.percent) * 3.6
            if end > angle:
                pie_draw.pieslice(
                    (0, 0, 543, 543), angle, end, fill=canvas.color(colors.get(contribution.label, MUTED))
                )
            angle = end
            self.record(
                "slices",
                {"chart": chart_name, "label": contribution.label, "percent": str(contribution.percent)},
            )
        pie_draw.ellipse((64, 64, 479, 479), fill=canvas.panel_color)
        canvas.paste(pie, circle)
        short_skill = {
            "Basic Attack": "Basic",
            "Battle Skill": "Battle",
            "Combo Skill": "Combo",
            "Ultimate": "Ultimate",
        }
        if contributions:
            largest = max((item for _, item in contributions), key=lambda item: item.percent)
            canvas.text(
                (circle[0] + 14, top + 143, circle[2] - 14, top + 180),
                percent(largest.percent),
                29,
                weight="bold",
                align="center",
                minimum=26,
            )
            canvas.text(
                (circle[0] + 18, top + 185, circle[2] - 18, top + 210),
                short_skill.get(largest.label, largest.label),
                19,
                fill=ACCENT,
                align="center",
            )
        else:
            canvas.text((start_x + 20, top + 160, right - 20, top + 190), "No damage data", 18, fill=MUTED)
        columns = 1
        legend_rows = max(1, (len(contributions) + columns - 1) // columns)
        row_height = min(34, (box[3] - top - 114) // legend_rows) if contributions else 28
        column_width = (right - start_x - 183) // columns
        density = min(1.0, row_height / 34, column_width / 180)
        legend_size = max(10, round(20 * density))
        for index, (_, contribution) in enumerate(contributions):
            row, column = divmod(index, columns)
            position_y = top + 107 + row * row_height
            column_left = start_x + 174 + column * column_width
            canvas.draw.ellipse(
                (column_left, position_y + 5, column_left + 9, position_y + 14),
                fill=canvas.color(colors.get(contribution.label, MUTED)),
            )
            canvas.text(
                (column_left + 13, position_y, column_left + column_width - 67, position_y + row_height),
                short_skill.get(contribution.label, contribution.label),
                legend_size,
                fill=MUTED,
                minimum=max(9, legend_size - 2),
                max_lines=1,
            )
            canvas.text(
                (column_left + column_width - 64, position_y, column_left + column_width - 3, position_y + row_height),
                percent(contribution.percent),
                legend_size,
                weight="bold",
                align="right",
                minimum=max(9, legend_size - 2),
                max_lines=1,
            )

    def priority(self, canvas: Surface, build: CharacterBuild, avatar: dict, box: Box) -> None:
        """Show all skill priority rows and use placeholders for missing Enka art."""
        canvas.region("priority", box)
        canvas.panel(box)
        canvas.heading(box, "Skill priority", " / ".join(priority.archetype for priority in build.skill_priority))
        start_x, top, right, bottom = box
        short_skill = {
            "Basic Attack": "Basic",
            "Battle Skill": "Battle",
            "Combo Skill": "Combo",
            "Ultimate": "Ultimate",
        }
        skill_rows = [max(1, (len(priority.skills) + 3) // 4) for priority in build.skill_priority]
        row_height = min(112, (bottom - top - 102) // max(1, sum(skill_rows)))
        cursor = top + 91
        for priority, rows in zip(build.skill_priority, skill_rows, strict=True):
            columns = 4
            cell_width = (right - start_x - 24) // columns
            density = min(1.0, row_height / 112, cell_width / 96)
            icon_size = max(12, min(round(60 * density), row_height - 24))
            label_size = max(9, round(21 * density))
            for index, skill in enumerate(priority.skills):
                row, column = divmod(index, columns)
                left = start_x + 12 + column * cell_width
                row_top = cursor + row * row_height
                center = left + cell_width // 2
                icon = avatar.get("skills", {}).get(skill)
                canvas.icon_tile(
                    self.assets.image(icon),
                    (center - icon_size // 2, row_top, center + icon_size // 2, row_top + icon_size),
                )
                label_top = row_top + icon_size + 3
                label_bottom = row_top + row_height - 2
                has_operator = index < len(priority.operators)
                label_right = left + cell_width - (31 if has_operator else 2)
                canvas.text(
                    (left, label_top, label_right, label_bottom),
                    short_skill.get(skill, skill),
                    label_size,
                    align="center",
                    minimum=max(8, label_size - 4),
                    max_lines=1,
                )
                if has_operator:
                    canvas.text(
                        (label_right + 2, label_top, left + cell_width - 2, label_bottom),
                        priority.operators[index],
                        max(9, round(16 * density)),
                        fill=ACCENT,
                        align="center",
                        minimum=8,
                        max_lines=1,
                    )
                self.record(
                    "skills",
                    {
                        "archetype": priority.archetype,
                        "name": skill,
                        "icon": icon,
                        "operator_after": priority.operators[index] if has_operator else None,
                    },
                )
            cursor += rows * row_height

    def footer(self, canvas: Surface, build: CharacterBuild) -> None:
        """Keep patch labels and snapshot provenance visible at readable size."""
        canvas.region("footer", (0, 1388, 1920, 1440))
        canvas.line(28, 1401, 1892)
        canvas.text(
            (28, 1412, 490, 1439), "PRYDWEN.GG  /  ARKNIGHTS: ENDFIELD", 18, weight="semibold", fill=MUTED
        )
        patch = f"BUILD {build.updates.build_patch}  \u00b7  REVIEW {build.updates.review_patch}  \u00b7  TEAMS {build.updates.teams_patch}"
        canvas.text((500, 1412, 1100, 1439), patch, 18, fill=MUTED, align="center")
        source_date = build.source.fetched_at.date().isoformat()
        canvas.text(
            (1110, 1412, 1892, 1439),
            f"SNAPSHOT {source_date}  /  ENKA ICONS  /  ARTWORK \u00a9 @perlicaXbot",
            18,
            fill=MUTED,
            align="right",
        )


class TierListCardRenderer:
    """Render source-ordered rankings without expanding independent teammate alternatives."""

    TIER_COLORS = ("#DF7971", "#D99574", "#D7AE70", "#C1B577", "#9CBD89", "#79B69F")

    def __init__(self, assets: AssetStore, enka: dict[str, Any]) -> None:
        self.assets = assets
        self.enka = enka
        self.audit: dict[str, Any] = {}
        self.records: dict[str, list[Any]] = {}

    @staticmethod
    def roles(data: TierList) -> list[str]:
        return list(dict.fromkeys(role.role for tier in data.tiers for role in tier.roles))

    def render(
        self, data: TierList | TeamTierList, *, theme: Theme, rendered_at: datetime
    ) -> Image.Image:
        if not data.tiers or not data.total_count:
            raise ValueError("Prydwen returned an empty tier list; retaining the previous published cards")
        self.records = {}
        self.assets.missing.clear()
        self.assets.placeholders.clear()
        self.assets.fallbacks.clear()
        teams = isinstance(data, TeamTierList)
        kind = "team_tierlist" if teams else "tierlist"
        roles = [] if teams else self.roles(data)
        role_width = (1768 - 16 * max(0, len(roles) - 1)) // max(1, len(roles))
        columns = max(1, min(4, (role_width - 32) // 116))
        heights = []
        for tier in data.tiers:
            if teams:
                heights.append(sum(
                    max(self.team_height(team) for team in tier.teams[index:index + 2]) + 16
                    for index in range(0, len(tier.teams), 2)
                ) or 92)
            else:
                rows = max((ceil(len(role.placements) / columns) for role in tier.roles), default=0)
                heights.append(max(76, rows * 190 + 24))
        body_top = 170 if teams else 218
        height = body_top + sum(heights) + 16 * len(heights) + 76
        canvas = Surface(self.assets.root, 1920, height, theme=theme)
        self.header(canvas, data, kind, rendered_at)
        if not teams:
            canvas.region("role_headers", (124, 162, 1892, 206))
            for index, role in enumerate(roles):
                left = 124 + index * (role_width + 16)
                canvas.panel((left, 162, left + role_width, 206), fill=canvas.recess)
                canvas.text((left + 16, 170, left + role_width - 16, 201), role.upper(), 25, weight="bold")
        cursor = body_top
        for index, (tier, tier_height) in enumerate(zip(data.tiers, heights, strict=True)):
            color = self.TIER_COLORS[min(index, len(self.TIER_COLORS) - 1)]
            canvas.region(f"tier:{index}", (28, cursor, 1892, cursor + tier_height))
            canvas.panel((28, cursor, 108, cursor + tier_height), fill=color, outline=color)
            canvas.text(
                (34, cursor + 20, 102, cursor + 56), tier.tier, 30,
                fill="#162822", weight="bold", align="center", minimum=18,
            )
            if teams:
                row_top = cursor
                for offset in range(0, len(tier.teams), 2):
                    row = tier.teams[offset:offset + 2]
                    row_height = max(self.team_height(team) for team in row)
                    for number, team in enumerate(row):
                        left = 124 + number * 892
                        self.team(canvas, team, tier.tier, (left, row_top, left + 876, row_top + row_height))
                    row_top += row_height + 16
            else:
                for number, role_name in enumerate(roles):
                    left = 124 + number * (role_width + 16)
                    canvas.region(f"tier:{index}:{role_name}", (left, cursor, left + role_width, cursor + tier_height))
                    canvas.panel((left, cursor, left + role_width, cursor + tier_height))
                    role = next((role for role in tier.roles if role.role == role_name), None)
                    placements = role.placements if role else []
                    cell_width = (role_width - 32) // columns
                    for position, placement in enumerate(placements):
                        self.placement(
                            canvas, placement, tier.tier, role_name,
                            left + 16 + (position % columns) * cell_width,
                            cursor + 14 + (position // columns) * 190, cell_width,
                        )
                    if not placements:
                        canvas.text((left + 20, cursor + 18, left + role_width - 20, cursor + 50), "\u2014", 25, fill=MUTED)
            cursor += tier_height + 16
        canvas.region("footer", (28, height - 64, 1892, height))
        canvas.line(28, height - 63, 1892)
        canvas.text((28, height - 48, 1000, height - 16), "PRYDWEN.GG / SOURCE ORDER AND ALTERNATIVES PRESERVED", 19, fill=MUTED)
        canvas.text((1030, height - 48, 1892, height - 16), "ENKA ASSET FALLBACK / ARTWORK \u00a9 @perlicaXbot", 19, fill=MUTED, align="right")
        expected = (
            {
                "teams": data.total_count,
                "slots": sum(len(team.slots) for tier in data.tiers for team in tier.teams),
                "members": sum(len(team.core) + sum(len(slot.candidates) for slot in team.slots) for tier in data.tiers for team in tier.teams),
            }
            if teams else {"placements": data.total_count}
        )
        actual = {key: len(self.records.get(key, [])) for key in expected}
        if expected != actual:
            raise ValueError(f"Incomplete tier-list coverage: expected {expected}, drew {actual}")
        self.audit = {
            "character": kind, "card_type": kind, "theme": theme,
            "width": 1920, "height": height, "rendered_at": rendered_at.isoformat(),
            "expected_counts": expected, "drawn_counts": actual, "records": self.records,
            "text": canvas.text_records, "images": canvas.image_records, "regions": canvas.regions,
            "source_url": str(data.source.url), "source_fetched_at": data.source.fetched_at.isoformat(),
            "source_updated_on": data.source.updated_on.isoformat() if data.source.updated_on else None,
            "source_sha256": data.source.content_sha256, "enka_revision": self.enka.get("revision"),
            "missing_assets": sorted(self.assets.missing), "placeholder_assets": sorted(self.assets.placeholders),
            "fallback_assets": self.assets.fallbacks.copy(),
        }
        return canvas.image.convert("RGB")

    def header(self, canvas: Surface, data: Any, kind: str, rendered_at: datetime) -> None:
        canvas.region("header", (28, 12, 1892, 150))
        canvas.text((28, 17, 1050, 48), "ENDFIELD / FIELD INTELLIGENCE", 23, weight="bold", fill=ACCENT)
        title = "TEAM TIER LIST" if kind == "team_tierlist" else "CHARACTER TIER LIST"
        canvas.text((28, 53, 1220, 111), title, 48, weight="bold")
        description = "Grouped teammate alternatives / choose one per slot" if kind == "team_tierlist" else "Prydwen editorial rankings / forms and role placements"
        canvas.text((28, 116, 1230, 145), description, 23, fill=MUTED)
        display_time = rendered_at.astimezone()
        canvas.text((1240, 28, 1892, 58), f"RENDERED {display_time:%Y-%m-%d %H:%M %z}", 23, align="right", fill=ACCENT)
        updated = data.source.updated_on.isoformat() if data.source.updated_on else "NOT PROVIDED"
        canvas.text((1240, 67, 1892, 95), f"PRYDWEN UPDATED {updated}", 21, align="right", fill=MUTED)
        canvas.text((1240, 108, 1892, 138), f"{data.total_count:02d} {'COMPOSITIONS' if kind == 'team_tierlist' else 'ROLE PLACEMENTS'}", 23, align="right", fill=MUTED)

    def placement(self, canvas: Surface, entry: TierPlacement, tier: str, role: str, left: int, top: int, width: int) -> None:
        icon_size = min(96, width - 12)
        portrait_box = (left, top, left + icon_size, top + icon_size)
        canvas.portrait(self.assets.entity(entry.character), portrait_box, rarity=entry.character.rarity or 0)
        canvas.text((left, top + 102, left + width - 8, top + 148), entry.character.name, 21, minimum=13, max_lines=2)
        badges = [*(["new"] if entry.is_new else []), *(["watchlist"] if entry.watchlist else [])]
        if entry.movement in {"up", "down"}:
            badges.append(entry.movement)
        tags = []
        for tag in dict.fromkeys([*entry.tags, *([entry.form] if entry.form else [])]):
            words = re.findall(r"[a-z]+", tag.casefold())
            if "watchlist" in words:
                badges.append("watchlist")
                badges.extend(direction for direction in ("up", "down") if direction in words)
            elif words in (["new"], ["up"], ["down"]):
                badges.append(words[0])
            else:
                tags.append(tag)
        badges = list(dict.fromkeys(badges))
        badge_left = left + icon_size - 2 - sum(38 if kind == "new" else 24 for kind in badges) - max(0, len(badges) - 1) * 2
        for kind in badges:
            badge_width = 38 if kind == "new" else 24
            self.status_badge(canvas, kind, (badge_left, top + 2, badge_left + badge_width, top + 26), portrait_box, entry.character.identifier)
            badge_left += badge_width + 2
        canvas.text((left, top + 151, left + width - 8, top + 184), " / ".join(tags), 16, minimum=10, max_lines=2, fill=ACCENT)
        self.records.setdefault("placements", []).append({"tier": tier, "role": role, **entry.model_dump(mode="json")})

    def status_badge(self, canvas: Surface, kind: str, box: Box, portrait_box: Box, character: str) -> None:
        scale = 3
        width, height = box[2] - box[0], box[3] - box[1]
        badge = Image.new("RGBA", (width * scale, height * scale))
        draw = ImageDraw.Draw(badge)
        color = "#3B82F6" if kind == "watchlist" else "#E64B51" if kind in {"new", "down"} else "#218966"
        draw.rounded_rectangle((0, 0, width * scale - 1, height * scale - 1), radius=3 * scale, fill=color)
        if kind == "new":
            draw.text((width * scale / 2, height * scale / 2 - scale), "NEW", font=font(self.assets.root, 17 * scale, "bold"), fill="white", anchor="mm")
        elif kind == "watchlist":
            points = [(4, 12), (7, 8), (12, 6), (17, 8), (20, 12), (17, 16), (12, 18), (7, 16), (4, 12)]
            draw.line([(horizontal * scale, vertical * scale) for horizontal, vertical in points], fill="white", width=2 * scale, joint="curve")
            draw.ellipse((10 * scale, 10 * scale, 14 * scale, 14 * scale), fill="white")
        else:
            tip, tail, shoulder = (18, 5, 12) if kind == "down" else (6, 19, 12)
            draw.line((12 * scale, tail * scale, 12 * scale, tip * scale), fill="white", width=2 * scale)
            draw.line((6 * scale, shoulder * scale, 12 * scale, tip * scale, 18 * scale, shoulder * scale), fill="white", width=2 * scale, joint="curve")
        canvas.image.alpha_composite(badge.resize((width, height), Image.Resampling.LANCZOS), box[:2])
        self.records.setdefault("status_badges", []).append({
            "kind": kind, "character": character, "box": box, "portrait_box": portrait_box,
            "section": canvas.active_region[0], "region": canvas.active_region[1],
        })

    @staticmethod
    def team_height(team: TeamComposition) -> int:
        rows = max([ceil(len(team.core) / 2), *(ceil(len(slot.candidates) / 2) for slot in team.slots), 2])
        return 92 + rows * 112 + 16

    def team(self, canvas: Surface, team: TeamComposition, tier: str, box: Box) -> None:
        left, top, right, bottom = box
        canvas.region(f"team:{team.identifier}", box)
        canvas.panel(box)
        canvas.text((left + 18, top + 14, right - 190, top + 52), team.name, 31, minimum=18, max_lines=1, weight="bold")
        canvas.text((right - 180, top + 21, right - 18, top + 48), (team.archetype or "TEAM").upper(), 19, minimum=12, align="right", fill=ACCENT)
        canvas.line(left + 18, top + 61, right - 18)
        group_count = max(4, len(team.slots) + 1)
        column_width = (right - left - 36) // group_count
        groups = [("CORE", team.core, None), *[(slot.role_label or f"SLOT {slot.position}", slot.candidates, slot) for slot in team.slots]]
        for number, (label, candidates, slot) in enumerate(groups):
            group_left = left + 18 + number * column_width
            divider_x = group_left + column_width - 6
            canvas.draw.line((divider_x, top + 70, divider_x, bottom - 14), fill=canvas.muted, width=2)
            self.records.setdefault("slot_dividers", []).append({
                "team": team.identifier, "after": slot.position if slot else "core",
                "box": (divider_x, top + 70, divider_x + 2, bottom - 13),
                "section": canvas.active_region[0], "region": canvas.active_region[1],
            })
            canvas.text((group_left, top + 73, group_left + column_width - 8, top + 96), label.upper(), 18, minimum=10, fill=ACCENT)
            if slot is not None:
                self.records.setdefault("slots", []).append({"team": team.identifier, **slot.model_dump(mode="json")})
            if not candidates:
                canvas.text((group_left, top + 108, group_left + column_width - 8, top + 138), "\u2014", 23, fill=MUTED)
            cell_width = column_width // 2
            icon_size = min(64, cell_width - 12)
            for index, character in enumerate(candidates):
                position_x = group_left + (index % 2) * cell_width
                position_y = top + 104 + (index // 2) * 112
                canvas.portrait(self.assets.entity(character), (position_x, position_y, position_x + icon_size, position_y + icon_size), rarity=character.rarity or 0)
                canvas.text((position_x, position_y + icon_size + 5, position_x + cell_width - 7, position_y + 109), character.name, 16, minimum=10, max_lines=2)
                self.records.setdefault("members", []).append({"team": team.identifier, "slot": slot.position if slot else "core", "identifier": character.identifier})
        self.records.setdefault("teams", []).append({"tier": tier, "identifier": team.identifier, "name": team.name})
