"""Generate the synthetic example logs in ``examples/``.

The samples reproduce situations seen in real field logs (a vehicle that never arms
because there is no RC input, and a mission flight with a dead current sensor and
high vibration) without publishing any real flight data. They are placed at the
ArduPilot SITL default location (CMAC, Canberra) and every value is generated here.

    python scripts/make_samples.py
"""

from __future__ import annotations

import math
import os
import random
import struct

from pymavlink.dialects.v20 import ardupilotmega as mavlink

HOME = (-35.363261, 149.165230)  # ArduPilot SITL default home
T0 = 1700000000.0  # fixed epoch so the files are reproducible
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples")

COPTER_STABILIZE, COPTER_AUTO, COPTER_LOITER = 0, 3, 5
CUSTOM = mavlink.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED
ARMED = mavlink.MAV_MODE_FLAG_SAFETY_ARMED


class Writer:
    """Collects (time, sender, message) and writes a .tlog sorted by time."""

    def __init__(self):
        self.vehicle = mavlink.MAVLink(None, srcSystem=1, srcComponent=1)
        self.gcs = mavlink.MAVLink(None, srcSystem=255, srcComponent=190)
        self.records = []

    def add(self, t: float, msg, gcs: bool = False):
        self.records.append((t, gcs, msg))

    def save(self, name: str):
        os.makedirs(OUT, exist_ok=True)
        path = os.path.join(OUT, name)
        with open(path, "wb") as fh:
            for t, gcs, msg in sorted(self.records, key=lambda r: r[0]):
                buf = msg.pack(self.gcs if gcs else self.vehicle)
                fh.write(struct.pack(">Q", int((T0 + t) * 1e6)) + buf)
        print(path)


def offset(lat: float, lon: float, north: float, east: float):
    dlat = north / 111320.0
    dlon = east / (111320.0 * math.cos(math.radians(lat)))
    return lat + dlat, lon + dlon


def text(w: Writer, t: float, s: str, sev: int = mavlink.MAV_SEVERITY_CRITICAL):
    w.add(t, mavlink.MAVLink_statustext_message(sev, s.encode()[:50]))


def common_streams(w: Writer, t: float, lat, lon, alt, vx, vy, mode, armed, volt, amps, vib, clip, rc):
    if abs(t - round(t)) < 1e-6:
        base = CUSTOM | (ARMED if armed else 0)
        w.add(t, mavlink.MAVLink_heartbeat_message(2, 3, base, mode, 4 if armed else 3, 3))
        w.add(t + 0.01, mavlink.MAVLink_heartbeat_message(6, 8, 0, 0, 0, 3), gcs=True)
        w.add(t, mavlink.MAVLink_sys_status_message(0, 0, 0, 300, int(volt * 1000), int(amps * 100), 99, 0, 0, 0, 0, 0, 0))
        w.add(t, mavlink.MAVLink_vibration_message(int(t * 1e6), vib[0], vib[1], vib[2], clip, 0, 0))
    w.add(t, mavlink.MAVLink_global_position_int_message(
        int(t * 1000), int(lat * 1e7), int(lon * 1e7), int((584 + alt) * 1000), int(alt * 1000),
        int(vx * 100), int(vy * 100), 0, 0))
    w.add(t, mavlink.MAVLink_gps_raw_int_message(int(t * 1e6), 3, int(lat * 1e7), int(lon * 1e7), 584000, 80, 120,
                                                 int(math.hypot(vx, vy) * 100), 0, 14))
    chans = list(rc) + [0] * (18 - len(rc))
    w.add(t, mavlink.MAVLink_rc_channels_message(int(t * 1000), 8 if any(rc) else 0, *chans, 0))


def sample_never_arms():
    """Ground session: no RC input at all, pre-arm fails forever, mission download cut short."""
    rnd = random.Random(1)
    w = Writer()
    duration = 300
    for i in range(duration * 2):
        t = i / 2
        lat, lon = offset(*HOME, rnd.gauss(0, 0.6), rnd.gauss(0, 0.6))
        common_streams(w, t, lat, lon, -0.3 + rnd.gauss(0, 0.1), 0, 0, COPTER_LOITER, False, 16.6, 0.4,
                       (rnd.uniform(0, 0.3),) * 3, 0, (0,) * 8)
        w.add(t + 0.05, mavlink.MAVLink_rc_channels_override_message(1, 1, *([0] * 18)), gcs=True)
    text(w, 3, "Radio Failsafe - Disarming")
    for t in range(10, duration, 30):
        text(w, t, "PreArm: Radio failsafe on")
        text(w, t, "PreArm: Throttle below Failsafe")
    for t in (64, 131, 212):
        text(w, t, "GCS Failsafe Cleared", mavlink.MAV_SEVERITY_INFO)
    # mission download: the vehicle announces 6 items but only 3 arrive
    w.add(120, mavlink.MAVLink_mission_request_list_message(1, 1, 0), gcs=True)
    w.add(120.2, mavlink.MAVLink_mission_count_message(255, 190, 6, 0))
    for seq in range(3):
        n, e = (0, 0) if seq < 2 else (300, 300)
        lat, lon = offset(*HOME, n, e)
        cmd = [16, 22, 16][seq]
        w.add(120.4 + seq * 0.2, mavlink.MAVLink_mission_item_int_message(
            255, 190, seq, 3, cmd, 0, 1, 0, 0, 0, 0, int(lat * 1e7), int(lon * 1e7), 30.0 if seq else 0.0, 0))
    w.save("never_arms_no_rc.tlog")


def sample_mission_flight():
    """One AUTO mission to a point 500 m away and back, with two hidden problems:
    the current sensor reads ~0 A (capacity stuck at 99%) and vibration is high with clipping."""
    rnd = random.Random(2)
    w = Writer()
    wp_n, wp_e = 500 / math.sqrt(2), 500 / math.sqrt(2)
    t_rc, t_arm, t_auto = 50.0, 70.0, 75.0
    climb, cruise, descend = 2.5, 11.0, 1.5
    t_top = t_auto + 40 / climb
    leg = 500 / cruise
    t_wp, t_back = t_top + leg, t_top + 2 * leg
    t_land = t_back + 40 / descend
    t_disarm = t_land + 3
    duration = int(t_disarm + 40)

    clip = 0
    for i in range(duration * 2):
        t = i / 2
        armed = t_arm <= t < t_disarm
        n = e = alt = vx = vy = 0.0
        if t_auto <= t < t_top:
            alt = (t - t_auto) * climb
        elif t_top <= t < t_wp:
            f = (t - t_top) / leg
            n, e, alt = wp_n * f, wp_e * f, 40
            vx = vy = cruise / math.sqrt(2)
        elif t_wp <= t < t_back:
            f = 1 - (t - t_wp) / leg
            n, e, alt = wp_n * f, wp_e * f, 40
            vx = vy = -cruise / math.sqrt(2)
        elif t_back <= t < t_land:
            alt = 40 - (t - t_back) * descend
        alt = max(alt, 0) + rnd.gauss(0, 0.15) - (0.3 if not armed else 0)
        lat, lon = offset(*HOME, n + rnd.gauss(0, 0.3), e + rnd.gauss(0, 0.3))
        mode = COPTER_AUTO if t >= t_auto and armed else COPTER_LOITER
        flying = armed and t >= t_auto and t < t_land
        if flying:
            base = 18 + 8 * math.sin(t / 7)
            vib = tuple(max(0.0, base + rnd.gauss(0, 6) + (rnd.random() < 0.03) * rnd.uniform(15, 30)) for _ in range(3))
            if rnd.random() < 0.08:
                clip += 1
            volt = 24.6 - 1.1 * (t - t_auto) / (t_land - t_auto) + rnd.gauss(0, 0.08)
        else:
            vib = (rnd.uniform(0, 0.4),) * 3
            volt = 25.1 if t < t_arm else (24.7 if t < t_disarm else 24.2)
        rc = (1500, 1500, 1000, 1500, 1100, 1100, 1100, 1100) if t >= t_rc else (0,) * 8
        common_streams(w, t, lat, lon, alt, vx, vy, mode, armed, volt, 0.05, vib, clip, rc)

    text(w, 2, "Radio Failsafe - Disarming")
    for t in (10, 40):
        text(w, t, "PreArm: Radio failsafe on")
        text(w, t, "PreArm: Throttle below Failsafe")
    text(w, t_rc + 1, "Radio Failsafe Cleared", mavlink.MAV_SEVERITY_INFO)
    text(w, 20, "EKF3 IMU0 is using GPS", mavlink.MAV_SEVERITY_INFO)

    # mission upload from the GCS, acknowledged by the vehicle
    wp_lat, wp_lon = offset(*HOME, wp_n, wp_e)
    items = [(16, *HOME, 0.0), (22, *HOME, 40.0), (16, wp_lat, wp_lon, 40.0), (16, *HOME, 40.0), (21, *HOME, 0.0)]
    w.add(55, mavlink.MAVLink_mission_count_message(1, 1, len(items), 0), gcs=True)
    for seq, (cmd, la, lo, al) in enumerate(items):
        w.add(55.2 + seq * 0.2, mavlink.MAVLink_mission_item_int_message(
            1, 1, seq, 3, cmd, 0, 1, 0, 0, 0, 0, int(la * 1e7), int(lo * 1e7), al, 0), gcs=True)
    w.add(56.5, mavlink.MAVLink_mission_ack_message(255, 190, 0, 0))
    text(w, 56.6, "Flight plan received", mavlink.MAV_SEVERITY_INFO)

    text(w, t_auto, "Mission: 1 Takeoff", mavlink.MAV_SEVERITY_INFO)
    for seq, t in ((1, t_top), (2, t_wp), (3, t_back), (4, t_land)):
        w.add(t, mavlink.MAVLink_mission_item_reached_message(seq))
    text(w, t_top, "Mission: 2 WP", mavlink.MAV_SEVERITY_INFO)
    text(w, t_wp, "Mission: 3 WP", mavlink.MAV_SEVERITY_INFO)
    text(w, t_back, "Mission: 4 Land", mavlink.MAV_SEVERITY_INFO)
    w.save("mission_flight_hidden_issues.tlog")


if __name__ == "__main__":
    sample_never_arms()
    sample_mission_flight()
