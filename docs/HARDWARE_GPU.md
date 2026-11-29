# Hardware GPU Pass-Through & Headless Xorg Guide (Linux)

By default, Kuromium runs in `gpu_mode="swiftshader"` so it works out of the box on headless CPU servers and containers. However, per **Axiom 4 (Honest Layer Boundaries)**, software WebGL/WebGPU rendering exhibits ~20–50× higher fragment shader latency than a physical GPU.

For timing-sensitive production workloads on GPU-equipped Linux hosts, use `gpu_mode="hardware"`.

---

## 1. Enumerate GPUs by Stable PCI BusID

Never hardcode `/dev/dri/renderD128` across reboots or multi-GPU servers — minor device numbers can shift when kernel modules load in a different order. Kuromium enumerates display-class GPUs deterministically by PCI BusID:

```python
from kuromium.gpu import list_host_gpus

for gpu in list_host_gpus():
    print(gpu.pci_address, gpu.vendor_name, gpu.device_id, gpu.render_node)
# Example: 0000:01:00.0 NVIDIA 0x2504 /dev/dri/renderD128
```

---

## 2. Launching with `gpu_mode="hardware"`

When `gpu_mode="hardware"` (or `"auto"` with an accessible render node) is set:
- Kuromium omits `--use-angle=swiftshader`, `--enable-unsafe-swiftshader`, and `--use-webgpu-adapter=swiftshader`.
- C++ `shared_state.cc` scrubs `--enable-unsafe-swiftshader` and `--use-webgpu-adapter` even if an upstream automation harness injects them.
- `persona.hardware_gpu_mode` is set to `1`, letting genuine GPU rasterization supply authentic hardware rendering fingerprints without synthetic SwiftShader noise.

```python
from playwright.sync_api import sync_playwright
import kuromium

with sync_playwright() as p:
    browser = kuromium.launch(
        p,
        executable_path="/opt/kuromium/kuromium",
        gpu_mode="hardware",
        gpu_pci="0000:01:00.0",
        browserforge=True,
    )
    page = browser.new_page()
    page.goto("https://example.com")
    browser.close()
```

---

## 3. Headless Hosts Without a Desktop Session (`IsolatedGpuDisplay`)

On headless Linux servers with a physical NVIDIA/AMD/Intel GPU but no desktop display manager, `IsolatedGpuDisplay` spawns a dedicated, self-terminating Xorg display bound to the target PCI BusID using `-sharevts -novtswitch -terminate -displayfd` (never hijacks the host console VT and cleans up automatically on disconnect):

```python
import os
from playwright.sync_api import sync_playwright
import kuromium
from kuromium.gpu import IsolatedGpuDisplay

with IsolatedGpuDisplay("0000:01:00.0") as display:
    os.environ["DISPLAY"] = display
    with sync_playwright() as p:
        browser = kuromium.launch(
            p,
            executable_path="/opt/kuromium/kuromium",
            headless=False,
            gpu_mode="hardware",
            gpu_pci="0000:01:00.0",
        )
        ...
```

---

## 4. Verifying Real Hardware Rendering from the Linux Kernel

Never trust `gl.getParameter(UNMASKED_RENDERER_WEBGL)` to confirm hardware acceleration — Kuromium spoofs that string by design. Always verify from kernel state (`/proc/<pid>/fd` for `/dev/nvidia*` and `/proc/<pid>/fdinfo/*` for active `drm-engine-*` counters):

```python
from kuromium.gpu import verify_hardware_gpu_rendering

# Raises GpuSoftwareFallbackError if Chromium silently fell back to software rendering
usage = verify_hardware_gpu_rendering(browser_pid)
print(usage)
```

---

## 5. Docker GPU Pass-Through

```bash
# Intel / AMD (DRI render nodes)
docker run --rm --device /dev/dri:/dev/dri --shm-size=2g kuromium:latest ...

# NVIDIA (NVIDIA Container Toolkit)
docker run --rm --gpus all --shm-size=2g kuromium:latest ...
```
