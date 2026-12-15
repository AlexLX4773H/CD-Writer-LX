import { useEffect, useState } from "react";
import { SettingsStatsPanel } from "./SettingsStatsPanel";
import { CheckCircle2, FolderPlus, Loader2, Plus, ShieldAlert, Trash2, X } from "lucide-react";
import { api } from "../api/client";
import type { AnimeRootMapping, PrintMediaPreset, SettingsPublicResponse } from "../types";

interface SettingsDrawerProps {
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
  onCacheCleared?: () => void;
}

export function SettingsDrawer({ open, onClose, onSaved, onCacheCleared }: SettingsDrawerProps) {
  const [settings, setSettings] = useState<SettingsPublicResponse | null>(null);
  const [animeRoots, setAnimeRoots] = useState<AnimeRootMapping[]>([]);
  const [cdBytes, setCdBytes] = useState(700_000_000);
  const [dvdBytes, setDvdBytes] = useState(4_620_000_000);
  const [bdBytes, setBdBytes] = useState(24_200_000_000);
  const [safetyMargin, setSafetyMargin] = useState(0);
  const [flattenSubfolders, setFlattenSubfolders] = useState(true);
  const [avoidOrphan, setAvoidOrphan] = useState(true);
  const [defaultFont, setDefaultFont] = useState("Pristina");
  const [saveToCd, setSaveToCd] = useState(false);
  const [saveExportsToCd, setSaveExportsToCd] = useState(false);
  const [perSeasonArt, setPerSeasonArt] = useState(false);
  const [saveMultiVariants, setSaveMultiVariants] = useState(false);
  const [defaultPrintPresetId, setDefaultPrintPresetId] = useState<string>("");
  const [printPresets, setPrintPresets] = useState<PrintMediaPreset[]>([]);
  const [newPresetName, setNewPresetName] = useState("");
  const [newPresetInner, setNewPresetInner] = useState("23");
  const [newPresetOuter, setNewPresetOuter] = useState("118");

  const [fanartKey, setFanartKey] = useState("");
  const [fanartClientKey, setFanartClientKey] = useState("");
  const [tmdbKey, setTmdbKey] = useState("");
  const [testMsg, setTestMsg] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [activeTab, setActiveTab] = useState<"settings" | "stats">("settings");

  useEffect(() => {
    if (!open) return;
    setActiveTab("settings");
    api.getSettings().then((s) => {
      setSettings(s);
      setAnimeRoots(
        s.anime_roots && s.anime_roots.length > 0
          ? s.anime_roots
          : [
              {
                id: "root_1",
                label: "Primary",
                container_path: "/media/anime",
                windows_host_root: s.windows_host_root,
                enabled: true,
              },
            ]
      );
      setCdBytes(s.media_capacities.CD);
      setDvdBytes(s.media_capacities.DVD);
      setBdBytes(s.media_capacities.BD);
      setSafetyMargin(s.safety_margin_percent);
      setFlattenSubfolders(s.flatten_release_subfolders);
      setAvoidOrphan(s.avoid_orphan_single_episode);
      setDefaultFont(s.default_font);
      setSaveToCd(s.save_fetched_art_to_cd_folder);
      setSaveExportsToCd(s.save_exports_to_cd_folder);
      setPerSeasonArt(s.per_season_artwork);
      setSaveMultiVariants(s.save_multiple_art_variants);
      setDefaultPrintPresetId(s.default_print_preset_id ?? "");
      setPrintPresets(s.print_presets ?? []);
      setNewPresetName("");
      setFanartKey("");
      setFanartClientKey("");
      setTmdbKey("");
      setTestMsg(null);
    });
  }, [open]);

  if (!open) return null;

  const handleAddRoot = () => {
    const nextIdx = animeRoots.length + 1;
    setAnimeRoots((prev) => [
      ...prev,
      {
        id: `root_${Date.now().toString(36)}`,
        label: `Folder ${nextIdx}`,
        container_path: `/media/anime_${nextIdx}`,
        windows_host_root: `D:\\Anime_${nextIdx}`,
        enabled: true,
      },
    ]);
  };

  const handleUpdateRoot = (idx: number, patch: Partial<AnimeRootMapping>) => {
    setAnimeRoots((prev) => prev.map((r, i) => (i === idx ? { ...r, ...patch } : r)));
  };

  const handleRemoveRoot = (idx: number) => {
    if (animeRoots.length <= 1) return;
    setAnimeRoots((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      const cleanedRoots = animeRoots.filter((r) => r.container_path.trim());
      await api.updateSettings({
        anime_roots: cleanedRoots,
        windows_host_root: cleanedRoots[0]?.windows_host_root || settings?.windows_host_root,
        media_capacities: { CD: cdBytes, DVD: dvdBytes, BD: bdBytes },
        safety_margin_percent: safetyMargin,
        flatten_release_subfolders: flattenSubfolders,
        avoid_orphan_single_episode: avoidOrphan,
        default_font: defaultFont,
        save_fetched_art_to_cd_folder: saveToCd,
        save_exports_to_cd_folder: saveExportsToCd,
        per_season_artwork: perSeasonArt,
        save_multiple_art_variants: saveMultiVariants,
        print_presets: printPresets,
        default_print_preset_id: defaultPrintPresetId || null,
        ...(fanartKey.trim() ? { fanart_tv_api_key: fanartKey.trim() } : {}),
        ...(fanartClientKey.trim() ? { fanart_tv_client_key: fanartClientKey.trim() } : {}),
        ...(tmdbKey.trim() ? { tmdb_api_key: tmdbKey.trim() } : {}),
      });
      onSaved();
      onClose();
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async (provider: "fanart" | "tmdb") => {
    const key = provider === "fanart" ? fanartKey : tmdbKey;
    const res = await api.testConnection(provider, key, fanartClientKey);
    setTestMsg(res.message);
  };

  const primaryWinRoot = (animeRoots[0]?.windows_host_root || "L:\\Anime\\Anime_1").replace(/\\+$/, "");
  const sampleTranslated = `${primaryWinRoot}\\Dandadan\\Dandadan - 01.mkv`;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/55 backdrop-blur-[2px]">
      <div className="flex h-full w-full max-w-xl flex-col border-l border-[var(--border-strong)] bg-[var(--bg-panel)] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[var(--border-hairline)] bg-[var(--bg-card)] px-5 py-3">
          <div className="flex items-center gap-3">
            <h2 className="text-sm font-bold text-[var(--ink-primary)]">CD Writer LX Settings</h2>
            <div className="inline-flex rounded-md border border-[var(--border-strong)] bg-[var(--bg-panel)] p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setActiveTab("settings")}
                className={`rounded px-2.5 py-1 font-semibold transition-colors ${
                  activeTab === "settings"
                    ? "bg-[var(--bd-accent)] text-white"
                    : "text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
                }`}
              >
                Settings
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("stats")}
                className={`rounded px-2.5 py-1 font-semibold transition-colors ${
                  activeTab === "stats"
                    ? "bg-[var(--bd-accent)] text-white"
                    : "text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
                }`}
              >
                Storage & Stats
              </button>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-[var(--ink-muted)] hover:text-[var(--ink-primary)]"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {activeTab === "stats" ? (
          <SettingsStatsPanel onCacheCleared={onCacheCleared} />
        ) : (
        <div className="flex-1 overflow-y-auto p-5 space-y-5 text-xs">
          {/* Multi-Folder Anime Source Roots */}
          <div className="space-y-2.5">
            <div className="flex items-center justify-between">
              <div>
                <div className="font-bold text-[var(--ink-primary)]">
                  Library Source Folders (Multi-Path Scanner)
                </div>
                <div className="text-[11px] text-[var(--ink-muted)]">
                  Scan multiple mounted container paths (or local Windows folders) and map each to its Windows path for `.dxp`.
                </div>
              </div>
              <button
                type="button"
                onClick={handleAddRoot}
                className="inline-flex items-center gap-1 rounded-md border border-[var(--bd-accent)] bg-[var(--bd-tint)] px-2.5 py-1 text-[11px] font-semibold text-[var(--bd-ink)] hover:brightness-95 shrink-0"
              >
                <FolderPlus className="h-3.5 w-3.5" /> Add Path
              </button>
            </div>

            <div className="space-y-2">
              {animeRoots.map((root, idx) => (
                <div
                  key={root.id}
                  className="rounded-md border border-[var(--border-hairline)] bg-[var(--bg-card)] p-2.5 space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 flex-1">
                      <input
                        type="checkbox"
                        checked={root.enabled}
                        onChange={(e) => handleUpdateRoot(idx, { enabled: e.target.checked })}
                        title="Enable scanning this folder"
                      />
                      <input
                        type="text"
                        value={root.label}
                        onChange={(e) => handleUpdateRoot(idx, { label: e.target.value })}
                        placeholder="Label (e.g. Drive L)"
                        className="w-36 rounded border border-[var(--border-strong)] bg-[var(--bg-panel)] px-2 py-1 text-xs font-semibold text-[var(--ink-primary)]"
                      />
                    </div>
                    {animeRoots.length > 1 && (
                      <button
                        type="button"
                        onClick={() => handleRemoveRoot(idx)}
                        className="hover:opacity-80"
                        style={{ color: "var(--err-ink)" }}
                        title="Remove folder"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <div>
                      <label className="text-[10px] font-medium text-[var(--ink-muted)]">
                        Container / Local Scan Path
                      </label>
                      <input
                        type="text"
                        value={root.container_path}
                        onChange={(e) => handleUpdateRoot(idx, { container_path: e.target.value })}
                        placeholder="/media/anime"
                        className="mt-0.5 w-full rounded border border-[var(--border-strong)] bg-[var(--bg-panel)] px-2 py-1 text-xs font-mono text-[var(--ink-primary)]"
                      />
                    </div>
                    <div>
                      <label className="text-[10px] font-medium text-[var(--ink-muted)]">
                        Windows Host Root (for .dxp)
                      </label>
                      <input
                        type="text"
                        value={root.windows_host_root}
                        onChange={(e) => handleUpdateRoot(idx, { windows_host_root: e.target.value })}
                        placeholder="L:\Anime\Anime_1"
                        className="mt-0.5 w-full rounded border border-[var(--border-strong)] bg-[var(--bg-panel)] px-2 py-1 text-xs font-mono text-[var(--ink-primary)]"
                      />
                    </div>
                  </div>
                </div>
              ))}
            </div>

            <div className="rounded border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-2.5 py-1.5 text-[11px] text-[var(--ink-muted)] font-mono truncate">
              Primary .dxp preview: {sampleTranslated}
            </div>
          </div>

          {/* Artwork API Keys */}
          <div className="space-y-3 border-t border-[var(--border-hairline)] pt-4">
            <div className="font-bold text-[var(--ink-primary)]">Artwork Provider API Keys</div>
            <div className="space-y-1">
              <div className="flex justify-between">
                <label className="text-[var(--ink-secondary)] font-medium">Fanart.tv API Key</label>
                {settings?.has_fanart_tv_api_key && (
                  <span className="font-medium" style={{ color: "var(--ok-ink)" }}>
                    Saved ({settings.fanart_tv_api_key_masked})
                  </span>
                )}
              </div>
              <div className="flex gap-2">
                <input
                  type="password"
                  value={fanartKey}
                  onChange={(e) => setFanartKey(e.target.value)}
                  placeholder={settings?.has_fanart_tv_api_key ? "Leave blank to keep saved key" : "Enter Fanart.tv v3 key"}
                  className="flex-1 rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-1.5 text-[var(--ink-primary)]"
                />
                <button
                  type="button"
                  onClick={() => handleTest("fanart")}
                  className="rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1 font-medium text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
                >
                  Test
                </button>
              </div>
            </div>

            <div className="space-y-1">
              <div className="flex justify-between">
                <label className="text-[var(--ink-secondary)] font-medium">
                  Fanart.tv Client Key (optional)
                </label>
                {settings?.has_fanart_tv_client_key && (
                  <span className="font-medium" style={{ color: "var(--ok-ink)" }}>
                    Saved ({settings.fanart_tv_client_key_masked})
                  </span>
                )}
              </div>
              <input
                type="password"
                value={fanartClientKey}
                onChange={(e) => setFanartClientKey(e.target.value)}
                placeholder={settings?.has_fanart_tv_client_key ? "Leave blank to keep saved key" : "Optional personal client key"}
                className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-1.5 text-[var(--ink-primary)]"
              />
            </div>

            <div className="space-y-1">
              <div className="flex justify-between">
                <label className="text-[var(--ink-secondary)] font-medium">
                  TMDB v3 API Key (optional high-res fallback)
                </label>
                {settings?.has_tmdb_api_key && (
                  <span className="font-medium" style={{ color: "var(--ok-ink)" }}>
                    Saved ({settings.tmdb_api_key_masked})
                  </span>
                )}
              </div>
              <div className="flex gap-2">
                <input
                  type="password"
                  value={tmdbKey}
                  onChange={(e) => setTmdbKey(e.target.value)}
                  placeholder={settings?.has_tmdb_api_key ? "Leave blank to keep saved key" : "Enter TMDB v3 key"}
                  className="flex-1 rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-1.5 text-[var(--ink-primary)]"
                />
                <button
                  type="button"
                  onClick={() => handleTest("tmdb")}
                  className="rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1 font-medium text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
                >
                  Test
                </button>
              </div>
            </div>

            {testMsg && (
              <div className="flex items-center gap-1.5 rounded border border-[var(--bd-border)] bg-[var(--bd-tint)] px-2.5 py-1.5 text-[11px] font-medium text-[var(--bd-ink)]">
                <CheckCircle2 className="h-3.5 w-3.5" /> {testMsg}
              </div>
            )}
          </div>

          {/* Multi-Season & Multi-Variant Artwork + Planner Safety */}
          <div className="space-y-2.5 border-t border-[var(--border-hairline)] pt-4">
            <div className="font-bold text-[var(--ink-primary)]">
              Artwork, Planner & Export Behavior
            </div>

            <label className="flex items-start gap-2 text-[var(--ink-primary)]">
              <input
                type="checkbox"
                checked={perSeasonArt}
                onChange={(e) => setPerSeasonArt(e.target.checked)}
                className="mt-0.5"
              />
              <span>
                Fetch & store separate posters/clearlogos per season for multi-season anime (optional)
              </span>
            </label>

            <label className="flex items-start gap-2 text-[var(--ink-primary)]">
              <input
                type="checkbox"
                checked={saveMultiVariants}
                onChange={(e) => setSaveMultiVariants(e.target.checked)}
                className="mt-0.5"
              />
              <span>
                Enable multi-select by default in Artwork Picker (save multiple posters / title PNGs)
              </span>
            </label>

            <label className="flex items-start gap-2 text-[var(--ink-primary)]">
              <input
                type="checkbox"
                checked={flattenSubfolders}
                onChange={(e) => setFlattenSubfolders(e.target.checked)}
                className="mt-0.5"
              />
              <span>Flatten nested release-group subfolders on disc in `.dxp`</span>
            </label>

            <label className="flex items-start gap-2 text-[var(--ink-primary)]">
              <input
                type="checkbox"
                checked={avoidOrphan}
                onChange={(e) => setAvoidOrphan(e.target.checked)}
                className="mt-0.5"
              />
              <span>Avoid 1-episode orphan splits when season fits cleanly on next disc</span>
            </label>

            <label className="flex items-start gap-2 text-[var(--ink-primary)]">
              <input
                type="checkbox"
                checked={saveToCd}
                onChange={(e) => setSaveToCd(e.target.checked)}
                className="mt-0.5"
              />
              <span>Also save fetched artwork into anime `cd/` folder (additive-only; requires `:rw` mount)</span>
            </label>

            <label className="flex items-start gap-2 text-[var(--ink-primary)]">
              <input
                type="checkbox"
                checked={saveExportsToCd}
                onChange={(e) => setSaveExportsToCd(e.target.checked)}
                className="mt-0.5"
              />
              <span>Default to writing `.dxp` / `.etdx` exports into the first anime&apos;s first/lowest season `cd/` folder (additive-only; requires `:rw` mount)</span>
            </label>

            <div
              className="flex items-start gap-2 rounded-md border p-2.5 text-[11px]"
              style={{
                backgroundColor: "var(--ok-bg)",
                borderColor: "var(--ok-border)",
                color: "var(--ok-ink)",
              }}
            >
              <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" />
              <span>
                Hard Non-Destructive Guarantee: Existing anime files and folders are never deleted, moved, renamed, or overwritten.
              </span>
            </div>

            <div className="grid grid-cols-2 gap-3 pt-1">
              <div>
                <label className="text-[var(--ink-secondary)] font-medium">Default Epson Font</label>
                <input
                  type="text"
                  value={defaultFont}
                  onChange={(e) => setDefaultFont(e.target.value)}
                  className="mt-1 w-full rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1 text-[var(--ink-primary)]"
                />
              </div>
              <div>
                <label className="text-[var(--ink-secondary)] font-medium">Extra Safety Margin (%)</label>
                <input
                  type="number"
                  min={0}
                  max={25}
                  step={0.5}
                  value={safetyMargin}
                  onChange={(e) => setSafetyMargin(Number(e.target.value) || 0)}
                  className="mt-1 w-full rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1 text-[var(--ink-primary)] tabular-nums"
                />
              </div>
            </div>

            <div>
              <label className="text-[var(--ink-secondary)] font-medium">
                Default Print Target (120 × 120 mm Setting List)
              </label>
              <select
                value={defaultPrintPresetId}
                onChange={(e) => setDefaultPrintPresetId(e.target.value)}
                className="mt-1 w-full rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1 text-[var(--ink-primary)]"
              >
                <option value="">Auto by Disc Type (CD → Verb CD, DVD → Hp DVD, BD → Verb BD)</option>
                {printPresets.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} (Inner {p.inner_mm} mm / Outer {p.outer_mm} mm)
                  </option>
                ))}
              </select>

              <div className="mt-2.5 rounded-md border border-[var(--border-hairline)] bg-[var(--bg-subtle)] p-2.5 space-y-2">
                <div className="text-[11px] font-semibold text-[var(--ink-secondary)]">
                  Manage Print Targets (120 × 120 mm)
                </div>
                <div className="divide-y divide-[var(--border-hairline)] rounded border border-[var(--border-hairline)] bg-[var(--bg-card)] tabular-nums">
                  {printPresets.map((preset) => (
                    <div
                      key={preset.id}
                      className="flex items-center justify-between gap-2 px-2.5 py-1 text-[11px]"
                    >
                      <span className="font-medium text-[var(--ink-primary)]">{preset.name}</span>
                      <div className="flex items-center gap-3 text-[var(--ink-muted)]">
                        <span>
                          Inner {preset.inner_mm} mm · Outer {preset.outer_mm} mm
                        </span>
                        <button
                          type="button"
                          disabled={printPresets.length <= 1}
                          onClick={() => {
                            setPrintPresets((prev) => prev.filter((p) => p.id !== preset.id));
                            if (defaultPrintPresetId === preset.id) {
                              setDefaultPrintPresetId("");
                            }
                          }}
                          className="text-[var(--err-ink)] hover:opacity-80 disabled:opacity-30"
                          title="Delete print target"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <input
                    type="text"
                    value={newPresetName}
                    onChange={(e) => setNewPresetName(e.target.value)}
                    placeholder="New target name..."
                    className="flex-1 min-w-[110px] rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2 py-1 text-[11px] text-[var(--ink-primary)]"
                  />
                  <input
                    type="number"
                    min={5}
                    max={60}
                    step={1}
                    value={newPresetInner}
                    onChange={(e) => setNewPresetInner(e.target.value)}
                    title="Inner diameter (mm)"
                    className="w-16 rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-1.5 py-1 text-[11px] text-[var(--ink-primary)] tabular-nums"
                  />
                  <input
                    type="number"
                    min={70}
                    max={120}
                    step={1}
                    value={newPresetOuter}
                    onChange={(e) => setNewPresetOuter(e.target.value)}
                    title="Outer diameter (mm)"
                    className="w-16 rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-1.5 py-1 text-[11px] text-[var(--ink-primary)] tabular-nums"
                  />
                  <button
                    type="button"
                    disabled={!newPresetName.trim()}
                    onClick={() => {
                      const trimmed = newPresetName.trim();
                      if (!trimmed) return;
                      const inner = Math.max(5, Math.min(60, Number(newPresetInner) || 23));
                      const outer = Math.max(inner + 10, Math.min(120, Number(newPresetOuter) || 118));
                      const created: PrintMediaPreset = {
                        id: `preset_${Date.now().toString(36)}`,
                        name: trimmed,
                        inner_mm: Number(inner.toFixed(1)),
                        outer_mm: Number(outer.toFixed(1)),
                        media_type: "ANY",
                      };
                      setPrintPresets((prev) => [...prev, created]);
                      setNewPresetName("");
                    }}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2 py-1 text-[11px] font-semibold text-[var(--ink-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-40"
                  >
                    <Plus className="h-3 w-3" /> Add
                  </button>
                </div>
              </div>
            </div>
          </div>

          {/* Single-Layer Byte Limits */}
          <div className="space-y-2 border-t border-[var(--border-hairline)] pt-4 tabular-nums">
            <div className="font-bold text-[var(--ink-primary)]">Single-Layer Usable Byte Limits</div>
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="text-[var(--ink-muted)]">CD-R (B)</label>
                <input
                  type="number"
                  value={cdBytes}
                  onChange={(e) => setCdBytes(Number(e.target.value) || 700_000_000)}
                  className="mt-1 w-full rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2 py-1 text-[var(--ink-primary)]"
                />
              </div>
              <div>
                <label className="text-[var(--ink-muted)]">DVD-5 (B)</label>
                <input
                  type="number"
                  value={dvdBytes}
                  onChange={(e) => setDvdBytes(Number(e.target.value) || 4_620_000_000)}
                  className="mt-1 w-full rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2 py-1 text-[var(--ink-primary)]"
                />
              </div>
              <div>
                <label className="text-[var(--ink-muted)]">BD-25 (B)</label>
                <input
                  type="number"
                  value={bdBytes}
                  onChange={(e) => setBdBytes(Number(e.target.value) || 24_200_000_000)}
                  className="mt-1 w-full rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2 py-1 text-[var(--ink-primary)]"
                />
              </div>
            </div>
          </div>
        </div>
        )}

        <div className="flex items-center justify-end gap-2 border-t border-[var(--border-hairline)] bg-[var(--bg-card)] px-5 py-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-3.5 py-1.5 text-xs font-medium text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
          >
            {activeTab === "stats" ? "Close" : "Cancel"}
          </button>
          {activeTab === "settings" && (
            <button
              type="button"
              onClick={handleSave}
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--bd-accent)] bg-[var(--bd-accent)] px-4 py-1.5 text-xs font-semibold text-white hover:bg-[var(--bd-accent-hover)] disabled:opacity-50"
            >
              {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              Save & Rescan
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
