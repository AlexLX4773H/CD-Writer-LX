import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Disc, Loader2, Palette, X } from "lucide-react";
import { api } from "./api/client";
import { ArtworkPickerModal } from "./components/ArtworkPickerModal";
import { CoverEditorCanvas } from "./components/CoverEditorCanvas";
import { DiscComboBuilder } from "./components/DiscComboBuilder";
import { DiscPlanView } from "./components/DiscPlanView";
import { ExportModal } from "./components/ExportModal";
import { LibrarySidebar } from "./components/LibrarySidebar";
import { RenameLongFilesModal } from "./components/RenameLongFilesModal";
import { SettingsDrawer } from "./components/SettingsDrawer";
import { TopCapacityBar } from "./components/TopCapacityBar";
import type {
  AnimeFranchise,
  BulkFetchStatus,
  BurnPlan,
  ComboSuggestion,
  CoverConfig,
  DiscSegment,
  LibraryIndex,
  MediaType,
  PrintMediaPreset,
  RecommendedCompilation,
  SettingsPublicResponse,
} from "./types";
import {
  applyPrintPresetToCover,
  computeDefaultBackgroundScale,
  computeDefaultLogoScale,
} from "./utils/coverSizing";

const THEME_STORAGE_KEY = "cdwriter_theme_v1";
const RECOMMEND_PAGE_SIZE = 4;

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
  const [excludedEpisodeIds, setExcludedEpisodeIds] = useState<Set<string>>(new Set());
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
  const [loadingMoreRecommendations, setLoadingMoreRecommendations] = useState(false);
  const [hasMoreRecommendations, setHasMoreRecommendations] = useState(false);
  const [allowPartialRecommend, setAllowPartialRecommend] = useState(false);
  const [coversByDisc, setCoversByDisc] = useState<Record<number, CoverConfig>>({});
  const coversByDiscRef = useRef<Record<number, CoverConfig>>({});
  coversByDiscRef.current = coversByDisc;
  const lastDiscSigRef = useRef<Record<number, string>>({});
  const refreshedArtFranchisesRef = useRef<Set<string>>(new Set());
  const jobFranchisesRef = useRef<Record<string, Set<string>>>({});
  const [customDiscNames, setCustomDiscNames] = useState<Record<number, string>>({});
  const customDiscNamesRef = useRef<Record<number, string>>({});
  customDiscNamesRef.current = customDiscNames;

  const [activeTab, setActiveTab] = useState<"plan" | "cover">("plan");
  const [selectedCoverDiscIdx, setSelectedCoverDiscIdx] = useState<number>(1);
  const [artPickerTarget, setArtPickerTarget] = useState<{
    franchise: AnimeFranchise;
    seasonId?: string;
  } | null>(null);
  const [artCacheBust, setArtCacheBust] = useState(0);
  const [artJobs, setArtJobs] = useState<BulkFetchStatus[]>([]);
  const artJobsRef = useRef(artJobs);
  artJobsRef.current = artJobs;

  const [exportOpen, setExportOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [renameModalOpen, setRenameModalOpen] = useState(false);
  const [pendingExportMode, setPendingExportMode] = useState<"dxp" | "bundle" | null>(null);
  const pendingExportCallbackRef = useRef<((updatedPlan?: BurnPlan) => Promise<void>) | null>(null);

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
      return { lib, pubSettings };
    } finally {
      setScanning(false);
    }
  }, []);

  useEffect(() => {
    void loadLibrary(false);
  }, [loadLibrary]);

  // Recompute plan + cover defaults whenever selection, disc stack, exclusions, or breaks change
  const computePlanWith = useCallback(
    async (
      libTarget: LibraryIndex | null,
      excludedTarget: Set<string>
    ): Promise<BurnPlan | null> => {
      if (!libTarget) return null;
      const refreshedFids = new Set(refreshedArtFranchisesRef.current);
      refreshedArtFranchisesRef.current.clear();
      const refreshAllArt = refreshedFids.has("*");
      const seasonIds = Array.from(selectedSeasonIds);
      const excludedIds = Array.from(excludedTarget);
      const lockedIds = lockOrder ? sortedFranchiseIdsRef.current : [];
      const [nextPlan, nextSuggestions] = await Promise.all([
        api.computePlan({
          selected_season_ids: seasonIds,
          discs,
          lock_franchise_order: lockOrder,
          franchise_order_override: lockOrder && lockedIds.length > 0 ? lockedIds : null,
          forced_breaks: Array.from(forcedBreaks),
          excluded_episode_ids: excludedIds,
        }),
        api.suggestCombos(seasonIds, excludedIds),
      ]);
      const mergedDiscs = nextPlan.discs.map((d) => {
        if (d.segments.length === 0) return { ...d, custom_disc_name: null };
        const override = customDiscNamesRef.current[d.disc_index];
        return override !== undefined ? { ...d, custom_disc_name: override } : d;
      });
      const nextPlanWithNames: BurnPlan = { ...nextPlan, discs: mergedDiscs };
      setPlan(nextPlanWithNames);
      setSuggestions(nextSuggestions);

      const active = nextPlanWithNames.discs.filter((d) => d.segments.length > 0);
      const entries = await Promise.all(
        active.map(async (d) => {
          const sig = `${d.media_type}|${d.segments.map((s) => `${s.season_id}:${s.ep_start}-${s.ep_end}:${s.episodes.length}`).join(",")}`;
          const existingCover = coversByDiscRef.current[d.disc_index];
          const prevSig = lastDiscSigRef.current[d.disc_index];
          const freshCov = await api.getDefaultCover({ disc: d, plan_id: nextPlan.plan_id });

          if (existingCover && prevSig === sig) {
            // Preserve manual positions/scale/BD/U edits, while populating or refreshing updated artwork
            const freshBySlot = new Map(freshCov.photos.map((p) => [p.slot_id, p]));
            const outerMm = existingCover.outer_diameter_mm || freshCov.outer_diameter_mm || 118;
            const updatedPhotos = existingCover.photos.map((p) => {
              if (p.role === "badge") return p;
              const slotMatch = freshBySlot.get(p.slot_id);
              const fp =
                (slotMatch && (!p.franchise_id || slotMatch.franchise_id === p.franchise_id)
                  ? slotMatch
                  : undefined) ??
                freshCov.photos.find(
                  (cand) => cand.role === p.role && cand.franchise_id === p.franchise_id
                );
              if (!fp || !fp.image_path) return p;
              const isNewForSlot = !p.image_path && Boolean(fp.image_path);
              const isRefreshed =
                refreshAllArt || (Boolean(p.franchise_id) && refreshedFids.has(p.franchise_id));
              if (isNewForSlot || isRefreshed) {
                const sameSlot =
                  fp.slot_id === p.slot_id && freshCov.template_id === existingCover.template_id;
                const nextScale = sameSlot
                  ? fp.scale
                  : p.role === "background"
                    ? computeDefaultBackgroundScale(fp.originalsize, existingCover.template_id, outerMm)
                    : computeDefaultLogoScale(fp.originalsize, existingCover.template_id);
                return {
                  ...p,
                  image_path: fp.image_path,
                  filename: fp.filename,
                  originalsize: fp.originalsize,
                  scale: nextScale,
                  scale_y: sameSlot ? fp.scale_y : null,
                };
              }
              return p;
            });
            for (const fp of freshCov.photos) {
              if (fp.role === "logo" && !updatedPhotos.some((p) => p.slot_id === fp.slot_id)) {
                updatedPhotos.push(fp);
              }
            }
            lastDiscSigRef.current[d.disc_index] = sig;
            return [d.disc_index, { ...existingCover, photos: updatedPhotos }] as const;
          }

          lastDiscSigRef.current[d.disc_index] = sig;
          return [d.disc_index, freshCov] as const;
        })
      );
      const nextCovers: Record<number, CoverConfig> = {};
      for (const [idx, cov] of entries) nextCovers[idx] = cov;
      setCoversByDisc(nextCovers);
      return nextPlanWithNames;
    },
    [selectedSeasonIds, discs, lockOrder, lockedOrderSig, forcedBreaks]
  );

  const recomputePlan = useCallback(async () => {
    await computePlanWith(library, excludedEpisodeIds);
  }, [computePlanWith, library, excludedEpisodeIds]);

  const handleConfirmRenameEpisodes = useCallback(
    async (
      items: Array<{ episode_id: string; new_filename: string }>
    ): Promise<{ ok: boolean; errors: string[] }> => {
      const res = await api.renameEpisodes(items);
      if (res.renamed_count === 0 && res.errors.length > 0) {
        return { ok: false, errors: res.errors };
      }

      const idMap = new Map(res.results.map((r) => [r.old_episode_id, r.new_episode_id]));
      const nextExcl = new Set<string>();
      for (const eid of excludedEpisodeIds) {
        nextExcl.add(idMap.get(eid) ?? eid);
      }
      setExcludedEpisodeIds(nextExcl);
      setLibrary(res.library);
      const freshPlan = await computePlanWith(res.library, nextExcl);

      if (res.errors.length > 0) {
        return { ok: false, errors: res.errors };
      }

      const pending = pendingExportCallbackRef.current;
      pendingExportCallbackRef.current = null;
      setPendingExportMode(null);
      setRenameModalOpen(false);
      if (pending) {
        await pending(freshPlan ?? undefined);
      }
      return { ok: true, errors: [] };
    },
    [computePlanWith, excludedEpisodeIds]
  );

  useEffect(() => {
    void recomputePlan();
  }, [recomputePlan]);

  // Poll all active background artwork jobs (bulk fetch + modal saves)
  const runningArtJobs = useMemo(
    () => artJobs.filter((j) => j.status === "running"),
    [artJobs]
  );
  const runningJobIdsKey = runningArtJobs.map((j) => j.job_id).join(",");
  const [cancellingJobIds, setCancellingJobIds] = useState<Set<string>>(() => new Set());

  const recordJobFranchises = useCallback((job: BulkFetchStatus) => {
    const bucket = (jobFranchisesRef.current[job.job_id] ??= new Set<string>());
    if (job.current_franchise_id) bucket.add(job.current_franchise_id);
    for (const fid of job.active_franchise_ids ?? []) {
      if (fid) bucket.add(fid);
    }
  }, []);

  const queueCompletedJobRefreshes = useCallback(
    (completedJobs: BulkFetchStatus[], previousJobs: BulkFetchStatus[] = []) => {
      for (const upd of completedJobs) {
        const oldJob = previousJobs.find((j) => j.job_id === upd.job_id);
        const ids = new Set<string>(jobFranchisesRef.current[upd.job_id] ?? []);
        for (const src of [oldJob, upd]) {
          if (!src) continue;
          if (src.current_franchise_id) ids.add(src.current_franchise_id);
          for (const fid of src.active_franchise_ids ?? []) {
            if (fid) ids.add(fid);
          }
        }
        delete jobFranchisesRef.current[upd.job_id];
        if (ids.size === 0 || upd.job_kind === "bulk") {
          refreshedArtFranchisesRef.current.add("*");
        } else {
          for (const fid of ids) refreshedArtFranchisesRef.current.add(fid);
        }
      }
    },
    []
  );

  useEffect(() => {
    if (!runningJobIdsKey) return;
    const idsToPoll = runningJobIdsKey.split(",").filter(Boolean);
    const timer = setInterval(async () => {
      try {
        const latestList = await Promise.all(idsToPoll.map((jid) => api.getBulkJob(jid)));
        const previous = artJobsRef.current;
        for (const upd of latestList) {
          if (upd.status === "running") {
            recordJobFranchises(upd);
          }
        }
        const completedWithArt = latestList.filter((upd) => {
          const oldJob = previous.find((job) => job.job_id === upd.job_id);
          return (
            oldJob?.status === "running" &&
            upd.status !== "running" &&
            (upd.succeeded > 0 || upd.completed > 0)
          );
        });
        setArtJobs((prev) =>
          prev.map((oldJob) => latestList.find((item) => item.job_id === oldJob.job_id) ?? oldJob)
        );
        if (completedWithArt.length > 0) {
          const lib = await api.getLibrary();
          queueCompletedJobRefreshes(completedWithArt, previous);
          setArtCacheBust((n) => n + 1);
          setLibrary(lib);
        }
      } catch {
        clearInterval(timer);
      }
    }, 600);
    return () => clearInterval(timer);
  }, [runningJobIdsKey, recordJobFranchises, queueCompletedJobRefreshes]);

  const resetRecommendations = useCallback(() => {
    setRecommendations([]);
    setHasMoreRecommendations(false);
  }, []);

  const findSeasonById = useCallback(
    (seasonId: string) => {
      if (!library) return null;
      for (const fr of library.franchises) {
        const found = fr.seasons.find((s) => s.id === seasonId);
        if (found) return found;
      }
      return null;
    },
    [library]
  );

  const purgeSeasonExclusions = useCallback(
    (seasonIdsToPurge: string[]) => {
      if (excludedEpisodeIds.size === 0 || seasonIdsToPurge.length === 0) return;
      const purgeEpIds = new Set<string>();
      for (const sid of seasonIdsToPurge) {
        const season = findSeasonById(sid);
        if (season) {
          for (const ep of season.episodes) purgeEpIds.add(ep.id);
        }
      }
      if (purgeEpIds.size === 0) return;
      setExcludedEpisodeIds((prev) => {
        const next = new Set(prev);
        for (const eid of purgeEpIds) next.delete(eid);
        return next;
      });
    },
    [excludedEpisodeIds.size, findSeasonById]
  );

  const handleToggleSeason = (seasonId: string) => {
    const turningOff = selectedSeasonIds.has(seasonId);
    setSelectedSeasonIds((prev) => {
      const next = new Set(prev);
      if (next.has(seasonId)) next.delete(seasonId);
      else next.add(seasonId);
      return next;
    });
    if (turningOff) {
      purgeSeasonExclusions([seasonId]);
    }
    resetRecommendations();
  };

  const handleToggleFranchise = (fr: AnimeFranchise) => {
    const validIds = fr.seasons.filter((s) => !s.is_empty).map((s) => s.id);
    if (validIds.length === 0) return;
    const allSelected = validIds.every((id) => selectedSeasonIds.has(id));
    setSelectedSeasonIds((prev) => {
      const next = new Set(prev);
      for (const id of validIds) {
        if (allSelected) next.delete(id);
        else next.add(id);
      }
      return next;
    });
    if (allSelected) {
      purgeSeasonExclusions(validIds);
    }
    resetRecommendations();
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
    resetRecommendations();
  };

  const excludeEpisodesFromSeason = useCallback(
    (seasonId: string, episodeIdsToRemove: string[]) => {
      if (episodeIdsToRemove.length === 0) return;
      const season = findSeasonById(seasonId);
      const allSeasonEpIds = season ? season.episodes.map((e) => e.id) : episodeIdsToRemove;

      const nextExcluded = new Set(excludedEpisodeIds);
      for (const eid of episodeIdsToRemove) nextExcluded.add(eid);

      const remainingCount = allSeasonEpIds.filter((eid) => !nextExcluded.has(eid)).length;
      if (remainingCount === 0) {
        setSelectedSeasonIds((prev) => {
          const next = new Set(prev);
          next.delete(seasonId);
          return next;
        });
        for (const eid of allSeasonEpIds) nextExcluded.delete(eid);
        setForcedBreaks((prev) => {
          if (!prev.has(seasonId)) return prev;
          const next = new Set(prev);
          next.delete(seasonId);
          return next;
        });
      }
      setExcludedEpisodeIds(nextExcluded);
      resetRecommendations();
    },
    [excludedEpisodeIds, findSeasonById, resetRecommendations]
  );

  const handleRemoveSegment = (seg: DiscSegment) => {
    excludeEpisodesFromSeason(
      seg.season_id,
      seg.episodes.map((e) => e.id)
    );
  };

  const handleRemoveEpisode = (seasonId: string, episodeId: string) => {
    excludeEpisodesFromSeason(seasonId, [episodeId]);
  };

  const handleRestoreSeasonEpisodes = (seasonId: string) => {
    purgeSeasonExclusions([seasonId]);
    resetRecommendations();
  };

  const handleRestoreAllExcludedEpisodes = () => {
    setExcludedEpisodeIds(new Set());
    resetRecommendations();
  };

  const handleRecommendContent = async (allowPartialOverride?: boolean) => {
    const partial = allowPartialOverride ?? allowPartialRecommend;
    setRecommending(true);
    try {
      const fetched = await api.recommendContent({
        discs,
        selected_season_ids: Array.from(selectedSeasonIds),
        allow_partial_franchise_seasons: partial,
        offset: 0,
        limit: RECOMMEND_PAGE_SIZE + 1,
        excluded_episode_ids: Array.from(excludedEpisodeIds),
      });
      setHasMoreRecommendations(fetched.length > RECOMMEND_PAGE_SIZE);
      setRecommendations(fetched.slice(0, RECOMMEND_PAGE_SIZE));
    } finally {
      setRecommending(false);
    }
  };

  const handleLoadMoreRecommendations = async () => {
    if (recommending || loadingMoreRecommendations || !hasMoreRecommendations) return;
    setLoadingMoreRecommendations(true);
    try {
      const fetched = await api.recommendContent({
        discs,
        selected_season_ids: Array.from(selectedSeasonIds),
        allow_partial_franchise_seasons: allowPartialRecommend,
        offset: recommendations.length,
        limit: RECOMMEND_PAGE_SIZE + 1,
        excluded_episode_ids: Array.from(excludedEpisodeIds),
      });
      const nextItems = fetched.slice(0, RECOMMEND_PAGE_SIZE);
      setHasMoreRecommendations(fetched.length > RECOMMEND_PAGE_SIZE);
      setRecommendations((prev) => {
        const seen = new Set(prev.map((r) => r.id));
        return [...prev, ...nextItems.filter((r) => !seen.has(r.id))];
      });
    } finally {
      setLoadingMoreRecommendations(false);
    }
  };

  const handleApplyRecommendation = (rec: RecommendedCompilation) => {
    setSelectedSeasonIds(new Set(rec.selected_season_ids));
    setExcludedEpisodeIds(new Set());
    setCustomDiscNames({});
    customDiscNamesRef.current = {};
    resetRecommendations();
  };

  const handleRenameDisc = useCallback((discIndex: number, nextName: string | null) => {
    setCustomDiscNames((prev) => {
      const next = { ...prev };
      if (nextName === null) {
        delete next[discIndex];
      } else {
        next[discIndex] = nextName;
      }
      customDiscNamesRef.current = next;
      return next;
    });
    setPlan((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        discs: prev.discs.map((d) =>
          d.disc_index === discIndex ? { ...d, custom_disc_name: nextName } : d
        ),
      };
    });
  }, []);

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
    setArtJobs((prev) => [...prev.filter((j) => j.status === "running"), status]);
  };

  const handleJobStarted = (job: BulkFetchStatus) => {
    recordJobFranchises(job);
    setArtJobs((prev) => [...prev.filter((j) => j.status === "running" || j.job_id === job.job_id), job]);
    if (job.status !== "running" && (job.succeeded > 0 || job.completed > 0)) {
      void (async () => {
        const lib = await api.getLibrary();
        queueCompletedJobRefreshes([job]);
        setArtCacheBust((n) => n + 1);
        setLibrary(lib);
      })();
    }
  };

  const handleCancelArtworkJob = async (jobId: string) => {
    setCancellingJobIds((prev) => {
      const next = new Set(prev);
      next.add(jobId);
      return next;
    });
    try {
      const updated = await api.cancelArtworkJob(jobId);
      setArtJobs((prev) => prev.map((j) => (j.job_id === jobId ? updated : j)));
      if (updated.succeeded > 0 || updated.completed > 0) {
        const lib = await api.getLibrary();
        queueCompletedJobRefreshes([updated], artJobsRef.current);
        setArtCacheBust((n) => n + 1);
        setLibrary(lib);
      }
    } catch {
      // Polling reconciles final status
    } finally {
      setCancellingJobIds((prev) => {
        const next = new Set(prev);
        next.delete(jobId);
        return next;
      });
    }
  };

  const handleCancelAllArtworkJobs = async () => {
    const ids = runningArtJobs.map((j) => j.job_id);
    if (ids.length === 0) return;
    setCancellingJobIds((prev) => {
      const next = new Set(prev);
      for (const id of ids) next.add(id);
      return next;
    });
    try {
      const updatedList = await Promise.all(ids.map((id) => api.cancelArtworkJob(id)));
      setArtJobs((prev) =>
        prev.map((j) => updatedList.find((u) => u.job_id === j.job_id) ?? j)
      );
      if (updatedList.some((u) => u.succeeded > 0 || u.completed > 0)) {
        const lib = await api.getLibrary();
        queueCompletedJobRefreshes(
          updatedList.filter((u) => u.succeeded > 0 || u.completed > 0),
          artJobsRef.current
        );
        setArtCacheBust((n) => n + 1);
        setLibrary(lib);
      }
    } catch {
      // Polling reconciles final status
    } finally {
      setCancellingJobIds((prev) => {
        const next = new Set(prev);
        for (const id of ids) next.delete(id);
        return next;
      });
    }
  };

  const handleArtworkSaved = async (franchiseId?: string) => {
    const lib = await api.getLibrary();
    refreshedArtFranchisesRef.current.add(franchiseId || "*");
    setArtCacheBust((n) => n + 1);
    setLibrary(lib);
  };

  const handleSettingsSaved = async () => {
    const { lib, pubSettings } = await loadLibrary(true);
    const activePreset =
      pubSettings.default_print_preset_id && pubSettings.print_presets
        ? pubSettings.print_presets.find((p) => p.id === pubSettings.default_print_preset_id)
        : null;
    if (activePreset) {
      const next: Record<number, CoverConfig> = {};
      for (const [k, cov] of Object.entries(coversByDiscRef.current)) {
        next[Number(k)] = applyPrintPresetToCover(cov, activePreset);
      }
      coversByDiscRef.current = next;
      setCoversByDisc(next);
    }
    await computePlanWith(lib, excludedEpisodeIds);
  };

  const handleSelectPrintPresetForAllDiscs = useCallback(
    async (preset: PrintMediaPreset): Promise<boolean> => {
      setCoversByDisc((prev) => {
        const next: Record<number, CoverConfig> = {};
        for (const [k, cov] of Object.entries(prev)) {
          next[Number(k)] = applyPrintPresetToCover(cov, preset);
        }
        coversByDiscRef.current = next;
        return next;
      });
      setSettings((prev) =>
        prev ? { ...prev, default_print_preset_id: preset.id } : prev
      );
      try {
        const updated = await api.updateSettings({ default_print_preset_id: preset.id });
        setSettings(updated);
        return true;
      } catch {
        return false;
      }
    },
    []
  );

  const handleArtworkCacheCleared = async () => {
    setArtJobs([]);
    jobFranchisesRef.current = {};
    lastDiscSigRef.current = {};
    const lib = await api.getLibrary();
    refreshedArtFranchisesRef.current.add("*");
    setArtCacheBust((n) => n + 1);
    setLibrary(lib);
  };

  const activeExcludedEpisodesCount = useMemo(() => {
    if (!library || excludedEpisodeIds.size === 0 || selectedSeasonIds.size === 0) return 0;
    let count = 0;
    for (const fr of library.franchises) {
      for (const s of fr.seasons) {
        if (!selectedSeasonIds.has(s.id)) continue;
        for (const ep of s.episodes) {
          if (excludedEpisodeIds.has(ep.id)) count += 1;
        }
      }
    }
    return count;
  }, [library, excludedEpisodeIds, selectedSeasonIds]);

  const fetchingFranchiseIds = useMemo(() => {
    const set = new Set<string>();
    for (const j of runningArtJobs) {
      if (j.current_franchise_id) set.add(j.current_franchise_id);
      for (const fid of j.active_franchise_ids ?? []) set.add(fid);
    }
    return set;
  }, [runningArtJobs]);

  const activeHeaderJob =
    runningArtJobs.find((j) => j.job_kind !== "select") ?? runningArtJobs[0] ?? null;

  const progressTotals = useMemo(() => {
    if (artJobs.length === 0) return null;
    const total = Math.max(1, artJobs.reduce((acc, j) => acc + Math.max(1, j.total), 0));
    const completed = artJobs.reduce(
      (acc, j) => acc + (j.status === "completed" ? Math.max(1, j.total) : j.completed),
      0
    );
    const pct = Math.min(100, Math.round((completed / total) * 100));
    const allWarnings = artJobs.flatMap((j) => j.warnings ?? []);
    const allErrors = artJobs.flatMap((j) => j.errors ?? []);
    const hasCancelled = artJobs.some((j) => j.status === "cancelled");
    const label =
      runningArtJobs.length > 0
        ? runningArtJobs
            .map((j) => `${j.current_anime || "Artwork"} (${j.stage || `${j.completed}/${j.total}`})`)
            .join(" · ")
        : hasCancelled
          ? `Cancelled artwork fetch (${completed}/${total} completed — kept saved art)`
          : `Completed ${artJobs.length} artwork task${artJobs.length === 1 ? "" : "s"}`;
    return {
      isRunning: runningArtJobs.length > 0,
      hasCancelled,
      pct,
      completed,
      total,
      label,
      warnings: allWarnings,
      errors: allErrors,
    };
  }, [artJobs, runningArtJobs]);

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--ink-primary)] flex flex-col">
      <TopCapacityBar
        library={library}
        plan={plan}
        discs={discs}
        scanning={scanning}
        bulkJob={activeHeaderJob}
        theme={theme}
        onToggleTheme={() => setTheme((t) => (t === "light" ? "dark" : "light"))}
        onRescan={() => void loadLibrary(true)}
        onFetchMissingArt={() => void handleFetchMissingArt()}
        onOpenSettings={() => setSettingsOpen(true)}
        onOpenExport={() => setExportOpen(true)}
      />

      {progressTotals && (
        <div className="border-b border-[var(--border-hairline)] bg-[var(--bg-panel)] px-4 py-2">
          <div className="mx-auto w-full max-w-[2400px] space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-2 min-w-0">
                {progressTotals.isRunning ? (
                  <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-[var(--bd-accent)]" />
                ) : progressTotals.hasCancelled ? (
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0" style={{ color: "var(--warn-ink)" }} />
                ) : (
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" style={{ color: "var(--ok-ink)" }} />
                )}
                <span className="font-semibold text-[var(--ink-primary)] truncate">
                  {progressTotals.isRunning
                    ? "Fetching Artwork in Background:"
                    : progressTotals.hasCancelled
                      ? "Artwork Job Cancelled:"
                      : "Artwork Tasks:"}
                </span>
                <span className="text-[var(--ink-secondary)] truncate">{progressTotals.label}</span>
              </div>
              <div className="flex items-center gap-2 shrink-0 tabular-nums">
                <span className="text-[11px] font-semibold text-[var(--bd-ink)]">
                  {progressTotals.completed}/{progressTotals.total} ({progressTotals.pct}%)
                </span>
                {progressTotals.isRunning ? (
                  <button
                    type="button"
                    onClick={() => void handleCancelAllArtworkJobs()}
                    disabled={runningArtJobs.every((j) => cancellingJobIds.has(j.job_id))}
                    className="inline-flex items-center gap-1 rounded border border-red-500/80 bg-red-600 px-2 py-0.5 text-[11px] font-semibold text-white hover:bg-red-500 disabled:opacity-50"
                    title={runningArtJobs.length > 1 ? "Cancel all running artwork jobs" : "Cancel artwork job"}
                  >
                    <X className="h-3 w-3" />
                    {runningArtJobs.length > 1 ? "Cancel All" : "Cancel"}
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => setArtJobs([])}
                    className="rounded p-0.5 text-[var(--ink-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--ink-primary)]"
                    title="Dismiss artwork progress"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            </div>

            {runningArtJobs.length > 1 && (
              <div className="flex flex-wrap items-center gap-1.5">
                {runningArtJobs.map((job) => (
                  <span
                    key={job.job_id}
                    className="inline-flex items-center gap-1.5 rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2 py-0.5 text-[10px] text-[var(--ink-secondary)]"
                  >
                    <span className="truncate max-w-[180px]">{job.current_anime || "Artwork"}</span>
                    <button
                      type="button"
                      onClick={() => void handleCancelArtworkJob(job.job_id)}
                      disabled={cancellingJobIds.has(job.job_id)}
                      className="rounded p-0.5 text-red-400 hover:bg-red-600 hover:text-white disabled:opacity-40"
                      title="Cancel this job"
                    >
                      <X className="h-2.5 w-2.5" />
                    </button>
                  </span>
                ))}
              </div>
            )}

            <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--bg-subtle)] border border-[var(--border-hairline)]">
              <div
                className="h-full bg-[var(--bd-accent)] transition-all duration-300"
                style={{ width: `${progressTotals.pct}%` }}
              />
            </div>

            {(progressTotals.warnings.length > 0 || progressTotals.errors.length > 0) && (
              <div
                className="flex items-start gap-1.5 rounded border px-2.5 py-1 text-[11px]"
                style={{
                  backgroundColor: "var(--warn-bg)",
                  borderColor: "var(--warn-border)",
                  color: "var(--warn-ink)",
                }}
              >
                <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                <span className="truncate">
                  {progressTotals.warnings[0] || progressTotals.errors[0]}
                </span>
              </div>
            )}
          </div>
        </div>
      )}

      <main className="mx-auto w-full max-w-[2400px] flex-1 px-4 py-3 grid grid-cols-1 lg:grid-cols-[minmax(350px,31%)_1fr] xl:grid-cols-[minmax(370px,29%)_1fr] 2xl:grid-cols-[minmax(400px,26%)_1fr] gap-4 items-start">
        <LibrarySidebar
          library={library}
          selectedSeasonIds={selectedSeasonIds}
          excludedEpisodeIds={excludedEpisodeIds}
          lastDiscRemainingBytes={plan?.last_disc_remaining_bytes ?? 0}
          fittingFranchiseIds={plan?.fitting_franchise_ids}
          fittingSeasonIds={plan?.fitting_season_ids}
          fetchingFranchiseIds={fetchingFranchiseIds}
          artCacheBust={artCacheBust}
          onToggleSeason={handleToggleSeason}
          onToggleFranchise={handleToggleFranchise}
          onRestoreSeasonEpisodes={handleRestoreSeasonEpisodes}
          onClearSelection={() => {
            setSelectedSeasonIds(new Set());
            setExcludedEpisodeIds(new Set());
            setCustomDiscNames({});
            customDiscNamesRef.current = {};
            resetRecommendations();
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
                  resetRecommendations();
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
                loadingMoreRecommendations={loadingMoreRecommendations}
                hasMoreRecommendations={hasMoreRecommendations}
                allowPartialRecommend={allowPartialRecommend}
                excludedEpisodesCount={activeExcludedEpisodesCount}
                onTogglePartialRecommend={(next) => {
                  setAllowPartialRecommend(next);
                  if (recommendations.length > 0) {
                    void handleRecommendContent(next);
                  }
                }}
                onRecommendContent={() => void handleRecommendContent()}
                onLoadMoreRecommendations={() => void handleLoadMoreRecommendations()}
                onApplyRecommendation={handleApplyRecommendation}
                onDismissRecommendations={resetRecommendations}
                onToggleLockOrder={() => setLockOrder((v) => !v)}
                onToggleBreak={handleToggleBreak}
                onRemoveSegment={handleRemoveSegment}
                onRemoveEpisode={handleRemoveEpisode}
                onRestoreExcludedEpisodes={handleRestoreAllExcludedEpisodes}
                onAppendDisc={(t) => {
                  setDiscs((prev) => [...prev, t]);
                  resetRecommendations();
                }}
                onRemoveDisc={(discIndex) => {
                  setDiscs((prev) => (prev.length > 1 ? prev.filter((_, i) => i !== discIndex - 1) : prev));
                  resetRecommendations();
                }}
                onSelectSuggestion={handleSelectSuggestion}
                onOpenCoverForDisc={(discIdx) => {
                  setSelectedCoverDiscIdx(discIdx);
                  setActiveTab("cover");
                }}
                onOpenRenameLongFiles={() => {
                  pendingExportCallbackRef.current = null;
                  setPendingExportMode(null);
                  setRenameModalOpen(true);
                }}
                onRenameDisc={handleRenameDisc}
              />
            </div>
          ) : (
            <CoverEditorCanvas
              plan={plan}
              franchises={library?.franchises ?? []}
              coversByDisc={coversByDisc}
              selectedDiscIdx={selectedCoverDiscIdx}
              artCacheBust={artCacheBust}
              fetchingFranchiseIds={fetchingFranchiseIds}
              printPresets={settings?.print_presets ?? []}
              onSelectDiscIdx={setSelectedCoverDiscIdx}
              onUpdateCover={(idx, cov) =>
                setCoversByDisc((prev) => ({ ...prev, [idx]: cov }))
              }
              onSelectPrintPreset={handleSelectPrintPresetForAllDiscs}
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
              onArtUploaded={(fid) => void handleArtworkSaved(fid)}
              onRenameDisc={handleRenameDisc}
            />
          )}
        </section>
      </main>

      <ArtworkPickerModal
        franchise={artPickerTarget?.franchise ?? null}
        initialSeasonId={artPickerTarget?.seasonId}
        defaultMultiSelect={settings?.save_multiple_art_variants ?? false}
        onClose={() => setArtPickerTarget(null)}
        onJobStarted={handleJobStarted}
      />

      <ExportModal
        open={exportOpen}
        plan={plan}
        coversByDisc={coversByDisc}
        defaultSaveToCd={settings?.save_exports_to_cd_folder ?? true}
        onOpenRenameLongFiles={() => {
          pendingExportCallbackRef.current = null;
          setPendingExportMode(null);
          setRenameModalOpen(true);
        }}
        onRequestRenameForExport={(mode, proceedExport) => {
          pendingExportCallbackRef.current = proceedExport;
          setPendingExportMode(mode);
          setRenameModalOpen(true);
        }}
        onClose={() => setExportOpen(false)}
      />

      <RenameLongFilesModal
        open={renameModalOpen}
        candidates={plan?.long_path_issues ?? []}
        exportModePending={pendingExportMode}
        onConfirmRename={handleConfirmRenameEpisodes}
        onSkipAndExport={() => {
          const pending = pendingExportCallbackRef.current;
          pendingExportCallbackRef.current = null;
          setPendingExportMode(null);
          setRenameModalOpen(false);
          if (pending) void pending();
        }}
        onClose={() => {
          pendingExportCallbackRef.current = null;
          setPendingExportMode(null);
          setRenameModalOpen(false);
        }}
      />

      <SettingsDrawer
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onSaved={() => void handleSettingsSaved()}
        onCacheCleared={() => void handleArtworkCacheCleared()}
      />
    </div>
  );
}
