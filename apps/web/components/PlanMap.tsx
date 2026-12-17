"use client";

import "maplibre-gl/dist/maplibre-gl.css";

import Box from "@mui/material/Box";
import { Map as MapLibre, Marker, setWorkerUrl, type GeoJSONSource, type StyleSpecification } from "maplibre-gl";
import { useEffect, useRef, useState } from "react";

import { decodePolyline } from "@/lib/polyline";

export type LatLon = { lat: number; lon: number };
export type MapStop = LatLon & { name: string };

// OSMF tile policy: this exact URL, visible attribution, only the tiles in view (no prefetch,
// no offline caching; sw.js ignores cross-origin requests). Self-hosted tiles = change the URL.
const STYLE: StyleSpecification = {
  version: 8,
  sources: {
    osm: {
      type: "raster",
      tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
      tileSize: 256,
      maxzoom: 19,
      attribution:
        '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    },
  },
  layers: [{ id: "osm", type: "raster", source: "osm" }],
};

// MapLibre finds its worker next to its own module, which the bundler moves; point to it as an asset.
setWorkerUrl(new URL("maplibre-gl/dist/maplibre-gl-worker.mjs", import.meta.url).href);

const CZECHIA: [number, number] = [15.5, 49.8];

function pin(color: string, label: string): HTMLElement {
  const el = document.createElement("div");
  el.style.cssText = `width:18px;height:18px;border-radius:50%;background:${color};border:3px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.4)`;
  el.setAttribute("role", "img");
  el.setAttribute("aria-label", label); // textContent only: station names are crowd-sourced
  el.title = label;
  return el;
}

/** Route, stops and endpoints on an OSM map; a tap reports the coordinates (destination pick). */
export default function PlanMap({
  origin,
  destination,
  polyline,
  stops,
  onPick,
}: {
  origin: LatLon | null;
  destination: LatLon | null;
  polyline: string | null;
  stops: MapStop[];
  onPick: (point: LatLon) => void;
}) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<MapLibre | null>(null);
  const markers = useRef<Marker[]>([]);
  const pick = useRef(onPick);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    pick.current = onPick;
  }, [onPick]);

  useEffect(() => {
    if (!container.current) return;
    const instance = new MapLibre({
      container: container.current,
      style: STYLE,
      center: CZECHIA,
      zoom: 6,
      attributionControl: { compact: false },
      cooperativeGestures: true, // one finger scrolls the page on phones; two fingers move the map
    });
    instance.on("click", (e) => pick.current({ lat: e.lngLat.lat, lon: e.lngLat.lng }));
    instance.on("load", () => {
      instance.addSource("route", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      instance.addLayer({
        id: "route",
        type: "line",
        source: "route",
        paint: { "line-color": "#1976d2", "line-width": 5, "line-opacity": 0.85 },
        layout: { "line-cap": "round", "line-join": "round" },
      });
      setReady(true);
    });
    map.current = instance;
    return () => {
      instance.remove(); // StrictMode mounts twice in dev: never leave a second WebGL context
      map.current = null;
      setReady(false);
    };
  }, []);

  useEffect(() => {
    const instance = map.current;
    if (!instance || !ready) return;
    {
      const line = polyline ? decodePolyline(polyline) : [];
      (instance.getSource("route") as GeoJSONSource | undefined)?.setData({
        type: "Feature",
        properties: {},
        geometry: { type: "LineString", coordinates: line },
      });
      markers.current.forEach((m) => m.remove());
      const add = (p: LatLon, color: string, label: string) =>
        markers.current.push(new Marker({ element: pin(color, label) }).setLngLat([p.lon, p.lat]).addTo(instance));
      markers.current = [];
      if (origin) add(origin, "#2e7d32", "Start");
      if (destination) add(destination, "#c62828", "Cíl");
      stops.forEach((s, i) => add(s, "#ed6c02", `Zastávka ${i + 1}: ${s.name}`));
      const all: [number, number][] = [
        ...line,
        ...[origin, destination, ...stops].filter((p): p is LatLon => !!p).map((p) => [p.lon, p.lat] as [number, number]),
      ];
      if (all.length >= 2) {
        const lons = all.map((p) => p[0]);
        const lats = all.map((p) => p[1]);
        instance.fitBounds(
          [
            [Math.min(...lons), Math.min(...lats)],
            [Math.max(...lons), Math.max(...lats)],
          ],
          { padding: 40, maxZoom: 13, duration: 0 },
        );
      }
    }
  }, [ready, origin, destination, polyline, stops]);

  return <Box ref={container} sx={{ width: "100%", height: "100%", minHeight: 300, borderRadius: 1, overflow: "hidden" }} />;
}
