"""Standalone Pydantic metadata models for character and team tier-list consumers."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TierModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TierListImage(TierModel):
    """One downloadable card, including its individual render time and source revision."""

    path: str
    raw_git_url: str
    blob_url: str
    rendered_at: datetime
    source_sha256: str
    width: int = Field(gt=0)
    height: int = Field(gt=0)


class TierCharacter(TierModel):
    identifier: str
    name: str
    rarity: int | None = None


class TierListPlacement(TierModel):
    tier: str
    role: str
    character: TierCharacter
    tags: list[str] = Field(default_factory=list)
    form: str | None = None
    is_new: bool = False
    movement: str | None = None
    watchlist: bool = False


class TierTeamSlot(TierModel):
    position: int
    role_label: str | None = None
    candidates: list[TierCharacter] = Field(default_factory=list)


class TierTeam(TierModel):
    tier: str
    identifier: str
    name: str
    archetype: str | None = None
    core: list[TierCharacter] = Field(default_factory=list)
    slots: list[TierTeamSlot] = Field(default_factory=list)


class TierMetadata(TierModel):
    model_version: str
    updated_at: datetime
    source_url: str
    source_fetched_at: datetime
    source_updated_on: date | None = None
    source_sha256: str
    context: str
    tiers: list[str]
    images: dict[Literal["light", "dark"], TierListImage] = Field(default_factory=dict)


class TierListMetadata(TierMetadata):
    """Index written to outputs/tierlist/metadata.json; forms remain separate placements."""

    card_type: Literal["tierlist"] = "tierlist"
    roles: list[str]
    placements: list[TierListPlacement] = Field(default_factory=list)


class TeamTierListMetadata(TierMetadata):
    """Index written to outputs/team_tierlist/metadata.json; alternatives stay grouped."""

    card_type: Literal["team_tierlist"] = "team_tierlist"
    teams: list[TierTeam] = Field(default_factory=list)
