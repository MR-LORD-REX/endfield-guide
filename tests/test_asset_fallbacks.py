from __future__ import annotations

import asyncio
import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PIL import Image, ImageColor

from endfield_guide.client import EF_Guide, _enka_index, _image_urls
from endfield_guide.data import AssetStore, ReferenceData, character_profile
from endfield_guide.surface import RARITY_COLORS, Surface

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def future_character():
    character = SimpleNamespace(
        identifier="future-operator",
        name="Future Operator",
        assets=SimpleNamespace(
            icon=SimpleNamespace(url="https://cdn.prydwen.gg/future_icon.webp"),
            portrait=SimpleNamespace(url="https://cdn.prydwen.gg/future_full.webp"),
            card=SimpleNamespace(url="https://cdn.prydwen.gg/future_card.webp"),
        ),
    )
    tables = {
        "locs": {"en": {"future_name": character.name}},
        "avatars": {
            "101": {
                "StrId": "chr_0101_future",
                "NameHash": "future_name",
                "MainAttrId": 41,
                "SubAttrId": 39,
                "BaseAttributes": {
                    "39": {"BaseValue": 17, "AddValue": 1.12},
                    "40": {"BaseValue": 10, "AddValue": 1.01},
                    "41": {"BaseValue": 24, "AddValue": 1.74},
                    "42": {"BaseValue": 10, "AddValue": 1.01},
                },
                "SkillInfoMap": {
                    "chr_0101_future_NormalAttack": {"Icon": "skillicon/future_attack.png"}
                },
            }
        },
    }
    snapshot = SimpleNamespace(revision="future_revision", table=tables.__getitem__)
    return character, _enka_index(snapshot)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_white_glyphs_keep_dark_backgrounds_in_both_themes(theme):
    canvas = Surface(ROOT, width=100, height=100, theme=theme)
    glyph = Image.new("RGBA", (12, 12), "white")
    canvas.icon_tile(glyph, (10, 10, 70, 70))

    background = canvas.image.getpixel((12, 40))
    assert max(background[:3]) < 110
    assert canvas.image.getpixel((40, 40))[:3] == (255, 255, 255)


def test_character_and_nested_team_assets_are_included_for_future_operators(future_character):
    character, enka = future_character
    avatar = enka["characters"]["chr_0101_future"]
    assert avatar["skills"]["Basic Attack"].endswith("skillicon/future_attack.png")
    references = {
        "teams": [{"members": [{"name": character.name, "identifier": character.identifier, "assets": {}}]}]
    }
    assert set(avatar["images"].values()) <= _image_urls(references, enka)


@pytest.mark.parametrize("level", [1, 50, 90])
def test_unavailable_kit_attributes_use_enka_growth_at_the_requested_level(future_character, level):
    _, enka = future_character
    avatar = enka["characters"]["chr_0101_future"]
    profile = character_profile({"level": level, "attributes": []}, avatar)

    assert [attribute["label"] for attribute in profile["attributes"]] == ["Strength", "Agility", "Intellect", "Will"]
    assert profile["attributes"][0]["value"] == str(int(17 + 1.12 * (level - 1)))
    assert profile["attributes"][0]["secondary"]
    assert profile["attributes"][2]["value"] == str(int(24 + 1.74 * (level - 1)))
    assert profile["attributes"][2]["primary"]


def test_published_kit_attributes_are_preserved_when_missing_fields_use_enka(future_character):
    _, enka = future_character
    published = {"label": "Intellect", "value": "200", "primary": True, "secondary": False}
    original = {"level": 90, "attributes": [published]}
    profile = character_profile(original, enka["characters"]["chr_0101_future"])

    assert len(profile["attributes"]) == 4
    assert profile["attributes"][2] == published
    assert original["attributes"] == [published]


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("rarity", [3, 4, 5, 6])
@pytest.mark.parametrize("portrait", [True, False])
def test_character_and_weapon_tiles_show_the_reference_rarity_colors(theme, rarity, portrait):
    canvas = Surface(ROOT, width=100, height=100, theme=theme)
    source = Image.new("RGBA", (24, 24), "white")
    canvas.item(source, (10, 10, 70, 70), rarity=rarity, portrait=portrait)

    assert canvas.image.getpixel((40, 68))[:3] == ImageColor.getrgb(RARITY_COLORS[rarity])
    assert canvas.image.getpixel((40, 40))[:3] == (255, 255, 255)


@pytest.mark.parametrize("kind", ["icon", "portrait"])
@pytest.mark.parametrize("primary_state", ["missing", "corrupt"])
def test_unavailable_prydwen_art_uses_cached_enka_art(
    tmp_path, future_character, kind, primary_state
):
    character, enka = future_character
    fallback_url = enka["characters"]["chr_0101_future"]["images"][kind]
    Image.new("RGBA", (24, 24), "green").save(tmp_path / "fallback.png")
    manifest = {fallback_url: "fallback.png"}
    if primary_state == "corrupt":
        (tmp_path / "corrupt.webp").write_bytes(b"incomplete image")
        manifest[str(getattr(character.assets, kind).url)] = "corrupt.webp"
    assets = AssetStore(tmp_path, manifest, enka=enka)

    image = assets.entity(character, kind)

    assert image is not None
    assert image.getpixel((12, 12)) == (0, 128, 0, 255)
    assert not assets.placeholders
    assert assets.fallbacks == [{"character": character.name, "kind": kind, "url": fallback_url}]


def test_published_prydwen_card_is_preferred_before_enka_splash(tmp_path, future_character):
    character, enka = future_character
    Image.new("RGBA", (24, 24), "blue").save(tmp_path / "card.png")
    assets = AssetStore(tmp_path, {str(character.assets.card.url): "card.png"}, enka=enka)

    image = assets.entity(character, "portrait", "card")

    assert image.getpixel((12, 12)) == (0, 0, 255, 255)
    assert not assets.fallbacks
    assert not assets.placeholders


def test_missing_art_from_both_sources_uses_a_placeholder(tmp_path, future_character):
    character, enka = future_character
    assets = AssetStore(tmp_path, {}, enka=enka)

    assert assets.entity(character) is None
    assert assets.placeholders == {"Future Operator:icon"}


class FragmentedContent:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    async def iter_chunked(self, chunk_size: int):
        for offset in range(0, len(self.payload), 11):
            yield self.payload[offset:offset + 11]


@pytest.mark.parametrize("valid_image", [True, False])
def test_asset_cache_reads_entire_stream_and_rejects_invalid_images(tmp_path, valid_image):
    buffer = BytesIO()
    Image.new("RGB", (24, 24), "green").save(buffer, format="PNG")
    payload = buffer.getvalue() if valid_image else b"truncated image"
    url = "https://enka.network/ui/ef/test_stream.png"
    character = SimpleNamespace(name="Future Operator", identifier="future-operator")
    build = SimpleNamespace(
        character=character,
        model_dump=lambda **kwargs: {"url": url, "alt": "streamed asset"},
    )
    response = MagicMock()
    response.headers = {"Content-Type": "image/png"}
    response.content = FragmentedContent(payload)
    session = MagicMock()
    session.get.return_value.__aenter__.return_value = response
    guide = EF_Guide(tmp_path)
    guide.output.mkdir(parents=True)
    (guide.output / "broken.png").write_bytes(b"bad cached image")
    (guide.output / ".assets.json").write_text(
        json.dumps({url: "outputs/builds/broken.png"}), encoding="utf-8"
    )

    manifest = asyncio.run(guide._cache_build_assets(session, [build], {"characters": {}}))

    if valid_image:
        assert (tmp_path / manifest[url]).read_bytes() == payload
        with Image.open(tmp_path / manifest[url]) as image:
            image.load()
            assert image.size == (24, 24)
    else:
        assert url not in manifest
        assert not list(guide.asset_cache.iterdir())


def test_metadata_cleanup_keeps_card_audits_and_removes_only_unpublished_cards(tmp_path):
    guide = EF_Guide(tmp_path)
    build = ReferenceData(ROOT).build("si")
    directory = guide.output / "si"
    directory.mkdir(parents=True)
    card = directory / "si_light.png"
    audit = card.with_suffix(".audit.json")
    card.write_bytes(b"published card")
    audit.write_text("{}", encoding="utf-8")
    removed = guide.output / "unpublished"
    removed.mkdir()
    (removed / "unpublished_light.png").write_bytes(b"stale card")
    (removed / "unpublished_light.audit.json").write_text("{}", encoding="utf-8")

    guide._publish_metadata([(build, "light", card)], {"si"})

    assert card.is_file()
    assert audit.is_file()
    assert not removed.exists()
