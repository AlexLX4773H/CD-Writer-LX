from app.services.episode_parser import episode_sort_key, parse_episode_filename


def _sort_filenames(names: list[str], default_season: int = 1) -> list[str]:
    total = len(names)
    items = []
    for name in names:
        parsed = parse_episode_filename(name, default_season=default_season, folder_total_videos=total)
        key = episode_sort_key(
            parsed.episode_number,
            parsed.season_hint,
            parsed.is_special,
            default_season,
            name,
        )
        items.append((key, name))
    items.sort(key=lambda x: x[0])
    return [name for _, name in items]


def test_nourin_bare_numbers():
    raw = ["1.mkv", "10.mkv", "11.mkv", "12.mkv", "2.mkv", "3.mkv", "9.mkv"]
    assert _sort_filenames(raw) == ["1.mkv", "2.mkv", "3.mkv", "9.mkv", "10.mkv", "11.mkv", "12.mkv"]


def test_my_friends_little_sister_mixed_bare_and_v2():
    raw = [
        "4.mp4",
        "Tomodachi no Imouto ga Ore ni dake Uzai - 01.mkv",
        "Tomodachi no Imouto ga Ore ni dake Uzai - 02.mkv",
        "Tomodachi no Imouto ga Ore ni dake Uzai - 05v2.mkv",
        "Tomodachi no Imouto ga Ore ni dake Uzai - 03.mkv",
    ]
    assert _sort_filenames(raw) == [
        "Tomodachi no Imouto ga Ore ni dake Uzai - 01.mkv",
        "Tomodachi no Imouto ga Ore ni dake Uzai - 02.mkv",
        "Tomodachi no Imouto ga Ore ni dake Uzai - 03.mkv",
        "4.mp4",
        "Tomodachi no Imouto ga Ore ni dake Uzai - 05v2.mkv",
    ]


def test_from_old_country_bumpkin_s2_mixed_groups():
    raw = [
        "From.Old.Country.Bumpkin.to.Master.Swordsman.S02E03.1080p.AMZN.WEB-DL.DUAL.DDP2.0.H.265.MSubs-ToonsHub.mkv",
        "Katainaka no Ossan - S02E11.mkv",
        "Katainaka no Ossan - S02E12.mkv",
        "[Erai-raws] Katainaka no Ossan Kensei ni Naru II - 01 [1080p AMZN WEBRip HEVC EAC3][MultiSub][F1C24542].mkv",
        "[Erai-raws] Katainaka no Ossan Kensei ni Naru II - 02 [1080p AMZN WEBRip HEVC EAC3][MultiSub][BF501A40].mkv",
        "[Erai-raws] Katainaka no Ossan Kensei ni Naru II - 04 [1080p AMZN WEBRip HEVC EAC3][MultiSub][A3BB5D9D].mkv",
        "[Judas] Katainaka no Ossan - S02E07.mkv",
        "[Erai-raws] Katainaka no Ossan Kensei ni Naru II - 09 [1080p AMZN WEB-DL AVC EAC3][MultiSub][FB31EE12].mkv",
        "[Judas] Katainaka no Ossan - S02E10.mkv",
    ]
    sorted_names = _sort_filenames(raw, default_season=2)
    extracted = [parse_episode_filename(n, default_season=2, folder_total_videos=len(raw)).episode_number for n in sorted_names]
    assert extracted == [1.0, 2.0, 3.0, 4.0, 7.0, 9.0, 10.0, 11.0, 12.0]


def test_insipid_prince_five_formats():
    raw = [
        "[Judas] Saikyou - S01E10.mkv",
        "[DKB] Saikyou Degarashi Ouji no Anyaku Teii Arasoi - S01E09 [1080p][HEVC x265 10bit][Multi-Subs][F2C35BB9].mkv",
        "[Erai-raws] Degarashi Ouji - 02 [1080p CR WEBRip HEVC AAC][MultiSub][F4EF5127].mkv",
        "Saikyou Degarashi Ouji no Anyaku Teii Arasoi - 01.mkv",
        "[ASW] Saikyou Degarashi Ouji no Anyaku Teii Arasoi - 04 [1080p HEVC][BD34F5ED].mkv",
        "Saikyou Degarashi Ouji no Anyaku Teii Arasoi - 05.mkv",
    ]
    sorted_names = _sort_filenames(raw)
    extracted = [parse_episode_filename(n, folder_total_videos=len(raw)).episode_number for n in sorted_names]
    assert extracted == [1.0, 2.0, 4.0, 5.0, 9.0, 10.0]


def test_youjo_senki_s01e01_and_1x02():
    raw = [
        "[Kayoanime] Youjo Senki 1x10.mkv",
        "[Kayoanime] Youjo Senki 1x02.mkv",
        "[DKB] Youjo Senki - S01E01 [1080p][HEVC x265 10bit][Dual-Audio][Multi-Subs][0E054536].mkv",
    ]
    assert _sort_filenames(raw) == [
        "[DKB] Youjo Senki - S01E01 [1080p][HEVC x265 10bit][Dual-Audio][Multi-Subs][0E054536].mkv",
        "[Kayoanime] Youjo Senki 1x02.mkv",
        "[Kayoanime] Youjo Senki 1x10.mkv",
    ]


def test_tomo_chan_ep_and_episode_keywords():
    raw = [
        "EP.10.v0.1080p.mp4",
        "EP.1.v0.1672857022.1080p.mp4",
        "tomo-chan-wa-onnanoko-episode-11.mp4",
        "EP.2.v0.1080p.mp4",
    ]
    assert _sort_filenames(raw) == [
        "EP.1.v0.1672857022.1080p.mp4",
        "EP.2.v0.1080p.mp4",
        "EP.10.v0.1080p.mp4",
        "tomo-chan-wa-onnanoko-episode-11.mp4",
    ]


def test_one_punch_man_s3_and_ova():
    s3 = [
        "One Punch Man - S03E12 - Ultimate Lifeform.mkv",
        "One-Punch Man S3 - 01.mkv",
        "One-Punch Man S3 - 02.mkv",
    ]
    assert _sort_filenames(s3, default_season=3) == [
        "One-Punch Man S3 - 01.mkv",
        "One-Punch Man S3 - 02.mkv",
        "One Punch Man - S03E12 - Ultimate Lifeform.mkv",
    ]

    ova = [
        "One Punch Man - S02S01.mkv",
        "One Punch Man - S01OVA02.mkv",
        "One Punch Man - OAD 01 [Road To Hero].mkv",
        "One Punch Man - S01OVA01.mkv",
    ]
    assert _sort_filenames(ova, default_season=90) == [
        "One Punch Man - OAD 01 [Road To Hero].mkv",
        "One Punch Man - S01OVA01.mkv",
        "One Punch Man - S01OVA02.mkv",
        "One Punch Man - S02S01.mkv",
    ]


def test_specials_sort_after_regular_episodes():
    ero = [
        "Eromanga Sensei S01E13 (OVA 1) [35C442A4].mkv",
        "Eromanga Sensei S01E01 [396FB6EA].mkv",
        "Eromanga Sensei S01E12 [13ADE6EA].mkv",
    ]
    assert _sort_filenames(ero) == [
        "Eromanga Sensei S01E01 [396FB6EA].mkv",
        "Eromanga Sensei S01E12 [13ADE6EA].mkv",
        "Eromanga Sensei S01E13 (OVA 1) [35C442A4].mkv",
    ]

    hoshizora = [
        "Hoshizora e Kakaru Hashi - OVA.mp4",
        "Hoshizora e Kakaru Hashi - 01.mp4",
        "Hoshizora e Kakaru Hashi - 12.mp4",
    ]
    assert _sort_filenames(hoshizora) == [
        "Hoshizora e Kakaru Hashi - 01.mp4",
        "Hoshizora e Kakaru Hashi - 12.mp4",
        "Hoshizora e Kakaru Hashi - OVA.mp4",
    ]

    inu = [
        "Inu x Boku SS - S01S01.mkv",
        "Inu x Boku SS - S01E01.mkv",
        "Inu x Boku SS - S01E12.mkv",
    ]
    assert _sort_filenames(inu) == [
        "Inu x Boku SS - S01E01.mkv",
        "Inu x Boku SS - S01E12.mkv",
        "Inu x Boku SS - S01S01.mkv",
    ]

    mangaka = [
        "Mangaka-san to Assistant-san to The Animation Special - 01.mkv",
        "Mangaka-san to Assistant-san to The Animation - 01.mkv",
        "Mangaka-san to Assistant-san to The Animation - 12.mkv",
    ]
    assert _sort_filenames(mangaka) == [
        "Mangaka-san to Assistant-san to The Animation - 01.mkv",
        "Mangaka-san to Assistant-san to The Animation - 12.mkv",
        "Mangaka-san to Assistant-san to The Animation Special - 01.mkv",
    ]


def test_mouse_underscore_dash_pattern():
    raw = [
        "[EUR]_MOUSE_-_12_[ECBB4921].mkv",
        "[EUR]_MOUSE_-_01v2_[ABCD1234].mkv",
    ]
    assert _sort_filenames(raw) == [
        "[EUR]_MOUSE_-_01v2_[ABCD1234].mkv",
        "[EUR]_MOUSE_-_12_[ECBB4921].mkv",
    ]
