"""Turn a parsed :class:`Session` into flights and plain-language findings."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import knowledge
from .model import Position, Session

SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2, "ok": 3}

# ArduPilot guidance: below 30 m/s/s is normally fine, above 60 m/s/s usually causes
# position/altitude hold problems.
VIBE_WARN = 30.0
VIBE_HIGH = 60.0
AIRBORNE_ALT = 2.0  # metres above home


@dataclass
class Finding:
    severity: str
    code: str
    title_en: str
    title_ko: str
    detail_en: str = ""
    detail_ko: str = ""
    check_en: str = ""
    check_ko: str = ""
    count: int = 0
    t_first: Optional[float] = None
    t_last: Optional[float] = None

    def title(self, lang: str) -> str:
        return self.title_ko if lang == "ko" else self.title_en

    def detail(self, lang: str) -> str:
        return self.detail_ko if lang == "ko" else self.detail_en

    def check(self, lang: str) -> str:
        return self.check_ko if lang == "ko" else self.check_en


@dataclass
class Flight:
    index: int
    t_arm: float
    t_disarm: float
    modes: List[str] = field(default_factory=list)
    max_alt: float = 0.0
    max_dist: float = 0.0
    path_length: float = 0.0
    max_speed: float = 0.0
    waypoints: List[Tuple[float, int]] = field(default_factory=list)
    landed: bool = True
    track: List[Position] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return self.t_disarm - self.t_arm


@dataclass
class Analysis:
    session: Session
    flights: List[Flight]
    findings: List[Finding]
    stats: Dict[str, object]

    @property
    def worst(self) -> str:
        if not self.findings:
            return "ok"
        return min(self.findings, key=lambda f: SEVERITY_ORDER[f.severity]).severity


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Haversine distance in metres."""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _fmt_t(t: Optional[float]) -> str:
    if t is None:
        return "-"
    m, s = divmod(int(round(t)), 60)
    return f"{m:02d}:{s:02d}"


def _span(times: List[float], sep: str = "-") -> str:
    if not times:
        return "-"
    if _fmt_t(times[0]) == _fmt_t(times[-1]):
        return _fmt_t(times[0])
    return f"{_fmt_t(times[0])}{sep}{_fmt_t(times[-1])}"


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _range(lo: int, hi: int, sep: str = "-") -> str:
    return str(lo) if lo == hi else f"{lo}{sep}{hi}"


def _percentile(values: List[float], q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * q
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    if lo == hi:
        return s[lo]
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


# --------------------------------------------------------------------------- flights


def _armed_intervals(session: Session) -> List[Tuple[float, float]]:
    intervals = []
    start = None
    for hb in session.heartbeats:
        if hb.armed and start is None:
            start = hb.t
        elif not hb.armed and start is not None:
            intervals.append((start, hb.t))
            start = None
    if start is not None:
        intervals.append((start, session.duration))
    return intervals


def find_flights(session: Session) -> List[Flight]:
    flights = []
    for i, (t0, t1) in enumerate(_armed_intervals(session), start=1):
        fl = Flight(index=i, t_arm=t0, t_disarm=t1)
        for hb in session.heartbeats:
            if hb.armed and t0 <= hb.t <= t1 and (not fl.modes or fl.modes[-1] != hb.mode):
                fl.modes.append(hb.mode)
        track = [p for p in session.positions if t0 <= p.t <= t1]
        fl.track = track
        if track:
            origin = track[0]
            fl.max_alt = max(p.rel_alt for p in track)
            fl.max_speed = max(p.groundspeed for p in track)
            fl.max_dist = max(distance_m(origin.lat, origin.lon, p.lat, p.lon) for p in track)
            fl.path_length = sum(
                distance_m(a.lat, a.lon, b.lat, b.lon) for a, b in zip(track, track[1:])
            )
            fl.landed = track[-1].rel_alt < AIRBORNE_ALT
        fl.waypoints = [(t, seq) for (t, seq) in session.reached if t0 <= t <= t1 + 2]
        flights.append(fl)
    return flights


# --------------------------------------------------------------------------- findings


def _prearm_findings(session: Session, flights: List[Flight]) -> List[Finding]:
    groups: Dict[str, dict] = {}
    for st in session.statustexts:
        if not st.text.lower().startswith("prearm"):
            continue
        rule = knowledge.match_prearm(st.text)
        key = rule.key if rule else st.text
        g = groups.setdefault(key, {"rule": rule, "text": st.text, "times": []})
        g["times"].append(st.t)

    never_armed = not flights
    first_arm = flights[0].t_arm if flights else None
    out = []
    for key, g in groups.items():
        rule = g["rule"]
        times = g["times"]
        if never_armed:
            sev = "critical"
            d_en = (
                f'"{g["text"]}" repeated {_plural(len(times), "time")} ({_span(times)}). '
                "The vehicle never armed in this log."
            )
            d_ko = (
                f'"{g["text"]}" 메시지가 {len(times)}회 반복됨({_span(times, "~")}). '
                "이 로그에서 시동이 한 번도 걸리지 않았습니다."
            )
        else:
            sev = "warning"
            d_en = (
                f'"{g["text"]}" reported {_plural(len(times), "time")} ({_span(times)}); '
                f"first successful arm at {_fmt_t(first_arm)}."
            )
            d_ko = (
                f'"{g["text"]}" 메시지 {len(times)}회({_span(times, "~")}), '
                f"첫 시동 성공은 {_fmt_t(first_arm)}."
            )
        out.append(
            Finding(
                severity=sev,
                code=f"prearm.{rule.key if rule else 'other'}",
                title_en=("Pre-arm check failed: " + rule.title_en) if rule else f"Pre-arm check failed: {g['text']}",
                title_ko=("시동 전 점검 실패: " + rule.title_ko) if rule else f"시동 전 점검 실패: {g['text']}",
                detail_en=d_en,
                detail_ko=d_ko,
                check_en=rule.check_en if rule else "Look up this pre-arm message in the ArduPilot documentation.",
                check_ko=rule.check_ko if rule else "ArduPilot 문서에서 이 시동 전 점검 메시지를 찾아보세요.",
                count=len(times),
                t_first=times[0],
                t_last=times[-1],
            )
        )
    return out


def _in_flight(t: float, flights: List[Flight]) -> bool:
    return any(f.t_arm <= t <= f.t_disarm for f in flights)


def _event_findings(session: Session, flights: List[Flight]) -> List[Finding]:
    groups: Dict[str, dict] = {}
    for st in session.statustexts:
        if st.text.lower().startswith("prearm"):
            continue
        rule = knowledge.match_event(st.text)
        if rule is None:
            continue
        g = groups.setdefault(rule.key, {"rule": rule, "times": [], "armed": 0})
        g["times"].append(st.t)
        if _in_flight(st.t, flights):
            g["armed"] += 1

    out = []
    for key, g in groups.items():
        rule, times = g["rule"], g["times"]
        if key in ("battery_failsafe_event", "ekf_failsafe_event", "crash_event"):
            sev = "critical"
        elif key == "radio_failsafe_event":
            sev = "critical" if g["armed"] else "warning"
        else:
            sev = "warning"
        where_en = f", {g['armed']} while armed" if g["armed"] else ", all on the ground"
        where_ko = f", 그중 비행 중 {g['armed']}회" if g["armed"] else ", 모두 지상에서 발생"
        out.append(
            Finding(
                severity=sev,
                code=f"event.{key}",
                title_en=rule.title_en,
                title_ko=rule.title_ko,
                detail_en=f"{_plural(len(times), 'message')} ({_span(times)}){where_en}.",
                detail_ko=f"{len(times)}회({_span(times, "~")}){where_ko}.",
                check_en=rule.check_en,
                check_ko=rule.check_ko,
                count=len(times),
                t_first=times[0],
                t_last=times[-1],
            )
        )
    return out


def _rc_findings(session: Session, flights: List[Flight]) -> List[Finding]:
    if not session.rc:
        return []
    total = len(session.rc)
    missing = sum(1 for s in session.rc if not s.has_input)
    # start of every period without RC input (including one at the very start of the log)
    dropouts = []
    prev = None
    for s in session.rc:
        if not s.has_input and (prev is None or prev.has_input):
            dropouts.append(s.t)
        prev = s
    armed_drop = [
        s.t for s in session.rc if not s.has_input and _in_flight(s.t, flights)
    ]
    override_note_en = override_note_ko = ""
    if session.rc_override_count:
        if session.rc_override_nonzero:
            override_note_en = (
                f" The GCS sent {session.rc_override_count} RC override messages with stick values, so control "
                "input appears to come over the telemetry link (joystick/override)."
            )
            override_note_ko = (
                f" 지상국이 스틱 값이 담긴 RC override 메시지를 {session.rc_override_count}회 보냈습니다. "
                "조종 입력이 텔레메트리(조이스틱/override)로 들어온 것으로 보입니다."
            )
        else:
            override_note_en = (
                f" The GCS sent {session.rc_override_count} RC override messages, all with empty (0) values."
            )
            override_note_ko = f" 지상국이 RC override 메시지를 {session.rc_override_count}회 보냈지만 값이 모두 비어 있었습니다(0)."

    if missing == total:
        return [
            Finding(
                severity="critical",
                code="rc.no_input",
                title_en="No RC input at all",
                title_ko="조종기 입력이 전혀 없음",
                detail_en="Every RC_CHANNELS sample reads 0 on all channels for the whole log." + override_note_en,
                detail_ko="로그 전체에서 모든 RC 채널 값이 0입니다." + override_note_ko,
                check_en="Check the receiver connection to the flight controller, transmitter bind, and receiver power. "
                "If you fly with a GCS joystick, make sure it is enabled and sending values.",
                check_ko="수신기와 비행 컨트롤러 연결, 조종기 바인딩, 수신기 전원을 확인하세요. 지상국 조이스틱으로 조종한다면 "
                "조이스틱이 켜져 값을 보내고 있는지 확인하세요.",
                count=total,
            )
        ]
    if dropouts:
        sev = "critical" if armed_drop else "warning"
        pct = 100.0 * missing / total
        return [
            Finding(
                severity=sev,
                code="rc.dropouts",
                title_en="RC input missing at times" + (" while armed" if armed_drop else ""),
                title_ko="조종기 입력이 끊긴 구간 있음" + (" (비행 중 포함)" if armed_drop else ""),
                detail_en=f"{_plural(len(dropouts), 'period')} without RC input, {pct:.0f}% of the log"
                + (" including time while armed." if armed_drop else ", all on the ground.")
                + override_note_en,
                detail_ko=f"입력 없는 구간 {len(dropouts)}번, 로그의 {pct:.0f}%"
                + (", 비행 중에도 발생." if armed_drop else ", 모두 지상에서 발생.")
                + override_note_ko,
                check_en="Find what interrupts the RC source (receiver power, antenna, range, or the GCS joystick / "
                "telemetry link if control comes through override).",
                check_ko="조종 신호를 끊는 원인을 찾으세요(수신기 전원, 안테나, 거리, override로 조종한다면 지상국 조이스틱과 "
                "텔레메트리 연결).",
                count=len(dropouts),
                t_first=dropouts[0],
                t_last=dropouts[-1],
            )
        ]
    return [
        Finding(
            severity="ok",
            code="rc.ok",
            title_en="RC input present throughout",
            title_ko="조종기 입력 정상 유지",
        )
    ]


def _mission_findings(session: Session) -> List[Finding]:
    out = []
    transfers = [t for t in session.transfers if t.count > 0]
    for i, tr in enumerate(transfers):
        if tr.complete:
            continue
        later_ok = any(t.complete for t in transfers[i + 1 :])
        got = len([s for s in tr.items if s < tr.count])
        out.append(
            Finding(
                severity="info" if later_ok else "warning",
                code="mission.incomplete_transfer",
                title_en="Mission transfer incomplete",
                title_ko="미션 전송이 완료되지 않음",
                detail_en=f"At {_fmt_t(tr.t)} the transfer announced {tr.count} items but only {got} arrived "
                f"(missing: {', '.join(map(str, tr.missing[:10]))}{'...' if len(tr.missing) > 10 else ''})."
                + (" A later transfer completed." if later_ok else ""),
                detail_ko=f"{_fmt_t(tr.t)}에 {tr.count}개 항목 전송이 시작됐지만 {got}개만 도착했습니다"
                f"(누락: {', '.join(map(str, tr.missing[:10]))}{'...' if len(tr.missing) > 10 else ''})."
                + (" 이후 전송은 정상 완료됐습니다." if later_ok else ""),
                check_en="Re-read the mission from the vehicle and compare before flying; check telemetry link quality.",
                check_ko="비행 전에 기체에서 미션을 다시 읽어 와 비교하고, 텔레메트리 연결 품질을 확인하세요.",
                t_first=tr.t,
            )
        )
    return out


def _battery_findings(session: Session, flights: List[Flight]) -> Tuple[List[Finding], Dict[str, object]]:
    stats: Dict[str, object] = {}
    samples = [p for p in session.power if not math.isnan(p.voltage)]
    if samples:
        stats["voltage_start"] = samples[0].voltage
        stats["voltage_min"] = min(p.voltage for p in samples)
        stats["voltage_end"] = samples[-1].voltage
    flying = [
        p
        for p in session.power
        if _in_flight(p.t, flights) and not math.isnan(p.voltage)
    ]
    if not flying:
        return [], stats
    currents = [p.current for p in flying if not math.isnan(p.current)]
    remaining = [p.remaining for p in flying if p.remaining >= 0]
    v_drop = flying[0].voltage - min(p.voltage for p in flying)
    max_a = max(currents) if currents else float("nan")
    rem_span = (max(remaining) - min(remaining)) if remaining else None
    stats["current_max_in_flight"] = max_a
    stats["voltage_drop_in_flight"] = v_drop

    problems_en, problems_ko = [], []
    if currents and max_a < 1.0:
        problems_en.append(f"measured current never exceeded {max_a:.2f} A while armed")
        problems_ko.append(f"시동 중 측정 전류가 최대 {max_a:.2f}A에 그침")
    if rem_span is not None and rem_span <= 1 and v_drop >= 0.3:
        problems_en.append(
            f"remaining capacity stayed at {remaining[-1]}% while voltage fell by {v_drop:.1f} V"
        )
        problems_ko.append(f"전압이 {v_drop:.1f}V 떨어지는 동안 잔량은 {remaining[-1]}%로 고정")
    if problems_en:
        return [
            Finding(
                severity="warning",
                code="battery.monitor_not_measuring",
                title_en="Battery monitor is not measuring consumption",
                title_ko="배터리 모니터가 소모량을 측정하지 못함",
                detail_en=(lambda x: x[:1].upper() + x[1:])("; ".join(problems_en)) + ". Capacity-based failsafes cannot work like this.",
                detail_ko=", ".join(problems_ko) + ". 이 상태에서는 잔량(%) 기준 배터리 페일세이프가 작동할 수 없습니다.",
                check_en="Check the current sensor wiring and BATT_MONITOR, BATT_AMP_PERVLT / BATT_AMP_OFFSET; "
                "calibrate against a known load.",
                check_ko="전류 센서 배선과 BATT_MONITOR, BATT_AMP_PERVLT·BATT_AMP_OFFSET 설정을 확인하고, "
                "알고 있는 부하로 전류를 보정하세요.",
            )
        ], stats
    return [
        Finding(
            severity="ok",
            code="battery.ok",
            title_en="Battery monitor reports current and consumption",
            title_ko="배터리 전류·소모량 측정 정상",
        )
    ], stats


def _vibration_findings(session: Session, flights: List[Flight]) -> Tuple[List[Finding], Dict[str, object]]:
    stats: Dict[str, object] = {}
    airborne_t = set()
    for fl in flights:
        for p in fl.track:
            if p.rel_alt > AIRBORNE_ALT:
                airborne_t.add(round(p.t))
    samples = [v for v in session.vibration if round(v.t) in airborne_t]
    if not samples:
        return [], stats
    axes = {"x": [v.x for v in samples], "y": [v.y for v in samples], "z": [v.z for v in samples]}
    peak = {k: max(vs) for k, vs in axes.items()}
    p95 = {k: _percentile(vs, 0.95) for k, vs in axes.items()}
    clip_gain = session.vibration[-1].clipping - session.vibration[0].clipping
    stats.update({"vibe_peak": peak, "vibe_p95": p95, "clipping": clip_gain})

    worst_peak = max(peak.values())
    worst_p95 = max(p95.values())
    txt_en = (
        f"In flight, peak X/Y/Z = {peak['x']:.0f}/{peak['y']:.0f}/{peak['z']:.0f} m/s², "
        f"95th percentile = {p95['x']:.0f}/{p95['y']:.0f}/{p95['z']:.0f} m/s², {_plural(clip_gain, 'clipping event')}."
    )
    txt_ko = (
        f"비행 중 최대 X/Y/Z = {peak['x']:.0f}/{peak['y']:.0f}/{peak['z']:.0f} m/s², "
        f"상위 95% 값 = {p95['x']:.0f}/{p95['y']:.0f}/{p95['z']:.0f} m/s², 센서 포화(clipping) {clip_gain}회."
    )
    if worst_p95 > VIBE_HIGH:
        sev = "critical"
    elif worst_peak > VIBE_WARN or clip_gain > 0:
        sev = "warning"
    else:
        return [
            Finding(
                severity="ok",
                code="vibration.ok",
                title_en="Vibration within normal range",
                title_ko="진동 정상 범위",
                detail_en=txt_en,
                detail_ko=txt_ko,
            )
        ], stats
    return [
        Finding(
            severity=sev,
            code="vibration.high",
            title_en="High vibration" + (" and accelerometer clipping" if clip_gain else ""),
            title_ko="진동 높음" + (" 및 가속도계 포화 발생" if clip_gain else ""),
            detail_en=txt_en + f" ArduPilot treats > {VIBE_WARN:.0f} as a concern and > {VIBE_HIGH:.0f} as likely to "
            "upset position/altitude hold.",
            detail_ko=txt_ko + f" ArduPilot은 {VIBE_WARN:.0f}을 넘으면 주의, {VIBE_HIGH:.0f}을 넘으면 위치·고도 유지에 "
            "문제가 생기기 쉬운 수준으로 봅니다.",
            check_en="Balance or replace propellers, check motor bearings and arm stiffness, and improve the flight "
            "controller's vibration isolation.",
            check_ko="프로펠러 밸런스를 맞추거나 교체하고, 모터 베어링·암 강성을 점검하고, 비행 컨트롤러 방진을 보강하세요.",
            count=clip_gain,
        )
    ], stats


def _gps_findings(session: Session, flights: List[Flight]) -> Tuple[List[Finding], Dict[str, object]]:
    stats: Dict[str, object] = {}
    if not session.gps:
        return [], stats
    stats["sats_min"] = min(g.satellites for g in session.gps)
    stats["sats_max"] = max(g.satellites for g in session.gps)
    armed = [g for g in session.gps if _in_flight(g.t, flights)]
    if not armed:
        return [], stats
    min_fix = min(g.fix_type for g in armed)
    min_sats = min(g.satellites for g in armed)
    stats["sats_min_in_flight"] = min_sats
    if min_fix < 3:
        return [
            Finding(
                severity="critical",
                code="gps.lost_fix",
                title_en="GPS lost its 3D fix while armed",
                title_ko="비행 중 GPS 3D fix 상실",
                detail_en=f"Lowest fix type while armed: {min_fix}; lowest satellite count: {min_sats}.",
                detail_ko=f"비행 중 최저 fix 유형 {min_fix}, 최저 위성 수 {min_sats}개.",
                check_en="Check antenna placement and interference (video transmitters, USB 3, power wiring).",
                check_ko="안테나 위치와 간섭원(영상 송신기, USB 3, 전원 배선)을 확인하세요.",
            )
        ], stats
    if min_sats < 6:
        return [
            Finding(
                severity="warning",
                code="gps.low_sats",
                title_en="Low satellite count while armed",
                title_ko="비행 중 위성 수 부족",
                detail_en=f"Satellite count dropped to {min_sats} while armed.",
                detail_ko=f"비행 중 위성 수가 {min_sats}개까지 떨어졌습니다.",
                check_en="Fly with a clear sky view and check for interference near the GPS.",
                check_ko="하늘이 트인 곳에서 비행하고 GPS 주변 간섭원을 확인하세요.",
            )
        ], stats
    return [
        Finding(
            severity="ok",
            code="gps.ok",
            title_en="GPS kept a 3D fix in flight",
            title_ko="비행 중 GPS 3D fix 유지",
            detail_en=f"Satellites in flight: {_range(min_sats, max(g.satellites for g in armed))}.",
            detail_ko=f"비행 중 위성 {_range(min_sats, max(g.satellites for g in armed), '~')}개.",
        )
    ], stats


def _never_armed_finding(session: Session, flights: List[Flight]) -> List[Finding]:
    if flights or not session.heartbeats:
        return []
    return [
        Finding(
            severity="critical",
            code="session.never_armed",
            t_first=0.0,
            title_en="The vehicle never armed",
            title_ko="시동이 한 번도 걸리지 않음",
            detail_en=f"{_fmt_t(session.duration)} of telemetry on the ground without a successful arm. "
            "See the pre-arm findings below for the reasons the autopilot gave.",
            detail_ko=f"{_fmt_t(session.duration)} 동안 지상에서 시동에 성공하지 못했습니다. "
            "오토파일럿이 알려 준 이유는 아래 시동 전 점검 항목을 보세요.",
        )
    ]


def analyze(session: Session) -> Analysis:
    flights = find_flights(session)
    findings: List[Finding] = []
    findings += _never_armed_finding(session, flights)
    findings += _prearm_findings(session, flights)
    findings += _rc_findings(session, flights)
    findings += _event_findings(session, flights)
    findings += _mission_findings(session)
    bat, bstats = _battery_findings(session, flights)
    vib, vstats = _vibration_findings(session, flights)
    gps, gstats = _gps_findings(session, flights)
    findings += bat + vib + gps
    findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.t_first if f.t_first is not None else 1e9))

    stats: Dict[str, object] = {
        "duration": session.duration,
        "flights": len(flights),
        "flight_time": sum(f.duration for f in flights),
        "max_alt": max((f.max_alt for f in flights), default=0.0),
        "max_dist": max((f.max_dist for f in flights), default=0.0),
        "max_speed": max((f.max_speed for f in flights), default=0.0),
        "path_length": sum(f.path_length for f in flights),
        "mission_items": len(session.mission),
    }
    stats.update(bstats)
    stats.update(vstats)
    stats.update(gstats)
    return Analysis(session=session, flights=flights, findings=findings, stats=stats)
