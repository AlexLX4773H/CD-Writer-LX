from __future__ import annotations

import hashlib
import itertools
import uuid
from dataclasses import dataclass
from typing import Literal

from app.config import MediaType
from app.db.store import AppSettings
from app.models.library import AnimeFranchise, EpisodeItem, LibraryIndex, SeasonEntry
from app.models.planner import (
    BurnPlan,
    ComboSuggestion,
    DiscSegment,
    PlannedDisc,
    RecommendedCompilation,
    UnselectedSuggestion,
)
from app.services.disc_naming import build_disc_stem
from app.services.path_shortener import find_long_path_issues_for_discs

MAX_RECOMMENDED_ANIME_PER_DISC = 4
MAX_RECOMMENDATIONS_PER_ANIME = 2


@dataclass
class _FranchiseBlock:
    franchise: AnimeFranchise
    seasons: list[SeasonEntry]
    total_size_bytes: int


@dataclass
class _SegmentBuilder:
    franchise: AnimeFranchise
    season: SeasonEntry
    episodes: list[EpisodeItem]


def _fmt_ep(val: float) -> str:
    if val == int(val):
        return str(int(val))
    return f"{val:g}"


def _format_label_for_franchise_segments(segs: list[DiscSegment]) -> str | None:
    if not segs:
        return None
    if len(segs) == 1:
        seg = segs[0]
        if seg.is_partial_season:
            return f"{seg.season_number}.{_fmt_ep(seg.ep_start)} - {seg.season_number}.{_fmt_ep(seg.ep_end)}"
        if seg.kind == "season":
            if seg.season_number == 1:
                return None
            return f"Season {seg.season_number}"
        if seg.kind == "ova":
            return "OVA"
        if seg.kind == "movie":
            return "Movie"
        return "Special"

    # Multiple segments of the same franchise on one disc
    any_partial = any(s.is_partial_season for s in segs)
    first = segs[0]
    last = segs[-1]
    if any_partial:
        return f"{first.season_number}.{_fmt_ep(first.ep_start)} - {last.season_number}.{_fmt_ep(last.ep_end)}"

    if all(s.kind == "season" for s in segs):
        return f"S{first.season_number} - S{last.season_number}"

    parts = []
    for s in segs:
        if s.kind == "season":
            parts.append(f"S{s.season_number}")
        elif s.kind == "ova":
            parts.append("OVA")
        elif s.kind == "movie":
            parts.append("Movie")
        else:
            parts.append("Special")
    return " + ".join(parts)


def _count_fitting_episodes(episodes: list[EpisodeItem], remaining_bytes: int) -> int:
    used = 0
    count = 0
    for ep in episodes:
        if used + ep.size_bytes <= remaining_bytes:
            used += ep.size_bytes
            count += 1
        else:
            break
    return count


def _episodes_fit_tail(episodes: list[EpisodeItem], tail_caps: list[int]) -> bool:
    """Return True if ordered episodes fit strictly across `tail_caps` with zero overflow."""
    if not tail_caps or not episodes:
        return False
    disc_idx = 0
    used = 0
    for ep in episodes:
        while disc_idx < len(tail_caps) and used + ep.size_bytes > tail_caps[disc_idx]:
            disc_idx += 1
            used = 0
        if disc_idx >= len(tail_caps):
            return False
        used += ep.size_bytes
    return True


def _respects_tail_franchise_cap(
    episodes: list[EpisodeItem],
    tail_discs: list[PlannedDisc],
    franchise_id: str,
    max_per_disc: int = MAX_RECOMMENDED_ANIME_PER_DISC,
) -> bool:
    """Return True if fitting `episodes` across `tail_discs` keeps every touched disc <= `max_per_disc` titles."""
    if not tail_discs or not episodes:
        return False
    disc_idx = 0
    used = 0
    for ep in episodes:
        while disc_idx < len(tail_discs) and used + ep.size_bytes > tail_discs[disc_idx].remaining_bytes:
            disc_idx += 1
            used = 0
        if disc_idx >= len(tail_discs):
            return False
        d = tail_discs[disc_idx]
        if franchise_id not in d.distinct_franchises and len(d.distinct_franchises) >= max_per_disc:
            return False
        used += ep.size_bytes
    return True


def _pack_sequence(
    order: list[_FranchiseBlock],
    discs: list[MediaType],
    capacities: list[int],
    forced_breaks: set[str],
    avoid_orphan_single_episode: bool,
) -> tuple[list[list[_SegmentBuilder]], list[int], list[EpisodeItem]]:
    disc_builders: list[list[_SegmentBuilder]] = [[] for _ in discs]
    disc_used: list[int] = [0 for _ in discs]
    overflow: list[EpisodeItem] = []

    if not discs:
        for block in order:
            for season in block.seasons:
                overflow.extend(season.episodes)
        return disc_builders, disc_used, overflow

    disc_idx = 0
    overflow_triggered = False

    for block in order:
        if overflow_triggered:
            for season in block.seasons:
                overflow.extend(season.episodes)
            continue

        if block.franchise.id in forced_breaks and disc_used[disc_idx] > 0:
            if disc_idx + 1 < len(discs):
                disc_idx += 1
            else:
                overflow_triggered = True
                for season in block.seasons:
                    overflow.extend(season.episodes)
                continue

        for season in block.seasons:
            if overflow_triggered:
                overflow.extend(season.episodes)
                continue

            if season.id in forced_breaks and disc_used[disc_idx] > 0:
                if disc_idx + 1 < len(discs):
                    disc_idx += 1
                else:
                    overflow_triggered = True
                    overflow.extend(season.episodes)
                    continue

            # Soft orphan avoidance: if only 1 episode of a multi-episode season fits here
            # AND the whole season fits cleanly on the next disc, advance to next disc.
            if (
                avoid_orphan_single_episode
                and disc_used[disc_idx] > 0
                and len(season.episodes) > 1
                and disc_idx + 1 < len(discs)
            ):
                remaining_here = capacities[disc_idx] - disc_used[disc_idx]
                fitting_here = _count_fitting_episodes(season.episodes, remaining_here)
                if fitting_here <= 1 and season.total_size_bytes <= capacities[disc_idx + 1]:
                    disc_idx += 1

            current_builder: _SegmentBuilder | None = None
            for ep in season.episodes:
                if overflow_triggered:
                    overflow.append(ep)
                    continue

                while disc_idx < len(discs) and (disc_used[disc_idx] + ep.size_bytes > capacities[disc_idx]):
                    current_builder = None
                    disc_idx += 1

                if disc_idx >= len(discs):
                    overflow_triggered = True
                    overflow.append(ep)
                    continue

                if current_builder is None:
                    current_builder = _SegmentBuilder(
                        franchise=block.franchise,
                        season=season,
                        episodes=[],
                    )
                    disc_builders[disc_idx].append(current_builder)

                current_builder.episodes.append(ep)
                disc_used[disc_idx] += ep.size_bytes

    return disc_builders, disc_used, overflow


def _score_packing(
    disc_builders: list[list[_SegmentBuilder]],
    disc_used: list[int],
    capacities: list[int],
    overflow: list[EpisodeItem],
    season_episode_totals: dict[str, int],
) -> float:
    overflow_bytes = sum(ep.size_bytes for ep in overflow)

    # Count mid-season splits (number of segment occurrences beyond 1 per season, or partial segments)
    season_disc_counts: dict[str, int] = {}
    mixed_over_2_discs = 0
    used_discs = 0
    fill_ratios: list[float] = []

    for d_idx, builders in enumerate(disc_builders):
        if not builders:
            continue
        used_discs += 1
        cap = max(1, capacities[d_idx])
        fill_ratios.append(disc_used[d_idx] / cap)
        franchises_on_disc = {b.franchise.id for b in builders}
        if len(franchises_on_disc) > 2:
            mixed_over_2_discs += 1
        for b in builders:
            season_disc_counts[b.season.id] = season_disc_counts.get(b.season.id, 0) + 1

    mid_season_splits = sum(max(0, c - 1) for c in season_disc_counts.values())
    # Also count a season split with overflow as a mid-season split if partially allocated
    for builders in disc_builders:
        for b in builders:
            if len(b.episodes) < season_episode_totals.get(b.season.id, len(b.episodes)):
                if season_disc_counts.get(b.season.id, 1) == 1:
                    mid_season_splits += 1

    avg_fill = (sum(fill_ratios) / len(fill_ratios)) if fill_ratios else 0.0
    return (
        -1e12 * overflow_bytes
        - 1e6 * mid_season_splits
        - 1e4 * mixed_over_2_discs
        - 1e3 * used_discs
        + 10.0 * avg_fill
    )


def _optimize_franchise_order(
    blocks: list[_FranchiseBlock],
    discs: list[MediaType],
    capacities: list[int],
    forced_breaks: set[str],
    avoid_orphan_single_episode: bool,
) -> list[_FranchiseBlock]:
    if len(blocks) <= 1 or not discs:
        return list(blocks)

    season_totals = {s.id: len(s.episodes) for b in blocks for s in b.seasons}

    def eval_order(seq: list[_FranchiseBlock]) -> float:
        blds, used, ovf = _pack_sequence(
            seq, discs, capacities, forced_breaks, avoid_orphan_single_episode
        )
        # Penalize orphan avoidance only if it didn't eliminate overflow vs strict pack
        return _score_packing(blds, used, capacities, ovf, season_totals)

    if len(blocks) <= 6:
        best_order = list(blocks)
        best_score = eval_order(best_order)
        for perm in itertools.permutations(blocks):
            cand = list(perm)
            sc = eval_order(cand)
            if sc > best_score:
                best_score = sc
                best_order = cand
        return best_order

    # FFD + original order + local 2-opt pairwise swaps
    candidates = [
        list(blocks),
        sorted(blocks, key=lambda b: b.total_size_bytes, reverse=True),
        sorted(blocks, key=lambda b: b.total_size_bytes),
    ]
    best_order = candidates[0]
    best_score = eval_order(best_order)
    for cand in candidates[1:]:
        sc = eval_order(cand)
        if sc > best_score:
            best_score = sc
            best_order = cand

    n = len(best_order)
    iterations = 0
    improved = True
    while improved and iterations < 200:
        improved = False
        for i in range(n - 1):
            for j in range(i + 1, n):
                iterations += 1
                trial = list(best_order)
                trial[i], trial[j] = trial[j], trial[i]
                sc = eval_order(trial)
                if sc > best_score:
                    best_score = sc
                    best_order = trial
                    improved = True
                if iterations >= 200:
                    break
            if iterations >= 200:
                break
    return best_order


def compute_burn_plan(
    library: LibraryIndex,
    selected_season_ids: list[str],
    discs: list[MediaType],
    settings: AppSettings,
    lock_franchise_order: bool = False,
    franchise_order_override: list[str] | None = None,
    forced_breaks: list[str] | None = None,
    excluded_episode_ids: list[str] | None = None,
) -> BurnPlan:
    selected_set = set(selected_season_ids)
    forced_set = set(forced_breaks or [])
    excluded_set = set(excluded_episode_ids or [])
    capacities = [settings.effective_capacity_bytes(d) for d in discs]

    # Build contiguous franchise blocks preserving season order within each franchise
    blocks_by_fid: dict[str, _FranchiseBlock] = {}
    ordered_fids: list[str] = []
    for franchise in library.franchises:
        sel_seasons: list[SeasonEntry] = []
        for s in franchise.seasons:
            if s.id not in selected_set or s.is_empty or not s.episodes:
                continue
            if excluded_set:
                active_eps = [ep for ep in s.episodes if ep.id not in excluded_set]
                if not active_eps:
                    continue
                if len(active_eps) != len(s.episodes):
                    s = s.model_copy(
                        update={
                            "episodes": active_eps,
                            "total_size_bytes": sum(ep.size_bytes for ep in active_eps),
                            "episode_count": len(active_eps),
                        }
                    )
            sel_seasons.append(s)
        if not sel_seasons:
            continue
        blocks_by_fid[franchise.id] = _FranchiseBlock(
            franchise=franchise,
            seasons=sel_seasons,
            total_size_bytes=sum(s.total_size_bytes for s in sel_seasons),
        )
        ordered_fids.append(franchise.id)

    if franchise_order_override:
        seen = set()
        reordered: list[_FranchiseBlock] = []
        for fid in franchise_order_override:
            if fid in blocks_by_fid and fid not in seen:
                reordered.append(blocks_by_fid[fid])
                seen.add(fid)
        for fid in ordered_fids:
            if fid not in seen:
                reordered.append(blocks_by_fid[fid])
        blocks = reordered
    else:
        blocks = [blocks_by_fid[fid] for fid in ordered_fids]

    if not lock_franchise_order and not franchise_order_override:
        blocks = _optimize_franchise_order(
            blocks,
            discs,
            capacities,
            forced_set,
            settings.avoid_orphan_single_episode,
        )

    disc_builders, disc_used, overflow_episodes = _pack_sequence(
        blocks,
        discs,
        capacities,
        forced_set,
        settings.avoid_orphan_single_episode,
    )

    # Check if avoid_orphan caused avoidable overflow; if so, retry strictly without orphan skip
    if overflow_episodes and settings.avoid_orphan_single_episode:
        strict_builders, strict_used, strict_ovf = _pack_sequence(
            blocks,
            discs,
            capacities,
            forced_set,
            False,
        )
        if sum(e.size_bytes for e in strict_ovf) < sum(e.size_bytes for e in overflow_episodes):
            disc_builders, disc_used, overflow_episodes = strict_builders, strict_used, strict_ovf

    # Determine allocated episode counts per season to flag partial seasons accurately
    allocated_ep_ids_by_season: dict[str, int] = {}
    for builders in disc_builders:
        for b in builders:
            allocated_ep_ids_by_season[b.season.id] = allocated_ep_ids_by_season.get(b.season.id, 0) + len(b.episodes)

    season_lookup = {s.id: s for f in library.franchises for s in f.seasons}

    planned_discs: list[PlannedDisc] = []
    for idx, media_type in enumerate(discs):
        cap = capacities[idx]
        used = disc_used[idx]
        remaining = max(0, cap - used)
        fill_pct = round((used / cap) * 100.0, 2) if cap > 0 else 0.0

        segments: list[DiscSegment] = []
        distinct_fids: list[str] = []
        distinct_primary_titles: list[str] = []
        segs_by_fid: dict[str, list[DiscSegment]] = {}

        for b in disc_builders[idx]:
            if b.franchise.id not in distinct_fids:
                distinct_fids.append(b.franchise.id)
                distinct_primary_titles.append(
                    b.franchise.primary_title or b.franchise.display_name
                )
            total_season_eps = len(season_lookup[b.season.id].episodes)
            is_partial = len(b.episodes) < total_season_eps
            seg = DiscSegment(
                franchise_id=b.franchise.id,
                franchise_name=b.franchise.display_name,
                season_id=b.season.id,
                season_folder_name=b.season.folder_name,
                season_relative_dir=b.season.relative_dir,
                season_container_dir=b.season.container_dir,
                source_container_root=b.season.source_container_root,
                source_windows_root=b.season.source_windows_root,
                season_mtime=b.episodes[0].mtime if b.episodes else "",
                season_number=b.season.season_number,
                kind=b.season.kind,
                episodes=b.episodes,
                segment_size_bytes=sum(e.size_bytes for e in b.episodes),
                is_partial_season=is_partial,
                ep_start=b.episodes[0].episode_number,
                ep_end=b.episodes[-1].episode_number,
                is_uncensored=b.season.is_uncensored,
            )
            segments.append(seg)
            segs_by_fid.setdefault(b.franchise.id, []).append(seg)

        suggested_labels: dict[str, str | None] = {
            fid: _format_label_for_franchise_segments(segs)
            for fid, segs in segs_by_fid.items()
        }
        single_label = ""
        if len(distinct_fids) == 1:
            single_label = suggested_labels.get(distinct_fids[0]) or ""
        proposed_disc_name = (
            build_disc_stem(
                titles=distinct_primary_titles,
                disc_index=idx + 1,
                total_discs=len(capacities),
                single_label_suffix=single_label,
            )
            if segments
            else f"Disc {idx + 1}"
        )

        planned_discs.append(
            PlannedDisc(
                disc_index=idx + 1,
                media_type=media_type,
                usable_capacity_bytes=cap,
                used_bytes=used,
                remaining_bytes=remaining,
                fill_percent=fill_pct,
                segments=segments,
                distinct_franchises=distinct_fids,
                suggested_label_text=suggested_labels,
                has_uncensored=any(seg.is_uncensored for seg in segments),
                proposed_disc_name=proposed_disc_name,
            )
        )

    total_capacity = sum(capacities)
    total_selected = sum(b.total_size_bytes for b in blocks)
    total_allocated = sum(disc_used)
    total_remaining = max(0, total_capacity - total_allocated)
    overflow_bytes = sum(e.size_bytes for e in overflow_episodes)
    rest_of_library = max(0, library.total_size_bytes - total_selected)

    # Remaining space across the last active disc plus any trailing empty discs
    active_indices = [i for i, d in enumerate(planned_discs) if d.used_bytes > 0]
    if active_indices:
        last_active_idx = active_indices[-1]
        tail_discs = planned_discs[last_active_idx:]
        tail_caps = [d.remaining_bytes for d in tail_discs]
    elif planned_discs:
        tail_discs = planned_discs
        tail_caps = [d.usable_capacity_bytes for d in tail_discs]
    else:
        tail_discs = []
        tail_caps = []
    last_disc_remaining = sum(tail_caps)

    # Partial franchise remaining unallocated bytes (across entire library franchise)
    allocated_bytes_by_fid: dict[str, int] = {}
    for d in planned_discs:
        for seg in d.segments:
            allocated_bytes_by_fid[seg.franchise_id] = (
                allocated_bytes_by_fid.get(seg.franchise_id, 0) + seg.segment_size_bytes
            )
    partial_franchise_remaining: dict[str, int] = {}
    for franchise in library.franchises:
        alloc = allocated_bytes_by_fid.get(franchise.id, 0)
        if 0 < alloc < franchise.total_size_bytes:
            partial_franchise_remaining[franchise.id] = franchise.total_size_bytes - alloc

    # Unselected fitting suggestions that fit across remaining tail capacity (episode-safe)
    suggestions: list[UnselectedSuggestion] = []
    fitting_franchise_ids: list[str] = []
    fitting_season_ids: list[str] = []
    if last_disc_remaining > 0 and overflow_bytes == 0:
        for franchise in library.franchises:
            non_empty_seasons = [s for s in franchise.seasons if not s.is_empty and s.episodes]
            if not non_empty_seasons:
                continue

            for season in non_empty_seasons:
                if (
                    season.id not in selected_set
                    and _episodes_fit_tail(season.episodes, tail_caps)
                    and _respects_tail_franchise_cap(season.episodes, tail_discs, franchise.id)
                ):
                    fitting_season_ids.append(season.id)

            if any(s.id in selected_set for s in franchise.seasons):
                # Check unselected seasons of a partially selected franchise
                for season in non_empty_seasons:
                    if (
                        season.id not in selected_set
                        and _episodes_fit_tail(season.episodes, tail_caps)
                        and _respects_tail_franchise_cap(season.episodes, tail_discs, franchise.id)
                    ):
                        season_title = (
                            season.folder_name
                            if franchise.primary_title.lower() in season.folder_name.lower()
                            else f"{franchise.primary_title} — {season.folder_name}"
                        )
                        suggestions.append(
                            UnselectedSuggestion(
                                target_type="season",
                                target_id=season.id,
                                title=season_title,
                                size_bytes=season.total_size_bytes,
                                fit_ratio_percent=round((season.total_size_bytes / last_disc_remaining) * 100.0, 1),
                            )
                        )
            else:
                all_eps = [ep for s in non_empty_seasons for ep in s.episodes]
                if (
                    0 < franchise.total_size_bytes <= last_disc_remaining
                    and _episodes_fit_tail(all_eps, tail_caps)
                    and _respects_tail_franchise_cap(all_eps, tail_discs, franchise.id)
                ):
                    fitting_franchise_ids.append(franchise.id)
                    suggestions.append(
                        UnselectedSuggestion(
                            target_type="franchise",
                            target_id=franchise.id,
                            title=franchise.display_name,
                            size_bytes=franchise.total_size_bytes,
                            fit_ratio_percent=round((franchise.total_size_bytes / last_disc_remaining) * 100.0, 1),
                        )
                    )
        suggestions.sort(key=lambda s: s.size_bytes, reverse=True)
        suggestions = suggestions[:16]

    # Warnings
    warnings: list[str] = []
    max_cap = max(capacities) if capacities else 0
    for ep in overflow_episodes:
        if ep.size_bytes > max_cap:
            warnings.append(
                f"UNFITTABLE_EPISODE: '{ep.filename}' ({ep.size_bytes:,} B) exceeds the largest disc in your combo ({max_cap:,} B). Consider using BD (25 GB)."
            )
            break
    if overflow_bytes > 0:
        warnings.append(
            f"Overflow: {len(overflow_episodes)} episode(s) ({overflow_bytes:,} B) did not fit into the selected disc combo."
        )
    for d in planned_discs:
        if len(d.distinct_franchises) > 2:
            warnings.append(
                f"Disc {d.disc_index} has {len(d.distinct_franchises)} anime titles; DL_007 supports 2 featured titles or switch to multi-collage cover."
            )

    long_path_issues = find_long_path_issues_for_discs(
        planned_discs, library, settings.windows_host_root
    )
    if long_path_issues:
        warnings.append(
            f"LONG_PATH: {len(long_path_issues)} episode file(s) exceed CDBurnerXP's 259-character Windows path limit and may fail to load from .dxp."
        )

    return BurnPlan(
        plan_id=f"plan_{uuid.uuid4().hex[:10]}",
        discs=planned_discs,
        overflow_episodes=overflow_episodes,
        total_capacity_bytes=total_capacity,
        total_selected_bytes=total_selected,
        total_allocated_bytes=total_allocated,
        total_remaining_bytes=total_remaining,
        last_disc_remaining_bytes=last_disc_remaining,
        overflow_bytes=overflow_bytes,
        rest_of_library_bytes=rest_of_library,
        partial_franchise_remaining_bytes=partial_franchise_remaining,
        unselected_fitting_suggestions=suggestions,
        fitting_franchise_ids=fitting_franchise_ids,
        fitting_season_ids=fitting_season_ids,
        long_path_issues=long_path_issues,
        warnings=warnings,
    )


def suggest_combos(
    library: LibraryIndex,
    selected_season_ids: list[str],
    settings: AppSettings,
    excluded_episode_ids: list[str] | None = None,
) -> list[ComboSuggestion]:
    selected_set = set(selected_season_ids)
    excluded_set = set(excluded_episode_ids or [])
    total_selected = 0
    for f in library.franchises:
        for s in f.seasons:
            if s.id in selected_set and not s.is_empty:
                if excluded_set:
                    total_selected += sum(ep.size_bytes for ep in s.episodes if ep.id not in excluded_set)
                else:
                    total_selected += s.total_size_bytes
    if total_selected == 0:
        dvd_cap = settings.effective_capacity_bytes("DVD")
        return [
            ComboSuggestion(
                discs=["DVD"],
                label="1 DVD",
                total_capacity_bytes=dvd_cap,
                fill_percent=0.0,
                waste_bytes=dvd_cap,
                fits_all=True,
            )
        ]

    caps = {
        "CD": settings.effective_capacity_bytes("CD"),
        "DVD": settings.effective_capacity_bytes("DVD"),
        "BD": settings.effective_capacity_bytes("BD"),
    }

    candidates: list[list[MediaType]] = []
    # Single & multi DVD/CD combos up to 6 discs, plus 1-4 BD combos
    for n_bd in range(0, 5):
        for n_dvd in range(0, 7):
            for n_cd in range(0, 4):
                total_discs = n_bd + n_dvd + n_cd
                if total_discs == 0 or total_discs > 6:
                    continue
                if n_bd > 0 and (n_dvd > 0 or n_cd > 1):
                    continue
                combo: list[MediaType] = ["BD"] * n_bd + ["DVD"] * n_dvd + ["CD"] * n_cd
                candidates.append(combo)

    scored: list[ComboSuggestion] = []
    seen_labels: set[str] = set()
    for combo in candidates:
        cap = sum(caps[d] for d in combo)
        if cap < total_selected:
            continue
        waste = cap - total_selected
        fill_pct = round((total_selected / cap) * 100.0, 1)
        counts = {t: combo.count(t) for t in ("BD", "DVD", "CD") if combo.count(t) > 0}
        label = " + ".join(f"{cnt} {t}" for t, cnt in counts.items())
        if label in seen_labels:
            continue
        seen_labels.add(label)
        scored.append(
            ComboSuggestion(
                discs=combo,
                label=label,
                total_capacity_bytes=cap,
                fill_percent=fill_pct,
                waste_bytes=waste,
                fits_all=True,
            )
        )

    scored.sort(key=lambda c: (c.waste_bytes, len(c.discs)))
    # If selected size exceeds max generated combo, fallback to greedy BDs
    if not scored:
        bd_cap = caps["BD"]
        needed = max(1, (total_selected + bd_cap - 1) // bd_cap)
        combo = ["BD"] * needed
        cap = bd_cap * needed
        return [
            ComboSuggestion(
                discs=combo,
                label=f"{needed} BD",
                total_capacity_bytes=cap,
                fill_percent=round((total_selected / cap) * 100.0, 1),
                waste_bytes=cap - total_selected,
                fits_all=True,
            )
        ]
    return scored[:3]


@dataclass
class _RecommendUnit:
    franchise: AnimeFranchise
    seasons: list[SeasonEntry]
    size_bytes: int
    is_whole_franchise: bool


def _build_recommend_units(
    library: LibraryIndex,
    selected_set: set[str],
    max_budget: int,
    allow_partial_franchise_seasons: bool,
) -> list[_RecommendUnit]:
    """
    Build mutually-exclusive candidate units respecting franchise/season order:
    - For franchises with some seasons already selected: offer the next contiguous unselected season(s).
    - For unselected franchises: offer the whole franchise, plus (if allowed) contiguous season prefixes starting at index 0.
    """
    units: list[_RecommendUnit] = []
    for fr in library.franchises:
        non_empty = [s for s in fr.seasons if not s.is_empty and s.episodes]
        if not non_empty:
            continue

        selected_in_fr = [s for s in non_empty if s.id in selected_set]
        unselected_in_fr = [s for s in non_empty if s.id not in selected_set]
        if not unselected_in_fr:
            continue

        if selected_in_fr:
            # Offer the single next unselected season and all remaining unselected seasons
            first_unselected = unselected_in_fr[0]
            if 0 < first_unselected.total_size_bytes <= max_budget:
                units.append(
                    _RecommendUnit(
                        franchise=fr,
                        seasons=[first_unselected],
                        size_bytes=first_unselected.total_size_bytes,
                        is_whole_franchise=(len(unselected_in_fr) == 1),
                    )
                )
            if len(unselected_in_fr) > 1:
                rem_bytes = sum(s.total_size_bytes for s in unselected_in_fr)
                if 0 < rem_bytes <= max_budget:
                    units.append(
                        _RecommendUnit(
                            franchise=fr,
                            seasons=list(unselected_in_fr),
                            size_bytes=rem_bytes,
                            is_whole_franchise=True,
                        )
                    )
            continue

        whole_bytes = sum(s.total_size_bytes for s in non_empty)
        if 0 < whole_bytes <= max_budget:
            units.append(
                _RecommendUnit(
                    franchise=fr,
                    seasons=list(non_empty),
                    size_bytes=whole_bytes,
                    is_whole_franchise=True,
                )
            )
        if allow_partial_franchise_seasons and len(non_empty) > 1:
            # Contiguous prefix starting from the first season (S1, S1+S2, ...)
            acc: list[SeasonEntry] = []
            acc_bytes = 0
            for s in non_empty[:-1]:
                acc.append(s)
                acc_bytes += s.total_size_bytes
                if 0 < acc_bytes <= max_budget:
                    units.append(
                        _RecommendUnit(
                            franchise=fr,
                            seasons=list(acc),
                            size_bytes=acc_bytes,
                            is_whole_franchise=False,
                        )
                    )
    return units


def _best_pair_for_budget(
    units_asc: list[_RecommendUnit],
    excluded_fids: set[str],
    budget: int,
) -> tuple[_RecommendUnit, _RecommendUnit] | None:
    """Find the highest-sum disjoint-franchise pair fitting within `budget` in O(N)."""
    filtered = [u for u in units_asc if u.franchise.id not in excluded_fids and u.size_bytes <= budget]
    if len(filtered) < 2:
        return None
    lo = 0
    hi = len(filtered) - 1
    best_sum = -1
    best_pair: tuple[_RecommendUnit, _RecommendUnit] | None = None
    while lo < hi:
        u_lo = filtered[lo]
        u_hi = filtered[hi]
        tot = u_lo.size_bytes + u_hi.size_bytes
        if tot > budget:
            hi -= 1
            continue
        if u_lo.franchise.id == u_hi.franchise.id:
            if hi - 1 > lo and filtered[hi - 1].franchise.id != u_lo.franchise.id:
                cand_tot = u_lo.size_bytes + filtered[hi - 1].size_bytes
                if cand_tot <= budget and cand_tot > best_sum:
                    best_sum = cand_tot
                    best_pair = (u_lo, filtered[hi - 1])
            lo += 1
            continue
        if tot > best_sum:
            best_sum = tot
            best_pair = (u_lo, u_hi)
        lo += 1
    return best_pair


def recommend_content_for_discs(
    library: LibraryIndex,
    discs: list[MediaType],
    settings: AppSettings,
    already_selected_season_ids: list[str] | None = None,
    allow_partial_franchise_seasons: bool = False,
    limit: int = 4,
    offset: int = 0,
    max_options_per_anime: int = MAX_RECOMMENDATIONS_PER_ANIME,
    excluded_episode_ids: list[str] | None = None,
) -> list[RecommendedCompilation]:
    """
    Recommend optimal anime/season compilations to fill the chosen optical discs
    without overflow, respecting episode boundaries, franchise contiguity, and
    capping how many recommended options each anime franchise may appear in.
    """
    if not discs or limit <= 0:
        return []

    offset = max(0, offset)
    max_options_per_anime = max(1, max_options_per_anime)
    excluded_list = list(excluded_episode_ids or [])
    selected_init = list(already_selected_season_ids or [])

    base_plan = compute_burn_plan(
        library=library,
        selected_season_ids=selected_init,
        discs=discs,
        settings=settings,
        excluded_episode_ids=excluded_list,
    )
    if base_plan.overflow_bytes > 0:
        return []

    if excluded_list:
        active_sids = {seg.season_id for d in base_plan.discs for seg in d.segments}
        selected_init = [sid for sid in selected_init if sid in active_sids]

    selected_set = set(selected_init)
    total_cap = base_plan.total_capacity_bytes
    remaining_budget = max(0, total_cap - base_plan.total_selected_bytes)
    if remaining_budget <= 0:
        return []

    units = _build_recommend_units(
        library=library,
        selected_set=selected_set,
        max_budget=remaining_budget,
        allow_partial_franchise_seasons=allow_partial_franchise_seasons,
    )
    if not units:
        return []

    base_disc_franchises = [set(d.distinct_franchises) for d in base_plan.discs]
    base_total_fids = len({fid for s in base_disc_franchises for fid in s})
    max_stack_add = max(1, MAX_RECOMMENDED_ANIME_PER_DISC * len(discs) - base_total_fids)
    default_strat: Literal["max_fill", "top_up", "clean_cover", "compact_pack"] = (
        "top_up" if selected_set else "max_fill"
    )

    def _project_score(chosen_units: list[_RecommendUnit]) -> tuple[float, tuple[str, ...]]:
        added_bytes = sum(u.size_bytes for u in chosen_units)
        proj_total = base_plan.total_allocated_bytes + added_bytes
        fill_pct = round((proj_total / total_cap) * 100.0, 1) if total_cap > 0 else 0.0
        if len(discs) == 1:
            est_max_f = base_total_fids + len(chosen_units)
        else:
            est_max_f = max(1, (base_total_fids + len(chosen_units) + len(discs) - 1) // len(discs))
        whole_bonus = sum(1 for u in chosen_units if u.is_whole_franchise)
        rem_bytes = max(0, total_cap - proj_total)
        score = (
            fill_pct * 100.0
            + (150.0 if est_max_f <= 2 else 0.0)
            + whole_bonus * 25.0
            - rem_bytes / 1e9
        )
        tie_key = tuple(sorted(s.id for u in chosen_units for s in u.seasons))
        return score, tie_key

    def _greedy_candidates(
        ordered_units: list[_RecommendUnit],
        max_franchises_per_disc: int = MAX_RECOMMENDED_ANIME_PER_DISC,
    ) -> list[list[_RecommendUnit]]:
        combos: list[list[_RecommendUnit]] = []
        eff_per_disc = min(MAX_RECOMMENDED_ANIME_PER_DISC, max(1, max_franchises_per_disc))
        max_total_franchises = max(1, eff_per_disc * len(discs) - base_total_fids)

        for start_idx in range(min(len(ordered_units), 64)):
            chosen: list[_RecommendUnit] = []
            used_fids: set[str] = set()
            used_bytes = 0
            for u in ordered_units[start_idx:] + ordered_units[:start_idx]:
                if u.franchise.id in used_fids:
                    continue
                if len(used_fids) + 1 > max_total_franchises:
                    continue
                if used_bytes + u.size_bytes <= remaining_budget:
                    chosen.append(u)
                    used_fids.add(u.franchise.id)
                    used_bytes += u.size_bytes
            if chosen:
                combos.append(chosen)
        return combos

    def _generate_candidates(
        active_units: list[_RecommendUnit],
    ) -> list[tuple[float, tuple[str, ...], Literal["max_fill", "top_up", "clean_cover", "compact_pack"], list[_RecommendUnit]]]:
        by_size_desc = sorted(
            active_units,
            key=lambda u: (1 if u.is_whole_franchise else 0, u.size_bytes, u.franchise.id),
            reverse=True,
        )
        by_size_asc = sorted(
            active_units,
            key=lambda u: (0 if u.is_whole_franchise else 1, u.size_bytes, u.franchise.id),
        )
        units_pure_asc = sorted(active_units, key=lambda u: (u.size_bytes, u.franchise.id))

        raw_pools: list[tuple[Literal["max_fill", "top_up", "clean_cover", "compact_pack"], list[_RecommendUnit]]] = []

        # 1. Single-unit fits
        for u in by_size_desc:
            if u.size_bytes <= remaining_budget:
                raw_pools.append((default_strat, [u]))

        # 2. Pairwise candidates (keep top pairs overall + top pairs per active franchise)
        if max_stack_add >= 2:
            if len(by_size_desc) <= 180:
                pair_source = by_size_desc
            else:
                seen_src: set[tuple[str, ...]] = set()
                pair_source = []
                for u in [*by_size_desc[:120], *units_pure_asc[:60]]:
                    ukey = tuple(s.id for s in u.seasons)
                    if ukey not in seen_src:
                        seen_src.add(ukey)
                        pair_source.append(u)

            scored_pairs: list[tuple[float, tuple[str, ...], list[_RecommendUnit]]] = []
            for i, u1 in enumerate(pair_source):
                for u2 in pair_source[i + 1 :]:
                    if u1.franchise.id == u2.franchise.id:
                        continue
                    if u1.size_bytes + u2.size_bytes <= remaining_budget:
                        grp = [u1, u2]
                        sc, tk = _project_score(grp)
                        scored_pairs.append((sc, tk, grp))
            scored_pairs.sort(key=lambda item: (-item[0], item[1]))

            pair_strat: Literal["max_fill", "top_up", "clean_cover", "compact_pack"] = (
                "top_up" if selected_set else "clean_cover"
            )
            per_fid_pair_counts: dict[str, int] = {}
            kept_pair_sigs: set[tuple[str, ...]] = set()
            for idx_p, (_, tk, grp) in enumerate(scored_pairs):
                f1, f2 = grp[0].franchise.id, grp[1].franchise.id
                if idx_p < 250 or per_fid_pair_counts.get(f1, 0) < 3 or per_fid_pair_counts.get(f2, 0) < 3:
                    if tk not in kept_pair_sigs:
                        kept_pair_sigs.add(tk)
                        raw_pools.append((pair_strat, grp))
                        per_fid_pair_counts[f1] = per_fid_pair_counts.get(f1, 0) + 1
                        per_fid_pair_counts[f2] = per_fid_pair_counts.get(f2, 0) + 1

        # 3. Tight 3-title & 4-title packs via O(N) two-pointer search
        if max_stack_add >= 3:
            pack_strat: Literal["max_fill", "top_up", "clean_cover", "compact_pack"] = (
                "top_up" if selected_set else "compact_pack"
            )
            third_target = remaining_budget // 3
            third_sorted = sorted(active_units, key=lambda u: (abs(u.size_bytes - third_target), u.franchise.id))
            seed_singles: list[_RecommendUnit] = []
            seen_seed_sids: set[tuple[str, ...]] = set()
            for u in [*third_sorted[:15], *[u for u in by_size_desc if u.size_bytes <= int(remaining_budget * 0.85)][:20]]:
                ukey = tuple(s.id for s in u.seasons)
                if ukey not in seen_seed_sids:
                    seen_seed_sids.add(ukey)
                    seed_singles.append(u)
            for s1 in seed_singles:
                pair = _best_pair_for_budget(units_pure_asc, {s1.franchise.id}, remaining_budget - s1.size_bytes)
                if pair is not None:
                    raw_pools.append((pack_strat, [s1, pair[0], pair[1]]))

        if max_stack_add >= 4:
            pack_strat = "top_up" if selected_set else "compact_pack"
            half_target = remaining_budget // 2
            mid_pairs: list[tuple[int, list[_RecommendUnit]]] = []
            quarter_target = remaining_budget // 4
            q_units = sorted(active_units, key=lambda u: (abs(u.size_bytes - quarter_target), u.franchise.id))[:30]
            for i, u1 in enumerate(q_units):
                for u2 in q_units[i + 1 :]:
                    if u1.franchise.id == u2.franchise.id:
                        continue
                    tot = u1.size_bytes + u2.size_bytes
                    if tot <= int(remaining_budget * 0.75):
                        mid_pairs.append((abs(tot - half_target), [u1, u2]))
            mid_pairs.sort(key=lambda item: item[0])
            for _, seed_pair in mid_pairs[:25]:
                s1, s2 = seed_pair
                rem = remaining_budget - s1.size_bytes - s2.size_bytes
                pair = _best_pair_for_budget(units_pure_asc, {s1.franchise.id, s2.franchise.id}, rem)
                if pair is not None:
                    raw_pools.append((pack_strat, [s1, s2, pair[0], pair[1]]))

            # Also keep greedy extension from quarter-sized seeds for >4-title multi-disc stacks
            for q_seed in q_units[:8]:
                cur = [q_seed]
                cur_fids = {q_seed.franchise.id}
                cur_bytes = q_seed.size_bytes
                while len(cur) < min(max_stack_add, MAX_RECOMMENDED_ANIME_PER_DISC * len(discs)):
                    rem = remaining_budget - cur_bytes
                    nxt = next(
                        (u for u in by_size_desc if u.franchise.id not in cur_fids and u.size_bytes <= rem),
                        None,
                    )
                    if nxt is None:
                        break
                    cur.append(nxt)
                    cur_fids.add(nxt.franchise.id)
                    cur_bytes += nxt.size_bytes
                if len(cur) >= 3:
                    raw_pools.append((pack_strat, cur))

        # 4. Multi-disc / general greedy packs
        for grp in _greedy_candidates(by_size_desc, max_franchises_per_disc=MAX_RECOMMENDED_ANIME_PER_DISC):
            raw_pools.append((default_strat, grp))
        for grp in _greedy_candidates(by_size_desc, max_franchises_per_disc=3):
            raw_pools.append((default_strat, grp))
        for grp in _greedy_candidates(by_size_desc, max_franchises_per_disc=2):
            raw_pools.append(("top_up" if selected_set else "clean_cover", grp))
        for grp in _greedy_candidates(by_size_asc, max_franchises_per_disc=MAX_RECOMMENDED_ANIME_PER_DISC):
            raw_pools.append(("top_up" if selected_set else "compact_pack", grp))

        deduped: list[
            tuple[float, tuple[str, ...], Literal["max_fill", "top_up", "clean_cover", "compact_pack"], list[_RecommendUnit]]
        ] = []
        seen_local: set[frozenset[str]] = set()
        for strat, grp in raw_pools:
            added_ids = [s.id for u in grp for s in u.seasons]
            if not added_ids:
                continue
            fkey = frozenset([*selected_init, *added_ids])
            if fkey in seen_season_sets or fkey in seen_local:
                continue
            seen_local.add(fkey)
            sc, tk = _project_score(grp)
            deduped.append((sc, tk, strat, grp))

        deduped.sort(key=lambda item: (-item[0], item[1]))
        return deduped

    def _verify_candidate(
        strat: Literal["max_fill", "top_up", "clean_cover", "compact_pack"],
        chosen_units: list[_RecommendUnit],
    ) -> tuple[float, RecommendedCompilation, set[str]] | None:
        added_ids = [s.id for u in chosen_units for s in u.seasons]
        merged_ids = list(dict.fromkeys([*selected_init, *added_ids]))
        trial_plan = compute_burn_plan(
            library=library,
            selected_season_ids=merged_ids,
            discs=discs,
            settings=settings,
            excluded_episode_ids=excluded_list,
        )
        if trial_plan.overflow_bytes > 0:
            return None

        # Strictly reject any candidate that pushes any updated disc above 4 distinct anime franchises
        for d_idx, d in enumerate(trial_plan.discs):
            prev_fids = base_disc_franchises[d_idx] if d_idx < len(base_disc_franchises) else set()
            cur_fids = set(d.distinct_franchises)
            if (cur_fids - prev_fids) and len(cur_fids) > MAX_RECOMMENDED_ANIME_PER_DISC:
                return None

        added_bytes = sum(u.size_bytes for u in chosen_units)
        if added_bytes <= 0:
            return None

        fill_pct = round((trial_plan.total_allocated_bytes / total_cap) * 100.0, 1) if total_cap > 0 else 0.0
        discs_used = sum(1 for d in trial_plan.discs if d.used_bytes > 0)
        max_f_on_disc = max((len(d.distinct_franchises) for d in trial_plan.discs), default=0)
        whole_bonus = sum(1 for u in chosen_units if u.is_whole_franchise)

        fr_names = list(dict.fromkeys(u.franchise.primary_title for u in chosen_units))
        if selected_set:
            label = f"Top-Up Pack (+{len(fr_names)} {'title' if len(fr_names) == 1 else 'titles'} · {fill_pct}% full)"
        elif strat == "clean_cover" and max_f_on_disc <= 2:
            label = f"Clean Cover Match ({len(fr_names)} {'title' if len(fr_names) == 1 else 'titles'} · {fill_pct}% full)"
        elif strat == "compact_pack" and len(fr_names) >= 3:
            label = f"Compact Multi-Title ({len(fr_names)} titles · {fill_pct}% full)"
        else:
            label = f"Best Capacity Fill ({len(fr_names)} {'title' if len(fr_names) == 1 else 'titles'} · {fill_pct}% full)"

        notes: list[str] = []
        if max_f_on_disc <= 2 and discs_used > 0:
            notes.append("Fits single or dual-split Epson covers cleanly")
        elif max_f_on_disc <= MAX_RECOMMENDED_ANIME_PER_DISC and discs_used > 0:
            notes.append("Up to 4 anime per disc (Multi Collage compatible)")
        if any(not u.is_whole_franchise for u in chosen_units):
            notes.append("Includes partial-franchise season selection")

        digest = hashlib.sha1(",".join(sorted(merged_ids)).encode("utf-8")).hexdigest()[:8]
        rec = RecommendedCompilation(
            id=f"rec_{digest}",
            title=label,
            selected_season_ids=merged_ids,
            added_season_ids=added_ids,
            franchise_names=fr_names,
            total_bytes=trial_plan.total_allocated_bytes,
            added_bytes=added_bytes,
            total_capacity_bytes=total_cap,
            fill_percent=fill_pct,
            remaining_bytes=trial_plan.total_remaining_bytes,
            disc_count_used=discs_used,
            strategy=strat,
            notes=notes,
        )
        rank_score = (
            fill_pct * 100.0
            + (150.0 if max_f_on_disc <= 2 else 0.0)
            + whole_bonus * 25.0
            - trial_plan.total_remaining_bytes / 1e9
        )
        added_fids = {u.franchise.id for u in chosen_units}
        return (rank_score, rec, added_fids)

    verified_pool: list[tuple[float, RecommendedCompilation, set[str]]] = []
    seen_season_sets: set[frozenset[str]] = set()
    seen_title_sigs: set[tuple[str, ...]] = set()
    franchise_counts: dict[str, int] = {}
    out: list[RecommendedCompilation] = []

    target_total = offset + limit
    need_refresh = True
    wave_idx = 0

    while len(out) < target_total:
        last_refresh_evals = 0
        if need_refresh:
            active_units = [
                u for u in units if franchise_counts.get(u.franchise.id, 0) < max_options_per_anime
            ]
            if active_units:
                unseen = _generate_candidates(active_units)
                verify_target = 45 if wave_idx == 0 else 25
                max_evals = 70 if wave_idx == 0 else 45
                verified_in_wave = 0
                for _, _, strat, grp in unseen:
                    added_ids = [s.id for u in grp for s in u.seasons]
                    fkey = frozenset([*selected_init, *added_ids])
                    if fkey in seen_season_sets:
                        continue
                    seen_season_sets.add(fkey)
                    last_refresh_evals += 1
                    res = _verify_candidate(strat, grp)
                    if res is not None:
                        verified_pool.append(res)
                        verified_in_wave += 1
                    if verified_in_wave >= verify_target or last_refresh_evals >= max_evals:
                        break
                verified_pool.sort(
                    key=lambda item: (-item[0], tuple(sorted(item[1].selected_season_ids)))
                )
                wave_idx += 1
            need_refresh = False

        # Pick highest-ranked eligible compilation respecting max_options_per_anime
        chosen_idx: int | None = None
        fallback_idx: int | None = None
        for idx, (_, rec, added_fids) in enumerate(verified_pool):
            if not all(franchise_counts.get(fid, 0) < max_options_per_anime for fid in added_fids):
                continue
            sig = tuple(sorted(rec.franchise_names))
            if sig not in seen_title_sigs:
                chosen_idx = idx
                break
            if fallback_idx is None:
                fallback_idx = idx

        pick_idx = chosen_idx if chosen_idx is not None else fallback_idx
        if pick_idx is None:
            if last_refresh_evals > 0:
                need_refresh = True
                continue
            break

        _, picked_rec, picked_fids = verified_pool.pop(pick_idx)
        out.append(picked_rec)
        seen_title_sigs.add(tuple(sorted(picked_rec.franchise_names)))

        hit_cap = False
        for fid in picked_fids:
            franchise_counts[fid] = franchise_counts.get(fid, 0) + 1
            if franchise_counts[fid] >= max_options_per_anime:
                hit_cap = True
        if hit_cap:
            need_refresh = True

    return out[offset : offset + limit]
