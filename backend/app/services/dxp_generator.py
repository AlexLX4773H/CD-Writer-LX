from __future__ import annotations

import posixpath
import re
from datetime import datetime
from pathlib import PurePosixPath
from xml.sax.saxutils import escape

from app.models.planner import BurnPlan, DiscSegment, PlannedDisc

_ILLEGAL_WIN_CHARS = re.compile(r'[\\/:*?"<>|]+')
# CDBurnerXP 4.5.8 opens projects with a legacy FileStream. Paths longer than
# this (MAX_PATH minus the terminating NUL) raise PathTooLongException and the
# compilation window stays empty.
CDBURNERXP_MAX_PATH = 259
_DXP_EXT = ".dxp"


def sanitize_windows_filename(name: str, max_len: int = 160) -> str:
    cleaned = _ILLEGAL_WIN_CHARS.sub(" ", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip(" .")
    return cleaned or "Disc"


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


def _dxp_name_parts(disc: PlannedDisc, total_discs: int) -> tuple[str, str]:
    """Return `(title, suffix)` where `suffix` is the disc marker and label that truncation must keep."""
    titles: list[str] = []
    for seg in disc.segments:
        if seg.franchise_name not in titles:
            titles.append(seg.franchise_name)

    marker = f" [Disc {disc.disc_index} of {total_discs}]"
    if not titles:
        return f"Disc {disc.disc_index} of {total_discs}", ""
    if len(titles) == 1:
        fid = disc.distinct_franchises[0]
        label = disc.suggested_label_text.get(fid)
        label_suffix = f" ({label})" if label else ""
        if total_discs > 1:
            return titles[0], marker + label_suffix
        return titles[0], label_suffix

    joined = " + ".join(titles[:2])
    if len(titles) > 2:
        joined += f" +{len(titles) - 2} more"
    return joined, marker


def _fit_dxp_filename(title: str, suffix: str, max_filename_len: int) -> str:
    """Fit `title + suffix + .dxp` into `max_filename_len`, keeping `suffix` when it fits."""
    stem_budget = max_filename_len - len(_DXP_EXT)
    if stem_budget < 1:
        return f"D{_DXP_EXT}"
    if suffix and len(suffix) < stem_budget:
        title_budget = stem_budget - len(suffix)
        trimmed = sanitize_windows_filename(title, max_len=title_budget) if title_budget else ""
        if not trimmed or (trimmed == "Disc" and title_budget < len("Disc")):
            trimmed = ""
        if len(trimmed) + len(suffix) > stem_budget:
            trimmed = trimmed[: stem_budget - len(suffix)].rstrip(" .")
        return f"{trimmed}{suffix}{_DXP_EXT}"
    return sanitize_windows_filename(title + suffix, max_len=stem_budget) + _DXP_EXT


def build_dxp_filename(
    disc: PlannedDisc,
    total_discs: int,
    disc_label_override: str | None = None,
    max_filename_len: int | None = None,
) -> str:
    if disc_label_override:
        stem_budget = 160 if max_filename_len is None else max(1, max_filename_len - len(_DXP_EXT))
        return sanitize_windows_filename(disc_label_override, max_len=stem_budget) + _DXP_EXT

    title, suffix = _dxp_name_parts(disc, total_discs)
    if max_filename_len is None:
        return sanitize_windows_filename(title + suffix) + _DXP_EXT
    return _fit_dxp_filename(title, suffix, max_filename_len)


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
        )
        results.append((fname, payload))
    return results
