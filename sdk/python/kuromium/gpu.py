"""Hardware GPU discovery (by stable PCI BusID) and kernel rendering verification.

Follows RFC-0001 Wave 6 / Camoufox tribal-rules principles:
  - Identify GPUs by stable PCI BusID, never volatile /dev/dri/renderD* numbers.
  - Verify real hardware rendering from Linux kernel state (/proc/<pid>/fd for
    /dev/nvidia* or /proc/<pid>/fdinfo/* drm-engine-gfx/render), never trusting
    a spoofed WebGL renderer string.
  - Provide an isolated headless Xorg display manager (-sharevts -novtswitch
    -terminate -displayfd) for headless hardware-GPU hosts.
"""

from __future__ import annotations

import os
import select
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class GpuSoftwareFallbackError(RuntimeError):
    """Raised when gpu_mode='hardware' silently fell back to software rendering."""


@dataclass(frozen=True)
class HostGpuDevice:
    pci_address: str
    vendor_id: str
    device_id: str
    vendor_name: str
    render_node: str | None


_PCI_VENDORS = {
    "0x10de": "NVIDIA",
    "0x1002": "AMD",
    "0x8086": "Intel",
}


def list_host_gpus() -> list[HostGpuDevice]:
    """Enumerate display-class PCI GPUs sorted deterministically by PCI BusID."""
    pci_root = Path("/sys/bus/pci/devices")
    if not pci_root.is_dir():
        return []
    devices: list[HostGpuDevice] = []
    for dev_dir in sorted(pci_root.iterdir(), key=lambda p: p.name):
        try:
            cls = (dev_dir / "class").read_text(encoding="utf-8").strip()
            # PCI class 0x03xxxx = Display controller (VGA / 3D / Display)
            if not cls.startswith("0x03"):
                continue
            vendor = (dev_dir / "vendor").read_text(encoding="utf-8").strip().lower()
            device = (dev_dir / "device").read_text(encoding="utf-8").strip().lower()
        except OSError:
            continue
        render_node: str | None = None
        drm_dir = dev_dir / "drm"
        if drm_dir.is_dir():
            for child in sorted(drm_dir.iterdir()):
                if child.name.startswith("renderD"):
                    candidate = f"/dev/dri/{child.name}"
                    if Path(candidate).exists():
                        render_node = candidate
                        break
        devices.append(
            HostGpuDevice(
                pci_address=dev_dir.name,
                vendor_id=vendor,
                device_id=device,
                vendor_name=_PCI_VENDORS.get(vendor, vendor),
                render_node=render_node,
            )
        )
    return devices


def has_accessible_hardware_gpu(pci_address: str | None = None) -> bool:
    gpus = list_host_gpus()
    if pci_address:
        gpus = [g for g in gpus if g.pci_address == pci_address]
    for g in gpus:
        if g.render_node and os.access(g.render_node, os.R_OK | os.W_OK):
            return True
    dri = Path("/dev/dri")
    if not pci_address and dri.is_dir():
        for dev in dri.glob("renderD*"):
            if os.access(dev, os.R_OK | os.W_OK):
                return True
    return False


def _child_pids_including_self(root_pid: int) -> list[int]:
    pids = [root_pid]
    proc_root = Path("/proc")
    if not proc_root.is_dir():
        return pids
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text(encoding="utf-8")
            rparen = stat.rfind(")")
            fields = stat[rparen + 2 :].split()
            ppid = int(fields[1])
            if ppid == root_pid:
                pids.append(int(entry.name))
        except (OSError, ValueError, IndexError):
            continue
    return pids


def inspect_kernel_gpu_usage(browser_pid: int) -> dict[str, Any]:
    """Inspect Linux kernel /proc/<pid>/fd & fdinfo across browser + GPU child processes."""
    nvidia_fds: list[str] = []
    drm_engines: dict[str, str] = {}
    for pid in _child_pids_including_self(browser_pid):
        fd_dir = Path(f"/proc/{pid}/fd")
        if not fd_dir.is_dir():
            continue
        for fd_link in fd_dir.iterdir():
            try:
                target = os.readlink(fd_link)
            except OSError:
                continue
            if target.startswith("/dev/nvidia") and target != "/dev/nvidiactl":
                nvidia_fds.append(target)
            if target.startswith("/dev/dri/renderD"):
                fdinfo_path = Path(f"/proc/{pid}/fdinfo/{fd_link.name}")
                try:
                    for line in fdinfo_path.read_text(encoding="utf-8").splitlines():
                        if line.startswith("drm-engine-"):
                            k, _, v = line.partition(":")
                            drm_engines[k.strip()] = v.strip()
                except OSError:
                    pass
    hardware_active = bool(nvidia_fds) or any(
        not v.startswith("0 ") and v != "0" for v in drm_engines.values()
    )
    return {
        "hardware_active": hardware_active,
        "nvidia_fds": sorted(set(nvidia_fds)),
        "drm_engines": drm_engines,
    }


def verify_hardware_gpu_rendering(browser_pid: int) -> dict[str, Any]:
    """Raise GpuSoftwareFallbackError if kernel stats show zero hardware GPU activity."""
    info = inspect_kernel_gpu_usage(browser_pid)
    if not info["hardware_active"]:
        raise GpuSoftwareFallbackError(
            "gpu_mode='hardware' requested, but kernel fd/fdinfo shows no active "
            f"NVIDIA or DRM hardware GPU engine (info={info})."
        )
    return info


class IsolatedGpuDisplay:
    """Headless isolated Xorg display bound to a specific GPU PCI BusID.

    Uses `-sharevts -novtswitch -terminate -displayfd` so it never steals the
    host's active console VT and cleans up automatically when clients disconnect.
    """

    def __init__(self, pci_address: str, *, timeout: float = 20.0) -> None:
        self.pci_address = pci_address
        self.timeout = timeout
        self.display: str | None = None
        self._proc: subprocess.Popen[bytes] | None = None
        self._conf_path: Path | None = None

    def start(self) -> str:
        xorg = shutil.which("Xorg")
        if not xorg:
            raise FileNotFoundError("Xorg binary not found on PATH")
        r_fd, w_fd = os.pipe()
        os.set_inheritable(w_fd, True)
        # Format PCI:bus:dev:func from 0000:01:00.0
        parts = self.pci_address.replace(".", ":").split(":")
        bus_id = f"PCI:{int(parts[-3], 16)}:{int(parts[-2], 16)}:{int(parts[-1], 16)}"
        conf = (
            'Section "ServerFlags"\n'
            '  Option "DontVTSwitch" "true"\n'
            '  Option "AutoAddDevices" "false"\n'
            'EndSection\n'
            'Section "Device"\n'
            '  Identifier "KuromiumGPU"\n'
            f'  BusID "{bus_id}"\n'
            '  Option "UseDisplayDevice" "None"\n'
            'EndSection\n'
        )
        fd, conf_str = tempfile.mkstemp(prefix="kuromium-xorg-", suffix=".conf")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(conf)
        self._conf_path = Path(conf_str)
        # Intentionally omit -noreset so Xorg terminates cleanly when clients exit.
        cmd = [
            xorg,
            "-sharevts",
            "-novtswitch",
            "-terminate",
            "-displayfd",
            str(w_fd),
            "-config",
            str(self._conf_path),
        ]
        try:
            self._proc = subprocess.Popen(
                cmd,
                pass_fds=(w_fd,),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            os.close(w_fd)
            w_fd = -1
            ready, _, _ = select.select([r_fd], [], [], self.timeout)
            if not ready:
                raise TimeoutError(f"Xorg -displayfd timed out after {self.timeout}s")
            raw = os.read(r_fd, 64).decode("ascii", errors="ignore").strip()
            if not raw.isdigit():
                raise RuntimeError(f"Unexpected Xorg displayfd output: {raw!r}")
            self.display = f":{raw}"
            return self.display
        except Exception:
            self.stop()
            raise
        finally:
            if w_fd >= 0:
                os.close(w_fd)
            os.close(r_fd)

    def stop(self) -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait(timeout=3)
        self._proc = None
        if self._conf_path:
            try:
                self._conf_path.unlink(missing_ok=True)
            except OSError:
                pass
            self._conf_path = None

    def __enter__(self) -> str:
        return self.start()

    def __exit__(self, *args: object) -> None:
        self.stop()
