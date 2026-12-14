import { useEffect, useState } from "react";
import { CheckCircle2, Loader2, ShieldAlert, X } from "lucide-react";
import { api } from "../api/client";
import type { SettingsPublicResponse } from "../types";

interface SettingsDrawerProps {
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}

export function SettingsDrawer({ open, onClose, onSaved }: SettingsDrawerProps) {
  const [settings, setSettings] = useState<SettingsPublicResponse | null>(null);
  const [windowsRoot, setWindowsRoot] = useState("");
  const [cdBytes, setCdBytes] = useState(700_000_000);
  const [dvdBytes, setDvdBytes] = useState(4_620_000_000);
  const [bdBytes, setBdBytes] = useState(24_200_000_000);
  const [safetyMargin, setSafetyMargin] = useState(0);
  const [flattenSubfolders, setFlattenSubfolders] = useState(true);
  const [avoidOrphan, setAvoidOrphan] = useState(true);
  const [defaultFont, setDefaultFont] = useState("Pristina");
  const [saveToCd, setSaveToCd] = useState(false);

  const [fanartKey, setFanartKey] = useState("");
  const [fanartClientKey, setFanartClientKey] = useState("");
  const [tmdbKey, setTmdbKey] = useState("");
  const [testMsg, setTestMsg] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    api.getSettings().then((s) => {
      setSettings(s);
      setWindowsRoot(s.windows_host_root);
      setCdBytes(s.media_capacities.CD);
      setDvdBytes(s.media_capacities.DVD);
      setBdBytes(s.media_capacities.BD);
      setSafetyMargin(s.safety_margin_percent);
      setFlattenSubfolders(s.flatten_release_subfolders);
      setAvoidOrphan(s.avoid_orphan_single_episode);
      setDefaultFont(s.default_font);
      setSaveToCd(s.save_fetched_art_to_cd_folder);
      setFanartKey("");
      setFanartClientKey("");
      setTmdbKey("");
      setTestMsg(null);
    });
  }, [open]);

  if (!open) return null;

  const handleSave = async () => {
    setSaving(true);
    try {
      await api.updateSettings({
        windows_host_root: windowsRoot,
        media_capacities: { CD: cdBytes, DVD: dvdBytes, BD: bdBytes },
        safety_margin_percent: safetyMargin,
        flatten_release_subfolders: flattenSubfolders,
        avoid_orphan_single_episode: avoidOrphan,
        default_font: defaultFont,
        save_fetched_art_to_cd_folder: saveToCd,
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

  const sampleTranslated = `${windowsRoot.replace(/\\+$/, "")}\\Anime_1\\Dandadan\\Dandadan - 01.mkv`;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/70 backdrop-blur-sm">
      <div className="flex h-full w-full max-w-lg flex-col border-l border-slate-800 bg-slate-900 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 px-5 py-3.5">
          <h2 className="text-sm font-semibold text-slate-100">CD Writer LX Settings</h2>
          <button type="button" onClick={onClose} className="text-slate-400 hover:text-slate-200">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-5 text-xs">
          {/* Windows Host Path Mapping */}
          <div className="space-y-1.5">
            <label className="font-semibold text-slate-200">Windows Host Root Path (for .dxp)</label>
            <input
              type="text"
              value={windowsRoot}
              onChange={(e) => setWindowsRoot(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-100 font-mono"
            />
            <div className="rounded bg-slate-950/70 px-2.5 py-1.5 text-[11px] text-slate-400 font-mono truncate">
              Preview: {sampleTranslated}
            </div>
          </div>

          {/* Artwork API Keys */}
          <div className="space-y-3 border-t border-slate-800 pt-4">
            <div className="font-semibold text-slate-200">Artwork Provider API Keys</div>
            <div className="space-y-1">
              <div className="flex justify-between">
                <label className="text-slate-300">Fanart.tv API Key</label>
                {settings?.has_fanart_tv_api_key && (
                  <span className="text-emerald-400">Saved ({settings.fanart_tv_api_key_masked})</span>
                )}
              </div>
              <div className="flex gap-2">
                <input
                  type="password"
                  value={fanartKey}
                  onChange={(e) => setFanartKey(e.target.value)}
                  placeholder={settings?.has_fanart_tv_api_key ? "Leave blank to keep saved key" : "Enter Fanart.tv v3 key"}
                  className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-100"
                />
                <button
                  type="button"
                  onClick={() => handleTest("fanart")}
                  className="rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-slate-200 hover:bg-slate-700"
                >
                  Test
                </button>
              </div>
            </div>

            <div className="space-y-1">
              <div className="flex justify-between">
                <label className="text-slate-300">Fanart.tv Client Key (optional)</label>
                {settings?.has_fanart_tv_client_key && (
                  <span className="text-emerald-400">Saved ({settings.fanart_tv_client_key_masked})</span>
                )}
              </div>
              <input
                type="password"
                value={fanartClientKey}
                onChange={(e) => setFanartClientKey(e.target.value)}
                placeholder="Optional personal client key"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-100"
              />
            </div>

            <div className="space-y-1">
              <div className="flex justify-between">
                <label className="text-slate-300">TMDB v3 API Key (optional high-res fallback)</label>
                {settings?.has_tmdb_api_key && (
                  <span className="text-emerald-400">Saved ({settings.tmdb_api_key_masked})</span>
                )}
              </div>
              <div className="flex gap-2">
                <input
                  type="password"
                  value={tmdbKey}
                  onChange={(e) => setTmdbKey(e.target.value)}
                  placeholder={settings?.has_tmdb_api_key ? "Leave blank to keep saved key" : "Enter TMDB v3 key"}
                  className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-100"
                />
                <button
                  type="button"
                  onClick={() => handleTest("tmdb")}
                  className="rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-slate-200 hover:bg-slate-700"
                >
                  Test
                </button>
              </div>
            </div>

            {testMsg && (
              <div className="flex items-center gap-1.5 rounded bg-slate-800 px-2.5 py-1.5 text-[11px] text-indigo-300">
                <CheckCircle2 className="h-3.5 w-3.5" /> {testMsg}
              </div>
            )}
          </div>

          {/* Non-Destructive Safety & Packing Preferences */}
          <div className="space-y-2.5 border-t border-slate-800 pt-4">
            <div className="font-semibold text-slate-200">Planner & Export Behavior</div>

            <label className="flex items-start gap-2 text-slate-300">
              <input
                type="checkbox"
                checked={flattenSubfolders}
                onChange={(e) => setFlattenSubfolders(e.target.checked)}
                className="mt-0.5"
              />
              <span>Flatten nested release-group subfolders on disc in `.dxp`</span>
            </label>

            <label className="flex items-start gap-2 text-slate-300">
              <input
                type="checkbox"
                checked={avoidOrphan}
                onChange={(e) => setAvoidOrphan(e.target.checked)}
                className="mt-0.5"
              />
              <span>Avoid 1-episode orphan splits when season fits cleanly on next disc</span>
            </label>

            <label className="flex items-start gap-2 text-slate-300">
              <input
                type="checkbox"
                checked={saveToCd}
                onChange={(e) => setSaveToCd(e.target.checked)}
                className="mt-0.5"
              />
              <span>Also save fetched artwork into anime `cd/` folder (additive-only; requires `:rw` mount)</span>
            </label>

            <div className="flex items-start gap-2 rounded-lg border border-emerald-500/30 bg-emerald-950/20 p-2.5 text-[11px] text-emerald-200">
              <ShieldAlert className="h-4 w-4 shrink-0 text-emerald-400 mt-0.5" />
              <span>
                Hard Non-Destructive Guarantee: Existing anime files and folders are never deleted, moved, renamed, or overwritten.
              </span>
            </div>

            <div className="grid grid-cols-2 gap-3 pt-1">
              <div>
                <label className="text-slate-400">Default Epson Font</label>
                <input
                  type="text"
                  value={defaultFont}
                  onChange={(e) => setDefaultFont(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1 text-slate-100"
                />
              </div>
              <div>
                <label className="text-slate-400">Extra Safety Margin (%)</label>
                <input
                  type="number"
                  min={0}
                  max={25}
                  step={0.5}
                  value={safetyMargin}
                  onChange={(e) => setSafetyMargin(Number(e.target.value) || 0)}
                  className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1 text-slate-100"
                />
              </div>
            </div>
          </div>

          {/* Single-Layer Byte Limits */}
          <div className="space-y-2 border-t border-slate-800 pt-4">
            <div className="font-semibold text-slate-200">Single-Layer Usable Byte Limits</div>
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="text-slate-400">CD-R (B)</label>
                <input
                  type="number"
                  value={cdBytes}
                  onChange={(e) => setCdBytes(Number(e.target.value) || 700_000_000)}
                  className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
                />
              </div>
              <div>
                <label className="text-slate-400">DVD-5 (B)</label>
                <input
                  type="number"
                  value={dvdBytes}
                  onChange={(e) => setDvdBytes(Number(e.target.value) || 4_620_000_000)}
                  className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
                />
              </div>
              <div>
                <label className="text-slate-400">BD-25 (B)</label>
                <input
                  type="number"
                  value={bdBytes}
                  onChange={(e) => setBdBytes(Number(e.target.value) || 24_200_000_000)}
                  className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
                />
              </div>
            </div>
          </div>
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-slate-800 px-5 py-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-700 px-3.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={handleSave}
            disabled={saving}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            Save Settings
          </button>
        </div>
      </div>
    </div>
  );
}
