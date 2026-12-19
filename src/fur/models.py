from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from fearModule.types import Package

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
