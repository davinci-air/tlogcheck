"""Read a MAVLink telemetry log (.tlog) into a :class:`~tlogcheck.model.Session`."""

from __future__ import annotations

import math
import os
from collections import Counter
from typing import Optional, Tuple

from pymavlink import mavutil

from .model import (
    GpsSample,
    Heartbeat,
    MissionItem,
    MissionTransfer,
    Position,
    PowerSample,
    RcSample,
    Session,
    StatusText,
    VibrationSample,
)

MAV_TYPE_GCS = 6
MAV_AUTOPILOT_INVALID = 8

_WANTED = [
    "HEARTBEAT",
    "GLOBAL_POSITION_INT",
    "STATUSTEXT",
    "MISSION_COUNT",
    "MISSION_ITEM",
    "MISSION_ITEM_INT",
    "MISSION_ACK",
    "MISSION_ITEM_REACHED",
    "RC_CHANNELS",
    "RC_CHANNELS_OVERRIDE",
    "SYS_STATUS",
    "VIBRATION",
    "GPS_RAW_INT",
]


def _open(path: str):
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    return mavutil.mavlink_connection(path, dialect="ardupilotmega", robust_parsing=True)


def _find_vehicle(path: str) -> Tuple[Optional[Tuple[int, int]], Optional[int], Optional[int], float, float, Counter]:
    """First pass: work out which system is the autopilot, and the log's time span."""
    conn = _open(path)
    votes: Counter = Counter()
    kinds = {}
    counts: Counter = Counter()
    first = last = None
    while True:
        msg = conn.recv_match()
        if msg is None:
            break
        mtype = msg.get_type()
        if mtype == "BAD_DATA":
            continue
        counts[mtype] += 1
        ts = getattr(msg, "_timestamp", None)
        if ts:
            first = ts if first is None else first
            last = ts
        if mtype == "HEARTBEAT" and msg.type != MAV_TYPE_GCS and msg.autopilot != MAV_AUTOPILOT_INVALID:
            key = (msg.get_srcSystem(), msg.get_srcComponent())
            votes[key] += 1
            kinds[key] = (msg.type, msg.autopilot)
    if not votes:
        return None, None, None, first or 0.0, last or 0.0, counts
    key = votes.most_common(1)[0][0]
    return key, kinds[key][0], kinds[key][1], first or 0.0, last or 0.0, counts


def load_session(path: str) -> Session:
    """Parse ``path`` and return everything the analyzer needs.

    Only messages sent by the autopilot are used for vehicle state; GCS traffic
    (mission uploads, RC overrides) is kept where it tells us something.
    """
    vehicle, vtype, autopilot, first, last, counts = _find_vehicle(path)
    session = Session(
        path=path,
        start_epoch=first,
        duration=max(0.0, last - first),
        vehicle_type=vtype,
        autopilot=autopilot,
        message_counts=dict(counts),
    )
    vsys = vehicle[0] if vehicle else None

    conn = _open(path)
    current: Optional[MissionTransfer] = None
    while True:
        msg = conn.recv_match(type=_WANTED)
        if msg is None:
            break
        t = max(0.0, getattr(msg, "_timestamp", first) - first)
        mtype = msg.get_type()
        from_vehicle = vsys is None or msg.get_srcSystem() == vsys

        if mtype == "HEARTBEAT":
            if vehicle and (msg.get_srcSystem(), msg.get_srcComponent()) == vehicle:
                armed = bool(msg.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
                session.heartbeats.append(Heartbeat(t, mavutil.mode_string_v10(msg), armed))
        elif mtype == "GLOBAL_POSITION_INT" and from_vehicle:
            if msg.lat == 0 and msg.lon == 0:
                continue
            gs = math.hypot(msg.vx, msg.vy) / 100.0
            session.positions.append(Position(t, msg.lat / 1e7, msg.lon / 1e7, msg.relative_alt / 1000.0, gs))
        elif mtype == "STATUSTEXT" and from_vehicle:
            text = msg.text.strip("\x00 ").strip() if isinstance(msg.text, str) else str(msg.text)
            if text:
                session.statustexts.append(StatusText(t, int(msg.severity), text))
        elif mtype == "MISSION_COUNT":
            current = MissionTransfer(t=t, count=int(msg.count))
            session.transfers.append(current)
        elif mtype in ("MISSION_ITEM", "MISSION_ITEM_INT"):
            if current is None:
                current = MissionTransfer(t=t, count=0)
                session.transfers.append(current)
            scale = 1e7 if mtype == "MISSION_ITEM_INT" else 1.0
            current.items[int(msg.seq)] = MissionItem(
                seq=int(msg.seq),
                command=int(msg.command),
                lat=msg.x / scale,
                lon=msg.y / scale,
                alt=float(msg.z),
            )
        elif mtype == "MISSION_ACK":
            if current is not None and msg.type == 0:  # MAV_MISSION_ACCEPTED
                current.acked = True
        elif mtype == "MISSION_ITEM_REACHED" and from_vehicle:
            session.reached.append((t, int(msg.seq)))
        elif mtype == "RC_CHANNELS" and from_vehicle:
            chans = tuple(int(getattr(msg, f"chan{i}_raw", 0) or 0) for i in range(1, 9))
            chans = tuple(0 if c == 65535 else c for c in chans)
            session.rc.append(RcSample(t, chans, int(msg.rssi)))
        elif mtype == "RC_CHANNELS_OVERRIDE":
            session.rc_override_count += 1
            vals = [int(getattr(msg, f"chan{i}_raw", 0) or 0) for i in range(1, 9)]
            if any(0 < v < 65535 for v in vals):
                session.rc_override_nonzero += 1
        elif mtype == "SYS_STATUS" and from_vehicle:
            v = msg.voltage_battery / 1000.0 if msg.voltage_battery not in (0, 65535) else float("nan")
            a = msg.current_battery / 100.0 if msg.current_battery != -1 else float("nan")
            session.power.append(PowerSample(t, v, a, int(msg.battery_remaining)))
        elif mtype == "VIBRATION" and from_vehicle:
            clip = int(msg.clipping_0) + int(msg.clipping_1) + int(msg.clipping_2)
            session.vibration.append(
                VibrationSample(t, float(msg.vibration_x), float(msg.vibration_y), float(msg.vibration_z), clip)
            )
        elif mtype == "GPS_RAW_INT" and from_vehicle:
            session.gps.append(GpsSample(t, int(msg.fix_type), int(msg.satellites_visible), float(msg.eph)))

    return session
