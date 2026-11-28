"""The selected white, concise Studio design rendered directly with Pillow."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from PIL import Image, ImageDraw, ImageOps
from prydwen.games.endfield.models.builds import CharacterBuild, EquipmentRef

from .data import AssetStore
from .surface import ACCENT, GOLD, MUTED, RECESS, Box, Surface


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

    def render(self, build: CharacterBuild, *, profile: dict[str, Any]) -> Image.Image:
        """Return a 1920 by 1440 RGB card with complete options and concise labels."""
        self.records = {}
        self.assets.missing.clear()
        canvas = Surface(self.assets.root)
        options = piece_options(build)
        avatar = self.enka["characters"][profile["enka_character"]]
        if avatar["name"].casefold() != build.character.name.casefold():
            raise ValueError("The Enka artwork belongs to a different character")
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
        if self.assets.missing:
            raise ValueError("Missing assets: " + ", ".join(sorted(self.assets.missing)))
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
            "attributes": len(profile["attributes"]),
            "ratings": len(build.review.ratings),
        }
        actual = {key: len(self.records.get(key, [])) for key in expected}
        if actual != expected:
            raise ValueError(f"Incomplete card coverage: expected {expected}, drew {actual}")
        self.audit = {
            "character": build.character.identifier,
            "design": "white-concise-studio",
            "width": canvas.image.width,
            "height": canvas.image.height,
            "expected_counts": expected,
            "drawn_counts": actual,
            "records": self.records,
            "text": canvas.text_records,
            "font_sizes": dict(sorted(Counter(record["size"] for record in canvas.text_records).items())),
            "missing_assets": sorted(self.assets.missing),
            "source_url": str(build.source.url),
            "source_fetched_at": build.source.fetched_at.isoformat(),
            "enka_revision": self.enka["revision"],
            "enka_character": avatar["canonical_id"],
            "rotations_retained_in_data": sum(len(team.rotations) for team in build.teams),
        }
        return canvas.image.convert("RGB")

    def masthead(self, canvas: Surface) -> None:
        """Label the selected game and design without competing with the build data."""
        canvas.paste(self.assets.icon("professions", "supporter"), (28, 24, 53, 49), tint=ACCENT)
        canvas.text((65, 24, 210, 51), "ENDFIELD", 26, weight="bold")
        canvas.text((230, 29, 760, 54), "OPERATOR BUILD GUIDE", 20, fill=MUTED)
        canvas.text((1460, 29, 1892, 54), "STUDIO  /  WHITE CONCISE", 20, fill=ACCENT, align="right")
        canvas.line(28, 61, 1892)

    def weapons(self, canvas: Surface, build: CharacterBuild, box: Box) -> None:
        """Draw every weapon row, including duplicate weapons with distinct source comparisons."""
        canvas.panel(box)
        canvas.heading(box, "Weapons", "All options  /  solo \u00b7 team", len(build.weapons))
        start_x, top, right, bottom = box
        row_height = (bottom - top - 102) // max(1, len(build.weapons))
        for index, option in enumerate(build.weapons):
            position_y = top + 95 + index * row_height
            canvas.text(
                (start_x + 18, position_y + 13, start_x + 48, position_y + 42),
                f"{index + 1:02}",
                20,
                fill=MUTED,
            )
            tile = (start_x + 53, position_y + 3, start_x + 129, position_y + 79)
            canvas.panel(tile, fill=RECESS, outline=RECESS, radius=8)
            canvas.paste(
                self.assets.entity(option.weapon), (tile[0] + 3, tile[1] + 3, tile[2] - 3, tile[3] - 3)
            )
            canvas.text(
                (start_x + 141, position_y + 5, right - 101, position_y + 35),
                option.weapon.name,
                26,
                weight="bold",
                minimum=23,
                max_lines=1,
            )
            detail = f"P{option.potential}" if option.potential is not None else ""
            if option.weapon.base_attack is not None:
                detail += f"  \u00b7  ATK {option.weapon.base_attack}"
            canvas.text(
                (start_x + 141, position_y + 42, right - 101, position_y + 67), detail, 20, fill=MUTED
            )
            canvas.text(
                (right - 102, position_y + 4, right - 18, position_y + 35),
                percent(option.performance.solo_percent),
                26,
                weight="bold",
                align="right",
            )
            canvas.text(
                (right - 102, position_y + 42, right - 18, position_y + 67),
                percent(option.performance.team_percent),
                21,
                fill=MUTED,
                align="right",
            )
            canvas.draw.rectangle((start_x + 141, position_y + 75, right - 120, position_y + 78), fill=RECESS)
            fraction = min(float(option.performance.solo_percent or 0) / 100, 1)
            canvas.draw.rectangle(
                (
                    start_x + 141,
                    position_y + 75,
                    start_x + 141 + int((right - start_x - 261) * fraction),
                    position_y + 78,
                ),
                fill=ACCENT,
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
        canvas.panel(box)
        canvas.heading(box, "Teams", "All compositions  /  rotations separately", len(build.teams))
        start_x, top, right, bottom = box
        row_height = (bottom - top - 104) // max(1, len(build.teams))
        for index, team in enumerate(build.teams):
            position_y = top + 99 + index * row_height
            canvas.text(
                (start_x + 18, position_y + 19, start_x + 53, position_y + 50),
                f"{index + 1:02}",
                26,
                weight="bold",
            )
            members_left = start_x + 65
            member_width = (right - members_left - 16) // max(1, len(team.members))
            for number, member in enumerate(team.members):
                left = members_left + number * member_width
                canvas.portrait(
                    self.assets.entity(member),
                    (
                        left + (member_width - 64) // 2,
                        position_y,
                        left + (member_width + 64) // 2,
                        position_y + 64,
                    ),
                )
                canvas.text(
                    (left, position_y + 71, left + member_width, position_y + row_height - 4),
                    member.name,
                    19,
                    align="center",
                    minimum=18,
                    max_lines=1,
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
        canvas.panel(box)
        canvas.heading(box, "Gear sets", "Complete loadouts  /  grouped alternatives", len(build.gear_sets))
        start_x, top, right, bottom = box
        gap = 16
        width = (right - start_x - 36 - gap * (len(build.gear_sets) - 1)) // max(1, len(build.gear_sets))
        for index, option in enumerate(build.gear_sets):
            left = start_x + 18 + index * (width + gap)
            edge = left + width
            inner_top = top + 94
            canvas.panel((left, inner_top, edge, bottom - 18), fill="#F5F7F2", radius=9)
            canvas.text(
                (left + 13, inner_top + 15, left + 47, inner_top + 43),
                f"S{index + 1}",
                21,
                fill=ACCENT,
                weight="bold",
            )
            canvas.text(
                (left + 53, inner_top + 13, edge - 96, inner_top + 47),
                option.name,
                27,
                weight="bold",
                minimum=25,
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
            piece_width = (width - 26) // max(1, len(option.pieces))
            kit_number = 0
            for number, piece in enumerate(option.pieces):
                position_x = left + 13 + number * piece_width
                tile = (position_x, inner_top + 62, position_x + piece_width - 8, inner_top + 143)
                canvas.panel(tile, fill="#E9EEE6", outline="#E9EEE6", radius=7)
                canvas.paste(self.assets.entity(piece), (tile[0] + 5, tile[1] + 5, tile[2] - 5, tile[3] - 5))
                slot = piece.slot or "Gear"
                if slot == "Kit":
                    kit_number += 1
                    slot = f"Kit {kit_number}"
                canvas.text(
                    (position_x, inner_top + 153, position_x + piece_width - 8, inner_top + 176),
                    slot.upper(),
                    18,
                    fill=MUTED,
                )
                canvas.text(
                    (position_x, inner_top + 182, position_x + piece_width - 8, inner_top + 253),
                    short_piece(piece.name),
                    20,
                    minimum=18,
                    max_lines=3,
                )
                self.record(
                    "loadout_pieces",
                    {"set": index + 1, "slot": slot, "identifier": piece.identifier, "name": piece.name},
                )
            canvas.line(left + 13, inner_top + 258, edge - 13)
            cursor = inner_top + 271
            for number, alternative in enumerate(option.alternatives, start=1):
                reference = f"A{index + 1}.{number}"
                canvas.text(
                    (left + 13, cursor, left + 66, cursor + 25), reference, 18, fill=ACCENT, weight="bold"
                )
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
                used = canvas.text(
                    (left + 75, cursor, edge - 14, bottom - 28),
                    label + "  \u00b7 " + condition,
                    19,
                    max_lines=2,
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
                cursor += max(32, used + 10)
            self.record("sets", {"index": index + 1, "name": option.name})

    def pieces(self, canvas: Surface, options: list[PieceOption], box: Box) -> None:
        """Show every distinct Armor, Gloves, and Kit option with its exact source references."""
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
        for column, slot in enumerate(("Armor", "Gloves", "Kit")):
            left = start_x + 19 + column * (width + gap)
            edge = left + width
            entries = [entry for entry in options if entry.piece.slot == slot]
            title = "KITS  \u00d7 2 SLOTS" if slot == "Kit" else slot.upper()
            canvas.text((left, top + 99, edge - 32, top + 126), title, 22, weight="bold")
            canvas.text((edge - 32, top + 100, edge, top + 126), len(entries), 21, fill=ACCENT, align="right")
            canvas.line(left, top + 136, edge)
            row_height = (bottom - top - 153) // max(5, len(entries))
            for index, entry in enumerate(entries):
                position_y = top + 148 + index * row_height
                canvas.panel(
                    (left, position_y + 7, left + 45, position_y + 52), fill=RECESS, outline=RECESS, radius=6
                )
                canvas.paste(
                    self.assets.entity(entry.piece), (left + 2, position_y + 9, left + 43, position_y + 50)
                )
                text_left = left + 55
                height = canvas.text(
                    (text_left, position_y + 3, edge, position_y + 48),
                    short_piece(entry.piece.name),
                    21,
                    minimum=19,
                    max_lines=2,
                )
                canvas.text(
                    (text_left, position_y + max(32, height + 7), edge, position_y + row_height - 2),
                    " / ".join(entry.references),
                    17,
                    fill=ACCENT,
                )
                if index < len(entries) - 1:
                    canvas.line(left, position_y + row_height - 1, edge, "#E6ECE5")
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
        start_x, top, right, bottom = box
        canvas.panel(box, fill="#E7EEE3", outline="#E7EEE3")
        canvas.draw.ellipse((start_x + 22, top + 66, right - 22, top + 346), fill="#DCE6D5")
        for offset in range(5):
            canvas.draw.line(
                (start_x, top + 110 + offset * 53, right, top + 12 + offset * 53), fill="#D2DFCC", width=1
            )
        hero = self.assets.entity(build.character, "portrait") or self.assets.entity(build.character, "card")
        if hero is None:
            raise ValueError("The character illustration is missing")
        hero = ImageOps.fit(hero, (right - start_x, 423), Image.Resampling.LANCZOS, centering=(0.5, 0.5))
        canvas.paste(hero, (start_x, top + 10, right, top + 433))
        left, edge = start_x + 19, right - 19
        canvas.text(
            (left, top + 443, edge, top + 471), f"{build.character.rarity} STAR OPERATOR", 20, fill=MUTED
        )
        star = self.assets.icon("rarity", "star")
        for index in range(build.character.rarity or 0):
            canvas.paste(star, (left + index * 24, top + 478, left + index * 24 + 19, top + 497), tint=GOLD)
        canvas.text(
            (left - 3, top + 512, edge, top + 608),
            build.character.name,
            94,
            weight="bold",
            minimum=48,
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
            position_y = top + 619 + index * 34
            canvas.paste(
                self.assets.icon(category, icon), (left, position_y, left + 24, position_y + 24), tint=ACCENT
            )
            canvas.text(
                (left + 35, position_y + 1, edge, position_y + 28), label or "Unknown", 23, weight="semibold"
            )
        position_y = top + 728
        rating_width = (edge - left - 8) // max(1, len(build.review.ratings))
        for index, rating in enumerate(build.review.ratings):
            position_x = left + index * (rating_width + 8)
            canvas.panel(
                (position_x, position_y, position_x + rating_width, position_y + 38), fill="#FAFCF7", radius=5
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
        canvas.line(left, top + 785, edge, "#CAD7C3")
        level = profile["level"]
        canvas.text((left, top + 800, edge, top + 825), f"BASE  /  LV. {level}", 19, fill=MUTED)
        base_stats = [
            ("hp", "HP", avatar["base_hp_by_level"][level - 1]),
            ("attack", "ATK", avatar["base_atk_by_level"][level - 1]),
        ]
        half_width = (edge - left - 12) // 2
        for index, (icon, label, value) in enumerate(base_stats):
            position_x = left + index * (half_width + 12)
            canvas.paste(
                self.assets.icon("stats", icon),
                (position_x, top + 840, position_x + 21, top + 861),
                tint=MUTED,
            )
            canvas.text(
                (position_x + 28, top + 839, position_x + half_width, top + 864), label, 19, fill=MUTED
            )
            canvas.text(
                (position_x, top + 871, position_x + half_width, top + 908),
                f"{int(value):,}",
                31,
                weight="bold",
            )
        canvas.line(left, top + 918, edge, "#CAD7C3")
        for index, attribute in enumerate(profile["attributes"]):
            position_x = left + (index % 2) * (half_width + 12)
            position_y = top + 930 + (index // 2) * 50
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
        """Keep every recommended partner as a readable portrait and name."""
        canvas.panel(box)
        canvas.heading(box, "Synergies", "Recommended partners", len(build.synergies))
        start_x, top, right, _ = box
        width = (right - start_x - 30) // max(1, len(build.synergies))
        for index, synergy in enumerate(build.synergies):
            left = start_x + 15 + index * width
            canvas.portrait(
                self.assets.entity(synergy.character),
                (left + (width - 58) // 2, top + 110, left + (width + 58) // 2, top + 168),
            )
            canvas.text(
                (left, top + 180, left + width, top + 230),
                synergy.character.name,
                19,
                align="center",
                minimum=17,
                max_lines=2,
            )
            self.record("synergies", synergy.character.identifier)

    def potentials(self, canvas: Surface, build: CharacterBuild, box: Box) -> None:
        """Keep all five cumulative solo/team comparisons and add the real potential glyphs."""
        canvas.panel(box)
        canvas.heading(box, "Potentials", "Cumulative solo  /  team")
        start_x, top, right, _ = box
        width = (right - start_x - 26) // max(1, len(build.potentials))
        for index, potential in enumerate(build.potentials):
            left = start_x + 13 + index * width
            center = left + width // 2
            canvas.icon_tile(
                self.assets.icon("potential", str(potential.potential)),
                (center - 23, top + 96, center + 23, top + 142),
            )
            canvas.text(
                (left, top + 150, left + width, top + 174),
                f"P{potential.potential}",
                19,
                fill=ACCENT,
                align="center",
            )
            canvas.text(
                (left, top + 185, left + width, top + 217),
                percent(potential.performance.solo_percent),
                26,
                weight="bold",
                align="center",
            )
            canvas.text(
                (left, top + 224, left + width, top + 249),
                percent(potential.performance.team_percent),
                20,
                fill=MUTED,
                align="center",
            )
            if index:
                canvas.draw.line((left - 2, top + 100, left - 2, top + 240), fill="#E6ECE5", width=1)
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
        canvas.panel(box)
        canvas.heading(box, "Damage split", "Published damage shares")
        if len(build.calculations.charts) != 1:
            raise ValueError("The selected composition currently expects one damage chart")
        chart = build.calculations.charts[0]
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
        for contribution in chart.contributions:
            end = angle + float(contribution.percent) * 3.6
            if end > angle:
                pie_draw.pieslice((0, 0, 543, 543), angle, end, fill=colors.get(contribution.label, MUTED))
            angle = end
            self.record("slices", {"label": contribution.label, "percent": str(contribution.percent)})
        pie_draw.ellipse((64, 64, 479, 479), fill="#FFFFFF")
        canvas.paste(pie, circle)
        largest = max(chart.contributions, key=lambda contribution: contribution.percent)
        canvas.text(
            (circle[0] + 14, top + 143, circle[2] - 14, top + 180),
            percent(largest.percent),
            29,
            weight="bold",
            align="center",
            minimum=26,
        )
        short_skill = {
            "Basic Attack": "Basic",
            "Battle Skill": "Battle",
            "Combo Skill": "Combo",
            "Ultimate": "Ultimate",
        }
        canvas.text(
            (circle[0] + 18, top + 185, circle[2] - 18, top + 210),
            short_skill.get(largest.label, largest.label),
            19,
            fill=ACCENT,
            align="center",
        )
        for index, contribution in enumerate(chart.contributions):
            position_y = top + 107 + index * 34
            canvas.draw.ellipse(
                (start_x + 174, position_y + 5, start_x + 183, position_y + 14),
                fill=colors.get(contribution.label, MUTED),
            )
            canvas.text(
                (start_x + 194, position_y, right - 86, position_y + 26),
                short_skill.get(contribution.label, contribution.label),
                20,
                fill=MUTED,
            )
            canvas.text(
                (right - 86, position_y, right - 15, position_y + 27),
                percent(contribution.percent),
                21,
                weight="bold",
                align="right",
            )

    def priority(self, canvas: Surface, build: CharacterBuild, avatar: dict, box: Box) -> None:
        """Use Si's Enka skill artwork while retaining every exact priority operator."""
        canvas.panel(box)
        canvas.heading(
            box, "Skill priority", " / ".join(priority.archetype for priority in build.skill_priority)
        )
        if len(build.skill_priority) != 1:
            raise ValueError("The selected composition currently expects one priority row")
        start_x, top, right, _ = box
        priority = build.skill_priority[0]
        width = (right - start_x - 30) // len(priority.skills)
        short_skill = {
            "Basic Attack": "Basic",
            "Battle Skill": "Battle",
            "Combo Skill": "Combo",
            "Ultimate": "Ultimate",
        }
        for index, skill in enumerate(priority.skills):
            left = start_x + 15 + index * width
            center = left + width // 2
            if skill not in avatar["skills"]:
                raise ValueError(f"No verified Enka icon for {skill}")
            canvas.icon_tile(
                self.assets.image(avatar["skills"][skill]), (center - 30, top + 111, center + 30, top + 171)
            )
            canvas.text(
                (left, top + 185, left + width - 2, top + 214),
                short_skill.get(skill, skill),
                21,
                align="center",
                minimum=19,
                max_lines=1,
            )
            if index < len(priority.operators):
                operator = priority.operators[index]
                canvas.text(
                    (left + width - 8, top + 124, left + width + 16, top + 157),
                    operator,
                    27,
                    fill=ACCENT,
                    align="center",
                )
            self.record(
                "skills",
                {
                    "name": skill,
                    "icon": avatar["skills"][skill],
                    "operator_after": priority.operators[index] if index < len(priority.operators) else None,
                },
            )

    def footer(self, canvas: Surface, build: CharacterBuild) -> None:
        """Keep patch labels and snapshot provenance visible at readable size."""
        canvas.line(28, 1401, 1892)
        canvas.text(
            (28, 1412, 490, 1439), "PRYDWEN.GG  /  ARKNIGHTS: ENDFIELD", 18, weight="semibold", fill=MUTED
        )
        patch = f"BUILD {build.updates.build_patch}  \u00b7  REVIEW {build.updates.review_patch}  \u00b7  TEAMS {build.updates.teams_patch}"
        canvas.text((500, 1412, 1100, 1439), patch, 18, fill=MUTED, align="center")
        source_date = build.source.fetched_at.date().isoformat()
        canvas.text(
            (1110, 1412, 1892, 1439),
            f"SNAPSHOT {source_date}  /  ENKA ICONS  /  ARTWORK \u00a9 OWNERS",
            18,
            fill=MUTED,
            align="right",
        )
