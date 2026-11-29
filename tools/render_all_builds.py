"""Refresh builds and both tier-list types, then render both available themes."""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import UTC, datetime

from endfield_guide import BuildRenderError, EF_Guide


async def render(refresh: bool) -> list[tuple[str, str]]:
    """Run both theme passes and report every card-specific failure together."""
    guide = EF_Guide()
    errors: list[tuple[str, str]] = []
    for theme in ("light", "dark"):
        try:
            paths = await guide.render_all_builds(theme, refresh=refresh)
            print(f"Rendered {len(paths)} {theme} cards")
        except BuildRenderError as exc:
            errors.extend((f"{name} ({theme})", message) for name, message in exc.errors)
        except Exception as exc:
            errors.append((f"Character builds ({theme})", f"{type(exc).__name__}: {exc}"))
        for name, method in (("Tier list", guide.tierlist), ("Team tier list", guide.team_tierlist)):
            try:
                path = await method(theme, refresh=refresh)
                print(f"Rendered {name.lower()} ({theme}): {path.relative_to(guide.root)}")
            except Exception as exc:
                errors.append((f"{name} ({theme})", f"{type(exc).__name__}: {exc}"))
    error_path = guide.output / "render-errors.json"
    if errors:
        error_path.parent.mkdir(parents=True, exist_ok=True)
        error_path.write_text(
            json.dumps(
                {
                    "updated_at": datetime.now(UTC).isoformat(),
                    "errors": [{"character": name, "error": message} for name, message in errors],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    elif error_path.exists():
        error_path.unlink()
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-refresh", action="store_true", help="Use cached Prydwen and Enka data")
    parser.add_argument(
        "--allow-errors", action="store_true", help="Keep successful cards and report failed characters"
    )
    arguments = parser.parse_args()
    errors = asyncio.run(render(refresh=not arguments.no_refresh))
    if errors:
        failure = BuildRenderError(errors)
        if arguments.allow_errors:
            print(failure)
        else:
            raise failure


if __name__ == "__main__":
    main()
