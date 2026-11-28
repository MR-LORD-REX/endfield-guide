from __future__ import annotations

import json
import re
from collections import OrderedDict
from pathlib import Path
from typing import Any

from PIL import Image
from prydwen.games.endfield.models.builds import CharacterBuild


def enka_character(character: Any, enka: dict[str, Any]) -> dict[str, Any]:
    """Match source character references to canonical names without a fixed roster."""
    if isinstance(character, dict):
        name, identifier = character.get("name", ""), character.get("identifier", "")
    else:
        name, identifier = getattr(character, "name", ""), getattr(character, "identifier", "")
    characters = enka.get("characters", {})
    if identifier in characters:
        return characters[identifier]
    names = {re.sub(r"[\W_]+", "", value.casefold()) for value in (name, identifier) if value}
    return next(
        (
            avatar
            for avatar in characters.values()
            if re.sub(r"[\W_]+", "", avatar.get("name", "").casefold()) in names
        ),
        {},
    )


def restore_snapshot(value: Any) -> Any:
    if isinstance(value, list):
        return [restore_snapshot(item) for item in value]
    if not isinstance(value, dict):
        return value
    computed = set()
    if {"unit", "raw_value", "value"} <= value.keys():
        computed.add("display")
    if "contributions" in value:
        computed.add("total_percent")
    if {"start_seconds", "duration_seconds"} <= value.keys():
        computed.add("end_seconds")
    return {key: restore_snapshot(item) for key, item in value.items() if key not in computed}


def character_profile(profile: dict[str, Any], avatar: dict[str, Any]) -> dict[str, Any]:
    """Fill unavailable kit attributes from canonical base growth at the same level."""
    profile = dict(profile)
    level = profile.get("level", 90)
    labels = {39: "Strength", 40: "Agility", 41: "Intellect", 42: "Will"}
    attributes = {attribute["label"]: attribute for attribute in profile.get("attributes", [])}
    for identifier, label in labels.items():
        growth = avatar.get("base_attributes", {}).get(str(identifier))
        if label in attributes or growth is None:
            continue
        value = float(growth["BaseValue"]) + float(growth.get("AddValue", 0)) * (level - 1)
        attributes[label] = {
            "label": label,
            "value": str(int(value)),
            "primary": avatar.get("main_attribute") == identifier,
            "secondary": avatar.get("sub_attribute") == identifier,
        }
    profile["attributes"] = [attributes[label] for label in labels.values() if label in attributes]
    return profile


class ReferenceData:
    """Load saved Prydwen guides and the Enka artwork index for offline rendering."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.payload = json.loads((root / "data" / "builds.json").read_text(encoding="utf-8"))
        self.enka = json.loads((root / "data" / "enka.json").read_text(encoding="utf-8"))
        self.assets = AssetStore(root, self.payload["assets"], enka=self.enka)

    def build(self, identifier: str) -> CharacterBuild:
        """Restore every structured field, including the deferred rotation data."""
        return CharacterBuild.model_validate(restore_snapshot(self.payload["builds"][identifier]["full"]))

    def profile(self, identifier: str) -> dict[str, Any]:
        """Return the published level attributes and skill names captured from the kit tab."""
        return self.payload["builds"][identifier]["profile"]


class AssetStore:
    def __init__(self, root: Path, manifest: dict[str, str], *, enka: dict[str, Any] | None = None) -> None:
        self.root = root
        self.manifest = manifest
        self.enka = enka or {}
        self.missing: set[str] = set()
        self.placeholders: set[str] = set()
        self.fallbacks: list[dict[str, str]] = []
        self._images: OrderedDict[str, Image.Image] = OrderedDict()

    def image(self, asset: str | Path | None, *, required: bool = True) -> Image.Image | None:
        if asset is None:
            return None
        key = str(asset)
        if key in self._images:
            self._images.move_to_end(key)
            return self._images[key]
        relative = self.manifest.get(key, key)
        path = self.root / relative
        if not path.is_file():
            self.missing.add(key)
            if required:
                self.placeholders.add(key)
            return None
        try:
            with Image.open(path) as image:
                decoded = image.convert("RGBA")
        except (OSError, ValueError):
            self.missing.add(key)
            if required:
                self.placeholders.add(key)
            return None
        self._images[key] = decoded
        while len(self._images) > 192:
            self._images.popitem(last=False)
        return decoded

    def entity(self, entity: Any, kind: str = "icon", *alternatives: str) -> Image.Image | None:
        """Prefer Prydwen artwork, then cached Enka art for any matching character."""
        for source_kind in (kind, *alternatives):
            asset = getattr(entity.assets, source_kind, None)
            image = self.image(str(asset.url), required=False) if asset else None
            if image is not None:
                return image
        avatar = enka_character(entity, self.enka)
        images = avatar.get("images", {})
        for fallback_kind in dict.fromkeys((kind, *alternatives, "portrait", "icon")):
            url = images.get(fallback_kind)
            image = self.image(url, required=False)
            if image is not None:
                self.fallbacks.append({"character": entity.name, "kind": kind, "url": url})
                return image
        self.placeholders.add(f"{entity.name}:{kind}")
        return None

    def icon(self, category: str, name: str) -> Image.Image | None:
        return self.image(Path("assets") / "icons" / category / f"{name}.png")
