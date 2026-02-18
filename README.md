# NVIDIA GPU Fan Control

Dynamic NVIDIA GPU fan control script that adjusts GPU fan speeds based on temperature using `nvidia-smi` and `nvidia-settings`.

How it works
- The script reads each GPU temperature with `nvidia-smi`.
- A FanCurve dataclass stores (temperature, speed) points and the script linearly interpolates between points to compute a target fan speed.
- Fans are discovered via `nvidia-settings` (fan indices are global) and distributed evenly to GPUs; the script sets each fan's `GPUTargetFanSpeed` to the computed value.
- Manual fan control is enabled with `GPUFanControlState`, so the script controls fans while running; a headless X server (DISPLAY=:99) is commonly used for systemd-managed operation.

Default behavior
- Idle/low temp behavior: 30% at 40°C
- Ramp to 95% at 70°C and 100% at 80°C and above

Requirements & notes
- NVIDIA drivers and `nvidia-settings` must be installed
- X server configured with `Option "Coolbits" "28"` for fan control
- Run as root or via systemd service with DISPLAY set (the project includes an example service in the docs)
- Avoid running multiple tools that set `GPUTargetFanSpeed` at the same time

Usage

Run interactively:

    sudo python3 nvidia-fan-control.py --curve default --interval 5

Or install and run as a systemd service (example service provided in docs).

License: MIT
