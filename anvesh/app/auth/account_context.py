from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable, List, Optional


@dataclass(frozen=True)
class UserIdentity:
    """Authoritative authenticated user identity (never stores tokens or passwords)."""

    user_id: str
    email: str
    display_name: str = ""
    email_verified: bool = False
    is_offline: bool = False


class AccountContext:
    """
    Single application-level authoritative identity context.
    Thread-safe with a monotonically increasing generation counter so background
    workers can detect logout or account switches and abort stale callbacks.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._user: Optional[UserIdentity] = None
        self._generation: int = 0
        self._listeners: List[Callable[[Optional[UserIdentity], int], None]] = []

    def get_current_user(self) -> Optional[UserIdentity]:
        with self._lock:
            return self._user

    def get_user_id(self) -> Optional[str]:
        with self._lock:
            return self._user.user_id if self._user else None

    def get_generation(self) -> int:
        with self._lock:
            return self._generation

    def is_authenticated(self) -> bool:
        with self._lock:
            return self._user is not None

    def is_generation_current(self, expected_generation: int, expected_user_id: Optional[str] = None) -> bool:
        """Returns False if user logged out or switched accounts since job started."""
        with self._lock:
            if self._generation != expected_generation:
                return False
            if expected_user_id is not None:
                if self._user is None or self._user.user_id != expected_user_id:
                    return False
            return True

    def set_user(self, user: UserIdentity) -> int:
        with self._lock:
            self._user = user
            self._generation += 1
            gen = self._generation
            listeners = list(self._listeners)
        for cb in listeners:
            try:
                cb(user, gen)
            except Exception:
                pass
        return gen

    def clear(self) -> int:
        with self._lock:
            self._user = None
            self._generation += 1
            gen = self._generation
            listeners = list(self._listeners)
        for cb in listeners:
            try:
                cb(None, gen)
            except Exception:
                pass
        return gen

    def subscribe(self, callback: Callable[[Optional[UserIdentity], int], None]) -> None:
        with self._lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def unsubscribe(self, callback: Callable[[Optional[UserIdentity], int], None]) -> None:
        with self._lock:
            if callback in self._listeners:
                self._listeners.remove(callback)
