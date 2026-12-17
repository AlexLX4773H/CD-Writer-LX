import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlignCenterHorizontal,
  AlignCenterVertical,
  ArrowLeftRight,
  Download,
  FolderOutput,
  ImagePlus,
  Loader2,
  Move,
  Plus,
  RotateCcw,
  Save,
  Trash2,
  Upload,
} from "lucide-react";
import { api, artImageUrl, BD_BADGE_TOKEN, bdBadgeUrl, SD_BADGE_TOKEN, sdBadgeUrl } from "../api/client";
import type {
  AnimeFranchise,
  BurnPlan,
  CoverConfig,
  MediaType,
  PhotoLayer,
  PrintMediaPreset,
  TextLayer,
} from "../types";
import { getDiscDisplayName, hexToRgba, rgbaToCss, rgbaToHex } from "../utils/format";
import { DiscNameInput } from "./DiscNameInput";
import {
  EPSON_SIZE,
  PX_PER_MM,
  applyPrintPresetToCover,
  centerPxToPosMm,
  computeDefaultBackgroundScale,
  computeDefaultLogoScale,
  posMmToCenterPx,
} from "../utils/coverSizing";

interface CoverEditorCanvasProps {
  plan: BurnPlan | null;
  franchises: AnimeFranchise[];
  coversByDisc: Record<number, CoverConfig>;
  selectedDiscIdx: number;
  artCacheBust: number;
  fetchingFranchiseIds?: Set<string>;
  printPresets: PrintMediaPreset[];
  onSelectDiscIdx: (discIndex: number) => void;
  onUpdateCover: (discIndex: number, cover: CoverConfig) => void;
  onSelectPrintPreset?: (preset: PrintMediaPreset) => Promise<boolean> | void;
  onResetCover: (discIndex: number) => Promise<void>;
  onOpenArtPicker: (franchise: AnimeFranchise, seasonId?: string) => void;
  onArtUploaded: (franchiseId?: string) => void;
  onRenameDisc?: (discIndex: number, nextName: string | null) => void;
}

const CANVAS_PX = 760;
const SCALE_FACTOR = CANVAS_PX / EPSON_SIZE;

const DISC_TAB_ACCENT: Record<MediaType, string> = {
  CD: "disc-sheen-cd",
  DVD: "disc-sheen-dvd",
  BD: "disc-sheen-bd",
};

interface DecimalInputProps {
  value: number;
  min: number;
  max: number;
  step: number;
  ariaLabel: string;
  onCommit: (next: number) => void;
}

function DecimalInput({ value, min, max, step, ariaLabel, onCommit }: DecimalInputProps) {
  const [focused, setFocused] = useState(false);
  const [draft, setDraft] = useState(String(value));

  return (
    <input
      type="number"
      min={min}
      max={max}
      step={step}
      value={focused ? draft : String(value)}
      aria-label={ariaLabel}
      onFocus={() => {
        setFocused(true);
        setDraft(String(value));
      }}
      onBlur={() => {
        setFocused(false);
        const parsed = parseFloat(draft);
        if (Number.isFinite(parsed)) {
          const clamped = Math.min(max, Math.max(min, parsed));
          if (clamped !== value) {
            onCommit(Number(clamped.toFixed(3)));
          }
        }
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter") {
          e.currentTarget.blur();
        }
      }}
      onChange={(e) => {
        const raw = e.target.value;
        setDraft(raw);
        const parsed = parseFloat(raw);
        if (Number.isFinite(parsed) && parsed >= min && parsed <= max) {
          onCommit(parsed);
        }
      }}
      className="w-full rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2 py-1 text-[var(--ink-primary)]"
    />
  );
}

export function CoverEditorCanvas({
  plan,
  franchises,
  coversByDisc,
  selectedDiscIdx,
  artCacheBust,
  fetchingFranchiseIds,
  printPresets,
  onSelectDiscIdx,
  onUpdateCover,
  onSelectPrintPreset,
  onResetCover,
  onOpenArtPicker,
  onArtUploaded,
  onRenameDisc,
}: CoverEditorCanvasProps) {
  const activeDiscs = useMemo(
    () => (plan?.discs ?? []).filter((d) => d.segments.length > 0),
    [plan]
  );

  const [selectedLayerId, setSelectedLayerId] = useState<string | null>(null);
  const [ratioLock, setRatioLock] = useState<boolean>(true);
  const [saving, setSaving] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [savedNotice, setSavedNotice] = useState(false);
  const [presetSavedNotice, setPresetSavedNotice] = useState(false);
  const presetNoticeTimerRef = useRef<number | null>(null);
  const [downloadingPng, setDownloadingPng] = useState(false);
  const [savingCdPng, setSavingCdPng] = useState(false);
  const [cdPngNotice, setCdPngNotice] = useState<{
    savedPath?: string | null;
    extraSavedPaths?: string[];
    warning?: string | null;
    error?: string | null;
  } | null>(null);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const imageCacheRef = useRef<Map<string, HTMLImageElement>>(new Map());
  const dragRef = useRef<{
    layerType: "photo" | "text";
    layerId: string;
    startClientX: number;
    startClientY: number;
    origCenterX: number;
    origCenterY: number;
  } | null>(null);

  const franchiseMap = useMemo(() => {
    const map: Record<string, AnimeFranchise> = {};
    for (const f of franchises) map[f.id] = f;
    return map;
  }, [franchises]);

  const currentDisc = useMemo(
    () => activeDiscs.find((d) => d.disc_index === selectedDiscIdx) ?? activeDiscs[0] ?? null,
    [activeDiscs, selectedDiscIdx]
  );

  useEffect(() => {
    if (activeDiscs.length > 0 && !activeDiscs.some((d) => d.disc_index === selectedDiscIdx)) {
      onSelectDiscIdx(activeDiscs[0].disc_index);
    }
  }, [activeDiscs, selectedDiscIdx, onSelectDiscIdx]);

  useEffect(() => {
    return () => {
      if (presetNoticeTimerRef.current !== null) {
        window.clearTimeout(presetNoticeTimerRef.current);
      }
    };
  }, []);

  const cover = currentDisc ? coversByDisc[currentDisc.disc_index] ?? null : null;
  const coverRef = useRef(cover);
  coverRef.current = cover;
  const currentDiscIdxRef = useRef(currentDisc?.disc_index);
  currentDiscIdxRef.current = currentDisc?.disc_index;

  // Load images & redraw canvas whenever cover or cacheBust changes
  useEffect(() => {
    if (!cover) return;

    const resolvePhotoUrl = (p: PhotoLayer): string | null => {
      if (p.image_path === BD_BADGE_TOKEN) {
        return bdBadgeUrl();
      }
      if (p.image_path === SD_BADGE_TOKEN) {
        return sdBadgeUrl();
      }
      const fr = franchiseMap[p.franchise_id];
      const hasArt = p.role === "background" ? fr?.has_poster : fr?.has_logo;
      if ((!hasArt && !p.image_path) || p.image_path.startsWith("__COLLAGE__:")) {
        return null;
      }
      return artImageUrl(
        p.franchise_id,
        p.role === "background" ? "bg" : "logo",
        false,
        artCacheBust,
        p.image_path ? { variantPath: p.image_path } : undefined
      );
    };

    const loadImg = (url: string): Promise<HTMLImageElement | null> => {
      const existing = imageCacheRef.current.get(url);
      if (existing && existing.complete && existing.naturalWidth > 0) {
        return Promise.resolve(existing);
      }
      return new Promise((resolve) => {
        const img = new Image();
        img.crossOrigin = "anonymous";
        img.onload = () => {
          imageCacheRef.current.set(url, img);
          resolve(img);
        };
        img.onerror = () => resolve(null);
        img.src = url;
      });
    };

    const renderScene = (loadedPhotos: Array<{ photo: PhotoLayer; img: HTMLImageElement | null }>) => {
      const canvas = canvasRef.current;
      if (!canvas) return;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      ctx.clearRect(0, 0, CANVAS_PX, CANVAS_PX);
      ctx.save();

      // Clip to outer 120mm disc circle
      ctx.beginPath();
      ctx.arc(CANVAS_PX / 2, CANVAS_PX / 2, CANVAS_PX / 2 - 2, 0, Math.PI * 2);
      ctx.clip();

      // Base disc background
      ctx.fillStyle = "#161a24";
      ctx.fillRect(0, 0, CANVAS_PX, CANVAS_PX);

      // Sort photos by zindex
      const sortedPhotos = [...loadedPhotos].sort((a, b) => a.photo.zindex - b.photo.zindex);
      for (const { photo, img } of sortedPhotos) {
        ctx.save();
        if (cover.template_id === "DL_007" && photo.frame_index === 1) {
          ctx.beginPath();
          ctx.rect(0, 0, CANVAS_PX / 2, CANVAS_PX);
          ctx.clip();
        } else if (cover.template_id === "DL_007" && photo.frame_index === 2) {
          ctx.beginPath();
          ctx.rect(CANVAS_PX / 2, 0, CANVAS_PX / 2, CANVAS_PX);
          ctx.clip();
        }

        const cx = CANVAS_PX / 2 + photo.center[0] * SCALE_FACTOR;
        const cy = CANVAS_PX / 2 + photo.center[1] * SCALE_FACTOR;
        const effSy = photo.scale_y ?? photo.scale;
        const w = (photo.originalsize[0] || 1000) * photo.scale * SCALE_FACTOR;
        const h = (photo.originalsize[1] || 1000) * effSy * SCALE_FACTOR;

        if (img && img.naturalWidth > 0) {
          ctx.drawImage(img, cx - w / 2, cy - h / 2, w, h);
        } else if (photo.role === "background") {
          const grad = ctx.createLinearGradient(0, 0, 0, CANVAS_PX);
          grad.addColorStop(0, "#262d3d");
          grad.addColorStop(1, "#161b26");
          ctx.fillStyle = grad;
          ctx.fillRect(cx - w / 2, cy - h / 2, w, h);
        }

        if (selectedLayerId === photo.slot_id) {
          ctx.strokeStyle = "#60a5fa";
          ctx.lineWidth = 2;
          ctx.setLineDash([5, 5]);
          ctx.strokeRect(cx - w / 2, cy - h / 2, w, h);
        }
        ctx.restore();
      }

      // DL_007 vertical split guide
      if (cover.template_id === "DL_007") {
        ctx.save();
        ctx.strokeStyle = "rgba(255,255,255,0.28)";
        ctx.setLineDash([5, 5]);
        ctx.beginPath();
        ctx.moveTo(CANVAS_PX / 2, 0);
        ctx.lineTo(CANVAS_PX / 2, CANVAS_PX);
        ctx.stroke();
        ctx.restore();
      }

      // Draw text layers scaled cleanly to match Epson/PNG coordinates
      const sortedMsgs = [...cover.messages].sort((a, b) => a.zindex - b.zindex);
      for (const msg of sortedMsgs) {
        if (!msg.content.trim()) continue;
        ctx.save();
        const cx = CANVAS_PX / 2 + msg.center[0] * SCALE_FACTOR;
        const cy = CANVAS_PX / 2 + msg.center[1] * SCALE_FACTOR;
        const pxSize = Math.max(12, msg.font_size * 4.7 * SCALE_FACTOR * msg.scale);
        ctx.font = `${msg.bold ? "700" : "400"} ${pxSize}px "${msg.font_name}", "Segoe Script", Georgia, cursive, sans-serif`;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        if (msg.outline) {
          ctx.lineWidth = Math.max(2.5, 8 * SCALE_FACTOR);
          ctx.lineJoin = "round";
          ctx.strokeStyle = rgbaToCss(msg.outline_color);
          ctx.strokeText(msg.content, cx, cy);
        }
        ctx.fillStyle = rgbaToCss(msg.color);
        ctx.fillText(msg.content, cx, cy);

        if (selectedLayerId === msg.layer_id) {
          const bw = (msg.size[0] || 425) * SCALE_FACTOR;
          const bh = (msg.size[1] || 141) * SCALE_FACTOR;
          ctx.strokeStyle = "#facc15";
          ctx.lineWidth = 2;
          ctx.setLineDash([5, 5]);
          ctx.strokeRect(cx - bw / 2, cy - bh / 2, bw, bh);
        }
        ctx.restore();
      }

      // Printable outer edge mask (120mm total canvas vs selected Outer diameter, e.g. 118mm)
      const totalRadius = CANVAS_PX / 2;
      const outerMm = Math.max(70, Math.min(120, cover.outer_diameter_mm || 118));
      const innerMm = Math.max(5, Math.min(outerMm - 5, cover.inner_diameter_mm || 23));
      const printableOuterR = (outerMm / 120) * totalRadius;
      const printableInnerR = (innerMm / 120) * totalRadius;
      const centerHoleR = (15 / 120) * totalRadius;

      if (outerMm < 120) {
        ctx.save();
        ctx.beginPath();
        ctx.arc(totalRadius, totalRadius, totalRadius, 0, Math.PI * 2);
        ctx.arc(totalRadius, totalRadius, printableOuterR, 0, Math.PI * 2, true);
        ctx.fillStyle = "rgba(18, 22, 30, 0.58)";
        ctx.fill();
        ctx.beginPath();
        ctx.arc(totalRadius, totalRadius, printableOuterR, 0, Math.PI * 2);
        ctx.lineWidth = 1.4;
        ctx.setLineDash([6, 4]);
        ctx.strokeStyle = "rgba(226, 232, 240, 0.72)";
        ctx.stroke();
        ctx.restore();
      }

      // Printable inner hub cutout ring (selected preset inner diameter, e.g. 20/22/23 mm)
      ctx.save();
      ctx.beginPath();
      ctx.arc(totalRadius, totalRadius, printableInnerR, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(18, 22, 30, 0.80)";
      ctx.fill();
      ctx.lineWidth = 1.6;
      ctx.strokeStyle = "rgba(214, 220, 230, 0.75)";
      ctx.stroke();

      // Physical 15mm center spindle hole hint
      ctx.beginPath();
      ctx.arc(totalRadius, totalRadius, centerHoleR, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(10, 12, 18, 0.92)";
      ctx.fill();
      ctx.strokeStyle = "rgba(148, 163, 184, 0.45)";
      ctx.lineWidth = 1;
      ctx.stroke();

      ctx.fillStyle = "rgba(226, 232, 240, 0.90)";
      ctx.font = "600 11px sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(`${innerMm}mm`, totalRadius, totalRadius - (printableInnerR + centerHoleR) * 0.45);
      ctx.restore();

      ctx.restore();
    };

    let cancelled = false;
    const drawAll = async () => {
      try {
        // Immediately paint synchronous pass from already-cached images so canvas is never blank while loading
        const immediate = cover.photos.map((p) => {
          const url = resolvePhotoUrl(p);
          const cached = url ? imageCacheRef.current.get(url) ?? null : null;
          return {
            photo: p,
            img: cached && cached.complete && cached.naturalWidth > 0 ? cached : null,
          };
        });
        renderScene(immediate);

        const loadedPhotos = await Promise.all(
          cover.photos.map(async (p) => {
            const url = resolvePhotoUrl(p);
            if (!url) return { photo: p, img: null as HTMLImageElement | null };
            const img = await loadImg(url);
            return { photo: p, img };
          })
        );
        if (!cancelled) {
          renderScene(loadedPhotos);
        }
      } catch {
        // Leave synchronous disc frame intact if an asset probe throws
      }
    };

    void drawAll();
    return () => {
      cancelled = true;
    };
  }, [cover, franchiseMap, artCacheBust, selectedLayerId]);

  useEffect(() => {
    setCdPngNotice(null);
  }, [plan?.plan_id, currentDisc?.disc_index]);

  useEffect(() => {
    if (!cover || !selectedLayerId) return;
    const p = cover.photos.find((item) => item.slot_id === selectedLayerId);
    if (p) {
      setRatioLock(p.scale_y == null || Math.abs(p.scale_y - p.scale) < 1e-4);
    } else {
      setRatioLock(true);
    }
  }, [cover, selectedLayerId, currentDisc?.disc_index]);

  if (!plan || activeDiscs.length === 0 || !currentDisc || !cover) {
    return (
      <div className="rounded-lg border border-dashed border-[var(--border-strong)] bg-[var(--bg-panel)] p-10 text-center text-sm text-[var(--ink-secondary)]">
        Select anime and build a disc plan first to customize and preview Epson Photo+ disc covers.
      </div>
    );
  }

  const handleMouseDown = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const clickX = ((e.clientX - rect.left) / rect.width) * CANVAS_PX;
    const clickY = ((e.clientY - rect.top) / rect.height) * CANVAS_PX;
    const epsonX = (clickX - CANVAS_PX / 2) / SCALE_FACTOR;
    const epsonY = (clickY - CANVAS_PX / 2) / SCALE_FACTOR;

    // Hit-test text layers first (topmost)
    for (const msg of [...cover.messages].reverse()) {
      const hw = (msg.size[0] || 425) / 2;
      const hh = (msg.size[1] || 141) / 2;
      if (Math.abs(epsonX - msg.center[0]) <= hw && Math.abs(epsonY - msg.center[1]) <= hh) {
        setSelectedLayerId(msg.layer_id);
        dragRef.current = {
          layerType: "text",
          layerId: msg.layer_id,
          startClientX: e.clientX,
          startClientY: e.clientY,
          origCenterX: msg.center[0],
          origCenterY: msg.center[1],
        };
        return;
      }
    }

    // Hit-test logos then backgrounds
    const sorted = [...cover.photos].sort((a, b) => b.zindex - a.zindex);
    for (const p of sorted) {
      const hw = ((p.originalsize[0] || 600) * p.scale) / 2;
      const hh = ((p.originalsize[1] || 300) * (p.scale_y ?? p.scale)) / 2;
      if (Math.abs(epsonX - p.center[0]) <= hw && Math.abs(epsonY - p.center[1]) <= hh) {
        setSelectedLayerId(p.slot_id);
        dragRef.current = {
          layerType: "photo",
          layerId: p.slot_id,
          startClientX: e.clientX,
          startClientY: e.clientY,
          origCenterX: p.center[0],
          origCenterY: p.center[1],
        };
        return;
      }
    }
    setSelectedLayerId(null);
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const drag = dragRef.current;
    if (!drag) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const cssToEpson = rect.width ? EPSON_SIZE / rect.width : 1 / SCALE_FACTOR;
    const dx = (e.clientX - drag.startClientX) * cssToEpson;
    const dy = (e.clientY - drag.startClientY) * cssToEpson;
    const nx = Number((drag.origCenterX + dx).toFixed(2));
    const ny = Number((drag.origCenterY + dy).toFixed(2));

    if (drag.layerType === "text") {
      onUpdateCover(currentDisc.disc_index, {
        ...cover,
        messages: cover.messages.map((m) =>
          m.layer_id === drag.layerId ? { ...m, center: [nx, ny] } : m
        ),
      });
    } else {
      onUpdateCover(currentDisc.disc_index, {
        ...cover,
        photos: cover.photos.map((p) =>
          p.slot_id === drag.layerId ? { ...p, center: [nx, ny] } : p
        ),
      });
    }
  };

  const handleMouseUp = () => {
    dragRef.current = null;
  };

  const handleTemplateSwitch = async (tpl: "DL_001" | "DL_007" | "DL_COLLAGE") => {
    const nextCover = await api.getDefaultCover({
      disc: currentDisc,
      template_override: tpl,
    });
    onUpdateCover(currentDisc.disc_index, {
      ...nextCover,
      print_preset_id: cover.print_preset_id,
      inner_diameter_mm: cover.inner_diameter_mm,
      outer_diameter_mm: cover.outer_diameter_mm,
    });
    setSelectedLayerId(null);
  };

  const handleSwapSides = () => {
    if (cover.template_id !== "DL_007" || cover.featured_franchise_ids.length < 2) return;
    const [leftFid, rightFid] = cover.featured_franchise_ids;
    const swappedPhotos: PhotoLayer[] = cover.photos.map((p) => {
      const nextSide = p.side === "left" ? "right" : p.side === "right" ? "left" : p.side;
      const nextFrame = p.frame_index === 1 ? 2 : p.frame_index === 2 ? 1 : p.frame_index;
      return {
        ...p,
        side: nextSide,
        frame_index: nextFrame,
        center: [-p.center[0], p.center[1]],
      };
    });
    const swappedMsgs: TextLayer[] = cover.messages.map((m) => ({
      ...m,
      side: m.side === "left" ? "right" : m.side === "right" ? "left" : m.side,
      center: [-m.center[0], m.center[1]],
    }));
    const swappedSwatches = {
      ...cover.swatches_by_side,
      left: cover.swatches_by_side.right ?? [],
      right: cover.swatches_by_side.left ?? [],
    };
    onUpdateCover(currentDisc.disc_index, {
      ...cover,
      featured_franchise_ids: [rightFid, leftFid],
      photos: swappedPhotos,
      messages: swappedMsgs,
      swatches_by_side: swappedSwatches,
    });
  };

  const handleSaveOverride = async () => {
    setSaving(true);
    try {
      await api.saveCoverOverride(plan.plan_id, currentDisc.disc_index, cover);
      setSavedNotice(true);
      setTimeout(() => setSavedNotice(false), 2000);
    } finally {
      setSaving(false);
    }
  };

  const handleAddTextLayer = () => {
    const newLayer: TextLayer = {
      layer_id: `custom_${Date.now()}`,
      side: cover.template_id === "DL_007" ? "left" : "full",
      franchise_id: cover.featured_franchise_ids[0] ?? null,
      content: "Season 1",
      font_name: "Pristina",
      font_size: 20,
      color: [255, 255, 255, 255],
      bold: true,
      outline: true,
      outline_color: [20, 20, 24, 255],
      center: [0, 420],
      size: [425, 141],
      scale: 1,
      zindex: 1010,
    };
    onUpdateCover(currentDisc.disc_index, {
      ...cover,
      messages: [...cover.messages, newLayer],
    });
    setSelectedLayerId(newLayer.layer_id);
  };

  const handleCustomUpload = async (
    franchiseId: string,
    kind: "bg" | "logo",
    file: File | undefined,
    seasonId?: string
  ) => {
    if (!file) return;
    await api.uploadCustomArt(franchiseId, kind, file, seasonId);
    onArtUploaded(franchiseId);
  };

  const handleApplySavedVariant = (
    franchiseId: string,
    role: "background" | "logo",
    variantPath: string
  ) => {
    const latestImmediate = coverRef.current;
    const targetDiscIdx = currentDiscIdxRef.current;
    if (!latestImmediate || targetDiscIdx == null) return;

    const filename =
      variantPath.split(/[\\/]/).pop() || (role === "background" ? "poster.jpg" : "logo.png");
    const url = artImageUrl(
      franchiseId,
      role === "background" ? "bg" : "logo",
      false,
      artCacheBust,
      { variantPath }
    );

    // Immediately swap image_path & filename so immediate Save/Export uses the newly picked variant
    onUpdateCover(targetDiscIdx, {
      ...latestImmediate,
      photos: latestImmediate.photos.map((p) =>
        p.franchise_id === franchiseId && p.role === role
          ? { ...p, image_path: variantPath, filename }
          : p
      ),
    });

    const probe = new Image();
    probe.crossOrigin = "anonymous";
    probe.onload = () => {
      const dims: [number, number] = [probe.naturalWidth, probe.naturalHeight];
      const latest = coverRef.current;
      const activeIdx = currentDiscIdxRef.current;
      if (!latest || activeIdx == null || activeIdx !== targetDiscIdx || dims[0] <= 0 || dims[1] <= 0) {
        return;
      }
      onUpdateCover(activeIdx, {
        ...latest,
        photos: latest.photos.map((p) => {
          if (p.franchise_id !== franchiseId || p.role !== role || p.image_path !== variantPath) {
            return p;
          }
          const nextScale =
            role === "background"
              ? computeDefaultBackgroundScale(
                  dims,
                  latest.template_id,
                  latest.outer_diameter_mm || 118
                )
              : computeDefaultLogoScale(dims, latest.template_id);
          return {
            ...p,
            image_path: variantPath,
            filename,
            originalsize: dims,
            scale: nextScale,
            scale_y: null,
          };
        }),
      });
    };
    probe.src = url;
  };

  const activePreset =
    printPresets.find((p) => p.id === cover.print_preset_id) ??
    printPresets.find(
      (p) =>
        Math.abs(p.inner_mm - cover.inner_diameter_mm) < 0.05 &&
        Math.abs(p.outer_mm - cover.outer_diameter_mm) < 0.05
    ) ??
    null;

  const handleSelectPrintPreset = async (preset: PrintMediaPreset) => {
    if (onSelectPrintPreset) {
      const ok = await onSelectPrintPreset(preset);
      if (ok !== false) {
        setPresetSavedNotice(true);
        if (presetNoticeTimerRef.current !== null) {
          window.clearTimeout(presetNoticeTimerRef.current);
        }
        presetNoticeTimerRef.current = window.setTimeout(() => setPresetSavedNotice(false), 2000);
      }
      return;
    }
    onUpdateCover(currentDisc.disc_index, applyPrintPresetToCover(cover, preset));
  };

  const handleDownloadPrintPng = async () => {
    setDownloadingPng(true);
    try {
      const blob = await api.renderCoverPng(cover);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      const slugName = (activePreset?.name || "disc_cover").replace(/[^a-z0-9_-]+/gi, "_");
      a.download = `disc_${currentDisc.disc_index}_${slugName}_120mm.png`;
      a.click();
      URL.revokeObjectURL(url);
    } finally {
      setDownloadingPng(false);
    }
  };

  const handleSavePngToCd = async () => {
    if (!plan) return;
    setSavingCdPng(true);
    setCdPngNotice(null);
    try {
      const res = await api.saveCoverPngToCd(cover, plan.plan_id);
      setCdPngNotice({
        savedPath: res.saved_path,
        extraSavedPaths: res.extra_saved_paths,
        warning: res.warning,
      });
    } catch (err) {
      setCdPngNotice({ error: (err as Error).message });
    } finally {
      setSavingCdPng(false);
    }
  };

  const activePhoto = cover.photos.find((p) => p.slot_id === selectedLayerId) ?? null;
  const activeText = cover.messages.find((m) => m.layer_id === selectedLayerId) ?? null;
  const hasBdBadge = cover.photos.some(
    (p) => p.slot_id === "bd_badge" || p.image_path === BD_BADGE_TOKEN
  );
  const hasSdBadge = cover.photos.some(
    (p) => p.slot_id === "sd_badge" || p.image_path === SD_BADGE_TOKEN
  );
  const hasUncensoredU = cover.messages.some(
    (m) => m.layer_id === "uncensored_u" || m.content.trim().toUpperCase() === "U"
  );

  const handleToggleBdBadge = () => {
    if (hasBdBadge) {
      onUpdateCover(currentDisc.disc_index, {
        ...cover,
        photos: cover.photos.filter(
          (p) => p.slot_id !== "bd_badge" && p.image_path !== BD_BADGE_TOKEN
        ),
      });
      if (selectedLayerId === "bd_badge") setSelectedLayerId(null);
      return;
    }
    const badgeLayer: PhotoLayer = {
      slot_id: "bd_badge",
      role: "badge",
      side: "full",
      franchise_id: "",
      image_path: BD_BADGE_TOKEN,
      filename: "Blu-ray_Disc.svg.png",
      originalsize: [2560, 1373],
      center: [0, 250],
      scale: 0.111,
      zindex: 1004,
      frame_index: null,
    };
    onUpdateCover(currentDisc.disc_index, {
      ...cover,
      photos: [...cover.photos, badgeLayer],
    });
    setSelectedLayerId("bd_badge");
  };

  const handleToggleSdBadge = () => {
    if (hasSdBadge) {
      onUpdateCover(currentDisc.disc_index, {
        ...cover,
        photos: cover.photos.filter(
          (p) => p.slot_id !== "sd_badge" && p.image_path !== SD_BADGE_TOKEN
        ),
      });
      if (selectedLayerId === "sd_badge") setSelectedLayerId(null);
      return;
    }
    const sdLayer: PhotoLayer = {
      slot_id: "sd_badge",
      role: "badge",
      side: "full",
      franchise_id: "",
      image_path: SD_BADGE_TOKEN,
      filename: "sd-icon.png",
      originalsize: [512, 512],
      center: [0, 410],
      scale: 0.28,
      zindex: 1004,
      frame_index: null,
    };
    onUpdateCover(currentDisc.disc_index, {
      ...cover,
      photos: [...cover.photos, sdLayer],
    });
    setSelectedLayerId("sd_badge");
  };

  const handleToggleUncensoredU = () => {
    if (hasUncensoredU) {
      const removedIds = new Set(
        cover.messages
          .filter((m) => m.layer_id === "uncensored_u" || m.content.trim().toUpperCase() === "U")
          .map((m) => m.layer_id)
      );
      onUpdateCover(currentDisc.disc_index, {
        ...cover,
        messages: cover.messages.filter((m) => !removedIds.has(m.layer_id)),
      });
      if (selectedLayerId && removedIds.has(selectedLayerId)) setSelectedLayerId(null);
      return;
    }
    const uLayer: TextLayer = {
      layer_id: "uncensored_u",
      side: "full",
      franchise_id: null,
      content: "U",
      font_name: "Pristina",
      font_size: 30,
      color: [245, 153, 185, 255],
      bold: true,
      outline: true,
      outline_color: [0, 0, 0, 255],
      center: [531.39, 0],
      size: [212, 212],
      scale: 1,
      zindex: 1005,
    };
    onUpdateCover(currentDisc.disc_index, {
      ...cover,
      messages: [...cover.messages, uLayer],
    });
    setSelectedLayerId("uncensored_u");
  };

  const handleResetDiscCover = async () => {
    setResetting(true);
    setCdPngNotice(null);
    try {
      await onResetCover(currentDisc.disc_index);
      setSelectedLayerId(null);
    } finally {
      setResetting(false);
    }
  };

  const updateLayerCenter = (layerId: string, nextCenter: [number, number]) => {
    const isPhoto = cover.photos.some((p) => p.slot_id === layerId);
    if (isPhoto) {
      onUpdateCover(currentDisc.disc_index, {
        ...cover,
        photos: cover.photos.map((p) =>
          p.slot_id === layerId ? { ...p, center: nextCenter } : p
        ),
      });
      return;
    }
    onUpdateCover(currentDisc.disc_index, {
      ...cover,
      messages: cover.messages.map((m) =>
        m.layer_id === layerId ? { ...m, center: nextCenter } : m
      ),
    });
  };

  const handleCenterLayer = (layerId: string, axis: "h" | "v" | "both") => {
    const photoTarget = cover.photos.find((p) => p.slot_id === layerId);
    const msgTarget = photoTarget ? undefined : cover.messages.find((m) => m.layer_id === layerId);
    const currentCenter = photoTarget?.center ?? msgTarget?.center;
    if (!currentCenter) return;
    updateLayerCenter(layerId, [
      axis === "v" ? currentCenter[0] : 0,
      axis === "h" ? currentCenter[1] : 0,
    ]);
  };

  return (
    <div className="space-y-3">
      {/* Disc Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-panel)] px-3 py-2">
        <div className="flex flex-wrap items-center gap-1.5 min-w-0">
          {activeDiscs.map((d) => {
            const active = currentDisc.disc_index === d.disc_index;
            const discTitle = getDiscDisplayName(d);
            return (
              <button
                key={d.disc_index}
                type="button"
                onClick={() => onSelectDiscIdx(d.disc_index)}
                title={`${discTitle} (${d.media_type})`}
                className={`inline-flex items-center gap-1.5 max-w-[280px] rounded-md border px-2.5 py-1 text-xs font-semibold transition ${
                  active
                    ? DISC_TAB_ACCENT[d.media_type]
                    : "bg-[var(--bg-card)] border-[var(--border-hairline)] text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)]"
                }`}
              >
                <span className="truncate">{discTitle}</span>
                <span className="shrink-0 opacity-75 text-[10px]">({d.media_type})</span>
              </button>
            );
          })}
          {onRenameDisc && (
            <DiscNameInput
              disc={currentDisc}
              onRenameDisc={onRenameDisc}
              className="min-w-[190px] w-64"
            />
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleToggleBdBadge}
            className={`inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-xs font-bold transition ${
              hasBdBadge
                ? "disc-sheen-bd"
                : "border-[var(--bd-border)] bg-[var(--bg-card)] text-[var(--bd-ink)] hover:bg-[var(--bd-tint)]"
            }`}
            title="Toggle Blu-ray Disc icon (Blu-ray_Disc.svg.png) on this disc"
          >
            BD
          </button>

          <button
            type="button"
            onClick={handleToggleSdBadge}
            className={`inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-xs font-bold transition ${
              hasSdBadge
                ? "border-[var(--dvd-border)] bg-[var(--dvd-tint)] text-[var(--dvd-ink)] ring-1 ring-[var(--dvd-accent)]/50"
                : "border-[var(--border-strong)] bg-[var(--bg-card)] text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
            }`}
            title="Toggle SD icon (sd-icon.png) below the BD position on this disc"
          >
            SD
          </button>

          <button
            type="button"
            onClick={handleToggleUncensoredU}
            className={`inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-xs font-bold transition ${
              hasUncensoredU
                ? "border-pink-500 bg-pink-500/20 text-pink-300 ring-1 ring-pink-400/50"
                : "border-[var(--border-strong)] bg-[var(--bg-card)] text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
            }`}
            title="Toggle uncensored 'U' overlay marker (Pristina 30pt pink)"
          >
            H
          </button>

          <button
            type="button"
            onClick={handleResetDiscCover}
            disabled={resetting}
            className="inline-flex items-center gap-1 rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1 text-xs font-semibold text-[var(--ink-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-50"
            title="Reset all changes on this disc back to default artwork and labels"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            {resetting ? "Resetting..." : "Reset"}
          </button>

          <button
            type="button"
            onClick={handleDownloadPrintPng}
            disabled={downloadingPng}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--dvd-border)] bg-[var(--dvd-tint)] px-3 py-1 text-xs font-semibold text-[var(--dvd-ink)] hover:brightness-95 disabled:opacity-50"
            title="Download 120x120 mm (1701x1701 px @ 360 DPI) PNG masked to selected Inner/Outer diameters"
          >
            <Download className="h-3.5 w-3.5" />
            {downloadingPng ? "Rendering..." : "Print PNG (120×120 mm)"}
          </button>

          <button
            type="button"
            onClick={handleSavePngToCd}
            disabled={savingCdPng}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-1 text-xs font-semibold text-[var(--ink-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-50"
            title="Save 120x120 mm Print PNG + active poster (.jpg) and logo (.png) additively into the first anime's lowest season cd/ folder"
          >
            <FolderOutput className="h-3.5 w-3.5" />
            {savingCdPng ? "Saving PNG..." : "Save PNG to cd/"}
          </button>

          <button
            type="button"
            onClick={handleSaveOverride}
            disabled={saving}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--bd-accent)] bg-[var(--bd-accent)] px-3 py-1 text-xs font-semibold text-white hover:bg-[var(--bd-accent-hover)] disabled:opacity-50"
          >
            <Save className="h-3.5 w-3.5" />
            {savedNotice ? "Saved!" : saving ? "Saving..." : "Save Cover"}
          </button>
        </div>
      </div>

      {cdPngNotice && (
        <div
          className="rounded-md border px-3 py-2 text-xs"
          style={
            cdPngNotice.error
              ? { backgroundColor: "var(--err-bg)", borderColor: "var(--err-border)", color: "var(--err-ink)" }
              : cdPngNotice.savedPath
              ? { backgroundColor: "var(--ok-bg)", borderColor: "var(--ok-border)", color: "var(--ok-ink)" }
              : { backgroundColor: "var(--warn-bg)", borderColor: "var(--warn-border)", color: "var(--warn-ink)" }
          }
        >
          {cdPngNotice.error && <span>Could not save PNG to `cd/`: {cdPngNotice.error}</span>}
          {cdPngNotice.savedPath && (
            <div className="space-y-0.5">
              <div>
                Saved Print PNG additively to <span className="font-mono">{cdPngNotice.savedPath}</span>
              </div>
              {cdPngNotice.extraSavedPaths && cdPngNotice.extraSavedPaths.length > 0 && (
                <div className="text-[11px]">
                  Also saved artwork to `cd/`:{" "}
                  <span className="font-mono">{cdPngNotice.extraSavedPaths.join(", ")}</span>
                </div>
              )}
            </div>
          )}
          {!cdPngNotice.error && cdPngNotice.warning && (
            <span className={cdPngNotice.savedPath ? "block mt-1" : ""}>{cdPngNotice.warning}</span>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-[minmax(520px,56%)_1fr] 2xl:grid-cols-[minmax(640px,58%)_1fr] gap-4 items-start">
        {/* Left: Circular Disc Preview Canvas */}
        <div className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-panel)] p-3 flex flex-col items-center">
          <canvas
            ref={canvasRef}
            width={CANVAS_PX}
            height={CANVAS_PX}
            onMouseDown={handleMouseDown}
            onMouseMove={handleMouseMove}
            onMouseUp={handleMouseUp}
            onMouseLeave={handleMouseUp}
            className="w-full max-w-[740px] aspect-square cursor-move rounded-full border border-[var(--border-strong)] shadow-lg"
          />
          <p className="mt-2.5 text-[11px] text-[var(--ink-muted)] tabular-nums text-center">
            Total Disc 120 × 120 mm (1701×1701 px) · Printable:{" "}
            <strong className="text-[var(--ink-primary)]">
              {activePreset ? `${activePreset.name} · ` : ""}Inner {cover.inner_diameter_mm} mm · Outer {cover.outer_diameter_mm} mm
            </strong>
          </p>
        </div>

        {/* Right: Inspector Controls */}
        <div className="space-y-3 rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-panel)] p-3.5">
          {/* Compact Printing To Dropdown */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-hairline)] pb-2.5">
            <div className="flex items-center gap-2">
              <span className="text-xs font-bold text-[var(--ink-primary)]">Printing To</span>
              <span className="text-[11px] text-[var(--ink-muted)] tabular-nums">
                Inner {cover.inner_diameter_mm} mm · Outer {cover.outer_diameter_mm} mm
              </span>
              {presetSavedNotice && (
                <span className="text-[10px] font-semibold" style={{ color: "var(--ok-ink)" }}>
                  {activeDiscs.length > 1 ? "Saved & applied to all discs" : "Default saved"}
                </span>
              )}
            </div>
            <select
              value={activePreset?.id ?? ""}
              onChange={(e) => {
                const found = printPresets.find((p) => p.id === e.target.value);
                if (found) void handleSelectPrintPreset(found);
              }}
              aria-label="Printing to media preset"
              className="rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1 text-xs font-semibold text-[var(--ink-primary)]"
            >
              {printPresets.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.inner_mm} / {p.outer_mm} mm)
                </option>
              ))}
            </select>
          </div>
          {/* Template Controls */}
          <div className="space-y-2 border-b border-[var(--border-hairline)] pb-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-[var(--ink-primary)]">Epson Template</span>
              {cover.template_id === "DL_007" && (
                <button
                  type="button"
                  onClick={handleSwapSides}
                  className="inline-flex items-center gap-1 rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2 py-1 text-[11px] font-medium text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
                >
                  <ArrowLeftRight className="h-3 w-3" /> Swap Left / Right
                </button>
              )}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {(
                [
                  ["DL_001", "DL_001 Single"],
                  ["DL_007", "DL_007 Dual Split"],
                  ["DL_COLLAGE", "Multi Collage"],
                ] as const
              ).map(([tpl, label]) => (
                <button
                  key={tpl}
                  type="button"
                  onClick={() => handleTemplateSwitch(tpl)}
                  disabled={tpl === "DL_007" && currentDisc.distinct_franchises.length < 2}
                  className={`rounded-md border px-2.5 py-1 text-[11px] font-semibold ${
                    cover.template_id === tpl
                      ? "bg-[var(--dvd-accent)] border-[var(--dvd-accent)] text-white"
                      : "bg-[var(--bg-card)] border-[var(--border-hairline)] text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)]"
                  } disabled:opacity-35`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {/* Disc Objects & Alignment (Center H / Center V + Photo Scale) */}
          <div className="space-y-2 border-b border-[var(--border-hairline)] pb-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-bold text-[var(--ink-primary)]">
                Disc Objects & Alignment
              </span>
              <span className="text-[11px] text-[var(--ink-muted)]">
                Click an object on canvas or below to center/resize
              </span>
            </div>

            <div className="flex flex-wrap gap-1.5">
              {cover.photos.map((p) => {
                const isSel = selectedLayerId === p.slot_id;
                const label =
                  p.slot_id === "bd_badge"
                    ? "BD Badge"
                    : p.slot_id === "sd_badge"
                    ? "SD Badge"
                    : p.role === "background"
                    ? `BG (${p.side})`
                    : `Logo (${p.side})`;
                return (
                  <button
                    key={p.slot_id}
                    type="button"
                    onClick={() => setSelectedLayerId(p.slot_id)}
                    className={`rounded border px-2 py-0.5 text-[11px] font-medium transition ${
                      isSel
                        ? "border-[var(--bd-accent)] bg-[var(--bd-tint)] text-[var(--bd-ink)] font-semibold"
                        : "border-[var(--border-hairline)] bg-[var(--bg-card)] text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)]"
                    }`}
                  >
                    {label}
                  </button>
                );
              })}
              {cover.messages.map((m) => {
                const isSel = selectedLayerId === m.layer_id;
                const preview =
                  m.layer_id === "uncensored_u"
                    ? "U (H)"
                    : m.content.trim().slice(0, 18) || m.layer_id;
                return (
                  <button
                    key={m.layer_id}
                    type="button"
                    onClick={() => setSelectedLayerId(m.layer_id)}
                    className={`rounded border px-2 py-0.5 text-[11px] font-medium transition ${
                      isSel
                        ? "border-[var(--dvd-accent)] bg-[var(--dvd-tint)] text-[var(--dvd-ink)] font-semibold"
                        : "border-[var(--border-hairline)] bg-[var(--bg-card)] text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)]"
                    }`}
                  >
                    {preview}
                  </button>
                );
              })}
            </div>

            {(activePhoto || activeText) && (() => {
              const selLayerId = activePhoto ? activePhoto.slot_id : activeText!.layer_id;
              const selCenter = activePhoto ? activePhoto.center : activeText!.center;
              const posXMm = centerPxToPosMm(selCenter[0]);
              const posYMm = centerPxToPosMm(selCenter[1]);

              return (
              <div className="space-y-2 rounded-md border border-[var(--bd-border)] bg-[var(--bd-tint)] p-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs tabular-nums">
                  <span className="font-semibold text-[var(--bd-ink)]">
                    Selected: {selLayerId}
                  </span>
                  <span className="text-[11px] text-[var(--ink-secondary)]">
                    {activePhoto
                      ? `Scale ${activePhoto.scale.toFixed(2)}x · X ${posXMm.toFixed(1)}mm · Y ${posYMm.toFixed(1)}mm`
                      : `X ${posXMm.toFixed(1)}mm · Y ${posYMm.toFixed(1)}mm`}
                  </span>
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => handleCenterLayer(selLayerId, "h")}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2 py-1 text-[11px] font-semibold text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
                    title="Center horizontally (X = 60.0 mm)"
                  >
                    <AlignCenterVertical className="h-3.5 w-3.5" /> Center H
                  </button>
                  <button
                    type="button"
                    onClick={() => handleCenterLayer(selLayerId, "v")}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2 py-1 text-[11px] font-semibold text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
                    title="Center vertically (Y = 60.0 mm)"
                  >
                    <AlignCenterHorizontal className="h-3.5 w-3.5" /> Center V
                  </button>
                  <button
                    type="button"
                    onClick={() => handleCenterLayer(selLayerId, "both")}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2 py-1 text-[11px] font-medium text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)]"
                    title="Center both horizontally and vertically (60.0, 60.0 mm)"
                  >
                    <Move className="h-3 w-3" /> Center Both
                  </button>
                </div>

                <div className="grid grid-cols-2 gap-2 text-[11px] tabular-nums">
                  <label className="space-y-0.5">
                    <span className="text-[10px] font-medium text-[var(--ink-secondary)]">
                      X Pos (mm)
                    </span>
                    <DecimalInput
                      min={-150}
                      max={270}
                      step={0.5}
                      value={posXMm}
                      ariaLabel="X Position (mm)"
                      onCommit={(nextXMm) =>
                        updateLayerCenter(selLayerId, [posMmToCenterPx(nextXMm), selCenter[1]])
                      }
                    />
                  </label>
                  <label className="space-y-0.5">
                    <span className="text-[10px] font-medium text-[var(--ink-secondary)]">
                      Y Pos (mm)
                    </span>
                    <DecimalInput
                      min={-150}
                      max={270}
                      step={0.5}
                      value={posYMm}
                      ariaLabel="Y Position (mm)"
                      onCommit={(nextYMm) =>
                        updateLayerCenter(selLayerId, [selCenter[0], posMmToCenterPx(nextYMm)])
                      }
                    />
                  </label>
                </div>

                {activePhoto && (() => {
                  const origW = Math.max(1, activePhoto.originalsize[0] || 1000);
                  const origH = Math.max(1, activePhoto.originalsize[1] || 1000);
                  const sx = activePhoto.scale;
                  const sy = activePhoto.scale_y ?? activePhoto.scale;
                  const xMm = Number(((origW * sx) / PX_PER_MM).toFixed(1));
                  const yMm = Number(((origH * sy) / PX_PER_MM).toFixed(1));

                  const updatePhotoDims = (nextScale: number, nextScaleY: number | null) => {
                    onUpdateCover(currentDisc.disc_index, {
                      ...cover,
                      photos: cover.photos.map((p) =>
                        p.slot_id === activePhoto.slot_id
                          ? { ...p, scale: nextScale, scale_y: nextScaleY }
                          : p
                      ),
                    });
                  };

                  return (
                    <div className="space-y-2">
                      <input
                        type="range"
                        min={0.05}
                        max={4.5}
                        step={0.01}
                        value={sx}
                        onChange={(e) => {
                          const val = Math.max(0.02, parseFloat(e.target.value) || 0.02);
                          if (ratioLock) {
                            updatePhotoDims(Number(val.toFixed(4)), null);
                          } else {
                            const factor = sx > 0 ? val / sx : 1;
                            const scaledY = Number(Math.max(0.02, sy * factor).toFixed(4));
                            updatePhotoDims(Number(val.toFixed(4)), scaledY);
                          }
                        }}
                        className="w-full"
                      />

                      <div className="grid grid-cols-3 gap-2 text-[11px] tabular-nums">
                        <label className="space-y-0.5">
                          <span className="text-[10px] font-medium text-[var(--ink-secondary)]">Scale</span>
                          <DecimalInput
                            min={0.02}
                            max={10}
                            step={0.01}
                            value={Number(sx.toFixed(3))}
                            ariaLabel="Object Scale"
                            onCommit={(val) => {
                              if (ratioLock) {
                                updatePhotoDims(Number(val.toFixed(4)), null);
                              } else {
                                const factor = sx > 0 ? val / sx : 1;
                                updatePhotoDims(
                                  Number(val.toFixed(4)),
                                  Number(Math.max(0.02, sy * factor).toFixed(4))
                                );
                              }
                            }}
                          />
                        </label>

                        <label className="space-y-0.5">
                          <span className="text-[10px] font-medium text-[var(--ink-secondary)]">X Size (mm)</span>
                          <DecimalInput
                            min={1}
                            max={400}
                            step={0.5}
                            value={xMm}
                            ariaLabel="X Size (mm)"
                            onCommit={(nextMm) => {
                              const nextSx = Number(Math.max(0.02, (nextMm * PX_PER_MM) / origW).toFixed(4));
                              updatePhotoDims(nextSx, ratioLock ? null : sy);
                            }}
                          />
                        </label>

                        <label className="space-y-0.5">
                          <span className="text-[10px] font-medium text-[var(--ink-secondary)]">Y Size (mm)</span>
                          <DecimalInput
                            min={1}
                            max={400}
                            step={0.5}
                            value={yMm}
                            ariaLabel="Y Size (mm)"
                            onCommit={(nextMm) => {
                              const nextSy = Number(Math.max(0.02, (nextMm * PX_PER_MM) / origH).toFixed(4));
                              if (ratioLock) {
                                updatePhotoDims(nextSy, null);
                              } else {
                                updatePhotoDims(sx, nextSy);
                              }
                            }}
                          />
                        </label>
                      </div>

                      <label className="inline-flex items-center gap-1.5 text-[11px] font-medium text-[var(--ink-primary)] cursor-pointer">
                        <input
                          type="checkbox"
                          checked={ratioLock}
                          onChange={(e) => {
                            const nextLock = e.target.checked;
                            setRatioLock(nextLock);
                            if (nextLock) {
                              updatePhotoDims(sx, null);
                            } else {
                              updatePhotoDims(sx, sy);
                            }
                          }}
                        />
                        Ratio Lock (keep X &amp; Y proportional)
                      </label>
                    </div>
                  );
                })()}

                {activeText && (() => {
                  const boxW = Math.max(20, activeText.size[0] || 425);
                  const boxH = Math.max(20, activeText.size[1] || 141);
                  const curScale = activeText.scale || 1;
                  const xMm = Number(((boxW * curScale) / PX_PER_MM).toFixed(1));
                  const yMm = Number(((boxH * curScale) / PX_PER_MM).toFixed(1));

                  const updateTextLayer = (patch: Partial<TextLayer>) => {
                    onUpdateCover(currentDisc.disc_index, {
                      ...cover,
                      messages: cover.messages.map((m) =>
                        m.layer_id === activeText.layer_id ? { ...m, ...patch } : m
                      ),
                    });
                  };

                  return (
                    <div className="space-y-2">
                      <div className="grid grid-cols-3 gap-2 text-[11px] tabular-nums">
                        <label className="space-y-0.5">
                          <span className="text-[10px] font-medium text-[var(--ink-secondary)]">Scale</span>
                          <DecimalInput
                            min={0.1}
                            max={5}
                            step={0.05}
                            value={Number(curScale.toFixed(2))}
                            ariaLabel="Text Scale"
                            onCommit={(val) => {
                              updateTextLayer({ scale: Number(val.toFixed(3)) });
                            }}
                          />
                        </label>
                        <label className="space-y-0.5">
                          <span className="text-[10px] font-medium text-[var(--ink-secondary)]">X Size (mm)</span>
                          <DecimalInput
                            min={2}
                            max={120}
                            step={0.5}
                            value={xMm}
                            ariaLabel="Text X Size (mm)"
                            onCommit={(nextMm) => {
                              const nextPx = nextMm * PX_PER_MM;
                              if (ratioLock) {
                                updateTextLayer({ scale: Number(Math.max(0.1, nextPx / boxW).toFixed(3)) });
                              } else {
                                updateTextLayer({ size: [Math.round(nextPx / curScale), boxH] });
                              }
                            }}
                          />
                        </label>
                        <label className="space-y-0.5">
                          <span className="text-[10px] font-medium text-[var(--ink-secondary)]">Y Size (mm)</span>
                          <DecimalInput
                            min={2}
                            max={120}
                            step={0.5}
                            value={yMm}
                            ariaLabel="Text Y Size (mm)"
                            onCommit={(nextMm) => {
                              const nextPx = nextMm * PX_PER_MM;
                              if (ratioLock) {
                                updateTextLayer({ scale: Number(Math.max(0.1, nextPx / boxH).toFixed(3)) });
                              } else {
                                updateTextLayer({ size: [boxW, Math.round(nextPx / curScale)] });
                              }
                            }}
                          />
                        </label>
                      </div>
                      <label className="inline-flex items-center gap-1.5 text-[11px] font-medium text-[var(--ink-primary)] cursor-pointer">
                        <input
                          type="checkbox"
                          checked={ratioLock}
                          onChange={(e) => setRatioLock(e.target.checked)}
                        />
                        Ratio Lock
                      </label>
                    </div>
                  );
                })()}
              </div>
              );
            })()}
          </div>

          {/* Featured Anime Artwork Slots (+ Saved Variant Swapper) */}
          <div className="space-y-2 border-b border-[var(--border-hairline)] pb-3">
            <div className="text-xs font-bold text-[var(--ink-primary)]">Artwork Slots</div>
            {cover.featured_franchise_ids.map((fid) => {
              const fr = franchiseMap[fid];
              if (!fr) return null;
              const discSegs = currentDisc.segments.filter((s) => s.franchise_id === fid);
              const firstSeasonId = discSegs[0]?.season_id;
              const matchedSeasons = fr.seasons.filter((s) =>
                discSegs.some((seg) => seg.season_id === s.id)
              );
              const artSources = matchedSeasons.length > 0 ? matchedSeasons : fr.seasons;
              const savedPosters = Array.from(
                new Set(artSources.flatMap((s) => s.artwork.saved_posters))
              );
              const savedLogos = Array.from(
                new Set(artSources.flatMap((s) => s.artwork.saved_logos))
              );
              const activeBgLayer = cover.photos.find(
                (p) => p.franchise_id === fid && p.role === "background"
              );
              const activeLogoLayer = cover.photos.find(
                (p) => p.franchise_id === fid && p.role === "logo"
              );

              return (
                <div
                  key={fid}
                  className="rounded-md border border-[var(--border-hairline)] bg-[var(--bg-card)] px-2.5 py-2 space-y-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-[var(--ink-primary)] truncate max-w-[200px]">
                      {fr.primary_title}
                    </span>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => onOpenArtPicker(fr, firstSeasonId)}
                        className="inline-flex items-center gap-1 rounded border border-[var(--dvd-border)] bg-[var(--dvd-tint)] px-2 py-1 text-[11px] font-semibold text-[var(--dvd-ink)] hover:brightness-95"
                      >
                        {fetchingFranchiseIds?.has(fid) ? (
                          <>
                            <Loader2 className="h-3 w-3 animate-spin" /> Fetching...
                          </>
                        ) : (
                          <>
                            <ImagePlus className="h-3 w-3" /> Fetch Art
                          </>
                        )}
                      </button>
                      <label className="inline-flex items-center gap-1 rounded border border-[var(--border-strong)] bg-[var(--bg-panel)] px-2 py-1 text-[11px] font-medium text-[var(--ink-primary)] hover:bg-[var(--bg-hover)] cursor-pointer">
                        <Upload className="h-3 w-3" /> .jpg
                        <input
                          type="file"
                          accept="image/jpeg,image/png,image/webp"
                          className="hidden"
                          onChange={(e) =>
                            handleCustomUpload(fid, "bg", e.target.files?.[0], firstSeasonId)
                          }
                        />
                      </label>
                      <label className="inline-flex items-center gap-1 rounded border border-[var(--border-strong)] bg-[var(--bg-panel)] px-2 py-1 text-[11px] font-medium text-[var(--ink-primary)] hover:bg-[var(--bg-hover)] cursor-pointer">
                        <Upload className="h-3 w-3" /> .png
                        <input
                          type="file"
                          accept="image/png"
                          className="hidden"
                          onChange={(e) =>
                            handleCustomUpload(fid, "logo", e.target.files?.[0], firstSeasonId)
                          }
                        />
                      </label>
                    </div>
                  </div>

                  {/* Multi-variant quick switcher when >1 saved poster or logo */}
                  {(savedPosters.length > 1 || savedLogos.length > 1) && (
                    <div className="border-t border-[var(--border-hairline)] pt-1.5 space-y-1.5">
                      {savedPosters.length > 1 && (
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="text-[10px] font-medium text-[var(--ink-muted)]">
                            Saved Posters:
                          </span>
                          {savedPosters.map((vp, idx) => {
                            const selected = activeBgLayer?.image_path === vp;
                            return (
                              <button
                                key={vp}
                                type="button"
                                onClick={() => handleApplySavedVariant(fid, "background", vp)}
                                className={`h-10 w-7 overflow-hidden rounded border ${
                                  selected
                                    ? "border-[var(--dvd-accent)] ring-2 ring-[var(--dvd-accent)]/40"
                                    : "border-[var(--border-hairline)] opacity-80 hover:opacity-100"
                                }`}
                                title={`Use poster variant ${idx + 1}`}
                              >
                                <img
                                  src={artImageUrl(fid, "bg", true, artCacheBust, {
                                    variantPath: vp,
                                  })}
                                  alt={`Poster ${idx + 1}`}
                                  className="h-full w-full object-cover"
                                />
                              </button>
                            );
                          })}
                        </div>
                      )}
                      {savedLogos.length > 1 && (
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="text-[10px] font-medium text-[var(--ink-muted)]">
                            Saved Logos:
                          </span>
                          {savedLogos.map((vp, idx) => {
                            const selected = activeLogoLayer?.image_path === vp;
                            return (
                              <button
                                key={vp}
                                type="button"
                                onClick={() => handleApplySavedVariant(fid, "logo", vp)}
                                className={`checkerboard-bg h-8 px-1.5 overflow-hidden rounded border flex items-center ${
                                  selected
                                    ? "border-[var(--bd-accent)] ring-2 ring-[var(--bd-accent)]/40"
                                    : "border-[var(--border-hairline)] opacity-85 hover:opacity-100"
                                }`}
                                title={`Use logo variant ${idx + 1}`}
                              >
                                <img
                                  src={artImageUrl(fid, "logo", true, artCacheBust, {
                                    variantPath: vp,
                                  })}
                                  alt={`Logo ${idx + 1}`}
                                  className="h-6 w-auto max-w-[76px] object-contain"
                                />
                              </button>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {/* Text Layers Editor */}
          <div className="space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-[var(--ink-primary)]">
                Disc Label Text & Logo Color Matching
              </span>
              <button
                type="button"
                onClick={handleAddTextLayer}
                className="inline-flex items-center gap-1 rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2 py-1 text-[11px] font-medium text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
              >
                <Plus className="h-3 w-3" /> Add Label
              </button>
            </div>

            {cover.messages.length === 0 ? (
              <div className="text-xs text-[var(--ink-muted)]">
                No extra label text needed for complete Season 1 disc (click Add Label to customize).
              </div>
            ) : (
              cover.messages.map((msg) => {
                const sideSwatches =
                  cover.swatches_by_side[msg.side] ??
                  cover.swatches_by_side.full ??
                  (msg.franchise_id ? cover.swatches_by_side[msg.franchise_id] : undefined) ??
                  [];

                const updateMsg = (patch: Partial<TextLayer>) => {
                  onUpdateCover(currentDisc.disc_index, {
                    ...cover,
                    messages: cover.messages.map((m) =>
                      m.layer_id === msg.layer_id ? { ...m, ...patch } : m
                    ),
                  });
                };

                return (
                  <div
                    key={msg.layer_id}
                    className="rounded-md border border-[var(--border-hairline)] bg-[var(--bg-card)] p-2.5 space-y-2"
                  >
                    <div className="flex items-center gap-1.5">
                      <input
                        type="text"
                        value={msg.content}
                        onChange={(e) => updateMsg({ content: e.target.value })}
                        className="flex-1 rounded border border-[var(--border-strong)] bg-[var(--bg-panel)] px-2 py-1 text-xs text-[var(--ink-primary)]"
                      />
                      <button
                        type="button"
                        onClick={() => handleCenterLayer(msg.layer_id, "h")}
                        className="rounded border border-[var(--border-strong)] bg-[var(--bg-panel)] p-1 text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--ink-primary)]"
                        title="Center horizontally"
                      >
                        <AlignCenterVertical className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleCenterLayer(msg.layer_id, "v")}
                        className="rounded border border-[var(--border-strong)] bg-[var(--bg-panel)] p-1 text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--ink-primary)]"
                        title="Center vertically"
                      >
                        <AlignCenterHorizontal className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          onUpdateCover(currentDisc.disc_index, {
                            ...cover,
                            messages: cover.messages.filter((m) => m.layer_id !== msg.layer_id),
                          })
                        }
                        className="p-1 hover:opacity-80"
                        style={{ color: "var(--err-ink)" }}
                        title="Delete label"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>

                    <div className="grid grid-cols-3 gap-2 text-[11px]">
                      <select
                        value={msg.font_name}
                        onChange={(e) => updateMsg({ font_name: e.target.value })}
                        className="rounded border border-[var(--border-strong)] bg-[var(--bg-panel)] px-1.5 py-1 text-[var(--ink-primary)]"
                      >
                        {["Pristina", "Georgia", "Arial", "Trebuchet MS", "Times New Roman"].map((f) => (
                          <option key={f} value={f}>
                            {f}
                          </option>
                        ))}
                      </select>

                      <input
                        type="number"
                        min={10}
                        max={64}
                        value={msg.font_size}
                        onChange={(e) => updateMsg({ font_size: Number(e.target.value) || 20 })}
                        className="rounded border border-[var(--border-strong)] bg-[var(--bg-panel)] px-2 py-1 text-[var(--ink-primary)] tabular-nums"
                      />

                      <div className="flex items-center gap-2">
                        <label className="flex items-center gap-1 text-[var(--ink-secondary)]">
                          <input
                            type="checkbox"
                            checked={msg.bold}
                            onChange={(e) => updateMsg({ bold: e.target.checked })}
                          />
                          Bold
                        </label>
                        <label className="flex items-center gap-1 text-[var(--ink-secondary)]">
                          <input
                            type="checkbox"
                            checked={msg.outline}
                            onChange={(e) => updateMsg({ outline: e.target.checked })}
                          />
                          Outline
                        </label>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-3 text-[11px]">
                      <label className="flex items-center gap-1.5 text-[var(--ink-secondary)]">
                        Fill
                        <input
                          type="color"
                          value={rgbaToHex(msg.color)}
                          onChange={(e) => updateMsg({ color: hexToRgba(e.target.value) })}
                          className="h-5 w-7 rounded border border-[var(--border-strong)] bg-transparent"
                        />
                      </label>
                      <label className="flex items-center gap-1.5 text-[var(--ink-secondary)]">
                        Outline
                        <input
                          type="color"
                          value={rgbaToHex(msg.outline_color)}
                          onChange={(e) => updateMsg({ outline_color: hexToRgba(e.target.value) })}
                          className="h-5 w-7 rounded border border-[var(--border-strong)] bg-transparent"
                        />
                      </label>

                      {sideSwatches.length > 0 && (
                        <div className="flex items-center gap-1 ml-auto">
                          <span className="text-[10px] text-[var(--ink-muted)]">Logo palette:</span>
                          {sideSwatches.map((sw, idx) => (
                            <button
                              key={idx}
                              type="button"
                              onClick={() => updateMsg({ color: sw })}
                              className="h-4 w-4 rounded-full border border-[var(--border-strong)]"
                              style={{ backgroundColor: rgbaToCss(sw) }}
                              title="Apply swatch as text fill"
                            />
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
