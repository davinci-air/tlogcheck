"""Plain-language explanations for common ArduPilot status messages (English / Korean).

The goal is not to be exhaustive. Each rule turns a cryptic STATUSTEXT into
"what it means" and "what to check on the field", which is what an operator
standing next to a drone that will not arm actually needs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Rule:
    key: str
    pattern: str
    title_en: str
    title_ko: str
    check_en: str
    check_ko: str

    def matches(self, text: str) -> bool:
        return re.search(self.pattern, text, re.IGNORECASE) is not None


PREARM_RULES = [
    Rule(
        "radio_failsafe",
        r"radio failsafe",
        "Radio failsafe active: the flight controller sees no valid RC signal",
        "조종기 페일세이프: 비행 컨트롤러가 유효한 조종기 신호를 받지 못함",
        "Is the transmitter on and bound? Is the receiver wired and powered? Check RC_PROTOCOLS and the RC tab "
        "in your GCS for moving bars.",
        "조종기 전원·바인딩, 수신기 배선·전원을 확인하세요. 지상국 RC 화면에서 스틱을 움직일 때 막대가 움직이는지, "
        "RC_PROTOCOLS 설정도 확인하세요.",
    ),
    Rule(
        "throttle_below_failsafe",
        r"throttle below failsafe",
        "Throttle input is below the failsafe threshold (FS_THR_VALUE)",
        "스로틀 입력이 페일세이프 기준값(FS_THR_VALUE)보다 낮음",
        "Usually the same root cause as a radio failsafe (no RC input reads as 0). If RC is present, redo radio "
        "calibration or lower FS_THR_VALUE below the throttle minimum.",
        "대부분 조종기 신호 없음과 같은 원인입니다(신호가 없으면 0으로 읽힘). 신호가 있는데도 뜨면 조종기 캘리브레이션을 "
        "다시 하거나 FS_THR_VALUE를 스로틀 최솟값보다 낮게 맞추세요.",
    ),
    Rule(
        "rc_not_calibrated",
        r"rc not calibrated|rc\d+ (minimum|maximum)|rc\d+_(min|max)",
        "RC calibration missing or invalid",
        "조종기 캘리브레이션이 없거나 값이 잘못됨",
        "Run radio calibration in the GCS with every stick and switch moved to its limits.",
        "지상국에서 조종기 캘리브레이션을 다시 하고, 모든 스틱·스위치를 끝까지 움직여 주세요.",
    ),
    Rule(
        "throttle_too_high",
        r"throttle too high",
        "Throttle stick is not at minimum",
        "스로틀 스틱이 최저 위치가 아님",
        "Lower the throttle stick fully before arming.",
        "시동 전에 스로틀 스틱을 끝까지 내려 주세요.",
    ),
    Rule(
        "compass",
        r"compass|check mag field|mag field",
        "Compass problem (not calibrated, inconsistent or disturbed)",
        "컴퍼스 문제(미보정, 불일치 또는 자기장 간섭)",
        "Recalibrate the compass away from metal and vehicles, reboot after calibration, check for nearby magnetic "
        "interference.",
        "금속·차량에서 떨어진 곳에서 컴퍼스를 다시 보정하고, 보정 후 재부팅하세요. 주변 자기장 간섭도 확인하세요.",
    ),
    Rule(
        "gps",
        r"gps|need 3d fix|hdop|waiting for home",
        "GPS not ready (no 3D fix, high HDOP or home not set)",
        "GPS 준비 안 됨(3D fix 없음, HDOP 높음 또는 홈 미설정)",
        "Wait under open sky for a stable 3D fix and enough satellites; check the GPS cable and antenna placement.",
        "하늘이 트인 곳에서 3D fix와 위성 수가 안정될 때까지 기다리세요. GPS 케이블과 안테나 위치도 확인하세요.",
    ),
    Rule(
        "battery",
        r"battery|batt\d* ",
        "Battery check failed (voltage or capacity below arming limits)",
        "배터리 점검 실패(전압 또는 용량이 시동 기준 미만)",
        "Charge or swap the battery; review BATT_ARM_VOLT / BATT_ARM_MAH and the voltage calibration.",
        "배터리를 충전하거나 교체하세요. BATT_ARM_VOLT·BATT_ARM_MAH 설정과 전압 보정값도 확인하세요.",
    ),
    Rule(
        "ins",
        r"accel|gyro|ins not|3d accel",
        "IMU problem (accelerometers or gyros not calibrated or inconsistent)",
        "IMU 문제(가속도계·자이로 미보정 또는 불일치)",
        "Keep the vehicle still, let the board warm up, and redo accelerometer calibration if it persists.",
        "기체를 움직이지 말고 보드가 예열될 때까지 기다리세요. 계속되면 가속도계 캘리브레이션을 다시 하세요.",
    ),
    Rule(
        "ekf",
        r"ekf|ahrs",
        "EKF / attitude estimate not ready or unhealthy",
        "EKF(자세·위치 추정)가 준비되지 않았거나 불안정함",
        "Wait for the EKF to settle; if it does not, check compass and GPS health first.",
        "EKF가 안정될 때까지 기다리세요. 그래도 안 되면 컴퍼스와 GPS 상태부터 확인하세요.",
    ),
    Rule(
        "safety_switch",
        r"safety switch",
        "Hardware safety switch not pressed",
        "하드웨어 안전 스위치가 눌리지 않음",
        "Press and hold the safety switch, or disable it on purpose (BRD_SAFETY_DEFLT / BRD_SAFETYENABLE).",
        "안전 스위치를 길게 누르거나, 의도한 경우에만 BRD_SAFETY_DEFLT(구버전 BRD_SAFETYENABLE)로 끄세요.",
    ),
    Rule(
        "mode",
        r"mode not armable|not armable",
        "Current flight mode cannot be armed",
        "현재 비행 모드에서는 시동을 걸 수 없음",
        "Switch to an armable mode (e.g. STABILIZE, ALT_HOLD, LOITER) before arming.",
        "시동 전에 시동 가능한 모드(STABILIZE, ALT_HOLD, LOITER 등)로 바꾸세요.",
    ),
    Rule(
        "frame",
        r"frame class|frame type|motors",
        "Frame or motor configuration missing",
        "프레임·모터 설정 누락",
        "Set FRAME_CLASS and FRAME_TYPE for your airframe and reboot.",
        "기체에 맞게 FRAME_CLASS와 FRAME_TYPE을 설정하고 재부팅하세요.",
    ),
]

EVENT_RULES = [
    Rule(
        "radio_failsafe_event",
        r"radio failsafe(?! cleared)",
        "Radio failsafe triggered",
        "조종기 페일세이프 발생",
        "RC signal was lost. Find out why before the next flight (range, antenna, power, bind).",
        "조종기 신호가 끊겼습니다. 다음 비행 전에 원인(거리, 안테나, 전원, 바인딩)을 확인하세요.",
    ),
    Rule(
        "gcs_failsafe_event",
        r"gcs failsafe",
        "GCS failsafe events (telemetry heartbeat lost / recovered)",
        "지상국(GCS) 페일세이프 발생·해제 반복(텔레메트리 연결 끊김)",
        "The telemetry link dropped. Check the radio modem, antennas and distance; review FS_GCS_ENABLE.",
        "텔레메트리 연결이 끊겼습니다. 무선 모뎀·안테나·거리를 확인하고 FS_GCS_ENABLE 설정을 검토하세요.",
    ),
    Rule(
        "battery_failsafe_event",
        r"battery failsafe|low battery|critical battery",
        "Battery failsafe triggered",
        "배터리 페일세이프 발생",
        "The pack hit a low threshold in flight. Check capacity, sag under load and failsafe thresholds.",
        "비행 중 배터리가 기준값 아래로 떨어졌습니다. 용량, 부하 시 전압 강하, 페일세이프 기준값을 확인하세요.",
    ),
    Rule(
        "ekf_failsafe_event",
        r"ekf failsafe|ekf variance|ekf.*lane switch",
        "EKF failsafe or lane switch",
        "EKF 페일세이프 또는 추정기 전환 발생",
        "Position estimate became unreliable. Look at vibration, compass and GPS around this time.",
        "위치 추정이 불안정했습니다. 이 시점 전후의 진동·컴퍼스·GPS를 확인하세요.",
    ),
    Rule(
        "crash_event",
        r"crash",
        "Crash detected by the autopilot",
        "오토파일럿이 추락을 감지함",
        "Inspect the airframe before any further flight.",
        "다음 비행 전에 기체를 반드시 점검하세요.",
    ),
    Rule(
        "vibe_comp_event",
        r"vibration compensation",
        "Vibration compensation switched on",
        "진동 보상 기능이 켜짐",
        "Vibration was high enough for the autopilot to change its altitude estimate. Fix the vibration source.",
        "진동이 커서 오토파일럿이 고도 추정 방식을 바꿨습니다. 진동 원인을 해결하세요.",
    ),
]


def match_prearm(text: str) -> Optional[Rule]:
    body = re.sub(r"^\s*prearm:\s*", "", text, flags=re.IGNORECASE)
    for rule in PREARM_RULES:
        if rule.matches(body):
            return rule
    return None


def match_event(text: str) -> Optional[Rule]:
    for rule in EVENT_RULES:
        if rule.matches(text):
            return rule
    return None
