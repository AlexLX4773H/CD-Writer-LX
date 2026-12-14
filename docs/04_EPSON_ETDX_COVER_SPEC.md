# 04 — Epson Photo+ (`.etdx`) Disc Cover Generator & Color Extraction Specification

## 1. Reverse-Engineered `.etdx` Archive Structure

Inspected directly from the user's three real samples (`maid sama.etdx`, `paladin 1.etdx`, `paladin 2.etdx`), an Epson Photo+ `.etdx` file is a standard **DEFLATE ZIP archive** containing JSON metadata and embedded image files:

```text
<output>.etdx (ZIP archive)
├── page.json                                  # ["<page_id>"]  (10-char alphanumeric ID)
├── projectInfo.json                           # Fixed Epson Photo+ 4.0.4.0 project header
├── MasterTemplate/
│   └── _info.json                             # Base template definition (DL_001 or DL_007)
└── <page_id>/
    ├── _info.json                             # Active page layout, photos, frames, messages
    ├── <asset_id_1>/<background_1>.jpg        # Embedded background poster JPEG
    ├── <asset_id_2>/<logo_1>.png              # Embedded transparent clearlogo PNG
    ├── <asset_id_3>/<background_2>.jpg        # (DL_007 only) Second anime background
    └── <asset_id_4>/<logo_2>.png              # (DL_007 only) Second anime logo
```

- All internal `imagepath` values in `<page_id>/_info.json` use **Windows backslash separators** relative to `<page_id>/`, e.g.: `"ZP0ceEgreM\\the-faraway-paladin-65084cd3464e2.jpg"`.
- ZIP archive paths use standard forward slashes `/` (`aB9fg09BAb/ZP0ceEgreM/the-faraway-paladin-65084cd3464e2.jpg`).
- IDs (`<page_id>`, `<asset_id>`) are random 10-character `[A-Za-z0-9]` strings.

---

## 2. Coordinate System & Disc Geometry (`paperSizeId: "DL"`)

| Property | Value | Meaning |
| :--- | :--- | :--- |
| Canvas `size` | `[1701, 1701]` | 120mm optical disc at ~360 DPI (`1701 px` = 120mm). |
| Center origin (`photos[].center`, `messages[].center`) | `[0.0, 0.0]` | Origin is the **exact center of the disc**. X runs `-850.5` (left) to `+850.5` (right). Y runs `-850.5` (top) to `+850.5` (bottom). |
| Frame origin (`imageFrames[].topleft`) | Top-left `[0, 0]` | `imageFrames` use top-left canvas coordinates with `-36` px outer bleed. |
| Center Spindle Hole (Keep-Out Zone) | Radius ~`305 px` around `(0, 0)` | Standard 43mm printable inner ring (~610 px diameter). Logos and text must **never** overlap `x^2 + y^2 < 320^2`. |
| Outer Safe Margin | Radius `<= 780 px` from `(0, 0)` | Keep logos and text comfortably inside the printable outer edge. |

---

## 3. Supported Templates (`DL_001` & `DL_007`)

### 3.1 Single-Anime Full Disc (`DL_001`)
Matches `maid sama.etdx` and `paladin 1.etdx`:
- `id`: `"DL_001"`, `thumbnail`: `"DL_001.png"`, `function`: `"DL"`, `borderType`: `1`
- `imageFrames`: `[]`
- `photos`:
  1. **Background poster (`.jpg`)**:
     - `zindex`: `1000`, `workSpaceNumber`: `1`
     - `originalsize`: `[W, H]` (actual pixel dimensions of the JPG, e.g. `[1000, 1426]` or TMDB `[2000, 3000]`)
     - `scale`: computed dynamically to cover the `1701×1701` disc cleanly: `max(1701 / W, 1701 / H)` (handles both Fanart.tv `1000×1426` and TMDB `2000×3000` automatically!).
     - `center`: `[0.0, 0.0]`
  2. **Anime ClearLogo (`.png`)**:
     - `zindex`: `1001`, `workSpaceNumber`: `1`
     - `originalsize`: `[W, H]`
     - `scale`: auto-fit so rendered width <= `820 px` (`min(1.0, 820 / W)`)
     - `center`: `[0.0, -470.0]` (top arch above spindle hole, toggleable to bottom `[0.0, 520.0]`).
- `messages` (only added when extra label text is needed):
  - `zindex`: `1002`, `type`: `"textframe"`, `size`: `[425, 141]`
  - Default `center`: `[540.0, -140.0]` (right mid-zone) or `[-500.0, 0.0]` (left mid-zone).

### 3.2 Dual-Anime Vertical Split Disc (`DL_007`)
Matches `paladin 2.etdx`:
- `id`: `"DL_007"`, `thumbnail`: `"DL_007.png"`, `function`: `"DL"`, `borderType`: `1`
- `sender`: `{"show": true, "zindex": 1000}` (in `editedPaperSize`) and `{"show": true}` (in `paperSizeList`)
- `imageFrames`:
  - **Left Half (`index: 1`)**: `topleft: [-36.0, -36.0]`, `size: [891, 1776]`, `fitting: "fill"`, `imagePositionXIndexList: [1, 2]`, `imagePositionYIndexList: [1]`
  - **Right Half (`index: 2`)**: `topleft: [850.0, -36.0]`, `size: [891, 1776]`, `fitting: "fill"`, `imagePositionXIndexList: [1, 2]`, `imagePositionYIndexList: [2]`
- `photos`:
  1. **Left Background (Anime A `.jpg`)**: `frameIndex: 1`, `zindex: 100`, `crop: {}`, `center: [-410.0, 0.0]`, `scale`: `max(891 / W, 1776 / H)` (capped to fill frame cleanly).
  2. **Right Background (Anime B `.jpg`)**: `frameIndex: 2`, `zindex: 100`, `crop: {}`, `center: [435.0, 0.0]`, `scale`: `max(891 / W, 1776 / H)`.
  3. **Left Logo (Anime A `.png`)**: `zindex: 1000`, `center: [-340.0, 260.0]`, `scale`: `min(0.85, 620 / W)`.
  4. **Right Logo (Anime B `.png`)**: `zindex: 1001`, `center: [300.0, -560.0]`, `scale`: `min(0.85, 620 / W)`.
- `messages` (side-aware!):
  - Text belonging to **Left Anime (Anime A)** is placed on the **left half** (`x < 0`) and styled with **Anime A's logo colors**.
  - Text belonging to **Right Anime (Anime B)** is placed on the **right half** (`x > 0`, e.g. `[285.0, -355.0]`) and styled with **Anime B's logo colors**.
  - If *both* Anime A and Anime B need extra text, emit **two** `messages` objects — each styled from its own side's logo.

### 3.3 Handling 3+ Anime on a Single Disc (e.g., BD-25)
- Let the user pick 1 or 2 featured anime for `DL_001` / `DL_007`, OR auto-composite a clean `1701×1701` multi-panel collage `.jpg` via Pillow embedded into `DL_001` with each anime's `.png` logo layered as separate editable `photos`.

---

## 4. Exact JSON Boilerplate Templates

### `projectInfo.json`
```json
{
  "appVersion": "4.0.4.0",
  "editInfo": {
    "pageEditInfo": {
      "canAddPage": true,
      "canCopyPage": true,
      "canRemovePage": true
    }
  },
  "formatInfo": {
    "saveFormat": 0
  }
}
```

### `messages[]` Entry Format
```json
{
  "content": "1.1 - 2.8",
  "type": "textframe",
  "size": [425, 141],
  "fontInfo": {
    "fontName": "Pristina",
    "size": 20.0,
    "color": [27, 0, 1, 255],
    "bold": true,
    "outline": true,
    "outlineColor": [255, 255, 255, 255]
  },
  "center": [566.8228, -141.838577],
  "scale": 1.0,
  "horizontalAlignment": "center",
  "verticalAlignment": "center",
  "workSpaceNumber": 1,
  "zindex": 1002
}
```

---

## 5. Automatic Extra Label Text Rules

| Scenario for Franchise on This Disc | Generated `content` | Example |
| :--- | :--- | :--- |
| Complete single Season 1 (no split, no other seasons) | `None` (no extra text needed) | Complete `Dandadan` S1 |
| Complete single Season `N` (`N >= 2`) | `"Season N"` | `Season 2` |
| Complete OVA / Special / Movie disc | `"OVA"`, `"Special"`, or `"Movie"` | `Special` (matches `maid sama.etdx`) |
| Single season split across discs (e.g., S2 Ep 9–12) | `"{S}.{ep_start} - {S}.{ep_end}"` | `2.9 - 2.12` (matches `paladin 2.etdx`) |
| Multi-season run on one disc (e.g., S1 Ep 1 through S2 Ep 8) | `"{S_start}.{ep_start} - {S_end}.{ep_end}"` | `1.1 - 2.8` (matches `paladin 1.etdx`) |
| Multi-season complete on one disc (e.g., all of S1 + S2) | `"S1 - S2"` | `S1 - S2` |

---

## 6. Logo-Based Color Extraction Algorithm (`color_extractor.py`)

1. **Alpha-Mask**: Open PNG in RGBA mode, resize to max `200px` wide, keep only pixels with `alpha >= 180`.
2. **K-Means (`k = 5`)**: Cluster opaque RGB pixels to find up to 5 dominant clusters with pixel weights.
3. **Primary Fill Color (`color`)**: Score clusters by `(weight * 0.65 + saturation * 0.35)`. If the dominant cluster (`> 45%`) is near-white (`luminance > 0.85`), use `[255, 255, 255, 255]` as fill and the strongest chromatic cluster as outline (matches `maid sama.etdx`).
4. **WCAG Contrast Outline (`outlineColor`)**: Pick the highest-weight secondary logo cluster with contrast ratio $CR \ge 4.5$ against fill; if none meets $4.5$, fallback to white `[255, 255, 255, 255]` for dark fills (`L < 0.45`) or near-black `[20, 20, 24, 255]` for light fills (`L >= 0.45`).
5. **Side-Aware Rule (`DL_007`)**: Extract colors from `left_anime.logo_png` for text on the left half (`x < 0`), and from `right_anime.logo_png` for text on the right half (`x >= 0`).

---

## 7. Missing Artwork Resolution

When an anime has no local `cd/` folder:
1. Trigger the automated **Artwork Fetcher** (`07_ARTWORK_FETCHER_SPEC.md`) via Fanart.tv v3 -> TMDB Images -> AniList fallback (either one-by-one in the UI Artwork Picker or in bulk).
2. Allow manual drag-and-drop upload of a `.jpg` background or `.png` logo directly in the Cover Editor (stored in `/config/custom_art/<franchise_id>/`).
3. If an anime still has no transparent PNG logo at export time, emit a clean stylized title `messages[]` layer using contrast-safe colors extracted from the background poster so the disc cover is still printable.
