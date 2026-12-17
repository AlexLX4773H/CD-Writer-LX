from __future__ import annotations

import re

_ILLEGAL_WIN_CHARS = re.compile(r'[\\/:*?"<>|]+')
_BRACKET_GROUPS = re.compile(r"\([^)]*\)|\[[^\]]*\]|\{[^}]*\}|（[^）]*）|【[^】]*】")
_UNBALANCED_BRACKETS = re.compile(r"[\[\](){}<>（）【】]")

DEFAULT_DISC_FILENAME_STEM_LIMIT = 64
DISC_VOLUME_LABEL_LIMIT = 32


def _normalize_windows_text(name: str) -> str:
    cleaned = _ILLEGAL_WIN_CHARS.sub(" ", name)
    return re.sub(r"\s+", " ", cleaned).strip(" .")


def sanitize_windows_filename(name: str, max_len: int = 160) -> str:
    """Clean illegal Windows filename characters and truncate cleanly to `max_len`."""
    cleaned = _normalize_windows_text(name)
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip(" .")
    return cleaned or "Disc"


def strip_bracketed_text(title: str) -> str:
    """Remove bracketed segments like alternate titles, subtitles, or release tags."""
    without = _BRACKET_GROUPS.sub(" ", title)
    cleaned = re.sub(r"\s+", " ", without).strip(" .-_")
    if cleaned:
        return _UNBALANCED_BRACKETS.sub("", cleaned).strip(" .-_")
    # Fallback only when the entire raw title was inside brackets
    fallback = _UNBALANCED_BRACKETS.sub(" ", title)
    return re.sub(r"\s+", " ", fallback).strip(" .-_")


def title_to_initials(title: str) -> str:
    """Return upper-case first characters of each word in `title`, excluding bracketed text."""
    base = strip_bracketed_text(title)
    parts = [tok for tok in re.split(r"[\s_\-/]+", base) if tok]
    letters: list[str] = []
    for tok in parts:
        cleaned = re.sub(r"^[^\w]+", "", tok)
        if cleaned:
            letters.append(cleaned[0].upper())
    if letters:
        return "".join(letters)
    return sanitize_windows_filename(base or title, max_len=24)


def build_disc_stem(
    titles: list[str],
    disc_index: int,
    total_discs: int,
    single_label_suffix: str = "",
    max_stem_len: int = DEFAULT_DISC_FILENAME_STEM_LIMIT,
    compact_marker: bool = False,
    separator: str = " + ",
) -> str:
    """
    Build a concise, Windows-safe disc name stem from ordered distinct anime titles:
    1. Keep full titles if the combined name fits `max_stem_len`.
    2. Strip bracketed alternate titles/tags if that makes all titles fit.
    3. Shorten each title (excluding brackets) to word initials, trying to fit ALL anime on the disc.
    4. If all initials still exceed `max_stem_len`, drop trailing anime down to 1 anime before hard-trimming.
    """
    unique_titles: list[str] = []
    seen: set[str] = set()
    for raw in titles:
        t = raw.strip()
        if t and t.lower() not in seen:
            seen.add(t.lower())
            unique_titles.append(t)

    budget = max(1, max_stem_len)
    if not unique_titles:
        fallback = (
            f"Disc {disc_index} of {total_discs}"
            if total_discs > 1 or not compact_marker
            else f"Disc {disc_index}"
        )
        return sanitize_windows_filename(fallback, max_len=budget)

    if compact_marker:
        marker = f" [{disc_index}-{total_discs}]" if total_discs > 1 else ""
        label_part = ""
    else:
        marker = f" [Disc {disc_index} of {total_discs}]" if (len(unique_titles) > 1 or total_discs > 1) else ""
        label_part = f" ({single_label_suffix})" if (len(unique_titles) == 1 and single_label_suffix) else ""

    suffix = _normalize_windows_text(f"{marker}{label_part}")
    suffix_with_space = f" {suffix}" if suffix else ""

    # Tier 1: full titles
    cand_full = _normalize_windows_text(separator.join(unique_titles) + suffix_with_space)
    if len(cand_full) <= budget:
        return cand_full or "Disc"

    # Tier 2: bracket-stripped primary titles
    stripped_titles = [strip_bracketed_text(t) or t for t in unique_titles]
    cand_no_brackets = _normalize_windows_text(separator.join(stripped_titles) + suffix_with_space)
    if len(cand_no_brackets) <= budget:
        return cand_no_brackets or "Disc"

    # Tier 3: first-character initials excluding brackets, trying ALL anime on the disc first
    initials = [title_to_initials(t) for t in unique_titles]
    cand_all_initials = _normalize_windows_text(separator.join(initials) + suffix_with_space)
    if len(cand_all_initials) <= budget:
        return cand_all_initials or "Disc"

    # Tier 4: progressively fewer anime down to 1 if all initials exceed a tight budget
    for count in range(len(initials) - 1, 0, -1):
        cand_sub = _normalize_windows_text(separator.join(initials[:count]) + suffix_with_space)
        if len(cand_sub) <= budget:
            return cand_sub or "Disc"

    # Tier 5: tight single-title/fallback trimming preserving marker where possible
    if suffix_with_space and len(suffix_with_space) < budget:
        head_budget = budget - len(suffix_with_space)
        head = _normalize_windows_text(initials[0])[:head_budget].rstrip(" .")
        if head:
            combined = _normalize_windows_text(f"{head}{suffix_with_space}")
            if len(combined) <= budget:
                return combined
    if not compact_marker:
        short_disc = _normalize_windows_text(f"Disc {disc_index} of {total_discs}")
        if len(short_disc) <= budget:
            return short_disc

    return sanitize_windows_filename(initials[0] + suffix_with_space, max_len=budget)
