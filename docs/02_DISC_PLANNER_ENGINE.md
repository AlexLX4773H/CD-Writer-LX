# 02 — Disc Planner Engine & Capacity Math Specification

## 1. Single-Layer Optical Media Constants

Only single-layer optical discs are supported (no DVD-9 / DVD-DL, no BD-50 / BD-DL). Raw advertised capacities use decimal GB/MB, while operating systems and optical filesystems (ISO 9660 + Joliet / UDF 1.02 / UDF 2.50) consume metadata overhead.

| Media Type | Code | Advertised Capacity | Exact Raw Bytes (2048-byte sectors) | Default Safe Usable Limit | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **CD-R** | `CD` | 700 MB | 737,280,000 B (703.1 MiB) | **700,000,000 B (~667.6 MiB)** | ~5% safety margin for ISO/UDF + lead-in/out. |
| **DVD-R / DVD+R (DVD-5)** | `DVD` | 4.7 GB | 4,700,372,992 B (4,482.6 MiB) | **4,620,000,000 B (~4,406 MiB / 4.30 GiB)** | Matches CDBurnerXP's safe green bar (~4.38 GiB raw minus ~76 MiB overhead). |
| **BD-R (BD-25)** | `BD` | 25 GB | 25,025,314,816 B (23,866 MiB) | **24,200,000,000 B (~23,079 MiB / 22.54 GiB)** | Accounts for UDF 2.50 + BD spare area/defect management. |

> **Configurable Safety Margin**: Expose a `safety_margin_percent` setting (default `1.5%` on top of filesystem overhead, or customizable per media type in Settings) so the user can fine-tune exact cutoffs if their specific blank discs hold slightly more or less.

---

## 2. Disc Combination Presets & Custom Mixes

Users can select either a quick preset or build any custom ordered list of discs:

- Quick Presets:
  - `1 DVD` (`[DVD]`)
  - `2 DVD` (`[DVD, DVD]`)
  - `3 DVD` (`[DVD, DVD, DVD]`)
  - `1 DVD + 1 CD` (`[DVD, CD]`)
  - `2 DVD + 1 CD` (`[DVD, DVD, CD]`)
  - `1 BD` (`[BD]`)
  - `2 BD` (`[BD, BD]`)
- Custom Builder: Add/remove/reorder any sequence of `CD`, `DVD`, `BD` discs.
- **Auto-Suggest Combo Helper**: Given the user's currently selected anime total size $S$, compute the top 3 lowest-waste single-layer combinations (e.g., if $S = 4.9\text{ GB}$, suggest `1 DVD + 1 CD` [~92% fill] alongside `2 DVD` [~53% fill]).

---

## 3. User-Driven Selection & Live Size Metrics

The user controls which anime/seasons are selected for burning. For any active selection and chosen disc combo, the planner computes and returns real-time metrics for the UI:

| Metric | Definition | UI Purpose |
| :--- | :--- | :--- |
| `total_disc_capacity_bytes` | Sum of usable capacity across all discs in the chosen combo. | Denominator for overall fill bar. |
| `selected_size_bytes` | Sum of `size_bytes` of all selected seasons/franchises. | Numerator for overall fill bar. |
| `size_remaining_bytes` | `max(0, total_disc_capacity_bytes - allocated_bytes)` (and per-disc remaining bytes on the last active disc). | Shows exact free space still available to fill. |
| `overflow_bytes` | `max(0, selected_size_bytes - allocated_bytes)` (bytes of selected anime that did NOT fit into the chosen disc combo). | Alerts user if they need another disc (e.g., "+1 CD" or "+1 DVD"). |
| `rest_of_library_bytes` | `library.total_size_bytes - selected_size_bytes` (total size of all unselected anime remaining in the collection). | Tracks how much of the collection is still unburned. |
| `unselected_fitting_suggestions` | Top unselected seasons/franchises whose `total_size_bytes <= last_disc_remaining_bytes`, sorted by closest fit. | Helps the user effortlessly top up remaining disc space! |

---

## 4. Core Packing Algorithm (Episode-Safe & Franchise-Contiguous)

### 4.1 Hard Constraints
1. **Strict Episode Order**: Episodes inside a season are consumed in exact index order `0, 1, 2, ..., N-1`. Never skip an episode to fit a smaller later episode.
2. **Episode-Boundary Cutoffs Only**: If episode `i` does not fit in the remaining bytes of Disc `d`, close Disc `d` after episode `i-1` and place episode `i` at the start of Disc `d+1`.
3. **Franchise Contiguity (No Interleaving)**: All selected seasons belonging to the same `franchise_id` are grouped into a single ordered **Franchise Block** (e.g., `[S1, S2, S3, OVA]`). A different anime may **NEVER** be placed between two seasons of the same franchise.
4. **Season Preservation Preference**: Between *different* franchises, the planner may order the selected Franchise Blocks to minimize unnecessary mid-season splits and maximize disc utilization — while keeping every Franchise Block internally untouched and contiguous.

### 4.2 Algorithm Steps

```text
Input:
  - selected_franchises: list of FranchiseBlock (each containing ordered seasons -> ordered episodes)
  - discs: list of DiscSpec (e.g., [DVD, DVD, CD])
  - lock_franchise_order: bool (default False; True if user manually dragged franchises into a fixed order)

Step 1: Franchise Ordering (when lock_franchise_order == False)
  - If len(selected_franchises) <= 8:
      Evaluate all permutations (or branch-and-bound) using the sequential packer below
      and score each layout to pick the optimal franchise order.
  - If len(selected_franchises) > 8:
      Sort FranchiseBlocks descending by total_size_bytes (First-Fit-Decreasing at franchise level,
      never splitting or interleaving a franchise), then run local pairwise swap optimization (2-opt)
      for up to 200 iterations to maximize score.

Step 2: Deterministic Sequential Packing (pack_sequence(franchise_order, discs))
  - Initialize disc_idx = 0, current_disc_used = 0
  - For each franchise in franchise_order:
      For each season in franchise.seasons:
          # Soft check: if the entire season fits on the NEXT disc cleanly AND
          # starting it on the current disc would leave <= 1 episode on the current disc
          # (configurable `avoid_orphan_single_episode` = True), optionally check if
          # advancing to next disc still fits all remaining content without overflow.
          For each episode in season.episodes:
              While disc_idx < len(discs) and (current_disc_used + episode.size_bytes > discs[disc_idx].usable_bytes):
                  disc_idx += 1
                  current_disc_used = 0
              If disc_idx >= len(discs):
                  Mark episode (and all subsequent episodes) as OVERFLOW (unallocated).
                  Break
              Assign episode to discs[disc_idx]
              current_disc_used += episode.size_bytes
```

### 4.3 Scoring Function for Franchise Ordering
When comparing candidate orderings of different franchises (never breaking franchise contiguity):
1. **Minimize `overflow_bytes`** (highest weight: `-1e12 * overflow_bytes`) — fitting everything is top priority.
2. **Minimize `mid_season_splits`** (`-1e6 * count_of_seasons_split_across_discs`) — prefer keeping whole seasons intact on a single disc.
3. **Minimize `mixed_anime_discs`** (`-1e4 * count_of_discs_with_more_than_2_franchises`) — strongly prefer 1 or 2 anime per disc so Epson `DL_001` and `DL_007` cover templates apply cleanly!
4. **Minimize `discs_used`** (`-1e3 * used_disc_count`) — don't waste an extra disc if fewer suffice.
5. **Maximize `balance / fill_ratio`** (`+10 * avg_fill_ratio_of_used_discs`).

---

## 5. Edge Cases to Handle

- **Single Episode Larger Than Disc**: E.g., `Your Name (4K UHD)` might be 6 GB -> cannot fit on a single 4.7 GB DVD-5. Planner immediately flags a clear `UNFITTABLE_EPISODE` warning recommending `BD` (25 GB) instead.
- **2-Anime Cover Limit Awareness**: Epson's standard split disc template (`DL_007`) holds 2 anime. If a user packs 3+ short anime onto a single BD-25, the planner allows it and notifies the Cover Generator (which supports selecting the primary 2 anime for `DL_007` or using a multi-tile layout).
- **Manual Override**: Allow the user in the UI to lock franchise order (drag-and-drop) or manually force a "Start on Next Disc" break before a specific franchise/season, re-running the live capacity math immediately.

---

## 6. Planner Output Data Model

```python
class DiscSegment(BaseModel):
    franchise_id: str
    franchise_name: str
    season_id: str
    season_folder_name: str
    season_number: int
    kind: Literal["season", "movie", "ova", "special"]
    episodes: list[EpisodeItem]
    segment_size_bytes: int
    is_partial_season: bool             # True if season is split across discs
    ep_start: float                     # First episode in this segment
    ep_end: float                       # Last episode in this segment

class PlannedDisc(BaseModel):
    disc_index: int                     # 1-based (Disc 1, Disc 2, ...)
    media_type: Literal["CD", "DVD", "BD"]
    usable_capacity_bytes: int
    used_bytes: int
    remaining_bytes: int
    fill_percent: float
    segments: list[DiscSegment]
    distinct_franchises: list[str]      # Unique franchise_ids on this disc
    suggested_label_text: dict[str, str | None]  # franchise_id -> e.g. "1.1 - 2.8"

class BurnPlan(BaseModel):
    plan_id: str
    discs: list[PlannedDisc]
    overflow_episodes: list[EpisodeItem]
    total_capacity_bytes: int
    total_selected_bytes: int
    total_allocated_bytes: int
    total_remaining_bytes: int
    overflow_bytes: int
    rest_of_library_bytes: int
    warnings: list[str]
```
