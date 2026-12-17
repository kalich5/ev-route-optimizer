"use client";

import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import LinearProgress from "@mui/material/LinearProgress";
import Stack from "@mui/material/Stack";
import ToggleButton from "@mui/material/ToggleButton";
import ToggleButtonGroup from "@mui/material/ToggleButtonGroup";
import Typography from "@mui/material/Typography";
import Link from "next/link";
import { useEffect, useState, useSyncExternalStore } from "react";

import { ApiError, api, type Trip, type TripStatus } from "@/lib/api";

const POLL_MS = 30_000;
const NIGHT_KEY = "ev-night-mode";
type Night = "auto" | "on" | "off";

// shortcut: "night" = 20:00-06:00 local time; use sunrise/sunset if this feels wrong in summer.
const isNight = () => {
  const h = new Date().getHours();
  return h >= 20 || h < 6;
};

// Manual override per device; "storage" also fires for other tabs of the app.
const subscribeNight = (onChange: () => void) => {
  window.addEventListener("storage", onChange);
  return () => window.removeEventListener("storage", onChange);
};
const readNight = () => (localStorage.getItem(NIGHT_KEY) as Night | null) ?? "auto";

async function load(): Promise<{ trip: Trip | null; status: TripStatus | null }> {
  const [active] = await api<Trip[]>("/trips?active=true&limit=1");
  return { trip: active ?? null, status: active ? await api<TripStatus>(`/trips/${active.id}/status`) : null };
}

const clock = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleTimeString("cs-CZ", { hour: "2-digit", minute: "2-digit" }) : "—";
const km = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v)} km`);
const soc = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v)} %`);

function Big({ label, value, night }: { label: string; value: string; night: boolean }) {
  return (
    <Box sx={{ minWidth: 0 }}>
      <Typography variant="caption" sx={{ color: night ? "#7d8790" : "text.secondary" }}>
        {label}
      </Typography>
      <Typography sx={{ fontSize: { xs: 28, sm: 36 }, fontWeight: 700, lineHeight: 1.1 }}>{value}</Typography>
    </Box>
  );
}

export default function TripPage() {
  const [trip, setTrip] = useState<Trip | null | undefined>(undefined);
  const [status, setStatus] = useState<TripStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const nightPref = useSyncExternalStore(subscribeNight, readNight, (): Night => "auto");
  const [nightNow, setNightNow] = useState(false);
  const night = nightPref === "on" || (nightPref === "auto" && nightNow);

  useEffect(() => {
    const refresh = () =>
      load().then(
        (data) => {
          setTrip(data.trip);
          setStatus(data.status);
          setNightNow(isNight());
          setError(null);
        },
        () => setError("Stav cesty se nepodařilo načíst: zobrazená čísla mohou být stará."),
      );
    void refresh();
    const timer = setInterval(() => void refresh(), POLL_MS);
    // iOS pauses timers of a backgrounded PWA: refetch as soon as it is visible again.
    const onVisible = () => document.visibilityState === "visible" && void refresh();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);

  useEffect(() => {
    // Keep the screen on while a trip is open, where the browser allows it.
    if (!trip || !("wakeLock" in navigator)) return;
    let lock: WakeLockSentinel | null = null;
    const acquire = () =>
      navigator.wakeLock
        .request("screen")
        .then((l) => (lock = l))
        .catch(() => undefined);
    void acquire();
    const onVisible = () => document.visibilityState === "visible" && void acquire();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      document.removeEventListener("visibilitychange", onVisible);
      void lock?.release().catch(() => undefined);
    };
  }, [trip]);

  async function act(path: "replan" | "finish" | "cancel") {
    if (!trip) return;
    setBusy(true);
    setError(null);
    try {
      if (path === "replan") {
        const replanned = await api<TripStatus>(`/trips/${trip.id}/replan`, { method: "POST" });
        setStatus(replanned);
        setTrip(replanned.trip);
      } else {
        await api<Trip>(`/trips/${trip.id}/${path}`, { method: "POST" });
        setTrip(null);
        setStatus(null);
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Akce se nepodařila.");
    } finally {
      setBusy(false);
    }
  }

  function setNight(value: Night | null) {
    if (!value) return;
    localStorage.setItem(NIGHT_KEY, value);
    window.dispatchEvent(new StorageEvent("storage", { key: NIGHT_KEY })); // same tab too
  }

  if (trip === undefined) return <LinearProgress aria-label="Načítání cesty" />;
  if (trip === null)
    return (
      <Stack spacing={2} sx={{ maxWidth: 640 }}>
        <Typography variant="h4" component="h1">
          Cesta
        </Typography>
        <Typography>Žádná cesta neprobíhá.</Typography>
        <Button component={Link} href="/routes" variant="contained" sx={{ alignSelf: "start" }}>
          Naplánovat trasu
        </Button>
        {error && <Alert severity="error">{error}</Alert>}
      </Stack>
    );

  const s = status;
  const fg = night ? "#c9d1d9" : undefined;
  return (
    // Night Driving Mode styles only this view: the user's Light/Dark/Auto choice is untouched.
    <Box
      sx={{
        maxWidth: 720,
        ...(night && { bgcolor: "#000", color: fg, p: 2, borderRadius: 2, "& *": { transition: "none" } }),
      }}
    >
      <Stack direction="row" sx={{ alignItems: "center", justifyContent: "space-between", mb: 2, gap: 1 }}>
        <Typography variant="h5" component="h1">
          Cesta
        </Typography>
        <ToggleButtonGroup
          size="small"
          exclusive
          value={nightPref}
          onChange={(_, v: Night | null) => setNight(v)}
          aria-label="Noční režim"
          sx={night ? { "& .MuiToggleButton-root": { color: "#7d8790", borderColor: "#30363d" } } : undefined}
        >
          <ToggleButton value="auto">Auto</ToggleButton>
          <ToggleButton value="on">Noc</ToggleButton>
          <ToggleButton value="off">Den</ToggleButton>
        </ToggleButtonGroup>
      </Stack>

      {s && !s.live && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          {s.recommendation}
        </Alert>
      )}
      {s?.off_route && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          Mimo plánovanou trasu ({s.off_route_km?.toFixed(1)} km).
        </Alert>
      )}
      {error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {error}
        </Alert>
      )}

      {s?.live && (
        <Typography role="status" sx={{ fontSize: { xs: 20, sm: 24 }, fontWeight: 600, mb: 2 }}>
          {s.recommendation}
        </Typography>
      )}

      <Box sx={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: 2, mb: 2 }}>
        <Big night={night} label="Příjezd (ETA)" value={s?.live ? clock(s.eta) : clock(trip.planned_arrival_at)} />
        <Big night={night} label="Zbývá" value={km(s?.remaining_km)} />
        <Big
          night={night}
          label={s?.data_age_min != null ? `SoC teď (před ${Math.round(s.data_age_min)} min)` : "SoC teď"}
          value={soc(s?.soc_pct)}
        />
        <Big
          night={night}
          label={s?.expected_at === "stop" ? "SoC u nabíječky" : "SoC v cíli"}
          value={s?.live ? soc(s.expected_soc_pct) : soc(trip.planned_arrival_soc_pct)}
        />
      </Box>

      <Typography sx={{ mb: 0.5, fontWeight: 600 }}>
        {s?.next_stop
          ? `Další nabíječka: ${s.next_stop.name} · za ${km(s.km_to_next_stop)} · nabít na ${soc(s.next_stop.depart_soc_pct)}`
          : s?.live
            ? "Žádná další nabíječka: jedete do cíle."
            : `Plán: ${trip.stops.length} zastávk${trip.stops.length === 1 ? "a" : "y"}`}
      </Typography>
      <Typography variant="body2" sx={{ color: night ? "#7d8790" : "text.secondary", mb: 2 }}>
        {s?.live ? "ETA podle plánu, bez živého provozu." : "Hodnoty z plánu, ne živá data."}
        {trip.replanned_at ? ` Přepočítáno v ${clock(trip.replanned_at)}.` : ""}
      </Typography>

      <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: "wrap" }}>
        <Button variant="contained" disabled={busy || !s?.live} onClick={() => void act("replan")}>
          Přepočítat
        </Button>
        <Button variant={s?.near_destination ? "contained" : "outlined"} disabled={busy} onClick={() => void act("finish")}>
          Ukončit cestu
        </Button>
        <Button color="inherit" disabled={busy} onClick={() => void act("cancel")}>
          Zrušit
        </Button>
      </Stack>
      {busy && <LinearProgress sx={{ mt: 2 }} aria-label="Probíhá" />}
    </Box>
  );
}
