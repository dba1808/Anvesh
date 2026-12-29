"""UI/UX Refinement verification tests (offscreen Qt)."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from anvesh.app.database.session import session_scope
from anvesh.app.models.document import Document
from anvesh.app.models.document_page import DocumentPage
from anvesh.app.services.research.corpus_service import CorpusService
from anvesh.app.repositories.document_repository import DocumentRepository
from anvesh.app.ui.animations.animation_manager import AnimationManager
from anvesh.app.ui.main_window import MainWindow
from anvesh.app.ui.pages.home_page import HomePage
from anvesh.app.ui.pages.library_page import LibraryPage
from anvesh.app.ui.pages.reader_page import ReaderPage
from anvesh.app.ui.pages.search_page import SearchPage
from anvesh.app.ui.pages.settings_page import SettingsPage
from anvesh.app.ui.styles.icons import get_icon


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_required_svg_icons_exist(qapp):
    for name in (
        "overview", "library", "discover", "reader", "search", "settings",
        "import", "close", "check", "warning", "info", "copy", "refresh",
        "chevron_left", "chevron_right", "zoom_in", "zoom_out", "folder", "workspace",
    ):
        icon = get_icon(name, "#0F1E36")
        assert not icon.isNull(), f"Missing SVG icon: {name}"


def test_main_window_tabs_reorder_and_bulk_close(qapp, test_settings):
    win = MainWindow(test_settings)
    wm = win.workspace_manager

    assert wm.get_workspace("home_tab") is not None
    t_search = win._open_search()
    t_lib = win._open_library_for_reader()
    t_reader = win._open_reader().tab_id

    ids_before = wm.tab_bar.tab_ids()
    assert ids_before == ["home_tab", t_search, t_lib, t_reader]

    # Reorder tab
    wm.tab_bar.reorder_tab(t_reader, t_search, insert_after=False)
    assert wm.tab_bar.tab_ids() == ["home_tab", t_reader, t_search, t_lib]

    # Keyboard cycling
    wm.activate_tab("home_tab")
    wm.next_tab()
    assert wm.active_tab_id() == t_reader
    wm.prev_tab()
    assert wm.active_tab_id() == "home_tab"

    # Close others preserves non-closable home_tab and anchor tab
    wm.close_other_tabs(t_search)
    assert "home_tab" in wm._workspaces
    assert t_search in wm._workspaces
    assert t_lib not in wm._workspaces
    win.close()


def test_home_page_loads_recent_documents_without_pages_count_bug(qapp, test_settings):
    with session_scope() as session:
        session.add(
            Document(
                id="home_doc_1",
                title="Attention Is All You Need",
                authors="Vaswani et al.",
                filename="attn.pdf",
                file_path="",
                text_path="",
                page_count=15,
                source_fingerprint="fp_home_1",
                status="Ready",
            )
        )
        session.commit()

    page = HomePage("home_test")
    assert page.recent_container.count() == 1
    page.deleteLater()


def test_reader_splitter_outline_zoom_and_evidence_navigation(qapp, test_settings):
    with session_scope() as session:
        session.add(
            Document(
                id="rdr_doc_1",
                title="Test Reader Paper",
                filename="rdr.pdf",
                file_path="",
                text_path="",
                page_count=2,
                source_fingerprint="fp_rdr_1",
                abstract="Abstract summary text.",
                status="Ready",
            )
        )
        session.add(DocumentPage(document_id="rdr_doc_1", page_number=1, text="First page introduces hybrid retrieval.", section_heading="Introduction"))
        session.add(DocumentPage(document_id="rdr_doc_1", page_number=2, text="Second page reports 92.4% Recall@10 on benchmark.", section_heading="Results"))
        session.commit()

    reader = ReaderPage("reader_test", "Reader", "reader", settings=test_settings)
    assert reader.splitter.count() == 3
    assert reader.toc_tree.topLevelItemCount() >= 2

    # Zoom controls
    start_pt = reader._font_pt
    reader._adjust_zoom(2.0)
    assert reader._font_pt == start_pt + 2.0
    reader._reset_zoom()
    assert reader._font_pt == ReaderPage._DEFAULT_FONT_PT

    # Navigate to evidence highlights snippet
    reader.navigate_to_evidence("rdr_doc_1", page_number=2, section_path="Results", text_snippet="92.4% Recall@10")
    assert len(reader.text_view.extraSelections()) == 1
    assert "Page 2" in reader.status_label.text()
    reader.deleteLater()


def test_library_drag_drop_onto_collection_and_corpus(qapp, test_settings):
    with session_scope() as session:
        doc = Document(
            id="lib_doc_1",
            title="Draggable Paper",
            filename="drag.pdf",
            file_path="",
            text_path="",
            source_fingerprint="fp_lib_1",
            status="Ready",
        )
        session.add(doc)
        coll = DocumentRepository(session).get_or_create_collection("Test Collection")
        corpus = CorpusService(session).create_corpus("Test Corpus")
        session.commit()
        coll_id = coll.id
        corpus_id = corpus.id

    lib = LibraryPage("lib_test", "Library", "library", settings=test_settings)
    assert lib.splitter.count() == 3

    # Trigger drop handlers directly with the same payload used by Qt MIME drag-and-drop
    lib._on_documents_dropped_to_group("collection", coll_id, ["lib_doc_1"])
    lib._on_documents_dropped_to_group("corpus", corpus_id, ["lib_doc_1"])

    with session_scope() as session:
        coll_docs = DocumentRepository(session).get_papers_in_collection(coll_id)
        corp_docs = CorpusService(session).get_corpus_documents(corpus_id)
        assert any(d.id == "lib_doc_1" for d in coll_docs)
        assert any(d.id == "lib_doc_1" for d in corp_docs)
    lib.deleteLater()


def test_search_page_splitter_and_controls(qapp, test_settings):
    page = SearchPage("search_test", "Search", "search", settings=test_settings)
    assert page.splitter.count() == 3
    assert page.method_combo.count() == 3
    assert page.scope_combo.count() == 3
    assert page.top_k_spin.value() >= 5
    page.deleteLater()


def test_settings_reduced_motion_and_animation_manager(qapp, test_settings):
    mgr = AnimationManager.instance()
    orig = mgr.reduced_motion
    try:
        settings_page = SettingsPage("settings_test", "Settings", "settings", test_settings, lambda: None)
        # Check Retrieval section reports indexed document count
        settings_page.navigate_to_section("retrieval")
        retrieval_sec = settings_page._sections["retrieval"]
        assert "Documents indexed:" in retrieval_sec.health_lbl.text()

        # Check Appearance section toggles AnimationManager reduced motion cleanly
        settings_page.navigate_to_section("appearance")
        appearance_sec = settings_page._sections["appearance"]
        rm_row = next(r for r in appearance_sec.rows if r.spec.key == "appearance/reduced_motion")
        rm_row.control.setChecked(True)
        assert mgr.reduced_motion is True
        rm_row.control.setChecked(False)
        assert mgr.reduced_motion is False
        settings_page.deleteLater()
    finally:
        mgr.set_reduced_motion(orig, persist=False)
