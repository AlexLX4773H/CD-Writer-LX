from __future__ import annotations

import posixpath
from datetime import datetime
from pathlib import PurePosixPath
from xml.sax.saxutils import escape

from app.models.planner import BurnPlan, DiscSegment, PlannedDisc
from app.services.disc_naming import (
    DEFAULT_DISC_FILENAME_STEM_LIMIT,
    DISC_VOLUME_LABEL_LIMIT,
    build_disc_stem,
    sanitize_windows_filename,
)

# CDBurnerXP 4.5.8 opens projects with a legacy FileStream. Paths longer than
# this (MAX_PATH minus the terminating NUL) raise PathTooLongException and the
# compilation window stays empty.
CDBURNERXP_MAX_PATH = 259
_DXP_EXT = ".dxp"


def to_windows_path(container_path: str, container_root: str, windows_root: str) -> str:
    """Translate a POSIX/container path under `container_root` to a Windows path under `windows_root`."""
    c_path = container_path.replace("\\", "/").rstrip("/")
    c_root = container_root.replace("\\", "/").rstrip("/")

    if c_root and (c_path == c_root or c_path.startswith(c_root + "/")):
        rel = c_path[len(c_root) :].lstrip("/")
    else:
        rel = posixpath.relpath(c_path, c_root) if c_root else c_path.lstrip("/")

    win_base = windows_root.replace("/", "\\").rstrip("\\")
    if not rel or rel == ".":
        return win_base
    win_rel = rel.replace("/", "\\")
    return f"{win_base}\\{win_rel}"


def _xml_attr(value: str) -> str:
    return escape(value, {'"': "&quot;"})


def dxp_filename_budget(windows_cd_dir: str) -> int:
    """How long a `.dxp` filename can be so `windows_cd_dir\\filename` stays within CDBurnerXP's path limit."""
    prefix = windows_cd_dir.replace("/", "\\").rstrip("\\")
    return CDBURNERXP_MAX_PATH - len(prefix) - 1


def cd_dxp_filename_limit(windows_cd_dir: str, disc_index: int, total_discs: int) -> int | None:
    """Filename budget for a `cd` folder, or None when even `Disc N of M.dxp` cannot fit."""
    budget = dxp_filename_budget(windows_cd_dir)
    shortest = f"Disc {disc_index} of {total_discs}{_DXP_EXT}"
    if budget < len(shortest):
        return None
    return budget


def _disc_titles_in_order(disc: PlannedDisc) -> list[str]:
    titles: list[str] = []
    for seg in disc.segments:
        if seg.franchise_name and seg.franchise_name not in titles:
            titles.append(seg.franchise_name)
    return titles


def build_dxp_volume_label(disc: PlannedDisc, total_discs: int) -> str:
    """Build a <=32-char CDBurnerXP compilation/volume label keeping all disc anime where possible."""
    custom = (disc.custom_disc_name or "").strip()
    if custom:
        return sanitize_windows_filename(custom, max_len=DISC_VOLUME_LABEL_LIMIT)
    titles = _disc_titles_in_order(disc)
    single_label = ""
    if len(titles) == 1 and disc.distinct_franchises:
        single_label = disc.suggested_label_text.get(disc.distinct_franchises[0]) or ""
    return build_disc_stem(
        titles=titles,
        disc_index=disc.disc_index,
        total_discs=total_discs,
        single_label_suffix=single_label,
        max_stem_len=DISC_VOLUME_LABEL_LIMIT,
        compact_marker=True,
    )


def build_dxp_filename(
    disc: PlannedDisc,
    total_discs: int,
    disc_label_override: str | None = None,
    max_filename_len: int | None = None,
) -> str:
    effective_override = disc_label_override or (
        disc.custom_disc_name.strip() if disc.custom_disc_name and disc.custom_disc_name.strip() else None
    )
    if effective_override:
        stem_budget = (
            DEFAULT_DISC_FILENAME_STEM_LIMIT
            if max_filename_len is None
            else max(1, max_filename_len - len(_DXP_EXT))
        )
        return sanitize_windows_filename(effective_override, max_len=stem_budget) + _DXP_EXT

    stem_budget = DEFAULT_DISC_FILENAME_STEM_LIMIT
    if max_filename_len is not None:
        stem_budget = min(stem_budget, max(1, max_filename_len - len(_DXP_EXT)))

    if disc.proposed_disc_name and disc.segments and len(disc.proposed_disc_name) <= stem_budget:
        return sanitize_windows_filename(disc.proposed_disc_name, max_len=stem_budget) + _DXP_EXT

    titles = _disc_titles_in_order(disc)
    single_label = ""
    if len(titles) == 1 and disc.distinct_franchises:
        single_label = disc.suggested_label_text.get(disc.distinct_franchises[0]) or ""

    stem = build_disc_stem(
        titles=titles,
        disc_index=disc.disc_index,
        total_discs=total_discs,
        single_label_suffix=single_label,
        max_stem_len=stem_budget,
        compact_marker=False,
    )
    return f"{stem}{_DXP_EXT}"


def _emit_flat_segment(
    lines: list[str],
    seg: DiscSegment,
    container_root: str,
    windows_root: str,
    volume_dir_name: str,
    used_dir_names: set[str],
) -> None:
    folder_name = seg.season_folder_name
    if folder_name in used_dir_names:
        # Merge unlikely duplicate folder names safely
        folder_name = f"{folder_name} ({seg.kind})"
    used_dir_names.add(folder_name)

    seg_c_root = seg.source_container_root or container_root
    seg_w_root = seg.source_windows_root or windows_root
    win_dir = to_windows_path(seg.season_container_dir, seg_c_root, seg_w_root)
    dir_date = seg.season_mtime or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines.append(
        f'      <dir name="{_xml_attr(folder_name)}" '
        f'path="{_xml_attr(folder_name)}" '
        f'realpath="{_xml_attr(win_dir)}" '
        f'hidden="0" date="{_xml_attr(dir_date)}">'
    )
    for ep in seg.episodes:
        win_file = to_windows_path(ep.container_path, seg_c_root, seg_w_root)
        lines.append(
            f'        <file name="{_xml_attr(ep.filename)}" '
            f'path="{_xml_attr(win_file)}" '
            f'hidden="0" date="{_xml_attr(ep.mtime)}" />'
        )
    lines.append("      </dir>")


def _emit_nested_segment(
    lines: list[str],
    seg: DiscSegment,
    container_root: str,
    windows_root: str,
) -> None:
    """Preserve nested release subfolders verbatim when flatten_release_subfolders is False."""
    season_rel = seg.season_relative_dir.replace("\\", "/").strip("/")
    season_folder = seg.season_folder_name
    seg_c_root = seg.source_container_root or container_root
    seg_w_root = seg.source_windows_root or windows_root
    win_season_dir = to_windows_path(seg.season_container_dir, seg_c_root, seg_w_root)
    dir_date = seg.season_mtime or datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Build relative tree under season_folder
    tree: dict = {"__files__": [], "__dirs__": {}}
    for ep in seg.episodes:
        ep_rel = ep.relative_path.replace("\\", "/")
        if season_rel and ep_rel.startswith(season_rel + "/"):
            sub_rel = ep_rel[len(season_rel) + 1 :]
        else:
            sub_rel = ep.filename
        parts = PurePosixPath(sub_rel).parts
        node = tree
        for folder_part in parts[:-1]:
            node = node["__dirs__"].setdefault(folder_part, {"__files__": [], "__dirs__": {}})
        node["__files__"].append(ep)

    def _walk(node: dict, disc_rel_path: str, win_real_path: str, indent: int, folder_name: str) -> None:
        pad = " " * indent
        lines.append(
            f'{pad}<dir name="{_xml_attr(folder_name)}" '
            f'path="{_xml_attr(disc_rel_path)}" '
            f'realpath="{_xml_attr(win_real_path)}" '
            f'hidden="0" date="{_xml_attr(dir_date)}">'
        )
        for ep in node["__files__"]:
            win_file = to_windows_path(ep.container_path, seg_c_root, seg_w_root)
            lines.append(
                f'{pad}  <file name="{_xml_attr(ep.filename)}" '
                f'path="{_xml_attr(win_file)}" '
                f'hidden="0" date="{_xml_attr(ep.mtime)}" />'
            )
        for sub_name, sub_node in node["__dirs__"].items():
            next_disc_path = f"{disc_rel_path}\\{sub_name}"
            next_win_path = f"{win_real_path}\\{sub_name}"
            _walk(sub_node, next_disc_path, next_win_path, indent + 2, sub_name)
        lines.append(f"{pad}</dir>")

    _walk(tree, season_folder, win_season_dir, 6, season_folder)


def generate_dxp_bytes(
    disc: PlannedDisc,
    container_root: str,
    windows_root: str,
    flatten_release_subfolders: bool = True,
    volume_label: str = "Disc",
    generated_at: str | None = None,
) -> bytes:
    """
    Generate a CDBurnerXP 4.5.8.7128 `.dxp` XML compilation encoded as UTF-8 with BOM
    and strict Windows CRLF (`\\r\\n`) line endings.
    """
    timestamp = generated_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    safe_vol = sanitize_windows_filename(volume_label, max_len=32) or "Disc"
    udf_version = "250" if disc.media_type == "BD" else "100"

    lines: list[str] = [
        '<?xml version="1.0" encoding="utf-8" standalone="yes"?>',
        '<!DOCTYPE layout PUBLIC "http://www.cdburnerxp.se/help/data.dtd" "">',
        "<?xml-stylesheet type='text/xsl' href='http://www.cdburnerxp.se/help/compilation.xsl'?>",
        "<!--data compilation created by CDBurnerXP 4.5.8.7128 (http://cdburnerxp.se)-->",
        f'<layout type="Data" version="4.5.8.7128" date="{_xml_attr(timestamp)}">',
        "  <options>",
        "    <BootableEnabled>0</BootableEnabled>",
        "    <FileSystemType>0</FileSystemType>",
        f"    <UdfVersion>{udf_version}</UdfVersion>",
        "  </options>",
        "  <VolumeInfo>",
        "    <ApplicationID>CDBurnerXP</ApplicationID>",
        "    <PublisherID>",
        "    </PublisherID>",
        "  </VolumeInfo>",
        f'  <compilation name="{_xml_attr(safe_vol)}">',
        '    <dir name="Disc" path="\\" realpath="">',
    ]

    used_dir_names: set[str] = set()
    for seg in disc.segments:
        if not seg.episodes:
            continue
        if flatten_release_subfolders:
            _emit_flat_segment(lines, seg, container_root, windows_root, safe_vol, used_dir_names)
        else:
            _emit_nested_segment(lines, seg, container_root, windows_root)

    lines.extend(
        [
            "    </dir>",
            "  </compilation>",
            "</layout>",
        ]
    )

    xml_text = "\r\n".join(lines)
    return xml_text.encode("utf-8-sig")


def generate_plan_dxp_files(
    plan: BurnPlan,
    container_root: str,
    windows_root: str,
    flatten_release_subfolders: bool = True,
    max_filename_lengths: dict[int, int] | None = None,
) -> list[tuple[str, bytes]]:
    total_discs = len(plan.discs)
    results: list[tuple[str, bytes]] = []
    used_filenames: set[str] = set()
    for disc in plan.discs:
        if not disc.segments:
            continue
        budget = None if max_filename_lengths is None else max_filename_lengths.get(disc.disc_index)
        fname = build_dxp_filename(disc, total_discs, max_filename_len=budget)
        if fname in used_filenames:
            marker = f" (Disc {disc.disc_index})"
            tighter = None if budget is None else budget - len(marker)
            fname = build_dxp_filename(disc, total_discs, max_filename_len=tighter)
            fname = f"{fname[: -len(_DXP_EXT)]}{marker}{_DXP_EXT}"
            if budget is not None and len(fname) > budget:
                fname = fname[: budget - len(_DXP_EXT)].rstrip(" .") + _DXP_EXT
        used_filenames.add(fname)
        payload = generate_dxp_bytes(
            disc=disc,
            container_root=container_root,
            windows_root=windows_root,
            flatten_release_subfolders=flatten_release_subfolders,
            volume_label=build_dxp_volume_label(disc, total_discs),
        )
        results.append((fname, payload))
    return results
