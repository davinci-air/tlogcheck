# tlogcheck

[![tests](https://github.com/davinci-air/tlogcheck/actions/workflows/ci.yml/badge.svg)](https://github.com/davinci-air/tlogcheck/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Drop in a MAVLink `.tlog` and get a one-page field report: why the drone would not arm, which failsafes fired, whether the battery monitor and vibration were healthy, and the mission that was actually flown.**

[한국어 README](README.ko.md)

![Example report](docs/report-example.png)

## Why

On one field test day I recorded three telemetry logs. Two of them were ground sessions where the vehicle never armed — about 19 minutes in total spent on the same problem. The third log was two successful AUTO missions, 500 m and 1 km out and back.

Everything we needed was already in the logs:

- the flight controller was receiving **no RC input at all** (every channel 0), so `PreArm: Radio failsafe on` repeated every 30 seconds;
- one mission download had **stopped at 4 of 9 items**;
- in the flights that "went fine", the **current sensor read ~0 A** (remaining capacity stuck at 99% while the voltage dropped 2.5 V), so a capacity-based battery failsafe could never have triggered;
- **vibration peaked above 60 m/s² with accelerometer clipping**.

Existing tools (Mission Planner, [UAV Log Viewer](https://plot.ardupilot.org), MAVExplorer) show all of this as graphs and raw messages, but you have to know where to look. `tlogcheck` turns the same data into plain-language findings with "what to check next", in English or Korean, so it can be read on site by whoever is flying.

The real logs are not published here. The `examples/` folder contains synthetic logs that reproduce the same situations (see [scripts/make_samples.py](scripts/make_samples.py)).

## What it checks (v0.1)

| Area | Finding |
|---|---|
| Arming | Never armed, grouped pre-arm failures with an explanation and a checklist (RC, throttle failsafe, compass, GPS, battery, IMU, EKF, safety switch, mode, frame) |
| RC input | No RC input at all, periods without input (and whether they happened while armed), GCS RC override usage |
| Failsafes | Radio, GCS/telemetry, battery, EKF, crash, vibration compensation |
| Mission | Transfers that did not complete (announced vs. received items), the last complete mission |
| Battery | Current sensor reading ~0 A or capacity not changing while voltage falls |
| Vibration | Peak and 95th percentile per axis in flight, clipping events, against ArduPilot's 30 / 60 m/s² guidance |
| GPS | Lost 3D fix or low satellite count while armed |
| Flights | Each armed period: duration, modes, max altitude / distance / speed, distance flown, waypoints reached, landed |

Outputs: terminal summary, single-file HTML report (works offline; shows an OpenStreetMap map when online), JSON, and GeoJSON / KML of the mission and flight tracks.

## Install

Requires Python 3.11+.

```bash
pip install git+https://github.com/davinci-air/tlogcheck.git
```

or from a clone:

```bash
git clone https://github.com/davinci-air/tlogcheck.git
cd tlogcheck
pip install -e ".[dev]"
```

## Use

```bash
# findings in the terminal (one or more logs)
tlogcheck summary examples/never_arms_no_rc.tlog

# HTML report per log; several logs also get an index.html that lists issues repeated across logs
tlogcheck report examples/*.tlog -o reports/ --lang ko --json

# mission and flight tracks for Google Earth or QGIS
tlogcheck export examples/mission_flight_hidden_issues.tlog --format kml
```

Example terminal output:

```
== never_arms_no_rc.tlog
   length 05:00 · flights 0 · armed 00:00 · max alt 0.0 m · max distance 0 m
   [Critical] The vehicle never armed
   [Critical] Pre-arm check failed: Radio failsafe active: the flight controller sees no valid RC signal
              "PreArm: Radio failsafe on" repeated 10 times (00:10-04:40). The vehicle never armed in this log.
              -> check: Is the transmitter on and bound? Is the receiver wired and powered? ...
   [Critical] No RC input at all
   [ Warning] Mission transfer incomplete
              At 02:00 the transfer announced 6 items but only 3 arrived (missing: 3, 4, 5).
```

Pre-rendered reports: [English](docs/mission_flight_hidden_issues.html) · [Korean](docs/never_arms_no_rc.html) (download and open in a browser).

You can also use it from Python:

```python
from tlogcheck import load_session, analyze

a = analyze(load_session("flight.tlog"))
for f in a.findings:
    print(f.severity, f.title("en"))
```

## Limits

- Reads telemetry logs (`.tlog`) only. Onboard DataFlash logs (`.bin`) have more detail and are not supported yet.
- Explanations target ArduPilot (Copter is the most tested). PX4 logs are parsed, but the hints may not apply.
- Telemetry is sent at a few Hz, so short spikes (vibration, current) can be missed. Treat findings as a checklist for what to inspect, not a final verdict.
- Thresholds are conservative defaults and are documented in [tlogcheck/analyze.py](tlogcheck/analyze.py).

## Roadmap

- DataFlash `.bin` support
- Parameter snapshot checks from `PARAM_VALUE` (failsafe settings, battery monitor setup)
- Agricultural spraying: sprayer on/off from servo output and coverage of the field
- More pre-arm and failsafe explanations (contributions welcome)

## Contributing

Issues and pull requests are welcome, especially pre-arm or failsafe messages that are missing from [tlogcheck/knowledge.py](tlogcheck/knowledge.py). Please do not attach logs that contain locations you are not allowed to share; a synthetic reproduction in `scripts/make_samples.py` is ideal.

```bash
pip install -e ".[dev]"
pytest
python scripts/make_samples.py   # regenerate examples/
```

## How this was built

This project was developed with AI assistance (Claude Code). The problem definition, field cases and review of every finding come from my own drone operations work.

## License

[MIT](LICENSE) © 2026 Sunwoo Lee
