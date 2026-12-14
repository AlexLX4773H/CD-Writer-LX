from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

# Load workspace .env if present (never overrides explicit environment variables)
_REPO_ROOT = Path(__file__).resolve().parents[2]
_ENV_FILE = _REPO_ROOT / ".env"
if _ENV_FILE.exists():
    load_dotenv(_ENV_FILE, override=False)

MediaType = Literal["CD", "DVD", "BD"]


@dataclass(frozen=True)
class MediaSpec:
    code: MediaType
    label: str
    advertised: str
    raw_bytes: int
    default_usable_bytes: int


MEDIA_SPECS: dict[MediaType, MediaSpec] = {
    "CD": MediaSpec(
        code="CD",
        label="CD-R (700 MB)",
        advertised="700 MB",
        raw_bytes=737_280_000,
        default_usable_bytes=700_000_000,
    ),
    "DVD": MediaSpec(
        code="DVD",
        label="DVD-R / DVD-5 (4.7 GB)",
        advertised="4.7 GB",
        raw_bytes=4_700_372_992,
        default_usable_bytes=4_620_000_000,
    ),
    "BD": MediaSpec(
        code="BD",
        label="BD-R / BD-25 (25 GB)",
        advertised="25 GB",
        raw_bytes=25_025_314_816,
        default_usable_bytes=24_200_000_000,
    ),
}


def get_anime_container_root() -> Path:
    default = str(_REPO_ROOT / "sample_anime") if os.name == "nt" else "/media/anime"
    return Path(os.getenv("ANIME_CONTAINER_ROOT", default))


def get_windows_host_root() -> str:
    return os.getenv("WINDOWS_HOST_ROOT", r"V:\Anime")


def get_export_container_root() -> Path:
    default = str(_REPO_ROOT / "exports") if os.name == "nt" else "/exports"
    return Path(os.getenv("EXPORT_CONTAINER_ROOT", default))


def get_config_container_root() -> Path:
    default = str(_REPO_ROOT / "config") if os.name == "nt" else "/config"
    return Path(os.getenv("CONFIG_CONTAINER_ROOT", default))


def get_env_api_keys() -> dict[str, str]:
    return {
        "fanart_tv_api_key": os.getenv("FANART_TV_API_KEY", "").strip(),
        "fanart_tv_client_key": os.getenv("FANART_TV_CLIENT_KEY", "").strip(),
        "tmdb_api_key": os.getenv("TMDB_API_KEY", "").strip(),
    }


def resolve_non_destructive_cd_target(
    anime_root: Path,
    season_folder: Path,
    desired_filename: str,
) -> Path | None:
    """
    HARD CONDITION ENFORCEMENT:
    Never delete, move, rename, or overwrite anything in the anime directory.
    Only permits creating `<season_folder>/cd/` (if missing) and choosing a
    strictly NEW filename inside `cd/` that does not already exist.
    Returns None if `season_folder` is outside `anime_root` or unsafe.
    """
    resolved_root = anime_root.resolve()
    resolved_season = season_folder.resolve()

    if resolved_season == resolved_root:
        return None
    try:
        resolved_season.relative_to(resolved_root)
    except ValueError:
        return None

    safe_name = Path(desired_filename).name
    if not safe_name or safe_name in {".", ".."}:
        return None

    cd_dir = resolved_season / "cd"
    cd_dir.mkdir(exist_ok=True)

    candidate = cd_dir / safe_name
    if not candidate.exists():
        return candidate

    stem = candidate.stem
    suffix = candidate.suffix
    for idx in range(1, 100):
        alt = cd_dir / f"{stem}_{idx}{suffix}"
        if not alt.exists():
            return alt
    return None
