
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

_MODULE_ID_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_VERSION_PATTERN = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
_SHA256_PATTERN = re.compile(r"^[a-f0-9]{64}$")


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


class ModuleVersion(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    archive: str
    sha256: str = Field(pattern=_SHA256_PATTERN.pattern)


class ModuleEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    latest: str
    versions: dict[str, ModuleVersion]

    @model_validator(mode="after")
    def validate_versions(self) -> Self:
        if not self.versions:
            raise ValueError("Module must have at least one version")

        if self.latest not in self.versions:
            raise ValueError("Latest version does not exist in versions")

        for version in self.versions:
            if not _VERSION_PATTERN.fullmatch(version):
                raise ValueError(f"Invalid module version: {version}")

        return self


class Registry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal[1]
    modules: dict[str, ModuleEntry]

    @model_validator(mode="after")
    def validate_modules(self) -> Self:
        for module_id, module in self.modules.items():
            if not _MODULE_ID_PATTERN.fullmatch(module_id):
                raise ValueError(f"Invalid module ID: {module_id}")

            for version, release in module.versions.items():
                expected_archive = f"modules/{module_id}/{version}.zip"

                if release.archive != expected_archive:
                    raise ValueError(
                        f"Invalid archive path for {module_id}@{version}: "
                        f"{release.archive}"
                    )

        return self
