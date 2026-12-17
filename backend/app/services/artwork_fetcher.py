from __future__ import annotations

import asyncio
import difflib
import io
import json
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Literal

import httpx
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from app.config import (
    get_anime_container_root,
    get_config_container_root,
    resolve_non_destructive_cd_target_any,
)
from app.db.store import AppSettings, AppStore
from app.models.library import AnimeFranchise, ArtworkInfo, ExternalIds, LibraryIndex
from app.services.scanner import resolve_franchise_artwork

ANILIST_URL = "https://graphql.anilist.co"
FRIBB_MAP_URL = "https://raw.githubusercontent.com/Fribb/anime-lists/master/anime-list-full.json"
FANART_BASE_URL = "https://webservice.fanart.tv/v3"
TMDB_BASE_URL = "https://api.themoviedb.org/3"
TMDB_IMG_ORIGINAL = "https://image.tmdb.org/t/p/original"
TMDB_IMG_THUMB = "https://image.tmdb.org/t/p/w500"


class ArtworkCandidate(BaseModel):
    id: str
    kind: Literal["poster", "logo"]
    provider: Literal["fanart", "tmdb", "anilist"]
    url: str
    preview_url: str
    language: str = ""
    is_textless: bool = False
    width: int | None = None
    height: int | None = None
    likes: float = 0.0
    score: float = 0.0
    badge: str = ""
    season_hint: int | None = None


class ArtworkCandidatesResponse(BaseModel):
    franchise_id: str
    season_id: str | None = None
    primary_title: str
    alternate_title: str | None = None
    resolved_ids: ExternalIds
    posters: list[ArtworkCandidate] = Field(default_factory=list)
    logos: list[ArtworkCandidate] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class BulkFetchStatus(BaseModel):
    job_id: str
    job_kind: Literal["bulk", "select"] = "bulk"
    status: Literal["running", "completed", "failed", "cancelled"] = "running"
    total: int = 0
    completed: int = 0
    succeeded: int = 0
    failed: int = 0
    current_anime: str | None = None
    current_franchise_id: str | None = None
    current_season_id: str | None = None
    active_franchise_ids: list[str] = Field(default_factory=list)
    stage: str | None = None
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


def _norm_title(val: str | None) -> str:
    if not val:
        return ""
    return re.sub(r"[^a-z0-9]+", " ", val.lower()).strip()


def _title_similarity(a: str, b: str) -> float:
    na, nb = _norm_title(a), _norm_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return difflib.SequenceMatcher(None, na, nb).ratio()


def _slugify(val: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", val.lower()).strip("-")
    return slug[:60] or "anime"


def _redact_secrets(text: str, settings: AppSettings | None = None) -> str:
    """Strip any API key query params or literal secret values from error/warning strings."""
    cleaned = re.sub(r"(?i)(api[_-]?key|client[_-]?key)=([^\s&'\"<>]+)", r"\1=[REDACTED]", text)
    if settings is not None:
        for secret in (settings.fanart_tv_api_key, settings.fanart_tv_client_key, settings.tmdb_api_key):
            if secret:
                cleaned = cleaned.replace(secret, "[REDACTED]")
    return cleaned


def _load_json_file(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _store_json_file(path: Path, data: object) -> None:
    path.write_text(json.dumps(data), encoding="utf-8")


def _as_int(val: object) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, float) and val.is_integer():
        return int(val)
    if isinstance(val, str) and val.strip().isdigit():
        return int(val.strip())
    return None


def _index_fribb_items(raw_items: list) -> tuple[dict[int, dict], dict[int, dict]]:
    by_ani: dict[int, dict] = {}
    by_mal: dict[int, dict] = {}
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        ani = _as_int(item.get("anilist_id"))
        mal = _as_int(item.get("mal_id"))
        if ani is not None:
            by_ani[ani] = item
        if mal is not None:
            by_mal[mal] = item
    return (by_ani, by_mal)


def _poster_resolution_score(width: int | None, height: int | None) -> float:
    """Reward HD posters (>= 1000 px wide) and strongly demote low-res uploads (< 800 px wide)."""
    del height  # Aspect ratio already filtered before scoring
    w = int(width or 0)
    if w <= 0:
        return 0.0
    if w < 800:
        return -250.0
    if w >= 1000:
        return 120.0 + min(w, 2500) / 50.0
    return w / 100.0


def _encode_jpeg(raw: bytes, out_path: Path) -> None:
    """Persist baseline RGB JPEGs without recompression; convert others at high quality with 4:4:4 chroma."""
    with Image.open(io.BytesIO(raw)) as img:
        is_progressive = bool(img.info.get("progressive") or img.info.get("progression"))
        if img.format == "JPEG" and img.mode == "RGB" and not is_progressive:
            out_path.write_bytes(raw)
            return
        rgb = ImageOps.exif_transpose(img).convert("RGB")
        rgb.save(out_path, format="JPEG", quality=96, subsampling=0)


def _encode_png(raw: bytes, out_path: Path) -> None:
    with Image.open(io.BytesIO(raw)) as img:
        rgba = img.convert("RGBA")
        rgba.save(out_path, format="PNG")


class ArtworkFetcher:
    def __init__(
        self,
        store: AppStore,
        config_root: Path | None = None,
        anime_root: Path | None = None,
        client: httpx.AsyncClient | None = None,
        anime_roots_provider: Callable[[], list[Path]] | None = None,
    ) -> None:
        self.store = store
        self.config_root = config_root or get_config_container_root()
        self.anime_root = anime_root or get_anime_container_root()
        self._anime_roots_provider = anime_roots_provider
        self._injected_client = client
        self._fribb_by_anilist: dict[int, dict] | None = None
        self._fribb_by_mal: dict[int, dict] | None = None
        self._fribb_lock = asyncio.Lock()
        self.bulk_jobs: dict[str, BulkFetchStatus] = {}
        self._job_tasks: dict[str, asyncio.Task[None]] = {}
        self._cancelled_jobs: set[str] = set()

    def list_jobs(self) -> list[BulkFetchStatus]:
        return list(self.bulk_jobs.values())

    async def _refresh_library(self, on_library_refresh: Callable[[], object] | None) -> None:
        """Run a library rescan off the event loop so candidate lookups stay responsive."""
        if on_library_refresh is None:
            return
        await asyncio.to_thread(on_library_refresh)

    async def _refresh_library_after_cancel(self, on_library_refresh: Callable[[], object] | None) -> None:
        """Finish a rescan after cancellation without the next await being cancelled immediately."""
        current = asyncio.current_task()
        if current is not None:
            while current.cancelling():
                current.uncancel()
        await self._refresh_library(on_library_refresh)

    def cancel_job(self, job_id: str) -> BulkFetchStatus | None:
        job = self.bulk_jobs.get(job_id)
        if job is None:
            return None
        if job.status == "running":
            self._cancelled_jobs.add(job_id)
            job.status = "cancelled"
            job.stage = f"Cancelling ({job.completed}/{job.total})..."
            job.current_anime = None
            job.current_franchise_id = None
            job.current_season_id = None
            job.active_franchise_ids = []
            task = self._job_tasks.get(job_id)
            if task is not None and not task.done():
                task.cancel()
        return job

    def _get_client(self) -> httpx.AsyncClient:
        if self._injected_client is not None:
            return self._injected_client
        return httpx.AsyncClient(timeout=20.0, follow_redirects=True)

    async def _request_with_retry(
        self,
        client: httpx.AsyncClient,
        method: str,
        url: str,
        **kwargs,
    ) -> httpx.Response:
        delay = 0.6
        for attempt in range(3):
            resp = await client.request(method, url, **kwargs)
            if resp.status_code == 429 and attempt < 2:
                await asyncio.sleep(delay)
                delay *= 2
                continue
            return resp
        return resp

    async def _ensure_fribb_map(self, client: httpx.AsyncClient) -> tuple[dict[int, dict], dict[int, dict]]:
        async with self._fribb_lock:
            if self._fribb_by_anilist is not None and self._fribb_by_mal is not None:
                return (self._fribb_by_anilist, self._fribb_by_mal)

            cache_file = self.config_root / "cache" / "anime-list-full.json"
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            raw_items: list[dict] = []

            stale = True
            if cache_file.is_file():
                age_days = (time.time() - cache_file.stat().st_mtime) / 86400.0
                stale = age_days > 7.0
                if not stale:
                    try:
                        loaded = await asyncio.to_thread(_load_json_file, cache_file)
                        raw_items = loaded if isinstance(loaded, list) else []
                        if not raw_items:
                            stale = True
                    except Exception:
                        raw_items = []
                        stale = True

            if stale or not raw_items:
                try:
                    resp = await self._request_with_retry(
                        client, "GET", FRIBB_MAP_URL, timeout=60.0
                    )
                    if resp.status_code == 200:
                        data = await asyncio.to_thread(json.loads, resp.content)
                        if isinstance(data, list) and data:
                            raw_items = data
                            await asyncio.to_thread(_store_json_file, cache_file, data)
                except Exception:
                    if cache_file.is_file() and not raw_items:
                        try:
                            loaded = await asyncio.to_thread(_load_json_file, cache_file)
                            raw_items = loaded if isinstance(loaded, list) else []
                        except Exception:
                            raw_items = []

            if not raw_items:
                return ({}, {})

            by_ani, by_mal = await asyncio.to_thread(_index_fribb_items, raw_items)
            if not by_ani and not by_mal:
                return ({}, {})
            self._fribb_by_anilist = by_ani
            self._fribb_by_mal = by_mal
            return (by_ani, by_mal)

    async def _search_anilist(
        self, client: httpx.AsyncClient, query: str
    ) -> tuple[dict | None, float]:
        gql = """
        query ($search: String) {
          Page(page: 1, perPage: 5) {
            media(search: $search, type: ANIME) {
              id
              idMal
              format
              title { romaji english native }
              synonyms
              coverImage { extraLarge large }
            }
          }
        }
        """
        try:
            resp = await self._request_with_retry(
                client,
                "POST",
                ANILIST_URL,
                json={"query": gql, "variables": {"search": query}},
                headers={"Content-Type": "application/json", "Accept": "application/json"},
            )
            if resp.status_code != 200:
                return (None, 0.0)
            media_list = resp.json().get("data", {}).get("Page", {}).get("media", []) or []
        except Exception:
            return (None, 0.0)

        best_item = None
        best_score = 0.0
        for item in media_list:
            titles = item.get("title") or {}
            candidates = [
                titles.get("english"),
                titles.get("romaji"),
                titles.get("native"),
                *(item.get("synonyms") or []),
            ]
            score = max((_title_similarity(query, c) for c in candidates if c), default=0.0)
            if score > best_score:
                best_score = score
                best_item = item
        if best_item is None and media_list:
            best_item = media_list[0]
            best_score = 0.4
        return (best_item, best_score)

    async def _search_tmdb(
        self,
        client: httpx.AsyncClient,
        query: str,
        tmdb_api_key: str,
        is_movie: bool,
    ) -> tuple[int | None, int | None]:
        endpoint = "movie" if is_movie else "tv"
        try:
            resp = await self._request_with_retry(
                client,
                "GET",
                f"{TMDB_BASE_URL}/search/{endpoint}",
                params={"api_key": tmdb_api_key, "query": query},
            )
            if resp.status_code != 200:
                return (None, None)
            results = resp.json().get("results") or []
            if not results:
                return (None, None)
            tmdb_id = results[0].get("id")
            if not isinstance(tmdb_id, int):
                return (None, None)
            tvdb_id = None
            if not is_movie:
                ext_resp = await self._request_with_retry(
                    client,
                    "GET",
                    f"{TMDB_BASE_URL}/tv/{tmdb_id}/external_ids",
                    params={"api_key": tmdb_api_key},
                )
                if ext_resp.status_code == 200:
                    raw_tvdb = ext_resp.json().get("tvdb_id")
                    if isinstance(raw_tvdb, int):
                        tvdb_id = raw_tvdb
            return (tmdb_id, tvdb_id)
        except Exception:
            return (None, None)

    async def resolve_ids_and_anilist_art(
        self,
        franchise: AnimeFranchise,
        settings: AppSettings,
        query_override: str | None = None,
        tvdb_override: int | None = None,
        tmdb_override: int | None = None,
        season_id: str | None = None,
    ) -> tuple[ExternalIds, str | None, str | None, list[str]]:
        notes: list[str] = []
        stored_ids = self.store.get_external_ids(franchise.id) or franchise.external_ids.model_copy()
        ids = ExternalIds(
            anilist_id=stored_ids.anilist_id,
            mal_id=stored_ids.mal_id,
            tvdb_id=tvdb_override if tvdb_override is not None else stored_ids.tvdb_id,
            tmdb_id=tmdb_override if tmdb_override is not None else stored_ids.tmdb_id,
        )
        target_season = next((s for s in franchise.seasons if s.id == season_id), None) if season_id else None
        is_movie = (
            target_season.kind == "movie"
            if target_season is not None
            else (all(s.kind == "movie" for s in franchise.seasons) if franchise.seasons else False)
        )
        anilist_poster: str | None = None
        season_anilist_poster: str | None = None

        async def _run(client: httpx.AsyncClient) -> tuple[ExternalIds, str | None, str | None]:
            nonlocal anilist_poster, season_anilist_poster
            search_primary = query_override or franchise.primary_title
            best_media, score = await self._search_anilist(client, search_primary)
            if (best_media is None or score < 0.80) and franchise.alternate_title and not query_override:
                alt_media, alt_score = await self._search_anilist(client, franchise.alternate_title)
                if alt_media and alt_score > score:
                    best_media, score = alt_media, alt_score

            if best_media:
                ids.anilist_id = ids.anilist_id or best_media.get("id")
                ids.mal_id = ids.mal_id or best_media.get("idMal")
                cover_img = best_media.get("coverImage") or {}
                anilist_poster = cover_img.get("extraLarge") or cover_img.get("large")

            if target_season is not None and not query_override:
                season_query: str | None = None
                if target_season.kind == "season" and target_season.season_number > 1:
                    season_query = f"{franchise.primary_title} Season {target_season.season_number}"
                elif target_season.kind != "season":
                    season_query = target_season.folder_name
                if season_query:
                    s_media, s_score = await self._search_anilist(client, season_query)
                    if s_media and s_score >= 0.65:
                        scov = s_media.get("coverImage") or {}
                        season_anilist_poster = scov.get("extraLarge") or scov.get("large")

            # Step 2: Fribb offline ID map
            if (ids.tvdb_id is None or ids.tmdb_id is None) and (ids.anilist_id or ids.mal_id):
                by_ani, by_mal = await self._ensure_fribb_map(client)
                entry = None
                anilist_key = _as_int(ids.anilist_id)
                mal_key = _as_int(ids.mal_id)
                if anilist_key is not None and anilist_key in by_ani:
                    entry = by_ani[anilist_key]
                elif mal_key is not None and mal_key in by_mal:
                    entry = by_mal[mal_key]
                if entry:
                    tvdb_id = _as_int(entry.get("thetvdb_id"))
                    tmdb_id = _as_int(entry.get("themoviedb_id"))
                    if ids.tvdb_id is None and tvdb_id is not None:
                        ids.tvdb_id = tvdb_id
                    if ids.tmdb_id is None and tmdb_id is not None:
                        ids.tmdb_id = tmdb_id

            # Step 3: TMDB search fallback for new seasonal anime
            if settings.tmdb_api_key and (ids.tmdb_id is None or (not is_movie and ids.tvdb_id is None)):
                tmdb_id, tvdb_id = await self._search_tmdb(client, search_primary, settings.tmdb_api_key, is_movie)
                if tmdb_id is None and franchise.alternate_title and not query_override:
                    tmdb_id, tvdb_id = await self._search_tmdb(client, franchise.alternate_title, settings.tmdb_api_key, is_movie)
                if ids.tmdb_id is None and tmdb_id is not None:
                    ids.tmdb_id = tmdb_id
                if ids.tvdb_id is None and tvdb_id is not None:
                    ids.tvdb_id = tvdb_id

            return (ids, anilist_poster, season_anilist_poster)

        if self._injected_client is not None:
            ids, anilist_poster, season_anilist_poster = await _run(self._injected_client)
        else:
            async with self._get_client() as client:
                ids, anilist_poster, season_anilist_poster = await _run(client)

        self.store.save_external_ids(franchise.id, ids)
        return (ids, anilist_poster, season_anilist_poster, notes)

    async def get_candidates(
        self,
        franchise: AnimeFranchise,
        settings: AppSettings,
        query_override: str | None = None,
        tvdb_override: int | None = None,
        tmdb_override: int | None = None,
        season_id: str | None = None,
    ) -> ArtworkCandidatesResponse:
        ids, anilist_poster, season_anilist_poster, notes = await self.resolve_ids_and_anilist_art(
            franchise, settings, query_override, tvdb_override, tmdb_override, season_id=season_id
        )
        target_season = next((s for s in franchise.seasons if s.id == season_id), None) if season_id else None
        is_movie = (
            target_season.kind == "movie"
            if target_season is not None
            else (all(s.kind == "movie" for s in franchise.seasons) if franchise.seasons else False)
        )
        posters: list[ArtworkCandidate] = []
        logos: list[ArtworkCandidate] = []

        async def _collect(client: httpx.AsyncClient) -> None:
            # 1. Fanart.tv v3
            if settings.fanart_tv_api_key:
                fanart_url = None
                if is_movie and ids.tmdb_id:
                    fanart_url = f"{FANART_BASE_URL}/movies/{ids.tmdb_id}"
                elif not is_movie and ids.tvdb_id:
                    fanart_url = f"{FANART_BASE_URL}/tv/{ids.tvdb_id}"

                if fanart_url:
                    headers = {"api-key": settings.fanart_tv_api_key}
                    if settings.fanart_tv_client_key:
                        headers["client-key"] = settings.fanart_tv_client_key
                    try:
                        resp = await self._request_with_retry(client, "GET", fanart_url, headers=headers)
                        if resp.status_code == 200:
                            data = resp.json()
                            poster_keys = ["movieposter"] if is_movie else ["tvposter", "seasonposter"]
                            for pkey in poster_keys:
                                for item in data.get(pkey) or []:
                                    url = item.get("url")
                                    if not url:
                                        continue
                                    lang = str(item.get("lang") or "")
                                    likes = float(item.get("likes") or 0)
                                    is_textless = lang == "00"
                                    if is_textless:
                                        lang_boost = 1000.0
                                    elif lang == "en":
                                        lang_boost = 100.0
                                    elif lang == "":
                                        lang_boost = 80.0
                                    else:
                                        lang_boost = 20.0
                                    raw_season = str(item.get("season") or "").strip()
                                    season_hint: int | None = int(raw_season) if raw_season.isdigit() else None
                                    season_boost = 0.0
                                    badge = "Fanart.tv"
                                    if pkey == "seasonposter" and season_hint is not None:
                                        badge = f"Fanart S{season_hint}"
                                        if target_season and target_season.kind == "season" and season_hint == target_season.season_number:
                                            season_boost = 250.0
                                    posters.append(
                                        ArtworkCandidate(
                                            id=f"fanart_p_{item.get('id', uuid.uuid4().hex[:6])}",
                                            kind="poster",
                                            provider="fanart",
                                            url=url,
                                            preview_url=url,
                                            language=lang or "00",
                                            is_textless=is_textless,
                                            width=1000,
                                            height=1426,
                                            likes=likes,
                                            score=650.0 + lang_boost + season_boost + likes + _poster_resolution_score(1000, 1426),
                                            badge=badge,
                                            season_hint=season_hint,
                                        )
                                    )
                            logo_keys = [("hdmovielogo", 50.0), ("movielogo", 10.0)] if is_movie else [("hdtvlogo", 50.0), ("clearlogo", 10.0)]
                            for lkey, hd_boost in logo_keys:
                                for item in data.get(lkey) or []:
                                    url = item.get("url")
                                    if not url:
                                        continue
                                    lang = str(item.get("lang") or "")
                                    likes = float(item.get("likes") or 0)
                                    lang_boost = 800.0 if lang == "en" else (300.0 if lang in ("00", "") else (200.0 if lang == "ja" else 0.0))
                                    w, h = (800, 310) if "hd" in lkey else (400, 155)
                                    logos.append(
                                        ArtworkCandidate(
                                            id=f"fanart_l_{item.get('id', uuid.uuid4().hex[:6])}",
                                            kind="logo",
                                            provider="fanart",
                                            url=url,
                                            preview_url=url,
                                            language=lang or "00",
                                            width=w,
                                            height=h,
                                            likes=likes,
                                            score=600.0 + lang_boost + hd_boost + likes,
                                            badge="Fanart.tv",
                                        )
                                    )
                    except Exception:
                        notes.append("Fanart.tv request failed; fell back to secondary providers.")
            else:
                notes.append("FANART_TV_API_KEY not configured — showing TMDB / AniList candidates.")

            # 2. TMDB Images v3
            if settings.tmdb_api_key and ids.tmdb_id:
                tmdb_kind = "movie" if is_movie else "tv"
                try:
                    resp = await self._request_with_retry(
                        client,
                        "GET",
                        f"{TMDB_BASE_URL}/{tmdb_kind}/{ids.tmdb_id}/images",
                        params={
                            "api_key": settings.tmdb_api_key,
                            "include_image_language": "en,ja,null",
                        },
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        for item in data.get("posters") or []:
                            fp = item.get("file_path")
                            if not fp:
                                continue
                            w = int(item.get("width") or 0)
                            h = int(item.get("height") or 0)
                            if w and h and h < w:
                                continue
                            iso = item.get("iso_639_1")
                            is_textless = iso in (None, "", "xx")
                            vote = float(item.get("vote_average") or 0.0)
                            lang_boost = 1000.0 if is_textless else (80.0 if iso == "en" else 20.0)
                            score = 600.0 + lang_boost + vote * 10.0 + _poster_resolution_score(w, h)
                            posters.append(
                                ArtworkCandidate(
                                    id=f"tmdb_p_{uuid.uuid4().hex[:8]}",
                                    kind="poster",
                                    provider="tmdb",
                                    url=f"{TMDB_IMG_ORIGINAL}{fp}",
                                    preview_url=f"{TMDB_IMG_THUMB}{fp}",
                                    language=iso or "textless",
                                    is_textless=is_textless,
                                    width=w or None,
                                    height=h or None,
                                    likes=vote,
                                    score=score,
                                    badge="TMDB",
                                )
                            )
                        for item in data.get("logos") or []:
                            fp = item.get("file_path") or ""
                            if not fp.lower().endswith(".png"):
                                continue
                            iso = item.get("iso_639_1")
                            w = int(item.get("width") or 0)
                            h = int(item.get("height") or 0)
                            vote = float(item.get("vote_average") or 0.0)
                            lang_boost = 800.0 if iso == "en" else (300.0 if iso in (None, "", "xx") else (200.0 if iso == "ja" else 0.0))
                            logos.append(
                                ArtworkCandidate(
                                    id=f"tmdb_l_{uuid.uuid4().hex[:8]}",
                                    kind="logo",
                                    provider="tmdb",
                                    url=f"{TMDB_IMG_ORIGINAL}{fp}",
                                    preview_url=f"{TMDB_IMG_THUMB}{fp}",
                                    language=iso or "00",
                                    width=w or None,
                                    height=h or None,
                                    likes=vote,
                                    score=550.0 + lang_boost + vote * 10.0 + (w / 1000.0),
                                    badge="TMDB",
                                )
                            )
                    # Optional TMDB season-specific posters when targeting a specific TV season
                    if target_season is not None and target_season.kind == "season" and not is_movie:
                        s_resp = await self._request_with_retry(
                            client,
                            "GET",
                            f"{TMDB_BASE_URL}/tv/{ids.tmdb_id}/season/{target_season.season_number}/images",
                            params={
                                "api_key": settings.tmdb_api_key,
                                "include_image_language": "en,ja,null",
                            },
                        )
                        if s_resp.status_code == 200:
                            s_data = s_resp.json()
                            for item in s_data.get("posters") or []:
                                fp = item.get("file_path")
                                if not fp:
                                    continue
                                w = int(item.get("width") or 0)
                                h = int(item.get("height") or 0)
                                if w and h and h < w:
                                    continue
                                iso = item.get("iso_639_1")
                                is_textless = iso in (None, "", "xx")
                                vote = float(item.get("vote_average") or 0.0)
                                lang_boost = 1000.0 if is_textless else (80.0 if iso == "en" else 20.0)
                                score = 600.0 + 250.0 + lang_boost + vote * 10.0 + _poster_resolution_score(w, h)
                                posters.append(
                                    ArtworkCandidate(
                                        id=f"tmdb_sp_{uuid.uuid4().hex[:8]}",
                                        kind="poster",
                                        provider="tmdb",
                                        url=f"{TMDB_IMG_ORIGINAL}{fp}",
                                        preview_url=f"{TMDB_IMG_THUMB}{fp}",
                                        language=iso or "textless",
                                        is_textless=is_textless,
                                        width=w or None,
                                        height=h or None,
                                        likes=vote,
                                        score=score,
                                        badge=f"TMDB S{target_season.season_number}",
                                        season_hint=target_season.season_number,
                                    )
                                )
                except Exception:
                    notes.append("TMDB Images lookup failed.")

            # 3. AniList zero-key poster fallback (+ season cover if targeted)
            if season_anilist_poster and target_season is not None:
                s_tag = f"S{target_season.season_number}" if target_season.kind == "season" else target_season.kind.upper()
                posters.append(
                    ArtworkCandidate(
                        id=f"anilist_sp_{target_season.id}",
                        kind="poster",
                        provider="anilist",
                        url=season_anilist_poster,
                        preview_url=season_anilist_poster,
                        language="ja",
                        is_textless=False,
                        likes=0.0,
                        score=320.0,
                        badge=f"AniList {s_tag}",
                        season_hint=target_season.season_number,
                    )
                )
            if anilist_poster and anilist_poster != season_anilist_poster:
                posters.append(
                    ArtworkCandidate(
                        id=f"anilist_p_{ids.anilist_id or '0'}",
                        kind="poster",
                        provider="anilist",
                        url=anilist_poster,
                        preview_url=anilist_poster,
                        language="ja",
                        is_textless=False,
                        likes=0.0,
                        score=100.0,
                        badge="AniList",
                    )
                )

        if self._injected_client is not None:
            await _collect(self._injected_client)
        else:
            async with self._get_client() as client:
                await _collect(client)

        posters.sort(key=lambda c: c.score, reverse=True)
        logos.sort(key=lambda c: c.score, reverse=True)

        return ArtworkCandidatesResponse(
            franchise_id=franchise.id,
            season_id=season_id,
            primary_title=franchise.primary_title,
            alternate_title=franchise.alternate_title,
            resolved_ids=ids,
            posters=posters,
            logos=logos,
            notes=notes,
        )

    async def download_and_save_artwork(
        self,
        franchise: AnimeFranchise,
        settings: AppSettings,
        poster_url: str | None = None,
        logo_url: str | None = None,
        provider: str = "fanart",
        season_id: str | None = None,
        poster_urls: list[str] | None = None,
        logo_urls: list[str] | None = None,
        progress_callback: Callable[[int, int, str], None] | None = None,
    ) -> tuple[ArtworkInfo, list[str]]:
        """
        Download one or more selected posters/logos into `/config/artwork/<franchise_id>/`
        (or `/seasons/<season_id>/` when `season_id` is targeted).
        If `settings.save_fetched_art_to_cd_folder` is True, additively writes ONLY
        new non-existing files inside `<season_dir>/cd/` (never overwriting or deleting anything).
        """
        warnings: list[str] = []
        target_season = (
            next((s for s in franchise.seasons if s.id == season_id), None)
            if season_id
            else (franchise.seasons[0] if franchise.seasons else None)
        )
        art_dir = (
            (self.config_root / "artwork" / franchise.id / "seasons" / season_id)
            if season_id
            else (self.config_root / "artwork" / franchise.id)
        )
        art_dir.mkdir(parents=True, exist_ok=True)
        slug = _slugify(franchise.primary_title)
        if target_season and season_id:
            if target_season.kind == "season" and target_season.season_number > 1:
                slug = f"{slug}-s{target_season.season_number}"
            elif target_season.kind != "season":
                slug = f"{slug}-{target_season.kind}"

        all_poster_urls = list(dict.fromkeys([u for u in ([poster_url] + list(poster_urls or [])) if u]))
        all_logo_urls = list(dict.fromkeys([u for u in ([logo_url] + list(logo_urls or [])) if u]))
        total_steps = max(1, len(all_poster_urls) + len(all_logo_urls))
        done_steps = 0

        async def _fetch_bytes(client: httpx.AsyncClient, url: str) -> bytes:
            resp = await self._request_with_retry(client, "GET", url)
            resp.raise_for_status()
            return resp.content

        async def _run(client: httpx.AsyncClient) -> None:
            nonlocal done_steps
            for idx, p_url in enumerate(all_poster_urls):
                if progress_callback:
                    progress_callback(done_steps, total_steps, f"Downloading poster {idx + 1}/{len(all_poster_urls)}")
                raw_bg = await _fetch_bytes(client, p_url)
                out_name = "poster.jpg" if idx == 0 else f"poster_{idx + 1}.jpg"
                out_path = art_dir / out_name
                await asyncio.to_thread(_encode_jpeg, raw_bg, out_path)
                if settings.save_fetched_art_to_cd_folder and target_season:
                    cd_name = f"{slug}.jpg" if idx == 0 else f"{slug}_{idx + 1}.jpg"
                    self._try_additive_cd_write(
                        Path(target_season.container_dir),
                        cd_name,
                        out_path.read_bytes(),
                        warnings,
                    )
                done_steps += 1
                if progress_callback:
                    progress_callback(done_steps, total_steps, f"Saved poster {idx + 1}/{len(all_poster_urls)}")

            for idx, l_url in enumerate(all_logo_urls):
                if progress_callback:
                    progress_callback(done_steps, total_steps, f"Downloading logo {idx + 1}/{len(all_logo_urls)}")
                raw_logo = await _fetch_bytes(client, l_url)
                out_name = "logo.png" if idx == 0 else f"logo_{idx + 1}.png"
                out_path = art_dir / out_name
                await asyncio.to_thread(_encode_png, raw_logo, out_path)
                if settings.save_fetched_art_to_cd_folder and target_season:
                    cd_name = f"{slug}.png" if idx == 0 else f"{slug}_{idx + 1}.png"
                    self._try_additive_cd_write(
                        Path(target_season.container_dir),
                        cd_name,
                        out_path.read_bytes(),
                        warnings,
                    )
                done_steps += 1
                if progress_callback:
                    progress_callback(done_steps, total_steps, f"Saved logo {idx + 1}/{len(all_logo_urls)}")

        if self._injected_client is not None:
            await _run(self._injected_client)
        else:
            async with self._get_client() as client:
                await _run(client)

        meta = {
            "provider": provider,
            "season_id": season_id,
            "poster_url": all_poster_urls[0] if all_poster_urls else None,
            "poster_urls": all_poster_urls,
            "logo_url": all_logo_urls[0] if all_logo_urls else None,
            "logo_urls": all_logo_urls,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        (art_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

        local_bg = target_season.artwork.background_jpg if target_season and target_season.artwork.source == "local_cd" else None
        local_logo = target_season.artwork.logo_png if target_season and target_season.artwork.source == "local_cd" else None
        info = resolve_franchise_artwork(
            franchise.id,
            local_bg,
            local_logo,
            self.config_root,
            season_id=season_id,
        )
        return (info, warnings)

    def _try_additive_cd_write(
        self,
        season_dir: Path,
        desired_filename: str,
        payload: bytes,
        warnings: list[str],
    ) -> None:
        try:
            allowed_roots = (
                self._anime_roots_provider()
                if self._anime_roots_provider is not None
                else [self.anime_root]
            )
            target = resolve_non_destructive_cd_target_any(allowed_roots, season_dir, desired_filename)
            if target is not None and not target.exists():
                target.write_bytes(payload)
        except OSError as exc:
            warnings.append(f"Skipped cd/ write-back (library read-only or inaccessible): {exc}")

    def start_select_job(
        self,
        franchise: AnimeFranchise,
        settings: AppSettings,
        poster_url: str | None = None,
        logo_url: str | None = None,
        provider: str = "fanart",
        season_id: str | None = None,
        poster_urls: list[str] | None = None,
        logo_urls: list[str] | None = None,
        on_library_refresh: Callable[[], object] | None = None,
    ) -> BulkFetchStatus:
        all_p = list(dict.fromkeys([u for u in ([poster_url] + list(poster_urls or [])) if u]))
        all_l = list(dict.fromkeys([u for u in ([logo_url] + list(logo_urls or [])) if u]))
        total = max(1, len(all_p) + len(all_l))
        season_obj = next((s for s in franchise.seasons if s.id == season_id), None) if season_id else None
        title = season_obj.folder_name if season_obj else franchise.primary_title

        job_id = f"artjob_{uuid.uuid4().hex[:8]}"
        status = BulkFetchStatus(
            job_id=job_id,
            job_kind="select",
            status="running",
            total=total,
            completed=0,
            current_anime=title,
            current_franchise_id=franchise.id,
            current_season_id=season_id,
            active_franchise_ids=[franchise.id],
            stage="Starting artwork download...",
        )
        self.bulk_jobs[job_id] = status
        task = asyncio.create_task(
            self._run_select_job(
                job_id=job_id,
                franchise=franchise,
                settings=settings,
                poster_url=poster_url,
                logo_url=logo_url,
                poster_urls=poster_urls,
                logo_urls=logo_urls,
                season_id=season_id,
                provider=provider,
                on_library_refresh=on_library_refresh,
            )
        )
        self._job_tasks[job_id] = task
        return status

    async def _run_select_job(
        self,
        job_id: str,
        franchise: AnimeFranchise,
        settings: AppSettings,
        poster_url: str | None,
        logo_url: str | None,
        poster_urls: list[str] | None,
        logo_urls: list[str] | None,
        season_id: str | None,
        provider: str,
        on_library_refresh: Callable[[], object] | None = None,
    ) -> None:
        job = self.bulk_jobs[job_id]
        try:
            if job_id in self._cancelled_jobs:
                raise asyncio.CancelledError

            def _on_prog(done: int, total: int, stage_msg: str) -> None:
                if job_id in self._cancelled_jobs:
                    raise asyncio.CancelledError
                job.completed = done
                job.total = max(1, total)
                job.stage = stage_msg

            _, warnings = await self.download_and_save_artwork(
                franchise=franchise,
                settings=settings,
                poster_url=poster_url,
                logo_url=logo_url,
                poster_urls=poster_urls,
                logo_urls=logo_urls,
                season_id=season_id,
                provider=provider,
                progress_callback=_on_prog,
            )
            if job_id in self._cancelled_jobs:
                raise asyncio.CancelledError
            job.warnings.extend(warnings)
            job.stage = "Updating library..."
            await self._refresh_library(on_library_refresh)
            job.completed = job.total
            job.succeeded = 1
            job.stage = "Done"
            job.status = "completed"
        except asyncio.CancelledError:
            job.status = "cancelled"
            job.stage = f"Cancelled ({job.completed}/{job.total})"
            if job.completed > 0:
                await self._refresh_library_after_cancel(on_library_refresh)
        except Exception as exc:
            job.failed = 1
            job.errors.append(_redact_secrets(f"{job.current_anime or franchise.primary_title}: {exc}", settings))
            job.status = "failed"
        finally:
            job.current_anime = None
            job.current_franchise_id = None
            job.current_season_id = None
            job.active_franchise_ids = []
            self._job_tasks.pop(job_id, None)
            self._cancelled_jobs.discard(job_id)

    def start_bulk_fetch(
        self,
        library: LibraryIndex,
        settings: AppSettings,
        on_library_refresh: Callable[[], object] | None = None,
    ) -> str:
        job_id = f"artjob_{uuid.uuid4().hex[:8]}"
        tasks: list[tuple[AnimeFranchise, str | None]] = []
        for f in library.franchises:
            if not (f.has_poster and f.has_logo):
                tasks.append((f, None))
            if settings.per_season_artwork and len(f.seasons) > 1:
                for s in f.seasons:
                    if s.is_empty:
                        continue
                    if s.artwork.inherited or not s.artwork.background_jpg:
                        tasks.append((f, s.id))
        status = BulkFetchStatus(
            job_id=job_id,
            job_kind="bulk",
            status="running",
            total=len(tasks),
            stage="Starting bulk artwork fetch...",
        )
        self.bulk_jobs[job_id] = status
        task = asyncio.create_task(self._run_bulk_job(job_id, tasks, settings, on_library_refresh=on_library_refresh))
        self._job_tasks[job_id] = task
        return job_id

    async def _run_bulk_job(
        self,
        job_id: str,
        targets: list[tuple[AnimeFranchise, str | None]],
        settings: AppSettings,
        on_library_refresh: Callable[[], object] | None = None,
    ) -> None:
        job = self.bulk_jobs[job_id]
        try:
            for idx, (franchise, season_id) in enumerate(targets, start=1):
                if job_id in self._cancelled_jobs:
                    raise asyncio.CancelledError
                season_obj = next((s for s in franchise.seasons if s.id == season_id), None) if season_id else None
                job.current_anime = season_obj.folder_name if season_obj else franchise.primary_title
                job.current_franchise_id = franchise.id
                job.current_season_id = season_id
                job.active_franchise_ids = [franchise.id]
                job.stage = f"Searching {job.current_anime}"
                try:
                    cands = await self.get_candidates(franchise, settings, season_id=season_id)
                    if job_id in self._cancelled_jobs:
                        raise asyncio.CancelledError
                    if season_id and season_obj:
                        best_poster = cands.posters[0] if cands.posters else None
                        best_logo = cands.logos[0] if (not season_obj.artwork.logo_png and cands.logos) else None
                    else:
                        best_poster = cands.posters[0] if (not franchise.has_poster and cands.posters) else None
                        best_logo = cands.logos[0] if (not franchise.has_logo and cands.logos) else None
                    if best_poster or best_logo:
                        provider = (best_logo or best_poster).provider  # type: ignore[union-attr]
                        job.stage = f"Downloading {job.current_anime}"
                        _, warnings = await self.download_and_save_artwork(
                            franchise=franchise,
                            settings=settings,
                            poster_url=best_poster.url if best_poster else None,
                            logo_url=best_logo.url if best_logo else None,
                            provider=provider,
                            season_id=season_id,
                        )
                        job.warnings.extend(warnings)
                        job.succeeded += 1
                    else:
                        job.failed += 1
                        job.errors.append(f"No matching artwork found for {job.current_anime}")
                    job.completed += 1
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    job.failed += 1
                    job.errors.append(_redact_secrets(f"{job.current_anime}: {exc}", settings))
                    job.completed += 1
                if on_library_refresh is not None and (idx % 5 == 0 or idx == len(targets)):
                    await self._refresh_library(on_library_refresh)
                await asyncio.sleep(0.35)
            if job_id in self._cancelled_jobs:
                raise asyncio.CancelledError
            job.current_anime = None
            job.current_franchise_id = None
            job.current_season_id = None
            job.active_franchise_ids = []
            job.stage = "Done"
            job.status = "completed"
        except asyncio.CancelledError:
            job.current_anime = None
            job.current_franchise_id = None
            job.current_season_id = None
            job.active_franchise_ids = []
            job.status = "cancelled"
            job.stage = f"Cancelled ({job.completed}/{job.total})"
            if job.succeeded > 0:
                await self._refresh_library_after_cancel(on_library_refresh)
        except Exception as exc:
            job.current_anime = None
            job.current_franchise_id = None
            job.current_season_id = None
            job.active_franchise_ids = []
            job.status = "failed"
            job.errors.append(_redact_secrets(str(exc), settings))
        finally:
            self._job_tasks.pop(job_id, None)
            self._cancelled_jobs.discard(job_id)
