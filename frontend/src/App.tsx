import { useCallback, useEffect, useRef, useState } from "react";
import { Disc, Palette } from "lucide-react";
import { api } from "./api/client";
import { ArtworkPickerModal } from "./components/ArtworkPickerModal";
import { CoverEditorCanvas } from "./components/CoverEditorCanvas";
import { DiscComboBuilder } from "./components/DiscComboBuilder";
import { DiscPlanView } from "./components/DiscPlanView";
import { ExportModal } from "./components/ExportModal";
import { LibrarySidebar } from "./components/LibrarySidebar";
import { SettingsDrawer } from "./components/SettingsDrawer";
import { TopCapacityBar } from "./components/TopCapacityBar";
import type {
  AnimeFranchise,
  BulkFetchStatus,
  BurnPlan,
  ComboSuggestion,
  CoverConfig,
  LibraryIndex,
  MediaType,
  RecommendedCompilation,
  SettingsPublicResponse,
} from "./types";

const THEME_STORAGE_KEY = "cdwriter_theme_v1";

export default function App() {
  const [theme, setTheme] = useState<"light" | "dark">(() => {
    try {
      return localStorage.getItem(THEME_STORAGE_KEY) === "dark" ? "dark" : "light";
    } catch {
      return "light";
    }
  });

  const [library, setLibrary] = useState<LibraryIndex | null>(null);
  const [settings, setSettings] = useState<SettingsPublicResponse | null>(null);
  const [scanning, setScanning] = useState(false);

  const [selectedSeasonIds, setSelectedSeasonIds] = useState<Set<string>>(new Set());
  const [discs, setDiscs] = useState<MediaType[]>(["DVD"]);
  const [lockOrder, setLockOrder] = useState(false);
  const [sortedFranchiseIds, setSortedFranchiseIds] = useState<string[]>([]);
  const sortedFranchiseIdsRef = useRef<string[]>([]);
  sortedFranchiseIdsRef.current = sortedFranchiseIds;
  const lockedOrderSig = lockOrder ? sortedFranchiseIds.join(",") : "";
  const [forcedBreaks, setForcedBreaks] = useState<Set<string>>(new Set());

  const [plan, setPlan] = useState<BurnPlan | null>(null);
  const [suggestions, setSuggestions] = useState<ComboSuggestion[]>([]);
  const [recommendations, setRecommendations] = useState<RecommendedCompilation[]>([]);
  const [recommending, setRecommending] = useState(false);
  const [allowPartialRecommend, setAllowPartialRecommend] = useState(false);
  const [coversByDisc, setCoversByDisc] = useState<Record<number, CoverConfig>>({});

  const [activeTab, setActiveTab] = useState<"plan" | "cover">("plan");
  const [selectedCoverDiscIdx, setSelectedCoverDiscIdx] = useState<number>(1);
  const [artPickerTarget, setArtPickerTarget] = useState<{
    franchise: AnimeFranchise;
    seasonId?: string;
  } | null>(null);
  const [artCacheBust, setArtCacheBust] = useState(0);
  const [bulkJob, setBulkJob] = useState<BulkFetchStatus | null>(null);

  const [exportOpen, setExportOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);

  useEffect(() => {
    if (theme === "dark") {
      document.documentElement.setAttribute("data-theme", "dark");
    } else {
      document.documentElement.removeAttribute("data-theme");
    }
    try {
      localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // ignore storage errors
    }
  }, [theme]);

  const loadLibrary = useCallback(async (rescan = false) => {
    setScanning(true);
    try {
      const [lib, pubSettings] = await Promise.all([
        rescan ? api.scanLibrary() : api.getLibrary(),
        api.getSettings(),
      ]);
      setLibrary(lib);
      setSettings(pubSettings);
    } finally {
      setScanning(false);
    }
  }, []);

  useEffect(() => {
    void loadLibrary(false);
  }, [loadLibrary]);

  // Recompute plan + cover defaults whenever selection, disc stack, or breaks change
  const recomputePlan = useCallback(async () => {
    if (!library) return;
    const seasonIds = Array.from(selectedSeasonIds);
    const lockedIds = lockOrder ? sortedFranchiseIdsRef.current : [];
    const [nextPlan, nextSuggestions] = await Promise.all([
      api.computePlan({
        selected_season_ids: seasonIds,
        discs,
        lock_franchise_order: lockOrder,
        franchise_order_override: lockOrder && lockedIds.length > 0 ? lockedIds : null,
        forced_breaks: Array.from(forcedBreaks),
      }),
      api.suggestCombos(seasonIds),
    ]);
    setPlan(nextPlan);
    setSuggestions(nextSuggestions);

    const active = nextPlan.discs.filter((d) => d.segments.length > 0);
    const entries = await Promise.all(
      active.map(async (d) => {
        const cov = await api.getDefaultCover({ disc: d, plan_id: nextPlan.plan_id });
        return [d.disc_index, cov] as const;
      })
    );
    const nextCovers: Record<number, CoverConfig> = {};
    for (const [idx, cov] of entries) nextCovers[idx] = cov;
    setCoversByDisc(nextCovers);
  }, [library, selectedSeasonIds, discs, lockOrder, lockedOrderSig, forcedBreaks]);

  useEffect(() => {
    void recomputePlan();
  }, [recomputePlan]);

  // Poll bulk artwork job
  useEffect(() => {
    if (!bulkJob || bulkJob.status !== "running") return;
    const timer = setInterval(async () => {
      try {
        const latest = await api.getBulkJob(bulkJob.job_id);
        setBulkJob(latest);
        if (latest.status !== "running") {
          setArtCacheBust((n) => n + 1);
          await loadLibrary(true);
        }
      } catch {
        clearInterval(timer);
      }
    }, 1200);
    return () => clearInterval(timer);
  }, [bulkJob, loadLibrary]);

  const handleToggleSeason = (seasonId: string) => {
    setSelectedSeasonIds((prev) => {
      const next = new Set(prev);
      if (next.has(seasonId)) next.delete(seasonId);
      else next.add(seasonId);
      return next;
    });
  };

  const handleToggleFranchise = (fr: AnimeFranchise) => {
    const validIds = fr.seasons.filter((s) => !s.is_empty).map((s) => s.id);
    if (validIds.length === 0) return;
    setSelectedSeasonIds((prev) => {
      const next = new Set(prev);
      const allSelected = validIds.every((id) => next.has(id));
      for (const id of validIds) {
        if (allSelected) next.delete(id);
        else next.add(id);
      }
      return next;
    });
  };

  const handleSelectSuggestion = (targetType: "franchise" | "season", targetId: string) => {
    if (!library) return;
    setSelectedSeasonIds((prev) => {
      const next = new Set(prev);
      if (targetType === "season") {
        next.add(targetId);
      } else {
        const fr = library.franchises.find((f) => f.id === targetId);
        if (fr) {
          for (const s of fr.seasons) {
            if (!s.is_empty) next.add(s.id);
          }
        }
      }
      return next;
    });
  };

  const handleRecommendContent = async (allowPartialOverride?: boolean) => {
    const partial = allowPartialOverride ?? allowPartialRecommend;
    setRecommending(true);
    try {
      const recs = await api.recommendContent({
        discs,
        selected_season_ids: Array.from(selectedSeasonIds),
        allow_partial_franchise_seasons: partial,
      });
      setRecommendations(recs);
    } finally {
      setRecommending(false);
    }
  };

  const handleApplyRecommendation = (rec: RecommendedCompilation) => {
    setSelectedSeasonIds(new Set(rec.selected_season_ids));
    setRecommendations([]);
  };

  const handleToggleBreak = (seasonId: string) => {
    setForcedBreaks((prev) => {
      const next = new Set(prev);
      if (next.has(seasonId)) next.delete(seasonId);
      else next.add(seasonId);
      return next;
    });
  };

  const handleFetchMissingArt = async () => {
    const { job_id } = await api.startBulkFetch();
    const status = await api.getBulkJob(job_id);
    setBulkJob(status);
  };

  const handleArtworkSaved = async () => {
    setArtCacheBust((n) => n + 1);
    await loadLibrary(true);
  };

  const handleSettingsSaved = async () => {
    await loadLibrary(true);
    await recomputePlan();
  };

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--ink-primary)] flex flex-col">
      <TopCapacityBar
        library={library}
        plan={plan}
        discs={discs}
        scanning={scanning}
        bulkJob={bulkJob}
        theme={theme}
        onToggleTheme={() => setTheme((t) => (t === "light" ? "dark" : "light"))}
        onRescan={() => void loadLibrary(true)}
        onFetchMissingArt={() => void handleFetchMissingArt()}
        onOpenSettings={() => setSettingsOpen(true)}
        onOpenExport={() => setExportOpen(true)}
      />

      <main className="mx-auto w-full max-w-[2400px] flex-1 px-4 py-3 grid grid-cols-1 lg:grid-cols-[minmax(350px,31%)_1fr] xl:grid-cols-[minmax(370px,29%)_1fr] 2xl:grid-cols-[minmax(400px,26%)_1fr] gap-4 items-start">
        <LibrarySidebar
          library={library}
          selectedSeasonIds={selectedSeasonIds}
          lastDiscRemainingBytes={plan?.last_disc_remaining_bytes ?? 0}
          fittingFranchiseIds={plan?.fitting_franchise_ids}
          fittingSeasonIds={plan?.fitting_season_ids}
          artCacheBust={artCacheBust}
          onToggleSeason={handleToggleSeason}
          onToggleFranchise={handleToggleFranchise}
          onClearSelection={() => {
            setSelectedSeasonIds(new Set());
            setRecommendations([]);
          }}
          onOpenArtPicker={(fr, seasonId) => setArtPickerTarget({ franchise: fr, seasonId })}
          onSortedOrderChange={setSortedFranchiseIds}
        />

        <section className="space-y-3">
          {/* Tab Switcher */}
          <div className="flex items-center gap-2 border-b border-[var(--border-hairline)] pb-2">
            <button
              type="button"
              onClick={() => setActiveTab("plan")}
              className={`inline-flex items-center gap-1.5 rounded-md border px-3.5 py-1.5 text-xs font-semibold transition ${
                activeTab === "plan"
                  ? "bg-[var(--bd-accent)] border-[var(--bd-accent)] text-white"
                  : "bg-[var(--bg-panel)] border-[var(--border-hairline)] text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)]"
              }`}
            >
              <Disc className="h-3.5 w-3.5" /> Disc Plan & Distribution
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("cover")}
              className={`inline-flex items-center gap-1.5 rounded-md border px-3.5 py-1.5 text-xs font-semibold transition ${
                activeTab === "cover"
                  ? "bg-[var(--dvd-accent)] border-[var(--dvd-accent)] text-white"
                  : "bg-[var(--bg-panel)] border-[var(--border-hairline)] text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)]"
              }`}
            >
              <Palette className="h-3.5 w-3.5" /> Disc Cover Studio (.etdx)
            </button>
          </div>

          {activeTab === "plan" ? (
            <div className="space-y-3">
              <DiscComboBuilder
                discs={discs}
                suggestions={suggestions}
                hasSelectedAnime={selectedSeasonIds.size > 0}
                recommending={recommending}
                onChangeDiscs={(next) => {
                  setDiscs(next);
                  setRecommendations([]);
                }}
                onRecommendContent={() => void handleRecommendContent()}
              />
              <DiscPlanView
                plan={plan}
                discs={discs}
                canRemoveDisc={discs.length > 1}
                lockOrder={lockOrder}
                forcedBreaks={forcedBreaks}
                recommendations={recommendations}
                recommending={recommending}
                allowPartialRecommend={allowPartialRecommend}
                onTogglePartialRecommend={(next) => {
                  setAllowPartialRecommend(next);
                  if (recommendations.length > 0) {
                    void handleRecommendContent(next);
                  }
                }}
                onRecommendContent={() => void handleRecommendContent()}
                onApplyRecommendation={handleApplyRecommendation}
                onDismissRecommendations={() => setRecommendations([])}
                onToggleLockOrder={() => setLockOrder((v) => !v)}
                onToggleBreak={handleToggleBreak}
                onAppendDisc={(t) => setDiscs((prev) => [...prev, t])}
                onRemoveDisc={(discIndex) => {
                  setDiscs((prev) => (prev.length > 1 ? prev.filter((_, i) => i !== discIndex - 1) : prev));
                  setRecommendations([]);
                }}
                onSelectSuggestion={handleSelectSuggestion}
                onOpenCoverForDisc={(discIdx) => {
                  setSelectedCoverDiscIdx(discIdx);
                  setActiveTab("cover");
                }}
              />
            </div>
          ) : (
            <CoverEditorCanvas
              plan={plan}
              franchises={library?.franchises ?? []}
              coversByDisc={coversByDisc}
              selectedDiscIdx={selectedCoverDiscIdx}
              artCacheBust={artCacheBust}
              printPresets={settings?.print_presets ?? []}
              onSavePrintPresets={async (nextPresets) => {
                const updated = await api.updateSettings({ print_presets: nextPresets });
                setSettings(updated);
              }}
              onSelectDiscIdx={setSelectedCoverDiscIdx}
              onUpdateCover={(idx, cov) =>
                setCoversByDisc((prev) => ({ ...prev, [idx]: cov }))
              }
              onResetCover={async (discIdx) => {
                if (!plan) return;
                const disc = plan.discs.find((d) => d.disc_index === discIdx);
                if (!disc) return;
                const fresh = await api.getDefaultCover({
                  disc,
                  plan_id: plan.plan_id,
                  reset: true,
                });
                setCoversByDisc((prev) => ({ ...prev, [discIdx]: fresh }));
              }}
              onOpenArtPicker={(fr, seasonId) => setArtPickerTarget({ franchise: fr, seasonId })}
              onArtUploaded={() => void handleArtworkSaved()}
            />
          )}
        </section>
      </main>

      <ArtworkPickerModal
        franchise={artPickerTarget?.franchise ?? null}
        initialSeasonId={artPickerTarget?.seasonId}
        defaultMultiSelect={settings?.save_multiple_art_variants ?? false}
        onClose={() => setArtPickerTarget(null)}
        onSaved={() => void handleArtworkSaved()}
      />

      <ExportModal
        open={exportOpen}
        plan={plan}
        coversByDisc={coversByDisc}
        defaultSaveToCd={settings?.save_exports_to_cd_folder ?? false}
        onClose={() => setExportOpen(false)}
      />

      <SettingsDrawer
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onSaved={() => void handleSettingsSaved()}
      />
    </div>
  );
}
