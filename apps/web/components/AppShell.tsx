"use client";

import BoltIcon from "@mui/icons-material/Bolt";
import EvStationIcon from "@mui/icons-material/EvStation";
import HistoryIcon from "@mui/icons-material/History";
import HomeIcon from "@mui/icons-material/Home";
import PersonIcon from "@mui/icons-material/Person";
import RouteIcon from "@mui/icons-material/Route";
import AppBar from "@mui/material/AppBar";
import BottomNavigation from "@mui/material/BottomNavigation";
import BottomNavigationAction from "@mui/material/BottomNavigationAction";
import Box from "@mui/material/Box";
import Drawer from "@mui/material/Drawer";
import LinearProgress from "@mui/material/LinearProgress";
import List from "@mui/material/List";
import ListItemButton from "@mui/material/ListItemButton";
import ListItemIcon from "@mui/material/ListItemIcon";
import ListItemText from "@mui/material/ListItemText";
import Paper from "@mui/material/Paper";
import Toolbar from "@mui/material/Toolbar";
import Typography from "@mui/material/Typography";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState } from "react";

import { ApiError, api, type User } from "@/lib/api";

const NAV = [
  { href: "/", label: "Přehled", icon: <HomeIcon /> },
  { href: "/routes", label: "Trasy", icon: <RouteIcon /> },
  { href: "/stations", label: "Stanice", icon: <EvStationIcon /> },
  { href: "/history", label: "Historie", icon: <HistoryIcon /> },
  { href: "/profile", label: "Profil", icon: <PersonIcon /> },
] as const;

const RAIL_WIDTH = 88;
const DRAWER_WIDTH = 240;

const UserContext = createContext<User | null>(null);

export function useCurrentUser(): User {
  const user = useContext(UserContext);
  if (!user) throw new Error("useCurrentUser outside AppShell");
  return user;
}

function activeHref(pathname: string): string {
  return NAV.find((item) => item.href !== "/" && pathname.startsWith(item.href))?.href ?? "/";
}

/**
 * Navigation by device class (specs/FRONTEND-DESIGN.md):
 * phones (< md) bottom navigation, iPad portrait (md) navigation rail, >= lg permanent drawer.
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<User | null>(null);

  useEffect(() => {
    // UX guard only; ev-api enforces authentication on every request.
    api<User>("/auth/me")
      .then(setUser)
      .catch((error: unknown) => {
        if (error instanceof ApiError && error.status === 401) router.replace("/login");
        // Network failure: full navigation so the service worker serves the cached offline page
        // (a client-side router push would need the network for the RSC payload).
        // eslint-disable-next-line @next/next/no-location-assign-relative-destination
        else if (error instanceof TypeError) window.location.assign("/offline");
        else console.error(error);
      });
  }, [router]);

  if (!user) return <LinearProgress aria-label="Načítání" />;
  const current = activeHref(pathname);

  return (
    <UserContext.Provider value={user}>
      <Box sx={{ display: "flex", minHeight: "100dvh" }}>
        <Drawer
          variant="permanent"
          sx={{
            display: { xs: "none", md: "block" },
            width: { md: RAIL_WIDTH, lg: DRAWER_WIDTH },
            flexShrink: 0,
            "& .MuiDrawer-paper": {
              width: { md: RAIL_WIDTH, lg: DRAWER_WIDTH },
              boxSizing: "border-box",
              pt: "env(safe-area-inset-top)",
            },
          }}
        >
          <Toolbar sx={{ gap: 1, justifyContent: { md: "center", lg: "flex-start" } }}>
            <BoltIcon color="primary" />
            <Typography variant="subtitle1" sx={{ fontWeight: 700, display: { md: "none", lg: "block" } }}>
              EV Routes
            </Typography>
          </Toolbar>
          <List component="nav" aria-label="Hlavní navigace" sx={{ px: 1 }}>
            {NAV.map((item) => (
              <ListItemButton
                key={item.href}
                component={Link}
                href={item.href}
                selected={current === item.href}
                sx={{
                  borderRadius: 2,
                  mb: 0.5,
                  flexDirection: { md: "column", lg: "row" },
                  py: { md: 1.25, lg: 1 },
                }}
              >
                <ListItemIcon sx={{ minWidth: { md: 0, lg: 40 }, justifyContent: "center" }}>
                  {item.icon}
                </ListItemIcon>
                <ListItemText
                  primary={item.label}
                  slotProps={{
                    primary: { sx: { typography: { md: "caption", lg: "body1" }, textAlign: "center" } },
                  }}
                />
              </ListItemButton>
            ))}
          </List>
        </Drawer>

        <Box sx={{ flexGrow: 1, minWidth: 0, display: "flex", flexDirection: "column" }}>
          <AppBar
            position="sticky"
            color="inherit"
            elevation={0}
            sx={{
              display: { md: "none" },
              borderBottom: 1,
              borderColor: "divider",
              pt: "env(safe-area-inset-top)",
            }}
          >
            <Toolbar sx={{ gap: 1 }}>
              <BoltIcon color="primary" />
              <Typography variant="h6" component="span" sx={{ fontWeight: 700 }}>
                {NAV.find((item) => item.href === current)?.label}
              </Typography>
            </Toolbar>
          </AppBar>
          <Box
            component="main"
            sx={{
              flexGrow: 1,
              p: { xs: 2, md: 3, xl: 4 },
              // Room for the bottom navigation plus the iPhone home indicator.
              pb: { xs: "calc(72px + env(safe-area-inset-bottom))", md: 3 },
            }}
          >
            {children}
          </Box>
        </Box>

        <Paper
          square
          sx={{
            display: { md: "none" },
            position: "fixed",
            left: 0,
            right: 0,
            bottom: 0,
            borderTop: 1,
            borderColor: "divider",
            pb: "env(safe-area-inset-bottom)",
            zIndex: (theme) => theme.zIndex.appBar,
          }}
        >
          <BottomNavigation value={current} showLabels component="nav" aria-label="Hlavní navigace">
            {NAV.map((item) => (
              <BottomNavigationAction
                key={item.href}
                value={item.href}
                label={item.label}
                icon={item.icon}
                component={Link}
                href={item.href}
                sx={{ minWidth: 0 }}
              />
            ))}
          </BottomNavigation>
        </Paper>
      </Box>
    </UserContext.Provider>
  );
}
