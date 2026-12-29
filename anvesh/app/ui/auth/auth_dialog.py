from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from anvesh.app.auth.auth_manager import AuthManager, AuthResult
from anvesh.app.ui.components.shared_widgets import StatusPill
from anvesh.app.ui.styles.brand import APP_NAME, get_logo_pixmap
from anvesh.app.ui.styles.theme import COLORS, build_stylesheet, get_active_theme


class _AuthWorker(QThread):
    completed = Signal(object)  # AuthResult

    def __init__(self, fn, parent=None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            res = self._fn()
        except Exception as exc:
            res = AuthResult(False, message=str(exc))
        self.completed.emit(res)


class AuthDialog(QDialog):
    """
    Native DRISHTI Login / Registration / Password Reset dialog.
    Compact, restrained academic aesthetic matching the main desktop workspace.
    """

    authenticated = Signal(object)  # UserIdentity

    def __init__(self, auth_manager: AuthManager, parent: Optional[QWidget] = None, allow_offline: bool = True) -> None:
        super().__init__(parent)
        self.auth = auth_manager
        self._allow_offline = allow_offline
        self._worker: Optional[_AuthWorker] = None

        self.setWindowTitle(f"{APP_NAME} — Account Sign In")
        self.setMinimumWidth(430)
        self.setMaximumWidth(490)
        self.setStyleSheet(build_stylesheet(get_active_theme()))
        self._build()
        self.adjustSize()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)

        # Header
        brand_row = QHBoxLayout()
        logo = QLabel()
        logo.setFixedSize(30, 30)
        logo.setPixmap(get_logo_pixmap(30))
        brand_row.addWidget(logo)
        brand = QLabel(f"{APP_NAME} Account")
        brand.setStyleSheet(f"font-size: 14pt; font-weight: 800; color: {COLORS['navy']};")
        brand_row.addWidget(brand)
        brand_row.addStretch()

        self.config_pill = StatusPill(
            "Cloud Ready" if self.auth.is_configured else "Not Configured",
            "success" if self.auth.is_configured else "warning",
        )
        brand_row.addWidget(self.config_pill)
        root.addLayout(brand_row)

        if not self.auth.is_configured:
            notice = QFrame()
            notice.setObjectName("PanelFlat")
            nl = QVBoxLayout(notice)
            nl.setContentsMargins(12, 10, 12, 10)
            msg = QLabel(
                "Supabase is not configured yet. Add SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY "
                "to your .env file to enable cloud accounts and sync. You can continue offline locally."
            )
            msg.setObjectName("SmallLabel")
            msg.setWordWrap(True)
            nl.addWidget(msg)
            root.addWidget(notice)

        # Stacked forms: 0 = Login, 1 = Register, 2 = Reset
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_login_page())
        self.stack.addWidget(self._build_register_page())
        self.stack.addWidget(self._build_reset_page())
        root.addWidget(self.stack)

        # Status / error feedback
        self.feedback_label = QLabel("")
        self.feedback_label.setWordWrap(True)
        self.feedback_label.setStyleSheet(f"font-size: 8.5pt; color: {COLORS['danger']};")
        self.feedback_label.hide()
        root.addWidget(self.feedback_label)

        # Bottom offline link
        if self._allow_offline:
            bottom = QHBoxLayout()
            bottom.addStretch()
            offline_btn = QPushButton("Continue Offline (Local Workspace)")
            offline_btn.setObjectName("LinkButton")
            offline_btn.clicked.connect(self.reject)
            bottom.addWidget(offline_btn)
            bottom.addStretch()
            root.addLayout(bottom)

    def _build_login_page(self) -> QWidget:
        w = QFrame()
        w.setObjectName("Panel")
        layout = QVBoxLayout(w)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        layout.addWidget(QLabel("Sign in to your research workspace", objectName="SectionTitle"))

        self.login_email = QLineEdit()
        self.login_email.setPlaceholderText("Email address")
        layout.addWidget(self.login_email)

        self.login_password = QLineEdit()
        self.login_password.setPlaceholderText("Password")
        self.login_password.setEchoMode(QLineEdit.Password)
        self.login_password.returnPressed.connect(self._on_login)
        layout.addWidget(self.login_password)

        self.login_btn = QPushButton("Sign In")
        self.login_btn.setObjectName("PrimaryButton")
        self.login_btn.setEnabled(self.auth.is_configured)
        self.login_btn.clicked.connect(self._on_login)
        layout.addWidget(self.login_btn)

        links = QHBoxLayout()
        to_reg = QPushButton("Create account")
        to_reg.setObjectName("LinkButton")
        to_reg.clicked.connect(lambda: self._switch_page(1))
        links.addWidget(to_reg)
        links.addStretch()
        to_reset = QPushButton("Forgot password?")
        to_reset.setObjectName("LinkButton")
        to_reset.clicked.connect(lambda: self._switch_page(2))
        links.addWidget(to_reset)
        layout.addLayout(links)
        return w

    def _build_register_page(self) -> QWidget:
        w = QFrame()
        w.setObjectName("Panel")
        layout = QVBoxLayout(w)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        layout.addWidget(QLabel(f"Create a new {APP_NAME} account", objectName="SectionTitle"))

        self.reg_name = QLineEdit()
        self.reg_name.setPlaceholderText("Display name (optional)")
        layout.addWidget(self.reg_name)

        self.reg_email = QLineEdit()
        self.reg_email.setPlaceholderText("Email address")
        layout.addWidget(self.reg_email)

        self.reg_password = QLineEdit()
        self.reg_password.setPlaceholderText("Password (min 8 characters)")
        self.reg_password.setEchoMode(QLineEdit.Password)
        self.reg_password.returnPressed.connect(self._on_register)
        layout.addWidget(self.reg_password)

        self.reg_btn = QPushButton("Create Account")
        self.reg_btn.setObjectName("PrimaryButton")
        self.reg_btn.setEnabled(self.auth.is_configured)
        self.reg_btn.clicked.connect(self._on_register)
        layout.addWidget(self.reg_btn)

        back = QPushButton("← Back to Sign In")
        back.setObjectName("LinkButton")
        back.clicked.connect(lambda: self._switch_page(0))
        layout.addWidget(back)
        return w

    def _build_reset_page(self) -> QWidget:
        w = QFrame()
        w.setObjectName("Panel")
        layout = QVBoxLayout(w)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        layout.addWidget(QLabel("Reset password", objectName="SectionTitle"))
        info = QLabel("Enter your registered email address to receive a password reset link.")
        info.setObjectName("SmallLabel")
        info.setWordWrap(True)
        layout.addWidget(info)

        self.reset_email = QLineEdit()
        self.reset_email.setPlaceholderText("Email address")
        self.reset_email.returnPressed.connect(self._on_reset)
        layout.addWidget(self.reset_email)

        self.reset_btn = QPushButton("Send Reset Link")
        self.reset_btn.setObjectName("PrimaryButton")
        self.reset_btn.setEnabled(self.auth.is_configured)
        self.reset_btn.clicked.connect(self._on_reset)
        layout.addWidget(self.reset_btn)

        back = QPushButton("← Back to Sign In")
        back.setObjectName("LinkButton")
        back.clicked.connect(lambda: self._switch_page(0))
        layout.addWidget(back)
        return w

    def _switch_page(self, idx: int) -> None:
        self.feedback_label.hide()
        self.stack.setCurrentIndex(idx)

    def _set_busy(self, busy: bool) -> None:
        for btn in (self.login_btn, self.reg_btn, self.reset_btn):
            btn.setEnabled((not busy) and self.auth.is_configured)

    def _show_feedback(self, message: str, is_error: bool = True) -> None:
        color = COLORS["danger"] if is_error else COLORS["success"]
        self.feedback_label.setStyleSheet(f"font-size: 8.5pt; color: {color};")
        self.feedback_label.setText(message)
        self.feedback_label.show()

    def _run_async(self, fn, on_done) -> None:
        if self._worker and self._worker.isRunning():
            return
        self._set_busy(True)
        self.feedback_label.hide()
        self._worker = _AuthWorker(fn, parent=self)
        self._worker.completed.connect(on_done)
        self._worker.start()

    def _on_login(self) -> None:
        email = self.login_email.text().strip()
        password = self.login_password.text()
        self._run_async(lambda: self.auth.sign_in(email, password), self._on_auth_result)

    def _on_register(self) -> None:
        name = self.reg_name.text().strip()
        email = self.reg_email.text().strip()
        password = self.reg_password.text()
        self._run_async(lambda: self.auth.sign_up(email, password, name), self._on_auth_result)

    def _on_reset(self) -> None:
        email = self.reset_email.text().strip()
        self._run_async(lambda: self.auth.reset_password(email), self._on_reset_result)

    def _on_auth_result(self, res: AuthResult) -> None:
        self._set_busy(False)
        if res.success and res.user and not res.requires_email_verification:
            self.authenticated.emit(res.user)
            self.accept()
        elif res.requires_email_verification:
            self._show_feedback(res.message, is_error=False)
        else:
            self._show_feedback(res.message or "Authentication failed.", is_error=True)

    def _on_reset_result(self, res: AuthResult) -> None:
        self._set_busy(False)
        self._show_feedback(res.message, is_error=not res.success)
