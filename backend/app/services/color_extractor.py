from __future__ import annotations

import colorsys
from pathlib import Path

import numpy as np
from PIL import Image

from app.models.cover import ColorPair


def _relative_luminance(rgb: tuple[int, int, int]) -> float:
    def _lin(channel: int) -> float:
        c = channel / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def wcag_contrast_ratio(rgb1: tuple[int, int, int], rgb2: tuple[int, int, int]) -> float:
    l1 = _relative_luminance(rgb1)
    l2 = _relative_luminance(rgb2)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def _saturation(rgb: tuple[int, int, int]) -> float:
    r, g, b = (c / 255.0 for c in rgb)
    _, _, s = colorsys.rgb_to_hsv(r, g, b)
    return s


def _kmeans_clusters(pixels: np.ndarray, k: int = 5, max_iter: int = 20) -> list[tuple[tuple[int, int, int], float]]:
    if len(pixels) == 0:
        return []

    unique_pixels = np.unique(pixels, axis=0)
    k = min(k, len(unique_pixels))
    if k <= 1:
        c = tuple(int(v) for v in np.mean(pixels, axis=0).round())
        return [(c, 1.0)]

    # Deterministic initialization using evenly spaced unique colors sorted by luminance/sum
    order = np.argsort(unique_pixels.sum(axis=1))
    sorted_unique = unique_pixels[order]
    indices = np.linspace(0, len(sorted_unique) - 1, k, dtype=int)
    centroids = sorted_unique[indices].astype(np.float64)

    pts = pixels.astype(np.float64)
    labels = np.zeros(len(pts), dtype=np.int32)
    for _ in range(max_iter):
        dists = np.linalg.norm(pts[:, None, :] - centroids[None, :, :], axis=2)
        new_labels = np.argmin(dists, axis=1)
        if np.array_equal(new_labels, labels):
            break
        labels = new_labels
        for idx in range(k):
            mask = labels == idx
            if np.any(mask):
                centroids[idx] = pts[mask].mean(axis=0)

    total = float(len(pts))
    clusters: list[tuple[tuple[int, int, int], float]] = []
    for idx in range(k):
        mask = labels == idx
        count = int(np.sum(mask))
        if count == 0:
            continue
        rgb = tuple(int(np.clip(round(v), 0, 255)) for v in centroids[idx])
        clusters.append((rgb, count / total))

    clusters.sort(key=lambda item: item[1], reverse=True)
    return clusters


def extract_colors_from_image(image_path: str | Path, is_logo: bool = True) -> ColorPair:
    """
    Extract dominant logo colors and WCAG-contrasting outline pair from a PNG logo (or JPG poster).
    """
    default_pair = ColorPair(
        fill_rgba=[255, 255, 255, 255],
        outline_rgba=[20, 20, 24, 255],
        swatches=[[255, 255, 255, 255], [20, 20, 24, 255]],
    )
    path = Path(image_path)
    if not path.is_file():
        return default_pair

    try:
        with Image.open(path) as img:
            rgba = img.convert("RGBA")
            if rgba.width > 200:
                new_h = max(1, int(round(rgba.height * (200 / rgba.width))))
                rgba = rgba.resize((200, new_h), Image.Resampling.BILINEAR)
            arr = np.asarray(rgba)
    except Exception:
        return default_pair

    if is_logo:
        opaque_mask = arr[:, :, 3] >= 180
        pixels = arr[opaque_mask][:, :3]
    else:
        pixels = arr[:, :, :3].reshape(-1, 3)

    if len(pixels) == 0:
        return default_pair

    clusters = _kmeans_clusters(pixels, k=5)
    if not clusters:
        return default_pair

    swatches = [[r, g, b, 255] for (r, g, b), _ in clusters]

    # Check near-white dominant rule (>45% weight and luminance > 0.85)
    top_rgb, top_weight = clusters[0]
    if is_logo and top_weight > 0.45 and _relative_luminance(top_rgb) > 0.85:
        fill_rgb = (255, 255, 255)
        chromatic = sorted(
            [c for c in clusters if _relative_luminance(c[0]) <= 0.82],
            key=lambda item: (item[1] * 0.5 + _saturation(item[0]) * 0.5),
            reverse=True,
        )
        outline_rgb: tuple[int, int, int] = (20, 20, 24)
        for cand_rgb, _ in chromatic:
            if wcag_contrast_ratio(fill_rgb, cand_rgb) >= 2.2:
                outline_rgb = cand_rgb
                break
        if wcag_contrast_ratio(fill_rgb, outline_rgb) < 2.2:
            outline_rgb = (20, 20, 24)
        return ColorPair(
            fill_rgba=[fill_rgb[0], fill_rgb[1], fill_rgb[2], 255],
            outline_rgba=[outline_rgb[0], outline_rgb[1], outline_rgb[2], 255],
            swatches=swatches,
        )

    # Score clusters by weight * 0.65 + saturation * 0.35
    scored = sorted(
        clusters,
        key=lambda item: item[1] * 0.65 + _saturation(item[0]) * 0.35,
        reverse=True,
    )
    fill_rgb = scored[0][0]

    # Pick highest-weight secondary cluster meeting WCAG CR >= 4.5
    outline_rgb = None
    for cand_rgb, _ in clusters:
        if cand_rgb == fill_rgb:
            continue
        if wcag_contrast_ratio(fill_rgb, cand_rgb) >= 4.5:
            outline_rgb = cand_rgb
            break

    if outline_rgb is None:
        fill_lum = _relative_luminance(fill_rgb)
        outline_rgb = (255, 255, 255) if fill_lum < 0.45 else (20, 20, 24)

    return ColorPair(
        fill_rgba=[fill_rgb[0], fill_rgb[1], fill_rgb[2], 255],
        outline_rgba=[outline_rgb[0], outline_rgb[1], outline_rgb[2], 255],
        swatches=swatches,
    )
