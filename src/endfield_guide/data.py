from __future__ import annotations

import json
from collections import OrderedDict
from pathlib import Path
from typing import Any

from PIL import Image
from prydwen.games.endfield.models.builds import CharacterBuild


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


class ReferenceData:
    """Load saved Prydwen guides and the Enka artwork index for offline rendering."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.payload = json.loads((root / "data" / "builds.json").read_text(encoding="utf-8"))
        self.enka = json.loads((root / "data" / "enka.json").read_text(encoding="utf-8"))
        self.assets = AssetStore(root, self.payload["assets"])

    def build(self, identifier: str) -> CharacterBuild:
        """Restore every structured field, including the deferred rotation data."""
        return CharacterBuild.model_validate(restore_snapshot(self.payload["builds"][identifier]["full"]))

    def profile(self, identifier: str) -> dict[str, Any]:
        """Return the published level attributes and skill names captured from the kit tab."""
        return self.payload["builds"][identifier]["profile"]


class AssetStore:
    def __init__(self, root: Path, manifest: dict[str, str]) -> None:
        self.root = root
        self.manifest = manifest
        self.missing: set[str] = set()
        self._images: OrderedDict[str, Image.Image] = OrderedDict()

    def image(self, asset: str | Path | None) -> Image.Image | None:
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
            return None
        try:
            with Image.open(path) as image:
                decoded = image.convert("RGBA")
        except (OSError, ValueError):
            self.missing.add(key)
            return None
        self._images[key] = decoded
        while len(self._images) > 192:
            self._images.popitem(last=False)
        return decoded

    def entity(self, entity: Any, kind: str = "icon") -> Image.Image | None:
        asset = getattr(entity.assets, kind, None)
        return self.image(str(asset.url)) if asset else None

    def icon(self, category: str, name: str) -> Image.Image | None:
        return self.image(Path("assets") / "icons" / category / f"{name}.png")
