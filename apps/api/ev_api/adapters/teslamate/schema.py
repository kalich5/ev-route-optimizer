"""The subset of TeslaMate's PostgreSQL schema this adapter reads (verified against
teslamate-org/teslamate elixir/lib/teslamate/log/*.ex). Separate MetaData: these tables are
never created or migrated by this application. TeslaMate timestamps are UTC stored without
time zone.
"""

from sqlalchemy import Column, DateTime, Float, Integer, MetaData, Numeric, Table

metadata = MetaData()

positions = Table(
    "positions",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("battery_level", Integer),
    Column("latitude", Numeric),
    Column("longitude", Numeric),
)

drives = Table(
    "drives",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("car_id", Integer),
    Column("start_date", DateTime),
    Column("end_date", DateTime),
    Column("start_km", Float),
    Column("end_km", Float),
    Column("distance", Float),
    Column("duration_min", Integer),
    Column("start_rated_range_km", Numeric),
    Column("end_rated_range_km", Numeric),
    Column("outside_temp_avg", Numeric),
    Column("inside_temp_avg", Numeric),
    Column("speed_max", Integer),
    Column("ascent", Integer),
    Column("descent", Integer),
    Column("start_position_id", Integer),
    Column("end_position_id", Integer),
)

charging_processes = Table(
    "charging_processes",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("car_id", Integer),
    Column("start_date", DateTime),
    Column("end_date", DateTime),
    Column("charge_energy_added", Numeric),
    Column("charge_energy_used", Numeric),
    Column("start_battery_level", Integer),
    Column("end_battery_level", Integer),
    Column("duration_min", Integer),
    Column("outside_temp_avg", Numeric),
    Column("position_id", Integer),
)
