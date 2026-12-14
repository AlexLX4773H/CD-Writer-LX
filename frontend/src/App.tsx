import { useCallback, useEffect, useState } from "react";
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
} from "./types";

export default function App() {
  const [library, setLibrary] = useState<LibraryIndex | null>(null);
  const [scanning, setScanning] = useState(false);

  const [selectedSeasonIds, setSelectedSeasonIds] = useState<Set<string>>(new Set());
  const [discs, setDiscs] = useState<MediaType[]>(["DVD"]);
  const [lockOrder, setLockOrder] = useState(false);
  const [forcedBreaks, setForcedBreaks] = useState<Set<string>>(new Set());

  const [plan, setPlan] = useState<BurnPlan | null>(null);
  const [suggestions, setSuggestions] = useState<ComboSuggestion[]>([]);
  const [coversByDisc, setCoversByDisc] = useState<Record<number, CoverConfig>>({});

  const [activeTab, setActiveTab] = useState<"plan" | "cover">("plan");
  const [selectedCoverDiscIdx, setSelectedCoverDiscIdx] = useState<number>(1);
  const [artPickerFranchise, setArtPickerFranchise] = useState<AnimeFranchise | null>(null);
  const [artCacheBust, setArtCacheBust] = useState(0);
  const [bulkJob, setBulkJob] = useState<BulkFetchStatus | null>(null);

  const [exportOpen, setExportOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);

  const loadLibrary = useCallback(async (rescan = false) => {
    setScanning(true);
    try {
      const lib = rescan ? await api.scanLibrary() : await api.getLibrary();
      setLibrary(lib);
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
    const [nextPlan, nextSuggestions] = await Promise.all([
      api.computePlan({
        selected_season_ids: seasonIds,
        discs,
        lock_franchise_order: lockOrder,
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
  }, [library, selectedSeasonIds, discs, lockOrder, forcedBreaks]);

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

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      <TopCapacityBar
        library={library}
        plan={plan}
        discs={discs}
        scanning={scanning}
        bulkJob={bulkJob}
        onRescan={() => void loadLibrary(true)}
        onFetchMissingArt={() => void handleFetchMissingArt()}
        onOpenSettings={() => setSettingsOpen(true)}
        onOpenExport={() => setExportOpen(true)}
      />

      <main className="mx-auto w-full max-w-[1680px] flex-1 p-4 grid grid-cols-1 lg:grid-cols-[42%_58%] gap-4 items-start">
        <LibrarySidebar
          library={library}
          selectedSeasonIds={selectedSeasonIds}
          lastDiscRemainingBytes={plan?.last_disc_remaining_bytes ?? 0}
          artCacheBust={artCacheBust}
          onToggleSeason={handleToggleSeason}
          onToggleFranchise={handleToggleFranchise}
          onClearSelection={() => setSelectedSeasonIds(new Set())}
          onOpenArtPicker={(fr) => setArtPickerFranchise(fr)}
        />

        <section className="space-y-3">
          {/* Tab Switcher */}
          <div className="flex items-center gap-2 border-b border-slate-800 pb-2">
            <button
              type="button"
              onClick={() => setActiveTab("plan")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                activeTab === "plan"
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-900 text-slate-300 hover:bg-slate-800"
              }`}
            >
              <Disc className="h-3.5 w-3.5" /> Disc Plan & Distribution
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("cover")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                activeTab === "cover"
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-900 text-slate-300 hover:bg-slate-800"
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
                onChangeDiscs={setDiscs}
              />
              <DiscPlanView
                plan={plan}
                lockOrder={lockOrder}
                forcedBreaks={forcedBreaks}
                onToggleLockOrder={() => setLockOrder((v) => !v)}
                onToggleBreak={handleToggleBreak}
                onAppendDisc={(t) => setDiscs((prev) => [...prev, t])}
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
              onSelectDiscIdx={setSelectedCoverDiscIdx}
              onUpdateCover={(idx, cov) =>
                setCoversByDisc((prev) => ({ ...prev, [idx]: cov }))
              }
              onOpenArtPicker={(fr) => setArtPickerFranchise(fr)}
              onArtUploaded={() => void handleArtworkSaved()}
            />
          )}
        </section>
      </main>

      <ArtworkPickerModal
        franchise={artPickerFranchise}
        onClose={() => setArtPickerFranchise(null)}
        onSaved={() => void handleArtworkSaved()}
      />

      <ExportModal
        open={exportOpen}
        plan={plan}
        coversByDisc={coversByDisc}
        onClose={() => setExportOpen(false)}
      />

      <SettingsDrawer
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onSaved={() => void recomputePlan()}
      />
    </div>
  );
}
