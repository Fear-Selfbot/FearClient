from __future__ import annotations

import pytest

from src.fur.dependencies import DependencyManager
from src.fur.exceptions import DependencyInstallError
from src.fur.storage import ModuleStorage
from src.fur.validation import is_valid_module_id, is_valid_version


def test_fur_identifier_validation_is_shared_and_bounded() -> None:
    assert is_valid_module_id("music-searcher")
    assert is_valid_module_id("a" * 64)
    assert not is_valid_module_id("a" * 65)
    assert not is_valid_module_id("invalid--id")
    assert is_valid_version("1.2.3")
    assert not is_valid_version("01.2.3")

    with pytest.raises(DependencyInstallError, match="Invalid module ID"):
        DependencyManager._validate_module_id("a" * 65)
    with pytest.raises(ValueError, match="Invalid module ID"):
        ModuleStorage._validate_module_id("a" * 65)
