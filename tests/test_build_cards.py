from __future__ import annotations

from pathlib import Path

import pytest

from endfield_guide.data import ReferenceData
from endfield_guide.model import BuildCardImage, BuildCharacter, BuildMetadata, BuildTeamCard
from endfield_guide.render import BuildCardRenderer, PieceOption, piece_options
from endfield_guide.surface import Surface
from tools.verify_build_cards import verify_audit

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def saved_si():
    references = ReferenceData(ROOT)
    return references, references.build("si"), references.profile("si")


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_saved_si_card_has_complete_layout_and_in_bounds_assets(saved_si, theme):
    references, build, profile = saved_si
    renderer = BuildCardRenderer(references.assets, references.enka)
    image = renderer.render(build, profile=profile, theme=theme)

    assert image.size == (1920, 1440)
    assert renderer.audit["expected_counts"] == renderer.audit["drawn_counts"]
    verify_audit("si", theme, renderer.audit)


def test_sparse_sections_keep_their_base_icon_and_type_scale(saved_si):
    references, build, profile = saved_si
    audit_by_count = {}
    for count in (3, 4, 6):
        expanded = build.model_copy(update={"weapons": (build.weapons * 2)[:count]})
        renderer = BuildCardRenderer(references.assets, references.enka)
        renderer.render(expanded, profile=profile)
        audit_by_count[count] = renderer.audit
        verify_audit("si", "light", renderer.audit)

    def icon_edge(audit):
        placement = next(item for item in audit["images"] if item["section"] == "weapons")
        return placement["box"][2] - placement["box"][0]

    def weapon_font(audit):
        return next(
            item["size"]
            for item in audit["text"]
            if item["section"] == "weapons" and item["value"] == build.weapons[0].weapon.name
        )

    assert icon_edge(audit_by_count[3]) == icon_edge(audit_by_count[4])
    assert next(item["box"] for item in audit_by_count[3]["images"] if item["section"] == "weapons") == next(
        item["box"] for item in audit_by_count[4]["images"] if item["section"] == "weapons"
    )
    assert weapon_font(audit_by_count[3]) == weapon_font(audit_by_count[4])
    assert icon_edge(audit_by_count[6]) < icon_edge(audit_by_count[4])
    assert weapon_font(audit_by_count[6]) < weapon_font(audit_by_count[4])


def test_fewer_potentials_keep_the_existing_scale(saved_si):
    references, build, profile = saved_si
    audits = {}
    for count in (3, 5, 6):
        reduced = build.model_copy(update={"potentials": (build.potentials * 2)[:count]})
        renderer = BuildCardRenderer(references.assets, references.enka)
        renderer.render(reduced, profile=profile)
        audits[count] = renderer.audit
        verify_audit("si", "light", renderer.audit)

    def icon_edge(audit):
        placement = next(item for item in audit["images"] if item["section"] == "potentials")
        return placement["box"][2] - placement["box"][0]

    assert icon_edge(audits[3]) == icon_edge(audits[5])
    assert next(item["box"] for item in audits[3]["images"] if item["section"] == "potentials") == next(
        item["box"] for item in audits[5]["images"] if item["section"] == "potentials"
    )
    assert icon_edge(audits[6]) < icon_edge(audits[5])


def test_sparse_teams_keep_default_positions_until_the_rows_overflow(saved_si):
    references, build, profile = saved_si
    placements = {}
    for count in (1, 2, 4, 6):
        modified = build.model_copy(update={"teams": (build.teams * 2)[:count]})
        renderer = BuildCardRenderer(references.assets, references.enka)
        renderer.render(modified, profile=profile)
        verify_audit("si", "light", renderer.audit)
        placements[count] = [item["box"] for item in renderer.audit["images"] if item["section"] == "teams"]

    assert placements[1] == placements[2][:4] == placements[4][:4]
    assert placements[2][4:] == placements[4][4:8]
    assert placements[6][0][2] - placements[6][0][0] < placements[4][0][2] - placements[4][0][0]


def test_sparse_gear_columns_start_at_the_same_top_and_compress_only_on_overflow(saved_si):
    references, build, _ = saved_si
    source = next(entry.piece for entry in piece_options(build) if entry.piece.slot == "Armor")
    placements = {}
    for count in (1, 3, 5, 8):
        options = [
            PieceOption(source.model_copy(update={"name": "Test Armor"}), ["S1"])
            for _ in range(count)
        ]
        options.append(PieceOption(source.model_copy(update={"name": "Test Gloves", "slot": "Gloves"}), ["S1"]))
        canvas = Surface(ROOT)
        BuildCardRenderer(references.assets, references.enka).pieces(canvas, options, (848, 592, 1892, 1116))
        placements[count] = [item["box"] for item in canvas.image_records]
        assert placements[count][0][1] <= 760
    assert placements[1][0] == placements[3][0] == placements[5][0]
    assert placements[1][0][1] == placements[1][1][1]
    assert placements[3][:3] == placements[5][:3]
    assert placements[8][0][2] - placements[8][0][0] < placements[5][0][2] - placements[5][0][0]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_single_loadout_spans_both_columns_without_enlarging_icons_or_type(saved_si, theme):
    references, build, profile = saved_si
    audits = {}
    for count in (1, 2):
        renderer = BuildCardRenderer(references.assets, references.enka)
        renderer.render(build.model_copy(update={"gear_sets": build.gear_sets[:count]}), profile=profile, theme=theme)
        verify_audit("si", theme, renderer.audit)
        audits[count] = renderer.audit
        alternatives = [
            item for item in renderer.audit["text"]
            if item["section"] == "gear_sets" and "\u00b7" in item["value"]
        ]
        assert all(item["size"] == 22 for item in alternatives)
    single_images = [item["box"] for item in audits[1]["images"] if item["section"] == "gear_sets"]
    double_images = [item["box"] for item in audits[2]["images"] if item["section"] == "gear_sets"]
    assert single_images[0] == double_images[0]
    assert single_images[-1][0] > double_images[len(single_images) - 1][2]
    for single_box, double_box in zip(single_images, double_images[:len(single_images)], strict=True):
        assert single_box[2] - single_box[0] == double_box[2] - double_box[0]
        assert single_box[3] - single_box[1] == double_box[3] - double_box[1]
    titles = [
        next(item for item in audits[count]["text"] if item["value"] == build.gear_sets[0].name)
        for count in (1, 2)
    ]
    assert titles[0]["box"][2] > titles[1]["box"][2]
    assert titles[0]["size"] == titles[1]["size"]
    slot_sizes = [
        [
            item["size"] for item in audits[count]["text"]
            if item["section"] == "gear_sets" and item["value"] in {"ARMOR", "GLOVES", "KIT 1", "KIT 2"}
        ]
        for count in (1, 2)
    ]
    assert slot_sizes[0] == slot_sizes[1][:len(slot_sizes[0])]


def test_gear_alternatives_compress_only_when_their_text_would_overflow(saved_si):
    references, build, profile = saved_si
    first_loadout = build.gear_sets[0]
    sizes = {}
    for count in (1, 3, 8):
        modified = first_loadout.model_copy(update={"alternatives": (first_loadout.alternatives * 3)[:count]})
        renderer = BuildCardRenderer(references.assets, references.enka)
        renderer.render(build.model_copy(update={"gear_sets": [modified]}), profile=profile)
        verify_audit("si", "light", renderer.audit)
        sizes[count] = next(
            item["size"] for item in renderer.audit["text"]
            if item["section"] == "gear_sets" and "\u00b7" in item["value"]
        )
    assert sizes[1] == sizes[3] == 22
    assert sizes[8] < 22


def test_sparse_skill_rows_keep_four_default_column_positions(saved_si):
    references, build, profile = saved_si
    placements = {}
    priority = build.skill_priority[0]
    for count in (2, 4):
        modified = priority.model_copy(update={"skills": priority.skills[:count], "operators": priority.operators[:count - 1]})
        renderer = BuildCardRenderer(references.assets, references.enka)
        renderer.render(build.model_copy(update={"skill_priority": [modified]}), profile=profile)
        verify_audit("si", "light", renderer.audit)
        placements[count] = [item["box"] for item in renderer.audit["images"] if item["section"] == "priority"]
    assert placements[2] == placements[4][:2]


def test_identity_displays_stars_without_the_redundant_operator_description(saved_si):
    references, build, profile = saved_si
    renderer = BuildCardRenderer(references.assets, references.enka)
    renderer.render(build, profile=profile)
    assert all("STAR OPERATOR" not in item["value"] for item in renderer.audit["text"])


def test_metadata_models_support_character_and_future_team_cards():
    image = BuildCardImage(path="outputs/builds/si/si_light.png", raw_git_url="raw", blob_url="blob")
    character = BuildCharacter(identifier="si", name="Si", slug="si", images={"light": image})
    character.teams.append(BuildTeamCard(number=1, images={"light": image}))
    metadata = BuildMetadata(model_version="1.0.0", updated_at="2026-11-28T00:00:00Z", characters=[character])

    restored = BuildMetadata.model_validate_json(metadata.model_dump_json())
    assert restored.characters[0].images["light"].raw_git_url == "raw"
    assert restored.characters[0].teams[0].number == 1
