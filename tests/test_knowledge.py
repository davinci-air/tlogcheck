import pytest

from tlogcheck.knowledge import match_event, match_prearm


@pytest.mark.parametrize(
    "text,key",
    [
        ("PreArm: Radio failsafe on", "radio_failsafe"),
        ("PreArm: Throttle below Failsafe", "throttle_below_failsafe"),
        ("PreArm: RC not calibrated", "rc_not_calibrated"),
        ("PreArm: Compass not calibrated", "compass"),
        ("PreArm: Check mag field", "compass"),
        ("PreArm: Need 3D Fix", "gps"),
        ("PreArm: High GPS HDOP", "gps"),
        ("PreArm: Battery below minimum arming voltage", "battery"),
        ("PreArm: Accels inconsistent", "ins"),
        ("PreArm: Gyros not calibrated", "ins"),
        ("PreArm: EKF attitude is bad", "ekf"),
        ("PreArm: Hardware safety switch", "safety_switch"),
        ("PreArm: Throttle too high", "throttle_too_high"),
    ],
)
def test_prearm_rules(text, key):
    rule = match_prearm(text)
    assert rule is not None and rule.key == key
    assert rule.check_ko and rule.check_en


def test_unknown_prearm_returns_none():
    assert match_prearm("PreArm: Something nobody has seen") is None


@pytest.mark.parametrize(
    "text,key",
    [
        ("Radio Failsafe - Disarming", "radio_failsafe_event"),
        ("GCS Failsafe Cleared", "gcs_failsafe_event"),
        ("Battery Failsafe", "battery_failsafe_event"),
        ("EKF Failsafe", "ekf_failsafe_event"),
        ("Crash: Disarming", "crash_event"),
        ("Vibration compensation ON", "vibe_comp_event"),
    ],
)
def test_event_rules(text, key):
    rule = match_event(text)
    assert rule is not None and rule.key == key


def test_radio_failsafe_cleared_is_not_an_event():
    assert match_event("Radio Failsafe Cleared") is None
