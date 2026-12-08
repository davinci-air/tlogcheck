"""Command line interface.

    tlogcheck summary flight.tlog [more.tlog ...] [--lang ko]
    tlogcheck report  flight.tlog [more.tlog ...] [-o out/] [--lang ko] [--json]
    tlogcheck export  flight.tlog --format geojson|kml [-o mission.geojson]
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional

from . import __version__
from .analyze import Analysis, _fmt_t, analyze
from .export import write_geojson, write_json, write_kml
from .parser import load_session
from .report import SEVERITY_LABEL, render_index, write_html


def _load(paths: List[str]) -> List[Analysis]:
    out = []
    for p in paths:
        try:
            out.append(analyze(load_session(p)))
        except FileNotFoundError:
            sys.exit(f"tlogcheck: file not found: {p}")
    return out


def _print_summary(a: Analysis, lang: str) -> None:
    SL = SEVERITY_LABEL["ko" if lang == "ko" else "en"]
    st = a.stats
    print(f"== {os.path.basename(a.session.path)}")
    if lang == "ko":
        print(
            f"   길이 {_fmt_t(a.session.duration)} · 비행 {st['flights']}회 · 시동 시간 {_fmt_t(st['flight_time'])}"
            f" · 최고 고도 {st['max_alt']:.1f} m · 최대 거리 {st['max_dist']:.0f} m"
        )
    else:
        print(
            f"   length {_fmt_t(a.session.duration)} · flights {st['flights']} · armed {_fmt_t(st['flight_time'])}"
            f" · max alt {st['max_alt']:.1f} m · max distance {st['max_dist']:.0f} m"
        )
    for f in a.findings:
        print(f"   [{SL[f.severity]:>8}] {f.title(lang)}")
        if f.detail(lang):
            print(f"              {f.detail(lang)}")
        if f.check(lang) and f.severity in ("critical", "warning"):
            label = "확인" if lang == "ko" else "check"
            print(f"              -> {label}: {f.check(lang)}")
    print()


def _stem(path: str) -> str:
    return os.path.splitext(os.path.basename(path))[0]


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="tlogcheck", description="Preflight and flight report from MAVLink .tlog files")
    ap.add_argument("--version", action="version", version=f"tlogcheck {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_sum = sub.add_parser("summary", help="print findings to the terminal")
    p_sum.add_argument("logs", nargs="+")
    p_sum.add_argument("--lang", choices=["en", "ko"], default="en")

    p_rep = sub.add_parser("report", help="write an HTML report per log (plus index.html for several logs)")
    p_rep.add_argument("logs", nargs="+")
    p_rep.add_argument("-o", "--out", default=".", help="output directory (default: current directory)")
    p_rep.add_argument("--lang", choices=["en", "ko"], default="en")
    p_rep.add_argument("--json", action="store_true", help="also write <log>.json")

    p_exp = sub.add_parser("export", help="export mission and flight tracks")
    p_exp.add_argument("log")
    p_exp.add_argument("--format", choices=["geojson", "kml"], default="geojson")
    p_exp.add_argument("-o", "--out", help="output file (default: <log>.<format>)")

    args = ap.parse_args(argv)

    if args.cmd == "summary":
        for a in _load(args.logs):
            _print_summary(a, args.lang)
        return 0

    if args.cmd == "report":
        os.makedirs(args.out, exist_ok=True)
        results = []
        for a in _load(args.logs):
            name = _stem(a.session.path) + ".html"
            path = write_html(a, os.path.join(args.out, name), args.lang)
            print(path)
            if args.json:
                print(write_json(a, os.path.join(args.out, _stem(a.session.path) + ".json")))
            results.append((a, name))
        if len(results) > 1:
            idx = os.path.join(args.out, "index.html")
            with open(idx, "w", encoding="utf-8") as fh:
                fh.write(render_index(results, args.lang))
            print(idx)
        return 0

    if args.cmd == "export":
        (a,) = _load([args.log])
        ext = "geojson" if args.format == "geojson" else "kml"
        out = args.out or os.path.splitext(args.log)[0] + "." + ext
        print(write_geojson(a, out) if args.format == "geojson" else write_kml(a, out))
        return 0
    return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
