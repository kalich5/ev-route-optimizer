"use client";

import Button from "@mui/material/Button";
import Card from "@mui/material/Card";
import CardContent from "@mui/material/CardContent";
import Stack from "@mui/material/Stack";
import { useColorScheme } from "@mui/material/styles";
import ToggleButton from "@mui/material/ToggleButton";
import ToggleButtonGroup from "@mui/material/ToggleButtonGroup";
import Typography from "@mui/material/Typography";
import { useRouter } from "next/navigation";

import { useCurrentUser } from "@/components/AppShell";
import { api } from "@/lib/api";

type Mode = "light" | "dark" | "system";

const ROLE_LABEL: Record<string, string> = {
  ADMIN: "Administrátor",
  FAMILY_MEMBER: "Člen rodiny",
  USER: "Uživatel",
};

export default function ProfilePage() {
  const user = useCurrentUser();
  const router = useRouter();
  const { mode, setMode } = useColorScheme();

  async function logout() {
    await api<void>("/auth/logout", { method: "POST" }).catch(() => undefined);
    router.replace("/login");
  }

  return (
    <Stack spacing={2} sx={{ maxWidth: 640 }}>
      <Typography variant="h4" component="h1">
        Profil
      </Typography>
      <Card>
        <CardContent>
          <Typography variant="h6">{user.display_name}</Typography>
          <Typography color="text.secondary">{user.email}</Typography>
          <Typography color="text.secondary">{ROLE_LABEL[user.role] ?? user.role}</Typography>
        </CardContent>
      </Card>
      <Card>
        <CardContent>
          <Typography variant="h6" gutterBottom id="theme-label">
            Vzhled
          </Typography>
          {/* mode is undefined until hydrated; render nothing selected rather than a wrong value. */}
          <ToggleButtonGroup
            exclusive
            fullWidth
            value={mode ?? null}
            onChange={(_, value: Mode | null) => value && setMode(value)}
            aria-labelledby="theme-label"
          >
            <ToggleButton value="light">Světlý</ToggleButton>
            <ToggleButton value="dark">Tmavý</ToggleButton>
            <ToggleButton value="system">Auto</ToggleButton>
          </ToggleButtonGroup>
        </CardContent>
      </Card>
      <Button variant="outlined" color="error" onClick={logout}>
        Odhlásit se
      </Button>
    </Stack>
  );
}
