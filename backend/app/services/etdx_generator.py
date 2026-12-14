from __future__ import annotations

import io
import json
import secrets
import string
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw

from app.db.store import AppSettings
from app.models.cover import ColorPair, CoverConfig, PhotoLayer, TextLayer
from app.models.library import AnimeFranchise, LibraryIndex
from app.models.planner import PlannedDisc
from app.services.color_extractor import extract_colors_from_image
from app.services.dxp_generator import sanitize_windows_filename

_ID_ALPHABET = string.ascii_letters + string.digits


def _rand_id(length: int = 10) -> str:
    return "".join(secrets.choice(_ID_ALPHABET) for _ in range(length))


def _image_dims(path: str | None, fallback: tuple[int, int]) -> list[int]:
    if path and Path(path).is_file():
        try:
            with Image.open(path) as img:
                return [int(img.width), int(img.height)]
        except Exception:
            pass
    return [fallback[0], fallback[1]]


def _resolve_franchise_art(franchise: AnimeFranchise) -> tuple[str | None, str | None]:
    bg: str | None = None
    logo: str | None = None
    for season in franchise.seasons:
        if not bg and season.artwork.background_jpg:
            bg = season.artwork.background_jpg
        if not logo and season.artwork.logo_png:
            logo = season.artwork.logo_png
        if bg and logo:
            break
    return (bg, logo)


def _extract_franchise_colors(bg_path: str | None, logo_path: str | None) -> ColorPair:
    if logo_path and Path(logo_path).is_file():
        return extract_colors_from_image(logo_path, is_logo=True)
    if bg_path and Path(bg_path).is_file():
        return extract_colors_from_image(bg_path, is_logo=False)
    return ColorPair(
        fill_rgba=[255, 255, 255, 255],
        outline_rgba=[20, 20, 24, 255],
        swatches=[[255, 255, 255, 255], [20, 20, 24, 255]],
    )


def _make_placeholder_poster_bytes(title: str, size: tuple[int, int] = (1000, 1426)) -> bytes:
    """Create a dark slate gradient JPEG placeholder when no poster exists."""
    w, h = size
    img = Image.new("RGB", (w, h), (22, 27, 38))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        shade = int(18 + (y / h) * 24)
        draw.line([(0, y), (w, y)], fill=(shade, shade + 6, shade + 18))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    return buf.getvalue()


def _make_collage_bytes(bg_paths: list[str | None], out_size: int = 1701) -> bytes:
    """Composite up to 4 anime posters into a 1701x1701 grid collage JPEG."""
    canvas = Image.new("RGB", (out_size, out_size), (18, 22, 30))
    count = max(1, len(bg_paths))
    cols = 2
    rows = (count + 1) // 2
    cell_w = out_size // cols
    cell_h = out_size // rows

    for idx, p in enumerate(bg_paths[: cols * rows]):
        r, c = divmod(idx, cols)
        x0, y0 = c * cell_w, r * cell_h
        if p and Path(p).is_file():
            try:
                with Image.open(p) as src:
                    rgb = src.convert("RGB")
                    scale = max(cell_w / rgb.width, cell_h / rgb.height)
                    nw, nh = max(1, int(rgb.width * scale)), max(1, int(rgb.height * scale))
                    resized = rgb.resize((nw, nh), Image.Resampling.LANCZOS)
                    left = (nw - cell_w) // 2
                    top = (nh - cell_h) // 2
                    cropped = resized.crop((left, top, left + cell_w, top + cell_h))
                    canvas.paste(cropped, (x0, y0))
                    continue
            except Exception:
                pass
        tile = Image.new("RGB", (cell_w, cell_h), (28 + idx * 12, 34 + idx * 10, 48 + idx * 14))
        canvas.paste(tile, (x0, y0))

    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def build_default_cover_config(
    disc: PlannedDisc,
    library: LibraryIndex,
    settings: AppSettings,
    template_override: str | None = None,
) -> CoverConfig:
    """Build default CoverConfig (`DL_001`, `DL_007`, or `DL_COLLAGE`) for a planned disc."""
    franchise_map = {f.id: f for f in library.franchises}
    fids = [fid for fid in disc.distinct_franchises if fid in franchise_map]
    if not fids and library.franchises:
        fids = [library.franchises[0].id]

    if template_override in {"DL_001", "DL_007", "DL_COLLAGE"}:
        template_id = template_override
    elif len(fids) == 2:
        template_id = "DL_007"
    elif len(fids) > 2:
        template_id = "DL_COLLAGE"
    else:
        template_id = "DL_001"

    photos: list[PhotoLayer] = []
    messages: list[TextLayer] = []
    swatches_by_side: dict[str, list[list[int]]] = {}

    if template_id == "DL_007" and len(fids) >= 2:
        left_fid, right_fid = fids[0], fids[1]
        left_f, right_f = franchise_map[left_fid], franchise_map[right_fid]

        for side_idx, (side_name, fid, fr, frame_idx, bg_x, logo_center, msg_center) in enumerate(
            [
                ("left", left_fid, left_f, 1, -410.0, [-340.0, 260.0], [-285.0, 550.0]),
                ("right", right_fid, right_f, 2, 435.0, [300.0, -560.0], [285.0, -355.0]),
            ]
        ):
            bg_path, logo_path = _resolve_franchise_art(fr)
            bg_dims = _image_dims(bg_path, (1000, 1426))
            bg_scale = round(max(891.0 / bg_dims[0], 1776.0 / bg_dims[1]), 6)
            photos.append(
                PhotoLayer(
                    slot_id=f"bg_{side_name}",
                    role="background",
                    side=side_name,  # type: ignore[arg-type]
                    franchise_id=fid,
                    image_path=bg_path or "",
                    filename=Path(bg_path).name if bg_path else f"{fid}_poster.jpg",
                    originalsize=bg_dims,
                    center=[bg_x, 0.0],
                    scale=bg_scale,
                    zindex=100,
                    frame_index=frame_idx,
                )
            )

            colors = _extract_franchise_colors(bg_path, logo_path)
            swatches_by_side[side_name] = colors.swatches

            if logo_path and Path(logo_path).is_file():
                logo_dims = _image_dims(logo_path, (800, 310))
                logo_scale = round(min(0.85, 620.0 / max(1, logo_dims[0])), 6)
                photos.append(
                    PhotoLayer(
                        slot_id=f"logo_{side_name}",
                        role="logo",
                        side=side_name,  # type: ignore[arg-type]
                        franchise_id=fid,
                        image_path=logo_path,
                        filename=Path(logo_path).name,
                        originalsize=logo_dims,
                        center=logo_center,
                        scale=logo_scale,
                        zindex=1000 + side_idx,
                    )
                )
            else:
                # Stylized text fallback when PNG logo is absent
                messages.append(
                    TextLayer(
                        layer_id=f"title_{side_name}",
                        side=side_name,  # type: ignore[arg-type]
                        franchise_id=fid,
                        content=fr.primary_title,
                        font_name=settings.default_font,
                        font_size=22.0,
                        color=colors.fill_rgba,
                        bold=True,
                        outline=True,
                        outline_color=colors.outline_rgba,
                        center=[logo_center[0], logo_center[1]],
                        zindex=1002 + side_idx,
                    )
                )

            label = disc.suggested_label_text.get(fid)
            if label:
                messages.append(
                    TextLayer(
                        layer_id=f"label_{side_name}",
                        side=side_name,  # type: ignore[arg-type]
                        franchise_id=fid,
                        content=label,
                        font_name=settings.default_font,
                        font_size=20.0,
                        color=colors.fill_rgba,
                        bold=True,
                        outline=True,
                        outline_color=colors.outline_rgba,
                        center=msg_center,
                        zindex=1004 + side_idx,
                    )
                )

        return CoverConfig(
            disc_index=disc.disc_index,
            template_id="DL_007",
            featured_franchise_ids=[left_fid, right_fid],
            photos=photos,
            messages=messages,
            swatches_by_side=swatches_by_side,
        )

    if template_id == "DL_COLLAGE" and len(fids) > 2:
        featured = fids[:4]
        collage_paths: list[str] = []
        for fid in featured:
            bg, _ = _resolve_franchise_art(franchise_map[fid])
            if bg:
                collage_paths.append(bg)
        photos.append(
            PhotoLayer(
                slot_id="bg_collage",
                role="background",
                side="multi",
                franchise_id=featured[0],
                image_path="__COLLAGE__:" + "|".join(collage_paths),
                filename="collage_bg.jpg",
                originalsize=[1701, 1701],
                center=[0.0, 0.0],
                scale=1.0,
                zindex=1000,
            )
        )
        logo_positions = [
            [-430.0, -430.0],
            [430.0, -430.0],
            [-430.0, 430.0],
            [430.0, 430.0],
        ]
        for idx, fid in enumerate(featured):
            fr = franchise_map[fid]
            bg_path, logo_path = _resolve_franchise_art(fr)
            colors = _extract_franchise_colors(bg_path, logo_path)
            swatches_by_side[fid] = colors.swatches
            pos = logo_positions[idx]
            if logo_path and Path(logo_path).is_file():
                logo_dims = _image_dims(logo_path, (800, 310))
                logo_scale = round(min(0.65, 520.0 / max(1, logo_dims[0])), 6)
                photos.append(
                    PhotoLayer(
                        slot_id=f"logo_{idx}",
                        role="logo",
                        side="multi",
                        franchise_id=fid,
                        image_path=logo_path,
                        filename=Path(logo_path).name,
                        originalsize=logo_dims,
                        center=pos,
                        scale=logo_scale,
                        zindex=1001 + idx,
                    )
                )
            else:
                messages.append(
                    TextLayer(
                        layer_id=f"title_{idx}",
                        side="full",
                        franchise_id=fid,
                        content=fr.primary_title,
                        font_name=settings.default_font,
                        font_size=18.0,
                        color=colors.fill_rgba,
                        bold=True,
                        outline=True,
                        outline_color=colors.outline_rgba,
                        center=pos,
                        zindex=1005 + idx,
                    )
                )
        return CoverConfig(
            disc_index=disc.disc_index,
            template_id="DL_COLLAGE",
            featured_franchise_ids=featured,
            photos=photos,
            messages=messages,
            swatches_by_side=swatches_by_side,
        )

    # Default single-anime DL_001
    fid = fids[0]
    fr = franchise_map[fid]
    bg_path, logo_path = _resolve_franchise_art(fr)
    bg_dims = _image_dims(bg_path, (1000, 1426))
    bg_scale = round(max(1701.0 / bg_dims[0], 1701.0 / bg_dims[1]), 6)

    photos.append(
        PhotoLayer(
            slot_id="bg_full",
            role="background",
            side="full",
            franchise_id=fid,
            image_path=bg_path or "",
            filename=Path(bg_path).name if bg_path else f"{fid}_poster.jpg",
            originalsize=bg_dims,
            center=[0.0, 0.0],
            scale=bg_scale,
            zindex=1000,
        )
    )

    colors = _extract_franchise_colors(bg_path, logo_path)
    swatches_by_side["full"] = colors.swatches

    if logo_path and Path(logo_path).is_file():
        logo_dims = _image_dims(logo_path, (800, 310))
        logo_scale = round(min(1.0, 820.0 / max(1, logo_dims[0])), 6)
        photos.append(
            PhotoLayer(
                slot_id="logo_full",
                role="logo",
                side="full",
                franchise_id=fid,
                image_path=logo_path,
                filename=Path(logo_path).name,
                originalsize=logo_dims,
                center=[0.0, -470.0],
                scale=logo_scale,
                zindex=1001,
            )
        )
    else:
        messages.append(
            TextLayer(
                layer_id="title_full",
                side="full",
                franchise_id=fid,
                content=fr.primary_title,
                font_name=settings.default_font,
                font_size=26.0,
                color=colors.fill_rgba,
                bold=True,
                outline=True,
                outline_color=colors.outline_rgba,
                center=[0.0, -470.0],
                zindex=1001,
            )
        )

    label = disc.suggested_label_text.get(fid)
    if label:
        messages.append(
            TextLayer(
                layer_id="label_full",
                side="full",
                franchise_id=fid,
                content=label,
                font_name=settings.default_font,
                font_size=20.0,
                color=colors.fill_rgba,
                bold=True,
                outline=True,
                outline_color=colors.outline_rgba,
                center=[540.0, -140.0],
                zindex=1002,
            )
        )

    return CoverConfig(
        disc_index=disc.disc_index,
        template_id="DL_001",
        featured_franchise_ids=[fid],
        photos=photos,
        messages=messages,
        swatches_by_side=swatches_by_side,
    )


def _master_template_dict(epson_tpl_id: str) -> dict:
    base_bg_data = {
        "backgroundImage": "",
        "backgroundPattern": {
            "type": "C",
            "size": "L",
            "patternColor": [255, 255, 255, 255],
            "patternName": "",
            "layout": "T",
            "angle": 0.0,
            "scale": 1.0,
            "density": 50,
        },
    }
    verge = {
        "borderType": "BL",
        "isEquablePhotoSize": True,
        "defaultWidth": 42,
        "maxWidth": 162,
        "width": 42,
    }
    paper = {
        "paperSizeId": "DL",
        "size": [1701, 1701],
        "orientation": 0,
        "topleft": [0, 0],
        "defaultAddTextFontSize": 15.0,
        "backgroundData": base_bg_data,
        "vergeData": verge,
        "imageFrames": [],
        "cliparts": [],
        "messages": [],
    }
    if epson_tpl_id == "DL_007":
        paper["imageFrames"] = [
            {
                "topleft": [-36, -36],
                "size": [891, 1776],
                "defaultTopleft": [-36, -36],
                "defaultSize": [891, 1776],
                "imagePositionXIndexList": [],
                "imagePositionYIndexList": [],
                "angle": 0.0,
                "fitting": "fill",
                "index": 1,
            },
            {
                "topleft": [850, -36],
                "size": [891, 1776],
                "defaultTopleft": [850, -36],
                "defaultSize": [891, 1776],
                "imagePositionXIndexList": [],
                "imagePositionYIndexList": [],
                "angle": 0.0,
                "fitting": "fill",
                "index": 2,
            },
        ]
        paper["sender"] = {}

    return {
        "id": epson_tpl_id,
        "version": 3,
        "thumbnail": f"{epson_tpl_id}.png",
        "update": True,
        "function": "DL",
        "borderType": 1,
        "paperSizeList": [paper],
    }


def _project_info_dict() -> dict:
    return {
        "appVersion": "4.0.4.0",
        "editInfo": {
            "pageEditInfo": {
                "canAddPage": True,
                "canCopyPage": True,
                "canRemovePage": True,
            }
        },
        "formatInfo": {"saveFormat": 0},
    }


def generate_etdx_bytes(cover: CoverConfig) -> bytes:
    """Serialize a `CoverConfig` into a valid Epson Photo+ 4.0.4.0 `.etdx` DEFLATE ZIP archive."""
    epson_tpl_id = "DL_007" if cover.template_id == "DL_007" else "DL_001"
    page_id = _rand_id(10)

    photo_entries: list[dict] = []
    embedded_assets: list[tuple[str, bytes]] = []

    for photo in cover.photos:
        asset_id = _rand_id(10)
        filename = photo.filename or (
            "background.jpg" if photo.role == "background" else "logo.png"
        )
        raw_bytes: bytes | None = None

        if photo.image_path.startswith("__COLLAGE__:"):
            paths = [p for p in photo.image_path[len("__COLLAGE__:") :].split("|") if p]
            raw_bytes = _make_collage_bytes(paths, out_size=1701)
            filename = "collage_bg.jpg"
        elif photo.image_path and Path(photo.image_path).is_file():
            raw_bytes = Path(photo.image_path).read_bytes()
        elif photo.role == "background":
            raw_bytes = _make_placeholder_poster_bytes(photo.franchise_id)
            filename = f"{photo.franchise_id}_poster.jpg"

        if raw_bytes is None:
            continue

        zip_asset_path = f"{page_id}/{asset_id}/{filename}"
        embedded_assets.append((zip_asset_path, raw_bytes))

        w, h = photo.originalsize
        entry: dict = {
            "imagepath": f"{asset_id}\\{filename}",
            "originalsize": [w, h],
            "center": [float(photo.center[0]), float(photo.center[1])],
            "scale": float(photo.scale),
            "crop": {} if photo.frame_index is not None else {"type": 1, "rect": [0, 0, max(1, w - 1), max(1, h - 1)]},
            "apfInfo": {"mode": "standard", "level": 5},
            "workSpaceNumber": 1,
            "zindex": int(photo.zindex),
        }
        if photo.frame_index is not None:
            entry["frameIndex"] = int(photo.frame_index)
        photo_entries.append(entry)

    msg_entries = [
        {
            "content": msg.content,
            "type": "textframe",
            "size": [int(msg.size[0]), int(msg.size[1])],
            "fontInfo": {
                "fontName": msg.font_name,
                "size": float(msg.font_size),
                "color": [int(c) for c in msg.color],
                "bold": bool(msg.bold),
                "outline": bool(msg.outline),
                "outlineColor": [int(c) for c in msg.outline_color],
            },
            "center": [float(msg.center[0]), float(msg.center[1])],
            "scale": float(msg.scale),
            "horizontalAlignment": "center",
            "verticalAlignment": "center",
            "workSpaceNumber": 1,
            "zindex": int(msg.zindex),
        }
        for msg in cover.messages
        if msg.content.strip()
    ]

    edited_frames = []
    paper_frames = []
    if epson_tpl_id == "DL_007":
        edited_frames = [
            {
                "topleft": [-36.0, -36.0],
                "size": [891, 1776],
                "fitting": "fill",
                "index": 1,
                "imagePositionXIndexList": [1, 2],
                "imagePositionYIndexList": [1],
                "workSpaceNumber": 1,
            },
            {
                "topleft": [850.0, -36.0],
                "size": [891, 1776],
                "fitting": "fill",
                "index": 2,
                "imagePositionXIndexList": [1, 2],
                "imagePositionYIndexList": [2],
                "workSpaceNumber": 1,
            },
        ]
        paper_frames = [
            {
                "topleft": [-36.0, -36.0],
                "size": [891, 1776],
                "fitting": "fill",
                "index": 1,
                "imagePositionXIndexList": [],
                "imagePositionYIndexList": [],
                "workSpaceNumber": 1,
            },
            {
                "topleft": [850.0, -36.0],
                "size": [891, 1776],
                "fitting": "fill",
                "index": 2,
                "imagePositionXIndexList": [],
                "imagePositionYIndexList": [],
                "workSpaceNumber": 1,
            },
        ]

    bg_data = {
        "backgroundImage": "",
        "backgroundPattern": {
            "type": "C",
            "size": "L",
            "patternColor": [255, 255, 255, 255],
            "patternName": "",
            "layout": "T",
            "scale": 1.0,
            "density": 50,
        },
    }
    verge_data = {"borderType": "BL", "defaultWidth": 42, "maxWidth": 162, "width": 42}

    edited_paper_size: dict = {
        "paperSizeId": "DL",
        "size": [1701, 1701],
        "topleft": [0, 0],
        "defaultAddTextFontSize": 15.0,
        "backgroundData": bg_data,
        "vergeData": verge_data,
        "imageFrames": edited_frames,
        "photos": photo_entries,
        "cliparts": [],
        "messages": msg_entries,
        "workData": {"maxWorkSpaceCount": 1},
    }
    paper_size_item: dict = {
        "paperSizeId": "DL",
        "size": [1701, 1701],
        "topleft": [0, 0],
        "defaultAddTextFontSize": 15.0,
        "backgroundData": bg_data,
        "vergeData": verge_data,
        "imageFrames": paper_frames,
        "cliparts": [],
        "messages": [],
        "workData": {"maxWorkSpaceCount": 1},
    }
    if epson_tpl_id == "DL_007":
        edited_paper_size["sender"] = {"show": True, "zindex": 1000}
        paper_size_item["sender"] = {"show": True}

    page_info = {
        "version": 3,
        "id": epson_tpl_id,
        "thumbnail": f"{epson_tpl_id}.png",
        "update": True,
        "function": "DL",
        "borderType": 1,
        "editedPaperSize": edited_paper_size,
        "paperSizeList": [paper_size_item],
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("page.json", json.dumps([page_id]))
        zf.writestr("projectInfo.json", json.dumps(_project_info_dict(), indent=2))
        zf.writestr("MasterTemplate/_info.json", json.dumps(_master_template_dict(epson_tpl_id), indent=2))
        zf.writestr(f"{page_id}/_info.json", json.dumps(page_info, separators=(",", ":")))
        for asset_zip_path, raw_bytes in embedded_assets:
            zf.writestr(asset_zip_path, raw_bytes)

    return buf.getvalue()


def build_etdx_filename(disc: PlannedDisc, total_discs: int, library: LibraryIndex) -> str:
    fmap = {f.id: f.primary_title for f in library.franchises}
    titles = [fmap.get(fid, fid) for fid in disc.distinct_franchises]
    if not titles:
        base = f"Disc {disc.disc_index} of {total_discs}"
    elif len(titles) == 1:
        label = disc.suggested_label_text.get(disc.distinct_franchises[0])
        suffix = f" ({label})" if label else ""
        base = f"{disc.disc_index} {titles[0]}{suffix}" if total_discs > 1 else f"{titles[0]}{suffix}"
    else:
        base = f"{disc.disc_index} {' '.join(titles[:2])}"
    return sanitize_windows_filename(base) + ".etdx"
