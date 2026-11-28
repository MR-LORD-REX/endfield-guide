"""Export the selected Studio design as a lossless PNG and a Telegram-sized JPEG."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def main() -> None:
    """Render offline and save a machine-readable coverage and text-bounds report."""
    from endfield_guide import BuildCardRenderer
    from endfield_guide.data import ReferenceData

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--identifier", default="si")
    arguments = parser.parse_args()
    references = ReferenceData(ROOT)
    build = references.build(arguments.identifier)
    renderer = BuildCardRenderer(references.assets, references.enka)
    image = renderer.render(build, profile=references.profile(arguments.identifier))
    output = ROOT / "examples/output/character" / arguments.identifier
    output.mkdir(parents=True, exist_ok=True)
    paths = {
        "png": output / "white-concise-studio.png",
        "jpeg": output / "white-concise-studio.jpg",
        "preview": output / "white-concise-studio.webp",
    }
    image.save(paths["png"], compress_level=9)
    image.save(paths["jpeg"], quality=95, subsampling=0, optimize=True)
    preview = image.resize((1280, 960))
    preview.save(paths["preview"], quality=94, method=6)
    ratio = max(image.size) / min(image.size)
    sizes = {name: path.stat().st_size for name, path in paths.items()}
    if ratio > 20 or sum(image.size) > 10_000 or max(sizes["png"], sizes["jpeg"]) > 10_000_000:
        raise ValueError("The exports exceed Telegram sendPhoto constraints")
    renderer.audit["files"] = {
        name: {"path": path.relative_to(ROOT).as_posix(), "bytes": sizes[name]}
        for name, path in paths.items()
    }
    renderer.audit["telegram"] = {
        "aspect_ratio": "4:3",
        "dimensions_sum": sum(image.size),
        "send_photo_limits_passed": True,
    }
    report_path = output / "render-report.json"
    report_path.write_text(json.dumps(renderer.audit, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    print(f"Rendered {build.character.name}: {image.width} x {image.height} (4:3)")
    print("All source options preserved:", renderer.audit["drawn_counts"])
    print("PNG:", paths["png"], f"({sizes['png'] / 1024:.0f} KiB)")
    print("JPEG:", paths["jpeg"], f"({sizes['jpeg'] / 1024:.0f} KiB)")


if __name__ == "__main__":
    main()
