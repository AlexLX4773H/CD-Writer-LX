import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeftRight, ImagePlus, Plus, Save, Trash2, Upload } from "lucide-react";
import { api, artImageUrl } from "../api/client";
import type { AnimeFranchise, BurnPlan, CoverConfig, PhotoLayer, TextLayer } from "../types";
import { hexToRgba, rgbaToCss, rgbaToHex } from "../utils/format";

interface CoverEditorCanvasProps {
  plan: BurnPlan | null;
  franchises: AnimeFranchise[];
  coversByDisc: Record<number, CoverConfig>;
  selectedDiscIdx: number;
  artCacheBust: number;
  onSelectDiscIdx: (discIndex: number) => void;
  onUpdateCover: (discIndex: number, cover: CoverConfig) => void;
  onOpenArtPicker: (franchise: AnimeFranchise) => void;
  onArtUploaded: () => void;
}

const CANVAS_PX = 520;
const EPSON_SIZE = 1701;
const SCALE_FACTOR = CANVAS_PX / EPSON_SIZE;

export function CoverEditorCanvas({
  plan,
  franchises,
  coversByDisc,
  selectedDiscIdx,
  artCacheBust,
  onSelectDiscIdx,
  onUpdateCover,
  onOpenArtPicker,
  onArtUploaded,
}: CoverEditorCanvasProps) {
  const activeDiscs = useMemo(
    () => (plan?.discs ?? []).filter((d) => d.segments.length > 0),
    [plan]
  );

  const [selectedLayerId, setSelectedLayerId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState(false);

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

  const cover = currentDisc ? coversByDisc[currentDisc.disc_index] ?? null : null;

  // Load images & redraw canvas whenever cover or cacheBust changes
  useEffect(() => {
    if (!cover) return;

    const loadImg = (url: string): Promise<HTMLImageElement | null> => {
      const existing = imageCacheRef.current.get(url);
      if (existing && existing.complete) return Promise.resolve(existing);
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

    let cancelled = false;
    const drawAll = async () => {
      const canvas = canvasRef.current;
      if (!canvas) return;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      const loadedPhotos = await Promise.all(
        cover.photos.map(async (p) => {
          const fr = franchiseMap[p.franchise_id];
          const hasArt = p.role === "background" ? fr?.has_poster : fr?.has_logo;
          if (!hasArt || p.image_path.startsWith("__COLLAGE__:")) {
            return { photo: p, img: null as HTMLImageElement | null };
          }
          const url = artImageUrl(p.franchise_id, p.role === "background" ? "bg" : "logo", false, artCacheBust);
          const img = await loadImg(url);
          return { photo: p, img };
        })
      );

      if (cancelled) return;

      ctx.clearRect(0, 0, CANVAS_PX, CANVAS_PX);
      ctx.save();

      // Clip to outer 120mm disc circle
      ctx.beginPath();
      ctx.arc(CANVAS_PX / 2, CANVAS_PX / 2, CANVAS_PX / 2 - 2, 0, Math.PI * 2);
      ctx.clip();

      // Base background
      ctx.fillStyle = "#111827";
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
        const w = (photo.originalsize[0] || 1000) * photo.scale * SCALE_FACTOR;
        const h = (photo.originalsize[1] || 1000) * photo.scale * SCALE_FACTOR;

        if (img) {
          ctx.drawImage(img, cx - w / 2, cy - h / 2, w, h);
        } else if (photo.role === "background") {
          const grad = ctx.createLinearGradient(0, 0, 0, CANVAS_PX);
          grad.addColorStop(0, "#1e293b");
          grad.addColorStop(1, "#0f172a");
          ctx.fillStyle = grad;
          ctx.fillRect(cx - w / 2, cy - h / 2, w, h);
        }

        if (selectedLayerId === photo.slot_id) {
          ctx.strokeStyle = "#38bdf8";
          ctx.lineWidth = 1.5;
          ctx.setLineDash([4, 4]);
          ctx.strokeRect(cx - w / 2, cy - h / 2, w, h);
        }
        ctx.restore();
      }

      // DL_007 vertical split guide
      if (cover.template_id === "DL_007") {
        ctx.save();
        ctx.strokeStyle = "rgba(255,255,255,0.22)";
        ctx.setLineDash([5, 5]);
        ctx.beginPath();
        ctx.moveTo(CANVAS_PX / 2, 0);
        ctx.lineTo(CANVAS_PX / 2, CANVAS_PX);
        ctx.stroke();
        ctx.restore();
      }

      // Draw text layers
      const sortedMsgs = [...cover.messages].sort((a, b) => a.zindex - b.zindex);
      for (const msg of sortedMsgs) {
        if (!msg.content.trim()) continue;
        ctx.save();
        const cx = CANVAS_PX / 2 + msg.center[0] * SCALE_FACTOR;
        const cy = CANVAS_PX / 2 + msg.center[1] * SCALE_FACTOR;
        const pxSize = Math.max(11, msg.font_size * 1.45 * msg.scale);
        ctx.font = `${msg.bold ? "700" : "400"} ${pxSize}px "${msg.font_name}", Georgia, cursive, sans-serif`;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        if (msg.outline) {
          ctx.lineWidth = 4;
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
          ctx.lineWidth = 1.5;
          ctx.setLineDash([4, 4]);
          ctx.strokeRect(cx - bw / 2, cy - bh / 2, bw, bh);
        }
        ctx.restore();
      }

      // Center 43mm spindle hole keep-out ring
      const spindleR = (305 / EPSON_SIZE) * CANVAS_PX;
      ctx.save();
      ctx.beginPath();
      ctx.arc(CANVAS_PX / 2, CANVAS_PX / 2, spindleR, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(2, 6, 23, 0.72)";
      ctx.fill();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = "rgba(148, 163, 184, 0.5)";
      ctx.stroke();
      ctx.fillStyle = "rgba(148, 163, 184, 0.65)";
      ctx.font = "500 10px sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText("43mm Hub", CANVAS_PX / 2, CANVAS_PX / 2);
      ctx.restore();

      ctx.restore();
    };

    void drawAll();
    return () => {
      cancelled = true;
    };
  }, [cover, franchiseMap, artCacheBust, selectedLayerId]);

  if (!plan || activeDiscs.length === 0 || !currentDisc || !cover) {
    return (
      <div className="rounded-xl border border-dashed border-slate-800 bg-slate-900/30 p-10 text-center text-sm text-slate-400">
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
      const hh = ((p.originalsize[1] || 300) * p.scale) / 2;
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
    const dx = (e.clientX - drag.startClientX) / SCALE_FACTOR;
    const dy = (e.clientY - drag.startClientY) / SCALE_FACTOR;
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
    onUpdateCover(currentDisc.disc_index, nextCover);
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
    file: File | undefined
  ) => {
    if (!file) return;
    await api.uploadCustomArt(franchiseId, kind, file);
    onArtUploaded();
  };

  const activePhoto = cover.photos.find((p) => p.slot_id === selectedLayerId) ?? null;

  return (
    <div className="space-y-3">
      {/* Disc Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-900/70 px-3 py-2">
        <div className="flex flex-wrap items-center gap-1.5">
          {activeDiscs.map((d) => (
            <button
              key={d.disc_index}
              type="button"
              onClick={() => onSelectDiscIdx(d.disc_index)}
              className={`rounded-md px-2.5 py-1 text-xs font-medium ${
                currentDisc.disc_index === d.disc_index
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-800 text-slate-300 hover:bg-slate-700"
              }`}
            >
              Disc {d.disc_index} ({d.media_type})
            </button>
          ))}
        </div>

        <button
          type="button"
          onClick={handleSaveOverride}
          disabled={saving}
          className="inline-flex items-center gap-1.5 rounded-md bg-emerald-600 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
        >
          <Save className="h-3.5 w-3.5" />
          {savedNotice ? "Saved!" : saving ? "Saving..." : "Save Cover"}
        </button>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-[536px_1fr] gap-4 items-start">
        {/* Left: Circular Disc Preview Canvas */}
        <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-2 flex flex-col items-center">
          <canvas
            ref={canvasRef}
            width={CANVAS_PX}
            height={CANVAS_PX}
            onMouseDown={handleMouseDown}
            onMouseMove={handleMouseMove}
            onMouseUp={handleMouseUp}
            onMouseLeave={handleMouseUp}
            className="w-full max-w-[520px] aspect-square cursor-move rounded-full border border-slate-700 shadow-2xl"
          />
          <p className="mt-2 text-[11px] text-slate-400">
            1701×1701 Epson `DL` Space · Drag any background, logo, or text box to reposition
          </p>
        </div>

        {/* Right: Inspector Controls */}
        <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
          {/* Template Controls */}
          <div className="space-y-2 border-b border-slate-800 pb-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-200">Epson Template</span>
              {cover.template_id === "DL_007" && (
                <button
                  type="button"
                  onClick={handleSwapSides}
                  className="inline-flex items-center gap-1 rounded bg-slate-800 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-700"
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
                  className={`rounded-md px-2.5 py-1 text-[11px] font-medium ${
                    cover.template_id === tpl
                      ? "bg-indigo-600 text-white"
                      : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                  } disabled:opacity-35`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {/* Selected Photo Scale */}
          {activePhoto && (
            <div className="space-y-1.5 rounded-lg border border-sky-500/30 bg-sky-950/20 p-2.5">
              <div className="flex items-center justify-between text-xs">
                <span className="font-medium text-sky-300">
                  Selected: {activePhoto.slot_id} ({activePhoto.role})
                </span>
                <span className="text-slate-400">Scale {activePhoto.scale.toFixed(2)}x</span>
              </div>
              <input
                type="range"
                min={0.15}
                max={4.5}
                step={0.02}
                value={activePhoto.scale}
                onChange={(e) => {
                  const val = parseFloat(e.target.value);
                  onUpdateCover(currentDisc.disc_index, {
                    ...cover,
                    photos: cover.photos.map((p) =>
                      p.slot_id === activePhoto.slot_id ? { ...p, scale: val } : p
                    ),
                  });
                }}
                className="w-full accent-sky-400"
              />
            </div>
          )}

          {/* Featured Anime Artwork Slots */}
          <div className="space-y-2 border-b border-slate-800 pb-3">
            <div className="text-xs font-semibold text-slate-200">Artwork Slots</div>
            {cover.featured_franchise_ids.map((fid) => {
              const fr = franchiseMap[fid];
              if (!fr) return null;
              return (
                <div
                  key={fid}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-2.5 py-2"
                >
                  <span className="text-xs font-medium text-slate-200 truncate max-w-[200px]">
                    {fr.primary_title}
                  </span>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => onOpenArtPicker(fr)}
                      className="inline-flex items-center gap-1 rounded bg-indigo-600/20 border border-indigo-500/40 px-2 py-1 text-[11px] text-indigo-300 hover:bg-indigo-600/30"
                    >
                      <ImagePlus className="h-3 w-3" /> Fetch Art
                    </button>
                    <label className="inline-flex items-center gap-1 rounded bg-slate-800 px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-700 cursor-pointer">
                      <Upload className="h-3 w-3" /> .jpg
                      <input
                        type="file"
                        accept="image/jpeg,image/png,image/webp"
                        className="hidden"
                        onChange={(e) => handleCustomUpload(fid, "bg", e.target.files?.[0])}
                      />
                    </label>
                    <label className="inline-flex items-center gap-1 rounded bg-slate-800 px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-700 cursor-pointer">
                      <Upload className="h-3 w-3" /> .png
                      <input
                        type="file"
                        accept="image/png"
                        className="hidden"
                        onChange={(e) => handleCustomUpload(fid, "logo", e.target.files?.[0])}
                      />
                    </label>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Text Layers Editor */}
          <div className="space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-200">
                Disc Label Text & Logo Color Matching
              </span>
              <button
                type="button"
                onClick={handleAddTextLayer}
                className="inline-flex items-center gap-1 rounded bg-slate-800 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-700"
              >
                <Plus className="h-3 w-3" /> Add Label
              </button>
            </div>

            {cover.messages.length === 0 ? (
              <div className="text-xs text-slate-500">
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
                    className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5 space-y-2"
                  >
                    <div className="flex items-center gap-2">
                      <input
                        type="text"
                        value={msg.content}
                        onChange={(e) => updateMsg({ content: e.target.value })}
                        className="flex-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-100"
                      />
                      <button
                        type="button"
                        onClick={() =>
                          onUpdateCover(currentDisc.disc_index, {
                            ...cover,
                            messages: cover.messages.filter((m) => m.layer_id !== msg.layer_id),
                          })
                        }
                        className="text-rose-400 hover:text-rose-300"
                        title="Delete label"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>

                    <div className="grid grid-cols-3 gap-2 text-[11px]">
                      <select
                        value={msg.font_name}
                        onChange={(e) => updateMsg({ font_name: e.target.value })}
                        className="rounded border border-slate-700 bg-slate-900 px-1.5 py-1 text-slate-200"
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
                        className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-200"
                      />

                      <div className="flex items-center gap-2">
                        <label className="flex items-center gap-1 text-slate-300">
                          <input
                            type="checkbox"
                            checked={msg.bold}
                            onChange={(e) => updateMsg({ bold: e.target.checked })}
                          />
                          Bold
                        </label>
                        <label className="flex items-center gap-1 text-slate-300">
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
                      <label className="flex items-center gap-1.5 text-slate-300">
                        Fill
                        <input
                          type="color"
                          value={rgbaToHex(msg.color)}
                          onChange={(e) => updateMsg({ color: hexToRgba(e.target.value) })}
                          className="h-5 w-7 rounded border border-slate-700 bg-transparent"
                        />
                      </label>
                      <label className="flex items-center gap-1.5 text-slate-300">
                        Outline
                        <input
                          type="color"
                          value={rgbaToHex(msg.outline_color)}
                          onChange={(e) => updateMsg({ outline_color: hexToRgba(e.target.value) })}
                          className="h-5 w-7 rounded border border-slate-700 bg-transparent"
                        />
                      </label>

                      {sideSwatches.length > 0 && (
                        <div className="flex items-center gap-1 ml-auto">
                          <span className="text-[10px] text-slate-400">Logo palette:</span>
                          {sideSwatches.map((sw, idx) => (
                            <button
                              key={idx}
                              type="button"
                              onClick={() => updateMsg({ color: sw })}
                              className="h-4 w-4 rounded-full border border-white/30"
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
