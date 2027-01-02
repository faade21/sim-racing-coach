from __future__ import annotations

import asyncio
import logging
import math
import socket
import struct
import time
from collections import deque
from typing import Callable, Optional

from app.config import GT7UDPSettingsState, settings
from app.models import TelemetryFrame

logger = logging.getLogger(__name__)

# Official GT7 Telemetry Salsa20 key (first 32 bytes of "Simulator Interface Packet GT7 ver 0.0")
GT7_SALSA20_KEY = b"Simulator Interface Packet GT7 v"
GT7_MAGIC = 0x47375330  # "0S7G" little-endian

# XOR masks for deriving iv2 from iv1 (at raw offset 0x40) per heartbeat packet type
GT7_IV_MASKS: dict[str, int] = {
    "A": 0xDEADBEAF,  # 296-byte standard packet
    "B": 0xDEADBEEF,  # 316-byte motion packet
    "~": 0x55FABB4F,  # 344-byte extended packet
}


def _rotl32(v: int, c: int) -> int:
    return ((v << c) & 0xFFFFFFFF) | (v >> (32 - c))


def _salsa20_core(block: list[int]) -> bytes:
    x = list(block)
    for _ in range(10):
        # Column round
        x[4] ^= _rotl32((x[0] + x[12]) & 0xFFFFFFFF, 7)
        x[8] ^= _rotl32((x[4] + x[0]) & 0xFFFFFFFF, 9)
        x[12] ^= _rotl32((x[8] + x[4]) & 0xFFFFFFFF, 13)
        x[0] ^= _rotl32((x[12] + x[8]) & 0xFFFFFFFF, 18)

        x[9] ^= _rotl32((x[5] + x[1]) & 0xFFFFFFFF, 7)
        x[13] ^= _rotl32((x[9] + x[5]) & 0xFFFFFFFF, 9)
        x[1] ^= _rotl32((x[13] + x[9]) & 0xFFFFFFFF, 13)
        x[5] ^= _rotl32((x[1] + x[13]) & 0xFFFFFFFF, 18)

        x[14] ^= _rotl32((x[10] + x[6]) & 0xFFFFFFFF, 7)
        x[2] ^= _rotl32((x[14] + x[10]) & 0xFFFFFFFF, 9)
        x[6] ^= _rotl32((x[2] + x[14]) & 0xFFFFFFFF, 13)
        x[10] ^= _rotl32((x[6] + x[2]) & 0xFFFFFFFF, 18)

        x[3] ^= _rotl32((x[15] + x[11]) & 0xFFFFFFFF, 7)
        x[7] ^= _rotl32((x[3] + x[15]) & 0xFFFFFFFF, 9)
        x[11] ^= _rotl32((x[7] + x[3]) & 0xFFFFFFFF, 13)
        x[15] ^= _rotl32((x[11] + x[7]) & 0xFFFFFFFF, 18)

        # Row round
        x[1] ^= _rotl32((x[0] + x[3]) & 0xFFFFFFFF, 7)
        x[2] ^= _rotl32((x[1] + x[0]) & 0xFFFFFFFF, 9)
        x[3] ^= _rotl32((x[2] + x[1]) & 0xFFFFFFFF, 13)
        x[0] ^= _rotl32((x[3] + x[2]) & 0xFFFFFFFF, 18)

        x[6] ^= _rotl32((x[5] + x[4]) & 0xFFFFFFFF, 7)
        x[7] ^= _rotl32((x[6] + x[5]) & 0xFFFFFFFF, 9)
        x[4] ^= _rotl32((x[7] + x[6]) & 0xFFFFFFFF, 13)
        x[5] ^= _rotl32((x[4] + x[7]) & 0xFFFFFFFF, 18)

        x[11] ^= _rotl32((x[10] + x[9]) & 0xFFFFFFFF, 7)
        x[8] ^= _rotl32((x[11] + x[10]) & 0xFFFFFFFF, 9)
        x[9] ^= _rotl32((x[8] + x[11]) & 0xFFFFFFFF, 13)
        x[10] ^= _rotl32((x[9] + x[8]) & 0xFFFFFFFF, 18)

        x[12] ^= _rotl32((x[15] + x[14]) & 0xFFFFFFFF, 7)
        x[13] ^= _rotl32((x[12] + x[15]) & 0xFFFFFFFF, 9)
        x[14] ^= _rotl32((x[13] + x[12]) & 0xFFFFFFFF, 13)
        x[15] ^= _rotl32((x[14] + x[13]) & 0xFFFFFFFF, 18)

    out = [(x[i] + block[i]) & 0xFFFFFFFF for i in range(16)]
    return struct.pack("<16I", *out)


def salsa20_xor(data: bytes, key: bytes, nonce: bytes) -> bytes:
    """Pure-Python Salsa20 stream cipher (32-byte key, 8-byte nonce) — zero external dependencies."""
    if len(key) != 32 or len(nonce) != 8:
        raise ValueError("Salsa20 requires 32-byte key and 8-byte nonce")
    k = struct.unpack("<8I", key)
    n0, n1 = struct.unpack("<2I", nonce)
    # Constants "expand 32-byte k"
    c0, c1, c2, c3 = 0x61707865, 0x3320646E, 0x79622D32, 0x6B206574

    out = bytearray(len(data))
    pos = 0
    counter = 0
    total = len(data)
    while pos < total:
        state = [
            c0, k[0], k[1], k[2],
            k[3], c1, n0, n1,
            counter & 0xFFFFFFFF, (counter >> 32) & 0xFFFFFFFF, c2, k[4],
            k[5], k[6], k[7], c3,
        ]
        ks = _salsa20_core(state)
        chunk = min(64, total - pos)
        for i in range(chunk):
            out[pos + i] = data[pos + i] ^ ks[i]
        pos += chunk
        counter += 1
    return bytes(out)


def encrypt_gt7_packet_for_test(plain: bytes, packet_type: str = "A", iv1: int = 0x12345678) -> bytes:
    """Helper for unit tests: encrypts a synthetic GT7 payload with the official Salsa20 scheme."""
    mask = GT7_IV_MASKS.get(packet_type, GT7_IV_MASKS["A"])
    iv2 = (iv1 ^ mask) & 0xFFFFFFFF
    nonce = struct.pack("<II", iv2, iv1)
    enc = bytearray(salsa20_xor(plain, GT7_SALSA20_KEY, nonce))
    # GT7 embeds iv1 unencrypted at offset 0x40 in the wire datagram
    struct.pack_into("<I", enc, 0x40, iv1)
    return bytes(enc)


GT7_MIN_PACKET_BYTES = 296
GT7_MAX_RELAY_BYTES = 344
GT7_MAX_PACKET_BYTES = 512


def decrypt_gt7_packet(raw: bytes, preferred_type: str = "A") -> Optional[bytes]:
    """
    Decrypts an incoming GT7 UDP packet (296B 'A', 316B 'B', or 344B '~').
    Tries the expected XOR mask first and falls back to the other masks automatically.
    """
    if len(raw) < GT7_MIN_PACKET_BYTES or len(raw) > GT7_MAX_PACKET_BYTES:
        return None
    iv1 = struct.unpack_from("<I", raw, 0x40)[0]

    # Build ordered mask candidates based on length + configured preferred_type
    ordered_types: list[str] = []
    if len(raw) >= 344:
        ordered_types.append("~")
    elif len(raw) >= 316:
        ordered_types.append("B")
    else:
        ordered_types.append("A")
    if preferred_type in GT7_IV_MASKS and preferred_type not in ordered_types:
        ordered_types.insert(0, preferred_type)
    for t in ("A", "B", "~"):
        if t not in ordered_types:
            ordered_types.append(t)

    for ptype in ordered_types:
        iv2 = (iv1 ^ GT7_IV_MASKS[ptype]) & 0xFFFFFFFF
        nonce = struct.pack("<II", iv2, iv1)
        dec = salsa20_xor(raw, GT7_SALSA20_KEY, nonce)
        if struct.unpack_from("<I", dec, 0x00)[0] == GT7_MAGIC:
            return dec
    return None


def parse_gt7_decrypted_packet(dec: bytes) -> Optional[dict]:
    """Extracts structured GT7 telemetry fields and SimulatorFlags (offset 0x8E) from decrypted bytes."""
    if len(dec) < 296:
        return None
    if struct.unpack_from("<I", dec, 0x00)[0] != GT7_MAGIC:
        return None

    pos_x, pos_y, pos_z = struct.unpack_from("<3f", dec, 0x04)
    rpms = struct.unpack_from("<f", dec, 0x3C)[0]
    fuel = struct.unpack_from("<f", dec, 0x44)[0]
    max_fuel = struct.unpack_from("<f", dec, 0x48)[0]
    speed_mps = struct.unpack_from("<f", dec, 0x4C)[0]
    tyre_fl, tyre_fr, tyre_rl, tyre_rr = struct.unpack_from("<4f", dec, 0x60)

    packet_id = struct.unpack_from("<i", dec, 0x70)[0]
    current_lap = struct.unpack_from("<h", dec, 0x74)[0]
    total_laps = struct.unpack_from("<h", dec, 0x76)[0]
    best_lap_ms = struct.unpack_from("<i", dec, 0x78)[0]
    last_lap_ms = struct.unpack_from("<i", dec, 0x7C)[0]
    position = struct.unpack_from("<h", dec, 0x84)[0]
    opponents_count = struct.unpack_from("<h", dec, 0x86)[0]
    max_rpm = struct.unpack_from("<H", dec, 0x8A)[0]
    flags = struct.unpack_from("<H", dec, 0x8E)[0]

    gear_byte = dec[0x90]
    raw_gear = gear_byte & 0x0F
    if raw_gear == 0:
        gear_str = "R"
    elif raw_gear >= 15:
        gear_str = "N"
    else:
        gear_str = str(raw_gear)

    throttle_byte = dec[0x91]
    brake_byte = dec[0x92]
    throttle_pct = round(throttle_byte / 2.55, 2)
    brake_pct = round(brake_byte / 2.55, 2)
    wheel_rps = struct.unpack_from("<4f", dec, 0xA4)
    tyre_radius = struct.unpack_from("<4f", dec, 0xB4)
    car_id = struct.unpack_from("<i", dec, 0x124)[0]

    # Packet B (316B) & ~ (344B) expose wheel rotation in radians at 0x128
    steer_deg = 0.0
    if len(dec) >= 316:
        wheel_rad = struct.unpack_from("<f", dec, 0x128)[0]
        if math.isfinite(wheel_rad):
            steer_deg = round(math.degrees(wheel_rad), 2)

    # Compute per-wheel braking & acceleration slip from Packet A wheel_rps (0xA4, rad/s) & tyre_radius (0xB4, m):
    # - Braking slip: (v_car - v_wheel) / v_car (positive = lockup / ABS)
    # - Accel slip:   (v_wheel - v_car) / v_car * 100 (positive = wheelspin against ground speed -> works on AWD too!)
    max_brake_slip: Optional[float] = None
    max_accel_slip_pct: Optional[float] = None
    if math.isfinite(speed_mps) and speed_mps >= 5.5:
        brake_slips: list[float] = []
        accel_slips: list[float] = []
        for rps, rad in zip(wheel_rps, tyre_radius):
            if math.isfinite(rps) and math.isfinite(rad) and 0.12 <= rad <= 0.75:
                wheel_mps = abs(rps) * rad
                brake_slips.append(max(0.0, (speed_mps - wheel_mps) / speed_mps))
                if speed_mps >= 8.0 and throttle_pct >= 45.0:
                    accel_slips.append(max(0.0, (wheel_mps - speed_mps) / speed_mps) * 100.0)
        if brake_slips:
            max_brake_slip = max(brake_slips)
        if accel_slips:
            max_accel_slip_pct = round(min(100.0, max(accel_slips)), 2)

    # Packet ~ (344B) exposes filtered/assisted throttle (0x13C) & brake output (0x13D):
    # Note: 0x13D also includes GT7's DualSense controller smoothing ramp, so NEVER trigger ABS on
    # bilateral abs(brake - actuated) differences or release ramps (actuated > brake).
    # Require one-sided pressure reduction (brake > actuated) confirmed by genuine wheel braking slip,
    # OR strong wheel braking slip directly (>=14%, which also works on Packet A/B).
    tc_active = bool(flags & (1 << 11))
    abs_active = False
    brake_cut = 0
    if len(dec) >= 344:
        raw_throttle_byte = dec[0x13C]
        actuated_brake_byte = dec[0x13D]
        if actuated_brake_byte > 0:
            brake_cut = brake_byte - actuated_brake_byte
        if raw_throttle_byte >= 35 and (raw_throttle_byte - throttle_byte) >= 12 and speed_mps > 3.0:
            tc_active = True

    if math.isfinite(speed_mps) and speed_mps >= 5.5:
        if max_brake_slip is not None:
            if (brake_byte >= 51 and max_brake_slip >= 0.14) or (
                brake_byte >= 76 and brake_cut >= 24 and max_brake_slip >= 0.06
            ):
                abs_active = True
        elif brake_byte >= 76 and brake_cut >= 26:
            # Fallback when wheel speed/radius channels are unpopulated (e.g. minimal Packet ~ fixtures)
            abs_active = True

    return {
        "packet_id": packet_id,
        "pos_x": float(pos_x),
        "pos_y": float(pos_y),
        "pos_z": float(pos_z),
        "rpms": max(0.0, float(rpms)),
        "max_rpm": float(max_rpm) if max_rpm > 100 else 8500.0,
        "fuel": max(0.0, float(fuel)),
        "max_fuel": max(0.0, float(max_fuel)),
        "speed_kmh": max(0.0, float(speed_mps) * 3.6),
        "tyre_temp_fl": float(tyre_fl),
        "tyre_temp_fr": float(tyre_fr),
        "tyre_temp_rl": float(tyre_rl),
        "tyre_temp_rr": float(tyre_rr),
        "current_lap": max(0, int(current_lap)),
        "total_laps": max(0, int(total_laps)),
        "best_lap_time_s": round(best_lap_ms / 1000.0, 4) if best_lap_ms > 0 else 0.0,
        "last_lap_time_s": round(last_lap_ms / 1000.0, 4) if last_lap_ms > 0 else 0.0,
        "position": max(0, int(position)),
        "opponents_count": max(0, int(opponents_count)),
        "gear": gear_str,
        "throttle": throttle_pct,
        "brake": brake_pct,
        "steer_deg": steer_deg,
        "car_id": str(car_id) if car_id > 0 else "",
        # Authentic GT7 SimulatorFlags (offset 0x8E)
        "car_on_track": bool(flags & (1 << 0)),
        "is_paused": bool(flags & (1 << 1)),
        "is_loading": bool(flags & (1 << 2)),
        "in_gear": bool(flags & (1 << 3)),
        "rev_limiter": bool(flags & (1 << 5)),
        "handbrake": bool(flags & (1 << 6)),
        "asm_active": bool(flags & (1 << 10)),
        "tc_active": tc_active,
        "abs_active": abs_active,
        "accel_slip_pct": max_accel_slip_pct,
        "raw_flags": flags,
        "packet_size": len(dec),
    }


class _GT7DatagramProtocol(asyncio.DatagramProtocol):
    def __init__(self, receiver: "GT7NativeUDPReceiver") -> None:
        self.receiver = receiver

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self.receiver.handle_raw_datagram(data, addr)


class GT7NativeUDPReceiver:
    """
    Native Gran Turismo 7 UDP receiver & zero-copy 1:1 UDP relay.
    - PlayStation acts as Single Source of Truth (Port 33739 heartbeat -> Port 33740 receive).
    - Optionally forwards EVERY raw encrypted UDP datagram unmodified to SimHub (or any 3rd-party app)
      before decoding, so Bass Shakers / SimHub Dashes keep working at full 60Hz!
    - Decodes Salsa20 packets (296B/316B/344B) including authentic Paused / CarOnTrack / Loading flags
      and injects clean TelemetryFrames directly into the Coach pipeline.
    """

    def __init__(self, on_frame: Callable[[TelemetryFrame], None]) -> None:
        self.on_frame = on_frame
        self._cfg: GT7UDPSettingsState = settings.get_gt7_udp_settings()
        self._transport: Optional[asyncio.DatagramTransport] = None
        self._heartbeat_task: Optional[asyncio.Task] = None
        self._relay_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._hb_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        self._packet_times: deque[float] = deque(maxlen=180)
        self._fwd_times: deque[float] = deque(maxlen=180)
        self._total_packets: int = 0
        self._total_forwarded: int = 0
        self._last_packet_mono: float = 0.0
        self._last_packet_size: int = 0
        self._last_error: str = ""
        self._last_sender_ip: str = ""

        # Live GT7 state flags & pause-free monotonic lap clock
        self._car_on_track: bool = False
        self._is_paused: bool = False
        self._is_loading: bool = False
        self._last_packet_id: int = -1
        self._last_lap_num: int = 0
        self._lap_elapsed_s: float = 0.0
        self._last_active_mono: float = 0.0

        # GT7 mid-race pit-stop cutscene tracker (distinguishes genuine pit cutscenes from user Pause!)
        self._last_on_track_pos: Optional[tuple[float, float]] = None
        self._last_on_track_fuel: float = 0.0
        self._last_on_track_lap: int = 0
        self._cutscene_started_mono: float = 0.0
        self._saw_pause_during_gap: bool = False
        self._pit_lane_until_mono: float = 0.0

    @property
    def is_enabled(self) -> bool:
        return bool(self._cfg.enabled)

    @property
    def is_connected(self) -> bool:
        return self._cfg.enabled and (time.monotonic() - self._last_packet_mono) < 3.0

    @property
    def is_car_on_track(self) -> bool:
        return self.is_connected and self._car_on_track

    @property
    def is_listening(self) -> bool:
        return self._transport is not None and not self._transport.is_closing()

    async def start(self) -> None:
        self._cfg = settings.get_gt7_udp_settings()
        if not self._cfg.enabled:
            self._last_error = ""
            return
        await self._open_socket_and_heartbeat()

    async def stop(self) -> None:
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except asyncio.CancelledError:
                pass
            self._heartbeat_task = None
        if self._transport:
            self._transport.close()
            self._transport = None

    async def reconfigure(self, new_cfg: GT7UDPSettingsState) -> None:
        await self.stop()
        self._cfg = new_cfg
        self._last_error = ""
        self._reset_lap_clock()
        if self._cfg.enabled:
            await self._open_socket_and_heartbeat()

    def _reset_lap_clock(self) -> None:
        self._last_packet_id = -1
        self._last_lap_num = 0
        self._lap_elapsed_s = 0.0
        self._last_active_mono = 0.0
        self._last_on_track_pos = None
        self._last_on_track_fuel = 0.0
        self._last_on_track_lap = 0
        self._cutscene_started_mono = 0.0
        self._saw_pause_during_gap = False
        self._pit_lane_until_mono = 0.0

    async def _open_socket_and_heartbeat(self) -> None:
        loop = asyncio.get_running_loop()
        try:
            self._transport, _ = await loop.create_datagram_endpoint(
                lambda: _GT7DatagramProtocol(self),
                local_addr=("0.0.0.0", int(self._cfg.listen_port)),
            )
            self._last_error = ""
            logger.info(
                "GT7 Native UDP listening on 0.0.0.0:%s (PS=%s:%s, type='%s', relay=%s -> %s:%s)",
                self._cfg.listen_port,
                self._cfg.playstation_ip or "(wait)",
                self._cfg.heartbeat_port,
                self._cfg.packet_type,
                self._cfg.forward_enabled,
                self._cfg.forward_host,
                self._cfg.forward_port,
            )
            self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
        except OSError as exc:
            self._last_error = (
                f"UDP-Port {self._cfg.listen_port} belegt oder nicht erreichbar ({exc}). "
                "Prüfe, ob SimHub noch auf demselben Port lauscht."
            )
            logger.warning("GT7 Native UDP failed to bind port %s: %s", self._cfg.listen_port, exc)

    def _send_heartbeat_once(self) -> None:
        ps_ip = (self._cfg.playstation_ip or "").strip()
        if not ps_ip:
            return
        payload = (self._cfg.packet_type or "A").encode("ascii")[:1] or b"A"
        try:
            self._hb_sock.sendto(payload, (ps_ip, int(self._cfg.heartbeat_port)))
        except OSError as exc:
            self._last_error = f"Heartbeat an {ps_ip}:{self._cfg.heartbeat_port} fehlgeschlagen: {exc}"

    async def _heartbeat_loop(self) -> None:
        # Send heartbeat every 1.0s while connecting / every 1.5s while streaming (GT7 requires >= 1 per 10s)
        while True:
            try:
                self._send_heartbeat_once()
                await asyncio.sleep(1.5 if self.is_connected else 1.0)
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.debug("GT7 heartbeat loop warning: %s", exc)
                await asyncio.sleep(2.0)

    def handle_raw_datagram(self, data: bytes, addr: tuple[str, int] = ("", 0)) -> None:
        if len(data) > GT7_MAX_PACKET_BYTES:
            return
        now = time.monotonic()
        self._last_packet_mono = now
        self._last_packet_size = len(data)
        self._total_packets += 1
        self._packet_times.append(now)
        if addr and addr[0]:
            self._last_sender_ip = addr[0]

        # 1. ZERO-COPY 1:1 UDP RELAY (before decryption — only for valid GT7 packet sizes 296..344B)
        if (
            GT7_MIN_PACKET_BYTES <= len(data) <= GT7_MAX_RELAY_BYTES
            and self._cfg.forward_enabled
            and self._cfg.forward_host.strip()
            and self._cfg.forward_port > 0
        ):
            # Safety guard: never forward into our own listen port on loopback!
            fwd_host = self._cfg.forward_host.strip()
            fwd_port = int(self._cfg.forward_port)
            is_self_loop = fwd_port == int(self._cfg.listen_port) and fwd_host in ("127.0.0.1", "localhost", "0.0.0.0")
            if not is_self_loop:
                try:
                    self._relay_sock.sendto(data, (fwd_host, fwd_port))
                    self._total_forwarded += 1
                    self._fwd_times.append(now)
                except OSError as exc:
                    self._last_error = f"UDP-Weiterleitung an {fwd_host}:{fwd_port} fehlgeschlagen: {exc}"

        # 2. Decrypt & decode GT7 telemetry packet
        dec = decrypt_gt7_packet(data, preferred_type=self._cfg.packet_type)
        if dec is None:
            return
        parsed = parse_gt7_decrypted_packet(dec)
        if parsed is None:
            return

        # Ignore out-of-order / duplicate packets
        pid = parsed["packet_id"]
        if self._last_packet_id >= 0 and pid <= self._last_packet_id and (self._last_packet_id - pid) < 1000:
            return
        self._last_packet_id = pid

        self._car_on_track = parsed["car_on_track"]
        self._is_paused = parsed["is_paused"]
        self._is_loading = parsed["is_loading"]

        # Do not feed frames while in menu/loading screens or while paused!
        # Holding last_active_mono keeps lap_elapsed_s 100% immune to GT7 pauses!
        if self._is_paused:
            self._saw_pause_during_gap = True
            self._last_active_mono = 0.0
            return
        if self._is_loading or not self._car_on_track:
            # Track potential mid-race pit-stop cutscene (only when previously on track on Lap >= 2 without Pause)
            if self._last_on_track_lap >= 2 and self._cutscene_started_mono == 0.0 and not self._saw_pause_during_gap:
                self._cutscene_started_mono = now
            self._last_active_mono = 0.0
            return

        cur_lap = parsed["current_lap"]

        # Detect return from a genuine GT7 pit-stop cutscene (e.g. tyre-only stop OR refuel):
        # Must NOT have been a user Pause (unless fuel actually increased!), must stay on same/next lap >= 2,
        # and resume at pit-exit speed (<= 95 km/h) with either a >= 40m cutscene teleport or fuel gain >= 1.5 L.
        if self._last_on_track_lap >= 2 and cur_lap in (self._last_on_track_lap, self._last_on_track_lap + 1):
            fuel_jumped = parsed["fuel"] > (self._last_on_track_fuel + 1.5)
            pos_jump_m = (
                math.hypot(parsed["pos_x"] - self._last_on_track_pos[0], parsed["pos_z"] - self._last_on_track_pos[1])
                if self._last_on_track_pos is not None
                else 0.0
            )
            cutscene_dur = (now - self._cutscene_started_mono) if self._cutscene_started_mono > 0.0 else 0.0
            is_pit_cutscene = (
                (not self._saw_pause_during_gap and 2.0 <= cutscene_dur <= 45.0 and parsed["speed_kmh"] <= 95.0 and (pos_jump_m >= 40.0 or fuel_jumped))
                or (fuel_jumped and parsed["speed_kmh"] <= 105.0)
            )
            if is_pit_cutscene:
                self._pit_lane_until_mono = now + 6.0
                logger.info(
                    "Detected GT7 pit-stop cutscene exit on lap #%s (dur=%.1fs, jump=%.0fm, fuel_jump=%s, speed=%.0f km/h)",
                    cur_lap,
                    cutscene_dur,
                    pos_jump_m,
                    fuel_jumped,
                    parsed["speed_kmh"],
                )

        self._cutscene_started_mono = 0.0
        self._saw_pause_during_gap = False
        self._last_on_track_pos = (parsed["pos_x"], parsed["pos_z"])
        self._last_on_track_fuel = parsed["fuel"]
        self._last_on_track_lap = cur_lap

        in_pit_lane = now < self._pit_lane_until_mono and parsed["speed_kmh"] <= 110.0
        if parsed["speed_kmh"] > 110.0:
            self._pit_lane_until_mono = 0.0

        if cur_lap != self._last_lap_num:
            self._lap_elapsed_s = 0.0
            self._last_lap_num = cur_lap
        elif self._last_active_mono > 0.0:
            dt = now - self._last_active_mono
            if 0.0 < dt < 0.5:
                self._lap_elapsed_s += dt
        self._last_active_mono = now

        completed_laps = max(0, cur_lap - 1)
        total_laps = parsed["total_laps"]
        remaining_laps = max(0, total_laps - completed_laps) if total_laps > 0 else 0
        is_race = total_laps > 0 and parsed["opponents_count"] > 1

        frame = TelemetryFrame(
            ts_ms=int(time.time() * 1000),
            game="GranTurismo7",
            session_type="Race" if is_race else "Practice",
            track_id="GT7_NATIVE",
            track_name="GT7_NATIVE",
            car_id=parsed["car_id"],
            car_model=parsed["car_id"],
            current_lap=cur_lap,
            completed_laps=completed_laps,
            current_lap_time_s=round(self._lap_elapsed_s, 4),
            last_lap_time_s=parsed["last_lap_time_s"],
            best_lap_time_s=parsed["best_lap_time_s"],
            is_lap_valid=True,
            is_in_pit_lane=in_pit_lane,
            session_is_race=is_race,
            session_limited_by_laps=total_laps > 0,
            total_laps=total_laps,
            remaining_laps=remaining_laps,
            flag_checkered=bool(is_race and total_laps > 0 and cur_lap > total_laps),
            flag_green=bool(parsed["car_on_track"] and not (is_race and total_laps > 0 and cur_lap > total_laps)),
            position=parsed["position"],
            opponents_count=parsed["opponents_count"],
            pos_x=parsed["pos_x"],
            pos_y=parsed["pos_y"],
            pos_z=parsed["pos_z"],
            speed_kmh=parsed["speed_kmh"],
            throttle=parsed["throttle"],
            brake=parsed["brake"],
            gear=parsed["gear"],
            rpms=parsed["rpms"],
            max_rpm=parsed["max_rpm"],
            steer_angle_deg=parsed["steer_deg"] if parsed["packet_size"] >= 316 else None,
            abs_active=1 if parsed["abs_active"] else 0,
            tc_active=1 if parsed["tc_active"] else 0,
            accel_slip_pct=parsed["accel_slip_pct"],
            fuel=parsed["fuel"],
            max_fuel=parsed["max_fuel"],
            tyre_temp_fl=parsed["tyre_temp_fl"],
            tyre_temp_fr=parsed["tyre_temp_fr"],
            tyre_temp_rl=parsed["tyre_temp_rl"],
            tyre_temp_rr=parsed["tyre_temp_rr"],
        )
        self.on_frame(frame)

    def get_status_dict(self) -> dict:
        now = time.monotonic()
        recent_rx = [t for t in self._packet_times if now - t <= 2.0]
        recent_tx = [t for t in self._fwd_times if now - t <= 2.0]
        return {
            **self._cfg.model_dump(),
            "listening": self.is_listening,
            "connected": self.is_connected,
            "packets_per_sec": round(len(recent_rx) / 2.0, 1),
            "forwarded_per_sec": round(len(recent_tx) / 2.0, 1),
            "total_packets": self._total_packets,
            "total_forwarded": self._total_forwarded,
            "last_packet_size": self._last_packet_size,
            "last_sender_ip": self._last_sender_ip,
            "car_on_track": self._car_on_track if self.is_connected else False,
            "is_paused": self._is_paused if self.is_connected else False,
            "is_loading": self._is_loading if self.is_connected else False,
            "error": self._last_error,
        }
