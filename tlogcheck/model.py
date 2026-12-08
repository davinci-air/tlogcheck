"""Plain data containers shared by the parser, the analyzer and the reports."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass
class Heartbeat:
    t: float  # seconds since the start of the log
    mode: str
    armed: bool


@dataclass
class Position:
    t: float
    lat: float
    lon: float
    rel_alt: float  # metres above home
    groundspeed: float  # m/s


@dataclass
class StatusText:
    t: float
    severity: int  # MAV_SEVERITY: 0 emergency ... 7 debug
    text: str


@dataclass
class MissionItem:
    seq: int
    command: int
    lat: float
    lon: float
    alt: float

    @property
    def command_name(self) -> str:
        return MAV_CMD_NAMES.get(self.command, f"CMD_{self.command}")


@dataclass
class MissionTransfer:
    """One MISSION_COUNT announcement followed by the items that actually arrived."""

    t: float
    count: int
    items: Dict[int, MissionItem] = field(default_factory=dict)
    acked: bool = False

    @property
    def missing(self) -> List[int]:
        return [i for i in range(self.count) if i not in self.items]

    @property
    def complete(self) -> bool:
        return self.count > 0 and not self.missing


@dataclass
class RcSample:
    t: float
    channels: Tuple[int, ...]  # chan1..chan8 raw PWM, 0 = no value
    rssi: int

    @property
    def has_input(self) -> bool:
        return any(c > 0 for c in self.channels)


@dataclass
class PowerSample:
    t: float
    voltage: float  # V, NaN when unknown
    current: float  # A, NaN when unknown
    remaining: int  # %, -1 when unknown


@dataclass
class VibrationSample:
    t: float
    x: float
    y: float
    z: float
    clipping: int  # cumulative clipping events across all IMUs


@dataclass
class GpsSample:
    t: float
    fix_type: int
    satellites: int
    eph: float  # horizontal dilution * 100 as reported, 65535 = unknown


@dataclass
class Session:
    path: str
    start_epoch: float
    duration: float
    vehicle_type: Optional[int] = None
    autopilot: Optional[int] = None
    heartbeats: List[Heartbeat] = field(default_factory=list)
    positions: List[Position] = field(default_factory=list)
    statustexts: List[StatusText] = field(default_factory=list)
    transfers: List[MissionTransfer] = field(default_factory=list)
    reached: List[Tuple[float, int]] = field(default_factory=list)
    rc: List[RcSample] = field(default_factory=list)
    rc_override_count: int = 0
    rc_override_nonzero: int = 0
    power: List[PowerSample] = field(default_factory=list)
    vibration: List[VibrationSample] = field(default_factory=list)
    gps: List[GpsSample] = field(default_factory=list)
    message_counts: Dict[str, int] = field(default_factory=dict)

    @property
    def mission(self) -> List[MissionItem]:
        """Items of the most recent complete transfer (falls back to the latest one)."""
        for tr in reversed(self.transfers):
            if tr.complete:
                return [tr.items[i] for i in sorted(tr.items)]
        if self.transfers:
            tr = self.transfers[-1]
            return [tr.items[i] for i in sorted(tr.items)]
        return []


MAV_CMD_NAMES = {
    16: "WAYPOINT",
    17: "LOITER_UNLIM",
    18: "LOITER_TURNS",
    19: "LOITER_TIME",
    20: "RETURN_TO_LAUNCH",
    21: "LAND",
    22: "TAKEOFF",
    82: "SPLINE_WAYPOINT",
    84: "VTOL_TAKEOFF",
    85: "VTOL_LAND",
    177: "DO_JUMP",
    178: "DO_CHANGE_SPEED",
    183: "DO_SET_SERVO",
    206: "DO_SET_CAM_TRIGG_DIST",
}
