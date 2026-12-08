import json
import os
import xml.dom.minidom

import pytest

from tlogcheck import analyze, load_session
from tlogcheck.cli import main
from tlogcheck.export import to_geojson, to_kml
from tlogcheck.report import render_html, render_index

HERE = os.path.dirname(os.path.abspath(__file__))
EXAMPLES = os.path.join(os.path.dirname(HERE), "examples")
NEVER_ARMS = os.path.join(EXAMPLES, "never_arms_no_rc.tlog")
FLIGHT = os.path.join(EXAMPLES, "mission_flight_hidden_issues.tlog")


@pytest.fixture(scope="module")
def never_arms():
    return analyze(load_session(NEVER_ARMS))


@pytest.fixture(scope="module")
def flight():
    return analyze(load_session(FLIGHT))


def codes(a, severity=None):
    return {f.code for f in a.findings if severity is None or f.severity == severity}


# ---------------------------------------------------------------- ground session


def test_never_arms_is_critical(never_arms):
    assert never_arms.worst == "critical"
    assert never_arms.flights == []
    assert {"session.never_armed", "rc.no_input", "prearm.radio_failsafe"} <= codes(never_arms, "critical")


def test_never_arms_first_finding_is_the_headline(never_arms):
    assert never_arms.findings[0].code == "session.never_armed"


def test_prearm_messages_are_grouped(never_arms):
    f = next(f for f in never_arms.findings if f.code == "prearm.radio_failsafe")
    assert f.count == 10


def test_incomplete_mission_download(never_arms):
    f = next(f for f in never_arms.findings if f.code == "mission.incomplete_transfer")
    assert f.severity == "warning"
    assert "3, 4, 5" in f.detail_en


def test_gcs_link_events(never_arms):
    assert "event.gcs_failsafe_event" in codes(never_arms, "warning")


# ---------------------------------------------------------------- mission flight


def test_one_flight_with_expected_profile(flight):
    assert len(flight.flights) == 1
    fl = flight.flights[0]
    assert 39 < fl.max_alt < 42
    assert 480 < fl.max_dist < 520
    assert 10 < fl.max_speed < 12
    assert [seq for _, seq in fl.waypoints] == [1, 2, 3, 4]
    assert fl.landed
    assert fl.modes == ["LOITER", "AUTO"]


def test_hidden_issues_are_found(flight):
    warn = codes(flight, "warning")
    assert "battery.monitor_not_measuring" in warn
    assert "vibration.high" in warn
    assert "rc.dropouts" in warn


def test_flight_ok_checks(flight):
    assert "gps.ok" in codes(flight, "ok")
    assert "session.never_armed" not in codes(flight)


def test_uploaded_mission_is_complete(flight):
    mission = flight.session.mission
    assert [m.command_name for m in mission] == ["WAYPOINT", "TAKEOFF", "WAYPOINT", "WAYPOINT", "LAND"]
    assert flight.session.transfers[-1].acked


# ---------------------------------------------------------------- outputs


def test_geojson(flight):
    g = to_geojson(flight)
    kinds = [f["properties"]["kind"] for f in g["features"]]
    assert kinds.count("mission") == 1
    assert kinds.count("flight_track") == 1
    json.dumps(g)


def test_kml_is_valid_xml(flight):
    xml.dom.minidom.parseString(to_kml(flight).encode("utf-8"))


@pytest.mark.parametrize("lang", ["en", "ko"])
def test_html_report(flight, never_arms, lang):
    for a in (flight, never_arms):
        page = render_html(a, lang)
        assert page.startswith("<!DOCTYPE html>")
        assert "<svg" in page
    assert "flight 1" in render_html(flight, "en")
    index = render_index([(flight, "a.html"), (never_arms, "b.html")], lang)
    assert "a.html" in index and "b.html" in index


def test_cli_report_and_summary(tmp_path, capsys):
    assert main(["report", FLIGHT, NEVER_ARMS, "-o", str(tmp_path), "--json", "--lang", "ko"]) == 0
    names = sorted(os.listdir(tmp_path))
    assert "index.html" in names
    assert "mission_flight_hidden_issues.json" in names
    data = json.loads((tmp_path / "never_arms_no_rc.json").read_text(encoding="utf-8"))
    assert data["verdict"] == "critical"
    assert main(["summary", NEVER_ARMS]) == 0
    assert "never armed" in capsys.readouterr().out


def test_cli_export(tmp_path):
    out = tmp_path / "m.kml"
    assert main(["export", FLIGHT, "--format", "kml", "-o", str(out)]) == 0
    assert out.read_text(encoding="utf-8").startswith("<?xml")


def test_missing_file_exits():
    with pytest.raises(SystemExit):
        main(["summary", "does-not-exist.tlog"])
