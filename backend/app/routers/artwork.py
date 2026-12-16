from __future__ import annotations

import re

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.deps import AppContainer, get_container
from app.models.library import ArtworkInfo
from app.services.artwork_fetcher import (
    FANART_BASE_URL,
    TMDB_BASE_URL,
    ArtworkCandidatesResponse,
    BulkFetchStatus,
)

router = APIRouter(prefix="/api/artwork", tags=["artwork"])


class SelectArtworkRequest(BaseModel):
    poster_url: str | None = None
    logo_url: str | None = None
    poster_urls: list[str] = Field(default_factory=list)
    logo_urls: list[str] = Field(default_factory=list)
    season_id: str | None = None
    provider: str = "fanart"


class SelectArtworkResponse(BaseModel):
    artwork: ArtworkInfo
    warnings: list[str] = []


class TestConnectionRequest(BaseModel):
    provider: str
    api_key: str
    client_key: str = ""


@router.get("/candidates/{franchise_id}", response_model=ArtworkCandidatesResponse)
async def get_artwork_candidates(
    franchise_id: str,
    query: str | None = Query(default=None),
    tvdb_id: int | None = Query(default=None),
    tmdb_id: int | None = Query(default=None),
    season_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> ArtworkCandidatesResponse:
    lib = container.get_library(force_scan=False)
    franchise = next((f for f in lib.franchises if f.id == franchise_id), None)
    if franchise is None:
        raise HTTPException(status_code=404, detail="Franchise not found")
    settings = container.store.get_settings()
    return await container.fetcher.get_candidates(
        franchise=franchise,
        settings=settings,
        query_override=query,
        tvdb_override=tvdb_id,
        tmdb_override=tmdb_id,
        season_id=season_id,
    )


@router.post("/select/{franchise_id}", response_model=SelectArtworkResponse)
async def select_artwork(
    franchise_id: str,
    payload: SelectArtworkRequest,
    container: AppContainer = Depends(get_container),
) -> SelectArtworkResponse:
    lib = container.get_library(force_scan=False)
    franchise = next((f for f in lib.franchises if f.id == franchise_id), None)
    if franchise is None:
        raise HTTPException(status_code=404, detail="Franchise not found")
    if not payload.poster_url and not payload.logo_url and not payload.poster_urls and not payload.logo_urls:
        raise HTTPException(status_code=400, detail="Provide poster_url(s) and/or logo_url(s)")

    settings = container.store.get_settings()
    artwork, warnings = await container.fetcher.download_and_save_artwork(
        franchise=franchise,
        settings=settings,
        poster_url=payload.poster_url,
        logo_url=payload.logo_url,
        poster_urls=payload.poster_urls,
        logo_urls=payload.logo_urls,
        season_id=payload.season_id,
        provider=payload.provider,
    )
    container.get_library(force_scan=True)
    return SelectArtworkResponse(artwork=artwork, warnings=warnings)


@router.post("/select-job/{franchise_id}", response_model=BulkFetchStatus)
async def select_artwork_background(
    franchise_id: str,
    payload: SelectArtworkRequest,
    container: AppContainer = Depends(get_container),
) -> BulkFetchStatus:
    lib = container.get_library(force_scan=False)
    franchise = next((f for f in lib.franchises if f.id == franchise_id), None)
    if franchise is None:
        raise HTTPException(status_code=404, detail="Franchise not found")
    if not payload.poster_url and not payload.logo_url and not payload.poster_urls and not payload.logo_urls:
        raise HTTPException(status_code=400, detail="Provide poster_url(s) and/or logo_url(s)")

    settings = container.store.get_settings()
    return container.fetcher.start_select_job(
        franchise=franchise,
        settings=settings,
        poster_url=payload.poster_url,
        logo_url=payload.logo_url,
        poster_urls=payload.poster_urls,
        logo_urls=payload.logo_urls,
        season_id=payload.season_id,
        provider=payload.provider,
        on_library_refresh=lambda: container.get_library(force_scan=True),
    )


@router.post("/fetch-missing")
async def start_bulk_artwork_fetch(container: AppContainer = Depends(get_container)) -> dict[str, str]:
    lib = container.get_library(force_scan=False)
    settings = container.store.get_settings()
    job_id = container.fetcher.start_bulk_fetch(
        lib,
        settings,
        on_library_refresh=lambda: container.get_library(force_scan=True),
    )
    return {"job_id": job_id}


@router.get("/jobs", response_model=list[BulkFetchStatus])
def list_artwork_jobs(
    container: AppContainer = Depends(get_container),
) -> list[BulkFetchStatus]:
    return container.fetcher.list_jobs()


@router.get("/jobs/{job_id}", response_model=BulkFetchStatus)
def get_bulk_artwork_job(
    job_id: str,
    container: AppContainer = Depends(get_container),
) -> BulkFetchStatus:
    job = container.fetcher.bulk_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Bulk job not found")
    return job


@router.post("/jobs/{job_id}/cancel", response_model=BulkFetchStatus)
def cancel_artwork_job(
    job_id: str,
    container: AppContainer = Depends(get_container),
) -> BulkFetchStatus:
    job = container.fetcher.cancel_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Artwork job not found")
    return job


@router.post("/test-connection")
async def test_api_connection(payload: TestConnectionRequest) -> dict[str, object]:
    key = payload.api_key.strip()
    if not key:
        return {"ok": False, "message": "API key is empty"}
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            if payload.provider == "fanart":
                headers = {"api-key": key}
                if payload.client_key.strip():
                    headers["client-key"] = payload.client_key.strip()
                # Test against Attack on Titan TVDB ID (267440)
                resp = await client.get(f"{FANART_BASE_URL}/tv/267440", headers=headers)
                if resp.status_code == 200:
                    return {"ok": True, "message": "Fanart.tv API key verified!"}
                return {"ok": False, "message": f"Fanart.tv returned HTTP {resp.status_code}"}
            if payload.provider == "tmdb":
                resp = await client.get(f"{TMDB_BASE_URL}/configuration", params={"api_key": key})
                if resp.status_code == 200:
                    return {"ok": True, "message": "TMDB API key verified!"}
                return {"ok": False, "message": f"TMDB returned HTTP {resp.status_code}"}
            return {"ok": False, "message": f"Unknown provider: {payload.provider}"}
        except Exception as exc:
            safe_msg = re.sub(r"(?i)(api[_-]?key|client[_-]?key)=([^\s&'\"<>]+)", r"\1=[REDACTED]", str(exc)).replace(key, "[REDACTED]")
            return {"ok": False, "message": f"Connection error: {safe_msg}"}
