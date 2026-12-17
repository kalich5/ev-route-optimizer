"""Station reliability and free-charging probability from family reports (pure).

Beta-smoothed: no reports gives the prior, one report never gives 100 %. Newer reports weigh more
(half-life). Free charging is only ever a probability, never a price.

Family DC sessions from TeslaMate count as anonymous successes (inferred): one-sided, since a
failed attempt leaves no session. They add to the success estimate only, never to free charging,
report counts or report times.
"""

from dataclasses import dataclass
from datetime import datetime

from ev_api.modules.stations.records import ObservationKind as K

PRIOR_OK, PRIOR_FAIL = 4.5, 0.5  # a public DC charger works ~90 % of the time; strength 5 reports
PRIOR_FAIL_P = PRIOR_FAIL / (PRIOR_OK + PRIOR_FAIL)
PRIOR_FREE, PRIOR_FREE_STRENGTH = 0.5, 5.0  # ~10 % of sessions free
HALF_LIFE_DAYS = 180.0
SUCCESS = {K.WORKS, K.UNKNOWN_BUT_WORKS, K.FREE}  # a free charge did charge
FAILURE = {K.FAILED, K.OFFLINE}


@dataclass(frozen=True)
class Reliability:
    success_probability: float
    free_probability: float
    confidence: float  # 0..1, how much the reports (not the prior) decide
    reports: int
    successful: int
    failed: int
    free: int
    price_incorrect: int
    inferred_successes: int  # family DC sessions from TeslaMate matched to the station
    last_report_at: datetime | None
    last_incident_at: datetime | None  # latest failed / offline report


def excess_fail_p(success_probability: float) -> float:
    """Failure probability above the prior: stations nobody reported score as before."""
    # shortcut: good reports only bring a station back to neutral, never ahead of unknown ones.
    return max(0.0, (1 - success_probability) - PRIOR_FAIL_P)


def _weight(at: datetime, now: datetime) -> float:
    return float(0.5 ** (max(0.0, (now - at).total_seconds()) / 86400 / HALF_LIFE_DAYS))


def reliability(
    reports: list[tuple[K, datetime]], now: datetime, inferred: list[datetime] | None = None
) -> Reliability:
    ok = fail = free = 0.0
    for kind, at in reports:
        w = _weight(at, now)
        ok += w * (kind in SUCCESS)
        fail += w * (kind in FAILURE)
        free += w * (kind == K.FREE)
    free_base = ok  # free share is judged on reported successes only
    ok += sum(_weight(at, now) for at in inferred or [])
    n = ok + fail
    incidents = [at for kind, at in reports if kind in FAILURE]
    return Reliability(
        success_probability=round((PRIOR_OK + ok) / (PRIOR_OK + PRIOR_FAIL + n), 3),
        free_probability=round((PRIOR_FREE + free) / (PRIOR_FREE_STRENGTH + free_base), 3),
        confidence=round(n / (n + PRIOR_OK + PRIOR_FAIL), 3),
        reports=len(reports),
        successful=sum(k in SUCCESS for k, _ in reports),
        failed=sum(k in FAILURE for k, _ in reports),
        free=sum(k == K.FREE for k, _ in reports),
        price_incorrect=sum(k == K.PRICE_INCORRECT for k, _ in reports),
        inferred_successes=len(inferred or []),
        last_report_at=max((at for _, at in reports), default=None),
        last_incident_at=max(incidents, default=None),
    )
