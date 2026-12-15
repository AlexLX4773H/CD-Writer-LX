from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ExternalIds(BaseModel):
    anilist_id: int | None = None
    mal_id: int | None = None
    tvdb_id: int | None = None
    tmdb_id: int | None = None


class ArtworkInfo(BaseModel):
    background_jpg: str | None = None
    logo_png: str | None = None
    source: Literal[
        "local_cd",
        "fetched_fanart",
        "fetched_tmdb",
        "fetched_anilist",
        "custom_upload",
        "none",
    ] = "none"
    inherited: bool = False
    bg_dimensions: tuple[int, int] | None = None
    logo_dimensions: tuple[int, int] | None = None
    saved_posters: list[str] = Field(default_factory=list)
    saved_logos: list[str] = Field(default_factory=list)
    scope: Literal["franchise", "season", "local_cd", "none"] = "none"


class EpisodeItem(BaseModel):
    id: str
    filename: str
    relative_path: str
    container_path: str
    size_bytes: int
    mtime: str
    episode_number: float
    season_number: int
    is_special: bool = False
    special_label: str | None = None
    parse_confidence: Literal["high", "medium", "low"] = "high"


class AnimeRootMapping(BaseModel):
    id: str
    label: str
    container_path: str
    windows_host_root: str
    enabled: bool = True


class SeasonEntry(BaseModel):
    id: str
    franchise_id: str
    bucket: str
    root_id: str = "default"
    root_label: str = "Primary"
    source_container_root: str = ""
    source_windows_root: str = ""
    folder_name: str
    relative_dir: str
    container_dir: str
    primary_title: str
    alternate_title: str | None = None
    season_number: int
    kind: Literal["season", "movie", "ova", "special"]
    special_subtitle: str | None = None
    episodes: list[EpisodeItem] = Field(default_factory=list)
    total_size_bytes: int = 0
    episode_count: int = 0
    artwork: ArtworkInfo = Field(default_factory=ArtworkInfo)
    is_empty: bool = False
    has_missing_episodes: bool = False
    missing_episode_numbers: list[int] = Field(default_factory=list)
    is_uncensored: bool = False


class AnimeFranchise(BaseModel):
    id: str
    primary_title: str
    alternate_title: str | None = None
    display_name: str
    external_ids: ExternalIds = Field(default_factory=ExternalIds)
    seasons: list[SeasonEntry] = Field(default_factory=list)
    total_size_bytes: int = 0
    total_episodes: int = 0
    has_poster: bool = False
    has_logo: bool = False
    is_uncensored: bool = False


class LibraryIndex(BaseModel):
    scanned_at: str
    container_root: str
    roots: list[AnimeRootMapping] = Field(default_factory=list)
    franchises: list[AnimeFranchise] = Field(default_factory=list)
    total_size_bytes: int = 0
    total_franchises: int = 0
    total_seasons: int = 0
    total_episodes: int = 0
