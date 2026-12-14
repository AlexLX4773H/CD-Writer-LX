import { useState } from "react";
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  Lock,
  Palette,
  Plus,
  Scissors,
  Sparkles,
  Unlock,
} from "lucide-react";
import type { BurnPlan, MediaType } from "../types";
import { formatBytes, formatEpNumber } from "../utils/format";

interface DiscPlanViewProps {
  plan: BurnPlan | null;
  lockOrder: boolean;
  forcedBreaks: Set<string>;
  onToggleLockOrder: () => void;
  onToggleBreak: (id: string) => void;
  onAppendDisc: (type: MediaType) => void;
  onSelectSuggestion: (targetType: "franchise" | "season", targetId: string) => void;
  onOpenCoverForDisc: (discIndex: number) => void;
}

export function DiscPlanView({
  plan,
  lockOrder,
  forcedBreaks,
  onToggleLockOrder,
  onToggleBreak,
  onAppendDisc,
  onSelectSuggestion,
  onOpenCoverForDisc,
}: DiscPlanViewProps) {
  const [expandedSegments, setExpandedSegments] = useState<Record<string, boolean>>({});

  const toggleSeg = (key: string) => {
    setExpandedSegments((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  if (!plan || plan.total_selected_bytes === 0) {
    return (
      <div className="rounded-xl border border-dashed border-slate-800 bg-slate-900/30 p-10 text-center text-sm text-slate-400">
        Select anime or individual seasons from the left library to compute an episode-safe,
        franchise-contiguous disc plan.
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {/* Warnings & Overflow Alerts */}
      {plan.warnings.length > 0 && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-950/30 p-3 space-y-2">
          {plan.warnings.map((w, idx) => (
            <div key={idx} className="flex items-start gap-2 text-xs text-amber-200">
              <AlertTriangle className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
              <span>{w}</span>
            </div>
          ))}
          {plan.overflow_bytes > 0 && (
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <span className="text-[11px] text-amber-300">Quick expand combo:</span>
              {(["CD", "DVD", "BD"] as MediaType[]).map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => onAppendDisc(t)}
                  className="inline-flex items-center gap-1 rounded bg-amber-500/20 border border-amber-400/40 px-2 py-0.5 text-[11px] font-medium text-amber-100 hover:bg-amber-500/30"
                >
                  <Plus className="h-3 w-3" /> Add {t}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Order Lock Bar */}
      <div className="flex items-center justify-between text-xs">
        <span className="text-slate-400">
          Episode-boundary cutoffs only · Franchise seasons kept contiguous
        </span>
        <button
          type="button"
          onClick={onToggleLockOrder}
          className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-[11px] font-medium ${
            lockOrder
              ? "border-indigo-500/50 bg-indigo-950/40 text-indigo-300"
              : "border-slate-700 bg-slate-900 text-slate-300"
          }`}
        >
          {lockOrder ? <Lock className="h-3 w-3" /> : <Unlock className="h-3 w-3" />}
          {lockOrder ? "Order Locked" : "Auto-Optimize Order"}
        </button>
      </div>

      {/* Per-Disc Cards */}
      {plan.discs.map((disc) => (
        <div
          key={disc.disc_index}
          className="rounded-xl border border-slate-800 bg-slate-900/70 overflow-hidden"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 bg-slate-900 px-3.5 py-2.5">
            <div>
              <div className="flex items-center gap-2">
                <span className="text-sm font-semibold text-slate-100">
                  Disc {disc.disc_index} — {disc.media_type}
                </span>
                <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300">
                  {disc.fill_percent}% full
                </span>
              </div>
              <div className="text-[11px] text-slate-400 mt-0.5">
                Used {formatBytes(disc.used_bytes)} of {formatBytes(disc.usable_capacity_bytes)} ·{" "}
                <span className="text-emerald-400">{formatBytes(disc.remaining_bytes)} remaining</span>
              </div>
            </div>

            {disc.segments.length > 0 && (
              <button
                type="button"
                onClick={() => onOpenCoverForDisc(disc.disc_index)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-600/20 px-2.5 py-1 text-xs font-medium text-indigo-300 hover:bg-indigo-600/30"
              >
                <Palette className="h-3.5 w-3.5" /> Edit Disc Cover
              </button>
            )}
          </div>

          {disc.segments.length === 0 ? (
            <div className="p-4 text-xs text-slate-500 italic">Unused disc (no episodes assigned)</div>
          ) : (
            <div className="divide-y divide-slate-800/70">
              {disc.segments.map((seg, segIdx) => {
                const segKey = `${disc.disc_index}-${seg.season_id}-${segIdx}`;
                const isOpen = !!expandedSegments[segKey];
                const labelBadge = disc.suggested_label_text[seg.franchise_id];
                const hasBreak = forcedBreaks.has(seg.season_id);

                return (
                  <div key={segKey} className="px-3.5 py-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => toggleSeg(segKey)}
                        className="flex items-center gap-1.5 text-left min-w-0"
                      >
                        {isOpen ? (
                          <ChevronDown className="h-3.5 w-3.5 text-slate-500 shrink-0" />
                        ) : (
                          <ChevronRight className="h-3.5 w-3.5 text-slate-500 shrink-0" />
                        )}
                        <span className="text-xs font-semibold text-slate-100 truncate">
                          {seg.season_folder_name}
                        </span>
                        {seg.is_partial_season && (
                          <span className="rounded bg-amber-500/20 border border-amber-500/40 px-1.5 py-0.5 text-[10px] font-medium text-amber-300">
                            Ep {formatEpNumber(seg.ep_start)}–{formatEpNumber(seg.ep_end)}
                          </span>
                        )}
                        {labelBadge && (
                          <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                            Cover: {labelBadge}
                          </span>
                        )}
                      </button>

                      <div className="flex items-center gap-2 shrink-0">
                        <button
                          type="button"
                          onClick={() => onToggleBreak(seg.season_id)}
                          title="Force start this season on next disc"
                          className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] border ${
                            hasBreak
                              ? "border-indigo-500/50 bg-indigo-950/50 text-indigo-300"
                              : "border-slate-700 text-slate-400 hover:text-slate-200"
                          }`}
                        >
                          <Scissors className="h-2.5 w-2.5" />
                          {hasBreak ? "Split Forced" : "Next Disc"}
                        </button>
                        <span className="text-xs text-slate-300 font-medium">
                          {seg.episodes.length} eps · {formatBytes(seg.segment_size_bytes)}
                        </span>
                      </div>
                    </div>

                    {isOpen && (
                      <div className="mt-2 ml-5 max-h-48 overflow-y-auto rounded-lg border border-slate-800 bg-slate-950/70 p-2 space-y-1">
                        {seg.episodes.map((ep) => (
                          <div
                            key={ep.id}
                            className="flex items-center justify-between gap-2 text-[11px] text-slate-300"
                          >
                            <span className="truncate">
                              <span className="text-indigo-400 font-mono mr-1.5">
                                #{formatEpNumber(ep.episode_number)}
                              </span>
                              {ep.filename}
                            </span>
                            <span className="text-slate-500 shrink-0">
                              {formatBytes(ep.size_bytes)}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      ))}

      {/* Top-up Fitting Suggestions */}
      {plan.unselected_fitting_suggestions.length > 0 && (
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-3 space-y-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-emerald-300">
            <Sparkles className="h-3.5 w-3.5" />
            Fits Remaining Space ({formatBytes(plan.last_disc_remaining_bytes)} free on last disc)
          </div>
          <div className="flex flex-wrap gap-1.5">
            {plan.unselected_fitting_suggestions.slice(0, 6).map((sug) => (
              <button
                key={sug.target_id}
                type="button"
                onClick={() => onSelectSuggestion(sug.target_type, sug.target_id)}
                className="inline-flex items-center gap-1 rounded-md border border-emerald-500/40 bg-slate-900/80 px-2.5 py-1 text-[11px] text-emerald-200 hover:bg-emerald-900/40"
              >
                <Plus className="h-3 w-3" /> {sug.title} ({formatBytes(sug.size_bytes)})
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
