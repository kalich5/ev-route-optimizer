"use client";

import BoltIcon from "@mui/icons-material/Bolt";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Card from "@mui/material/Card";
import CardContent from "@mui/material/CardContent";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ApiError, api, type User } from "@/lib/api";

function message(error: unknown): string {
  if (error instanceof ApiError && error.status === 401) return "Nesprávný e-mail nebo heslo.";
  if (error instanceof ApiError && error.status === 429)
    return "Příliš mnoho pokusů. Zkuste to za 15 minut.";
  return "Přihlášení se nezdařilo. Zkontrolujte připojení.";
}

export default function LoginPage() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    try {
      await api<User>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: form.get("email"), password: form.get("password") }),
      });
      router.replace("/");
    } catch (err) {
      setError(message(err));
      setBusy(false);
    }
  }

  return (
    <Box
      sx={{
        minHeight: "100dvh",
        display: "grid",
        placeItems: "center",
        p: 2,
        pt: "max(16px, env(safe-area-inset-top))",
      }}
    >
      <Card sx={{ width: "100%", maxWidth: 400 }}>
        <CardContent component="form" onSubmit={submit} sx={{ p: 3 }}>
          <Stack spacing={2}>
            <Stack direction="row" spacing={1} sx={{ alignItems: "center" }}>
              <BoltIcon color="primary" />
              <Typography variant="h5" component="h1" sx={{ fontWeight: 700 }}>
                EV Route Optimizer
              </Typography>
            </Stack>
            {error && <Alert severity="error">{error}</Alert>}
            <TextField name="email" type="email" label="E-mail" autoComplete="username" required />
            <TextField
              name="password"
              type="password"
              label="Heslo"
              autoComplete="current-password"
              required
            />
            <Button type="submit" variant="contained" size="large" disabled={busy}>
              Přihlásit se
            </Button>
          </Stack>
        </CardContent>
      </Card>
    </Box>
  );
}
