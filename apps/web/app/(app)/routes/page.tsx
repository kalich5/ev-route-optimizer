"use client";

import AddIcon from "@mui/icons-material/Add";
import DeleteIcon from "@mui/icons-material/Delete";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import Accordion from "@mui/material/Accordion";
import AccordionDetails from "@mui/material/AccordionDetails";
import AccordionSummary from "@mui/material/AccordionSummary";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Card from "@mui/material/Card";
import CardActionArea from "@mui/material/CardActionArea";
import CardContent from "@mui/material/CardContent";
import Chip from "@mui/material/Chip";
import Grid from "@mui/material/Grid";
import IconButton from "@mui/material/IconButton";
import LinearProgress from "@mui/material/LinearProgress";
import MenuItem from "@mui/material/MenuItem";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";
import ToggleButton from "@mui/material/ToggleButton";
import ToggleButtonGroup from "@mui/material/ToggleButtonGroup";
import Typography from "@mui/material/Typography";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import type { LatLon } from "@/components/PlanMap";
import StationReport from "@/components/StationReport";
import {
  ApiError,
  api,
  type LiveState,
  type Plan,
  type PlanIn,
  type PlanResponse,
  type Trip,
  type Vehicle,
} from "@/lib/api";

// MapLibre is large and browser-only: load it for this page alone, never on the server.
const PlanMap = dynamic(() => import("@/components/PlanMap"), {
  ssr: false,
  loading: () => <LinearProgress aria-label="Načítání mapy" />,
});

const PROFILES = [
  { key: "fastest", label: "Nejrychlejší" },
  { key: "cheapest", label: "Nejlevnější" },
  { key: "balanced", label: "Vyvážený" },
  { key: "low_risk", label: "Bezpečný" },
] as const;

function parseLatLon(text: string): LatLon | null {
  const match = text.trim().match(/^(-?\d+(?:\.\d+)?)\s*[,;\s]\s*(-?\d+(?:\.\d+)?)$/);
  if (!match) return null;
  const lat = Number(match[1]);
  const lon = Number(match[2]);
  return Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? { lat, lon } : null;
}

const fmtPoint = (p: LatLon) => `${p.lat.toFixed(5)}, ${p.lon.toFixed(5)}`;

function minutes(value: number | null | undefined): string {
  if (value == null) return "neznámá";
  const h = Math.floor(value / 60);
  const m = Math.round(value % 60);
  return h ? `${h} h ${m} min` : `${m} min`;
}

function signedMinutes(value: number): string {
  return `${value >= 0 ? "+" : "−"}${minutes(Math.abs(value))}`;
}

function pct(p: number): string {
  return `${Math.round(p * 100)} %`;
}

function money(amount: string | number, currency: string): string {
  return new Intl.NumberFormat("cs-CZ", { style: "currency", currency }).format(Number(amount));
}

const time = (iso: string) =>
  new Date(iso).toLocaleString("cs-CZ", { weekday: "short", hour: "2-digit", minute: "2-digit" });

export default function RoutesPage() {
  const [vehicles, setVehicles] = useState<Vehicle[] | null>(null);
  const [vehicleId, setVehicleId] = useState("");
  const [live, setLive] = useState<LiveState | null>(null);
  const [originText, setOriginText] = useState("");
  const [destinationText, setDestinationText] = useState("");
  const [departures, setDepartures] = useState<string[]>([]);
  const [soc, setSoc] = useState("");
  const [whPerKm, setWhPerKm] = useState("");
  const [advanced, setAdvanced] = useState(false);
  const [result, setResult] = useState<PlanResponse | null>(null);
  const [profile, setProfile] = useState<string>("fastest");
  const [selected, setSelected] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [planBody, setPlanBody] = useState<PlanIn | null>(null);
  const [activeTrip, setActiveTrip] = useState<Trip | null>(null);
  const router = useRouter();

  useEffect(() => {
    api<Trip[]>("/trips?active=true&limit=1")
      .then(([t]) => setActiveTrip(t ?? null))
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    api<Vehicle[]>("/vehicles")
      .then((list) => {
        setVehicles(list);
        if (list.length) setVehicleId(list[0].id);
      })
      .catch(() => setVehicles([]));
  }, []);

  useEffect(() => {
    if (!vehicleId) return;
    api<LiveState>(`/vehicles/${vehicleId}/live`)
      .then((state) => {
        setLive(state);
        if (state.latitude != null && state.longitude != null)
          setOriginText((text) => text || fmtPoint({ lat: state.latitude!, lon: state.longitude! }));
      })
      .catch(() => setLive(null)); // no telemetry yet: origin and SoC are entered by hand
  }, [vehicleId]);

  const origin = useMemo(() => parseLatLon(originText), [originText]);
  const destination = useMemo(() => parseLatLon(destinationText), [destinationText]);
  const pick = useCallback((p: LatLon) => setDestinationText(fmtPoint(p)), []);

  async function plan() {
    if (!origin || !destination) return;
    setBusy(true);
    setError(null);
    const body: PlanIn = {
      vehicle_id: vehicleId,
      origin,
      destination,
      departures: departures.filter(Boolean).map((d) => new Date(d).toISOString()),
      ...(soc ? { start_soc_pct: Number(soc) } : {}),
      ...(whPerKm ? { wh_per_km: Number(whPerKm) } : {}),
    } as PlanIn;
    try {
      const response = await api<PlanResponse>("/plans", { method: "POST", body: JSON.stringify(body) });
      setResult(response);
      setPlanBody(body);
      setSelected(0);
    } catch (e) {
      setResult(null);
      if (e instanceof ApiError && e.status === 503)
        setError("Plánování není dostupné: chybí klíč Google Routes, nebo Google neodpovídá.");
      else if (e instanceof ApiError && e.status === 422) {
        setError(e.message);
        if (/baterie|Wh\/km/.test(e.message)) setAdvanced(true);
      } else setError("Plán se nepodařilo spočítat.");
    } finally {
      setBusy(false);
    }
  }

  async function startTrip() {
    if (!planBody || !option) return;
    setBusy(true);
    setError(null);
    try {
      await api<Trip>("/trips", { method: "POST", body: JSON.stringify({ plan: planBody, profile, option }) });
      router.push("/routes/trip");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Cestu se nepodařilo spustit.");
      setBusy(false);
    }
  }

  const ranking = result?.rankings[profile] ?? [];
  const chosen = ranking[selected];
  const option = chosen
    ? result?.options.find((o) => o.scenario_index === chosen.scenario_index && o.route_index === chosen.route_index)
    : undefined;
  const chosenPlan: Plan | undefined = option?.plans[profile];
  const mapStops = useMemo(
    () => (chosenPlan?.stops ?? []).map((s) => ({ lat: s.lat, lon: s.lon, name: s.name })),
    [chosenPlan],
  );

  return (
    <>
      <Typography variant="h4" component="h1" gutterBottom>
        Trasy
      </Typography>
      {activeTrip && (
        <Alert
          severity="info"
          sx={{ mb: 2 }}
          action={
            <Button component={Link} href="/routes/trip" color="inherit" size="small">
              Otevřít
            </Button>
          }
        >
          Probíhá cesta.
        </Alert>
      )}
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, lg: 7, wide: 8 }} sx={{ height: { xs: 320, md: 420, lg: "calc(100dvh - 140px)" } }}>
          <PlanMap
            origin={origin}
            destination={destination}
            polyline={option?.polyline ?? null}
            stops={mapStops}
            onPick={pick}
          />
        </Grid>
        <Grid size={{ xs: 12, lg: 5, wide: 4 }}>
          <Stack spacing={2}>
            <Card>
              <CardContent>
                <Stack spacing={2}>
                  {vehicles && !vehicles.length && <Alert severity="info">Nejdřív přidejte vozidlo.</Alert>}
                  <TextField
                    select
                    label="Vozidlo"
                    value={vehicleId}
                    onChange={(e) => setVehicleId(e.target.value)}
                    disabled={!vehicles?.length}
                  >
                    {(vehicles ?? []).map((v) => (
                      <MenuItem key={v.id} value={v.id}>
                        {v.name}
                      </MenuItem>
                    ))}
                  </TextField>
                  <TextField
                    label="Start (šířka, délka)"
                    value={originText}
                    onChange={(e) => setOriginText(e.target.value)}
                    error={!!originText && !origin}
                    helperText={
                      live?.latitude != null
                        ? `Poslední poloha auta, ${time(live.received_at)}${live.stale ? " (stará)" : ""}`
                        : "Např. 50.0755, 14.4378"
                    }
                  />
                  <TextField
                    label="Cíl (šířka, délka)"
                    value={destinationText}
                    onChange={(e) => setDestinationText(e.target.value)}
                    error={!!destinationText && !destination}
                    helperText="Ťukněte do mapy, nebo vložte souřadnice (např. z Google Maps)."
                  />
                  <Box>
                    <Typography variant="subtitle2" gutterBottom>
                      Odjezd {departures.length ? "" : "(teď)"}
                    </Typography>
                    <Stack spacing={1}>
                      {departures.map((d, i) => (
                        <Stack key={i} direction="row" spacing={1} sx={{ alignItems: "center" }}>
                          <TextField
                            type="datetime-local"
                            size="small"
                            fullWidth
                            value={d}
                            onChange={(e) => setDepartures(departures.map((x, j) => (j === i ? e.target.value : x)))}
                            slotProps={{ htmlInput: { "aria-label": `Odjezd ${i + 1}` } }}
                          />
                          <IconButton
                            aria-label={`Odebrat odjezd ${i + 1}`}
                            onClick={() => setDepartures(departures.filter((_, j) => j !== i))}
                          >
                            <DeleteIcon />
                          </IconButton>
                        </Stack>
                      ))}
                      {departures.length < 6 && (
                        <Button startIcon={<AddIcon />} onClick={() => setDepartures([...departures, ""])} sx={{ alignSelf: "flex-start" }}>
                          Porovnat čas odjezdu
                        </Button>
                      )}
                    </Stack>
                  </Box>
                  <Accordion expanded={advanced} onChange={(_, open) => setAdvanced(open)} disableGutters variant="outlined">
                    <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                      <Typography>Baterie a spotřeba</Typography>
                    </AccordionSummary>
                    <AccordionDetails>
                      <Stack spacing={2}>
                        <TextField
                          label="Stav baterie při odjezdu (%)"
                          type="number"
                          value={soc}
                          onChange={(e) => setSoc(e.target.value)}
                          helperText={
                            live?.soc_pct != null
                              ? `Prázdné = ${live.soc_pct} % z TeslaMate${live.stale ? " (starý údaj)" : ""}`
                              : "Bez TeslaMate je nutné zadat."
                          }
                          slotProps={{ htmlInput: { min: 0, max: 100 } }}
                        />
                        <TextField
                          label="Spotřeba (Wh/km)"
                          type="number"
                          value={whPerKm}
                          onChange={(e) => setWhPerKm(e.target.value)}
                          helperText="Prázdné = naučený model z jízd v TeslaMate."
                          slotProps={{ htmlInput: { min: 50, max: 600 } }}
                        />
                      </Stack>
                    </AccordionDetails>
                  </Accordion>
                  <Button variant="contained" size="large" disabled={!origin || !destination || !vehicleId || busy} onClick={plan}>
                    Naplánovat
                  </Button>
                  {busy && <LinearProgress aria-label="Plánování" />}
                  {error && <Alert severity="error">{error}</Alert>}
                </Stack>
              </CardContent>
            </Card>

            {result && (
              <>
                {result.notes.map((note) => (
                  <Alert key={note} severity={/starý|neznám/.test(note) ? "warning" : "info"}>
                    {note}
                  </Alert>
                ))}
                <ToggleButtonGroup
                  exclusive
                  size="small"
                  value={profile}
                  sx={{ flexWrap: "wrap", "& .MuiToggleButton-root": { flex: "1 0 auto" } }}
                  onChange={(_, value: string | null) => {
                    if (value) {
                      setProfile(value);
                      setSelected(0);
                    }
                  }}
                  aria-label="Profil plánu"
                >
                  {PROFILES.map((p) => (
                    <ToggleButton key={p.key} value={p.key}>
                      {p.label}
                    </ToggleButton>
                  ))}
                </ToggleButtonGroup>
                {ranking.map((entry, i) => {
                  const opt = result.options.find(
                    (o) => o.scenario_index === entry.scenario_index && o.route_index === entry.route_index,
                  )!;
                  const p = opt.plans[profile];
                  return (
                    <Card key={`${entry.scenario_index}-${entry.route_index}`} variant={i === selected ? "elevation" : "outlined"}
                      sx={i === selected ? { outline: 2, outlineColor: "primary.main" } : undefined}>
                      <CardActionArea onClick={() => setSelected(i)} aria-pressed={i === selected}>
                        <CardContent>
                          <Stack direction="row" spacing={1} sx={{ alignItems: "center", flexWrap: "wrap", mb: 1 }}>
                            <Typography variant="h6" sx={{ flexGrow: 1 }}>
                              {i === 0 && p.feasible ? "Nejlepší · " : ""}
                              {time(opt.departure_at)}
                            </Typography>
                            {opt.labels.includes("DEFAULT_ROUTE_ALTERNATE") && <Chip size="small" label="Alternativa" />}
                            {!p.feasible && <Chip size="small" color="error" label="Nelze" />}
                          </Stack>
                          {p.feasible ? (
                            <Typography>
                              {p.total_min != null
                                ? minutes(p.total_min)
                                : `${minutes(p.drive_min + p.detour_min + p.wait_min)} + nabíjení`}{" "}
                              · {opt.distance_km} km · {p.stops.length} zastávk
                              {p.stops.length === 1 ? "a" : "y"} · příjezd s {Math.round(p.arrival_soc_pct)} %
                            </Typography>
                          ) : (
                            <Typography color="error">{p.reason}</Typography>
                          )}
                          {p.feasible && (
                            <Typography color="text.secondary">
                              {p.stops.length ? money(p.cost, result.currency) : "Bez nabíjení"}
                              {p.stops.length > 0 && !p.cost_complete ? " (cena neúplná)" : ""}
                              {i > 0 && entry.delta_min != null ? ` · ${signedMinutes(entry.delta_min)}` : ""}
                              {i > 0 && entry.delta_cost != null ? ` · ${Number(entry.delta_cost) >= 0 ? "+" : ""}${money(entry.delta_cost, result.currency)}` : ""}
                            </Typography>
                          )}
                        </CardContent>
                      </CardActionArea>
                    </Card>
                  );
                })}
                {chosenPlan && chosenPlan.feasible && (
                  <Card>
                    <CardContent>
                      <Typography variant="h6" gutterBottom>
                        Detail plánu
                      </Typography>
                      <Stack spacing={1.5}>
                        {chosenPlan.stops.map((s, i) => (
                          <Box key={s.station_id}>
                            <Typography sx={{ fontWeight: 600 }}>
                              {i + 1}. {s.name}
                            </Typography>
                            <Typography variant="body2" color="text.secondary">
                              {s.operator ?? "Neznámý provozovatel"} · {Math.round(s.max_power_kw)} kW · {time(s.eta)}
                            </Typography>
                            <Typography variant="body2">
                              {Math.round(s.arrive_soc_pct)} → {Math.round(s.depart_soc_pct)} % · {s.energy_kwh} kWh ·{" "}
                              {s.charge_min == null ? "doba nabíjení neznámá" : minutes(s.charge_min)} ·{" "}
                              {s.cost != null ? `${money(s.cost, result.currency)} (${s.card_label})` : "cena neznámá"}
                            </Typography>
                            <Typography variant="body2" color="text.secondary">
                              {s.reliability_confidence > 0
                                ? `Spolehlivost podle hlášení a nabíjení rodiny asi ${pct(s.success_probability)}`
                                : "Spolehlivost: zatím bez hlášení a nabíjení rodiny"}
                              {s.free_probability > 0.1 ? ` · možná zdarma (asi ${pct(s.free_probability)}, bez záruky)` : ""}
                            </Typography>
                            <StationReport stationId={s.station_id} status={s.status} />
                          </Box>
                        ))}
                        <Box component="ul" sx={{ m: 0, pl: 2.5 }}>
                          {chosenPlan.reasons.map((r) => (
                            <Typography component="li" variant="body2" key={r}>
                              {r}
                            </Typography>
                          ))}
                        </Box>
                        <Button variant="contained" disabled={busy || !planBody} onClick={() => void startTrip()}>
                          Spustit cestu
                        </Button>
                        <Typography variant="caption" color="text.secondary">
                          Data stanic: Open Charge Map (CC BY 4.0).
                        </Typography>
                      </Stack>
                    </CardContent>
                  </Card>
                )}
              </>
            )}
          </Stack>
        </Grid>
      </Grid>
    </>
  );
}
