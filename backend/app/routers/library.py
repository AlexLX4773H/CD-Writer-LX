from __future__ import annotations

import io
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from PIL import Image

from app.deps import AppContainer, get_container
from app.models.library import ArtworkInfo, LibraryIndex

router = APIRouter(prefix="/api", tags=["library"])


@router.get("/library", response_model=LibraryIndex)
def get_library_index(container: AppContainer = Depends(get_container)) -> LibraryIndex:
    return container.get_library(force_scan=False)


@router.post("/library/scan", response_model=LibraryIndex)
def rescan_library(container: AppContainer = Depends(get_container)) -> LibraryIndex:
    return container.get_library(force_scan=True)


def _is_under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


@router.get("/media/art")
def serve_artwork_image(
    kind: Literal["bg", "logo"] = Query(...),
    franchise_id: str | None = Query(default=None),
    season_id: str | None = Query(default=None),
    variant_path: str | None = Query(default=None),
    thumb: bool = Query(default=False),
    container: AppContainer = Depends(get_container),
) -> Response:
    lib = container.get_library(force_scan=False)
    target_path_str: str | None = variant_path

    if not target_path_str:
        for fr in lib.franchises:
            if franchise_id and fr.id != franchise_id and not season_id:
                continue
            for s in fr.seasons:
                if season_id and s.id != season_id:
                    continue
                if franchise_id and fr.id != franchise_id:
                    continue
                candidate = s.artwork.background_jpg if kind == "bg" else s.artwork.logo_png
                if candidate:
                    target_path_str = candidate
                    break
            if target_path_str:
                break

    if not target_path_str:
        raise HTTPException(status_code=404, detail="Artwork not found")

    file_path = Path(target_path_str).resolve()
    allowed_roots = [
        *container.get_allowed_anime_roots(),
        container.config_root / "artwork",
        container.config_root / "custom_art",
    ]
    if not any(_is_under(file_path, root) for root in allowed_roots) or not file_path.is_file():
        raise HTTPException(status_code=403, detail="Artwork path outside allowed directories")

    if not thumb:
        media_type = "image/png" if kind == "logo" else "image/jpeg"
        return Response(content=file_path.read_bytes(), media_type=media_type)

    with Image.open(file_path) as img:
        max_dim = 400
        if kind == "logo":
            rgba = img.convert("RGBA")
            rgba.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgba.save(buf, format="PNG")
            return Response(content=buf.getvalue(), media_type="image/png")
        rgb = img.convert("RGB")
        rgb.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=85)
        return Response(content=buf.getvalue(), media_type="image/jpeg")


@router.post("/media/art/{franchise_id}", response_model=ArtworkInfo)
async def upload_custom_artwork(
    franchise_id: str,
    kind: Literal["bg", "logo"] = Form(...),
    season_id: str | None = Form(default=None),
    file: UploadFile = File(...),
    container: AppContainer = Depends(get_container),
) -> ArtworkInfo:
    lib = container.get_library(force_scan=False)
    franchise = next((f for f in lib.franchises if f.id == franchise_id), None)
    if franchise is None:
        raise HTTPException(status_code=404, detail="Franchise not found")

    raw = await file.read()
    custom_dir = (
        (container.config_root / "custom_art" / franchise_id / "seasons" / season_id)
        if season_id
        else (container.config_root / "custom_art" / franchise_id)
    )
    custom_dir.mkdir(parents=True, exist_ok=True)

    try:
        with Image.open(io.BytesIO(raw)) as img:
            if kind == "bg":
                img.convert("RGB").save(custom_dir / "poster.jpg", format="JPEG", quality=92)
            else:
                img.convert("RGBA").save(custom_dir / "logo.png", format="PNG")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid image upload: {exc}")

    refreshed = container.get_library(force_scan=True)
    updated_fr = next((f for f in refreshed.franchises if f.id == franchise_id), None)
    if updated_fr and updated_fr.seasons:
        if season_id:
            match_s = next((s for s in updated_fr.seasons if s.id == season_id), None)
            if match_s:
                return match_s.artwork
        return updated_fr.seasons[0].artwork
    return ArtworkInfo()
