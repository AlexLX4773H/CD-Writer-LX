import { Plus, Sparkles, X } from "lucide-react";
import type { ComboSuggestion, MediaType } from "../types";

interface DiscComboBuilderProps {
  discs: MediaType[];
  suggestions: ComboSuggestion[];
  onChangeDiscs: (discs: MediaType[]) => void;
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
  CD: "border-sky-500/40 bg-sky-950/50 text-sky-300",
  DVD: "border-indigo-500/40 bg-indigo-950/50 text-indigo-300",
  BD: "border-violet-500/40 bg-violet-950/50 text-violet-300",
};

export function DiscComboBuilder({
  discs,
  suggestions,
  onChangeDiscs,
}: DiscComboBuilderProps) {
  const removeDisc = (idx: number) => {
    if (discs.length <= 1) return;
    onChangeDiscs(discs.filter((_, i) => i !== idx));
  };

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3 space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-xs font-semibold text-slate-200">
          Single-Layer Target Discs <span className="text-slate-400 font-normal">(CD 700MB · DVD-5 4.7GB · BD-25 25GB)</span>
        </div>

        {/* Add custom single-layer buttons */}
        <div className="flex items-center gap-1.5">
          {(["CD", "DVD", "BD"] as MediaType[]).map((type) => (
            <button
              key={type}
              type="button"
              onClick={() => onChangeDiscs([...discs, type])}
              className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-800 px-2 py-1 text-[11px] font-medium text-slate-200 hover:bg-slate-700"
            >
              <Plus className="h-3 w-3" /> {type}
            </button>
          ))}
        </div>
      </div>

      {/* Quick Presets */}
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-[11px] text-slate-400 mr-1">Presets:</span>
        {PRESETS.map((preset) => {
          const active = JSON.stringify(preset.discs) === JSON.stringify(discs);
          return (
            <button
              key={preset.label}
              type="button"
              onClick={() => onChangeDiscs([...preset.discs])}
              className={`rounded-md px-2 py-1 text-[11px] font-medium transition ${
                active
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-800/80 text-slate-300 hover:bg-slate-700"
              }`}
            >
              {preset.label}
            </button>
          );
        })}
      </div>

      {/* Active Disc Strip */}
      <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
        <span className="text-[11px] text-slate-400 mr-1">Active Stack:</span>
        {discs.map((d, idx) => (
          <span
            key={`${d}-${idx}`}
            className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-medium ${BADGE_STYLE[d]}`}
          >
            #{idx + 1} {d}
            {discs.length > 1 && (
              <button
                type="button"
                onClick={() => removeDisc(idx)}
                className="opacity-70 hover:opacity-100"
                title="Remove disc"
              >
                <X className="h-3 w-3" />
              </button>
            )}
          </span>
        ))}
      </div>

      {/* Auto-Suggest Strip */}
      {suggestions.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 border-t border-slate-800 pt-2">
          <span className="inline-flex items-center gap-1 text-[11px] text-emerald-400 font-medium mr-1">
            <Sparkles className="h-3 w-3" /> Suggested:
          </span>
          {suggestions.map((sug) => (
            <button
              key={sug.label}
              type="button"
              onClick={() => onChangeDiscs([...sug.discs])}
              className="rounded-md border border-emerald-500/30 bg-emerald-950/30 px-2 py-0.5 text-[11px] text-emerald-200 hover:bg-emerald-900/40"
            >
              {sug.label} ({sug.fill_percent}% full)
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
