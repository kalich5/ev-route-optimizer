import CloudOffIcon from "@mui/icons-material/CloudOff";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Typography from "@mui/material/Typography";

// Precached by public/sw.js and served when a navigation fails offline. Must stay data-free.
export default function OfflinePage() {
  return (
    <Box sx={{ minHeight: "100dvh", display: "grid", placeItems: "center", p: 3, textAlign: "center" }}>
      <Box>
        <CloudOffIcon sx={{ fontSize: 48 }} color="disabled" />
        <Typography variant="h5" component="h1" gutterBottom>
          Jste offline
        </Typography>
        <Typography color="text.secondary" gutterBottom>
          Až bude připojení zpět, pokračujte.
        </Typography>
        {/* Plain <a>: a full navigation re-checks the network through the service worker. */}
        <Button variant="contained" href="/" sx={{ mt: 2 }}>
          Zkusit znovu
        </Button>
      </Box>
    </Box>
  );
}
