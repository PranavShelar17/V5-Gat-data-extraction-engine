"use client";

import React, { useEffect, useRef, useState } from "react";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { ReviewParcelComparisonResponse } from "@/lib/api";

function computeGeoJsonBounds(
  geoms: Record<string, unknown>[]
): [[number, number], [number, number]] | null {
  let minLon = Infinity;
  let minLat = Infinity;
  let maxLon = -Infinity;
  let maxLat = -Infinity;

  function scanCoords(node: unknown) {
    if (!Array.isArray(node)) return;
    if (
      node.length >= 2 &&
      typeof node[0] === "number" &&
      typeof node[1] === "number"
    ) {
      minLon = Math.min(minLon, node[0]);
      maxLon = Math.max(maxLon, node[0]);
      minLat = Math.min(minLat, node[1]);
      maxLat = Math.max(maxLat, node[1]);
      return;
    }
    for (const item of node) scanCoords(item);
  }

  for (const g of geoms) {
    if (g && typeof g === "object" && "coordinates" in g) {
      scanCoords((g as { coordinates: unknown }).coordinates);
    }
  }
  if (!Number.isFinite(minLon)) return null;
  return [
    [minLon, minLat],
    [maxLon, maxLat],
  ];
}

function buildStyle(): maplibregl.StyleSpecification {
  return {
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
    },
    layers: [
      {
        id: "sat-base",
        type: "raster",
        source: "esri_sat",
      },
    ],
  };
}

function syncComparisonLayers(
  map: maplibregl.Map,
  comp: ReviewParcelComparisonResponse,
  opts: {
    showRaw: boolean;
    showV1: boolean;
    showV2: boolean;
    showApproved: boolean;
    showNeighbors: boolean;
    opacity: number;
  }
) {
  const featureDefs: {
    id: string;
    geom: Record<string, unknown> | null | undefined;
    color: string;
    vis: boolean;
    width: number;
  }[] = [
    {
      id: "cmp-raw",
      geom: comp.raw_version?.geojson,
      color: "#f59e0b",
      vis: opts.showRaw,
      width: 2.5,
    },
    {
      id: "cmp-v1",
      geom: comp.candidate_v1?.geojson,
      color: "#06b6d4",
      vis: opts.showV1,
      width: 2.5,
    },
    {
      id: "cmp-v2",
      geom: comp.candidate_v2?.geojson,
      color: "#a855f7",
      vis: opts.showV2,
      width: 3.0,
    },
    {
      id: "cmp-approved",
      geom: comp.human_approved?.geojson,
      color: "#10b981",
      vis: opts.showApproved && Boolean(comp.human_approved),
      width: 3.0,
    },
  ];

  // Neighbors source
  const nbrFeatures = (comp.neighbors_geojson || []).map((n, idx) => ({
    type: "Feature" as const,
    id: idx,
    properties: {},
    geometry: ("geometry" in n ? n.geometry : n) as unknown,
  }));

  if (!map.getSource("cmp-neighbors-src")) {
    map.addSource("cmp-neighbors-src", {
      type: "geojson",
      data: { type: "FeatureCollection", features: nbrFeatures as never[] },
    });
    map.addLayer({
      id: "cmp-neighbors-line",
      type: "line",
      source: "cmp-neighbors-src",
      paint: { "line-color": "#94a3b8", "line-width": 1.2, "line-dasharray": [3, 2] },
    });
  } else {
    (map.getSource("cmp-neighbors-src") as maplibregl.GeoJSONSource).setData({
      type: "FeatureCollection",
      features: nbrFeatures as never[],
    });
  }
  map.setLayoutProperty(
    "cmp-neighbors-line",
    "visibility",
    opts.showNeighbors ? "visible" : "none"
  );

  for (const def of featureDefs) {
    const fc = {
      type: "FeatureCollection" as const,
      features: def.geom
        ? [{ type: "Feature" as const, properties: {}, geometry: def.geom as never }]
        : [],
    };
    if (!map.getSource(`${def.id}-src`)) {
      map.addSource(`${def.id}-src`, { type: "geojson", data: fc });
      map.addLayer({
        id: `${def.id}-fill`,
        type: "fill",
        source: `${def.id}-src`,
        paint: { "fill-color": def.color, "fill-opacity": 0.14 * opts.opacity },
      });
      map.addLayer({
        id: `${def.id}-line`,
        type: "line",
        source: `${def.id}-src`,
        paint: {
          "line-color": def.color,
          "line-width": def.width,
          "line-opacity": opts.opacity,
        },
      });
    } else {
      (map.getSource(`${def.id}-src`) as maplibregl.GeoJSONSource).setData(fc);
      map.setPaintProperty(`${def.id}-fill`, "fill-opacity", 0.14 * opts.opacity);
      map.setPaintProperty(`${def.id}-line`, "line-opacity", opts.opacity);
    }
    const visStr = def.vis ? "visible" : "none";
    map.setLayoutProperty(`${def.id}-fill`, "visibility", visStr);
    map.setLayoutProperty(`${def.id}-line`, "visibility", visStr);
  }
}

export function ReviewMapCompare({
  comparison,
}: {
  comparison: ReviewParcelComparisonResponse;
}) {
  const [mode, setMode] = useState<"overlay" | "side-by-side">("overlay");
  const [showRaw, setShowRaw] = useState(true);
  const [showV1, setShowV1] = useState(true);
  const [showV2, setShowV2] = useState(true);
  const [showApproved, setShowApproved] = useState(true);
  const [showNeighbors, setShowNeighbors] = useState(true);
  const [opacity, setOpacity] = useState(0.9);

  const leftRef = useRef<HTMLDivElement | null>(null);
  const rightRef = useRef<HTMLDivElement | null>(null);
  const leftMap = useRef<maplibregl.Map | null>(null);
  const rightMap = useRef<maplibregl.Map | null>(null);

  useEffect(() => {
    if (!leftRef.current) return;
    const mLeft = new maplibregl.Map({
      container: leftRef.current,
      style: buildStyle(),
      center: [74.5768, 18.1516],
      zoom: 16,
    });
    mLeft.addControl(new maplibregl.NavigationControl(), "top-right");
    mLeft.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-left");
    leftMap.current = mLeft;

    let mRight: maplibregl.Map | null = null;
    let syncing = false;

    if (mode === "side-by-side" && rightRef.current) {
      mRight = new maplibregl.Map({
        container: rightRef.current,
        style: buildStyle(),
        center: [74.5768, 18.1516],
        zoom: 16,
      });
      rightMap.current = mRight;

      const sync = (src: maplibregl.Map, dst: maplibregl.Map) => {
        if (syncing) return;
        syncing = true;
        dst.jumpTo({
          center: src.getCenter(),
          zoom: src.getZoom(),
          bearing: src.getBearing(),
          pitch: src.getPitch(),
        });
        syncing = false;
      };
      mLeft.on("move", () => mRight && sync(mLeft, mRight));
      mRight.on("move", () => sync(mRight!, mLeft));
    }

    return () => {
      mLeft.remove();
      leftMap.current = null;
      if (mRight) {
        mRight.remove();
        rightMap.current = null;
      }
    };
  }, [mode]);

  useEffect(() => {
    const geoms: Record<string, unknown>[] = [comparison.raw_version?.geojson];
    if (comparison.candidate_v1) geoms.push(comparison.candidate_v1.geojson);
    if (comparison.candidate_v2) geoms.push(comparison.candidate_v2.geojson);
    const bounds = computeGeoJsonBounds(geoms);

    const applyTo = (
      map: maplibregl.Map | null,
      opts: {
        showRaw: boolean;
        showV1: boolean;
        showV2: boolean;
        showApproved: boolean;
        showNeighbors: boolean;
        opacity: number;
      }
    ) => {
      if (!map) return;
      const run = () => {
        syncComparisonLayers(map, comparison, opts);
        if (bounds) {
          map.fitBounds(bounds, { padding: 60, maxZoom: 18, duration: 400 });
        }
      };
      if (map.isStyleLoaded()) run();
      else map.once("load", run);
    };

    if (mode === "overlay") {
      applyTo(leftMap.current, {
        showRaw,
        showV1,
        showV2,
        showApproved,
        showNeighbors,
        opacity,
      });
    } else {
      applyTo(leftMap.current, {
        showRaw: true,
        showV1: false,
        showV2: false,
        showApproved: false,
        showNeighbors,
        opacity,
      });
      applyTo(rightMap.current, {
        showRaw: false,
        showV1,
        showV2,
        showApproved,
        showNeighbors,
        opacity,
      });
    }
  }, [
    comparison,
    mode,
    showRaw,
    showV1,
    showV2,
    showApproved,
    showNeighbors,
    opacity,
  ]);

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800 bg-slate-900/80 px-3 py-2 text-xs">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setMode("overlay")}
            className={`rounded px-2.5 py-1 font-medium ${
              mode === "overlay"
                ? "bg-sky-600 text-white"
                : "bg-slate-800 text-slate-300"
            }`}
          >
            Overlay Mode
          </button>
          <button
            type="button"
            onClick={() => setMode("side-by-side")}
            className={`rounded px-2.5 py-1 font-medium ${
              mode === "side-by-side"
                ? "bg-sky-600 text-white"
                : "bg-slate-800 text-slate-300"
            }`}
          >
            Side-by-Side (Synced)
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex items-center gap-1 text-amber-300">
            <input
              type="checkbox"
              checked={showRaw}
              onChange={(e) => setShowRaw(e.target.checked)}
            />
            RAW
          </label>
          <label className="inline-flex items-center gap-1 text-cyan-300">
            <input
              type="checkbox"
              checked={showV1}
              onChange={(e) => setShowV1(e.target.checked)}
            />
            V1
          </label>
          <label className="inline-flex items-center gap-1 text-purple-300">
            <input
              type="checkbox"
              checked={showV2}
              onChange={(e) => setShowV2(e.target.checked)}
            />
            V2
          </label>
          {comparison.human_approved && (
            <label className="inline-flex items-center gap-1 text-emerald-300">
              <input
                type="checkbox"
                checked={showApproved}
                onChange={(e) => setShowApproved(e.target.checked)}
              />
              APPROVED
            </label>
          )}
          <label className="inline-flex items-center gap-1 text-slate-300">
            <input
              type="checkbox"
              checked={showNeighbors}
              onChange={(e) => setShowNeighbors(e.target.checked)}
            />
            Neighbors
          </label>
          <input
            type="range"
            aria-label="Comparison opacity"
            min={0.25}
            max={1}
            step={0.05}
            value={opacity}
            onChange={(e) => setOpacity(Number(e.target.value))}
            className="w-20"
          />
        </div>
      </div>

      <div
        className={`grid gap-2 h-[380px] ${
          mode === "side-by-side" ? "grid-cols-1 md:grid-cols-2" : "grid-cols-1"
        }`}
      >
        <div className="relative rounded-lg border border-slate-800 overflow-hidden bg-[#090d16]">
          <div ref={leftRef} className="w-full h-full" />
          <span className="absolute top-2 left-2 rounded bg-slate-950/90 border border-amber-700/60 px-2 py-0.5 text-[10px] font-semibold text-amber-300">
            {mode === "side-by-side" ? "RAW SOURCE GEOMETRY" : "OVERLAY COMPARISON"}
          </span>
        </div>

        {mode === "side-by-side" && (
          <div className="relative rounded-lg border border-slate-800 overflow-hidden bg-[#090d16]">
            <div ref={rightRef} className="w-full h-full" />
            <span className="absolute top-2 left-2 rounded bg-slate-950/90 border border-cyan-700/60 px-2 py-0.5 text-[10px] font-semibold text-cyan-300">
              CANDIDATE V1 / V2 (SYNCED)
            </span>
          </div>
        )}
      </div>
    </div>
  );
}
