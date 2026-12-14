from __future__ import annotations

import itertools
import uuid
from dataclasses import dataclass

from app.config import MediaType
from app.db.store import AppSettings
from app.models.library import AnimeFranchise, EpisodeItem, LibraryIndex, SeasonEntry
from app.models.planner import (
    BurnPlan,
    ComboSuggestion,
    DiscSegment,
    PlannedDisc,
    UnselectedSuggestion,
)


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
) -> BurnPlan:
    selected_set = set(selected_season_ids)
    forced_set = set(forced_breaks or [])
    capacities = [settings.effective_capacity_bytes(d) for d in discs]

    # Build contiguous franchise blocks preserving season order within each franchise
    blocks_by_fid: dict[str, _FranchiseBlock] = {}
    ordered_fids: list[str] = []
    for franchise in library.franchises:
        sel_seasons = [s for s in franchise.seasons if s.id in selected_set and not s.is_empty and s.episodes]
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
        segs_by_fid: dict[str, list[DiscSegment]] = {}

        for b in disc_builders[idx]:
            if b.franchise.id not in distinct_fids:
                distinct_fids.append(b.franchise.id)
            total_season_eps = len(season_lookup[b.season.id].episodes)
            is_partial = len(b.episodes) < total_season_eps
            seg = DiscSegment(
                franchise_id=b.franchise.id,
                franchise_name=b.franchise.display_name,
                season_id=b.season.id,
                season_folder_name=b.season.folder_name,
                season_relative_dir=b.season.relative_dir,
                season_container_dir=b.season.container_dir,
                season_mtime=b.episodes[0].mtime if b.episodes else "",
                season_number=b.season.season_number,
                kind=b.season.kind,
                episodes=b.episodes,
                segment_size_bytes=sum(e.size_bytes for e in b.episodes),
                is_partial_season=is_partial,
                ep_start=b.episodes[0].episode_number,
                ep_end=b.episodes[-1].episode_number,
            )
            segments.append(seg)
            segs_by_fid.setdefault(b.franchise.id, []).append(seg)

        suggested_labels: dict[str, str | None] = {
            fid: _format_label_for_franchise_segments(segs)
            for fid, segs in segs_by_fid.items()
        }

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
            )
        )

    total_capacity = sum(capacities)
    total_selected = sum(b.total_size_bytes for b in blocks)
    total_allocated = sum(disc_used)
    total_remaining = max(0, total_capacity - total_allocated)
    overflow_bytes = sum(e.size_bytes for e in overflow_episodes)
    rest_of_library = max(0, library.total_size_bytes - total_selected)

    # Last active disc remaining bytes (or last disc if empty)
    active_discs = [d for d in planned_discs if d.used_bytes > 0]
    if active_discs:
        last_disc_remaining = active_discs[-1].remaining_bytes
    elif planned_discs:
        last_disc_remaining = planned_discs[0].usable_capacity_bytes
    else:
        last_disc_remaining = 0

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

    # Unselected fitting suggestions that fit inside last_disc_remaining
    suggestions: list[UnselectedSuggestion] = []
    if last_disc_remaining > 0 and overflow_bytes == 0:
        for franchise in library.franchises:
            if any(s.id in selected_set for s in franchise.seasons):
                # Check unselected seasons of a partially selected franchise
                for season in franchise.seasons:
                    if season.id not in selected_set and not season.is_empty and 0 < season.total_size_bytes <= last_disc_remaining:
                        suggestions.append(
                            UnselectedSuggestion(
                                target_type="season",
                                target_id=season.id,
                                title=season.folder_name,
                                size_bytes=season.total_size_bytes,
                                fit_ratio_percent=round((season.total_size_bytes / last_disc_remaining) * 100.0, 1),
                            )
                        )
            else:
                if 0 < franchise.total_size_bytes <= last_disc_remaining:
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
        suggestions = suggestions[:10]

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
        warnings=warnings,
    )


def suggest_combos(
    library: LibraryIndex,
    selected_season_ids: list[str],
    settings: AppSettings,
) -> list[ComboSuggestion]:
    selected_set = set(selected_season_ids)
    total_selected = sum(
        s.total_size_bytes
        for f in library.franchises
        for s in f.seasons
        if s.id in selected_set and not s.is_empty
    )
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
