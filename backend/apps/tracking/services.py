"""Recepción de posiciones, geocercas, velocidad e historial (ADR-026)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from django.db import connection, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.core.errors import BusinessError
from apps.dispatch.models import AssignmentStatus, Service, ServiceStatus, Trip
from apps.licensing import services as licensing
from apps.tenancy.models import TenantSettings

from .models import Geofence, GeofenceEvent, GeofenceEventKind, GeofenceState, GPSPoint, LatestPosition, SpeedAlert

MAX_BATCH = 500
TRIP_MARGIN = timedelta(minutes=5)
MAX_FUTURE = timedelta(minutes=5)
LOW_ACCURACY_M = 100
EVAL_ACCURACY_M = 50  # geocercas y velocidad ignoran puntos menos precisos
MAX_KMH = 220
EXIT_MARGIN_M = 30
CONFIRMATIONS = 2
GAP = timedelta(minutes=5)
MAX_GEOFENCES = 100
MAX_HISTORY = 10_000
RECENT_S, LATE_S = 90, 300


@dataclass
class Point:
    id: UUID
    service_id: UUID
    lat: float
    lon: float
    accuracy: float
    speed: float | None
    heading: float | None
    captured_at: datetime


class _Bad(Exception):
    pass


def _num(v, lo, hi, *, required=True):
    if v is None and not required:
        return None
    if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v) or not lo <= v <= hi:
        raise _Bad
    return float(v)


def parse_point(raw, now: datetime, oldest: datetime) -> Point:
    """Valida un punto. Lanza _Bad con el código del motivo."""
    if not isinstance(raw, dict):
        raise _Bad("malformed")
    try:
        pid, sid = UUID(str(raw.get("id"))), UUID(str(raw.get("service_id")))
    except ValueError:
        raise _Bad("malformed") from None
    try:
        at = parse_datetime(str(raw.get("captured_at")))
    except ValueError:
        at = None
    if at is None or at.tzinfo is None:
        raise _Bad("invalid_date")
    if at > now + MAX_FUTURE:
        raise _Bad("future_date")
    if at < oldest:
        raise _Bad("too_old")
    try:
        lat, lon = _num(raw.get("lat"), -90, 90), _num(raw.get("lon"), -180, 180)
        acc = _num(raw.get("accuracy"), 0, 100_000)
    except _Bad:
        raise _Bad("invalid_coordinates") from None
    if lat == 0 and lon == 0:
        raise _Bad("invalid_coordinates")
    try:
        speed = _num(raw.get("speed_kmh"), 0, MAX_KMH, required=False)
    except _Bad:
        speed = None  # velocidad imposible: el punto sirve, la velocidad no
    try:
        heading = _num(raw.get("heading"), 0, 360, required=False)
    except _Bad:
        heading = None
    return Point(pid, sid, lat, lon, acc, speed, heading, at)


def ingest(*, tenant_id, user, device_id, raw_points: list, now: datetime | None = None) -> dict:
    """Guarda un lote. Idempotente por id. Cada punto responde aceptado, duplicado, rechazado o «reintentar»."""
    if not isinstance(raw_points, list) or len(raw_points) > MAX_BATCH:
        raise BusinessError(status_code=422, code="batch_too_large", title=f"Envía una lista de hasta {MAX_BATCH} posiciones.")
    now = now or timezone.now()
    cfg = TenantSettings.objects.get(tenant_id=tenant_id)
    oldest = now - timedelta(days=cfg.gps_retention_days)
    rejected, retry, points = [], [], {}
    duplicated = 0
    for raw in raw_points:
        try:
            p = parse_point(raw, now, oldest)
        except _Bad as e:
            rejected.append({"id": str(raw.get("id", "")) if isinstance(raw, dict) else "", "code": str(e) or "malformed"})
            continue
        if p.id in points:
            duplicated += 1
        else:
            points[p.id] = p
    trips = _my_trips(user, {p.service_id for p in points.values()})
    accepted: list[tuple[Point, Trip]] = []
    for p in points.values():
        trip, reason = _match_trip(trips.get(p.service_id), p)
        if trip is not None:
            accepted.append((p, trip))
        elif reason == "retry":
            retry.append(str(p.id))
        else:
            rejected.append({"id": str(p.id), "code": reason})
    inserted: list[tuple[Point, Trip]] = []
    if accepted:
        with transaction.atomic():
            # Serializa por vehículo: estados de geocerca y velocidad se calculan en orden.
            for vid in sorted({str(t.assignment.vehicle_id) for _, t in accepted}):
                with connection.cursor() as cur:
                    cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 7))", [vid])
            new_ids = _insert(tenant_id, device_id, accepted, now)
            inserted = sorted(((p, t) for p, t in accepted if p.id in new_ids), key=lambda x: (x[0].captured_at, str(x[0].id)))
            duplicated += len(accepted) - len(inserted)
            by_vehicle: dict = {}
            for p, t in inserted:
                by_vehicle.setdefault(t.assignment.vehicle_id, []).append((p, t))
            rules = licensing.has_module(tenant_id, "GEOFENCES")
            for rows in by_vehicle.values():
                _advance_vehicle(tenant_id, cfg, rows, rules)
    return {"accepted": len(inserted), "duplicated": duplicated, "rejected": rejected, "retry": retry}


def _my_trips(user, service_ids) -> dict:
    """Viajes del propio conductor por servicio. Lista vacía = es suyo, pero la salida aún no se sincroniza."""
    out: dict = {}
    for t in Trip.objects.filter(service_id__in=service_ids, assignment__driver__user_id=user.pk).select_related("assignment__driver"):
        out.setdefault(t.service_id, []).append(t)
    missing = [s for s in service_ids if s not in out]
    if missing:
        waiting = Service.objects.filter(
            pk__in=missing,
            status__in=(ServiceStatus.ASSIGNED, ServiceStatus.EN_ROUTE, ServiceStatus.PICKED_UP),
            assignments__status=AssignmentStatus.CURRENT,
            assignments__driver__user_id=user.pk,
        )
        for sid in waiting.values_list("pk", flat=True):
            out[sid] = []
    return out


def _match_trip(trips, p: Point):
    if trips is None:
        return None, "not_assigned"
    if not trips:
        return None, "retry"
    for t in trips:
        if t.started_at - TRIP_MARGIN <= p.captured_at and (t.ended_at is None or p.captured_at <= t.ended_at + TRIP_MARGIN):
            return t, ""
    return None, "outside_trip"


def _insert(tenant_id, device_id, rows, now) -> set[UUID]:
    ids = [p.id for p, _ in rows]
    with connection.cursor() as cur:
        cur.execute("SELECT id FROM tracking_gpspoint WHERE tenant_id = %s AND id = ANY(%s)", [str(tenant_id), ids])
        known = {r[0] for r in cur.fetchall()}
        cols = list(
            zip(
                *[
                    (
                        p.id,
                        t.assignment.vehicle_id,
                        t.pk,
                        p.lat,
                        p.lon,
                        p.accuracy,
                        p.speed,
                        p.heading,
                        p.accuracy > LOW_ACCURACY_M,
                        p.captured_at,
                    )
                    for p, t in rows
                    if p.id not in known
                ],
                strict=True,
            )
        )
        if not cols:
            return set()
        cur.execute(
            """
            INSERT INTO tracking_gpspoint (id, tenant_id, vehicle_id, trip_id, device_id, latitude, longitude, accuracy_m,
                                           speed_kmh, heading, low_accuracy, captured_at, received_at)
            SELECT x.id, %s, x.vehicle_id, x.trip_id, %s, x.lat, x.lon, x.acc, x.speed, x.heading, x.low, x.at, %s
              FROM unnest(%s::uuid[], %s::uuid[], %s::uuid[], %s::float8[], %s::float8[], %s::float8[], %s::float8[], %s::float8[],
                          %s::bool[], %s::timestamptz[]) AS x(id, vehicle_id, trip_id, lat, lon, acc, speed, heading, low, at)
            ON CONFLICT DO NOTHING RETURNING id
            """,
            [str(tenant_id), str(device_id) if device_id else None, now, *[list(c) for c in cols]],
        )
        return {r[0] for r in cur.fetchall()}


# --------------------------------------------------------- estado por vehículo


def _advance_vehicle(tenant_id, cfg, rows, rules: bool) -> None:
    """Última posición, geocercas y velocidad. Lo que llega tarde (más viejo que lo ya evaluado) solo va al historial."""
    vehicle_id = rows[0][1].assignment.vehicle_id
    latest = LatestPosition.objects.filter(vehicle_id=vehicle_id).first()
    fresh = [(p, t) for p, t in rows if latest is None or p.captured_at > latest.captured_at]
    if not fresh:
        return
    over = latest.over_count if latest else 0
    if rules:
        over = _evaluate(tenant_id, cfg, vehicle_id, fresh, latest.captured_at if latest else None, over)
    p, t = fresh[-1]
    values = {
        "trip": t,
        "latitude": round(p.lat, 6),
        "longitude": round(p.lon, 6),
        "accuracy_m": p.accuracy,
        "speed_kmh": p.speed,
        "heading": p.heading,
        "captured_at": p.captured_at,
        "over_count": over,
    }
    LatestPosition.objects.update_or_create(tenant_id=tenant_id, vehicle_id=vehicle_id, defaults=values)
    from .realtime import broadcast_position

    transaction.on_commit(lambda: broadcast_position(tenant_id, vehicle_id))


def _relations(tenant_id, points: list[Point]) -> list[dict]:
    """Por punto: {geocerca: (dentro, distancia en metros)} calculado por PostGIS."""
    out: list[dict] = [{} for _ in points]
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT x.i, g.id, ST_Covers(g.area, x.g), ST_Distance(g.area, x.g)
              FROM (SELECT i, ST_SetSRID(ST_MakePoint(lon, lat), 4326)::geography AS g
                      FROM unnest(%s::int[], %s::float8[], %s::float8[]) AS u(i, lon, lat)) x
             CROSS JOIN tracking_geofence g
             WHERE g.tenant_id = %s AND g.active AND g.deleted_at IS NULL
            """,
            [list(range(len(points))), [p.lon for p in points], [p.lat for p in points], str(tenant_id)],
        )
        for i, gid, covers, dist in cur.fetchall():
            out[i][gid] = (covers, dist)
    return out


def _evaluate(tenant_id, cfg, vehicle_id, rows, previous_at, over: int) -> int:
    good = [(p, t) for p, t in rows if p.accuracy <= EVAL_ACCURACY_M]
    if not good:
        return over
    fences = {g.pk: g for g in Geofence.objects.filter(active=True, deleted_at__isnull=True)}
    rel = _relations(tenant_id, [p for p, _ in good]) if fences else [{} for _ in good]
    states = {s.geofence_id: s for s in GeofenceState.objects.filter(vehicle_id=vehicle_id, geofence_id__in=list(fences))}
    alert = SpeedAlert.objects.filter(vehicle_id=vehicle_id, ended_at__isnull=True).first()
    touched = set()
    last_at = previous_at
    for (p, t), r in zip(good, rel, strict=True):
        for gid, (covers, dist) in r.items():
            st = states.get(gid)
            if st is None:
                states[gid] = GeofenceState(tenant_id=tenant_id, geofence_id=gid, vehicle_id=vehicle_id, inside=covers)
                touched.add(gid)  # primer dato: no es una entrada
                continue
            change = (not st.inside and covers) or (st.inside and not covers and dist > EXIT_MARGIN_M)
            before = (st.inside, st.pending)
            st.pending = st.pending + 1 if change else 0
            if st.pending >= CONFIRMATIONS:
                st.inside, st.pending = not st.inside, 0
                GeofenceEvent.objects.get_or_create(
                    tenant_id=tenant_id,
                    geofence_id=gid,
                    vehicle_id=vehicle_id,
                    kind=GeofenceEventKind.ENTER if st.inside else GeofenceEventKind.EXIT,
                    at=p.captured_at,
                    defaults={"trip": t},
                )
            if (st.inside, st.pending) != before:
                touched.add(gid)
        # ---- velocidad
        if last_at is not None and p.captured_at - last_at > GAP:
            over = 0
            if alert is not None:
                alert = _close(alert, alert.last_at)
        last_at = p.captured_at
        limit, fence = _limit(cfg, fences, states)
        if p.speed is None:
            continue
        if limit is not None and p.speed > limit:
            over += 1
            if alert is not None and alert.trip_id != t.pk:
                alert = _close(alert, alert.last_at)
            if alert is None and over >= CONFIRMATIONS:
                alert = SpeedAlert.objects.create(
                    tenant_id=tenant_id,
                    vehicle_id=vehicle_id,
                    driver=t.assignment.driver,
                    trip=t,
                    geofence=fence,
                    limit_kmh=limit,
                    max_kmh=p.speed,
                    started_at=p.captured_at,
                    last_at=p.captured_at,
                )
            elif alert is not None:
                alert.max_kmh, alert.last_at = max(alert.max_kmh, p.speed), p.captured_at
                alert.save(update_fields=["max_kmh", "last_at", "updated_at", "version"])
        else:
            over = 0
            if alert is not None:
                alert = _close(alert, p.captured_at)
    for gid in touched:
        states[gid].save()
    return min(over, 100)


def _close(alert, at):
    alert.ended_at = at
    alert.save(update_fields=["ended_at", "updated_at", "version"])
    return None


def _limit(cfg, fences, states):
    """El menor entre el límite de la empresa y el de las zonas donde está el vehículo."""
    best, fence = cfg.speed_limit_kmh, None
    for gid, st in states.items():
        lim = fences[gid].speed_limit_kmh if gid in fences else None
        if st.inside and lim is not None and (best is None or lim < best):
            best, fence = lim, fences[gid]
    return best, fence


def close_alerts_for_trip(trip) -> None:
    for a in SpeedAlert.objects.filter(trip=trip, ended_at__isnull=True):
        _close(a, a.last_at)


# ------------------------------------------------------------------ consultas


def freshness(captured_at: datetime, now: datetime | None = None) -> str:
    age = ((now or timezone.now()) - captured_at).total_seconds()
    return "reciente" if age <= RECENT_S else "atrasado" if age <= LATE_S else "desconectado"


def serialize_latest(x: LatestPosition, now=None) -> dict:
    svc = x.trip.service
    return {
        "vehicle_id": str(x.vehicle_id),
        "plate": x.vehicle.plate,
        "driver": x.trip.assignment.driver.full_name,
        "service": svc.reference or str(svc.pk)[:8],
        "service_status": svc.get_status_display(),
        "in_trip": x.trip.ended_at is None,
        "lat": float(x.latitude),
        "lon": float(x.longitude),
        "accuracy": round(x.accuracy_m),
        "speed_kmh": None if x.speed_kmh is None else round(x.speed_kmh),
        "heading": x.heading,
        "captured_at": x.captured_at.isoformat(),
        "freshness": freshness(x.captured_at, now),
    }


def latest_queryset():
    return LatestPosition.objects.filter(vehicle__deleted_at__isnull=True).select_related(
        "vehicle", "trip__service", "trip__assignment__driver"
    )


def latest(now=None) -> list[dict]:
    return [serialize_latest(x, now) for x in latest_queryset().order_by("vehicle__plate")]


def history(*, vehicle_id, since: datetime, until: datetime) -> dict:
    """Recorrido ordenado por captura. Distancia GPS estimada por PostGIS, aparte del odómetro."""
    if until <= since or until - since > timedelta(days=2):
        raise BusinessError(status_code=422, code="invalid_period", title="Elige un periodo de hasta dos días.")
    rows = list(
        GPSPoint.objects.filter(vehicle_id=vehicle_id, captured_at__gte=since, captured_at__lt=until)
        .order_by("captured_at", "id")
        .values("trip_id", "latitude", "longitude", "speed_kmh", "accuracy_m", "low_accuracy", "captured_at")[: MAX_HISTORY + 1]
    )
    if len(rows) > MAX_HISTORY:
        raise BusinessError(status_code=422, code="too_many_rows", title="Hay demasiadas posiciones. Elige menos horas.")
    trips: dict = {}
    for r in rows:
        trips.setdefault(r["trip_id"], []).append(r)
    meters = 0.0
    with connection.cursor() as cur:
        for pts in trips.values():
            good = [p for p in pts if not p["low_accuracy"]]
            if len(good) < 2:
                continue
            cur.execute(
                "SELECT ST_Length(ST_MakeLine(ST_SetSRID(ST_MakePoint(lon, lat), 4326) ORDER BY i)::geography) "
                "FROM unnest(%s::float8[], %s::float8[]) WITH ORDINALITY AS u(lon, lat, i)",
                [[float(p["longitude"]) for p in good], [float(p["latitude"]) for p in good]],
            )
            meters += cur.fetchone()[0] or 0
    speeds = [r["speed_kmh"] for r in rows if r["speed_kmh"] is not None and r["accuracy_m"] <= EVAL_ACCURACY_M]
    return {
        "trips": [
            {
                "trip_id": str(tid),
                "points": [
                    {
                        "lat": float(p["latitude"]),
                        "lon": float(p["longitude"]),
                        "speed_kmh": None if p["speed_kmh"] is None else round(p["speed_kmh"]),
                        "low_accuracy": p["low_accuracy"],
                        "at": p["captured_at"].isoformat(),
                    }
                    for p in pts
                ],
            }
            for tid, pts in trips.items()
        ],
        "points": len(rows),
        "distance_km": round(meters / 1000, 1),
        "max_speed_kmh": round(max(speeds)) if speeds else None,
        "gaps": sum(1 for pts in trips.values() for a, b in zip(pts, pts[1:], strict=False) if b["captured_at"] - a["captured_at"] > GAP),
    }


# ---------------------------------------------------------------- mantenimiento


def purge(tenant_id, now=None) -> int:
    """Borra el GPS detallado más viejo que la retención de la empresa."""
    days = TenantSettings.objects.values_list("gps_retention_days", flat=True).get(tenant_id=tenant_id)
    with connection.cursor() as cur:
        cur.execute(
            "DELETE FROM tracking_gpspoint WHERE tenant_id = %s AND captured_at < %s",
            [str(tenant_id), (now or timezone.now()) - timedelta(days=days)],
        )
        return cur.rowcount


def ensure_partitions() -> None:
    with connection.cursor() as cur:
        cur.execute("SELECT ff_gps_ensure_partitions()")
