"use client";

import React, { useEffect, useRef, useState } from "react";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import Link from "next/link";
import { Layers, Loader2, MapPin, Search, X } from "lucide-react";
import {
  API_BASE_URL,
  ExecutiveDashboardSummary,
  fetchParcelDetail,
  fetchVillageBounds,
  ParcelDetailResponse,
  ParcelSearchItem,
  searchParcels,
} from "@/lib/api";

type LayerKey = "villages" | "raw" | "v1" | "v2" | "approved" | "seams";

interface SelectedFeatureInfo {
  layer: string;
  parcel_id?: number;
  gat_no?: string;
  village_name_en?: string;
  village_code?: string;
  stage?: string;
  version_no?: number;
  parcel_kind?: string;
  area_sqm?: number;
  review_status?: string;
  source_authority?: string;
  seam_id?: number;
  reconciliation_status?: string;
  overlap_ha?: number;
}

const LAYER_META: {
  key: LayerKey;
  label: string;
  color: string;
  note: string;
}[] = [
  { key: "villages", label: "Village Boundaries", color: "#cbd5e1", note: "117 Baramati villages" },
  { key: "raw", label: "RAW_BHUNAKSHA", color: "#f59e0b", note: "Immutable source geometry" },
  { key: "v1", label: "Candidate v1 (Aligned)", color: "#06b6d4", note: "Visual/evidence candidate" },
  { key: "v2", label: "Candidate v2 (Remediated)", color: "#a855f7", note: "531 dual-CRS proposals" },
  { key: "approved", label: "HUMAN_APPROVED", color: "#10b981", note: "Authorized sign-off only" },
  { key: "seams", label: "Village Seams", color: "#ef4444", note: "Border seam diagnostics" },
];

export function MapWorkspace({
  token,
  summary,
  initialVillageId,
  initialParcelId,
}: {
  token: string;
  summary: ExecutiveDashboardSummary | null;
  initialVillageId?: number;
  initialParcelId?: number;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);

  const [visible, setVisible] = useState<Record<LayerKey, boolean>>({
    villages: true,
    raw: true,
    v1: true,
    v2: true,
    approved: (summary?.human_approved_count ?? 0) > 0,
    seams: false,
  });
  const [basemapSat, setBasemapSat] = useState(true);
  const [opacity, setOpacity] = useState(0.85);
  const [selectedVillageId, setSelectedVillageId] = useState<string>(
    initialVillageId ? String(initialVillageId) : ""
  );
  const [gatSearch, setGatSearch] = useState("");
  const [searchResults, setSearchResults] = useState<ParcelSearchItem[]>([]);
  const [searchingGat, setSearchingGat] = useState(false);
  const [parcelDetail, setParcelDetail] = useState<ParcelDetailResponse | null>(null);
  const [loadingTiles, setLoadingTiles] = useState(false);
  const [mapError, setMapError] = useState<string | null>(null);
  const [cursor, setCursor] = useState<{ lon: number; lat: number; zoom: number }>({
    lon: 74.5768,
    lat: 18.1516,
    zoom: 12.5,
  });
  const [selected, setSelected] = useState<SelectedFeatureInfo | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = new maplibregl.Map({
      container: containerRef.current,
      center: [74.5768, 18.1516],
      zoom: 12.5,
      minZoom: 8,
      maxZoom: 20,
      transformRequest: (url: string) => {
        if (url.startsWith(`${API_BASE_URL}/api/v1/tiles/`)) {
          return {
            url,
            headers: { Authorization: `Bearer ${token}` },
          };
        }
        return { url };
      },
      style: {
        version: 8,
        sources: {
          esri_sat: {
            type: "raster",
            tiles: [
              "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
            ],
            tileSize: 256,
            attribution: "Imagery © Esri",
          },
          osm_base: {
            type: "raster",
            tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
            tileSize: 256,
            attribution: "© OpenStreetMap contributors",
          },
        },
        layers: [
          {
            id: "osm-basemap",
            type: "raster",
            source: "osm_base",
            layout: { visibility: "none" },
          },
          {
            id: "sat-basemap",
            type: "raster",
            source: "esri_sat",
            layout: { visibility: "visible" },
          },
        ],
      },
    });

    map.addControl(new maplibregl.NavigationControl(), "top-right");
    map.addControl(new maplibregl.ScaleControl({ maxWidth: 120, unit: "metric" }), "bottom-left");

    map.on("dataloading", () => setLoadingTiles(true));
    map.on("idle", () => setLoadingTiles(false));
    map.on("error", (e: maplibregl.ErrorEvent) => {
      const msg = e?.error?.message;
      if (msg && !msg.includes("AbortError")) {
        setMapError(msg);
      }
    });

    map.on("mousemove", (e: maplibregl.MapMouseEvent) => {
      setCursor({
        lon: Number(e.lngLat.lng.toFixed(5)),
        lat: Number(e.lngLat.lat.toFixed(5)),
        zoom: Number(map.getZoom().toFixed(2)),
      });
    });

    map.on("load", () => {
      const addVectorSource = (key: LayerKey) => {
        map.addSource(`src-${key}`, {
          type: "vector",
          tiles: [`${API_BASE_URL}/api/v1/tiles/${key}/{z}/{x}/{y}.mvt`],
          minzoom: 8,
          maxzoom: 20,
        });
      };

      (["villages", "raw", "v1", "v2", "approved", "seams"] as LayerKey[]).forEach(
        addVectorSource
      );

      // Village boundaries
      map.addLayer({
        id: "lyr-villages",
        type: "line",
        source: "src-villages",
        "source-layer": "villages",
        paint: {
          "line-color": "#cbd5e1",
          "line-width": 1.5,
          "line-dasharray": [4, 2],
          "line-opacity": 0.85,
        },
      });

      // Parcel fill & line layers
      const parcelConfigs: { key: LayerKey; color: string; width: number; initVis: "visible" | "none" }[] = [
        { key: "raw", color: "#f59e0b", width: 1.5, initVis: "visible" },
        { key: "v1", color: "#06b6d4", width: 1.75, initVis: "visible" },
        { key: "v2", color: "#a855f7", width: 2.0, initVis: "visible" },
        {
          key: "approved",
          color: "#10b981",
          width: 2.25,
          initVis: (summary?.human_approved_count ?? 0) > 0 ? "visible" : "none",
        },
      ];

      for (const cfg of parcelConfigs) {
        map.addLayer({
          id: `lyr-${cfg.key}-fill`,
          type: "fill",
          source: `src-${cfg.key}`,
          "source-layer": cfg.key,
          minzoom: 12,
          layout: { visibility: cfg.initVis },
          paint: {
            "fill-color": cfg.color,
            "fill-opacity": 0.08,
          },
        });
        map.addLayer({
          id: `lyr-${cfg.key}`,
          type: "line",
          source: `src-${cfg.key}`,
          "source-layer": cfg.key,
          minzoom: 12,
          layout: { visibility: cfg.initVis },
          paint: {
            "line-color": cfg.color,
            "line-width": cfg.width,
            "line-opacity": 0.85,
          },
        });
      }

      // Gat labels at zoom >= 14 only
      map.addLayer({
        id: "lyr-raw-labels",
        type: "symbol",
        source: "src-raw",
        "source-layer": "raw",
        minzoom: 14,
        layout: {
          "text-field": ["get", "gat_no"],
          "text-size": 11,
          "text-allow-overlap": false,
        },
        paint: {
          "text-color": "#fef3c7",
          "text-halo-color": "#0f172a",
          "text-halo-width": 1.2,
        },
      });

      // Seams layer
      map.addLayer({
        id: "lyr-seams",
        type: "line",
        source: "src-seams",
        "source-layer": "seams",
        layout: { visibility: "none" },
        paint: {
          "line-color": "#ef4444",
          "line-width": 2.5,
          "line-opacity": 0.9,
        },
      });

      // Selected parcel highlight
      map.addLayer({
        id: "lyr-selected-highlight",
        type: "line",
        source: "src-raw",
        "source-layer": "raw",
        filter: ["==", ["get", "parcel_id"], -1],
        paint: {
          "line-color": "#ffffff",
          "line-width": 3.5,
        },
      });

      const interactiveLayers = ["lyr-v2-fill", "lyr-v1-fill", "lyr-raw-fill", "lyr-approved-fill", "lyr-seams"];
      map.on("click", (e: maplibregl.MapMouseEvent) => {
        const feats = map.queryRenderedFeatures(e.point, { layers: interactiveLayers });
        if (!feats.length) {
          setSelected(null);
          map.setFilter("lyr-selected-highlight", ["==", ["get", "parcel_id"], -1]);
          return;
        }
        const f = feats[0];
        const props = (f.properties ?? {}) as Record<string, unknown>;
        if (props.parcel_id) {
          map.setFilter("lyr-selected-highlight", ["==", ["get", "parcel_id"], Number(props.parcel_id)]);
        }
        setSelected({
          layer: f.layer.id,
          parcel_id: props.parcel_id ? Number(props.parcel_id) : undefined,
          gat_no: props.gat_no ? String(props.gat_no) : undefined,
          village_name_en: props.village_name_en ? String(props.village_name_en) : undefined,
          village_code: props.village_code ? String(props.village_code) : undefined,
          stage: props.stage ? String(props.stage) : undefined,
          version_no: props.version_no ? Number(props.version_no) : undefined,
          parcel_kind: props.parcel_kind ? String(props.parcel_kind) : undefined,
          area_sqm: props.area_sqm ? Number(props.area_sqm) : undefined,
          review_status: props.review_status ? String(props.review_status) : undefined,
          source_authority: props.source_authority ? String(props.source_authority) : undefined,
          seam_id: props.seam_id ? Number(props.seam_id) : undefined,
          reconciliation_status: props.reconciliation_status ? String(props.reconciliation_status) : undefined,
          overlap_ha: props.overlap_ha !== undefined ? Number(props.overlap_ha) : undefined,
        });
      });

      interactiveLayers.forEach((lid) => {
        map.on("mouseenter", lid, () => {
          map.getCanvas().style.cursor = "pointer";
        });
        map.on("mouseleave", lid, () => {
          map.getCanvas().style.cursor = "";
        });
      });

      if (initialParcelId) {
        selectParcelById(initialParcelId, map);
      } else if (initialVillageId) {
        handleVillageJump(String(initialVillageId), map);
      }
    });

    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, [token]);

  // Sync layer visibility & opacity
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !map.isStyleLoaded()) return;

    (Object.keys(visible) as LayerKey[]).forEach((key) => {
      const vis = visible[key] ? "visible" : "none";
      if (map.getLayer(`lyr-${key}`)) {
        map.setLayoutProperty(`lyr-${key}`, "visibility", vis);
        map.setPaintProperty(`lyr-${key}`, "line-opacity", opacity);
      }
      if (map.getLayer(`lyr-${key}-fill`)) {
        map.setLayoutProperty(`lyr-${key}-fill`, "visibility", vis);
      }
    });
    if (map.getLayer("lyr-raw-labels")) {
      map.setLayoutProperty("lyr-raw-labels", "visibility", visible.raw ? "visible" : "none");
    }
    if (map.getLayer("sat-basemap") && map.getLayer("osm-basemap")) {
      map.setLayoutProperty("sat-basemap", "visibility", basemapSat ? "visible" : "none");
      map.setLayoutProperty("osm-basemap", "visibility", basemapSat ? "none" : "visible");
    }
  }, [visible, opacity, basemapSat]);

  async function selectParcelById(pid: number, mapOverride?: maplibregl.Map) {
    const map = mapOverride ?? mapRef.current;
    try {
      const d = await fetchParcelDetail(token, pid);
      setParcelDetail(d);
      setSelected({
        layer: "explorer",
        parcel_id: d.parcel_id,
        gat_no: d.gat_no,
        village_name_en: d.village_name_en,
        village_code: d.village_code,
        stage: d.current_stage ?? undefined,
        parcel_kind: d.parcel_kind,
        area_sqm: d.versions[0]?.area_sqm,
        review_status: d.pending_review_decision ?? undefined,
        source_authority: d.versions[0]?.source_authority,
      });
      if (map) {
        if (map.getLayer("lyr-selected-highlight")) {
          map.setFilter("lyr-selected-highlight", ["==", ["get", "parcel_id"], pid]);
        }
        if (d.bbox) {
          map.fitBounds(
            [
              [d.bbox[0], d.bbox[1]],
              [d.bbox[2], d.bbox[3]],
            ],
            { padding: 80, maxZoom: 17, duration: 700 }
          );
        }
      }
    } catch {
      setMapError("Unable to load parcel detail");
    }
  }

  async function handleGatSearch(e: React.FormEvent) {
    e.preventDefault();
    if (!gatSearch.trim()) return;
    setSearchingGat(true);
    try {
      const res = await searchParcels(token, {
        gat_no: gatSearch.trim(),
        village_id: selectedVillageId ? Number(selectedVillageId) : undefined,
        limit: 10,
      });
      setSearchResults(res.items);
    } catch {
      setMapError("Gat search failed");
    } finally {
      setSearchingGat(false);
    }
  }

  async function handleVillageJump(vidStr: string, mapOverride?: maplibregl.Map) {
    setSelectedVillageId(vidStr);
    const map = mapOverride ?? mapRef.current;
    if (!vidStr || !map) return;
    try {
      const res = await fetchVillageBounds(token, Number(vidStr));
      map.fitBounds(
        [
          [res.bbox[0], res.bbox[1]],
          [res.bbox[2], res.bbox[3]],
        ],
        { padding: 40, duration: 700 }
      );
    } catch {
      setMapError("Unable to load selected village bounds");
    }
  }

  return (
    <div className="flex flex-col lg:flex-row h-[calc(100vh-6.5rem)] gap-3">
      {/* Left Map Control Panel */}
      <div className="w-full lg:w-72 shrink-0 rounded-lg border border-slate-800 bg-[#0f172a] p-3 flex flex-col gap-3 overflow-y-auto">
        <div>
          <label className="block text-[11px] font-medium text-slate-400 mb-1">
            Jump to Village (117)
          </label>
          <select
            aria-label="Jump to village"
            value={selectedVillageId}
            onChange={(e) => handleVillageJump(e.target.value)}
            className="w-full rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
          >
            <option value="">All Baramati Taluka</option>
            {summary?.villages_filter.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name} ({v.code})
              </option>
            ))}
          </select>
        </div>

        {/* Live Gat Search */}
        <div className="rounded border border-slate-800 bg-slate-900/60 p-2">
          <div className="flex items-center gap-1.5 text-[11px] text-slate-300 font-medium mb-1">
            <Search size={12} />
            <span>Gat Number Search</span>
          </div>
          <form onSubmit={handleGatSearch} className="flex gap-1">
            <input
              type="text"
              value={gatSearch}
              onChange={(e) => setGatSearch(e.target.value)}
              placeholder="Enter Gat no..."
              className="flex-1 min-w-0 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-[11px] text-slate-100"
            />
            <button
              type="submit"
              disabled={searchingGat}
              className="rounded bg-sky-600 hover:bg-sky-500 px-2 py-1 text-[11px] font-semibold text-white"
            >
              Go
            </button>
          </form>
          {searchResults.length > 0 && (
            <div className="mt-2 max-h-32 overflow-y-auto space-y-1">
              {searchResults.map((p) => (
                <button
                  key={p.parcel_id}
                  type="button"
                  onClick={() => selectParcelById(p.parcel_id)}
                  className="w-full text-left rounded border border-slate-800 bg-slate-950/80 hover:bg-slate-800 px-2 py-1 text-[11px]"
                >
                  <span className="font-mono font-semibold text-sky-300">Gat {p.gat_no}</span>{" "}
                  <span className="text-slate-400">· {p.village_name_en}</span>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Layer Visibility & Legend */}
        <div>
          <div className="flex items-center justify-between text-xs font-semibold text-slate-200 mb-2">
            <span className="flex items-center gap-1.5">
              <Layers size={14} /> Vector Layers (MVT)
            </span>
            <span className="text-[10px] text-slate-400">z8–z20</span>
          </div>
          <div className="space-y-1.5">
            {LAYER_META.map((lyr) => (
              <label
                key={lyr.key}
                className="flex items-start gap-2 rounded border border-slate-800/80 bg-slate-900/50 p-2 text-xs cursor-pointer hover:bg-slate-800/50"
              >
                <input
                  type="checkbox"
                  checked={visible[lyr.key]}
                  onChange={(e) =>
                    setVisible((prev) => ({ ...prev, [lyr.key]: e.target.checked }))
                  }
                  className="mt-0.5"
                />
                <span
                  className="mt-1 h-2.5 w-2.5 rounded-sm shrink-0"
                  style={{ backgroundColor: lyr.color }}
                />
                <span className="min-w-0">
                  <span className="block font-medium text-slate-100">{lyr.label}</span>
                  <span className="block text-[10px] text-slate-400">{lyr.note}</span>
                </span>
              </label>
            ))}
          </div>
        </div>

        {/* Basemap & Opacity */}
        <div className="space-y-2 border-t border-slate-800 pt-2">
          <div className="flex items-center justify-between text-xs">
            <span className="text-slate-300">Basemap</span>
            <button
              type="button"
              onClick={() => setBasemapSat((s) => !s)}
              className="rounded border border-slate-700 bg-slate-800 px-2 py-1 text-[11px] text-slate-200"
            >
              {basemapSat ? "Satellite (Esri)" : "Street (OSM)"}
            </button>
          </div>
          <div>
            <div className="flex justify-between text-[11px] text-slate-400 mb-1">
              <span>Vector Opacity</span>
              <span>{Math.round(opacity * 100)}%</span>
            </div>
            <input
              type="range"
              min={0.2}
              max={1}
              step={0.05}
              value={opacity}
              onChange={(e) => setOpacity(Number(e.target.value))}
              className="w-full"
            />
          </div>
        </div>
      </div>

      {/* Main Map Canvas + Selected Parcel Inspector */}
      <div className="relative flex-1 rounded-lg border border-slate-800 overflow-hidden bg-[#090d16]">
        <div ref={containerRef} className="w-full h-full" />

        {loadingTiles && (
          <div className="absolute top-3 left-3 rounded-md bg-slate-900/90 border border-slate-700 px-2.5 py-1 text-xs text-sky-300 flex items-center gap-1.5">
            <Loader2 size={13} className="animate-spin" />
            Loading MVT tiles...
          </div>
        )}

        {mapError && (
          <div className="absolute top-3 left-1/2 -translate-x-1/2 rounded-md bg-red-950/90 border border-red-700 px-3 py-1.5 text-xs text-red-200 flex items-center gap-2">
            <span>{mapError}</span>
            <button type="button" onClick={() => setMapError(null)}>
              <X size={13} />
            </button>
          </div>
        )}

        {/* Coordinate Readout */}
        <div className="absolute bottom-3 right-3 rounded bg-slate-900/90 border border-slate-700 px-2.5 py-1 text-[11px] font-mono text-slate-300">
          {cursor.lon}, {cursor.lat} · z{cursor.zoom}
        </div>

        {/* Selected Feature Inspector */}
        {selected && (
          <div className="absolute top-3 right-12 w-72 rounded-lg border border-slate-700 bg-[#0f172a]/95 p-3 shadow-xl text-xs">
            <div className="flex items-center justify-between border-b border-slate-800 pb-2 mb-2">
              <span className="font-semibold text-slate-100 flex items-center gap-1.5">
                <MapPin size={14} className="text-sky-400" />
                {selected.gat_no ? `Gat ${selected.gat_no}` : `Seam #${selected.seam_id}`}
              </span>
              <button
                type="button"
                aria-label="Clear selection"
                onClick={() => {
                  setSelected(null);
                  mapRef.current?.setFilter("lyr-selected-highlight", [
                    "==",
                    ["get", "parcel_id"],
                    -1,
                  ]);
                }}
                className="p-1 rounded hover:bg-slate-800 text-slate-400"
              >
                <X size={14} />
              </button>
            </div>

            {selected.parcel_id ? (
              <dl className="space-y-1 text-[11px]">
                <div className="flex justify-between">
                  <dt className="text-slate-400">Village</dt>
                  <dd className="text-slate-100 font-medium">{selected.village_name_en}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-slate-400">Lifecycle Stage</dt>
                  <dd className="text-sky-300 font-mono">
                    {selected.stage} (v{selected.version_no})
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-slate-400">Kind</dt>
                  <dd className="text-slate-200">{selected.parcel_kind}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-slate-400">Area (sq m)</dt>
                  <dd className="font-mono text-slate-200">
                    {selected.area_sqm ? selected.area_sqm.toFixed(1) : "—"}
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-slate-400">Review Status</dt>
                  <dd className="text-amber-300">{selected.review_status}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-slate-400">Authority</dt>
                  <dd className="text-slate-300">{selected.source_authority}</dd>
                </div>
              </dl>
            ) : (
              <dl className="space-y-1 text-[11px]">
                <div className="flex justify-between">
                  <dt className="text-slate-400">Status</dt>
                  <dd className="text-red-300">{selected.reconciliation_status}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-slate-400">Overlap (Ha)</dt>
                  <dd className="font-mono text-slate-200">
                    {selected.overlap_ha?.toFixed(4)}
                  </dd>
                </div>
              </dl>
            )}

            <div className="mt-2 pt-2 border-t border-slate-800 text-[10px] text-amber-300/90 flex items-center justify-between gap-2">
              <span>
                {selected.stage === "HUMAN_APPROVED"
                  ? "Human-approved (not RTK-verified)."
                  : "Read-only MVT — not survey-verified."}
              </span>
              {selected.parcel_id && (
                <Link
                  href={`/parcels/${selected.parcel_id}`}
                  className="text-sky-300 hover:underline shrink-0 font-semibold"
                >
                  Full Lineage →
                </Link>
              )}
            </div>
            {parcelDetail && parcelDetail.parcel_id === selected.parcel_id && (
              <div className="mt-2 pt-2 border-t border-slate-800 text-[10px] text-slate-400">
                Versions: {parcelDetail.versions.length} · Adjacencies:{" "}
                {parcelDetail.adjacencies.length} · Quality Issues:{" "}
                {parcelDetail.quality_issues.length}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
