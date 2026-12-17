"""Background worker: TeslaMate live state and import, station sync, Android worker poll.

Run: python -m ev_api.worker. With nothing configured it logs and idles, so the
container can stay up in deployments without TeslaMate or a station source.
"""

import logging
import re
import socket
import time

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

from ev_api.adapters.android_worker.client import AndroidWorkerProvider
from ev_api.adapters.openchargemap.client import OpenChargeMapProvider
from ev_api.adapters.teslamate import mqtt as tm_mqtt
from ev_api.adapters.teslamate.source import SOURCE_SYSTEM, TeslaMateSource, make_engine
from ev_api.db import SessionLocal
from ev_api.modules.stations.service import apply_availability, sync_region
from ev_api.modules.telemetry.importer import run_import
from ev_api.modules.telemetry.live import LiveStateBuffer
from ev_api.modules.telemetry.service import linked_vehicle_ids
from ev_api.modules.vehicle_intel.service import refit
from ev_api.settings import settings

log = logging.getLogger("ev_api.worker")


def _start_mqtt(buffer: LiveStateBuffer) -> mqtt.Client:
    client = mqtt.Client(
        CallbackAPIVersion.VERSION2, client_id=f"ev-route-optimizer-{socket.gethostname()}"
    )
    if settings.teslamate_mqtt_username:
        client.username_pw_set(settings.teslamate_mqtt_username, settings.teslamate_mqtt_password)
    client.reconnect_delay_set(min_delay=1, max_delay=300)

    def on_connect(c: mqtt.Client, _u: object, _f: object, reason: object, _p: object) -> None:
        log.info("MQTT connected (%s), subscribing %s", reason, tm_mqtt.TOPIC_FILTER)
        c.subscribe(tm_mqtt.TOPIC_FILTER)  # retained values arrive right away

    def on_message(_c: mqtt.Client, _u: object, msg: mqtt.MQTTMessage) -> None:
        parsed = tm_mqtt.parse(msg.topic, msg.payload)
        if parsed is not None:
            buffer.update(*parsed)

    def on_connect_fail(_c: mqtt.Client, _u: object) -> None:
        log.warning("MQTT %s unreachable, retrying with backoff", settings.teslamate_mqtt_host)

    client.on_connect = on_connect
    client.on_connect_fail = on_connect_fail
    client.on_message = on_message
    client.connect_async(settings.teslamate_mqtt_host, settings.teslamate_mqtt_port)
    client.loop_start()  # own thread, reconnects with backoff
    return client


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    stations = OpenChargeMapProvider(settings.ocm_api_key) if settings.ocm_api_key else None
    regions = [c.strip().upper() for c in settings.ocm_countries.split(",") if c.strip()]
    if any(not re.fullmatch(r"[A-Z]{2}", r) for r in regions):
        # An empty or odd code could make the provider sweep the whole world.
        raise SystemExit(f"OCM_COUNTRIES must be ISO country codes, got {settings.ocm_countries!r}")
    android = (
        AndroidWorkerProvider(settings.android_worker_url, settings.android_worker_token)
        if settings.android_worker_url
        else None
    )
    if not (settings.teslamate_mqtt_host or settings.teslamate_db_url or stations or android):
        log.info("Nothing configured (TESLAMATE_*, OCM_API_KEY, ANDROID_*); worker idle")
        while True:
            time.sleep(3600)

    buffer = LiveStateBuffer(SOURCE_SYSTEM)
    if settings.teslamate_mqtt_host:
        _start_mqtt(buffer)
    source = (
        TeslaMateSource(make_engine(settings.teslamate_db_url))
        if settings.teslamate_db_url
        else None
    )

    next_import = next_station_sync = next_android = 0.0
    while True:
        try:
            with SessionLocal() as db:
                buffer.flush(db)
                if source is not None and time.monotonic() >= next_import:
                    # Several batches per run, still bounded so the Pi is never hammered.
                    imported = 0
                    for _ in range(25):
                        stats = run_import(db, source, settings.teslamate_import_batch)
                        log.info("TeslaMate import: %s", stats)
                        imported += stats.trips + stats.charges
                        if not (stats.trips or stats.charges or stats.skipped_stuck):
                            break
                    if imported:
                        # shortcut: refits every linked vehicle; scope to changed ones if slow.
                        # shortcut: a failed refit is retried only after the next import with rows.
                        for vehicle_id in linked_vehicle_ids(db):
                            try:
                                snapshot = refit(db, vehicle_id)
                            except Exception:
                                db.rollback()
                                log.exception("Refit of vehicle %s failed", vehicle_id)
                                continue
                            log.info(
                                "Refit %s: %s trips, MAE %s Wh/km",
                                vehicle_id,
                                snapshot.trips_used,
                                snapshot.mae_wh_per_km,
                            )
                    next_import = time.monotonic() + settings.teslamate_import_interval_s
        except Exception:
            # TeslaMate/Pi outage must not kill the worker; retry on the next tick.
            log.exception("Worker tick failed")
            next_import = time.monotonic() + 300
        if stations is not None and time.monotonic() >= next_station_sync:
            # Own try: a station source outage must not affect TeslaMate and vice versa.
            # shortcut: the sweep blocks live flushes for its duration (~1 min for CZ).
            try:
                with SessionLocal() as db:
                    for region in regions:
                        synced = sync_region(
                            db,
                            stations,
                            region,
                            settings.ocm_page_size,
                            settings.ocm_page_pause_s,
                        )
                        log.info("Station sync %s: %s", region, synced)
                next_station_sync = time.monotonic() + settings.station_sync_interval_s
            except Exception:
                log.exception("Station sync failed")
                next_station_sync = time.monotonic() + 3600
        if android is not None and time.monotonic() >= next_android:
            # Own try: the optional Android worker must never affect anything else.
            try:
                with SessionLocal() as db:
                    log.info("Android availability: %s stations", apply_availability(db, android))
            except Exception:
                log.exception("Android worker poll failed")
            next_android = time.monotonic() + settings.android_worker_interval_s
        time.sleep(settings.live_flush_interval_s)


if __name__ == "__main__":
    main()
