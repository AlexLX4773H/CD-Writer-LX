from __future__ import annotations

import posixpath
import re
from datetime import datetime
from pathlib import PurePosixPath
from xml.sax.saxutils import escape

from app.models.planner import BurnPlan, DiscSegment, PlannedDisc

_ILLEGAL_WIN_CHARS = re.compile(r'[\\/:*?"<>|]+')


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


def build_dxp_filename(disc: PlannedDisc, total_discs: int, disc_label_override: str | None = None) -> str:
    if disc_label_override:
        return sanitize_windows_filename(disc_label_override) + ".dxp"

    # Gather unique franchise display names in order
    titles: list[str] = []
    for seg in disc.segments:
        # Strip alternate parentheses only if very long
        short_title = seg.franchise_name
        if short_title not in titles:
            titles.append(short_title)

    if not titles:
        base = f"Disc {disc.disc_index} of {total_discs}"
    elif len(titles) == 1:
        fid = disc.distinct_franchises[0]
        label = disc.suggested_label_text.get(fid)
        suffix = f" ({label})" if label else ""
        if total_discs > 1:
            base = f"{titles[0]} [Disc {disc.disc_index} of {total_discs}]{suffix}"
        else:
            base = f"{titles[0]}{suffix}"
    else:
        joined = " + ".join(titles[:2])
        if len(titles) > 2:
            joined += f" +{len(titles) - 2} more"
        base = f"{joined} [Disc {disc.disc_index} of {total_discs}]"

    return sanitize_windows_filename(base) + ".dxp"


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
) -> list[tuple[str, bytes]]:
    total_discs = len(plan.discs)
    results: list[tuple[str, bytes]] = []
    used_filenames: set[str] = set()
    for disc in plan.discs:
        if not disc.segments:
            continue
        fname = build_dxp_filename(disc, total_discs)
        if fname in used_filenames:
            stem = fname[:-4]
            fname = f"{stem} (Disc {disc.disc_index}).dxp"
        used_filenames.add(fname)
        payload = generate_dxp_bytes(
            disc=disc,
            container_root=container_root,
            windows_root=windows_root,
            flatten_release_subfolders=flatten_release_subfolders,
        )
        results.append((fname, payload))
    return results
