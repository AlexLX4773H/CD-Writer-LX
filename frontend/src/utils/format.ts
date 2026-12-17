export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let idx = 0;
  let val = bytes;
  while (val >= 1024 && idx < units.length - 1) {
    val /= 1024;
    idx += 1;
  }
  return `${val >= 100 || idx === 0 ? val.toFixed(0) : val.toFixed(2)} ${units[idx]}`;
}

export function formatDecimalSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes >= 1_000_000_000) return `${(bytes / 1_000_000_000).toFixed(2)} GB`;
  if (bytes >= 1_000_000) return `${(bytes / 1_000_000).toFixed(1)} MB`;
  return `${bytes} B`;
}

export function rgbaToHex(rgba: number[]): string {
  const r = Math.max(0, Math.min(255, rgba[0] ?? 255));
  const g = Math.max(0, Math.min(255, rgba[1] ?? 255));
  const b = Math.max(0, Math.min(255, rgba[2] ?? 255));
  return `#${[r, g, b].map((c) => c.toString(16).padStart(2, "0")).join("")}`;
}

export function hexToRgba(hex: string, alpha = 255): number[] {
  const clean = hex.replace("#", "").trim();
  if (clean.length !== 6) return [255, 255, 255, alpha];
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  return [Number.isNaN(r) ? 255 : r, Number.isNaN(g) ? 255 : g, Number.isNaN(b) ? 255 : b, alpha];
}

export function rgbaToCss(rgba: number[]): string {
  const [r = 255, g = 255, b = 255, a = 255] = rgba;
  return `rgba(${r}, ${g}, ${b}, ${(a / 255).toFixed(2)})`;
}

export function formatEpNumber(ep: number): string {
  return Number.isInteger(ep) ? String(ep) : String(ep);
}

export function getDiscDisplayName(disc: {
  disc_index: number;
  proposed_disc_name?: string;
  custom_disc_name?: string | null;
}): string {
  const custom = disc.custom_disc_name?.trim();
  if (custom) return custom;
  const proposed = disc.proposed_disc_name?.trim();
  if (proposed) return proposed;
  return `Disc ${disc.disc_index}`;
}

export function getDiscInputValue(disc: {
  disc_index: number;
  proposed_disc_name?: string;
  custom_disc_name?: string | null;
}): string {
  if (disc.custom_disc_name !== undefined && disc.custom_disc_name !== null) {
    return disc.custom_disc_name;
  }
  return disc.proposed_disc_name?.trim() || `Disc ${disc.disc_index}`;
}
