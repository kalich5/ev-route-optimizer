"use client";

import Card from "@mui/material/Card";
import CardContent from "@mui/material/CardContent";
import LinearProgress from "@mui/material/LinearProgress";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import { useEffect, useState } from "react";

import { api, type Trip } from "@/lib/api";

const date = (iso: string) =>
  new Date(iso).toLocaleString("cs-CZ", { day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit" });
const signed = (v: number, unit: string) => `${v > 0 ? "+" : ""}${v} ${unit}`;

function Actual({ trip }: { trip: Trip }) {
  const a = trip.actual;
  if (trip.status === "CANCELLED") return <Typography color="text.secondary">Zrušená</Typography>;
  if (!a || a.drives === 0)
    return <Typography color="text.secondary">Jízdy z TeslaMate zatím neimportované (import běží každou hodinu).</Typography>;
  return (
    <Typography variant="body2">
      Skutečnost: {a.distance_km} km
      {a.wh_per_km != null &&
        ` · ${Math.round(a.wh_per_km)} Wh/km (plán ${Math.round(trip.wh_per_km)}, ${signed(a.wh_per_km_error ?? 0, "Wh/km")})`}
      {a.arrival_delay_min != null && ` · příjezd ${signed(Math.round(a.arrival_delay_min), "min")} proti plánu`}
    </Typography>
  );
}

export default function HistoryPage() {
  const [trips, setTrips] = useState<Trip[] | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    api<Trip[]>("/trips?active=false")
      .then(setTrips)
      .catch(() => setError(true));
  }, []);

  return (
    <Stack spacing={2} sx={{ maxWidth: 720 }}>
      <Typography variant="h4" component="h1">
        Historie
      </Typography>
      {error && <Typography color="error">Historii se nepodařilo načíst.</Typography>}
      {!trips && !error && <LinearProgress aria-label="Načítání historie" />}
      {trips?.length === 0 && <Typography color="text.secondary">Zatím žádné dokončené cesty.</Typography>}
      {trips?.map((t) => (
        <Card key={t.id}>
          <CardContent>
            <Typography sx={{ fontWeight: 600 }}>
              {date(t.started_at)} · {Math.round(t.distance_km)} km · {t.stops.length} zastávk
              {t.stops.length === 1 ? "a" : "y"}
            </Typography>
            <Typography variant="body2" color="text.secondary">
              Plán: {Math.round(t.wh_per_km)} Wh/km, příjezd s {Math.round(t.planned_arrival_soc_pct)} %
              {t.stops.length ? ` · ${t.stops.map((s) => s.name).join(", ")}` : ""}
            </Typography>
            <Actual trip={t} />
          </CardContent>
        </Card>
      ))}
    </Stack>
  );
}
