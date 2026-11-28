"""Independently verify exported option identities, original percentages, assets, and image bounds."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from decimal import Decimal
from itertools import combinations
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def display(value: str | None) -> str:
    """Compare displayed numbers with the source decimals, ignoring harmless trailing zeros."""
    return "\u2014" if value is None else f"{Decimal(value).normalize():f}%"


def verify(identifier: str) -> dict:
    """Compare the saved render trace against the original JSON instead of the drawing loops."""
    data = json.loads((ROOT / "data/builds.json").read_text(encoding="utf-8"))
    entry = data["builds"][identifier]
    build = entry["full"]
    report = json.loads(
        (ROOT / f"examples/output/character/{identifier}/render-report.json").read_text(encoding="utf-8")
    )
    records = report["records"]
    expected_weapons = [
        {
            "identifier": row["weapon"]["identifier"],
            "potential": row["potential"],
            "solo": display(row["performance"]["solo_percent"]),
            "team": display(row["performance"]["team_percent"]),
        }
        for row in build["weapons"]
    ]
    assert records["weapons"] == expected_weapons, "Weapon rows or comparisons changed"
    assert [row["name"] for row in records["sets"]] == [row["name"] for row in build["gear_sets"]]
    loadout_ids = [piece["identifier"] for option in build["gear_sets"] for piece in option["pieces"]]
    assert [row["identifier"] for row in records["loadout_pieces"]] == loadout_ids, (
        "A loadout piece was omitted"
    )
    grouped_ids = [
        [piece["identifier"] for piece in alt["pieces"]]
        for option in build["gear_sets"]
        for alt in option["alternatives"]
    ]
    assert [row["pieces"] for row in records["alternatives"]] == grouped_ids, "Replacement grouping changed"
    expected_piece_ids = set(loadout_ids) | {identifier for group in grouped_ids for identifier in group}
    expected_piece_ids.update(row["piece"]["identifier"] for row in build["gear_pieces"] if row["piece"])
    assert {row["identifier"] for row in records["pieces"]} == expected_piece_ids, "Slot options were omitted"
    assert [row["members"] for row in records["teams"]] == [
        [member["identifier"] for member in team["members"]] for team in build["teams"]
    ]
    assert records["synergies"] == [row["character"]["identifier"] for row in build["synergies"]]
    for source, drawn in zip(build["potentials"], records["potentials"], strict=True):
        assert source["potential"] == drawn["potential"]
        assert display(source["performance"]["solo_percent"]) == drawn["solo"]
        assert display(source["performance"]["team_percent"]) == drawn["team"]
    slices = [row for chart in build["calculations"]["charts"] for row in chart["contributions"]]
    assert [(row["label"], Decimal(row["percent"])) for row in records["slices"]] == [
        (row["label"], Decimal(row["percent"])) for row in slices
    ]
    assert [row["name"] for row in records["skills"]] == [
        skill for priority in build["skill_priority"] for skill in priority["skills"]
    ]
    assert [row["operator_after"] for row in records["skills"] if row["operator_after"] is not None] == [
        operator for priority in build["skill_priority"] for operator in priority["operators"]
    ]
    assert records["attributes"] == entry["profile"]["attributes"]
    assert records["ratings"] == [
        {"role": rating["role"], "tier": rating["tier"]} for rating in build["review"]["ratings"]
    ]
    assert report["rotations_retained_in_data"] == sum(len(team["rotations"]) for team in build["teams"])
    assert report["drawn_counts"] == report["expected_counts"]
    assert not report["missing_assets"]
    enka = json.loads((ROOT / "data/enka.json").read_text(encoding="utf-8"))
    assert len(enka["tables"]) == 10 and "avatars" in enka["tables"]
    avatar = enka["characters"][entry["profile"]["enka_character"]]
    assert avatar["name"] == build["character"]["name"]
    assert all(record["icon"] == avatar["skills"][record["name"]] for record in records["skills"])
    assets = ROOT / ".sk_assets"
    pointer = json.loads((assets / "current.json").read_text(encoding="utf-8"))
    snapshot = assets / "snapshots" / pointer["directory"]
    assert pointer["directory"].startswith(report["enka_revision"])
    for table in enka["tables"]:
        assert isinstance(json.loads((snapshot / f"{table}.json").read_text(encoding="utf-8")), dict)
    for record in records["skills"]:
        with Image.open(ROOT / data["assets"][record["icon"]]) as icon:
            icon.verify()
    for text in report["text"]:
        assert text["size"] >= 17, f"Tiny type: {text['value']}"
        assert text["weight"] in {"semibold", "bold"}
        left, top, right, bottom = text["box"]
        for bounds in text["ink"]:
            assert (
                bounds[0] >= left - 1
                and bounds[1] >= top - 1
                and bounds[2] <= right + 1
                and bounds[3] <= bottom + 1
            )
    for first, second in combinations(report["text"], 2):
        for first_ink in first["ink"]:
            for second_ink in second["ink"]:
                width = min(first_ink[2], second_ink[2]) - max(first_ink[0], second_ink[0])
                height = min(first_ink[3], second_ink[3]) - max(first_ink[1], second_ink[1])
                assert width <= 1 or height <= 1, f"Overlapping labels: {first['value']} / {second['value']}"
    for name in ("png", "jpeg"):
        path = ROOT / report["files"][name]["path"]
        with Image.open(path) as image:
            assert image.mode == "RGB" and image.size == (1920, 1440)
            assert image.width + image.height <= 10_000
            assert max(image.size) / min(image.size) <= 20
            image.verify()
        assert path.stat().st_size <= 10_000_000
    if identifier == "si":
        assert report["drawn_counts"]["weapons"] == 4
        assert Counter(row["slot"] for row in records["pieces"]) == {"Armor": 4, "Gloves": 3, "Kit": 5}
        assert [row["condition"] for row in records["alternatives"]] == ["Energy", "Damage", "P4+", "Energy"]
    return {
        "character": identifier,
        "checks": "passed",
        "coverage": report["drawn_counts"],
        "enka_revision": report["enka_revision"],
        "dimensions": "1920x1440",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--identifier", default="si")
    arguments = parser.parse_args()
    result = verify(arguments.identifier)
    print(json.dumps(result, indent=2))
