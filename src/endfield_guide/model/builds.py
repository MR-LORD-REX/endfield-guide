"""Pydantic models for the build-card metadata document consumed by bots."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class BuildCardImage(BaseModel):
    """One rendered theme variant and its repository URLs."""

    model_config = ConfigDict(extra="forbid")

    path: str
    raw_git_url: str
    blob_url: str


class BuildTeamCard(BaseModel):
    """Optional future team-card variants, indexed by their team number."""

    model_config = ConfigDict(extra="forbid")

    number: int
    images: dict[Literal["light", "dark"], BuildCardImage] = Field(default_factory=dict)


class BuildCharacter(BaseModel):
    """Published build-card variants for one Prydwen character."""

    model_config = ConfigDict(extra="forbid")

    identifier: str
    name: str
    slug: str
    images: dict[Literal["light", "dark"], BuildCardImage] = Field(default_factory=dict)
    teams: list[BuildTeamCard] = Field(default_factory=list)


class BuildMetadata(BaseModel):
    """Versioned index written to outputs/builds/metadata.json."""

    model_config = ConfigDict(extra="forbid")

    model_version: str
    updated_at: datetime
    characters: list[BuildCharacter] = Field(default_factory=list)
