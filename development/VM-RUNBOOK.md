# První spuštění na VM (runbook)

Postup krok za krokem podle `specs/DEPLOYMENT.md`. Každý krok končí kontrolou; další krok až když kontrola projde. Integrace se zapínají po jedné, aby bylo vidět, která případně selže.

Hodnoty v `<...>` doplň sám. Hesla generuj `openssl rand -hex 32` (jdou do URL databáze a `.env` se načítá shellem). Hesla a klíče patří jen do `docker/.env` na VM (chmod 600), nikdy do Gitu, chatu ani issue.

## 1. VM v Proxmoxu

- Debian 12/13 nebo Ubuntu LTS, minimální instalace, 4 vCPU / 8 GB RAM.
- Disk 1 ~32 GB (OS), disk 2 ~100 GB (data). CPU type `host`, VirtIO SCSI + net, QEMU guest agent, `Start at boot`.
- Statická IP nebo DHCP rezervace v LAN.

Na VM (jako uživatel se sudo):

```bash
sudo apt update && sudo apt install -y qemu-guest-agent unattended-upgrades ufw git jq
sudo systemctl enable --now qemu-guest-agent

# datový disk 2 (zkontroluj název přes lsblk; mkfs smaže obsah disku!)
lsblk
sudo mkfs.ext4 -L ev-data /dev/<disk2>
sudo mkdir -p /srv/ev-data
echo 'LABEL=ev-data /srv/ev-data ext4 defaults,nofail 0 2' | sudo tee -a /etc/fstab
sudo mount -a && df -h /srv/ev-data
sudo install -d -m 700 -o "$USER" -g "$USER" /srv/ev-data/backups   # zálohy běží pod tvým uživatelem

# firewall: příchozí jen SSH z LAN
sudo ufw default deny incoming
sudo ufw allow from <LAN rozsah, např. 192.168.1.0/24> to any port 22 proto tcp
sudo ufw enable
```

SSH: přihlášení jen klíčem (`PasswordAuthentication no`, `PermitRootLogin no` v `/etc/ssh/sshd_config`, pak `sudo systemctl reload ssh`). Nejdřív ověř přihlášení klíčem v druhém okně.

Docker Engine + compose plugin podle oficiálního návodu pro tvoji distribuci (docs.docker.com/engine/install), pak:

```bash
sudo usermod -aG docker $USER   # odhlásit a znovu přihlásit
docker compose version
```

**Kontrola:** `df -h /srv/ev-data` ukazuje disk 2, `sudo ufw status` jen port 22 z LAN, `docker compose version` funguje.

Pozor: porty publikované Dockerem obchází ufw. Proto produkční compose žádné porty nepublikuje a vývojový je váže jen na `127.0.0.1`.

## 2. Repozitář a `.env`

```bash
sudo mkdir -p /opt/ev-route-optimizer && sudo chown $USER: /opt/ev-route-optimizer
git clone https://github.com/kalich5/ev-route-optimizer.git /opt/ev-route-optimizer
cd /opt/ev-route-optimizer
cp .env.example docker/.env && chmod 600 docker/.env
openssl rand -hex 32      # heslo pro POSTGRES_PASSWORD (hex: bez znaků, které vadí v URL a shellu)
nano docker/.env
```

Pro první start vyplň jen:

- `POSTGRES_PASSWORD` = vygenerované heslo
- `EV_DATA_DIR=/srv/ev-data`
- `APP_ORIGIN=http://localhost:3000` (zatím přístup přes SSH tunel, krok 3)

Všechny integrace (`TESLAMATE_*`, `GOOGLE_ROUTES_API_KEY`, `OCM_API_KEY`, `ANDROID_*`, `CLOUDFLARE_TUNNEL_TOKEN`) nech zatím prázdné.

## 3. První start bez integrací

Vývojový overlay publikuje porty jen na `127.0.0.1` VM a vypíná `Secure` cookie (http přes tunel):

```bash
docker compose -f docker/compose.yml -f docker/compose.dev.yml up -d --build
docker compose -f docker/compose.yml ps
docker compose -f docker/compose.yml logs ev-migrate   # migrace až po 0010
curl -s localhost:8000/health
```

První admin (heslo se zadá interaktivně, min. 12 znaků):

```bash
docker compose -f docker/compose.yml exec ev-api python -m ev_api.cli create-admin --email <tvůj e-mail> --name "<jméno>"
```

Auto zatím nemá formulář v aplikaci; založ ho přes API přímo na VM (bez hlavičky `Origin`, takže projde CSRF kontrolou):

```bash
read -rsp "Heslo: " PW; echo
jq -n --arg e '<tvůj e-mail>' --arg p "$PW" '{email: $e, password: $p}' \
  | curl -sf -c ~/.ev-cookies -H 'Content-Type: application/json' -d @- localhost:8000/auth/login; unset PW
curl -sf -b ~/.ev-cookies -H 'Content-Type: application/json' localhost:8000/vehicles \
  -d '{"name": "<jméno auta>", "make": "Tesla", "model": "<model>", "usable_battery_kwh": <kWh, např. 75.0>}'
```

Odpověď obsahuje `id` auta (pro krok 5). `~/.ev-cookies` je přihlášená relace: po nastavení smaž (`rm ~/.ev-cookies`).

Z počítače v LAN: `ssh -L 3000:localhost:3000 <uživatel>@<IP VM>`, pak v prohlížeči `http://localhost:3000` a přihlásit se.

**Kontrola:** `ev-migrate` skončil s kódem 0, `ev-api` je `healthy`, přihlášení funguje, auto je vidět v `/routes`, `ev-worker` loguje „worker idle“.

## 4. Testy API na PostgreSQL (jednou)

Testy dosud běžely jen na SQLite. Spustí se proti dočasné databázi ve stejném Postgresu (migrace nahoru i dolů):

```bash
cd /opt/ev-route-optimizer
set -a; . docker/.env; set +a
docker compose -f docker/compose.yml exec postgres createdb -U "$POSTGRES_USER" ev_test
docker run --rm --network ev-route-optimizer_default \
  -v "$PWD/apps/api:/src:ro" -w /src -e UV_PROJECT_ENVIRONMENT=/tmp/venv \
  -e TEST_DATABASE_URL="postgresql+psycopg://$POSTGRES_USER:$POSTGRES_PASSWORD@postgres:5432/ev_test" \
  ghcr.io/astral-sh/uv:python3.13-bookworm-slim uv run --frozen pytest -q
docker compose -f docker/compose.yml exec postgres dropdb -U "$POSTGRES_USER" ev_test
```

**Kontrola:** všechny testy projdou. Selhání pošli celé (bez hesel); typicky jde o rozdíl SQLite vs. PostgreSQL.

## 5. TeslaMate na Raspberry Pi, jen pro čtení

Na Pi se mění jen tohle. Před změnou si udělej zálohu TeslaMate podle jeho dokumentace.

**PostgreSQL role** (`docker compose exec database psql -U teslamate teslamate` v adresáři TeslaMate):

```sql
CREATE ROLE ev_reader LOGIN PASSWORD '<silné heslo>';
GRANT CONNECT ON DATABASE teslamate TO ev_reader;
GRANT USAGE ON SCHEMA public TO ev_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO ev_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE teslamate IN SCHEMA public GRANT SELECT ON TABLES TO ev_reader;
ALTER ROLE ev_reader SET default_transaction_read_only = on;
```

V compose TeslaMate publikuj Postgres jen na LAN IP Pi: `ports: ["<IP Pi>:5432:5432"]`.

**Mosquitto:** vypnout anonymní přístup, uživatelé `teslamate` (zápis) a `ev_reader` (jen čtení `teslamate/#`). V konfiguraci Mosquitta:

```text
listener 1883
allow_anonymous false
password_file /mosquitto/config/passwd
acl_file /mosquitto/config/acl
```

`acl`:

```text
user teslamate
topic readwrite teslamate/#

user ev_reader
topic read teslamate/#
```

Hesla přes `mosquitto_passwd` v kontejneru; TeslaMate pak potřebuje `MQTT_USERNAME` / `MQTT_PASSWORD`. Port publikuj jen na LAN IP Pi: `ports: ["<IP Pi>:1883:1883"]`.

**Firewall Pi:** Docker obchází ufw, proto pravidla do řetězce `DOCKER-USER` (trvale přes `iptables-persistent` nebo ekvivalent):

```bash
sudo iptables -I DOCKER-USER -i <LAN rozhraní Pi, např. eth0> -p tcp -m multiport --dports 1883,5432 ! -s <IP EV VM> -j DROP
```

Bez `-i` by pravidlo zahodilo i provoz mezi kontejnery TeslaMate (teslamate → database / mosquitto). Po přidání ověř, že TeslaMate dál loguje a Grafana se načte.

**Kontrola z EV VM:**

```bash
docker run --rm postgres:17 psql "postgresql://ev_reader:<heslo>@<IP Pi>:5432/teslamate" -c "select count(*) from drives"
docker run --rm postgres:17 psql "postgresql://ev_reader:<heslo>@<IP Pi>:5432/teslamate" -c "create table x(i int)"   # musí selhat (read-only)
docker run --rm eclipse-mosquitto mosquitto_sub -h <IP Pi> -u ev_reader -P '<heslo>' -t 'teslamate/#' -C 3 -v
```

Z jiného stroje v LAN se na 5432 / 1883 nesmíš připojit.

Pak do `docker/.env` na VM:

```text
TESLAMATE_DB_URL=postgresql+psycopg://ev_reader:<heslo>@<IP Pi>:5432/teslamate
TESLAMATE_MQTT_HOST=<IP Pi>
TESLAMATE_MQTT_USERNAME=ev_reader
TESLAMATE_MQTT_PASSWORD=<heslo>
```

```bash
docker compose -f docker/compose.yml -f docker/compose.dev.yml up -d ev-worker
docker compose -f docker/compose.yml logs -f ev-worker
```

Propoj auto s TeslaMate `car_id` (v TeslaMate obvykle 1; přihlášení jako v kroku 3):

```bash
curl -sf -b ~/.ev-cookies -X PUT -H 'Content-Type: application/json' \
  localhost:8000/vehicles/<id auta>/teslamate-link -d '{"car_id": 1}'
```

Import pak jede po dávkách každou hodinu; první velký import pusť ideálně v noci.

**Kontrola:** log `TeslaMate import: ...` s jízdami a nabíjením, `Refit ...: N trips, MAE ... Wh/km`; na úvodní stránce živý stav auta; spotřebu porovnej s dashboardem TeslaMate.

## 6. Open Charge Map

Klíč si zaregistruj sám na openchargemap.org (aplikace, ne osobní údaje do User-Agentu). Do `.env`: `OCM_API_KEY=<klíč>`, `OCM_COUNTRIES=CZ` (později `CZ,AT,DE`), restart `ev-worker`.

**Kontrola:** log `Station sync CZ: ...` (první průchod pár minut), v aplikaci stanice na mapě s atribucí OCM.

## 7. Google Routes

V Google Cloud console (dělá vlastník účtu): projekt, zapnout Routes API, klíč omezit jen na Routes API a na veřejnou IP domácnosti, denní kvóta Compute Routes a rozpočtové upozornění. Do `.env`: `GOOGLE_ROUTES_API_KEY=<klíč>`, restart `ev-api`.

**Kontrola:** v `/routes` naplánovat krátkou trasu; v Google Cloud console vidět 1 požadavek na odjezd.

## 8. Veřejný přístup přes Cloudflare

1. Cloudflare Zero Trust: vytvořit tunel, public hostname `<hostname>` → `http://ev-web:3000`, token do `CLOUDFLARE_TUNNEL_TOKEN`.
2. Cloudflare Access: aplikace na `<hostname>`, allowlist e-mailů rodiny.
3. V `.env` `APP_ORIGIN=https://<hostname>`.
4. Přepnout z vývojového overlaye na produkční:

```bash
docker compose -f docker/compose.yml -f docker/compose.dev.yml down
docker compose -f docker/compose.yml -f docker/compose.prod.yml up -d --build
```

**Kontrola:** `https://<hostname>` nejdřív chce Cloudflare Access, pak login aplikace; z mobilních dat funguje, na routeru žádný port forward. Na iPhonu „Přidat na plochu“ a vyzkoušet aktivní cestu.

## 9. Zálohy

```bash
chmod +x scripts/backup-db.sh
scripts/backup-db.sh                  # ruční první běh
crontab -e                            # 30 2 * * * /opt/ev-route-optimizer/scripts/backup-db.sh >> /srv/ev-data/backups/backup.log 2>&1
```

Kopie mimo VM (NAS / offsite) podle tvého úložiště, např. noční `rsync` adresáře `/srv/ev-data/backups/`. Šifrovaně zálohuj i `docker/.env`. V Proxmoxu noční `vzdump` celé VM.

Obnovu vyzkoušej aspoň jednou, do dočasné databáze:

```bash
cd /opt/ev-route-optimizer && set -a; . docker/.env; set +a
docker compose -f docker/compose.yml exec postgres createdb -U "$POSTGRES_USER" ev_restore
docker compose -f docker/compose.yml exec -T postgres pg_restore -U "$POSTGRES_USER" -d ev_restore < /srv/ev-data/backups/<soubor>.dump
docker compose -f docker/compose.yml exec postgres psql -U "$POSTGRES_USER" ev_restore -c "select count(*) from users"
docker compose -f docker/compose.yml exec postgres dropdb -U "$POSTGRES_USER" ev_restore
```

## Aktualizace

```bash
cd /opt/ev-route-optimizer && git pull
docker compose -f docker/compose.yml -f docker/compose.prod.yml up -d --build
```

Rollback: `git checkout <předchozí commit>` a stejný příkaz. Před aktualizací s novou migrací pusť `scripts/backup-db.sh`.
