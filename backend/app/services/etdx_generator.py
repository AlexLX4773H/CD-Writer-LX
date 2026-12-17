from __future__ import annotations

import io
import json
import re
import secrets
import string
import zipfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

from app.db.store import AppSettings
from app.models.cover import ColorPair, CoverConfig, PhotoLayer, PrintMediaPreset, TextLayer
from app.models.library import AnimeFranchise, LibraryIndex
from app.models.planner import PlannedDisc
from app.services.color_extractor import extract_colors_from_image
from app.services.disc_naming import (
    DEFAULT_DISC_FILENAME_STEM_LIMIT,
    build_disc_stem,
    sanitize_windows_filename,
)

_ID_ALPHABET = string.ascii_letters + string.digits
BD_BADGE_TOKEN = "__BD_BADGE__"
SD_BADGE_TOKEN = "__SD_BADGE__"
UNCENSORED_U_COLOR = [245, 153, 185, 255]
UNCENSORED_U_OUTLINE = [0, 0, 0, 255]


def get_bd_badge_path() -> Path | None:
    """Resolve bundled Blu-ray badge PNG inside app/assets or fallback docs/."""
    candidates = [
        Path(__file__).resolve().parents[1] / "assets" / "Blu-ray_Disc.svg.png",
        Path(__file__).resolve().parents[3] / "docs" / "Blu-ray_Disc.svg.png",
    ]
    return next((p for p in candidates if p.is_file()), None)


def get_sd_badge_path() -> Path | None:
    """Resolve bundled SD badge PNG inside app/assets or fallback docs/."""
    candidates = [
        Path(__file__).resolve().parents[1] / "assets" / "sd-icon.png",
        Path(__file__).resolve().parents[3] / "docs" / "sd-icon.png",
    ]
    return next((p for p in candidates if p.is_file()), None)


def _append_disc_overlays(
    photos: list[PhotoLayer],
    messages: list[TextLayer],
    is_bd: bool,
    is_uncensored: bool,
) -> None:
    if is_bd:
        bd_path = get_bd_badge_path()
        photos.append(
            PhotoLayer(
                slot_id="bd_badge",
                role="badge",
                side="full",
                franchise_id="",
                image_path=BD_BADGE_TOKEN,
                filename="Blu-ray_Disc.svg.png",
                originalsize=_image_dims(str(bd_path) if bd_path else None, (2560, 1373)),
                center=[0.0, 250.0],
                scale=0.111,
                zindex=1004,
            )
        )
    if is_uncensored:
        messages.append(
            TextLayer(
                layer_id="uncensored_u",
                side="full",
                franchise_id=None,
                content="U",
                font_name="Pristina",
                font_size=30.0,
                color=list(UNCENSORED_U_COLOR),
                bold=True,
                outline=True,
                outline_color=list(UNCENSORED_U_OUTLINE),
                center=[531.39, 0.0],
                size=[212, 212],
                scale=1.0,
                zindex=1005,
            )
        )


def _rand_id(length: int = 10) -> str:
    return "".join(secrets.choice(_ID_ALPHABET) for _ in range(length))


def _image_dims(path: str | None, fallback: tuple[int, int]) -> list[int]:
    if path and Path(path).is_file():
        try:
            with Image.open(path) as img:
                w, h = int(img.width), int(img.height)
                if img.getexif().get(274) in (5, 6, 7, 8):
                    return [h, w]
                return [w, h]
        except Exception:
            pass
    return [fallback[0], fallback[1]]


def _resolve_franchise_art(
    franchise: AnimeFranchise,
    preferred_season_ids: list[str] | None = None,
) -> tuple[str | None, str | None]:
    bg: str | None = None
    logo: str | None = None
    ordered_seasons = franchise.seasons
    if preferred_season_ids:
        pref_set = set(preferred_season_ids)
        ordered_seasons = [s for s in franchise.seasons if s.id in pref_set] + [
            s for s in franchise.seasons if s.id not in pref_set
        ]
    for season in ordered_seasons:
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
    img.save(buf, format="JPEG", quality=88, dpi=(96, 96))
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
                    rgb = ImageOps.exif_transpose(src).convert("RGB")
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


def _resolve_default_print_preset(media_type: str, settings: AppSettings) -> PrintMediaPreset:
    presets = settings.print_presets or []
    if settings.default_print_preset_id:
        pinned = next((p for p in presets if p.id == settings.default_print_preset_id), None)
        if pinned is not None:
            return pinned
    matched = next((p for p in presets if p.media_type == media_type), None)
    if matched is not None:
        return matched
    if presets:
        return presets[0]
    return PrintMediaPreset(id="hp_dvd", name="Hp DVD", inner_mm=23.0, outer_mm=118.0, media_type="DVD")


def build_default_cover_config(
    disc: PlannedDisc,
    library: LibraryIndex,
    settings: AppSettings,
    template_override: str | None = None,
) -> CoverConfig:
    """Build default CoverConfig (`DL_001`, `DL_007`, or `DL_COLLAGE`) for a planned disc."""
    preset = _resolve_default_print_preset(disc.media_type, settings)
    franchise_map = {f.id: f for f in library.franchises}
    fids = [fid for fid in disc.distinct_franchises if fid in franchise_map]
    if not fids and library.franchises:
        fids = [library.franchises[0].id]

    season_uncensored_map = {
        s.id: s.is_uncensored for f in library.franchises for s in f.seasons
    }
    has_uncensored = bool(
        disc.has_uncensored
        or any(seg.is_uncensored or season_uncensored_map.get(seg.season_id, False) for seg in disc.segments)
        or (not disc.segments and any(franchise_map[fid].is_uncensored for fid in fids))
    )
    is_bd = disc.media_type == "BD"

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
            pref_sids = [seg.season_id for seg in disc.segments if seg.franchise_id == fid]
            bg_path, logo_path = _resolve_franchise_art(fr, pref_sids)
            bg_dims = _image_dims(bg_path, (1000, 1426))
            outer_px = preset.outer_mm * (1701.0 / 120.0)
            half_bleed_px = outer_px * 0.52
            bg_scale = round(max(half_bleed_px / max(1, bg_dims[0]), outer_px / max(1, bg_dims[1])), 6)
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

        _append_disc_overlays(photos, messages, is_bd=is_bd, is_uncensored=has_uncensored)
        return CoverConfig(
            disc_index=disc.disc_index,
            template_id="DL_007",
            print_preset_id=preset.id,
            inner_diameter_mm=preset.inner_mm,
            outer_diameter_mm=preset.outer_mm,
            featured_franchise_ids=[left_fid, right_fid],
            photos=photos,
            messages=messages,
            swatches_by_side=swatches_by_side,
        )

    if template_id == "DL_COLLAGE" and len(fids) > 2:
        featured = fids[:4]
        collage_paths: list[str] = []
        for fid in featured:
            pref_sids = [seg.season_id for seg in disc.segments if seg.franchise_id == fid]
            bg, _ = _resolve_franchise_art(franchise_map[fid], pref_sids)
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
                scale=round(preset.outer_mm / 120.0, 6),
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
            pref_sids = [seg.season_id for seg in disc.segments if seg.franchise_id == fid]
            bg_path, logo_path = _resolve_franchise_art(fr, pref_sids)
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
        _append_disc_overlays(photos, messages, is_bd=is_bd, is_uncensored=has_uncensored)
        return CoverConfig(
            disc_index=disc.disc_index,
            template_id="DL_COLLAGE",
            print_preset_id=preset.id,
            inner_diameter_mm=preset.inner_mm,
            outer_diameter_mm=preset.outer_mm,
            featured_franchise_ids=featured,
            photos=photos,
            messages=messages,
            swatches_by_side=swatches_by_side,
        )

    # Default single-anime DL_001
    fid = fids[0]
    fr = franchise_map[fid]
    pref_sids = [seg.season_id for seg in disc.segments if seg.franchise_id == fid]
    bg_path, logo_path = _resolve_franchise_art(fr, pref_sids)
    bg_dims = _image_dims(bg_path, (1000, 1426))
    outer_px = preset.outer_mm * (1701.0 / 120.0)
    bg_scale = round(max(outer_px / max(1, bg_dims[0]), outer_px / max(1, bg_dims[1])), 6)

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

    _append_disc_overlays(photos, messages, is_bd=is_bd, is_uncensored=has_uncensored)
    return CoverConfig(
        disc_index=disc.disc_index,
        template_id="DL_001",
        print_preset_id=preset.id,
        inner_diameter_mm=preset.inner_mm,
        outer_diameter_mm=preset.outer_mm,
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


def _safe_etdx_asset_filename(filename: str, ext: str, fallback_stem: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename).stem).strip("._-")
    if not stem:
        stem = fallback_stem
    return f"{stem[:64]}{ext}"


def _has_clean_96_dpi(src_img: Image.Image) -> bool:
    """Return True if the image declares ~96 DPI with no conflicting EXIF/Photoshop/XMP tags."""
    dpi = src_img.info.get("dpi")
    if not (isinstance(dpi, tuple) and len(dpi) == 2):
        return False
    if abs(float(dpi[0]) - 96.0) > 0.5 or abs(float(dpi[1]) - 96.0) > 0.5:
        return False
    if src_img.info.get("photoshop") or src_img.info.get("xmp"):
        return False
    exif = src_img.getexif()
    if exif:
        if exif.get(274) not in (None, 1):
            return False
        for tag in (282, 283):
            val = exif.get(tag)
            if val is not None and abs(float(val) - 96.0) > 0.5:
                return False
        if exif.get(296) not in (None, 2):
            return False
    return True


def _to_rgb_for_jpeg(img: Image.Image) -> Image.Image:
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (18, 22, 30))
        bg.paste(rgba, mask=rgba.getchannel("A"))
        return bg
    return img.convert("RGB")


def _save_normalized_jpeg(img: Image.Image, icc_profile: bytes | None) -> bytes:
    """Encode a clean baseline RGB JPEG at 96 DPI (JFIF APP0) without EXIF/APP13 resolution tags."""
    buf = io.BytesIO()
    save_kwargs: dict[str, object] = {
        "format": "JPEG",
        "quality": 95,
        "subsampling": 0,
        "dpi": (96, 96),
    }
    if icc_profile:
        save_kwargs["icc_profile"] = icc_profile
    _to_rgb_for_jpeg(img).save(buf, **save_kwargs)
    return buf.getvalue()


def _normalize_etdx_image_asset(
    raw_bytes: bytes,
    filename: str,
    is_bg: bool,
    orig_w: int,
    orig_h: int,
    eff_scale_x: float,
    eff_scale_y: float,
    resize_stretch: bool,
    require_96_dpi: bool = False,
) -> tuple[bytes, str, int, int, float] | None:
    """
    Validate and normalize an embedded ETDX image asset via PIL so `originalsize`,
    `crop.rect`, orientation, DPI (for framed images), and file format strictly match
    what Epson Photo+ expects. Preserves clean baseline RGB JPEG and RGBA PNG bytes
    untouched when no conversion is needed.
    """
    try:
        with Image.open(io.BytesIO(raw_bytes)) as src_img:
            orient = src_img.getexif().get(274)
            working = ImageOps.exif_transpose(src_img) if orient not in (None, 1) else src_img
            actual_w = max(1, int(working.width))
            actual_h = max(1, int(working.height))
            if orig_w > 0 and orig_h > 0 and (actual_w != orig_w or actual_h != orig_h):
                eff_scale_x = eff_scale_x * (orig_w / actual_w)
                eff_scale_y = eff_scale_y * (orig_h / actual_h)

            icc_profile = src_img.info.get("icc_profile")
            fallback_stem = "background" if is_bg else "logo"
            if resize_stretch:
                target_w = max(1, int(round(actual_w * eff_scale_x)))
                target_h = max(1, int(round(actual_h * eff_scale_y)))
                if is_bg:
                    resized = _to_rgb_for_jpeg(working).resize(
                        (target_w, target_h), Image.Resampling.LANCZOS
                    )
                    out_name = _safe_etdx_asset_filename(filename, ".jpg", fallback_stem)
                    return (_save_normalized_jpeg(resized, icc_profile), out_name, target_w, target_h, 1.0)
                resized = working.convert("RGBA").resize(
                    (target_w, target_h), Image.Resampling.LANCZOS
                )
                buf = io.BytesIO()
                resized.save(buf, format="PNG", dpi=(96, 96))
                out_name = _safe_etdx_asset_filename(filename, ".png", fallback_stem)
                return (buf.getvalue(), out_name, target_w, target_h, 1.0)

            clean_96 = (not require_96_dpi) or _has_clean_96_dpi(src_img)
            if is_bg:
                out_name = _safe_etdx_asset_filename(filename, ".jpg", fallback_stem)
                is_progressive = bool(src_img.info.get("progressive") or src_img.info.get("progression"))
                if (
                    src_img.format == "JPEG"
                    and src_img.mode == "RGB"
                    and not is_progressive
                    and orient in (None, 1)
                    and clean_96
                ):
                    return (raw_bytes, out_name, actual_w, actual_h, eff_scale_x)
                return (_save_normalized_jpeg(working, icc_profile), out_name, actual_w, actual_h, eff_scale_x)

            out_name = _safe_etdx_asset_filename(filename, ".png", fallback_stem)
            if src_img.format == "PNG" and src_img.mode == "RGBA" and orient in (None, 1) and clean_96:
                return (raw_bytes, out_name, actual_w, actual_h, eff_scale_x)
            buf = io.BytesIO()
            working.convert("RGBA").save(buf, format="PNG", dpi=(96, 96))
            return (buf.getvalue(), out_name, actual_w, actual_h, eff_scale_x)
    except Exception:
        return None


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

        if photo.image_path == BD_BADGE_TOKEN:
            bd_path = get_bd_badge_path()
            if bd_path and bd_path.is_file():
                raw_bytes = bd_path.read_bytes()
                filename = "Blu-ray_Disc.svg.png"
        elif photo.image_path == SD_BADGE_TOKEN:
            sd_path = get_sd_badge_path()
            if sd_path and sd_path.is_file():
                raw_bytes = sd_path.read_bytes()
                filename = "sd-icon.png"
        elif photo.image_path.startswith("__COLLAGE__:"):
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

        w, h = photo.originalsize
        eff_scale_x = float(photo.scale)
        eff_scale_y = float(photo.scale_y) if photo.scale_y is not None else eff_scale_x
        resize_stretch = photo.scale_y is not None and abs(eff_scale_y - eff_scale_x) > 1e-4
        is_bg = photo.role == "background"
        use_frame = epson_tpl_id == "DL_007" and photo.frame_index in (1, 2)

        normalized = _normalize_etdx_image_asset(
            raw_bytes=raw_bytes,
            filename=filename,
            is_bg=is_bg,
            orig_w=w,
            orig_h=h,
            eff_scale_x=eff_scale_x,
            eff_scale_y=eff_scale_y,
            resize_stretch=resize_stretch,
            require_96_dpi=use_frame,
        )
        if normalized is None and is_bg:
            fallback_bytes = _make_placeholder_poster_bytes(photo.franchise_id)
            normalized = _normalize_etdx_image_asset(
                raw_bytes=fallback_bytes,
                filename=f"{photo.franchise_id}_poster.jpg",
                is_bg=True,
                orig_w=1000,
                orig_h=1426,
                eff_scale_x=eff_scale_x,
                eff_scale_y=eff_scale_y,
                resize_stretch=resize_stretch,
                require_96_dpi=use_frame,
            )
        if normalized is None:
            continue

        raw_bytes, filename, out_w, out_h, out_scale = normalized

        zip_asset_path = f"{page_id}/{asset_id}/{filename}"
        embedded_assets.append((zip_asset_path, raw_bytes))

        entry: dict = {
            "imagepath": f"{asset_id}\\{filename}",
            "originalsize": [out_w, out_h],
            "center": [float(photo.center[0]), float(photo.center[1])],
            "scale": float(out_scale),
            "crop": {} if use_frame else {"type": 1, "rect": [0, 0, max(1, out_w - 1), max(1, out_h - 1)]},
            "apfInfo": {"mode": "standard", "level": 5},
            "workSpaceNumber": 1,
            "zindex": int(photo.zindex),
        }
        if use_frame:
            entry["frameIndex"] = int(photo.frame_index)  # type: ignore[arg-type]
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


def _load_pil_font(font_name: str, px_size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        f"{font_name}.ttf",
        f"C:/Windows/Fonts/{font_name.lower().replace(' ', '')}.ttf",
        "C:/Windows/Fonts/georgia.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for cand in candidates:
        try:
            return ImageFont.truetype(cand, px_size)
        except Exception:
            continue
    return ImageFont.load_default()


def render_disc_print_png(cover: CoverConfig) -> bytes:
    """
    Render a 120x120 mm (1701x1701 px @ 360 DPI) RGBA disc print PNG clipped
    strictly to the chosen `inner_diameter_mm` and `outer_diameter_mm`.
    """
    size = 1701
    half = size / 2.0
    canvas = Image.new("RGBA", (size, size), (18, 22, 30, 255))

    sorted_photos = sorted(cover.photos, key=lambda p: p.zindex)
    for photo in sorted_photos:
        layer_src: Image.Image | None = None
        if photo.image_path == BD_BADGE_TOKEN:
            bd_path = get_bd_badge_path()
            if bd_path and bd_path.is_file():
                try:
                    layer_src = Image.open(bd_path).convert("RGBA")
                except Exception:
                    layer_src = None
        elif photo.image_path == SD_BADGE_TOKEN:
            sd_path = get_sd_badge_path()
            if sd_path and sd_path.is_file():
                try:
                    layer_src = Image.open(sd_path).convert("RGBA")
                except Exception:
                    layer_src = None
        elif photo.image_path.startswith("__COLLAGE__:"):
            paths = [p for p in photo.image_path[len("__COLLAGE__:") :].split("|") if p]
            layer_src = Image.open(io.BytesIO(_make_collage_bytes(paths, out_size=size))).convert("RGBA")
        elif photo.image_path and Path(photo.image_path).is_file():
            try:
                with Image.open(photo.image_path) as raw_img:
                    layer_src = ImageOps.exif_transpose(raw_img).convert("RGBA")
            except Exception:
                layer_src = None
        elif photo.role == "background":
            layer_src = Image.open(io.BytesIO(_make_placeholder_poster_bytes(photo.franchise_id))).convert("RGBA")

        if layer_src is None:
            continue

        orig_w = photo.originalsize[0] if photo.originalsize else layer_src.width
        orig_h = photo.originalsize[1] if len(photo.originalsize) > 1 else layer_src.height
        eff_scale_y = photo.scale_y if photo.scale_y is not None else photo.scale
        target_w = max(1, int(round(orig_w * photo.scale)))
        target_h = max(1, int(round(orig_h * eff_scale_y)))
        resized = layer_src.resize((target_w, target_h), Image.Resampling.LANCZOS)

        cx = half + photo.center[0]
        cy = half + photo.center[1]
        paste_x = int(round(cx - target_w / 2.0))
        paste_y = int(round(cy - target_h / 2.0))

        temp_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        temp_layer.paste(resized, (paste_x, paste_y), resized)

        if cover.template_id == "DL_007" and photo.frame_index in (1, 2):
            frame_mask = Image.new("L", (size, size), 0)
            fdraw = ImageDraw.Draw(frame_mask)
            if photo.frame_index == 1:
                fdraw.rectangle([0, 0, int(half), size], fill=255)
            else:
                fdraw.rectangle([int(half), 0, size, size], fill=255)
            existing_alpha = temp_layer.getchannel("A")
            temp_layer.putalpha(ImageChops.multiply(existing_alpha, frame_mask))

        canvas = Image.alpha_composite(canvas, temp_layer)

    # Render text layers
    draw = ImageDraw.Draw(canvas)
    for msg in sorted(cover.messages, key=lambda m: m.zindex):
        if not msg.content.strip():
            continue
        px_size = max(18, int(round(msg.font_size * 4.7 * msg.scale)))
        font = _load_pil_font(msg.font_name, px_size)
        cx = half + msg.center[0]
        cy = half + msg.center[1]
        fill = tuple(int(c) for c in msg.color[:4]) if len(msg.color) >= 4 else (255, 255, 255, 255)
        stroke = (
            tuple(int(c) for c in msg.outline_color[:4])
            if len(msg.outline_color) >= 4
            else (20, 20, 24, 255)
        )
        draw.text(
            (cx, cy),
            msg.content,
            font=font,
            fill=fill,
            anchor="mm",
            stroke_width=8 if msg.outline else 0,
            stroke_fill=stroke if msg.outline else None,
        )

    # Apply antialiased 120mm printable ring mask (supersampled 2x)
    outer_mm = max(70.0, min(120.0, float(cover.outer_diameter_mm)))
    inner_mm = max(5.0, min(outer_mm - 5.0, float(cover.inner_diameter_mm)))
    outer_r = (outer_mm / 120.0) * half
    inner_r = (inner_mm / 120.0) * half

    hi_size = size * 2
    hi_half = hi_size / 2.0
    ring_hi = Image.new("L", (hi_size, hi_size), 0)
    rdraw = ImageDraw.Draw(ring_hi)
    or2 = outer_r * 2.0
    ir2 = inner_r * 2.0
    rdraw.ellipse([hi_half - or2, hi_half - or2, hi_half + or2, hi_half + or2], fill=255)
    rdraw.ellipse([hi_half - ir2, hi_half - ir2, hi_half + ir2, hi_half + ir2], fill=0)
    ring_mask = ring_hi.resize((size, size), Image.Resampling.LANCZOS)

    final_alpha = ImageChops.multiply(canvas.getchannel("A"), ring_mask)
    canvas.putalpha(final_alpha)

    out = io.BytesIO()
    canvas.save(out, format="PNG", dpi=(360, 360))
    return out.getvalue()


def build_etdx_filename(disc: PlannedDisc, total_discs: int, library: LibraryIndex) -> str:
    custom = (disc.custom_disc_name or "").strip()
    if custom:
        return sanitize_windows_filename(custom, max_len=DEFAULT_DISC_FILENAME_STEM_LIMIT) + ".etdx"
    if disc.proposed_disc_name and disc.segments:
        return sanitize_windows_filename(disc.proposed_disc_name, max_len=DEFAULT_DISC_FILENAME_STEM_LIMIT) + ".etdx"
    fmap = {f.id: (f.primary_title or f.display_name) for f in library.franchises}
    titles = [fmap.get(fid, fid) for fid in disc.distinct_franchises]
    if not titles:
        titles = [seg.franchise_name for seg in disc.segments if seg.franchise_name]
    single_label = ""
    if len(titles) == 1 and disc.distinct_franchises:
        single_label = disc.suggested_label_text.get(disc.distinct_franchises[0]) or ""
    stem = build_disc_stem(
        titles=titles,
        disc_index=disc.disc_index,
        total_discs=total_discs,
        single_label_suffix=single_label,
    )
    return f"{stem}.etdx"
