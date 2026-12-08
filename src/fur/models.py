
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from fearModule.types import Package

_MODULE_ID_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_VERSION_PATTERN = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
_SHA256_PATTERN = re.compile(r"^[a-f0-9]{64}$")

__all__ = ["Package"]


class ChangeOperation(StrEnum):
    INSTALL = "install"
    UPDATE = "update"
    REMOVE = "remove"


@dataclass(frozen=True, slots=True)
class PendingChange:
    module_id: str
    operation: ChangeOperation
    previous_version: str | None
    had_module: bool
    had_dependencies: bool
