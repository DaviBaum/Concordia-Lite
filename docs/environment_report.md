# Environment report

Detected 2026-08-16 in `America/Chicago` before implementation.

| Component | Detected value |
|---|---|
| Operating system | Microsoft Windows 11 Home 10.0.26200, 64-bit |
| CPU | AMD Ryzen 9 7900X3D, 12 physical / 24 logical cores |
| Memory | 127.22 GiB total; 84.25 GiB free at audit |
| GPU | NVIDIA GeForce RTX 3090, 24,576 MiB; driver 591.86 |
| System disk | 1,862.06 GiB total; 22.15 GiB free at audit |
| Python | 3.12, 3.10.6, 3.9, and 3.8 launchers present |
| `uv` | 0.11.32 |
| Node/npm | Node 20.15.1; npm 10.7.0 |
| Docker | CLI 28.3.3; Docker Desktop Linux daemon not running at audit |
| CMake | 4.4.0 |
| Git | 2.50.0.windows.1 |
| CUDA visibility | CUDA Toolkit 12.8 (`nvcc`) present; driver reports CUDA 13.1 capability |
| EnergyPlus | not found on `PATH` |
| IfcConvert | not found on `PATH` |
| gltfpack | not found on `PATH` |
| pnpm | not found; npm/corepack path will be used |
| Native compiler / GNU Make | not found on `PATH` |
| OpenGL/WebGL | Playwright Chromium WebGL2 passed: 892×608 drawing buffer, Google ANGLE over Vulkan/SwiftShader; context remained valid while rendering the 620,668-triangle source GLB |

## Execution consequences

- The current campaign is deterministic and single-worker; the manifest records one campaign and one topology-solver worker. No 22-worker execution path was implemented.
- BLAS thread counts are set to one inside worker processes.
- Raw archives are ignored by Git and extraction targets only required permit-phase files because the system drive is space constrained.
- No numerical GPU path is implemented. The measured automated browser used SwiftShader software rendering rather than the RTX 3090.
- The automated browser probe used Chromium's SwiftShader software renderer, not the RTX 3090; hardware WebGL acceleration in an interactive desktop browser remains unmeasured.
- EnergyPlus outputs remain `not_modeled` unless the optional qualification gate and installation checks pass.
