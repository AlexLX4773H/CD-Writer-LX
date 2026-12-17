from app.db.store import AppSettings
from app.models.library import AnimeFranchise, EpisodeItem, LibraryIndex, SeasonEntry
from app.services.planner import compute_burn_plan, recommend_content_for_discs, suggest_combos


def _make_ep(sid: str, num: int, size_bytes: int) -> EpisodeItem:
    return EpisodeItem(
        id=f"{sid}_e{num}",
        filename=f"{sid} - {num:02d}.mkv",
        relative_path=f"Anime_1/{sid}/{sid} - {num:02d}.mkv",
        container_path=f"/media/anime/Anime_1/{sid}/{sid} - {num:02d}.mkv",
        size_bytes=size_bytes,
        mtime="2026-01-01 00:00:00",
        episode_number=float(num),
        season_number=1,
    )


def _make_franchise(fid: str, title: str, seasons_spec: list[tuple[int, int, int]]) -> AnimeFranchise:
    """seasons_spec: [(season_num, ep_count, bytes_per_ep)]"""
    seasons: list[SeasonEntry] = []
    for snum, ep_count, ep_bytes in seasons_spec:
        sid = f"{fid}_s{snum}"
        eps = []
        for i in range(1, ep_count + 1):
            ep = _make_ep(sid, i, ep_bytes)
            ep.season_number = snum
            eps.append(ep)
        seasons.append(
            SeasonEntry(
                id=sid,
                franchise_id=fid,
                bucket="Anime_1",
                folder_name=title if snum == 1 else f"{title} Season {snum}",
                relative_dir=f"Anime_1/{title}" if snum == 1 else f"Anime_1/{title} Season {snum}",
                container_dir=f"/media/anime/Anime_1/{title}",
                primary_title=title,
                season_number=snum,
                kind="season",
                episodes=eps,
                total_size_bytes=ep_count * ep_bytes,
                episode_count=ep_count,
            )
        )
    return AnimeFranchise(
        id=fid,
        primary_title=title,
        display_name=title,
        seasons=seasons,
        total_size_bytes=sum(s.total_size_bytes for s in seasons),
        total_episodes=sum(s.episode_count for s in seasons),
    )


def _build_lib(franchises: list[AnimeFranchise]) -> LibraryIndex:
    return LibraryIndex(
        scanned_at="2026-01-01T00:00:00Z",
        container_root="/media/anime",
        franchises=franchises,
        total_size_bytes=sum(f.total_size_bytes for f in franchises),
        total_franchises=len(franchises),
        total_seasons=sum(len(f.seasons) for f in franchises),
        total_episodes=sum(f.total_episodes for f in franchises),
    )


def test_episode_boundary_cutoffs_and_strict_order():
    settings = AppSettings()
    # 12 episodes * 450 MB = 5.4 GB -> 10 eps (4.5 GB) fit on DVD (4.62 GB), 2 eps go to CD (0.9 GB -> wait: 2*450MB=900MB, so use 300MB/ep? Let's use 400MB * 12 = 4.8GB)
    # 400_000_000 * 11 = 4_400_000_000 <= 4_620_000_000; 12th ep = 400_000_000 -> goes to CD (700M)!
    f1 = _make_franchise("paladin", "Faraway Paladin", [(1, 12, 400_000_000)])
    f_unselected = _make_franchise("other", "Other Show", [(1, 1, 200_000_000)])
    lib = _build_lib([f1, f_unselected])

    plan = compute_burn_plan(lib, ["paladin_s1"], ["DVD", "CD"], settings)
    assert plan.overflow_bytes == 0
    assert plan.total_selected_bytes == 4_800_000_000
    assert plan.total_allocated_bytes == 4_800_000_000
    assert plan.rest_of_library_bytes == 200_000_000

    d1, d2 = plan.discs
    assert [e.episode_number for e in d1.segments[0].episodes] == list(range(1, 12))
    assert [e.episode_number for e in d2.segments[0].episodes] == [12.0]
    assert d1.segments[0].is_partial_season is True
    assert d2.segments[0].is_partial_season is True
    assert d1.suggested_label_text["paladin"] == "1.1 - 1.11"
    assert d2.suggested_label_text["paladin"] == "1.12 - 1.12"
    assert any(s.target_id == "other" for s in plan.unselected_fitting_suggestions)


def test_franchise_contiguity_never_interleaved():
    settings = AppSettings()
    # Franchise A has S1 (2.5 GB) + S2 (2.5 GB) = 5.0 GB across Disc 1 & Disc 2.
    # Franchise B is 1.5 GB (fits cleanly in Disc 1's remaining 2.12 GB if it were interleaved, which MUST NOT happen!)
    fa = _make_franchise("iruma", "Mairimashita Iruma", [(1, 5, 500_000_000), (2, 5, 500_000_000)])
    fb = _make_franchise("short", "Short Anime", [(1, 3, 500_000_000)])
    lib = _build_lib([fa, fb])

    plan = compute_burn_plan(
        lib,
        ["iruma_s1", "iruma_s2", "short_s1"],
        ["DVD", "DVD"],
        settings,
        lock_franchise_order=True,
    )
    assert plan.overflow_bytes == 0
    # Disc 1 must have Iruma S1 + part of Iruma S2 (NOT Short Anime squeezed in between S1 and S2!)
    d1_fids = [s.franchise_id for s in plan.discs[0].segments]
    assert all(fid == "iruma" for fid in d1_fids)
    assert plan.discs[0].suggested_label_text["iruma"] == "1.1 - 2.4"


def test_never_skip_large_episode_to_pull_later_smaller_episode():
    settings = AppSettings()
    # Episode 1 = 3.0 GB, Episode 2 = 2.0 GB (total 5 GB, won't fit together on DVD), Episode 3 = 0.5 GB
    # On Disc 1 (4.62 GB): Ep 1 (3.0 GB) fits. Ep 2 (2.0 GB) doesn't fit. Ep 3 (0.5 GB) MUST NOT jump ahead onto Disc 1!
    ep1 = _make_ep("s1", 1, 3_000_000_000)
    ep2 = _make_ep("s1", 2, 2_000_000_000)
    ep3 = _make_ep("s1", 3, 500_000_000)
    season = SeasonEntry(
        id="s1",
        franchise_id="f1",
        bucket="Anime_1",
        folder_name="Test",
        relative_dir="Anime_1/Test",
        container_dir="/media/anime/Anime_1/Test",
        primary_title="Test",
        season_number=1,
        kind="season",
        episodes=[ep1, ep2, ep3],
        total_size_bytes=5_500_000_000,
        episode_count=3,
    )
    f = AnimeFranchise(
        id="f1",
        primary_title="Test",
        display_name="Test",
        seasons=[season],
        total_size_bytes=season.total_size_bytes,
        total_episodes=3,
    )
    lib = _build_lib([f])
    plan = compute_burn_plan(lib, ["s1"], ["DVD", "DVD"], settings)
    assert [e.episode_number for e in plan.discs[0].segments[0].episodes] == [1.0]
    assert [e.episode_number for e in plan.discs[1].segments[0].episodes] == [2.0, 3.0]


def test_unfittable_episode_warning_and_combo_suggestions():
    settings = AppSettings()
    # 6 GB 4K movie exceeds 4.62 GB DVD
    f = _make_franchise("yourname", "Your Name", [(1, 1, 6_000_000_000)])
    lib = _build_lib([f])

    plan = compute_burn_plan(lib, ["yourname_s1"], ["DVD"], settings)
    assert plan.overflow_bytes == 6_000_000_000
    assert any("UNFITTABLE_EPISODE" in w for w in plan.warnings)

    # Combo suggester for 4.9 GB prefers 1 DVD + 1 CD over 2 DVD
    f_combo = _make_franchise("c1", "Combo Test", [(1, 10, 490_000_000)])
    lib2 = _build_lib([f_combo])
    combos = suggest_combos(lib2, ["c1_s1"], settings)
    assert combos[0].discs == ["DVD", "CD"]
    assert combos[0].label == "1 DVD + 1 CD"


def test_recommend_content_for_discs_full_and_top_up():
    settings = AppSettings()
    # DVD capacity = 4.62 GB
    fa = _make_franchise("a", "Show A", [(1, 6, 400_000_000)])   # 2.4 GB
    fb = _make_franchise("b", "Show B", [(1, 5, 420_000_000)])   # 2.1 GB -> A+B = 4.5 GB (97.4% of DVD!)
    fc = _make_franchise("c", "Show C", [(1, 10, 500_000_000)])  # 5.0 GB -> too big for 1 DVD
    fd = _make_franchise("d", "Show D", [(1, 2, 100_000_000)])   # 0.2 GB
    lib = _build_lib([fa, fb, fc, fd])

    recs = recommend_content_for_discs(lib, ["DVD"], settings)
    assert len(recs) >= 1
    top = recs[0]
    assert top.total_bytes <= 4_620_000_000
    assert top.fill_percent >= 90.0
    assert "Show C" not in top.franchise_names
    # Verify exact zero-overflow when fed into compute_burn_plan
    verified = compute_burn_plan(lib, top.selected_season_ids, ["DVD"], settings)
    assert verified.overflow_bytes == 0

    # Top-up mode when Show A is already selected
    top_ups = recommend_content_for_discs(lib, ["DVD"], settings, already_selected_season_ids=["a_s1"])
    assert len(top_ups) >= 1
    assert "a_s1" in top_ups[0].selected_season_ids
    assert "b_s1" in top_ups[0].added_season_ids


def test_adding_empty_trailing_disc_refreshes_fitting_suggestions():
    settings = AppSettings()
    # Selected show uses 3.2 GB of Disc 1 (1.42 GB left on Disc 1).
    f_sel = _make_franchise("sel", "Selected Show", [(1, 8, 400_000_000)])     # 3.2 GB
    # Candidate show is 4.8 GB (12 * 400 MB): does NOT fit on 1 DVD alone, DOES fit when Disc 2 (DVD) is added!
    f_big = _make_franchise("big", "Big Fitting Show", [(1, 12, 400_000_000)])  # 4.8 GB
    lib = _build_lib([f_sel, f_big])

    plan_1 = compute_burn_plan(lib, ["sel_s1"], ["DVD"], settings)
    assert plan_1.last_disc_remaining_bytes == 1_420_000_000
    assert "big" not in plan_1.fitting_franchise_ids

    # Adding a second DVD increases tail remaining space to 1.42 GB + 4.62 GB = 6.04 GB and includes Big Fitting Show!
    plan_2 = compute_burn_plan(lib, ["sel_s1"], ["DVD", "DVD"], settings)
    assert plan_2.last_disc_remaining_bytes == 1_420_000_000 + 4_620_000_000
    assert "big" in plan_2.fitting_franchise_ids
    assert any(s.target_id == "big" for s in plan_2.unselected_fitting_suggestions)


def test_recommend_caps_at_4_anime_per_disc_and_guards_fitting():
    settings = AppSettings()
    # 10 small franchises (~1.5 GB each) + 4 medium (~5.5 GB each) evaluated on 1 BD (24.2 GB) and 2 BD
    franchises = [
        _make_franchise(f"small_{i}", f"Small Anime {i}", [(1, 3, 500_000_000)])
        for i in range(1, 11)
    ] + [
        _make_franchise(f"med_{i}", f"Medium Anime {i}", [(1, 11, 500_000_000)])
        for i in range(1, 5)
    ]
    lib = _build_lib(franchises)

    recs_1bd = recommend_content_for_discs(lib, ["BD"], settings)
    assert len(recs_1bd) >= 1
    for rec in recs_1bd:
        assert len(rec.franchise_names) <= 4
        plan = compute_burn_plan(lib, rec.selected_season_ids, ["BD"], settings)
        assert plan.overflow_bytes == 0
        assert all(len(d.distinct_franchises) <= 4 for d in plan.discs)

    recs_2bd = recommend_content_for_discs(lib, ["BD", "BD"], settings)
    assert len(recs_2bd) >= 1
    for rec in recs_2bd:
        plan = compute_burn_plan(lib, rec.selected_season_ids, ["BD", "BD"], settings)
        assert plan.overflow_bytes == 0
        assert all(len(d.distinct_franchises) <= 4 for d in plan.discs)

    # When Disc 1 already holds 4 small anime, fitting suggestions & top-ups must NOT place a 5th anime onto Disc 1
    sel4 = [f"small_{i}_s1" for i in range(1, 5)]
    plan_full4 = compute_burn_plan(lib, sel4, ["BD"], settings)
    assert len(plan_full4.discs[0].distinct_franchises) == 4
    assert plan_full4.unselected_fitting_suggestions == []
    assert plan_full4.fitting_franchise_ids == []
    assert recommend_content_for_discs(lib, ["BD"], settings, already_selected_season_ids=sel4) == []


def test_recommend_caps_single_anime_at_2_options_and_paginates():
    settings = AppSettings()
    # One "dominant" 2.10 GB show pairs to ~99% with 10 ~2.3-2.5 GB partner shows on 1 DVD (4.62 GB).
    # Without the 2-option-per-anime cap, all top 4 options would contain Dominant Show.
    dominant = _make_franchise("dom", "Dominant Show", [(1, 10, 210_000_000)])  # 2.10 GB
    partners = [
        _make_franchise(f"p{i}", f"Partner {i}", [(1, 10, 250_000_000 - i * 2_000_000)])
        for i in range(10)
    ]
    # Add medium 1.5 GB shows so 3-title packs also exist after partners pair up
    mediums = [
        _make_franchise(f"m{i}", f"Medium {i}", [(1, 5, 300_000_000)])
        for i in range(6)
    ]
    lib = _build_lib([dominant, *partners, *mediums])

    page1 = recommend_content_for_discs(lib, ["DVD"], settings, limit=4, offset=0)
    page2 = recommend_content_for_discs(lib, ["DVD"], settings, limit=4, offset=4)
    page3 = recommend_content_for_discs(lib, ["DVD"], settings, limit=4, offset=8)

    assert len(page1) == 4
    assert len(page2) == 4
    assert len(page3) >= 1

    # Dominant Show must appear in <= 2 options on Page 1 and <= 2 across ALL pages combined
    all_pages = [*page1, *page2, *page3]
    assert sum(1 for r in page1 if "Dominant Show" in r.franchise_names) <= 2

    title_counts: dict[str, int] = {}
    seen_sets: set[frozenset[str]] = set()
    for rec in all_pages:
        fkey = frozenset(rec.selected_season_ids)
        assert fkey not in seen_sets
        seen_sets.add(fkey)
        verified = compute_burn_plan(lib, rec.selected_season_ids, ["DVD"], settings)
        assert verified.overflow_bytes == 0
        for name in rec.franchise_names:
            title_counts[name] = title_counts.get(name, 0) + 1
            assert title_counts[name] <= 2

    # Partial-season mode must also count a multi-season franchise at most twice overall
    multi = _make_franchise("multi", "Multi Season Show", [(1, 10, 210_000_000), (2, 10, 210_000_000)])
    lib_partial = _build_lib([multi, *partners[:5]])
    partial_recs = recommend_content_for_discs(
        lib_partial,
        ["DVD"],
        settings,
        allow_partial_franchise_seasons=True,
        limit=10,
        offset=0,
    )
    multi_count = sum(1 for r in partial_recs if "Multi Season Show" in r.franchise_names)
    assert multi_count <= 2


def test_compute_burn_plan_and_combos_with_excluded_episodes():
    settings = AppSettings()
    f1 = _make_franchise("alderamin", "Alderamin on the Sky", [(1, 10, 260_000_000)])  # 2.60 GB
    f2 = _make_franchise("legend", "I Became a Legend", [(1, 12, 450_000_000)])       # 5.40 GB (12 * 450 MB)
    f3 = _make_franchise("extra", "Extra Show", [(1, 8, 500_000_000)])                 # 4.00 GB
    lib = _build_lib([f1, f2, f3])

    plan_full = compute_burn_plan(lib, ["alderamin_s1", "legend_s1"], ["DVD", "DVD"], settings)
    assert plan_full.overflow_bytes == 0
    assert len(plan_full.discs[0].segments) == 2
    assert len(plan_full.discs[1].segments) == 1
    disc2_seg = plan_full.discs[1].segments[0]
    assert disc2_seg.franchise_id == "legend"
    disc2_ep_ids = [ep.id for ep in disc2_seg.episodes]
    assert len(disc2_ep_ids) == 8  # Ep 5..12 on Disc 2 (2.60 + 4*0.45 = 4.40 GB on Disc 1)

    # Removing Disc 2's segment keeps Disc 1 intact (Alderamin + Legend Ep 1-4) and frees Disc 2
    plan_trimmed = compute_burn_plan(
        lib,
        ["alderamin_s1", "legend_s1"],
        ["DVD", "DVD"],
        settings,
        excluded_episode_ids=disc2_ep_ids,
    )
    assert plan_trimmed.overflow_bytes == 0
    assert plan_trimmed.total_selected_bytes == 4_400_000_000
    assert len(plan_trimmed.discs[0].segments) == 2
    assert plan_trimmed.discs[0].segments[1].is_partial_season is True
    assert plan_trimmed.discs[0].suggested_label_text["legend"] == "1.1 - 1.4"
    assert plan_trimmed.discs[1].segments == []
    assert plan_trimmed.discs[1].used_bytes == 0

    # Suggest combos reflects the reduced 4.40 GB size (1 DVD fits!)
    combos = suggest_combos(lib, ["alderamin_s1", "legend_s1"], settings, excluded_episode_ids=disc2_ep_ids)
    assert combos[0].discs == ["DVD"]

    # Top-up recommendations use the freed Disc 2 capacity and can suggest Extra Show (4.00 GB)
    top_ups = recommend_content_for_discs(
        lib,
        ["DVD", "DVD"],
        settings,
        already_selected_season_ids=["alderamin_s1", "legend_s1"],
        excluded_episode_ids=disc2_ep_ids,
    )
    assert len(top_ups) >= 1
    assert any("Extra Show" in rec.franchise_names for rec in top_ups)
    verified = compute_burn_plan(
        lib,
        top_ups[0].selected_season_ids,
        ["DVD", "DVD"],
        settings,
        excluded_episode_ids=disc2_ep_ids,
    )
    assert verified.overflow_bytes == 0
    allocated_ep_ids = {ep.id for d in verified.discs for s in d.segments for ep in s.episodes}
    assert set(disc2_ep_ids).isdisjoint(allocated_ep_ids)


def test_compute_burn_plan_populates_proposed_disc_names():
    settings = AppSettings()
    f1 = _make_franchise(
        "f1",
        "From Overshadowed to Overpowered Second Reincarnation of a Talentless Sage",
        [(1, 4, 800_000_000)],
    )
    f2 = _make_franchise(
        "f2",
        "Problem Children Are Coming from Another World, Aren't They",
        [(1, 5, 500_000_000)],
    )
    lib = LibraryIndex(scanned_at="2026-01-01T00:00:00Z", container_root="/media/anime", franchises=[f1, f2])

    plan = compute_burn_plan(lib, ["f1_s1", "f2_s1"], ["DVD", "DVD", "DVD"], settings)
    assert plan.discs[0].proposed_disc_name == "FOTOSROATS + PCACFAWAT [Disc 1 of 3]"
    assert plan.discs[1].proposed_disc_name.startswith("PCACFAWAT [Disc 2 of 3]")
    assert plan.discs[2].segments == []
    assert plan.discs[2].proposed_disc_name == "Disc 3"
