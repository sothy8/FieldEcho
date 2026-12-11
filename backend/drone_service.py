"""E88 Pro (B09H2626X4) Wi-Fi FPV drone bridge + Demo simulation service."""

from __future__ import annotations

import asyncio
import io
import os
import socket
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import cv2
import numpy as np
from PIL import Image

try:
    from bleak import BleakClient, BleakScanner
except ImportError:  # pragma: no cover - optional at import time
    BleakClient = None  # type: ignore[assignment]
    BleakScanner = None  # type: ignore[assignment]

ROOT_DIR = Path(__file__).resolve().parent.parent
DATASET_TRAIN_DIR = ROOT_DIR / "dataset" / "train_images"

DRONE_PRESETS: dict[str, dict[str, Any]] = {
    "e88_wifi_uav": {
        "name": "E88 Pro (WiFi UAV / FLOW)",
        "ip": "192.168.1.1",
        "udp_port": 8800,
        "rtsp_url": "rtsp://192.168.1.1:7070/webcam",
        "protocol": "wifi_uav_8byte",
    },
    "e88_legacy": {
        "name": "E88 / E58 Variant (192.168.0.1)",
        "ip": "192.168.0.1",
        "udp_port": 8090,
        "rtsp_url": "rtsp://192.168.0.1:7070/webcam",
        "protocol": "wifi_uav_8byte",
    },
    "e88_custom": {
        "name": "Custom E88 / RTSP",
        "ip": "192.168.1.1",
        "udp_port": 8800,
        "rtsp_url": "rtsp://192.168.1.1:7070/webcam",
        "protocol": "wifi_uav_8byte",
    },
}


@dataclass
class ControlState:
    roll: float = 0.0       # -1.0 (left) to +1.0 (right)
    pitch: float = 0.0      # -1.0 (back) to +1.0 (forward)
    throttle: float = 0.0   # -1.0 (down) to +1.0 (up)
    yaw: float = 0.0        # -1.0 (CCW) to +1.0 (CW)
    flags: int = 0
    flag_until: float = 0.0


@dataclass
class TelemetryState:
    mode: str = "demo"  # "demo" | "live"
    connected: bool = True
    flying: bool = False
    battery_pct: float = 94.0
    altitude_m: float = 0.0
    signal_dbm: int = -48
    video_fps: float = 24.0
    video_source: str = "Demo Paddy Field Feed"
    last_error: str = ""
    packets_sent: int = 0
    preset: str = "e88_wifi_uav"
    ip: str = "192.168.1.1"
    udp_port: int = 8800
    rtsp_url: str = "rtsp://192.168.1.1:7070/webcam"
    ble_address: str = ""
    ble_name: str = ""
    ble_write_uuid: str = ""
    ble_notify_uuid: str = ""
    pan_x: float = 0.0
    pan_y: float = 0.0
    zoom: float = 1.0


class DroneService:
    """Manages E88 Pro UDP flight control, RTSP video stream, and Demo Simulation Mode."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.control = ControlState()
        preset = os.getenv("DRONE_PRESET", "e88_wifi_uav").strip() or "e88_wifi_uav"
        preset_cfg = DRONE_PRESETS.get(preset, DRONE_PRESETS["e88_wifi_uav"])
        mode = os.getenv("DRONE_MODE", "demo").strip().lower() or "demo"
        ip = os.getenv("DRONE_IP", preset_cfg["ip"]).strip() or preset_cfg["ip"]
        udp_port = int(os.getenv("DRONE_UDP_PORT", str(preset_cfg["udp_port"])))
        rtsp_url = os.getenv("DRONE_RTSP_URL", preset_cfg["rtsp_url"]).strip() or preset_cfg["rtsp_url"]
        ble_address = os.getenv("DRONE_BLE_ADDRESS", "").strip()
        ble_name = os.getenv("DRONE_BLE_NAME", "").strip()
        ble_write_uuid = os.getenv("DRONE_BLE_WRITE_UUID", "").strip()
        ble_notify_uuid = os.getenv("DRONE_BLE_NOTIFY_UUID", "").strip()
        valid_mode = mode if mode in ("demo", "live", "ble") else "demo"
        self.telemetry = TelemetryState(
            mode=valid_mode,
            connected=(valid_mode == "demo"),
            video_source=(
                f"BLE: {ble_name or ble_address or 'Not configured'}"
                if valid_mode == "ble"
                else (rtsp_url if valid_mode == "live" else "Demo Paddy Field Feed")
            ),
            preset=preset,
            ip=ip,
            udp_port=udp_port,
            rtsp_url=rtsp_url,
            ble_address=ble_address,
            ble_name=ble_name,
            ble_write_uuid=ble_write_uuid,
            ble_notify_uuid=ble_notify_uuid,
        )

        self._running = True
        self._udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._udp_sock.setblocking(False)

        self._latest_frame_jpg: bytes | None = None
        self._demo_samples: list[dict[str, str]] = self._discover_demo_samples()
        self._active_demo_index = 0
        self._base_demo_img: np.ndarray | None = None
        self._custom_uploaded_img: np.ndarray | None = None

        self._load_demo_sample(0)

        self._control_thread = threading.Thread(target=self._control_loop, daemon=True)
        self._ble_thread = threading.Thread(target=self._ble_loop_runner, daemon=True)
        self._video_thread = threading.Thread(target=self._video_loop, daemon=True)
        self._control_thread.start()
        self._ble_thread.start()
        self._video_thread.start()

    @staticmethod
    def _discover_demo_samples() -> list[dict[str, str]]:
        target_classes = [
            ("bacterial_leaf_blight", "Bacterial Leaf Blight"),
            ("bacterial_leaf_streak", "Bacterial Leaf Streak"),
            ("bacterial_panicle_blight", "Bacterial Panicle Blight"),
            ("blast", "Rice Blast"),
            ("brown_spot", "Brown Spot"),
            ("downy_mildew", "Downy Mildew"),
            ("hispa", "Rice Hispa"),
            ("tungro", "Tungro"),
            ("normal", "Healthy Leaf (Normal)"),
        ]
        samples: list[dict[str, str]] = []
        if not DATASET_TRAIN_DIR.exists():
            return samples

        for folder, display in target_classes:
            class_dir = DATASET_TRAIN_DIR / folder
            if not class_dir.is_dir():
                continue
            imgs = sorted(
                p for p in class_dir.iterdir()
                if p.suffix.lower() in {".jpg", ".jpeg", ".png"}
            )[:2]
            for idx, p in enumerate(imgs, start=1):
                samples.append({
                    "id": f"{folder}_{idx}",
                    "label": f"{display} #{idx}",
                    "folder": folder,
                    "path": str(p),
                })
        return samples

    def get_demo_samples(self) -> list[dict[str, str]]:
        return [{"id": s["id"], "label": s["label"]} for s in self._demo_samples]

    def _load_demo_sample(self, index: int) -> None:
        if not self._demo_samples:
            # Fallback synthetic green frame if dataset folder is missing
            img = np.zeros((720, 960, 3), dtype=np.uint8)
            img[:, :] = (45, 110, 50)
            self._base_demo_img = img
            return
        index = index % len(self._demo_samples)
        self._active_demo_index = index
        self._custom_uploaded_img = None
        sample = self._demo_samples[index]
        img = cv2.imread(sample["path"])
        if img is not None:
            # Upscale cleanly to a 960x720 canvas for crisp cropping demo
            self._base_demo_img = cv2.resize(img, (960, 720), interpolation=cv2.INTER_CUBIC)
            self.telemetry.video_source = f"Demo: {sample['label']}"

    def select_demo_sample(self, sample_id: str) -> bool:
        for i, s in enumerate(self._demo_samples):
            if s["id"] == sample_id:
                with self._lock:
                    self.telemetry.mode = "demo"
                    self.telemetry.connected = True
                    self.telemetry.pan_x = 0.0
                    self.telemetry.pan_y = 0.0
                    self.telemetry.zoom = 1.0
                    self._load_demo_sample(i)
                return True
        return False

    def set_uploaded_frame(self, image_bytes: bytes, source_name: str = "Uploaded Leaf Photo") -> None:
        pil_img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        arr = np.array(pil_img)[:, :, ::-1].copy()  # RGB -> BGR
        # Fit into max 1280x960 preserving aspect ratio
        h, w = arr.shape[:2]
        scale = min(1280 / max(w, 1), 960 / max(h, 1))
        if scale != 1.0:
            arr = cv2.resize(arr, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
        with self._lock:
            self._custom_uploaded_img = arr
            self.telemetry.mode = "demo"
            self.telemetry.connected = True
            self.telemetry.video_source = source_name
            self.telemetry.pan_x = 0.0
            self.telemetry.pan_y = 0.0
            self.telemetry.zoom = 1.0

    @staticmethod
    def _to_byte(val: float) -> int:
        # Map [-1.0, +1.0] -> [0, 255] with center at 128
        clamped = max(-1.0, min(1.0, val))
        return max(0, min(255, int(round(128 + clamped * 127))))

    def _build_e88_packet(self) -> bytes:
        """Build 8-byte WiFi-UAV / E88 Pro UDP control packet with XOR checksum."""
        now = time.time()
        flags = self.control.flags if now < self.control.flag_until else 0
        roll = self._to_byte(self.control.roll)
        pitch = self._to_byte(self.control.pitch)
        throttle = self._to_byte(self.control.throttle)
        yaw = self._to_byte(self.control.yaw)

        # Standard 8-byte WiFi-UAV frame: [0x66, roll, pitch, throttle, yaw, flags, xor, 0x99]
        checksum = roll ^ pitch ^ throttle ^ yaw ^ flags
        return bytes([0x66, roll, pitch, throttle, yaw, flags, checksum, 0x99])

    def probe_connection(self, ip: str, udp_port: int, rtsp_url: str) -> dict[str, Any]:
        """Honest network check for E88 Pro Wi-Fi hotspot reachability."""
        parsed = urlparse(rtsp_url)
        rtsp_host = parsed.hostname or ip
        rtsp_port = parsed.port or 7070

        rtsp_reachable = False
        rtsp_msg = ""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(1.5)
        try:
            sock.connect((rtsp_host, rtsp_port))
            rtsp_reachable = True
            rtsp_msg = f"RTSP port {rtsp_host}:{rtsp_port} is open."
        except OSError as exc:
            rtsp_msg = f"RTSP port {rtsp_host}:{rtsp_port} unreachable ({exc})."
        finally:
            sock.close()

        udp_sent = False
        udp_msg = ""
        try:
            pkt = self._build_e88_packet()
            self._udp_sock.sendto(pkt, (ip, int(udp_port)))
            udp_sent = True
            udp_msg = f"UDP control packet sent to {ip}:{udp_port}."
        except OSError as exc:
            udp_msg = f"UDP send failed ({exc})."

        hint = (
            "Drone detected on network! You can switch to Live Mode."
            if rtsp_reachable
            else (
                f"Cannot reach drone at {ip}. Make sure your computer/phone is connected to the "
                "E88 Pro Wi-Fi hotspot (usually named FLOW-xxxxxx or WiFi_4K_xxxxxx)."
            )
        )
        return {
            "rtsp_reachable": rtsp_reachable,
            "udp_sent": udp_sent,
            "rtsp_detail": rtsp_msg,
            "udp_detail": udp_msg,
            "hint": hint,
        }

    async def scan_ble_devices(self, timeout: float = 5.0) -> list[dict[str, Any]]:
        """Scan nearby Bluetooth Low Energy devices."""
        if BleakScanner is None:
            raise RuntimeError("bleak is not installed. Run: python3 -m pip install bleak")
        discovered = await BleakScanner.discover(timeout=timeout, return_adv=True)
        devices: list[dict[str, Any]] = []
        for dev, adv in discovered.values():
            name = (dev.name or adv.local_name or "").strip()
            devices.append({
                "address": dev.address,
                "name": name or "Unnamed BLE Device",
                "rssi": adv.rssi,
                "service_uuids": list(adv.service_uuids or []),
            })
        devices.sort(key=lambda d: d["rssi"] if d["rssi"] is not None else -999, reverse=True)
        return devices

    async def inspect_ble_device(self, address: str) -> dict[str, Any]:
        """Connect to a BLE device and list its GATT services and characteristics."""
        if BleakClient is None:
            raise RuntimeError("bleak is not installed. Run: python3 -m pip install bleak")
        async with BleakClient(address, timeout=10.0) as client:
            services_out: list[dict[str, Any]] = []
            for svc in client.services:
                chars_out = [
                    {
                        "uuid": ch.uuid,
                        "description": ch.description,
                        "properties": list(ch.properties),
                    }
                    for ch in svc.characteristics
                ]
                services_out.append({
                    "uuid": svc.uuid,
                    "description": svc.description,
                    "characteristics": chars_out,
                })
            return {"address": address, "services": services_out}

    def configure_live(
        self,
        mode: str,
        preset: str = "e88_wifi_uav",
        ip: str | None = None,
        udp_port: int | None = None,
        rtsp_url: str | None = None,
        ble_address: str | None = None,
        ble_name: str | None = None,
        ble_write_uuid: str | None = None,
        ble_notify_uuid: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            self.telemetry.mode = mode
            self.telemetry.preset = preset
            preset_cfg = DRONE_PRESETS.get(preset, DRONE_PRESETS["e88_wifi_uav"])
            self.telemetry.ip = ip or preset_cfg["ip"]
            self.telemetry.udp_port = int(udp_port or preset_cfg["udp_port"])
            self.telemetry.rtsp_url = rtsp_url if rtsp_url is not None else preset_cfg["rtsp_url"]
            if ble_address is not None:
                self.telemetry.ble_address = ble_address.strip()
            if ble_name is not None:
                self.telemetry.ble_name = ble_name.strip()
            if ble_write_uuid is not None:
                self.telemetry.ble_write_uuid = ble_write_uuid.strip()
            if ble_notify_uuid is not None:
                self.telemetry.ble_notify_uuid = ble_notify_uuid.strip()
            self.telemetry.last_error = ""

            if mode == "demo":
                self.telemetry.connected = True
                self.telemetry.video_source = "Demo Paddy Field Feed"
            elif mode == "ble":
                self.telemetry.connected = False
                label = self.telemetry.ble_name or self.telemetry.ble_address or "Select BLE device"
                self.telemetry.video_source = f"BLE Control: {label}"
            else:
                self.telemetry.connected = False
                self.telemetry.video_source = self.telemetry.rtsp_url
        return self.get_status()

    def set_controls(self, roll: float, pitch: float, throttle: float, yaw: float) -> None:
        with self._lock:
            self.control.roll = max(-1.0, min(1.0, float(roll)))
            self.control.pitch = max(-1.0, min(1.0, float(pitch)))
            self.control.throttle = max(-1.0, min(1.0, float(throttle)))
            self.control.yaw = max(-1.0, min(1.0, float(yaw)))

    def send_command(self, action: str) -> dict[str, Any]:
        with self._lock:
            now = time.time()
            if action == "takeoff":
                self.control.flags = 0x01
                self.control.flag_until = now + 0.6
                self.telemetry.flying = True
                if self.telemetry.mode == "demo":
                    self.telemetry.altitude_m = max(1.2, self.telemetry.altitude_m)
            elif action == "land":
                self.control.flags = 0x02
                self.control.flag_until = now + 0.6
                self.telemetry.flying = False
                if self.telemetry.mode == "demo":
                    self.telemetry.altitude_m = 0.0
            elif action == "emergency_stop":
                self.control.flags = 0x04
                self.control.flag_until = now + 0.8
                self.control.roll = 0.0
                self.control.pitch = 0.0
                self.control.throttle = 0.0
                self.control.yaw = 0.0
                self.telemetry.flying = False
                if self.telemetry.mode == "demo":
                    self.telemetry.altitude_m = 0.0
            elif action == "calibrate":
                self.control.flags = 0x08
                self.control.flag_until = now + 0.6
            elif action == "reset_view":
                self.telemetry.pan_x = 0.0
                self.telemetry.pan_y = 0.0
                self.telemetry.zoom = 1.0
        return self.get_status()

    def _ble_loop_runner(self) -> None:
        asyncio.run(self._ble_loop())

    async def _ble_loop(self) -> None:
        client: Any = None
        active_address = ""
        active_notify_uuid = ""

        while self._running:
            with self._lock:
                mode = self.telemetry.mode
                address = self.telemetry.ble_address
                write_uuid = self.telemetry.ble_write_uuid
                notify_uuid = self.telemetry.ble_notify_uuid

            if mode != "ble" or not address or BleakClient is None:
                if client is not None:
                    try:
                        await client.disconnect()
                    except Exception:
                        pass
                    client = None
                    active_address = ""
                    active_notify_uuid = ""
                await asyncio.sleep(0.25)
                continue

            if client is None or active_address != address or not client.is_connected:
                if client is not None:
                    try:
                        await client.disconnect()
                    except Exception:
                        pass
                try:
                    client = BleakClient(address, timeout=8.0)
                    await client.connect()
                    active_address = address
                    active_notify_uuid = ""
                    with self._lock:
                        self.telemetry.connected = True
                        self.telemetry.last_error = "" if write_uuid else "BLE connected. Select a Write Characteristic UUID."
                except Exception as exc:
                    client = None
                    with self._lock:
                        self.telemetry.connected = False
                        self.telemetry.last_error = f"BLE connect failed: {exc}"
                    await asyncio.sleep(2.0)
                    continue

            if notify_uuid and active_notify_uuid != notify_uuid:
                try:
                    await client.start_notify(notify_uuid, lambda _sender, _data: None)
                    active_notify_uuid = notify_uuid
                except Exception:
                    pass

            if write_uuid:
                try:
                    with self._lock:
                        pkt = self._build_e88_packet()
                    await client.write_gatt_char(write_uuid, pkt, response=False)
                    with self._lock:
                        self.telemetry.connected = True
                        self.telemetry.packets_sent += 1
                        self.telemetry.last_error = ""
                except Exception as exc:
                    with self._lock:
                        self.telemetry.connected = False
                        self.telemetry.last_error = f"BLE write error: {exc}"
                    try:
                        await client.disconnect()
                    except Exception:
                        pass
                    client = None
                    await asyncio.sleep(1.0)
                    continue

            await asyncio.sleep(0.05)  # 20 Hz

    def _control_loop(self) -> None:
        while self._running:
            time.sleep(0.05)  # 20 Hz
            with self._lock:
                mode = self.telemetry.mode
                if mode == "live":
                    try:
                        pkt = self._build_e88_packet()
                        self._udp_sock.sendto(pkt, (self.telemetry.ip, self.telemetry.udp_port))
                        self.telemetry.packets_sent += 1
                    except OSError as exc:
                        self.telemetry.last_error = str(exc)
                else:
                    # Demo simulation physics
                    if self.telemetry.flying:
                        self.telemetry.altitude_m = max(
                            0.3,
                            min(15.0, self.telemetry.altitude_m + self.control.throttle * 0.06),
                        )
                        self.telemetry.battery_pct = max(15.0, self.telemetry.battery_pct - 0.003)
                    self.telemetry.pan_x = max(-0.25, min(0.25, self.telemetry.pan_x + self.control.roll * 0.01))
                    self.telemetry.pan_y = max(-0.25, min(0.25, self.telemetry.pan_y - self.control.pitch * 0.01))
                    self.telemetry.zoom = max(1.0, min(1.8, 1.0 + max(0.0, self.telemetry.altitude_m - 1.2) * 0.05))

    def _render_demo_frame(self) -> bytes:
        with self._lock:
            src = self._custom_uploaded_img if self._custom_uploaded_img is not None else self._base_demo_img
            pan_x = self.telemetry.pan_x
            pan_y = self.telemetry.pan_y
            zoom = self.telemetry.zoom

        if src is None:
            src = np.zeros((720, 960, 3), dtype=np.uint8)

        h, w = src.shape[:2]
        # Apply subtle pan/zoom based on virtual drone sticks
        if zoom > 1.01 or abs(pan_x) > 0.001 or abs(pan_y) > 0.001:
            crop_w = int(w / zoom)
            crop_h = int(h / zoom)
            cx = int(w * (0.5 + pan_x))
            cy = int(h * (0.5 + pan_y))
            x1 = max(0, min(w - crop_w, cx - crop_w // 2))
            y1 = max(0, min(h - crop_h, cy - crop_h // 2))
            view = cv2.resize(src[y1:y1 + crop_h, x1:x1 + crop_w], (w, h), interpolation=cv2.INTER_LINEAR)
        else:
            view = src

        ok, jpg = cv2.imencode(".jpg", view, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        return jpg.tobytes() if ok else b""

    def _video_loop(self) -> None:
        cap: cv2.VideoCapture | None = None
        current_url = ""
        while self._running:
            with self._lock:
                mode = self.telemetry.mode
                rtsp_url = self.telemetry.rtsp_url

            if mode in ("demo", "ble"):
                if cap is not None:
                    cap.release()
                    cap = None
                    current_url = ""
                jpg = self._render_demo_frame()
                if jpg:
                    with self._lock:
                        self._latest_frame_jpg = jpg
                time.sleep(0.06)  # ~16 FPS demo/camera-fallback feed
                continue

            # Live RTSP/HTTP mode
            if cap is None or current_url != rtsp_url:
                if cap is not None:
                    cap.release()
                current_url = rtsp_url
                cap = cv2.VideoCapture(rtsp_url)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

            if cap.isOpened():
                ok, frame = cap.read()
                if ok and frame is not None:
                    ok_enc, jpg = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
                    if ok_enc:
                        with self._lock:
                            self._latest_frame_jpg = jpg.tobytes()
                            self.telemetry.connected = True
                            self.telemetry.last_error = ""
                    continue

            # Stream unavailable
            with self._lock:
                self.telemetry.connected = False
                self.telemetry.last_error = f"Waiting for live video stream at {rtsp_url}"
            if cap is not None:
                cap.release()
                cap = None
            time.sleep(1.0)

    def get_latest_frame(self) -> bytes:
        with self._lock:
            if self._latest_frame_jpg:
                return self._latest_frame_jpg
        return self._render_demo_frame()

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            t = self.telemetry
            return {
                "mode": t.mode,
                "connected": t.connected,
                "flying": t.flying,
                "battery_pct": round(t.battery_pct, 1),
                "altitude_m": round(t.altitude_m, 2),
                "signal_dbm": t.signal_dbm,
                "video_source": t.video_source,
                "last_error": t.last_error,
                "packets_sent": t.packets_sent,
                "preset": t.preset,
                "ip": t.ip,
                "udp_port": t.udp_port,
                "rtsp_url": t.rtsp_url,
                "ble_available": BleakClient is not None,
                "ble_address": t.ble_address,
                "ble_name": t.ble_name,
                "ble_write_uuid": t.ble_write_uuid,
                "ble_notify_uuid": t.ble_notify_uuid,
                "presets": DRONE_PRESETS,
            }
