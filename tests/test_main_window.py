import pytest
from PySide6.QtWidgets import QApplication
from anvesh.app.config.settings import Settings
from anvesh.app.database.session import init_database
from anvesh.app.ui.main_window import MainWindow


def test_main_window_startup(test_settings):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(test_settings)
    assert "DRISHTI" in window.windowTitle()

    # Verify workspace manager initialized with home tab
    assert window.workspace_manager.get_workspace("home_tab") is not None

    # Test opening workspace tabs
    window._open_discover()
    assert window.workspace_manager.get_workspace("discover_tab") is not None

    window._open_search()
    assert window.workspace_manager.stack.currentWidget() is not None

    window._open_settings()
    assert window.workspace_manager.get_workspace("settings_tab") is not None

    window.close()
