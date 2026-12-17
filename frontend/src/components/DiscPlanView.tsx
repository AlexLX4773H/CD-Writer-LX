import { useState } from "react";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronRight,
  Disc,
  Loader2,
  Lock,
  Palette,
  Plus,
  Scissors,
  Trash2,
  Unlock,
  Wand2,
  X,
} from "lucide-react";
import type { BurnPlan, DiscSegment, MediaType, RecommendedCompilation } from "../types";
import { formatBytes, formatEpNumber } from "../utils/format";
import { DiscNameInput } from "./DiscNameInput";

interface DiscPlanViewProps {
  plan: BurnPlan | null;
  discs: MediaType[];
  canRemoveDisc: boolean;
  lockOrder: boolean;
  forcedBreaks: Set<string>;
  recommendations: RecommendedCompilation[];
  recommending: boolean;
  loadingMoreRecommendations: boolean;
  hasMoreRecommendations: boolean;
  allowPartialRecommend: boolean;
  excludedEpisodesCount: number;
  onTogglePartialRecommend: (next: boolean) => void;
  onRecommendContent: () => void;
  onLoadMoreRecommendations: () => void;
  onApplyRecommendation: (rec: RecommendedCompilation) => void;
  onDismissRecommendations: () => void;
  onToggleLockOrder: () => void;
  onToggleBreak: (id: string) => void;
  onRemoveSegment: (seg: DiscSegment) => void;
  onRemoveEpisode: (seasonId: string, episodeId: string) => void;
  onRestoreExcludedEpisodes: () => void;
  onAppendDisc: (type: MediaType) => void;
  onRemoveDisc: (discIndex: number) => void;
  onSelectSuggestion: (targetType: "franchise" | "season", targetId: string) => void;
  onOpenCoverForDisc: (discIndex: number) => void;
  onOpenRenameLongFiles: () => void;
  onRenameDisc: (discIndex: number, nextName: string | null) => void;
}

const DISC_HEADER_ACCENT: Record<MediaType, string> = {
  CD: "border-l-4 border-l-[var(--cd-border)]",
  DVD: "border-l-4 border-l-[var(--dvd-accent)]",
  BD: "border-l-4 border-l-[var(--bd-accent)]",
};

const DISC_PILL_CLASS: Record<MediaType, string> = {
  CD: "disc-sheen-cd",
  DVD: "disc-sheen-dvd",
  BD: "disc-sheen-bd",
};

export function DiscPlanView({
  plan,
  discs,
  canRemoveDisc,
  lockOrder,
  forcedBreaks,
  recommendations,
  recommending,
  loadingMoreRecommendations,
  hasMoreRecommendations,
  allowPartialRecommend,
  excludedEpisodesCount,
  onTogglePartialRecommend,
  onRecommendContent,
  onLoadMoreRecommendations,
  onApplyRecommendation,
  onDismissRecommendations,
  onToggleLockOrder,
  onToggleBreak,
  onRemoveSegment,
  onRemoveEpisode,
  onRestoreExcludedEpisodes,
  onAppendDisc,
  onRemoveDisc,
  onSelectSuggestion,
  onOpenCoverForDisc,
  onOpenRenameLongFiles,
  onRenameDisc,
}: DiscPlanViewProps) {
  const [expandedSegments, setExpandedSegments] = useState<Record<string, boolean>>({});

  const toggleSeg = (key: string) => {
    setExpandedSegments((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const comboTitle = discs.length === 1 ? `1 ${discs[0]}` : `${discs.length} Discs (${discs.join(" + ")})`;

  const RecommendationsDeck = recommendations.length > 0 ? (
    <div className="rounded-lg border border-[var(--dvd-border)] bg-[var(--dvd-tint)] p-3.5 space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Wand2 className="h-4 w-4 text-[var(--dvd-accent)]" />
          <span className="text-xs font-bold text-[var(--dvd-ink)]">
            Recommended Compilations for {comboTitle}
          </span>
          <span className="rounded border border-[var(--dvd-border)] bg-[var(--bg-card)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--ink-secondary)]">
            Max 4 anime per disc
          </span>
          <span className="rounded border border-[var(--dvd-border)] bg-[var(--bg-card)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--ink-secondary)]">
            Max 2 options per anime
          </span>
        </div>

        <div className="flex items-center gap-3">
          <label className="inline-flex items-center gap-1.5 text-[11px] text-[var(--ink-secondary)] cursor-pointer">
            <input
              type="checkbox"
              checked={allowPartialRecommend}
              onChange={(e) => onTogglePartialRecommend(e.target.checked)}
            />
            Allow single seasons (e.g. S1 only)
          </label>
          <button
            type="button"
            onClick={onDismissRecommendations}
            className="text-[var(--ink-muted)] hover:text-[var(--ink-primary)]"
            title="Dismiss recommendations"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
        {recommendations.map((rec) => (
          <div
            key={rec.id}
            className="rounded-md border border-[var(--border-hairline)] bg-[var(--bg-card)] p-2.5 flex flex-col justify-between gap-2"
          >
            <div className="space-y-1">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-bold text-[var(--ink-primary)]">{rec.title}</span>
                <span className="text-[11px] font-semibold text-[var(--dvd-ink)] tabular-nums">
                  {formatBytes(rec.total_bytes)} / {formatBytes(rec.total_capacity_bytes)}
                </span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-sm bg-[var(--bg-subtle)] border border-[var(--border-hairline)]">
                <div
                  className="h-full bg-[var(--dvd-accent)]"
                  style={{ width: `${Math.min(100, rec.fill_percent)}%` }}
                />
              </div>
              <div className="text-[11px] text-[var(--ink-secondary)] leading-snug">
                {rec.franchise_names.join(" · ")}
              </div>
              {rec.notes.length > 0 && (
                <div className="text-[10px] text-[var(--ink-muted)]">{rec.notes[0]}</div>
              )}
            </div>

            <div className="flex items-center justify-between gap-2 pt-1 border-t border-[var(--border-hairline)]">
              <span className="text-[10px] text-[var(--ink-muted)] tabular-nums">
                {formatBytes(rec.remaining_bytes)} free · {rec.disc_count_used}{" "}
                {rec.disc_count_used === 1 ? "disc" : "discs"} used
              </span>
              <button
                type="button"
                onClick={() => onApplyRecommendation(rec)}
                className="inline-flex items-center gap-1 rounded border border-[var(--bd-accent)] bg-[var(--bd-accent)] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[var(--bd-accent-hover)]"
              >
                <Check className="h-3 w-3" /> Apply to Plan
              </button>
            </div>
          </div>
        ))}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--dvd-border)]">
        <span className="text-[11px] text-[var(--ink-muted)] tabular-nums">
          Showing {recommendations.length} {recommendations.length === 1 ? "option" : "options"}
        </span>
        {hasMoreRecommendations ? (
          <button
            type="button"
            onClick={onLoadMoreRecommendations}
            disabled={loadingMoreRecommendations || recommending}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--dvd-accent)] bg-[var(--dvd-accent)] px-3 py-1 text-[11px] font-semibold text-white hover:bg-[var(--dvd-accent-hover)] disabled:opacity-50"
          >
            {loadingMoreRecommendations ? (
              <>
                <Loader2 className="h-3 w-3 animate-spin" /> Loading more...
              </>
            ) : (
              <>
                <Plus className="h-3 w-3" /> Load More Recommendations
              </>
            )}
          </button>
        ) : (
          <span className="text-[11px] text-[var(--ink-muted)]">
            All matching recommendations shown
          </span>
        )}
      </div>
    </div>
  ) : null;

  if (!plan || plan.total_selected_bytes === 0) {
    return (
      <div className="space-y-3">
        {RecommendationsDeck}
        <div className="rounded-lg border border-dashed border-[var(--border-strong)] bg-[var(--bg-panel)] p-8 text-center space-y-4">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full border border-[var(--border-strong)] bg-[var(--bg-card)]">
            <Disc className="h-6 w-6 text-[var(--dvd-accent)]" />
          </div>
          <div className="space-y-1">
            <h3 className="text-sm font-bold text-[var(--ink-primary)]">
              No Anime Selected Yet
            </h3>
            <p className="text-xs text-[var(--ink-secondary)] max-w-md mx-auto">
              Pick shows from the library on the left, or let CD Writer LX recommend optimal anime combinations to fill your chosen <strong className="text-[var(--ink-primary)]">{comboTitle}</strong> stack cleanly.
            </p>
          </div>
          <div className="flex flex-col items-center gap-2">
            <button
              type="button"
              onClick={onRecommendContent}
              disabled={recommending}
              className="inline-flex items-center gap-2 rounded-md border border-[var(--dvd-accent)] bg-[var(--dvd-accent)] px-4 py-2 text-xs font-semibold text-white hover:bg-[var(--dvd-accent-hover)] disabled:opacity-50"
            >
              {recommending ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Wand2 className="h-4 w-4" />
              )}
              Recommend What Goes in {comboTitle}
            </button>
            <label className="inline-flex items-center gap-1.5 text-[11px] text-[var(--ink-muted)] cursor-pointer">
              <input
                type="checkbox"
                checked={allowPartialRecommend}
                onChange={(e) => onTogglePartialRecommend(e.target.checked)}
              />
              Allow recommending single seasons (e.g. Season 1 only) for multi-season anime
            </label>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {RecommendationsDeck}

      {/* Warnings & Overflow Alerts */}
      {plan.warnings.length > 0 && (
        <div
          className="rounded-lg border p-3 space-y-2"
          style={{ backgroundColor: "var(--warn-bg)", borderColor: "var(--warn-border)" }}
        >
          {plan.warnings.map((w, idx) => (
            <div key={idx} className="flex items-start gap-2 text-xs" style={{ color: "var(--warn-ink)" }}>
              <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
              <span>{w}</span>
            </div>
          ))}
          {plan.long_path_issues && plan.long_path_issues.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <button
                type="button"
                onClick={onOpenRenameLongFiles}
                className="inline-flex items-center gap-1.5 rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1 text-[11px] font-semibold text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
              >
                Review &amp; Rename Long Files ({plan.long_path_issues.length})...
              </button>
            </div>
          )}
          {plan.overflow_bytes > 0 && (
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <span className="text-[11px] font-medium" style={{ color: "var(--warn-ink)" }}>
                Quick expand combo:
              </span>
              {(["CD", "DVD", "BD"] as MediaType[]).map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => onAppendDisc(t)}
                  className="inline-flex items-center gap-1 rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2 py-0.5 text-[11px] font-semibold text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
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
        <span className="text-[var(--ink-muted)]">
          Episode-boundary cutoffs only · Franchise seasons kept contiguous
        </span>
        <button
          type="button"
          onClick={onToggleLockOrder}
          className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-[11px] font-semibold ${
            lockOrder
              ? "border-[var(--dvd-border)] bg-[var(--dvd-tint)] text-[var(--dvd-ink)]"
              : "border-[var(--border-strong)] bg-[var(--bg-panel)] text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)]"
          }`}
        >
          {lockOrder ? <Lock className="h-3 w-3" /> : <Unlock className="h-3 w-3" />}
          {lockOrder ? "Order Locked" : "Auto-Optimize Order"}
        </button>
      </div>

      {excludedEpisodesCount > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[var(--border-strong)] bg-[var(--bg-panel)] px-3 py-1.5 text-xs">
          <span className="text-[var(--ink-secondary)] tabular-nums">
            {excludedEpisodesCount} {excludedEpisodesCount === 1 ? "episode" : "episodes"} removed from active plan
          </span>
          <button
            type="button"
            onClick={onRestoreExcludedEpisodes}
            className="inline-flex items-center gap-1 rounded border border-[var(--bd-border)] bg-[var(--bd-tint)] px-2 py-0.5 text-[11px] font-semibold text-[var(--bd-ink)] hover:brightness-95"
          >
            Restore all
          </button>
        </div>
      )}

      {/* Per-Disc Cards */}
      {plan.discs.map((disc) => (
        <div
          key={disc.disc_index}
          className={`rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-card)] overflow-hidden ${DISC_HEADER_ACCENT[disc.media_type]}`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-hairline)] bg-[var(--bg-panel)] px-3.5 py-2.5">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2 tabular-nums">
                <span
                  className={`rounded border px-1.5 py-0 text-[10px] font-bold leading-4 ${DISC_PILL_CLASS[disc.media_type]}`}
                >
                  {disc.media_type}
                </span>
                <span className="text-[11px] font-semibold text-[var(--ink-muted)]">
                  #{disc.disc_index}
                </span>
                {disc.segments.length > 0 ? (
                  <DiscNameInput
                    disc={disc}
                    onRenameDisc={onRenameDisc}
                    className="min-w-[200px] flex-1 max-w-xl"
                  />
                ) : (
                  <span className="text-sm font-bold text-[var(--ink-primary)]">
                    Disc {disc.disc_index}
                  </span>
                )}
                <span className="rounded border border-[var(--border-hairline)] bg-[var(--bg-card)] px-2 py-0.5 text-[11px] font-medium text-[var(--ink-secondary)]">
                  {disc.fill_percent}% full
                </span>
              </div>
              <div className="text-[11px] text-[var(--ink-muted)] mt-0.5 tabular-nums">
                Used {formatBytes(disc.used_bytes)} of {formatBytes(disc.usable_capacity_bytes)} ·{" "}
                <span className="font-semibold" style={{ color: "var(--ok-ink)" }}>
                  {formatBytes(disc.remaining_bytes)} remaining
                </span>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {disc.segments.length > 0 && (
                <button
                  type="button"
                  onClick={() => onOpenCoverForDisc(disc.disc_index)}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[var(--dvd-border)] bg-[var(--dvd-tint)] px-2.5 py-1 text-xs font-semibold text-[var(--dvd-ink)] hover:brightness-95"
                >
                  <Palette className="h-3.5 w-3.5" /> Edit Disc Cover
                </button>
              )}
              {canRemoveDisc && (
                <button
                  type="button"
                  onClick={() => onRemoveDisc(disc.disc_index)}
                  className="inline-flex items-center gap-1 rounded-md border border-red-600/40 bg-red-600/15 px-2.5 py-1 text-xs font-semibold hover:bg-red-600 hover:text-white transition-colors"
                  style={{ color: "var(--err-ink)" }}
                  title={`Remove Disc ${disc.disc_index} (${disc.media_type})`}
                >
                  <Trash2 className="h-3.5 w-3.5" /> Remove
                </button>
              )}
            </div>
          </div>

          {disc.segments.length === 0 ? (
            <div className="p-4 text-xs text-[var(--ink-muted)] italic">
              Unused disc (no episodes assigned)
            </div>
          ) : (
            <div className="divide-y divide-[var(--border-hairline)]">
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
                          <ChevronDown className="h-3.5 w-3.5 text-[var(--ink-muted)] shrink-0" />
                        ) : (
                          <ChevronRight className="h-3.5 w-3.5 text-[var(--ink-muted)] shrink-0" />
                        )}
                        <span className="text-xs font-semibold text-[var(--ink-primary)] truncate">
                          {seg.season_folder_name}
                        </span>
                        {seg.is_partial_season && (
                          <span
                            className="rounded border px-1.5 py-0.5 text-[10px] font-semibold tabular-nums"
                            style={{
                              backgroundColor: "var(--warn-bg)",
                              borderColor: "var(--warn-border)",
                              color: "var(--warn-ink)",
                            }}
                          >
                            Ep {formatEpNumber(seg.ep_start)}–{formatEpNumber(seg.ep_end)}
                          </span>
                        )}
                        {labelBadge && (
                          <span className="rounded border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-1.5 py-0.5 text-[10px] text-[var(--ink-secondary)]">
                            Cover: {labelBadge}
                          </span>
                        )}
                      </button>

                      <div className="flex items-center gap-2 shrink-0 tabular-nums">
                        <button
                          type="button"
                          onClick={() => onToggleBreak(seg.season_id)}
                          title="Force start this season on next disc"
                          className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] border font-medium ${
                            hasBreak
                              ? "border-[var(--dvd-border)] bg-[var(--dvd-tint)] text-[var(--dvd-ink)]"
                              : "border-[var(--border-hairline)] text-[var(--ink-muted)] hover:text-[var(--ink-primary)] hover:bg-[var(--bg-subtle)]"
                          }`}
                        >
                          <Scissors className="h-2.5 w-2.5" />
                          {hasBreak ? "Split Forced" : "Next Disc"}
                        </button>
                        <span className="text-xs text-[var(--ink-secondary)] font-semibold">
                          {seg.episodes.length} eps · {formatBytes(seg.segment_size_bytes)}
                        </span>
                        <button
                          type="button"
                          onClick={() => onRemoveSegment(seg)}
                          title={
                            seg.is_partial_season
                              ? `Remove ${seg.season_folder_name} (Ep ${formatEpNumber(seg.ep_start)}–${formatEpNumber(seg.ep_end)}) from plan`
                              : `Remove ${seg.season_folder_name} from plan`
                          }
                          className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] border border-red-600/35 bg-red-600/10 font-medium hover:bg-red-600 hover:text-white transition-colors"
                          style={{ color: "var(--err-ink)" }}
                        >
                          <Trash2 className="h-2.5 w-2.5" />
                          Remove
                        </button>
                      </div>
                    </div>

                    {isOpen && (
                      <div className="mt-2 ml-5 max-h-48 overflow-y-auto rounded-md border border-[var(--border-hairline)] bg-[var(--bg-subtle)] p-2 space-y-1 tabular-nums">
                        {seg.episodes.map((ep) => (
                          <div
                            key={ep.id}
                            className="flex items-center justify-between gap-2 text-[11px] text-[var(--ink-primary)]"
                          >
                            <span className="truncate">
                              <span className="text-[var(--bd-accent)] font-mono font-semibold mr-1.5">
                                #{formatEpNumber(ep.episode_number)}
                              </span>
                              {ep.filename}
                            </span>
                            <div className="flex items-center gap-1.5 shrink-0">
                              <span className="text-[var(--ink-muted)]">
                                {formatBytes(ep.size_bytes)}
                              </span>
                              <button
                                type="button"
                                onClick={() => onRemoveEpisode(seg.season_id, ep.id)}
                                title={`Remove episode #${formatEpNumber(ep.episode_number)} from plan`}
                                className="rounded p-0.5 text-[var(--ink-muted)] hover:bg-red-600 hover:text-white transition-colors"
                              >
                                <X className="h-3 w-3" />
                              </button>
                            </div>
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
      {plan.overflow_bytes === 0 && plan.last_disc_remaining_bytes > 0 && (
        <div
          className="rounded-lg border p-3 space-y-2"
          style={{ backgroundColor: "var(--ok-bg)", borderColor: "var(--ok-border)" }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs font-bold tabular-nums" style={{ color: "var(--ok-ink)" }}>
              Fits Remaining Space ({formatBytes(plan.last_disc_remaining_bytes)} free
              {plan.discs.filter((d) => d.used_bytes === 0).length > 0
                ? " across remaining discs"
                : " on last disc"}
              )
            </div>
            <button
              type="button"
              onClick={onRecommendContent}
              disabled={recommending}
              className="inline-flex items-center gap-1 rounded border border-[var(--dvd-accent)] bg-[var(--dvd-accent)] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[var(--dvd-accent-hover)] disabled:opacity-50"
            >
              {recommending ? <Loader2 className="h-3 w-3 animate-spin" /> : <Wand2 className="h-3 w-3" />}
              Recommend Multi-Title Fill
            </button>
          </div>
          {plan.unselected_fitting_suggestions.length > 0 && (
            <div className="flex flex-wrap gap-1.5 tabular-nums">
              {plan.unselected_fitting_suggestions.slice(0, 10).map((sug) => (
                <button
                  key={sug.target_id}
                  type="button"
                  onClick={() => onSelectSuggestion(sug.target_type, sug.target_id)}
                  className="inline-flex items-center gap-1 rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1 text-[11px] font-medium text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
                >
                  <Plus className="h-3 w-3 text-[var(--ok-ink)]" /> {sug.title} ({formatBytes(sug.size_bytes)})
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
