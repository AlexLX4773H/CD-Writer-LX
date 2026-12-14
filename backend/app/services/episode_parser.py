from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal


@dataclass(frozen=True)
class ParsedEpisode:
    episode_number: float
    season_hint: int | None
    is_special: bool
    special_label: str | None
    parse_confidence: Literal["high", "medium", "low"]
    explicit_number: bool = True


_RE_CRC = re.compile(r"\[[0-9A-Fa-f]{8}\]")
_RE_TIMESTAMP = re.compile(r"(?<!\d)1\d{9}(?!\d)")
_RE_TECH_TAGS = re.compile(
    r"\b(?:2160p|1080p|720p|480p|4K|UHD|x265|x264|H\.?265|H\.?264|HEVC|AVC|"
    r"10bit|10\s*bits|8bit|DDP?\d(?:\.\d)?|EAC3|AAC|OPUS|FLAC|DUAL[\s.-]?AUDIO|"
    r"Multi[\s.-]?Subs?|MSubs|WEB[\s.-]?DL|WEBRip|BDRip|BD|AMZN|CR)\b",
    re.IGNORECASE,
)
_RE_SPECIAL_PAREN = re.compile(r"\((OVA|OAD|Special)\s*(\d*)\)", re.IGNORECASE)
_RE_RELEASE_BRACKET = re.compile(r"\[[^\]]*\]")

# Strict priority matchers
_RE_SXXEXX = re.compile(r"(?:^|[\s._-])S(\d{1,2})E(\d{1,3}(?:\.\d)?)(?:v\d+)?(?=$|[\s._\-\[\(])", re.IGNORECASE)
_RE_SXX_SPECIAL = re.compile(r"(?:^|[\s._-])S(\d{1,2})(OVA|S)(\d{1,3})(?:v\d+)?(?=$|[\s._\-\[\(])", re.IGNORECASE)
_RE_NXNN = re.compile(r"(?:^|[\s._-])(\d{1,2})x(\d{1,3}(?:\.\d)?)(?:v\d+)?(?=$|[\s._\-\[\(])", re.IGNORECASE)
_RE_EP_KW = re.compile(r"(?:^|[\s._-])(?:EP\.?|Episode[\s._-]*)(\d{1,3}(?:\.\d)?)(?:v\d+)?(?=$|[\s._\-\[\(])", re.IGNORECASE)
_RE_SPECIAL_KW = re.compile(r"(?:^|[\s._-])(Special|OVA|OAD)(?:[\s._-]*(\d{1,3}))?(?:v\d+)?(?=$|[\s._\-\[\(])", re.IGNORECASE)
_RE_DASH_NUM = re.compile(r"[\s_.-]+-[\s_]*(\d{1,3}(?:\.\d)?)(?:v\d+)?(?=$|[\s._\-\[\(])", re.IGNORECASE)
_RE_BARE_NUM = re.compile(r"^(\d{1,3}(?:\.\d)?)(?:v\d+)?$", re.IGNORECASE)
_RE_ANY_NUM = re.compile(r"(?<!\d)(\d{1,3})(?!\d)")

_IGNORED_FALLBACK_NUMS = {1080, 720, 480, 265, 264, 2160}


def _clean_stem(stem: str) -> str:
    cleaned = _RE_CRC.sub(" ", stem)
    cleaned = _RE_TIMESTAMP.sub(" ", cleaned)
    cleaned = _RE_TECH_TAGS.sub(" ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def parse_episode_filename(filename: str, default_season: int = 1, folder_total_videos: int = 1) -> ParsedEpisode:
    """Parse episode number, optional season hint, and special flag from a video filename."""
    stem = Path(filename).stem
    special_paren = _RE_SPECIAL_PAREN.search(stem)
    cleaned = _clean_stem(stem)
    # Also prepare a bracket-stripped version so trailing/leading release group tags don't pollute fallback
    no_brackets = re.sub(r"\s+", " ", _RE_RELEASE_BRACKET.sub(" ", cleaned)).strip()

    # 1. Explicit SxxExx (e.g. S01E01, S02E03, S01E13 (OVA 1))
    m = _RE_SXXEXX.search(cleaned)
    if m:
        season_hint = int(m.group(1))
        ep_num = float(m.group(2))
        if special_paren:
            tag = special_paren.group(1).upper()
            num = special_paren.group(2)
            label = f"{tag} {num}".strip()
            return ParsedEpisode(
                episode_number=ep_num,
                season_hint=season_hint,
                is_special=True,
                special_label=label,
                parse_confidence="high",
            )
        return ParsedEpisode(
            episode_number=ep_num,
            season_hint=season_hint,
            is_special=False,
            special_label=None,
            parse_confidence="high",
        )

    # 2. Explicit SxxOVAyy / SxxSyy (e.g. S01S01, S01OVA01, S02S06)
    m = _RE_SXX_SPECIAL.search(cleaned)
    if m:
        season_hint = int(m.group(1))
        tag = "OVA" if m.group(2).upper() == "OVA" else "Special"
        ep_num = float(m.group(3))
        return ParsedEpisode(
            episode_number=ep_num,
            season_hint=season_hint,
            is_special=True,
            special_label=f"{tag} {int(ep_num)}",
            parse_confidence="high",
        )

    # 3. Alternate NxNN (e.g. 1x02)
    m = _RE_NXNN.search(cleaned)
    if m:
        return ParsedEpisode(
            episode_number=float(m.group(2)),
            season_hint=int(m.group(1)),
            is_special=False,
            special_label=None,
            parse_confidence="high",
        )

    # 4. Explicit EP.N / Episode-N
    m = _RE_EP_KW.search(no_brackets) or _RE_EP_KW.search(cleaned)
    if m:
        return ParsedEpisode(
            episode_number=float(m.group(1)),
            season_hint=None,
            is_special=False,
            special_label=None,
            parse_confidence="high",
        )

    # 5. Special / OVA / OAD keyword (e.g. Special - 01, OVA.mp4, OAD 01)
    m = _RE_SPECIAL_KW.search(no_brackets) or _RE_SPECIAL_KW.search(cleaned)
    if m:
        tag = m.group(1).upper()
        if tag == "SPECIAL":
            tag = "Special"
        num = float(m.group(2)) if m.group(2) else 1.0
        label = f"{tag} {int(num)}" if m.group(2) else tag
        return ParsedEpisode(
            episode_number=num,
            season_hint=0,
            is_special=True,
            special_label=label,
            parse_confidence="high",
        )

    # 6. Dash-delimited number (e.g. "Title - 01", "S3 - 01", "_-_12")
    # Search in no_brackets first so bracketed tags don't interfere, then cleaned
    matches = list(_RE_DASH_NUM.finditer(no_brackets)) or list(_RE_DASH_NUM.finditer(cleaned))
    if matches:
        # Use last dash-delimited number before title suffix/end (handles "Kimi-ni - 01" cleanly)
        last = matches[-1]
        return ParsedEpisode(
            episode_number=float(last.group(1)),
            season_hint=None,
            is_special=False,
            special_label=None,
            parse_confidence="high",
        )

    # 7. Bare number filename (e.g. "1.mkv", "10.mkv", "4.mp4", "05v2.mkv")
    m = _RE_BARE_NUM.match(no_brackets)
    if m:
        return ParsedEpisode(
            episode_number=float(m.group(1)),
            season_hint=None,
            is_special=False,
            special_label=None,
            parse_confidence="high",
        )

    # 8. Fallback: single video in folder -> episode 1 (movie / standalone)
    if folder_total_videos <= 1:
        return ParsedEpisode(
            episode_number=1.0,
            season_hint=default_season,
            is_special=False,
            special_label=None,
            parse_confidence="medium",
            explicit_number=False,
        )

    candidates = [
        int(val)
        for val in _RE_ANY_NUM.findall(no_brackets)
        if int(val) not in _IGNORED_FALLBACK_NUMS
    ]
    if candidates:
        return ParsedEpisode(
            episode_number=float(candidates[-1]),
            season_hint=None,
            is_special=False,
            special_label=None,
            parse_confidence="low",
        )

    return ParsedEpisode(
        episode_number=9999.0,
        season_hint=None,
        is_special=False,
        special_label=None,
        parse_confidence="low",
        explicit_number=False,
    )


def episode_sort_key(
    episode_number: float,
    season_hint: int | None,
    is_special: bool,
    default_season: int,
    filename: str,
) -> tuple[int, int, float, str]:
    resolved_season = season_hint if season_hint is not None else default_season
    return (
        1 if is_special else 0,
        resolved_season,
        episode_number,
        filename.lower(),
    )
