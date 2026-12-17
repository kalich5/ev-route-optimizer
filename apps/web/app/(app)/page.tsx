"use client";

import Card from "@mui/material/Card";
import CardContent from "@mui/material/CardContent";
import Grid from "@mui/material/Grid";
import Typography from "@mui/material/Typography";

import { useCurrentUser } from "@/components/AppShell";

export default function Home() {
  const user = useCurrentUser();
  return (
    <>
      <Typography variant="h4" component="h1" gutterBottom>
        Ahoj, {user.display_name}
      </Typography>
      {/* Map + planning panel split on wide screens; stacked on phones and iPad portrait. */}
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, lg: 8, wide: 9 }}>
          <Card sx={{ minHeight: { xs: 220, lg: "calc(100dvh - 160px)" } }}>
            <CardContent>
              <Typography variant="h6">Mapa</Typography>
              <Typography color="text.secondary">Přijde s plánováním trasy.</Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid size={{ xs: 12, lg: 4, wide: 3 }}>
          <Card>
            <CardContent>
              <Typography variant="h6">Plánování trasy</Typography>
              <Typography color="text.secondary">Přijde ve fázi 09.</Typography>
            </CardContent>
          </Card>
        </Grid>
      </Grid>
    </>
  );
}
