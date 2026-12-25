"""GPU kernels shared by the CUDA and Metal back ends.

``iono_common.h`` and ``iono_kernels.h`` hold the kernel bodies in a portable subset of C++
that compiles both as CUDA (NVRTC, through CuPy) and as Metal Shading Language (through MLX).
``specs.py`` describes each kernel's arguments, ``cuda.py`` and ``metal.py`` generate the entry
points for each platform, and ``reference.py`` is the NumPy twin used on the CPU and as ground
truth in the tests.
"""
