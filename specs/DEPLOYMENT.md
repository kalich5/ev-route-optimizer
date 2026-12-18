# Deployment — domácí server, samostatná VM

## Výchozí stav

- Domácí server s Proxmox VE (potvrzeno).
- TeslaMate běží na samostatném Raspberry Pi mimo server (potvrzeno) a zůstává beze změny kromě zpřístupnění read-only rozhraní.

## Předpoklady

Ověřit před Phase 00; při změně upravit tento dokument a ADR-005.

- Server je v LAN za NAT, bez veřejně otevřených portů.
- Existuje úložiště mimo VM pro zálohy (NAS / jiný disk / offsite).

## Topologie

```text
Internet
  ↓
Cloudflare (DNS, TLS, Access)
  ↓  outbound tunel, žádný port forward na routeru
┌──────────────────── Proxmox VE server ───────────────────┐
│                                                          │
│  VM ev-optimizer (LAN IP, statická / DHCP rezervace)     │
│  ┌──────────── docker compose: ev-route-optimizer ─────┐ │
│  │ cloudflared → ev-web (Next.js :3000)                │ │
│  │                 ↓ interní síť                       │ │
│  │               ev-api (FastAPI)                      │ │
│  │               ev-worker (scheduler + collectory)    │ │
│  │               postgres (PostGIS)   redis            │ │
│  └─────────────────────────────────────────────────────┘ │
│  (později: VM android-emulator, Phase 13)                │
└────────│─────────────────────────────────────────────────┘
         │ domácí LAN
         │ MQTT 1883 (subscribe teslamate/#)
         │ PostgreSQL 5432 (read-only role)
         ↓
┌──────── Raspberry Pi (TeslaMate, samostatný compose) ────┐
│ teslamate, postgres, mosquitto, grafana                  │
└──────────────────────────────────────────────────────────┘
```

## EV VM

| Položka | Hodnota |
|---|---|
| OS | Debian 12/13 nebo Ubuntu LTS, minimální instalace |
| Runtime | Docker Engine + compose plugin, jeden compose projekt v `/opt/ev-route-optimizer` |
| vCPU / RAM | 4 / 8 GB na start |
| Disk 1 | ~32 GB — OS, Docker image |
| Disk 2 | ~100 GB (rozšiřitelný do 300 GB) — data, mount `/srv/ev-data` (Postgres, Redis, lokální dumpy před odesláním) |
| Síť | statická IP / DHCP rezervace v LAN |
| Proxmox | CPU type `host`, VirtIO SCSI/net, QEMU guest agent, `Start at boot` |
| Restart | VM autostart v Proxmoxu, služby `restart: unless-stopped` + healthchecky |

Druhý datový disk: OS lze přeinstalovat bez dotyku dat a disk lze zvětšit samostatně.

## Služby v compose

| Služba | Role | Publikovaný port |
|---|---|---|
| `cloudflared` | tunel `<veřejný hostname>` → `ev-web:3000` | žádný |
| `ev-web` | Next.js PWA; `/api/*` proxuje na `ev-api` | žádný |
| `ev-api` | FastAPI, auth, REST | žádný |
| `ev-migrate` | jednorázově spustí migrace před startem `ev-api` | žádný |
| `ev-worker` | stejný image jako API, role worker: scheduler, collectory, TeslaMate import, MQTT subscriber | žádný |
| `postgres` | PostgreSQL + PostGIS, data na disku 2 | žádný |
| `redis` | fronta/cache | žádný |

Běží `postgres`, `ev-migrate`, `ev-api`, `ev-worker` (od Phase 04), `ev-web` (+ `cloudflared` v prod); `redis` přibude, až živá data potřebuje víc procesů.

Zjednodušení oproti seznamu v MASTER §11: optimizer, price-collector a station-collector nejsou samostatné kontejnery, ale moduly/úlohy v `ev-api` / `ev-worker`. Samostatný kontejner až když to vynutí zátěž nebo izolace selhání (např. problémový provider).

## Integrace s TeslaMate přes LAN

TeslaMate je na jiném fyzickém stroji, integrace jde přes LAN IP/hostname z `.env`. Raspberry Pi potřebuje statickou IP / DHCP rezervaci.

Na straně TeslaMate / Raspberry Pi (jediné povolené změny):
- Mosquitto: publikovat 1883 do LAN, vypnout anonymní přístup, uživatel `ev_reader` s ACL `read teslamate/#`.
- PostgreSQL: publikovat 5432 do LAN, role `ev_reader` jen `CONNECT` + `SELECT`, `pg_hba.conf` povolí jen IP EV VM.
- Firewall na Raspberry Pi: 1883 a 5432 povolit pouze z IP EV VM.

Ohled na výkon Raspberry Pi:
- Historický import je inkrementální (podle posledního importovaného ID/času), ne opakované full scany.
- První velký import a pravidelné dávky běží mimo jízdu/nabíjení (např. v noci), s limitem velikosti dávky.
- Live data jen z MQTT, žádné pollování Postgresu.

Na straně EV:
- `TESLAMATE_DB_URL` (role `ev_reader`), `TESLAMATE_MQTT_HOST` / `_USERNAME` / `_PASSWORD` jen v `.env` (chmod 600), nikdy v Gitu. Prázdné = integrace vypnutá, `ev-worker` jen čeká.
- Připojení k PostgreSQL je navíc vynucené read-only (`default_transaction_read_only=on`, `statement_timeout`).
- Import: po dávkách (200 záznamů), každou hodinu; jízda/nabíjení se importuje až po skončení.
- Výpadek TeslaMate = stale data + varování (MASTER §3); worker se reconnectuje s backoffem.

Izolace selhání je na úrovni fyzických strojů: restart/upgrade Proxmoxu nezastaví TeslaMate a naopak.

## Google Routes API

- Klíč `GOOGLE_ROUTES_API_KEY` jen v `.env` (chmod 600); dostává ho pouze `ev-api`. Prázdný = plánování tras vrací 503, zbytek aplikace běží.
- V Google Cloud console (dělá vlastník účtu): omezit klíč jen na Routes API a na veřejnou IP domácnosti; nastavit denní kvótu na Compute Routes a rozpočtové upozornění.
- Cena: každý odjezd ve scénáři = 1 požadavek SKU Pro (`TRAFFIC_AWARE`), alternativní trasy v něm jsou zdarma; měsíčně 5 000 požadavků Pro zdarma. API omezuje na 6 odjezdů na požadavek a výsledky cachuje (10 min pro blízký odjezd, 6 h pro vzdálený).
- Výpadek / vyčerpaná kvóta: vrátí se prošlý výsledek z cache s příznakem `stale`, jinak 503.

## Data o nabíjecích stanicích

- `OCM_API_KEY` (Open Charge Map, zdarma po registraci aplikace) a `OCM_COUNTRIES` jen v `.env`; dostává je pouze `ev-worker`, `ev-api` poskytovatele nikdy nevolá.
- Worker jednou denně projde zadané země po stránkách (200 stanic, 2 s pauza), dle fair-use pravidel OCM. Výpadek OCM neovlivní import z TeslaMate.
- Data OCM jsou CC BY 4.0, importovaná data patří původnímu poskytovateli: UI musí zobrazit `data_provider` a licenci.

## Bezpečnost

- Žádný port forward na routeru; veřejný vstup jen přes Cloudflare Tunnel.
- Cloudflare Access s allowlistem e-mailů rodiny jako vrstva před aplikačním loginem.
- Firewall VM (ufw/nftables): příchozí jen SSH z LAN (příp. VPN), vše ostatní zakázáno.
- SSH jen klíčem, bez root loginu; `unattended-upgrades` pro bezpečnostní aktualizace OS.
- Postgres a Redis nejsou publikované mimo Docker síť.

## Zálohy

- Proxmox: noční `vzdump` záloha celé VM (snapshot mode) na úložiště mimo systémový disk serveru, ideálně Proxmox Backup Server / NAS.
- Snapshot běžícího Postgresu je jen crash-consistent → navíc noční `pg_dump` (custom format, `scripts/backup-db.sh`) zkopírovaný mimo VM, retence např. 7 denních / 4 týdenní / 6 měsíčních.
- Obnovu z `pg_dump` vyzkoušet alespoň jednou před ostrým provozem.
- Zálohuje se i `.env` (šifrovaně, mimo Git).
- Zálohy TeslaMate na Raspberry Pi nejsou součástí tohoto projektu; EV si stejně drží vlastní normalizovanou kopii dat.

## Deploy a aktualizace

První spuštění krok za krokem: `development/VM-RUNBOOK.md`.


- CI (GitHub Actions) ověří build imagí a migrace na PostGIS; image do registry nenahrává.
- Na VM: `git pull` → `docker compose up -d --build`; image se staví přímo na VM, `ev-migrate` proběhne před `ev-api`.
- Rollback = `git checkout <předchozí commit>` + `docker compose up -d --build`; migrace musí být zpětně kompatibilní alespoň o jednu verzi.
- Registry (GHCR) lze doplnit později, pokud bude build na VM pomalý.

## Provoz

- Logy: Docker `local`/`journald` driver s rotací.
- Healthcheck endpoint `ev-api` + externí uptime check přes veřejnou URL.
- Disk 2 sledovat (retence dat dle MASTER §11).

## Mimo rozsah této VM

- Android emulátor / ARTEMIS (Phase 13) potřebuje KVM → později samostatná Proxmox VM s CPU type `host` a zapnutou nested virtualizací. Nedimenzovat EV VM pro něj.
