from __future__ import annotations

import re

MAX_MODULE_ID_LENGTH = 64
MODULE_ID_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$", re.ASCII)
VERSION_PATTERN = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$",
    re.ASCII,
)


def is_valid_module_id(module_id: str) -> bool:
    return len(module_id) <= MAX_MODULE_ID_LENGTH and bool(
        MODULE_ID_PATTERN.fullmatch(module_id)
    )


def is_valid_version(version: str) -> bool:
    return bool(VERSION_PATTERN.fullmatch(version))
