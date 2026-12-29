"""Comprehensive tests for DRISHTI rebranding & 14-section Settings Control Centre."""
from __future__ import annotations

import csv
import json
import os
import zipfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QLabel

from anvesh.app.auth.auth_manager import AuthManager
from anvesh.app.database.session import session_scope
from anvesh.app.models.document import Document
from anvesh.app.ui.animations.animation_manager import AnimationManager
from anvesh.app.ui.auth.auth_dialog import AuthDialog
from anvesh.app.ui.main_window import MainWindow
from anvesh.app.ui.pages.home_page import HomePage
from anvesh.app.ui.pages.settings_page import SettingsPage
from anvesh.app.ui.settings.settings_controller import SettingsController
from anvesh.app.ui.settings.settings_repository import SettingsRepository
from anvesh.app.ui.settings.settings_schema import (
    SECTIONS,
    SETTINGS_SPECS,
    SPECS_BY_KEY,
    search_settings,
)
from anvesh.app.ui.styles.brand import (
    APP_AUTHOR,
    APP_NAME,
    APP_SUBTITLE,
    APP_TAGLINE,
    APP_VERSION,
    get_logo_icon,
    get_logo_pixmap,
    get_logo_svg,
)
from anvesh.app.ui.styles.theme import COLORS, get_active_theme


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def isolated_repo(tmp_path):
    """SettingsRepository backed by isolated temp INI files (never pollutes user QSettings)."""
    new_org = "DRISHTI_TEST_" + tmp_path.name[-8:]
    leg_org = "ANVESH_TEST_" + tmp_path.name[-8:]
    repo = SettingsRepository(
        organization=new_org,
        application="App",
        legacy_organization=leg_org,
        legacy_application="App",
    )
    repo._qs.clear()
    repo._legacy_qs.clear()
    yield repo
    repo._qs.clear()
    repo._legacy_qs.clear()


# ─── Branding & Logo Tests ───


def test_brand_constants_and_logo_rendering(qapp):
    assert APP_NAME == "DRISHTI"
    assert "RESEARCH INTELLIGENCE" in APP_SUBTITLE
    assert "Discover Beyond" in APP_TAGLINE
    assert APP_AUTHOR == "Debayudh Bhattacharya"
    assert APP_VERSION

    assert "<svg" in get_logo_svg("badge")
    assert "<svg" in get_logo_svg("mark")
    assert not get_logo_pixmap(32, variant="badge").isNull()
    assert not get_logo_pixmap(32, variant="mark").isNull()
    assert not get_logo_icon(64).isNull()


def test_user_facing_ui_shows_drishti_without_legacy_brand(qapp, test_settings, isolated_repo):
    win = MainWindow(test_settings)
    assert "DRISHTI" in win.windowTitle()
    assert "ANVESH" not in win.windowTitle().upper()
    assert win.brand_label.text() == "DRISHTI"
    assert not win.windowIcon().isNull()

    # Check HomePage hero text
    home = HomePage("home_brand_test")
    labels_text = " ".join(lbl.text() for lbl in home.findChildren(QLabel))
    assert "DRISHTI" in labels_text
    assert "ANVESH" not in labels_text.upper()
    home.deleteLater()

    # Check AuthDialog text
    dlg = AuthDialog(AuthManager(test_settings), allow_offline=True)
    assert "DRISHTI" in dlg.windowTitle()
    dlg_labels = " ".join(lbl.text() for lbl in dlg.findChildren(QLabel))
    assert "ANVESH" not in dlg_labels.upper()
    dlg.close()

    # Check About section
    sp = SettingsPage("s_brand", "Settings", "settings", test_settings, lambda: None, settings_repo=isolated_repo)
    sp.navigate_to_section("about")
    about_labels = " ".join(lbl.text() for lbl in sp._sections["about"].findChildren(QLabel))
    assert "DRISHTI" in about_labels
    assert APP_AUTHOR in about_labels
    assert "ANVESH" not in about_labels.upper()
    sp.deleteLater()
    win.close()


# ─── Settings Schema & Repository Tests ───


def test_settings_schema_completeness_and_validation():
    assert len(SECTIONS) == 14
    section_ids = {s.id for s in SECTIONS}
    assert {
        "overview", "account", "sync", "workspace", "discovery", "ai", "retrieval",
        "reading", "appearance", "notifications", "performance", "data", "diagnostics", "about",
    } == section_ids

    # Every default value must pass its own validator
    for spec in SETTINGS_SPECS:
        ok, coerced, err = spec.validate(spec.default)
        assert ok, f"Default invalid for {spec.key}: {err}"

    # Out-of-bounds integer / float / invalid choice rejected
    chunk_spec = SPECS_BY_KEY["retrieval/chunk_target_tokens"]
    ok, _, _ = chunk_spec.validate(10)
    assert not ok
    ok, val, _ = chunk_spec.validate(600)
    assert ok and val == 600

    theme_spec = SPECS_BY_KEY["appearance/theme"]
    ok, _, _ = theme_spec.validate("NeonRainbow")
    assert not ok
    ok, val, _ = theme_spec.validate("Dark")
    assert ok and val == "Dark"

    # Search finds controls across sections
    assert any(s.key == "appearance/theme" for s in search_settings("theme"))
    assert any(s.key == "retrieval/chunk_target_tokens" for s in search_settings("chunk"))
    assert any(s.key == "ai/ollama_url" for s in search_settings("ollama"))


def test_settings_repository_persistence_legacy_migration_and_reset(isolated_repo):
    events = []
    isolated_repo.subscribe(lambda k, v: events.append((k, v)))

    # Save & reload
    ok, err = isolated_repo.set("appearance/theme", "Dark")
    assert ok and not err
    assert isolated_repo.get("appearance/theme") == "Dark"
    assert ("appearance/theme", "Dark") in events

    # Invalid write rejected cleanly without corrupting previous value
    ok, err = isolated_repo.set("appearance/theme", "InvalidMode")
    assert not ok and err
    assert isolated_repo.get("appearance/theme") == "Dark"

    # Legacy ANVESH fallback (e.g. old ui/reduced_motion key)
    isolated_repo._legacy_qs.setValue("ui/reduced_motion", True)
    isolated_repo._legacy_qs.sync()
    assert isolated_repo.get("appearance/reduced_motion") is True

    # Reset single section restores only that section
    isolated_repo.set("retrieval/rrf_k", 42)
    count = isolated_repo.reset_section("appearance")
    assert count >= 1
    assert isolated_repo.get("appearance/theme") == SPECS_BY_KEY["appearance/theme"].default
    assert isolated_repo.get("retrieval/rrf_k") == 42

    # Reset all restores everything
    all_count = isolated_repo.reset_all()
    assert all_count == len(SETTINGS_SPECS)
    assert isolated_repo.get("retrieval/rrf_k") == SPECS_BY_KEY["retrieval/rrf_k"].default

    # Non-secret JSON export excludes credentials/secrets
    exported = isolated_repo.export_non_secret_json()
    parsed = json.loads(exported)
    assert parsed["product"] == "DRISHTI"
    assert "api_key" not in exported.lower()
    assert "supabase_publishable_key" not in exported.lower()


# ─── Settings Controller Tests ───


def test_settings_controller_stats_integrity_backup_export_and_secrets(test_settings, isolated_repo, tmp_path, monkeypatch):
    with session_scope() as session:
        session.add(
            Document(
                id="ctrl_doc_1",
                title="Hybrid Retrieval Benchmarks",
                authors="A. Researcher, B. Scholar",
                year=2025,
                journal="Journal of IR",
                doi="10.1234/ir.2025",
                filename="hybrid.pdf",
                file_path="",
                text_path="",
                page_count=12,
                source_fingerprint="fp_ctrl_1",
                status="Ready",
            )
        )
        session.commit()

    ctrl = SettingsController(test_settings, isolated_repo)

    # Overview stats reflect real DB rows
    st = ctrl.collect_overview_stats()
    assert st["documents"] == 1
    assert st["storage_total"] >= 0

    # Storage breakdown
    bd = ctrl.get_storage_breakdown()
    assert len(bd) >= 6
    assert any(name == "SQLite Database" for name, _, _ in bd)

    # Performance snapshot (no psutil required)
    perf = ctrl.get_performance_snapshot()
    assert perf["cpu_count"] >= 1
    assert perf["disk_total_gb"] > 0

    # SQLite integrity check
    ok, msg = ctrl.run_sqlite_integrity_check()
    assert ok and "ok" in msg.lower()

    # Backup create + validate + tampering rejection
    ok, msg, zip_path = ctrl.create_backup()
    assert ok and zip_path and zip_path.exists()
    v_ok, v_msg = ctrl.validate_backup(zip_path)
    assert v_ok and "verified" in v_msg.lower()

    tampered = tmp_path / "tampered.zip"
    with zipfile.ZipFile(zip_path, "r") as zin, zipfile.ZipFile(tampered, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "config/settings.json":
                data = data + b"TAMPERED"
            zout.writestr(item, data)
    t_ok, t_msg = ctrl.validate_backup(tampered)
    assert not t_ok and "integrity" in t_msg.lower()

    # Metadata exports (JSON / CSV / BibTeX)
    out_json = tmp_path / "lib.json"
    ok, _ = ctrl.export_library_metadata(out_json, "json")
    assert ok and json.loads(out_json.read_text(encoding="utf-8"))[0]["title"] == "Hybrid Retrieval Benchmarks"

    out_csv = tmp_path / "lib.csv"
    ok, _ = ctrl.export_library_metadata(out_csv, "csv")
    assert ok
    with out_csv.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 1 and rows[0]["doi"] == "10.1234/ir.2025"

    out_bib = tmp_path / "lib.bib"
    ok, _ = ctrl.export_library_metadata(out_bib, "bibtex")
    assert ok and "Hybrid Retrieval Benchmarks" in out_bib.read_text(encoding="utf-8")

    # Secret store masking via mock keyring
    mem_store = {}
    import types, sys
    fake_keyring = types.SimpleNamespace(
        set_password=lambda s, k, v: mem_store.__setitem__((s, k), v),
        get_password=lambda s, k: mem_store.get((s, k)),
        delete_password=lambda s, k: mem_store.pop((s, k), None),
    )
    monkeypatch.setitem(sys.modules, "keyring", fake_keyring)
    ok, _ = ctrl.set_secret("openrouter_api_key", "sk-test-secret-9876")
    assert ok
    present, masked = ctrl.get_secret_masked("openrouter_api_key")
    assert present and "9876" in masked and "sk-test-secret" not in masked
    ok, _ = ctrl.set_secret("openrouter_api_key", "")
    assert ok
    present, _ = ctrl.get_secret_masked("openrouter_api_key")
    assert not present


# ─── SettingsPage UI Navigation, Search & Live Theme Switching ───


def test_settings_page_lazy_load_search_and_live_theme_switch(qapp, test_settings, isolated_repo):
    orig_rm = AnimationManager.instance().reduced_motion
    try:
        win = MainWindow(test_settings)
        # Swap repo for isolated testing before opening settings
        win.settings_repo = isolated_repo
        win._open_settings()
        sp: SettingsPage = win.workspace_manager.get_workspace("settings_tab")

        # Initially only Overview is lazy-loaded
        assert "overview" in sp._sections
        assert len(sp._sections) == 1

        # Navigate across every single one of the 14 sections cleanly
        for spec in SECTIONS:
            sp.navigate_to_section(spec.id)
            assert spec.id in sp._sections
        assert len(sp._sections) == 14

        # Live search finds & navigates
        sp.search_input.setText("chunk")
        assert not sp.search_results_list.isHidden()
        assert sp.search_results_list.count() >= 1
        sp._on_search_hit_clicked(sp.search_results_list.item(0))
        assert sp.search_results_list.isHidden()
        assert sp.stack.currentWidget() is sp._sections["retrieval"]

        # Live Dark / Light theme switch updates active theme & COLORS palette
        sp.navigate_to_section("appearance")
        app_sec = sp._sections["appearance"]
        theme_row = next(r for r in app_sec.rows if r.spec.key == "appearance/theme")
        theme_row.control.setCurrentText("Dark")
        assert get_active_theme() == "dark"
        assert COLORS["bg_app"] == "#0B1320"

        theme_row.control.setCurrentText("Light")
        assert get_active_theme() == "light"
        assert COLORS["bg_app"] == "#F7F8FA"

        # Reset section button updates UI controls back to defaults
        theme_row.control.setCurrentText("Dark")
        sp._reset_current_section()
        assert isolated_repo.get("appearance/theme") == "Light"
        assert get_active_theme() == "light"

        win.close()
    finally:
        AnimationManager.instance().set_reduced_motion(orig_rm, persist=False)
