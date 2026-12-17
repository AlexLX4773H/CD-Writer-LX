import type { CoverConfig, PrintMediaPreset } from "../types";

export const EPSON_SIZE = 1701;
export const PX_PER_MM = EPSON_SIZE / 120;

export function centerPxToPosMm(centerPx: number): number {
  return Number(((centerPx + EPSON_SIZE / 2) / PX_PER_MM).toFixed(1));
}

export function posMmToCenterPx(posMm: number): number {
  return Number((posMm * PX_PER_MM - EPSON_SIZE / 2).toFixed(2));
}

export function computeDefaultBackgroundScale(
  dims: number[],
  templateId: CoverConfig["template_id"],
  outerMm: number
): number {
  const w = Math.max(1, dims[0] || 1000);
  const h = Math.max(1, dims[1] || 1426);
  const outerPx = Math.max(1, outerMm || 118) * PX_PER_MM;
  if (templateId === "DL_007") {
    return Number(Math.max((outerPx * 0.52) / w, outerPx / h).toFixed(6));
  }
  if (templateId === "DL_COLLAGE") {
    return Number((Math.max(1, outerMm || 118) / 120).toFixed(6));
  }
  return Number(Math.max(outerPx / w, outerPx / h).toFixed(6));
}

export function computeDefaultLogoScale(
  dims: number[],
  templateId: CoverConfig["template_id"]
): number {
  const w = Math.max(1, dims[0] || 800);
  const maxW = templateId === "DL_007" ? 620 : templateId === "DL_COLLAGE" ? 520 : 820;
  return Number(Math.min(1.0, maxW / w).toFixed(6));
}

export function applyPrintPresetToCover(
  cover: CoverConfig,
  preset: PrintMediaPreset
): CoverConfig {
  const prevOuter = cover.outer_diameter_mm || 118;
  const updatedPhotos = cover.photos.map((p) => {
    if (p.role !== "background" || p.scale_y != null) return p;
    const prevDefault = computeDefaultBackgroundScale(p.originalsize, cover.template_id, prevOuter);
    if (Math.abs(p.scale - prevDefault) < 0.025) {
      return {
        ...p,
        scale: computeDefaultBackgroundScale(p.originalsize, cover.template_id, preset.outer_mm),
      };
    }
    return p;
  });
  return {
    ...cover,
    print_preset_id: preset.id,
    inner_diameter_mm: preset.inner_mm,
    outer_diameter_mm: preset.outer_mm,
    photos: updatedPhotos,
  };
}
