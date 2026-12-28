import os
import pytest
from PySide6.QtWidgets import QApplication
from anvesh.app.config.settings import Settings
from anvesh.app.ui.workspace.workspace_manager import WorkspaceManager
from anvesh.app.ui.pages.home_page import HomePage
from anvesh.app.ui.pages.search_page import SearchPage
from anvesh.app.ui.pages.ai_research_page import AIResearchPage
from anvesh.app.ui.components.toast import Toast

@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app

def test_workspace_manager_tab_switching(qapp, test_settings):
    wm = WorkspaceManager()
    wm.show()
    
    # 1. Open Home
    tab1 = wm.open_workspace(HomePage, title="Home", tab_id="home_tab", is_closable=False)
    assert tab1 == "home_tab"
    assert wm.stack.currentWidget() == wm.get_workspace("home_tab")
    
    # 2. Open Search
    tab2 = wm.open_workspace(SearchPage, title="Search Library", settings=test_settings)
    assert tab2 != "home_tab"
    assert wm.stack.currentWidget() == wm.get_workspace(tab2)
    
    # 3. Rapidly switch tabs back and forth (verifies NO RuntimeError and no ghost overlap)
    for _ in range(5):
        wm.activate_tab("home_tab")
        assert wm.stack.currentWidget() == wm.get_workspace("home_tab")
        wm.activate_tab(tab2)
        assert wm.stack.currentWidget() == wm.get_workspace(tab2)
        
    # 4. Close search tab
    wm.close_tab(tab2)
    assert tab2 not in wm._workspaces
    assert wm.stack.currentWidget() == wm.get_workspace("home_tab")
    wm.close()

def test_toast_creation(qapp):
    wm = WorkspaceManager()
    wm.show()
    toast = Toast.show_message(wm, "Test Notification", "success", duration_ms=500)
    assert toast is not None
    wm.close()
