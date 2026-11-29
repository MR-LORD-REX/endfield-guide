"""Fetch Prydwen guides and Enka icons, render cards, and publish their metadata."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import subprocess
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import aiohttp
from bs4 import BeautifulSoup
from PIL import Image
from prydwen import Prydwen
from prydwen.games.endfield.models.builds import CharacterBuild
from prydwen.games.endfield.models.teams import TeamTierList
from prydwen.games.endfield.models.tiers import TierList
from skport import ClientConfig
from skport.assets import AssetManager, enka_image
from skport.transport import Transport

from .data import AssetStore, enka_character
from .model.builds import BuildCardImage, BuildCharacter, BuildMetadata
from .model.tierlists import (
    TeamTierListMetadata,
    TierCharacter,
    TierListImage,
    TierListMetadata,
    TierListPlacement,
    TierTeam,
    TierTeamSlot,
)
from .render import BuildCardRenderer, TierListCardRenderer
from .surface import Theme

MODEL_VERSION = "1.0.0"
LOGGER = logging.getLogger(__name__)
MAX_IMAGE_BYTES = 16_000_000
IMAGE_HOSTS = {"cdn.prydwen.gg", "enka.network"}
SKILL_TYPES = {
    "NormalAttack": "Basic Attack",
    "NormalSkill": "Battle Skill",
    "ComboSkill": "Combo Skill",
    "UltimateSkill": "Ultimate",
}


class BuildRenderError(RuntimeError):
    """All card-specific errors collected after a parallel render pass."""

    def __init__(self, errors: list[tuple[str, str]]) -> None:
        self.errors = errors
        details = "\n".join(f"- {name}: {error}" for name, error in errors)
        super().__init__(f"{len(errors)} build card(s) failed:\n{details}")


class BuildDataUnavailable(ValueError):
    """A Prydwen index entry exists but its core guide data is not published yet."""


def _image_urls(value: Any, enka: dict[str, Any] | None = None) -> set[str]:
    """Collect source-backed image references from a Pydantic JSON payload."""
    result: set[str] = set()
    if isinstance(value, dict):
        if isinstance(value.get("url"), str) and value.get("alt") is not None:
            result.add(value["url"])
        if enka and "assets" in value and "name" in value:
            result.update(enka_character(value, enka).get("images", {}).values())
        for child in value.values():
            result.update(_image_urls(child, enka))
    elif isinstance(value, list):
        for child in value:
            result.update(_image_urls(child, enka))
    return result


def _enka_index(snapshot: Any) -> dict[str, Any]:
    """Index canonical character artwork and skills from one verified snapshot."""
    english = snapshot.table("locs").get("en", {})
    characters: dict[str, dict[str, Any]] = {}
    for avatar_id, avatar in snapshot.table("avatars").items():
        name = english.get(avatar.get("NameHash"))
        identifier = avatar.get("StrId")
        if not name or not identifier:
            continue
        skills = {
            SKILL_TYPES[key.rsplit("_", 1)[-1]]: enka_image(value.get("Icon"))
            for key, value in avatar.get("SkillInfoMap", {}).items()
            if key.rsplit("_", 1)[-1] in SKILL_TYPES and value.get("Icon")
        }
        characters[identifier] = {
            "name": name,
            "avatar_id": avatar_id,
            "canonical_id": identifier,
            "images": {
                "icon": enka_image(f"charremoteicon/icon_{identifier}.png"),
                "portrait": enka_image(f"splash/{identifier}.webp"),
            },
            "skills": skills,
            "base_hp_by_level": avatar.get("BaseHpByLevel", []),
            "base_atk_by_level": avatar.get("BaseAtkByLevel", []),
            "base_attributes": avatar.get("BaseAttributes", {}),
            "main_attribute": avatar.get("MainAttrId"),
            "sub_attribute": avatar.get("SubAttrId"),
        }
    return {"revision": snapshot.revision, "characters": characters}


def _profile_data(html: str) -> dict[str, Any]:
    """Extract optional published level attributes from a character kit page."""
    soup = BeautifulSoup(html, "lxml")
    profile = soup.select_one(".character-page > .tab-inside")
    if profile is None:
        return {"level": 90, "attributes": []}
    attributes = []
    for node in profile.select(".attributes .single-attribute"):
        category, details = node.select_one(".category"), node.select_one(".details")
        if category is None or details is None:
            continue
        attributes.append(
            {
                "label": category.get_text(" ", strip=True),
                "value": details.get_text(strip=True),
                "primary": "main" in node.get("class", []),
                "secondary": "secondary" in node.get("class", []),
            }
        )
    level = 90
    for heading in profile.select(".content-header"):
        match = re.search(r"Attributes\s*\(level\s*(\d+)\)", heading.get_text(" ", strip=True), re.I)
        if match:
            level = int(match[1])
            break
    return {"level": level, "attributes": attributes}


def _safe_image_url(url: str) -> bool:
    parsed = urlsplit(url)
    return parsed.scheme == "https" and parsed.hostname in IMAGE_HOSTS


def _git_repository(root: Path) -> str | None:
    """Infer owner/repository from a GitHub origin when no action env is present."""
    try:
        result = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            cwd=root,
            capture_output=True,
            check=True,
            text=True,
            timeout=3,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    remote = result.stdout.strip()
    if remote.startswith("git@github.com:"):
        path = remote.partition(":")[2]
    else:
        parsed = urlsplit(remote)
        if parsed.hostname not in {"github.com", "www.github.com"}:
            return None
        path = parsed.path.lstrip("/")
    path = path.removesuffix(".git")
    parts = path.split("/")
    return "/".join(parts[:2]) if len(parts) == 2 and all(parts) else None


def _validate_build_data(build: CharacterBuild) -> None:
    """Do not publish empty shell cards when Prydwen has not released a build guide."""
    missing = [name for name in ("weapons", "gear_sets") if not getattr(build, name)]
    if not missing:
        return
    pending = [
        name
        for name in missing
        if build.availability.get(name) and build.availability[name].status == "pending"
    ]
    detail = f"; pending sections: {', '.join(pending)}" if pending else ""
    raise BuildDataUnavailable(f"{build.character.name} has no published core build data{detail}")


class EF_Guide:
    """Build-card pipeline designed for scheduled repository rendering jobs."""

    def __init__(
        self,
        root: str | Path | None = None,
        *,
        repository: str | None = None,
        concurrency: int = 4,
        request_interval: float = 0.5,
    ) -> None:
        if concurrency < 1:
            raise ValueError("concurrency must be positive")
        self.root = Path(root or Path(__file__).resolve().parents[2]).expanduser().resolve()
        self.output = self.root / "outputs" / "builds"
        self.asset_cache = self.output / ".asset-cache"
        self.repository = repository or os.getenv("GITHUB_REPOSITORY") or _git_repository(self.root)
        self.concurrency = concurrency
        self.request_interval = request_interval

    async def list_characters(self, *, refresh: bool = False) -> list[Any]:
        """Return Prydwen's character identifiers, including its full current index."""
        async with Prydwen.Endfield(
            cache_dir=self.root / ".prywen_cache",
            timeout=60,
            request_interval=self.request_interval,
        ) as client:
            return await client.list_characters(force_new=refresh)

    async def render_build_card(
        self,
        character: str | Any,
        theme: Theme = "light",
        *,
        refresh: bool = False,
    ) -> Path:
        """Fetch and render one Prydwen character build in the selected theme."""
        self._validate_theme(theme)
        identifier = getattr(character, "identifier", character)
        async with Prydwen.Endfield(
            cache_dir=self.root / ".prywen_cache",
            timeout=60,
            request_interval=self.request_interval,
        ) as prydwen, aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=60)
        ) as session:
            index = await prydwen.list_characters(force_new=refresh)
            match = next(
                (
                    entry
                    for entry in index
                    if entry.identifier.casefold() == str(identifier).casefold()
                    or entry.name.casefold() == str(identifier).casefold()
                ),
                None,
            )
            if match is None:
                raise ValueError(f"No Prydwen character matches {identifier!r}")
            build = await prydwen.character_build(match.identifier, force_new=refresh)
            _validate_build_data(build)
            profile = await self._fetch_profile(session, build)
            enka = await self._fetch_enka(refresh=refresh)
            manifest = await self._cache_build_assets(session, [build], enka)
        path = await asyncio.to_thread(self._render_image, build, profile, enka, manifest, theme)
        await asyncio.to_thread(self._publish_metadata, [(build, theme, path)])
        return path

    async def render_all_builds(
        self,
        theme: Theme = "light",
        *,
        refresh: bool = False,
    ) -> list[Path]:
        """Render all listed characters concurrently and raise once with any failures."""
        self._validate_theme(theme)
        errors: list[tuple[str, str]] = []
        unavailable_identifiers: set[str] = set()
        async with Prydwen.Endfield(
            cache_dir=self.root / ".prywen_cache",
            timeout=60,
            request_interval=self.request_interval,
        ) as prydwen, aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=60)
        ) as session:
            characters = await prydwen.list_characters(force_new=refresh)
            semaphore = asyncio.Semaphore(self.concurrency)

            async def fetch(entry: Any) -> tuple[Any, dict[str, Any]]:
                async with semaphore:
                    build = await prydwen.character_build(entry.identifier, force_new=refresh)
                    _validate_build_data(build)
                    profile = await self._fetch_profile(session, build)
                    return build, profile

            fetched = await asyncio.gather(
                *(fetch(entry) for entry in characters), return_exceptions=True
            )
            ready: list[tuple[CharacterBuild, dict[str, Any]]] = []
            for entry, result in zip(characters, fetched, strict=True):
                if isinstance(result, Exception):
                    errors.append((entry.name, f"{type(result).__name__}: {result}"))
                    if isinstance(result, BuildDataUnavailable):
                        unavailable_identifiers.add(entry.identifier)
                elif isinstance(result, BaseException):
                    raise result
                else:
                    ready.append(result)
            if ready:
                enka = await self._fetch_enka(refresh=refresh)
                manifest = await self._cache_build_assets(
                    session, [build for build, _ in ready], enka
                )
            else:
                enka = {"revision": "unavailable", "characters": {}}
                manifest = {}
        async def render_one(build: CharacterBuild, profile: dict[str, Any]) -> Path | None:
            try:
                return await asyncio.to_thread(
                    self._render_image, build, profile, enka, manifest, theme
                )
            except Exception as exc:
                errors.append((build.character.name, f"{type(exc).__name__}: {exc}"))
                return None

        rendered = await asyncio.gather(*(render_one(build, profile) for build, profile in ready))
        results = [path for path in rendered if path is not None]
        published = [
            (build, theme, path)
            for (build, _), path in zip(ready, rendered, strict=True)
            if path is not None
        ]
        await asyncio.to_thread(
            self._publish_metadata,
            published,
            {entry.identifier for entry in characters} - unavailable_identifiers,
        )
        if errors:
            errors.sort(key=lambda item: item[0].casefold())
            raise BuildRenderError(errors)
        return results

    async def tierlist(self, theme: Theme = "light", *, refresh: bool = True) -> Path:
        """Fetch the latest Prydwen character rankings and publish one dated theme variant."""
        return await self._render_tierlist("tierlist", theme, refresh=refresh)

    async def team_tierlist(self, theme: Theme = "light", *, refresh: bool = True) -> Path:
        """Fetch the latest ranked teams, retaining each source-defined candidate group."""
        return await self._render_tierlist("team_tierlist", theme, refresh=refresh)

    async def _render_tierlist(self, kind: str, theme: Theme, *, refresh: bool) -> Path:
        self._validate_theme(theme)
        async with Prydwen.Endfield(
            cache_dir=self.root / ".prywen_cache", timeout=60, request_interval=self.request_interval
        ) as prydwen, aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as session:
            method = prydwen.tier_list if kind == "tierlist" else prydwen.team_tier_list
            data = await method(force_new=refresh)
            if not data.tiers or not data.total_count:
                raise ValueError(f"Prydwen returned no published {kind} data")
            enka = await self._fetch_enka(refresh=refresh)
            manifest = await self._cache_build_assets(session, [data], enka)
        return await asyncio.to_thread(self._render_tier_image, kind, data, enka, manifest, theme)

    def _render_tier_image(
        self, kind: str, data: TierList | TeamTierList,
        enka: dict[str, Any], manifest: dict[str, str], theme: Theme,
    ) -> Path:
        rendered_at = datetime.now(UTC)
        renderer = TierListCardRenderer(AssetStore(self.root, manifest, enka=enka), enka)
        image = renderer.render(data, theme=theme, rendered_at=rendered_at)
        directory = self.output.parent / kind
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{kind}_{theme}.png"
        temporary = path.with_suffix(".tmp")
        image.save(temporary, format="PNG", optimize=True, compress_level=9)
        temporary.replace(path)
        audit_path = path.with_suffix(".audit.json")
        temporary_audit = audit_path.with_suffix(".tmp")
        temporary_audit.write_text(json.dumps(renderer.audit, indent=2) + "\n", encoding="utf-8")
        temporary_audit.replace(audit_path)
        self._publish_tier_metadata(kind, data, theme, path, rendered_at, image.size)
        return path

    def _publish_tier_metadata(
        self, kind: str, data: TierList | TeamTierList, theme: Theme,
        path: Path, rendered_at: datetime, size: tuple[int, int],
    ) -> None:
        model = TierListMetadata if kind == "tierlist" else TeamTierListMetadata
        metadata_path = path.parent / "metadata.json"
        try:
            previous = model.model_validate_json(metadata_path.read_text(encoding="utf-8"))
            images = dict(previous.images)
        except (OSError, ValueError):
            images = {}
        images[theme] = TierListImage(
            **self._image_link(path.relative_to(self.root).as_posix()).model_dump(),
            rendered_at=rendered_at, source_sha256=data.source.content_sha256,
            width=size[0], height=size[1],
        )

        def character(entry: Any) -> TierCharacter:
            return TierCharacter(identifier=entry.identifier, name=entry.name, rarity=entry.rarity)

        fields: dict[str, Any] = {
            "model_version": MODEL_VERSION, "updated_at": rendered_at,
            "source_url": str(data.source.url), "source_fetched_at": data.source.fetched_at,
            "source_updated_on": data.source.updated_on, "source_sha256": data.source.content_sha256,
            "context": data.context, "tiers": [tier.tier for tier in data.tiers], "images": images,
        }
        if kind == "tierlist":
            fields["roles"] = TierListCardRenderer.roles(data)
            fields["placements"] = [
                TierListPlacement(
                    tier=tier.tier, role=role.role, character=character(entry.character),
                    tags=entry.tags, form=entry.form, is_new=entry.is_new,
                    movement=entry.movement, watchlist=entry.watchlist,
                )
                for tier in data.tiers for role in tier.roles for entry in role.placements
            ]
        else:
            fields["teams"] = [
                TierTeam(
                    tier=tier.tier, identifier=team.identifier, name=team.name, archetype=team.archetype,
                    core=[character(entry) for entry in team.core],
                    slots=[
                        TierTeamSlot(position=slot.position, role_label=slot.role_label, candidates=[character(entry) for entry in slot.candidates])
                        for slot in team.slots
                    ],
                )
                for tier in data.tiers for team in tier.teams
            ]
        metadata = model(**fields)
        temporary = metadata_path.with_suffix(".tmp")
        temporary.write_text(metadata.model_dump_json(indent=2) + "\n", encoding="utf-8")
        temporary.replace(metadata_path)

    async def _fetch_enka(self, *, refresh: bool) -> dict[str, Any]:
        config = ClientConfig(assets_dir=self.root / ".sk_assets", timeout=45)
        transport = Transport(config)
        manager = AssetManager(config, transport)
        try:
            try:
                snapshot = (await manager.update()).snapshot if refresh else await manager.ensure()
                return _enka_index(snapshot)
            except Exception as exc:
                if refresh:
                    try:
                        return _enka_index(await manager.ensure())
                    except Exception:
                        pass
                LOGGER.warning("Enka assets are unavailable; rendering with placeholders: %s", exc)
                return {"revision": "unavailable", "characters": {}}
        finally:
            await manager.close()
            await transport.close()

    async def _fetch_profile(
        self, session: aiohttp.ClientSession, build: CharacterBuild
    ) -> dict[str, Any]:
        url = str(build.character.page_url)
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.hostname != "www.prydwen.gg":
            return {"level": 90, "attributes": []}
        try:
            async with session.get(url) as response:
                response.raise_for_status()
                if int(response.headers.get("Content-Length", "0") or 0) > 8_000_000:
                    return {"level": 90, "attributes": []}
                return _profile_data(await response.text())
        except (aiohttp.ClientError, TimeoutError, ValueError):
            return {"level": 90, "attributes": []}

    async def _cache_build_assets(
        self,
        session: aiohttp.ClientSession,
        builds: list[Any],
        enka: dict[str, Any],
    ) -> dict[str, str]:
        self.output.mkdir(parents=True, exist_ok=True)
        manifest_path = self.output / ".assets.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            manifest = {}
        urls: set[str] = set()
        for build in builds:
            urls.update(_image_urls(build.model_dump(mode="json", round_trip=True), enka))
            if hasattr(build, "character"):
                avatar = self._avatar(build, enka)
                urls.update(url for url in avatar.get("skills", {}).values() if url)
        urls = {url for url in urls if _safe_image_url(url)}
        self.asset_cache.mkdir(parents=True, exist_ok=True)
        semaphore = asyncio.Semaphore(self.concurrency)

        async def download(url: str) -> None:
            relative = manifest.get(url)
            if relative and (self.root / relative).is_file():
                try:
                    with Image.open(self.root / relative) as image:
                        image.verify()
                    with Image.open(self.root / relative) as image:
                        image.load()
                    return
                except (OSError, ValueError):
                    manifest.pop(url, None)
            parsed = urlsplit(url)
            suffix = Path(parsed.path).suffix.lower()
            if suffix not in {".png", ".jpg", ".jpeg", ".webp", ".avif"}:
                suffix = ".img"
            relative = (self.asset_cache / (hashlib.sha256(url.encode()).hexdigest()[:24] + suffix))
            target = self.root / relative
            async with semaphore:
                try:
                    async with session.get(url) as response:
                        response.raise_for_status()
                        content_type = response.headers.get("Content-Type", "").split(";", 1)[0]
                        if not content_type.startswith("image/"):
                            return
                        if int(response.headers.get("Content-Length", "0") or 0) > MAX_IMAGE_BYTES:
                            return
                        content = bytearray()
                        async for chunk in response.content.iter_chunked(64 * 1024):
                            content.extend(chunk)
                            if len(content) > MAX_IMAGE_BYTES:
                                return
                    with Image.open(BytesIO(content)) as image:
                        image.verify()
                    with Image.open(BytesIO(content)) as image:
                        image.load()
                    target.parent.mkdir(parents=True, exist_ok=True)
                    temporary = target.with_suffix(target.suffix + ".tmp")
                    temporary.write_bytes(content)
                    temporary.replace(target)
                    manifest[url] = relative.relative_to(self.root).as_posix()
                except (aiohttp.ClientError, TimeoutError, OSError, ValueError):
                    return

        await asyncio.gather(*(download(url) for url in sorted(urls)))
        temporary_manifest = manifest_path.with_suffix(".tmp")
        temporary_manifest.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=True) + "\n", encoding="utf-8"
        )
        temporary_manifest.replace(manifest_path)
        return manifest

    def _avatar(self, build: CharacterBuild, enka: dict[str, Any]) -> dict[str, Any]:
        return enka_character(build.character, enka)

    def _render_image(
        self,
        build: CharacterBuild,
        profile: dict[str, Any],
        enka: dict[str, Any],
        manifest: dict[str, str],
        theme: Theme,
    ) -> Path:
        avatar = self._avatar(build, enka)
        profile = dict(profile)
        profile["enka_character"] = avatar.get("canonical_id")
        renderer = BuildCardRenderer(AssetStore(self.root, manifest, enka=enka), enka)
        image = renderer.render(build, profile=profile, theme=theme)
        slug = re.sub(r"[^a-z0-9-]+", "-", build.character.identifier.casefold()).strip("-")
        directory = self.output / slug
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{slug}_{theme}.png"
        temporary = path.with_suffix(".tmp")
        image.save(temporary, format="PNG", optimize=True, compress_level=9)
        temporary.replace(path)
        audit_path = path.with_suffix(".audit.json")
        temporary_audit = audit_path.with_suffix(".tmp")
        temporary_audit.write_text(
            json.dumps(renderer.audit, indent=2, ensure_ascii=True), encoding="utf-8"
        )
        temporary_audit.replace(audit_path)
        return path

    def _publish_metadata(
        self,
        rendered: list[tuple[CharacterBuild, Theme, Path]],
        available_identifiers: set[str] | None = None,
    ) -> None:
        if not rendered and available_identifiers is None:
            return
        self.output.mkdir(parents=True, exist_ok=True)
        metadata_path = self.output / "metadata.json"
        try:
            existing = BuildMetadata.model_validate_json(metadata_path.read_text(encoding="utf-8"))
            characters = {entry.identifier: entry for entry in existing.characters}
        except (OSError, ValueError):
            characters = {}
        if available_identifiers is not None:
            characters = {
                identifier: entry
                for identifier, entry in characters.items()
                if identifier in available_identifiers
            }
        def image_link(image: BuildCardImage) -> BuildCardImage:
            return self._image_link(image.path)

        characters = {
            identifier: character.model_copy(
                update={
                    "images": {theme: image_link(image) for theme, image in character.images.items()},
                    "teams": [
                        team.model_copy(
                            update={
                                "images": {
                                    theme: image_link(image)
                                    for theme, image in team.images.items()
                                }
                            }
                        )
                        for team in character.teams
                    ],
                }
            )
            for identifier, character in characters.items()
        }
        for build, theme, path in rendered:
            slug = path.parent.name
            relative = path.relative_to(self.root).as_posix()
            linked_image = image_link(
                BuildCardImage(path=relative, raw_git_url="", blob_url="")
            )
            current = characters.get(build.character.identifier)
            images = dict(current.images) if current else {}
            images[theme] = linked_image
            characters[build.character.identifier] = BuildCharacter(
                identifier=build.character.identifier,
                name=build.character.name,
                slug=slug,
                images=images,
            )
        metadata = BuildMetadata(
            model_version=MODEL_VERSION,
            updated_at=datetime.now(UTC),
            characters=sorted(characters.values(), key=lambda entry: entry.name.casefold()),
        )
        temporary = metadata_path.with_suffix(".tmp")
        temporary.write_text(metadata.model_dump_json(indent=2) + "\n", encoding="utf-8")
        temporary.replace(metadata_path)
        if available_identifiers is not None:
            retained_paths = {
                image.path
                for character in metadata.characters
                for image in character.images.values()
            }
            retained_paths.update(
                image.path
                for character in metadata.characters
                for team in character.teams
                for image in team.images.values()
            )
            retained_paths.update(
                {Path(path).with_suffix(".audit.json").as_posix() for path in retained_paths}
            )
            for directory in self.output.iterdir():
                if not directory.is_dir() or directory.name.startswith("."):
                    continue
                for card_path in directory.iterdir():
                    if not card_path.is_file() or not card_path.name.endswith(
                        ("_light.png", "_dark.png", "_light.audit.json", "_dark.audit.json")
                    ):
                        continue
                    relative = card_path.relative_to(self.root).as_posix()
                    if relative not in retained_paths:
                        card_path.unlink()
                if not any(directory.iterdir()):
                    directory.rmdir()

    def _image_link(self, relative: str) -> BuildCardImage:
        raw_url = blob_url = relative
        if self.repository:
            repository = self.repository.removesuffix(".git")
            ref = os.getenv("GITHUB_REF_NAME", "main")
            server = os.getenv("GITHUB_SERVER_URL", "https://github.com").rstrip("/")
            raw_url = f"https://raw.githubusercontent.com/{repository}/{ref}/{relative}"
            blob_url = f"{server}/{repository}/blob/{ref}/{relative}"
        return BuildCardImage(path=relative, raw_git_url=raw_url, blob_url=blob_url)

    @staticmethod
    def _validate_theme(theme: str) -> None:
        if theme not in {"light", "dark"}:
            raise ValueError("theme must be 'light' or 'dark'")

