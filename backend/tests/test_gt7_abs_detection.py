from __future__ import annotations

import struct

from app.ingest.gt7_udp_receiver import (
    GT7_MAGIC,
    parse_gt7_decrypted_packet,
)


def _make_gt7_packet(
    *,
    size: int = 344,
    speed_mps: float = 50.0,
    brake_byte: int = 0,
    actuated_brake_byte: int = 0,
    wheel_slips: tuple[float, float, float, float] | None = (0.0, 0.0, 0.0, 0.0),
    tyre_radius: float = 0.33,
) -> bytes:
    buf = bytearray(size)
    struct.pack_into("<I", buf, 0x00, GT7_MAGIC)
    struct.pack_into("<f", buf, 0x4C, speed_mps)
    struct.pack_into("<i", buf, 0x70, 500)
    struct.pack_into("<H", buf, 0x8E, 0x0001)  # CarOnTrack
    buf[0x90] = 4
    buf[0x92] = brake_byte & 0xFF
    if wheel_slips is not None:
        # GT7 reports negative wheel_rps while moving forward -> verify abs() handling
        rps_vals = [-(speed_mps * (1.0 - s) / tyre_radius) for s in wheel_slips]
        struct.pack_into("<4f", buf, 0xA4, *rps_vals)
        struct.pack_into("<4f", buf, 0xB4, tyre_radius, tyre_radius, tyre_radius, tyre_radius)
    if size >= 344:
        buf[0x13D] = actuated_brake_byte & 0xFF
    return bytes(buf)


def test_controller_smoothing_ramp_on_apply_and_release_does_not_trigger_false_abs() -> None:
    # 1. Moderate controller brake apply where 0x13D lags behind 0x92 due to trigger smoothing, but wheels roll cleanly (2% slip)
    pkt_apply = _make_gt7_packet(
        speed_mps=45.0,
        brake_byte=110,          # ~43% L2 trigger
        actuated_brake_byte=80,  # ~31% smoothed ramp (30 byte diff!)
        wheel_slips=(0.02, 0.02, 0.01, 0.01),
    )
    parsed = parse_gt7_decrypted_packet(pkt_apply)
    assert parsed is not None
    assert parsed["abs_active"] is False

    # 2. Brake release ramp where 0x13D is STILL HIGHER than 0x92 (previously triggered via abs()!)
    pkt_release = _make_gt7_packet(
        speed_mps=35.0,
        brake_byte=90,
        actuated_brake_byte=145,
        wheel_slips=(0.08, 0.07, 0.04, 0.04),
    )
    parsed_rel = parse_gt7_decrypted_packet(pkt_release)
    assert parsed_rel is not None
    assert parsed_rel["abs_active"] is False

    # 3. Light trail-braking (15% brake) with small smoothing lag must NEVER trigger ABS
    pkt_light = _make_gt7_packet(
        speed_mps=30.0,
        brake_byte=38,
        actuated_brake_byte=25,
        wheel_slips=(0.03, 0.03, 0.02, 0.02),
    )
    parsed_light = parse_gt7_decrypted_packet(pkt_light)
    assert parsed_light is not None
    assert parsed_light["abs_active"] is False


def test_genuine_abs_triggers_on_onesided_cut_with_wheel_slip_or_strong_lockup() -> None:
    # 1. Heavy braking with real ABS modulation: 0x13D cut by ~15% AND front tire enters 8% braking slip
    pkt_abs = _make_gt7_packet(
        speed_mps=55.0,
        brake_byte=240,
        actuated_brake_byte=200,
        wheel_slips=(0.08, 0.07, 0.03, 0.03),
    )
    parsed_abs = parse_gt7_decrypted_packet(pkt_abs)
    assert parsed_abs is not None
    assert parsed_abs["abs_active"] is True

    # 2. Strong wheel braking slip (>=14%) detects ABS / lockup even on Packet A/B (296B, no 0x13D)
    pkt_a_lockup = _make_gt7_packet(
        size=296,
        speed_mps=48.0,
        brake_byte=210,
        wheel_slips=(0.16, 0.05, 0.03, 0.03),
    )
    parsed_a = parse_gt7_decrypted_packet(pkt_a_lockup)
    assert parsed_a is not None
    assert parsed_a["abs_active"] is True

    # 3. Almost stationary (<20 km/h): never report false ABS even if wheels are stopped
    pkt_slow = _make_gt7_packet(
        speed_mps=3.0,
        brake_byte=220,
        actuated_brake_byte=160,
        wheel_slips=(0.50, 0.50, 0.50, 0.50),
    )
    parsed_slow = parse_gt7_decrypted_packet(pkt_slow)
    assert parsed_slow is not None
    assert parsed_slow["abs_active"] is False
