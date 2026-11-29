"""Check all published build cards for coverage, bounds, overlaps, and image anomalies."""

from __future__ import annotations

import json
from itertools import combinations
from pathlib import Path

from PIL import Image

from endfield_guide.model import BuildMetadata, TeamTierListMetadata, TierListMetadata

ROOT = Path(__file__).resolve().parents[1]
CARD_SIZE = (1920, 1440)


def overlap(first: list[int], second: list[int]) -> bool:
    width = min(first[2], second[2]) - max(first[0], second[0])
    height = min(first[3], second[3]) - max(first[1], second[1])
    return width > 1 and height > 1


def contained(inner: list[int], outer: list[int]) -> bool:
    return inner[0] >= outer[0] and inner[1] >= outer[1] and inner[2] <= outer[2] and inner[3] <= outer[3]


def verify_audit(
    identifier: str, theme: str, audit: dict, *, card_size: tuple[int, int] = CARD_SIZE
) -> dict[str, object]:
    if audit.get("character") != identifier or audit.get("theme") != theme:
        raise ValueError(f"{identifier} {theme}: audit identity does not match metadata")
    if audit.get("width") != card_size[0] or audit.get("height") != card_size[1]:
        raise ValueError(f"{identifier} {theme}: unexpected dimensions in layout audit")
    if audit.get("expected_counts") != audit.get("drawn_counts"):
        raise ValueError(f"{identifier} {theme}: some source options were not drawn")

    for record in audit.get("text", []):
        for ink in record.get("ink", []):
            if not contained(ink, record["box"]):
                raise ValueError(f"{identifier} {theme}: text ink escaped {record['value']!r}")
    for first, second in combinations(audit.get("text", []), 2):
        for left in first.get("ink", []):
            for right in second.get("ink", []):
                if overlap(left, right):
                    raise ValueError(
                        f"{identifier} {theme}: overlapping text "
                        f"{first['value']!r} / {second['value']!r}"
                    )

    regions = {record["name"]: record["box"] for record in audit.get("regions", [])}
    for record in audit.get("records", {}).get("status_badges", []):
        if not contained(record["box"], record["portrait_box"]) or not contained(record["box"], record["region"]):
            raise ValueError(f"{identifier} {theme}: status badge escaped its portrait")
        if not any(image["box"] == record["portrait_box"] for image in audit.get("images", [])):
            raise ValueError(f"{identifier} {theme}: status badge has no matching portrait")
    for record in audit.get("records", {}).get("slot_dividers", []):
        if not contained(record["box"], record["region"]):
            raise ValueError(f"{identifier} {theme}: slot divider escaped its team panel")
        for image in audit.get("images", []):
            if image["section"] == record["section"] and overlap(record["box"], image["box"]):
                raise ValueError(f"{identifier} {theme}: slot divider overlaps a portrait")
        for text in audit.get("text", []):
            if text["section"] == record["section"] and any(overlap(record["box"], ink) for ink in text.get("ink", [])):
                raise ValueError(f"{identifier} {theme}: slot divider overlaps text")
    for record in audit.get("images", []):
        region = regions.get(record["section"])
        if region is None or region != record["region"] or not contained(record["box"], region):
            raise ValueError(
                f"{identifier} {theme}: image placement escaped its {record['section']} region"
            )
        if record["available"]:
            for text in audit.get("text", []):
                if text["section"] != record["section"] or record["section"] == "damage":
                    continue
                if any(overlap(record["box"], ink) for ink in text.get("ink", [])):
                    raise ValueError(
                        f"{identifier} {theme}: image overlaps text in {record['section']}"
                    )

    return {
        "character": identifier,
        "theme": theme,
        "dimensions": f"{card_size[0]}x{card_size[1]}",
        "image_placements": len(audit.get("images", [])),
        "placeholder_assets": len(audit.get("placeholder_assets", [])),
        "checks": "passed",
    }


def verify_card(
    identifier: str, theme: str, relative_path: str, *, card_size: tuple[int, int] = CARD_SIZE
) -> dict[str, object]:
    path = ROOT / relative_path
    audit_path = path.with_suffix(".audit.json")
    if not path.is_file() or not audit_path.is_file():
        raise ValueError(f"{identifier} {theme}: card image or layout audit is missing")
    with Image.open(path) as image:
        if image.mode != "RGB" or image.size != card_size:
            raise ValueError(f"{identifier} {theme}: expected an RGB {card_size} PNG")
        image.verify()
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    return verify_audit(identifier, theme, audit, card_size=card_size)


def main() -> None:
    metadata_path = ROOT / "outputs" / "builds" / "metadata.json"
    metadata = BuildMetadata.model_validate_json(metadata_path.read_text(encoding="utf-8"))
    reports = [
        verify_card(character.identifier, theme, card.path)
        for character in metadata.characters
        for theme, card in character.images.items()
    ]
    if not reports:
        raise ValueError("No rendered build cards were found in metadata")
    for kind, model in (("tierlist", TierListMetadata), ("team_tierlist", TeamTierListMetadata)):
        tier_metadata = model.model_validate_json(
            (ROOT / "outputs" / kind / "metadata.json").read_text(encoding="utf-8")
        )
        if set(tier_metadata.images) != {"light", "dark"}:
            raise ValueError(f"{kind}: both theme variants must be published")
        for theme, image in tier_metadata.images.items():
            audit = json.loads((ROOT / image.path).with_suffix(".audit.json").read_text(encoding="utf-8"))
            if image.rendered_at.isoformat() != audit["rendered_at"] or image.source_sha256 != audit["source_sha256"]:
                raise ValueError(f"{kind} {theme}: metadata provenance does not match the rendered image")
            expected_count = len(tier_metadata.placements) if kind == "tierlist" else len(tier_metadata.teams)
            key = "placements" if kind == "tierlist" else "teams"
            if audit["drawn_counts"][key] != expected_count:
                raise ValueError(f"{kind} {theme}: metadata and rendered content disagree")
            reports.append(verify_card(kind, theme, image.path, card_size=(image.width, image.height)))
    print(json.dumps(reports, indent=2))


if __name__ == "__main__":
    main()
