"""Centralized persistent settings repository backed by QSettings with legacy migration."""
from __future__ import annotations

import json
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QSettings

from anvesh.app.ui.settings.settings_schema import (
    SETTINGS_SPECS,
    SPECS_BY_KEY,
    SPECS_BY_SECTION,
)

logger = logging.getLogger(__name__)


class SettingsRepository:
    """
    Single source of truth for persisted DRISHTI desktop preferences.
    - Reads seamlessly from legacy QSettings('ANVESH', 'ANVESH') if new key is absent.
    - Validates every write against SettingSpec.
    - Never stores passwords or API keys in QSettings (use OS keyring).
    - Supports secret-free JSON configuration export.
    """

    def __init__(
        self,
        organization: str = "DRISHTI",
        application: str = "DRISHTI",
        legacy_organization: str = "ANVESH",
        legacy_application: str = "ANVESH",
    ) -> None:
        self._qs = QSettings(organization, application)
        self._legacy_qs = QSettings(legacy_organization, legacy_application)
        self._listeners: List[Callable[[str, Any], None]] = []

    def subscribe(self, cb: Callable[[str, Any], None]) -> None:
        if cb not in self._listeners:
            self._listeners.append(cb)

    def _emit(self, key: str, value: Any) -> None:
        for cb in list(self._listeners):
            try:
                cb(key, value)
            except Exception:
                pass

    def get(self, key: str, default: Any = None) -> Any:
        spec = SPECS_BY_KEY.get(key)
        fallback = spec.default if spec is not None else default
        if self._qs.contains(key):
            raw = self._qs.value(key, fallback)
        elif self._legacy_qs.contains(key):
            raw = self._legacy_qs.value(key, fallback)
        elif key == "appearance/reduced_motion" and self._legacy_qs.contains("ui/reduced_motion"):
            raw = self._legacy_qs.value("ui/reduced_motion", fallback)
        else:
            raw = fallback

        if spec is None:
            return raw
        ok, coerced, _ = spec.validate(raw)
        return coerced if ok else spec.default

    def set(self, key: str, value: Any) -> Tuple[bool, str]:
        spec = SPECS_BY_KEY.get(key)
        if spec is not None:
            ok, coerced, err = spec.validate(value)
            if not ok:
                return False, err
            value = coerced
        self._qs.setValue(key, value)
        # Keep legacy reduced_motion key in sync for AnimationManager compatibility
        if key == "appearance/reduced_motion":
            self._qs.setValue("ui/reduced_motion", bool(value))
        self._qs.sync()
        self._emit(key, value)
        return True, ""

    def get_all(self) -> Dict[str, Any]:
        return {spec.key: self.get(spec.key) for spec in SETTINGS_SPECS}

    def reset_section(self, section_id: str) -> int:
        specs = SPECS_BY_SECTION.get(section_id, [])
        for spec in specs:
            self._qs.setValue(spec.key, spec.default)
            self._emit(spec.key, spec.default)
        self._qs.sync()
        return len(specs)

    def reset_all(self) -> int:
        for spec in SETTINGS_SPECS:
            self._qs.setValue(spec.key, spec.default)
            self._emit(spec.key, spec.default)
        self._qs.sync()
        return len(SETTINGS_SPECS)

    def export_non_secret_json(self) -> str:
        """Export all typed configuration values cleanly — secrets are never stored here."""
        payload = {
            "product": "DRISHTI",
            "schema_version": 1,
            "settings": self.get_all(),
        }
        return json.dumps(payload, indent=2, sort_keys=True)
