"""GPU package public API.

``kenforma.gpu`` re-exports device detection from ``kenforma.gpu.utils``:

* ``DeviceInfo`` — probed device record (CUDA when a device is present, otherwise CPU)
* ``get_device_info`` — probe the machine; safe to call on a CPU-only host
* ``gpu_available`` — whether that probe found a CUDA device

BVH textures, LOD cuts, instance culling, and SDF evaluation live in
submodules and are imported from those modules. They are not re-exported
here.
"""

from kenforma.gpu.utils import DeviceInfo, get_device_info, gpu_available

__all__ = ['DeviceInfo', 'get_device_info', 'gpu_available']
