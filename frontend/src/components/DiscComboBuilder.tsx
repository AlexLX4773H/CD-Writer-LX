import { Disc, Loader2, Plus, Wand2, X } from "lucide-react";
import type { ComboSuggestion, MediaType } from "../types";

interface DiscComboBuilderProps {
  discs: MediaType[];
  suggestions: ComboSuggestion[];
  hasSelectedAnime: boolean;
  recommending: boolean;
  onChangeDiscs: (discs: MediaType[]) => void;
  onRecommendContent: () => void;
}

const PRESETS: { label: string; discs: MediaType[] }[] = [
  { label: "1 DVD", discs: ["DVD"] },
  { label: "2 DVD", discs: ["DVD", "DVD"] },
  { label: "3 DVD", discs: ["DVD", "DVD", "DVD"] },
  { label: "1 DVD + 1 CD", discs: ["DVD", "CD"] },
  { label: "2 DVD + 1 CD", discs: ["DVD", "DVD", "CD"] },
  { label: "1 BD", discs: ["BD"] },
  { label: "2 BD", discs: ["BD", "BD"] },
];

const BADGE_STYLE: Record<MediaType, string> = {
  CD: "disc-sheen-cd",
  DVD: "disc-sheen-dvd",
  BD: "disc-sheen-bd",
};

const ADD_BTN_STYLE: Record<MediaType, string> = {
  CD: "bg-[var(--cd-bg)] border-[var(--cd-border)] text-[var(--cd-ink)] hover:brightness-95",
  DVD: "bg-[var(--dvd-tint)] border-[var(--dvd-border)] text-[var(--dvd-ink)] hover:brightness-95",
  BD: "bg-[var(--bd-tint)] border-[var(--bd-border)] text-[var(--bd-ink)] hover:brightness-95",
};

export function DiscComboBuilder({
  discs,
  suggestions,
  hasSelectedAnime,
  recommending,
  onChangeDiscs,
  onRecommendContent,
}: DiscComboBuilderProps) {
  const removeDisc = (idx: number) => {
    if (discs.length <= 1) return;
    onChangeDiscs(discs.filter((_, i) => i !== idx));
  };

  return (
    <div className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-panel)] p-3 space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-xs font-bold text-[var(--ink-primary)]">
          Single-Layer Target Discs{" "}
          <span className="text-[var(--ink-muted)] font-normal tabular-nums">
            (CD 700 MB · DVD-5 4.7 GB · BD-25 25 GB)
          </span>
        </div>

        {/* Add custom single-layer buttons + Recommend button */}
        <div className="flex flex-wrap items-center gap-1.5">
          {(["CD", "DVD", "BD"] as MediaType[]).map((type) => (
            <button
              key={type}
              type="button"
              onClick={() => onChangeDiscs([...discs, type])}
              className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] font-semibold transition ${ADD_BTN_STYLE[type]}`}
            >
              <Plus className="h-3 w-3" /> {type}
            </button>
          ))}

          <button
            type="button"
            onClick={onRecommendContent}
            disabled={recommending}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--dvd-accent)] bg-[var(--dvd-accent)] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[var(--dvd-accent-hover)] disabled:opacity-50"
            title="Recommend optimal anime from your library to fill these discs (up to 4 anime per disc)"
          >
            {recommending ? (
              <Loader2 className="h-3 w-3 animate-spin" />
            ) : (
              <Wand2 className="h-3 w-3" />
            )}
            {hasSelectedAnime ? "Recommend Top-Up" : "Recommend Anime for Discs"}
          </button>
        </div>
      </div>

      {/* Quick Presets */}
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-[11px] font-medium text-[var(--ink-muted)] mr-1">Presets:</span>
        {PRESETS.map((preset) => {
          const active = JSON.stringify(preset.discs) === JSON.stringify(discs);
          return (
            <button
              key={preset.label}
              type="button"
              onClick={() => onChangeDiscs([...preset.discs])}
              className={`rounded-md border px-2 py-1 text-[11px] font-medium transition ${
                active
                  ? "bg-[var(--bd-accent)] border-[var(--bd-accent)] text-white"
                  : "bg-[var(--bg-card)] border-[var(--border-hairline)] text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)]"
              }`}
            >
              {preset.label}
            </button>
          );
        })}
      </div>

      {/* Active Disc Stack */}
      <div className="flex flex-wrap items-center gap-1.5 pt-0.5 tabular-nums">
        <span className="text-[11px] font-medium text-[var(--ink-muted)] mr-1">Active Stack:</span>
        {discs.map((d, idx) => (
          <span
            key={`${d}-${idx}`}
            className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-semibold ${BADGE_STYLE[d]}`}
          >
            <Disc className="h-3 w-3 opacity-85" />
            #{idx + 1} {d}
            {discs.length > 1 && (
              <button
                type="button"
                onClick={() => removeDisc(idx)}
                className="opacity-75 hover:opacity-100"
                title="Remove disc"
              >
                <X className="h-3 w-3" />
              </button>
            )}
          </span>
        ))}
      </div>

      {/* Auto-Suggest Disc Combo Strip (when anime are selected) */}
      {hasSelectedAnime && suggestions.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 border-t border-[var(--border-hairline)] pt-2 tabular-nums">
          <span className="text-[11px] font-semibold text-[var(--bd-ink)] mr-1">
            Best Discs for Selection:
          </span>
          {suggestions.map((sug) => (
            <button
              key={sug.label}
              type="button"
              onClick={() => onChangeDiscs([...sug.discs])}
              className="rounded-md border border-[var(--bd-border)] bg-[var(--bd-tint)] px-2 py-0.5 text-[11px] font-medium text-[var(--bd-ink)] hover:brightness-95"
            >
              {sug.label} ({sug.fill_percent}% full)
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
