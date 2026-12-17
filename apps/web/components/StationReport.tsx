"use client";

import Button from "@mui/material/Button";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import { useState } from "react";

import { ApiError, api, type ObservationKind } from "@/lib/api";

const CHOICES: { label: string; kind: ObservationKind }[] = [
  { label: "Funguje", kind: "WORKS" },
  { label: "Nefunguje", kind: "FAILED" },
  { label: "Mimo provoz", kind: "OFFLINE" },
  { label: "Zdarma", kind: "FREE" },
  { label: "Špatná cena", kind: "PRICE_INCORRECT" },
];

/** One-tap family report for a station; shared with the whole family. */
export default function StationReport({ stationId, status }: { stationId: string; status: string }) {
  const [sent, setSent] = useState<{ label: string; id: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function report(label: string, kind: ObservationKind) {
    setBusy(true);
    setError(null);
    try {
      // "Works" at a station the source cannot see live is the meaningful UNKNOWN case.
      const sentKind = kind === "WORKS" && status === "UNKNOWN" ? "UNKNOWN_BUT_WORKS" : kind;
      const obs = await api<{ id: number }>(`/stations/${stationId}/observations`, {
        method: "POST",
        body: JSON.stringify({ kind: sentKind }),
      });
      setSent({ label, id: obs.id });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Hlášení se nepodařilo uložit.");
    } finally {
      setBusy(false);
    }
  }

  async function undo() {
    if (!sent) return;
    setBusy(true);
    setError(null);
    try {
      await api(`/stations/${stationId}/observations/${sent.id}`, { method: "DELETE" });
      setSent(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Hlášení se nepodařilo vzít zpět.");
    } finally {
      setBusy(false);
    }
  }

  if (sent)
    return (
      <Stack direction="row" useFlexGap sx={{ flexWrap: "wrap", gap: 1, mt: 0.5, alignItems: "center" }}>
        <Typography variant="caption" color="success.main" role="status">
          Nahlášeno: {sent.label}
        </Typography>
        <Button size="small" disabled={busy} onClick={undo}>
          Zpět
        </Button>
        {error && (
          <Typography variant="caption" color="error" role="alert">
            {error}
          </Typography>
        )}
      </Stack>
    );
  return (
    <Stack direction="row" useFlexGap sx={{ flexWrap: "wrap", gap: 0.5, mt: 0.5 }}>
      <Typography variant="caption" color="text.secondary" sx={{ alignSelf: "center", mr: 0.5 }}>
        Nahlásit:
      </Typography>
      {CHOICES.map((c) => (
        <Button key={c.kind} size="small" variant="outlined" disabled={busy} onClick={() => report(c.label, c.kind)}>
          {c.label}
        </Button>
      ))}
      {error && (
        <Typography variant="caption" color="error" role="alert" sx={{ width: "100%" }}>
          {error}
        </Typography>
      )}
    </Stack>
  );
}
