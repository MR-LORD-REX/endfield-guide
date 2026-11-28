"""Capture guide data and fetch the complete verified Enka table snapshot through skport-py."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp
from bs4 import BeautifulSoup
from prydwen import Prydwen
from prydwen.core.transport import HTMLTransport
from skport import ClientConfig
from skport.assets import AssetManager, enka_image
from skport.transport import Transport

ROOT = Path(__file__).resolve().parents[1]
SKILL_TYPES = {
    "NormalAttack": "Basic Attack",
    "NormalSkill": "Battle Skill",
    "ComboSkill": "Combo Skill",
    "UltimateSkill": "Ultimate",
}


def image_urls(value: object) -> set[str]:
    """Find observed image records without treating ordinary page links as artwork."""
    links: set[str] = set()
    if isinstance(value, dict):
        if "url" in value and "alt" in value:
            links.add(value["url"])
        for child in value.values():
            links.update(image_urls(child))
    elif isinstance(value, list):
        for child in value:
            links.update(image_urls(child))
    return links


def profile_data(html: str) -> dict:
    """Extract the kit tab's published attributes and skill labels."""
    soup = BeautifulSoup(html, "lxml")
    profile = soup.select_one(".character-page > .tab-inside")
    if profile is None:
        raise ValueError("Character kit tab is missing")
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
    level = None
    for heading in profile.select(".content-header"):
        match = re.search(r"Attributes\s*\(level\s*(\d+)\)", heading.get_text(" ", strip=True), re.I)
        if match:
            level = int(match[1])
    skills = []
    for node in profile.select(".skills-v2 .skill-header"):
        category, name = node.select_one(".skill-icon"), node.select_one(".skill-name")
        if category is not None and name is not None:
            skills.append(
                {"type": category.get_text(" ", strip=True), "name": name.get_text(" ", strip=True)}
            )
    if not attributes or level is None:
        raise ValueError("Published profile attributes are missing")
    return {"level": level, "attributes": attributes, "skills": skills}


async def enka_index() -> dict:
    """Fetch all ten canonical tables, validate their Git hashes, and index named operators."""
    config = ClientConfig(assets_dir=ROOT / ".sk_assets", timeout=45)
    transport = Transport(config)
    manager = AssetManager(config, transport)
    try:
        snapshot = (await manager.update()).snapshot
        english = snapshot.table("locs")["en"]
        characters = {}
        for identifier, avatar in snapshot.table("avatars").items():
            name = english.get(avatar["NameHash"])
            if not name:
                continue
            skills = {
                SKILL_TYPES[key.rsplit("_", 1)[-1]]: enka_image(value["Icon"])
                for key, value in avatar.get("SkillInfoMap", {}).items()
                if key.rsplit("_", 1)[-1] in SKILL_TYPES
            }
            characters[avatar["StrId"]] = {
                "name": name,
                "avatar_id": identifier,
                "canonical_id": avatar["StrId"],
                "skills": skills,
                "talents": sorted(
                    {enka_image(node["Icon"]) for node in avatar.get("NodeSkillMap", {}).values()}
                ),
                "base_hp_by_level": avatar["BaseHpByLevel"],
                "base_atk_by_level": avatar["BaseAtkByLevel"],
            }
        return {
            "revision": snapshot.revision,
            "fetched_at": snapshot.fetched_at,
            "source": "https://github.com/EnkaNetwork/API-docs/tree/" + snapshot.revision + "/store/ef",
            "tables": {name: len(table) for name, table in snapshot.tables.items()},
            "characters": characters,
        }
    finally:
        await manager.close()
        await transport.close()


async def prepare(identifiers: list[str], refresh: bool) -> None:
    """Save complete guides and download the source images required by the selected cards."""
    path = ROOT / "data/builds.json"
    payload = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"builds": {}, "assets": {}}
    enka = await enka_index()
    print(f"skport-py: verified all {len(enka['tables'])} Enka tables at {enka['revision']}", flush=True)
    html = HTMLTransport(timeout=45)
    await html.start()
    try:
        async with Prydwen.Endfield(cache_dir=ROOT / ".prywen_cache", timeout=60) as client:
            for identifier in identifiers:
                if refresh or identifier not in payload["builds"]:
                    full = await client.character_build(identifier, force_new=refresh)
                    concise = await client.character_build(identifier, detailed=False)
                    payload["builds"][identifier] = {
                        "full": full.model_dump(mode="json", round_trip=True),
                        "concise": concise.model_dump(mode="json", round_trip=True),
                    }
                entry = payload["builds"][identifier]
                page = await html.fetch(entry["full"]["character"]["page_url"])
                entry["profile"] = profile_data(page.html)
                entry["profile"]["fetched_at"] = datetime.now(UTC).isoformat()
                name = entry["full"]["character"]["name"]
                matches = [
                    item for item in enka["characters"].values() if item["name"].casefold() == name.casefold()
                ]
                if len(matches) != 1:
                    raise ValueError(
                        f"Expected one unambiguous Enka character for {name}; got {len(matches)}"
                    )
                entry["profile"]["enka_character"] = matches[0]["canonical_id"]
                print(
                    f"{name}: Prydwen -> Enka {matches[0]['avatar_id']} / {matches[0]['canonical_id']}",
                    flush=True,
                )
    finally:
        await html.close()
    urls = image_urls([payload["builds"][identifier] for identifier in identifiers])
    for identifier in identifiers:
        avatar = enka["characters"][payload["builds"][identifier]["profile"]["enka_character"]]
        urls.update(avatar["skills"].values())
    gate = asyncio.Semaphore(5)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=45)) as session:

        async def download(url: str) -> None:
            """Validate and cache an observed Prydwen or Enka image for offline use."""
            if url in payload["assets"] and (ROOT / payload["assets"][url]).is_file():
                return
            parsed = urlsplit(url)
            if parsed.scheme != "https" or parsed.netloc not in {"cdn.prydwen.gg", "enka.network"}:
                raise ValueError(f"Unexpected asset host: {url}")
            suffix = Path(parsed.path).suffix
            relative = f"assets/images/{hashlib.sha256(url.encode()).hexdigest()[:20]}{suffix}"
            target = ROOT / relative
            if not target.is_file():
                async with gate, session.get(url) as response:
                    response.raise_for_status()
                    if not response.headers.get("Content-Type", "").startswith("image/"):
                        raise ValueError(f"Expected image content: {url}")
                    content = await response.read()
                    if len(content) > 16_000_000:
                        raise ValueError(f"Asset is too large: {url}")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(content)
            payload["assets"][url] = relative

        await asyncio.gather(*(download(url) for url in sorted(urls)))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    (ROOT / "data/enka.json").write_text(
        json.dumps(enka, indent=2, ensure_ascii=True) + "\n", encoding="utf-8"
    )
    print(f"Saved {len(urls)} required image references and the complete Enka snapshot.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("identifiers", nargs="*", default=["si"])
    parser.add_argument(
        "--refresh", action="store_true", help="Refresh the saved Prydwen guide as well as Enka."
    )
    arguments = parser.parse_args()
    asyncio.run(prepare(arguments.identifiers, arguments.refresh))
