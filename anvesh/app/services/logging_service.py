from __future__ import annotations

import logging
import sys
import traceback
from pathlib import Path


def configure_logging(logs_dir: Path) -> None:
    """Configure application logging to file and console."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / "anvesh.log"

    # Clear existing handlers to avoid duplicates on workspace switch
    root_logger = logging.getLogger()
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )


def setup_global_exception_handler(logs_dir: Path) -> None:
    """Install a global exception hook that logs unhandled exceptions
    and shows a user-friendly error dialog instead of crashing silently."""
    logger = logging.getLogger("anvesh.crash")
    log_file = logs_dir / "anvesh.log"

    def _exception_hook(exc_type, exc_value, exc_tb):
        # Don't intercept KeyboardInterrupt
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return

        tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logger.critical("Unhandled exception:\n%s", tb_text)

        # Show user-friendly dialog
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton
            import os
            import subprocess

            app = QApplication.instance()
            if app is None:
                return

            msg = QMessageBox()
            msg.setWindowTitle("DRISHTI — Unexpected Error")
            msg.setIcon(QMessageBox.Critical)
            msg.setText(
                "DRISHTI encountered an unexpected problem.\n\n"
                "The application recorded the technical details\n"
                "in the application log."
            )
            msg.setInformativeText(str(log_file))

            view_btn = msg.addButton("View Log", QMessageBox.ActionRole)
            msg.addButton("Close", QMessageBox.RejectRole)
            msg.exec()

            if msg.clickedButton() == view_btn:
                try:
                    if sys.platform.startswith("win"):
                        os.startfile(str(log_file))  # type: ignore[attr-defined]
                    elif sys.platform == "darwin":
                        subprocess.Popen(["open", str(log_file)])
                    else:
                        subprocess.Popen(["xdg-open", str(log_file)])
                except Exception:
                    pass
        except Exception:
            # If even the error dialog fails, just print to stderr
            print(f"DRISHTI critical error: {exc_value}", file=sys.stderr)

    sys.excepthook = _exception_hook
