"""Basic container liveness check for the FearClient PID 1 process."""

from pathlib import Path
import sys


def main() -> int:
    try:
        command_line = Path("/proc/1/cmdline").read_bytes()
    except OSError:
        return 1

    # Docker runs `python main.py` directly as PID 1 (no shell wrapper).
    return 0 if b"main.py" in command_line else 1


if __name__ == "__main__":
    sys.exit(main())
