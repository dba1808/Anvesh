"""Offscreen Qt tests for Phase 4.5 Auth UI, account switching, and sync settings."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from anvesh.app.auth.account_context import UserIdentity
from anvesh.app.auth.auth_manager import AuthManager
from anvesh.app.database.session import session_scope
from anvesh.app.models.document import Document
from anvesh.app.ui.auth.auth_dialog import AuthDialog
from anvesh.app.ui.main_window import MainWindow
from anvesh.app.ui.pages.settings_page import SettingsPage


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_auth_dialog_pages_and_unconfigured_state(qapp, test_settings):
    auth = AuthManager(test_settings)
    dlg = AuthDialog(auth, allow_offline=True)
    assert dlg.stack.currentIndex() == 0
    dlg._switch_page(1)
    assert dlg.stack.currentIndex() == 1
    dlg._switch_page(2)
    assert dlg.stack.currentIndex() == 2
    dlg.close()


def test_main_window_account_switching_and_sign_out_isolate_ui_and_db(qapp, test_settings):
    win = MainWindow(test_settings)
    win._open_search()
    assert len(win.workspace_manager.tab_bar.tab_ids()) == 2

    user_a = UserIdentity("11111111-1111-1111-1111-111111111111", "alice@example.edu", display_name="Alice")
    win.account_context.set_user(user_a)
    win._switch_to_authenticated_user(user_a)

    # Tabs were cleanly reset on account switch
    assert win.workspace_manager.tab_bar.tab_ids() == ["home_tab"]
    assert "Alice" in win.account_btn.text()

    with session_scope() as session:
        session.add(Document(
            id="ua_doc", title="Alice Only", filename="a.pdf",
            file_path="", text_path="", source_fingerprint="fp_ua", status="Ready",
        ))
        session.commit()

    # Switch to User B
    user_b = UserIdentity("22222222-2222-2222-2222-222222222222", "bob@example.edu", display_name="Bob")
    win.account_context.set_user(user_b)
    win._switch_to_authenticated_user(user_b)
    assert "Bob" in win.account_btn.text()

    with session_scope() as session:
        assert session.get(Document, "ua_doc") is None

    # Settings page reflects active account
    win._open_settings()
    settings_tab: SettingsPage = win.workspace_manager.get_workspace("settings_tab")
    settings_tab.navigate_to_section("account")
    acct_sec = settings_tab._sections["account"]
    assert "bob@example.edu" in acct_sec.email_lbl.text()
    assert acct_sec.signout_btn.isEnabled() is True

    # Sign out clears identity & returns to base local workspace
    win._sign_out()
    assert win.account_context.is_authenticated() is False
    assert win.workspace_manager.tab_bar.tab_ids() == ["home_tab"]
    win.close()
