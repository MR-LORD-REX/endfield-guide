from __future__ import annotations

import asyncio
import shutil
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from PIL import Image, ImageColor
from prydwen.core.models import SourceInfo
from prydwen.games.endfield.models.common import CharacterRef
from prydwen.games.endfield.models.teams import TeamComposition, TeamSlot, TeamTier, TeamTierList
from prydwen.games.endfield.models.tiers import CharacterTier, TierList, TierPlacement, TierRole

from endfield_guide import BuildRenderError, EF_Guide, TeamTierListMetadata, TierListMetadata
from endfield_guide.data import AssetStore
from endfield_guide.render import TierListCardRenderer
from tools import render_all_builds
from tools.verify_build_cards import verify_audit

ROOT = Path(__file__).resolve().parents[1]
RENDERED_AT = datetime(2026, 11, 29, 8, 30, tzinfo=UTC)


@pytest.fixture(scope="module")
def tier_data():
    source = SourceInfo(
        url="https://www.prydwen.gg/arknights-endfield/tier-list",
        fetched_at=RENDERED_AT, updated_on=date(2026, 11, 25), content_sha256="a" * 64,
    )
    arcane = CharacterRef(identifier="arcane", name="Arcane", rarity=6, page_url="https://www.prydwen.gg/arknights-endfield/characters/arcane")
    placement = TierPlacement(character=arcane, tags=["INT Form", "Expert"], form="INT Form", is_new=True, movement="down", watchlist=True)
    return TierList(
        source=source, context="Endgame editorial assumptions from the source.",
        tiers=[
            CharacterTier(tier="T0", raw_tier="T0", roles=[
                TierRole(role="Damage", placements=[placement]),
                TierRole(role="Enabler", placements=[placement.model_copy(update={"form": "WILL Form", "tags": ["WILL Form"]})]),
                TierRole(role="Buffer", placements=[]),
            ]),
            CharacterTier(tier="T3", raw_tier="T3", roles=[TierRole(role=role, placements=[]) for role in ("Damage", "Enabler", "Buffer")]),
        ],
    )


@pytest.fixture(scope="module")
def team_data(tier_data):
    arcane = tier_data.tiers[0].roles[0].placements[0].character
    alternatives = [arcane.model_copy(update={"identifier": f"operator-{index}", "name": f"Operator {index}"}) for index in range(5)]
    composition = TeamComposition(
        identifier="arcane-hyper", name="Arcane Hyper", archetype="nature", background=None,
        core=[arcane], slots=[
            TeamSlot(position=1, candidates=alternatives[:1]),
            TeamSlot(position=2, candidates=[]),
            TeamSlot(position=3, candidates=alternatives),
        ],
    )
    return TeamTierList(source=tier_data.source, context=tier_data.context, tiers=[TeamTier(tier="T0", raw_tier="T 0", teams=[composition])])


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("dataset", ["tier_data", "team_data"])
def test_tier_cards_preserve_every_source_entry_and_show_render_and_source_dates(request, dataset, theme):
    data = request.getfixturevalue(dataset)
    renderer = TierListCardRenderer(AssetStore(ROOT, {}), {"revision": "unavailable", "characters": {}})
    image = renderer.render(data, theme=theme, rendered_at=RENDERED_AT)
    kind = "tierlist" if dataset == "tier_data" else "team_tierlist"
    verify_audit(kind, theme, renderer.audit, card_size=image.size)
    text = " ".join(record["value"] for record in renderer.audit["text"])
    assert "RENDERED " + RENDERED_AT.astimezone().strftime("%Y-%m-%d") in text
    assert "PRYDWEN UPDATED 2026-11-25" in text
    assert "@perlicaXbot" in text
    assert renderer.audit["placeholder_assets"]
    if dataset == "tier_data":
        assert len(renderer.audit["records"]["placements"]) == 2
        assert all(value in text for value in ("INT Form", "WILL Form", "Expert", "T3"))
        assert not any(value in text for value in ("WATCHLIST", "NEW", "DOWN"))
        badges = renderer.audit["records"]["status_badges"]
        assert [badge["kind"] for badge in badges] == ["new", "watchlist", "down"] * 2
        for badge in badges:
            crop = image.crop(badge["box"])
            colors = crop.getdata()
            assert any(min(color) > 235 for color in colors)
            background = "#3B82F6" if badge["kind"] == "watchlist" else "#E64B51"
            assert ImageColor.getrgb(background) in colors
    else:
        assert renderer.audit["drawn_counts"] == {"teams": 1, "slots": 3, "members": 7}
        assert len(renderer.audit["records"]["slots"][-1]["candidates"]) == 5
        dividers = renderer.audit["records"]["slot_dividers"]
        assert [divider["after"] for divider in dividers] == ["core", 1, 2, 3]
        color = ImageColor.getrgb("#60726C" if theme == "light" else "#9BAEA6")
        for divider in dividers:
            left, top, _, bottom = divider["box"]
            assert image.getpixel((left, (top + bottom) // 2)) == color


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_watchlist_direction_tags_use_eye_and_arrow_badges(tier_data, theme):
    source = tier_data.tiers[0].roles[0].placements[0]
    placement = source.model_copy(update={"tags": ["Watchlist DOWN"], "form": None, "is_new": False, "movement": None})
    role = tier_data.tiers[0].roles[0].model_copy(update={"placements": [placement]})
    tier = tier_data.tiers[0].model_copy(update={"roles": [role]})
    renderer = TierListCardRenderer(AssetStore(ROOT, {}), {})
    image = renderer.render(tier_data.model_copy(update={"tiers": [tier]}), theme=theme, rendered_at=RENDERED_AT)
    verify_audit("tierlist", theme, renderer.audit, card_size=image.size)
    assert [badge["kind"] for badge in renderer.audit["records"]["status_badges"]] == ["watchlist", "down"]
    assert all("Watchlist DOWN" not in item["value"] for item in renderer.audit["text"])


def test_additional_tier_placements_add_rows_without_enlarging_existing_portraits(tier_data):
    placements = tier_data.tiers[0].roles[0].placements
    audits = []
    for count in (1, 17):
        role = tier_data.tiers[0].roles[0].model_copy(update={"placements": placements * count})
        tier = tier_data.tiers[0].model_copy(update={"roles": [role]})
        renderer = TierListCardRenderer(AssetStore(ROOT, {}), {})
        image = renderer.render(tier_data.model_copy(update={"tiers": [tier]}), theme="light", rendered_at=RENDERED_AT)
        verify_audit("tierlist", "light", renderer.audit, card_size=image.size)
        audits.append(renderer.audit)
    assert audits[1]["height"] > audits[0]["height"]
    assert audits[1]["images"][0]["box"] == audits[0]["images"][0]["box"]
    assert audits[1]["drawn_counts"]["placements"] == 17


@pytest.mark.parametrize("kind,dataset,method_name", [
    ("tierlist", "tier_data", "tier_list"),
    ("team_tierlist", "team_data", "team_tier_list"),
])
def test_public_tier_methods_request_fresh_data_and_reuse_asset_cache(monkeypatch, tmp_path, request, kind, dataset, method_name):
    data = request.getfixturevalue(dataset)
    source = MagicMock()
    method = AsyncMock(return_value=data)
    setattr(source, method_name, method)
    factory = MagicMock()
    factory.return_value.__aenter__.return_value = source
    monkeypatch.setattr("endfield_guide.client.Prydwen.Endfield", factory)
    guide = EF_Guide(tmp_path)
    guide._fetch_enka = AsyncMock(return_value={"characters": {}})
    guide._cache_build_assets = AsyncMock(return_value={})
    guide._render_tier_image = MagicMock(return_value=tmp_path / "card.png")
    assert asyncio.run(getattr(guide, kind)("dark")) == tmp_path / "card.png"
    method.assert_awaited_once_with(force_new=True)
    guide._fetch_enka.assert_awaited_once_with(refresh=True)
    assert guide._cache_build_assets.await_args.args[1] == [data]
    assert guide._render_tier_image.call_args.args[0] == kind
    assert guide._render_tier_image.call_args.args[-1] == "dark"


def test_publishing_tier_metadata_retains_both_themes_and_raw_and_blob_links(tmp_path, tier_data, team_data, monkeypatch):
    shutil.copytree(ROOT / "assets/fonts", tmp_path / "assets/fonts")
    monkeypatch.setenv("GITHUB_REF_NAME", "main")
    guide = EF_Guide(tmp_path, repository="owner/repository")
    for kind, data, model in (("tierlist", tier_data, TierListMetadata), ("team_tierlist", team_data, TeamTierListMetadata)):
        for theme in ("light", "dark"):
            path = guide._render_tier_image(kind, data, {}, {}, theme)
            assert path.with_suffix(".audit.json").is_file()
        metadata = model.model_validate_json((path.parent / "metadata.json").read_text(encoding="utf-8"))
        assert metadata.source_updated_on == date(2026, 11, 25)
        assert metadata.model_version == "1.0.0"
        assert set(metadata.images) == {"light", "dark"}
        for image in metadata.images.values():
            assert image.raw_git_url == f"https://raw.githubusercontent.com/owner/repository/main/{image.path}"
            assert image.blob_url == f"https://github.com/owner/repository/blob/main/{image.path}"
            with Image.open(tmp_path / image.path) as card:
                assert card.size == (image.width, image.height)
        if kind == "tierlist":
            assert [entry.form for entry in metadata.placements] == ["INT Form", "WILL Form"]
        else:
            assert len(metadata.teams[0].slots[-1].candidates) == 5


@pytest.mark.parametrize("kind", ["tierlist", "team_tierlist"])
def test_invalid_tier_theme_fails_before_network_requests(tmp_path, kind, monkeypatch):
    factory = MagicMock()
    monkeypatch.setattr("endfield_guide.client.Prydwen.Endfield", factory)
    with pytest.raises(ValueError, match="theme"):
        asyncio.run(getattr(EF_Guide(tmp_path), kind)("invalid"))
    factory.assert_not_called()


def test_empty_source_data_does_not_replace_existing_cards(tmp_path, tier_data):
    guide = EF_Guide(tmp_path)
    directory = tmp_path / "outputs/tierlist"
    directory.mkdir(parents=True)
    existing = directory / "tierlist_light.png"
    existing.write_bytes(b"previous successful card")
    with pytest.raises(ValueError, match="empty tier list"):
        guide._render_tier_image("tierlist", tier_data.model_copy(update={"tiers": []}), {}, {}, "light")
    assert existing.read_bytes() == b"previous successful card"


def test_scheduled_render_attempts_both_tierlists_after_a_build_failure(tmp_path, monkeypatch):
    guide = MagicMock(root=tmp_path, output=tmp_path / "outputs/builds")
    guide.render_all_builds = AsyncMock(side_effect=BuildRenderError([("Mimino", "Guide pending")]))
    guide.tierlist = AsyncMock(return_value=tmp_path / "outputs/tierlist/card.png")
    guide.team_tierlist = AsyncMock(side_effect=RuntimeError("Source unavailable"))
    monkeypatch.setattr(render_all_builds, "EF_Guide", lambda: guide)
    errors = asyncio.run(render_all_builds.render(refresh=True))
    assert guide.tierlist.await_count == guide.team_tierlist.await_count == 2
    assert all(call.kwargs["refresh"] for call in guide.tierlist.await_args_list)
    assert len(errors) == 4
    assert (guide.output / "render-errors.json").is_file()
