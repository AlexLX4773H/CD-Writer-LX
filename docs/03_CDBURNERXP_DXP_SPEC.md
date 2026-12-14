# 03 — CDBurnerXP (`.dxp`) File Generator Specification

## 1. Reverse-Engineered Format Summary

Inspected directly from the user's real sample (`From Old Country Bumpkin to Master Swordsman (Katainaka no Ossan, Kensei ni Naru) Season 2.dxp`), a CDBurnerXP Data Compilation file is a plain XML 1.0 document with strict encoding and formatting details:

- **Encoding**: UTF-8 **with BOM** (`0xEF 0xBB 0xBF`, Python encoding `"utf-8-sig"`).
- **Line Endings**: Windows **CRLF** (`\r\n`).
- **Indentation**: 2 spaces per nesting level.
- **XML Prolog & Declarations** (must appear verbatim before `<layout>`):

```xml
<?xml version="1.0" encoding="utf-8" standalone="yes"?>
<!DOCTYPE layout PUBLIC "http://www.cdburnerxp.se/help/data.dtd" "">
<?xml-stylesheet type='text/xsl' href='http://www.cdburnerxp.se/help/compilation.xsl'?>
<!--data compilation created by CDBurnerXP 4.5.8.7128 (http://cdburnerxp.se)-->
```

---

## 2. Exact XML Schema

```xml
<layout type="Data" version="4.5.8.7128" date="YYYY-MM-DD HH:MM:SS">
  <options>
    <BootableEnabled>0</BootableEnabled>
    <FileSystemType>0</FileSystemType>
    <UdfVersion>100</UdfVersion>
  </options>
  <VolumeInfo>
    <ApplicationID>CDBurnerXP</ApplicationID>
    <PublisherID>
    </PublisherID>
  </VolumeInfo>
  <compilation name="Disc">
    <dir name="Disc" path="\" realpath="">
      <dir name="<SeasonFolderName>" path="<SeasonFolderName>" realpath="<WindowsFullDirPath>" hidden="0" date="YYYY-MM-DD HH:MM:SS">
        <file name="<EpisodeFileName>" path="<WindowsFullFilePath>" hidden="0" date="YYYY-MM-DD HH:MM:SS" />
      </dir>
    </dir>
  </compilation>
</layout>
```

### Attribute Rules

| Element | Attribute | Format / Value |
| :--- | :--- | :--- |
| `<layout>` | `type` | Always `"Data"`. |
| `<layout>` | `version` | `"4.5.8.7128"`. |
| `<layout>` | `date` | Local generation timestamp `YYYY-MM-DD HH:MM:SS`. |
| `<options>` | `<FileSystemType>` | `0` (ISO9660/Joliet + UDF auto; use `1` or UDF `250` only if user toggles BD UDF 2.50 in settings, default `0` / `UdfVersion=100` for CD/DVD and `250` optional for BD). |
| `<compilation>` | `name` | Disc volume label (e.g., `"Disc"` or sanitized short title <= 32 chars). |
| Root `<dir>` | `name`, `path`, `realpath` | `name="Disc"`, `path="\"`, `realpath=""`. |
| Folder `<dir>` | `name` | Folder name as it will appear on the burned disc (e.g., `Dandadan Season 2`). |
| Folder `<dir>` | `path` | Relative disc path without leading backslash (e.g., `Dandadan Season 2` or `Parent\Child`). |
| Folder `<dir>` | `realpath` | Full Windows host path (`V:\Anime\Anime_1\Dandadan Season 2`). |
| Folder `<dir>` | `hidden`, `date` | `hidden="0"`, `date` = directory `mtime` (`YYYY-MM-DD HH:MM:SS`). |
| `<file>` | `name` | Exact filename (e.g., `Dandadan - 01.mkv`). |
| `<file>` | `path` | Full Windows host path to the file (`V:\Anime\Anime_1\Dandadan\Dandadan - 01.mkv`). |
| `<file>` | `hidden`, `date` | `hidden="0"`, `date` = file `mtime` (`YYYY-MM-DD HH:MM:SS`). |

---

## 3. Container-to-Windows Path Translation

Because Docker runs on Linux (`/`), `dxp_generator.py` must translate every container path to Windows format (`\`):

```python
def to_windows_path(container_path: str, container_root: str, windows_root: str) -> str:
    rel = os.path.relpath(container_path, container_root)
    win_rel = rel.replace("/", "\\")
    return windows_root.rstrip("\\") + "\\" + win_rel
```

- Example Input:
  - `container_path = "/media/anime/Anime_1/Dandadan/Dandadan - 01.mkv"`
  - `container_root = "/media/anime"`
  - `windows_root = "V:\\Anime"`
- Example Output:
  - `V:\Anime\Anime_1\Dandadan\Dandadan - 01.mkv`

### Nested Subfolder Handling on Disc
When an anime has nested release folders on disk (such as `Mouse/[EUR]_MOUSE/[EUR]_MOUSE_-_01v2.mkv` or `Senryu Girl (...)/Senryu Girl S01 1080p.../S01E01.mkv`):
- **Default behavior (`flatten_release_subfolders = True`)**: Put the episodes directly under `<dir name="Mouse" path="Mouse" ...>` on the disc so playback on media players is clean, while keeping each `<file path="V:\Anime\Anime_1\Mouse\[EUR]_MOUSE\...">` pointing to the true real path on `V:\`!
- **Optional toggle (`flatten_release_subfolders = False`)**: Preserve nested `<dir>` hierarchy verbatim.
- **Exclusion**: Never emit `<dir name="cd">` or any non-video artwork/text files into the `.dxp`.

---

## 4. XML Escaping & Ordering Rules

- Escape XML special characters in attributes using standard XML entities: `&` -> `&amp;`, `"` -> `&quot;`, `<` -> `&lt;`, `>` -> `&gt;`. Preserve Unicode characters (like `’`, `“`, `”`) directly as UTF-8.
- Emit `<file>` entries inside each `<dir>` in **strict parsed episode order** (matching the planner's order).
- For multi-disc plans, generate **one `.dxp` file per disc**:
  - Single-anime disc: `<AnimeName> [Disc 1 of 2] (1.1 - 2.8).dxp` (sanitizing Windows-illegal filename characters `\ / : * ? " < > |`).
  - Dual-anime disc: `<AnimeA> + <AnimeB> [Disc 2 of 2].dxp`.

---

## 5. Verification & Unit Tests (`test_dxp_generator.py`)

1. Assert output file begins with UTF-8 BOM bytes `b"\xef\xbb\xbf"`.
2. Assert every line ends with `\r\n` (zero bare `\n`).
3. Assert XML parses cleanly with `xml.etree.ElementTree` / `lxml` after stripping BOM.
4. Assert `DOCTYPE`, `xml-stylesheet`, and comment header match the exact CDBurnerXP 4.5.8 template.
5. Assert all `<file path="...">` attributes start with the configured `WINDOWS_HOST_ROOT`, contain only `\` separators, and contain zero `cd\` artwork entries.
6. Assert `<file>` order matches episode order even for mixed release groups (`From Old Country Bumpkin... Season 2`).
