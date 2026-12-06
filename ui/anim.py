"""Переиспользуемые анимации интерфейса (тени, fade, stagger, hover)."""

from __future__ import annotations

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QEvent,
    QObject,
    QPropertyAnimation,
    QVariantAnimation,
)
from PySide6.QtWidgets import (
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QWidget,
)

from ui import theme


def _clear_effect(widget: QWidget, effect) -> None:
    if widget.graphicsEffect() is effect:
        widget.setGraphicsEffect(None)


def make_shadow(
    widget: QWidget,
    blur: float = 18,
    dy: float = 3,
    alpha: int = 90,
) -> QGraphicsDropShadowEffect:
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, dy)
    color = theme.qcolor("shadow")
    color.setAlpha(alpha)
    effect.setColor(color)
    widget.setGraphicsEffect(effect)
    return effect


class HoverShadow(QObject):
    """Мягкая тень карточки: усиливается при наведении."""

    def __init__(
        self,
        widget: QWidget,
        blur: float = 14,
        hover_blur: float = 24,
        dy: float = 2,
        hover_dy: float = 5,
        alpha: int = 80,
    ) -> None:
        super().__init__(widget)
        self.widget = widget
        self._effect = make_shadow(widget, blur, dy, alpha)
        self._normal = (float(blur), float(dy))
        self._hover = (float(hover_blur), float(hover_dy))
        self._progress = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(theme.DURATION["hover"])
        self._anim.setEasingCurve(theme.EASING["out_cubic"])
        self._anim.valueChanged.connect(self._apply)
        widget.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:
        if obj is self.widget:
            if event.type() == QEvent.Type.Enter:
                self._to(1.0)
            elif event.type() == QEvent.Type.Leave:
                self._to(0.0)
        return False

    def _to(self, target: float) -> None:
        if self._anim.state() == QAbstractAnimation.State.Running:
            self._anim.stop()
        self._anim.setStartValue(self._progress)
        self._anim.setEndValue(target)
        self._anim.start()

    def _apply(self, value) -> None:
        self._progress = float(value)
        b0, d0 = self._normal
        b1, d1 = self._hover
        self._effect.setBlurRadius(b0 + (b1 - b0) * self._progress)
        self._effect.setOffset(0, d0 + (d1 - d0) * self._progress)


def fade_in(
    widget: QWidget,
    start: float = 0.0,
    end: float = 1.0,
    duration: int | None = None,
) -> QPropertyAnimation | None:
    if widget is None:
        return None
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(start)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(duration or theme.DURATION["fade"])
    anim.setStartValue(start)
    anim.setEndValue(end)
    anim.setEasingCurve(theme.EASING["out_cubic"])
    anim.finished.connect(lambda: _clear_effect(widget, effect))
    anim.start()
    return anim


def stagger_in(
    widgets: list[QWidget],
    delay: int | None = None,
    duration: int | None = None,
    max_items: int = 8,
    on_done=None,
) -> QVariantAnimation | None:
    """Появление карточек лесенкой: одна анимация на всю пачку."""
    items = [widget for widget in widgets[:max_items] if widget is not None]
    if not items:
        return None

    delay = delay or theme.DURATION["stagger"]
    duration = duration or theme.DURATION["micro"]
    curve = QEasingCurve(theme.EASING["out_cubic"])

    effects: list[tuple[QWidget, QGraphicsOpacityEffect]] = []
    for widget in items:
        effect = QGraphicsOpacityEffect(widget)
        effect.setOpacity(0.0)
        widget.setGraphicsEffect(effect)
        effects.append((widget, effect))

    total = duration + delay * (len(items) - 1)
    anim = QVariantAnimation(items[0])
    anim.setDuration(total)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.Type.Linear)

    def update(value) -> None:
        progress = float(value) * total
        for index, (_, effect) in enumerate(effects):
            local = (progress - index * delay) / duration
            local = max(0.0, min(1.0, local))
            effect.setOpacity(curve.valueForProgress(local))

    def done() -> None:
        for widget, effect in effects:
            _clear_effect(widget, effect)
            if on_done is not None:
                on_done(widget)

    anim.valueChanged.connect(update)
    anim.finished.connect(done)
    anim.start()
    return anim


def press_opacity(widget: QWidget, pressed_opacity: float = 0.72) -> None:
    """Лёгкий press-эффект: кратковременное затемнение кнопки."""
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(1.0)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(theme.DURATION["micro"] // 2)
    anim.setEasingCurve(theme.EASING["out_cubic"])

    def animate(target: float) -> None:
        if anim.state() == QAbstractAnimation.State.Running:
            anim.stop()
        anim.setStartValue(effect.opacity())
        anim.setEndValue(target)
        anim.start()

    widget.pressed.connect(lambda: animate(pressed_opacity))
    widget.released.connect(lambda: animate(1.0))
