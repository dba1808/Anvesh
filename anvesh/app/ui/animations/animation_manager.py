from __future__ import annotations

import os
from typing import Callable, List, Optional

from PySide6.QtCore import (
    QEasingCurve,
    QObject,
    QParallelAnimationGroup,
    QPropertyAnimation,
    QRect,
    QSettings,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGraphicsOpacityEffect, QSplitter, QWidget


class AnimationManager(QObject):
    """
    Centralized animation system supporting subtle fade, slide, splitter reveal,
    highlight pulse, and a persistent reduced-motion preference.
    """

    reduced_motion_changed = Signal(bool)
    _instance: Optional["AnimationManager"] = None

    def __init__(self) -> None:
        super().__init__()
        env_val = os.environ.get("DRISHTI_REDUCED_MOTION")
        if env_val is None:
            env_val = os.environ.get("ANVESH_REDUCED_MOTION")
        if env_val is not None:
            self.reduced_motion = env_val == "1"
        else:
            qs = QSettings("DRISHTI", "DRISHTI")
            if qs.contains("ui/reduced_motion"):
                self.reduced_motion = bool(qs.value("ui/reduced_motion", False, type=bool))
            else:
                legacy_qs = QSettings("ANVESH", "ANVESH")
                self.reduced_motion = bool(legacy_qs.value("ui/reduced_motion", False, type=bool))

    @classmethod
    def instance(cls) -> "AnimationManager":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def set_reduced_motion(self, enabled: bool, persist: bool = True) -> None:
        enabled = bool(enabled)
        if self.reduced_motion == enabled:
            return
        self.reduced_motion = enabled
        if persist:
            try:
                qs = QSettings("DRISHTI", "DRISHTI")
                qs.setValue("ui/reduced_motion", enabled)
            except Exception:
                pass
        self.reduced_motion_changed.emit(enabled)

    def _stop_existing(self, widget: QWidget) -> None:
        if hasattr(widget, "_active_animations"):
            for a in list(widget._active_animations):
                try:
                    a.stop()
                except RuntimeError:
                    pass
            widget._active_animations.clear()

    def _track(self, widget: QWidget, anim) -> None:
        if not hasattr(widget, "_active_animations"):
            widget._active_animations = []
        widget._active_animations.append(anim)

        def _cleanup():
            try:
                if hasattr(widget, "_active_animations") and anim in widget._active_animations:
                    widget._active_animations.remove(anim)
            except RuntimeError:
                pass

        anim.finished.connect(_cleanup)

    def _create_noop_animation(self, parent: QObject) -> QVariantAnimation:
        """Create a safe zero-duration animation that avoids Qt dummy property warnings."""
        anim = QVariantAnimation(parent)
        anim.setDuration(0)
        anim.setStartValue(0)
        anim.setEndValue(1)
        anim.start()
        return anim

    def fade_in(self, widget: QWidget, duration: int = 150):
        """Fade in a widget smoothly and remove the graphics effect on completion."""
        if self.reduced_motion:
            widget.show()
            return self._create_noop_animation(widget)

        self._stop_existing(widget)

        try:
            effect = QGraphicsOpacityEffect(widget)
            widget.setGraphicsEffect(effect)
            widget.show()

            anim = QPropertyAnimation(effect, b"opacity", widget)
            anim._effect_ref = effect
            anim.setDuration(duration)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.OutQuad)

            def on_finished():
                try:
                    widget.setGraphicsEffect(None)
                except (RuntimeError, AttributeError):
                    pass

            anim.finished.connect(on_finished)
            self._track(widget, anim)
            anim.start()
            return anim
        except RuntimeError:
            widget.show()
            return self._create_noop_animation(widget)

    def fade_out(self, widget: QWidget, duration: int = 140):
        """Fade out and hide a widget smoothly."""
        if self.reduced_motion:
            widget.hide()
            return self._create_noop_animation(widget)

        self._stop_existing(widget)

        try:
            effect = QGraphicsOpacityEffect(widget)
            widget.setGraphicsEffect(effect)
            effect.setOpacity(1.0)

            anim = QPropertyAnimation(effect, b"opacity", widget)
            anim._effect_ref = effect
            anim.setDuration(duration)
            anim.setStartValue(1.0)
            anim.setEndValue(0.0)
            anim.setEasingCurve(QEasingCurve.InQuad)

            def on_finished():
                try:
                    widget.hide()
                    widget.setGraphicsEffect(None)
                except (RuntimeError, AttributeError):
                    pass

            anim.finished.connect(on_finished)
            self._track(widget, anim)
            anim.start()
            return anim
        except RuntimeError:
            widget.hide()
            return self._create_noop_animation(widget)

    def animate_splitter_sizes(
        self,
        splitter: QSplitter,
        target_sizes: List[int],
        duration: int = 160,
        on_finished: Optional[Callable[[], None]] = None,
    ):
        """Smoothly animate QSplitter pane sizes (instant when reduced motion is enabled)."""
        start_sizes = list(splitter.sizes())
        if self.reduced_motion or len(start_sizes) != len(target_sizes) or duration <= 0:
            splitter.setSizes(target_sizes)
            if on_finished:
                on_finished()
            return self._create_noop_animation(splitter)

        self._stop_existing(splitter)
        anim = QVariantAnimation(splitter)
        anim.setDuration(duration)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)

        def _step(progress: float):
            try:
                blended = [
                    int(round(s + (t - s) * progress))
                    for s, t in zip(start_sizes, target_sizes)
                ]
                splitter.setSizes(blended)
            except RuntimeError:
                pass

        anim.valueChanged.connect(_step)

        def _done():
            try:
                splitter.setSizes(target_sizes)
            except RuntimeError:
                pass
            if on_finished:
                on_finished()

        anim.finished.connect(_done)
        self._track(splitter, anim)
        anim.start()
        return anim

    def color_transition(
        self,
        widget: QWidget,
        start_color: QColor,
        end_color: QColor,
        on_value: Optional[Callable[[QColor], None]] = None,
        duration: int = 160,
    ) -> QVariantAnimation:
        """Animate between two QColors, invoking on_value for each step."""
        anim = QVariantAnimation(widget)
        anim.setDuration(0 if self.reduced_motion else duration)
        anim.setStartValue(start_color)
        anim.setEndValue(end_color)
        anim.setEasingCurve(QEasingCurve.OutQuad)
        if on_value:
            anim.valueChanged.connect(on_value)
        self._track(widget, anim)
        anim.start()
        return anim

    def slide_geometry(
        self, widget: QWidget, start_rect: QRect, end_rect: QRect, duration: int = 180
    ) -> QPropertyAnimation:
        """Animate the geometry of a widget."""
        anim = QPropertyAnimation(widget, b"geometry", widget)
        anim.setDuration(0 if self.reduced_motion else duration)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.setStartValue(start_rect)
        anim.setEndValue(end_rect)
        self._track(widget, anim)
        anim.start()
        return anim

    def parallel_fade_and_slide(
        self, widget: QWidget, start_rect: QRect, end_rect: QRect, duration: int = 180
    ):
        """Subtle parallel entrance animation combining geometry slide and opacity fade."""
        if self.reduced_motion:
            widget.setGeometry(end_rect)
            widget.show()
            return self._create_noop_animation(widget)

        self._stop_existing(widget)
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        widget.show()

        group = QParallelAnimationGroup(widget)
        group._effect_ref = effect

        fade = QPropertyAnimation(effect, b"opacity", group)
        fade.setDuration(duration)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(QEasingCurve.OutQuad)

        slide = QPropertyAnimation(widget, b"geometry", group)
        slide.setDuration(duration)
        slide.setStartValue(start_rect)
        slide.setEndValue(end_rect)
        slide.setEasingCurve(QEasingCurve.OutCubic)

        group.addAnimation(fade)
        group.addAnimation(slide)

        def _done():
            try:
                widget.setGraphicsEffect(None)
            except (RuntimeError, AttributeError):
                pass

        group.finished.connect(_done)
        self._track(widget, group)
        group.start()
        return group
