from dataclasses import dataclass
from enum import StrEnum


@dataclass(frozen=True, slots=True)
class Package:
    id: str
    version: str
    archive: str
    sha256: str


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
