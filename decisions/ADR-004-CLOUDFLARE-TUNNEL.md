# ADR-004 — Cloudflare Tunnel

Decision: expose the web application through Cloudflare Tunnel.

Target:
`https://ev.example.com` (placeholder; real hostname lives only in deployment config)

Reason: avoid unnecessary public backend ports and centralize access/security controls.
