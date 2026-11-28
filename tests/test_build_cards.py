from __future__ import annotations

from pathlib import Path

import pytest

from endfield_guide.data import ReferenceData
from endfield_guide.model import BuildCardImage, BuildCharacter, BuildMetadata, BuildTeamCard
from endfield_guide.render import BuildCardRenderer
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
    assert icon_edge(audits[6]) < icon_edge(audits[5])


def test_metadata_models_support_character_and_future_team_cards():
    image = BuildCardImage(path="outputs/builds/si/si_light.png", raw_git_url="raw", blob_url="blob")
    character = BuildCharacter(identifier="si", name="Si", slug="si", images={"light": image})
    character.teams.append(BuildTeamCard(number=1, images={"light": image}))
    metadata = BuildMetadata(model_version="1.0.0", updated_at="2026-11-28T00:00:00Z", characters=[character])

    restored = BuildMetadata.model_validate_json(metadata.model_dump_json())
    assert restored.characters[0].images["light"].raw_git_url == "raw"
    assert restored.characters[0].teams[0].number == 1
