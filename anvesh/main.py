import logging
import os
import sys
import traceback
import warnings
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Suppress external library warnings and TensorFlow log noise
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"
os.environ["TF_ENABLE_ONEDNN_OPTS"] = "0"
warnings.filterwarnings("ignore", category=FutureWarning)

from anvesh.app.services.logging_service import configure_logging, setup_global_exception_handler


logger = logging.getLogger(__name__)


def main() -> int:
    # Phase 1: Load settings and configure logging FIRST
    # This must succeed before anything else so errors can be logged.
    try:
        from anvesh.app.config.settings import Settings
        settings = Settings.load()
        configure_logging(settings.logs_dir)
    except Exception as exc:
        # Last resort: write to stderr and show a basic message
        print(f"DRISHTI startup failed during configuration: {exc}", file=sys.stderr)
        traceback.print_exc()
        # Try to show a Qt dialog even without full init
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox
            app = QApplication.instance() or QApplication(sys.argv)
            QMessageBox.critical(None, "DRISHTI — Startup Error",
                                 f"Failed to load application configuration.\n\n{exc}")
        except Exception:
            pass
        return 1

    logger.info("DRISHTI starting")

    # Phase 2: Initialize database
    try:
        from anvesh.app.database.session import init_database
        init_database(settings.database_url)
        logger.info("Database initialized: %s", settings.database_url)
    except Exception as exc:
        logger.exception("Database initialization failed")
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox
            app = QApplication.instance() or QApplication(sys.argv)
            QMessageBox.critical(None, "DRISHTI — Database Error",
                                 f"Failed to initialize the database.\n\n{exc}")
        except Exception:
            pass
        return 1

    # Phase 3: Create Qt application
    try:
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(sys.argv)
        app.setApplicationName("DRISHTI")
        app.setOrganizationName("DRISHTI")
        from anvesh.app.ui.styles.brand import get_logo_icon
        app.setWindowIcon(get_logo_icon(64))
    except Exception as exc:
        logger.exception("Qt application initialization failed")
        return 1

    # Install global exception handler
    setup_global_exception_handler(settings.logs_dir)

    # Phase 4: Create and show main window
    try:
        from anvesh.app.ui.main_window import MainWindow
        window = MainWindow(settings)
        window.show()
        logger.info("DRISHTI main window displayed")
    except Exception as exc:
        logger.exception("Failed to create main window")
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.critical(None, "DRISHTI — Startup Error",
                             f"Failed to create the application window.\n\n"
                             f"Technical details have been recorded in the application log.\n\n"
                             f"Log location: {settings.logs_dir / 'anvesh.log'}")
        return 1

    return app.exec()
