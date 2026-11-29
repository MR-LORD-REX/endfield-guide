"""Publish the build metadata index alongside the static Pages gallery."""

from __future__ import annotations

from pathlib import Path

from endfield_guide.model import BuildMetadata, TeamTierListMetadata, TierListMetadata

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    metadata_path = ROOT / "outputs" / "builds" / "metadata.json"
    metadata = BuildMetadata.model_validate_json(metadata_path.read_text(encoding="utf-8"))
    gallery_index = ROOT / "docs" / "builds.json"
    gallery_index.parent.mkdir(parents=True, exist_ok=True)
    gallery_index.write_text(metadata.model_dump_json(indent=2) + "\n", encoding="utf-8")
    print(f"Published {len(metadata.characters)} characters to {gallery_index.relative_to(ROOT)}")
    for kind, model in (("tierlist", TierListMetadata), ("team_tierlist", TeamTierListMetadata)):
        source = ROOT / "outputs" / kind / "metadata.json"
        tier_metadata = model.model_validate_json(source.read_text(encoding="utf-8"))
        target = ROOT / "docs" / f"{kind}.json"
        target.write_text(tier_metadata.model_dump_json(indent=2) + "\n", encoding="utf-8")
        print(f"Published {kind} to {target.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
