from __future__ import annotations

from modules.system.handlers.monitoring import _format_report


def test_overview_formats_sections_and_lists_commands() -> None:
    report = _format_report(
        "**FearClient System**\n\n"
        "**CPU**\nHost utilization: 2%\n\n"
        "**Disk**\nFree: 1 GiB\n\n"
        "**FearClient process**\nUptime: 1s",
        "overview",
    )

    assert "🖥️ **FearClient System**" in report
    assert "⚙️ **CPU** · `.sys cpu`" in report
    assert "💽 **Disk** · `.sys disk`" in report
    assert "📊 **FearClient process** · `.sys process`" in report
    assert "`.sys restart bot`" in report
    assert "`.sys restart server`" not in report


def test_help_explains_restart_boundary() -> None:
    report = _format_report("unused", "help")

    assert "`.sys restart bot`" in report
    assert "`.sys restart server`" not in report
    assert "host-side agent" not in report
