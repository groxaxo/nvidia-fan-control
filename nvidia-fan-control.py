#!/usr/bin/env python3
"""
Dynamic NVIDIA GPU Fan Control Script
Adjusts fan speeds based on GPU temperature with customizable curves.
"""

import subprocess
import time
import sys
import signal
import logging
from dataclasses import dataclass
from typing import List, Tuple

# Configure logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


@dataclass
class FanCurve:
    """Temperature to fan speed mapping."""

    points: List[Tuple[int, int]]  # (temperature, fan_speed)

    def get_fan_speed(self, temp: int) -> int:
        """Get fan speed for given temperature using linear interpolation."""
        # Sort points by temperature
        sorted_points = sorted(self.points, key=lambda x: x[0])

        # Below first point
        if temp <= sorted_points[0][0]:
            return sorted_points[0][1]

        # Above last point
        if temp >= sorted_points[-1][0]:
            return sorted_points[-1][1]

        # Find between which points we are
        for i in range(len(sorted_points) - 1):
            low_temp, low_speed = sorted_points[i]
            high_temp, high_speed = sorted_points[i + 1]

            if low_temp <= temp <= high_temp:
                # Linear interpolation
                if high_temp == low_temp:
                    return low_speed
                ratio = (temp - low_temp) / (high_temp - low_temp)
                return int(low_speed + ratio * (high_speed - low_speed))

        return sorted_points[-1][1]


# Default curve: idle below 40°C, 30% at 40°C, 95% at 70°C, 100% at 80°C+
DEFAULT_CURVE = FanCurve(
    [
        (40, 30),   # 30% at 40°C
        (70, 95),   # 95% at 70°C
        (80, 100),  # 100% at 80°C+
    ]
)

# Quiet curve: 35°C=25%, 55°C=45%, 70°C=75%, 80°C=100%
QUIET_CURVE = FanCurve(
    [
        (35, 25),
        (55, 45),
        (70, 75),
        (80, 100),
    ]
)

# Performance curve: 30°C=40%, 50°C=60%, 65°C=85%, 75°C=100%
PERFORMANCE_CURVE = FanCurve(
    [
        (30, 40),
        (50, 60),
        (65, 85),
        (75, 100),
    ]
)


class GPUFanController:
    """Controls fans for all NVIDIA GPUs."""

    def __init__(self, fan_curve: FanCurve = None, update_interval: int = 5):
        self.fan_curve = fan_curve or DEFAULT_CURVE
        self.update_interval = update_interval
        self.running = False
        self.gpus = []
        self.fan_map = {}  # Maps GPU index to list of fan indices

    def get_gpu_count(self) -> int:
        """Get number of NVIDIA GPUs."""
        try:
            result = subprocess.run(
                ["nvidia-smi", "-L"], capture_output=True, text=True, check=True
            )
            return len([line for line in result.stdout.split("\n") if "GPU" in line])
        except Exception as e:
            logger.error(f"Failed to get GPU count: {e}")
            return 0

    def get_gpu_temperature(self, gpu_idx: int) -> int:
        """Get temperature of specific GPU."""
        try:
            result = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=temperature.gpu",
                    "--format=csv,noheader,nounits",
                    "-i",
                    str(gpu_idx),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            return int(result.stdout.strip())
        except Exception as e:
            logger.error(f"Failed to get temperature for GPU {gpu_idx}: {e}")
            return 50  # Return safe default

    def get_gpu_fans(self, gpu_idx: int) -> List[int]:
        """Get fan indices for a GPU."""
        fans = []
        fan_idx = 0

        # Try to query fans until we get an error
        while True:
            try:
                result = subprocess.run(
                    [
                        "nvidia-settings",
                        "-q",
                        f"GPUCurrentFanSpeed",
                        "-t",
                        f"[fan:{fan_idx}]",
                    ],
                    capture_output=True,
                    text=True,
                )
                if result.returncode != 0 or "not available" in result.stderr.lower():
                    break
                fans.append(fan_idx)
                fan_idx += 1
            except Exception:
                break

        return fans

    def discover_gpus_and_fans(self):
        """Discover all GPUs and their associated fans."""
        gpu_count = self.get_gpu_count()
        logger.info(f"Found {gpu_count} NVIDIA GPU(s)")

        # Count total fans across all GPUs
        total_fans = 0
        while True:
            try:
                result = subprocess.run(
                    ["nvidia-settings", "-q", f"[fan:{total_fans}]/GPUCurrentFanSpeed"],
                    capture_output=True,
                    text=True,
                )
                if result.returncode == 0 and "Attribute" in result.stdout:
                    total_fans += 1
                else:
                    break
            except Exception:
                break

        logger.info(f"Found {total_fans} fan(s) total")

        # Distribute fans evenly across GPUs (fans are globally indexed in nvidia-settings)
        fans_per_gpu = total_fans // gpu_count if gpu_count > 0 else 0
        for gpu_idx in range(gpu_count):
            try:
                result = subprocess.run(
                    ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader", "-i", str(gpu_idx)],
                    capture_output=True, text=True, check=True,
                )
                gpu_name = result.stdout.strip()
            except Exception:
                gpu_name = f"GPU {gpu_idx}"

            start = gpu_idx * fans_per_gpu
            # Last GPU gets any remaining fans in case total_fans isn't evenly divisible
            end = total_fans if gpu_idx == gpu_count - 1 else start + fans_per_gpu
            gpu_fans = list(range(start, end))

            self.fan_map[gpu_idx] = gpu_fans
            logger.info(f"GPU {gpu_idx} ({gpu_name}): fans {gpu_fans}")

    def set_fan_control(self, gpu_idx: int, enabled: bool):
        """Enable or disable manual fan control for a GPU."""
        try:
            state = 1 if enabled else 0
            subprocess.run(
                [
                    "nvidia-settings",
                    "-a",
                    f"[gpu:{gpu_idx}]/GPUFanControlState={state}",
                ],
                capture_output=True,
                check=True,
            )
            logger.debug(f"Set GPU {gpu_idx} fan control to {enabled}")
        except Exception as e:
            logger.error(f"Failed to set fan control for GPU {gpu_idx}: {e}")

    def set_fan_speed(self, fan_idx: int, speed: int):
        """Set fan speed for a specific fan."""
        try:
            speed = max(0, min(100, speed))  # Clamp to 0-100
            subprocess.run(
                ["nvidia-settings", "-a", f"[fan:{fan_idx}]/GPUTargetFanSpeed={speed}"],
                capture_output=True,
                check=True,
            )
            logger.debug(f"Set fan {fan_idx} speed to {speed}%")
        except Exception as e:
            logger.error(f"Failed to set fan {fan_idx} speed: {e}")

    def control_loop(self):
        """Main control loop."""
        # Enable manual fan control for all GPUs
        for gpu_idx in self.fan_map:
            self.set_fan_control(gpu_idx, True)

        logger.info("Dynamic fan control started")

        while self.running:
            for gpu_idx, fans in self.fan_map.items():
                if not fans:
                    continue

                temp = self.get_gpu_temperature(gpu_idx)
                target_speed = self.fan_curve.get_fan_speed(temp)

                # Set all fans on this GPU to the same speed
                for fan_idx in fans:
                    self.set_fan_speed(fan_idx, target_speed)

                logger.info(
                    f"GPU {gpu_idx}: {temp}°C -> Fan(s) {fans}: {target_speed}%"
                )

            time.sleep(self.update_interval)

    def cleanup(self):
        """Restore automatic fan control on exit."""
        logger.info("Restoring automatic fan control...")
        for gpu_idx in self.fan_map:
            self.set_fan_control(gpu_idx, False)

    def run(self):
        """Run the controller."""
        self.discover_gpus_and_fans()

        if not self.fan_map:
            logger.error("No GPUs with controllable fans found")
            return

        self.running = True

        # Setup signal handlers
        def signal_handler(signum, frame):
            logger.info(f"Received signal {signum}, shutting down...")
            self.running = False

        signal.signal(signal.SIGTERM, signal_handler)
        signal.signal(signal.SIGINT, signal_handler)

        try:
            self.control_loop()
        finally:
            self.cleanup()


def main():
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(description="Dynamic NVIDIA GPU Fan Control")
    parser.add_argument(
        "--curve",
        choices=["default", "quiet", "performance"],
        default="default",
        help="Fan curve preset",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=5,
        help="Update interval in seconds (default: 5)",
    )
    parser.add_argument(
        "-d", "--debug", action="store_true", help="Enable debug logging"
    )

    args = parser.parse_args()

    if args.debug:
        logging.getLogger().setLevel(logging.DEBUG)

    # Select fan curve
    if args.curve == "quiet":
        curve = QUIET_CURVE
        logger.info("Using quiet fan curve")
    elif args.curve == "performance":
        curve = PERFORMANCE_CURVE
        logger.info("Using performance fan curve")
    else:
        curve = DEFAULT_CURVE
        logger.info("Using default fan curve")

    controller = GPUFanController(fan_curve=curve, update_interval=args.interval)
    controller.run()


if __name__ == "__main__":
    main()
