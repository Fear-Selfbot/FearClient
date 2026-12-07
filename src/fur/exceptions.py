class ModuleInstallError(Exception):
    """Base exception for expected FUR module manager errors."""


class RegistryError(ModuleInstallError):
    """Registry is unavailable or contains invalid data."""


class DownloadError(ModuleInstallError):
    """Failed to download a package."""


class ArchiveError(ModuleInstallError):
    """Package archive is invalid or unsafe."""


class DependencyInstallError(ModuleInstallError):
    """Failed to install module dependencies."""


class ModuleNotFoundError(ModuleInstallError):
    """Module does not exist in the registry."""


class ModuleAlreadyInstalledError(ModuleInstallError):
    """Module is already installed."""


class ModuleNotInstalledError(ModuleInstallError):
    """Module is not installed."""


class ModuleTransactionError(ModuleInstallError):
    """Module transaction failed or is already in progress."""
