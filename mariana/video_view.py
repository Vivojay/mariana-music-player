"""Picture-only navigation in the standalone host window.

Adapted from integrate/video-pan (1a47e51). Translation is measured in
fractions of the stage, so a resize preserves the viewed region. The
decoder and detection model continue to operate on the full frame.
"""
from __future__ import annotations

from dataclasses import dataclass

MIN_ZOOM = 1.0
MAX_ZOOM = 4.0
ZOOM_STEP = 1.25


def _clamp(value: float, zoom: float) -> float:
    limit = (zoom - 1) / 2
    return min(limit, max(-limit, value))


@dataclass(frozen=True, slots=True)
class ViewTransform:
    zoom: float = MIN_ZOOM
    x: float = 0.0
    y: float = 0.0

    def step(self, direction: int) -> ViewTransform:
        if not direction:
            return self
        scale = self.zoom * ZOOM_STEP if direction > 0 else self.zoom / ZOOM_STEP
        zoom = min(MAX_ZOOM, max(MIN_ZOOM, scale))
        return ViewTransform(zoom, _clamp(self.x, zoom), _clamp(self.y, zoom))

    def pan(self, dx: float, dy: float) -> ViewTransform:
        return ViewTransform(self.zoom, _clamp(self.x + dx, self.zoom), _clamp(self.y + dy, self.zoom))

    def source_box(self, size):
        """Return Pillow's input rectangle without allocating an enlarged frame."""
        width, height = size
        left = max(0.0, (.5 - (.5 + self.x) / self.zoom) * width)
        top = max(0.0, (.5 - (.5 + self.y) / self.zoom) * height)
        return left, top, min(width, left + width / self.zoom), min(height, top + height / self.zoom)

    def project(self, bounds):
        """Map a normalized detector box to the visible portion of the image."""
        x0, y0, x1, y1 = bounds
        left = max(0.0, (x0 - .5) * self.zoom + .5 + self.x)
        top = max(0.0, (y0 - .5) * self.zoom + .5 + self.y)
        right = min(1.0, (x1 - .5) * self.zoom + .5 + self.x)
        bottom = min(1.0, (y1 - .5) * self.zoom + .5 + self.y)
        if right <= left or bottom <= top:
            return None
        return left, top, right, bottom


class PictureNavigation:
    """Only Tk callbacks mutate this state. The next tick coalesces rapid input."""

    def __init__(self, root, canvas, display_size):
        self._size = display_size
        self.reset()
        canvas.bind("<MouseWheel>", lambda e: self.wheel(e.delta))
        if root.tk.call("tk", "windowingsystem") == "x11":
            canvas.bind("<Button-4>", lambda e: self.wheel(1))
            canvas.bind("<Button-5>", lambda e: self.wheel(-1))
        canvas.bind("<ButtonPress-1>", self.start)
        canvas.bind("<B1-Motion>", self.move)
        canvas.bind("<ButtonRelease-1>", self.end)
        canvas.bind("<Double-Button-1>", self.reset)
        root.bind("<Key-plus>", lambda e: self.wheel(1))
        root.bind("<Key-equal>", lambda e: self.wheel(1))
        root.bind("<Key-minus>", lambda e: self.wheel(-1))
        root.bind("<Key-0>", self.reset)

    def reset(self, event=None):
        self.view = ViewTransform()
        self.end()

    def wheel(self, delta):
        self.end()
        self.view = self.view.step(delta)

    def start(self, event):
        self._drag = event.x, event.y, self.view

    def move(self, event):
        if self._drag is None:
            return
        x, y, origin = self._drag
        width, height = self._size()
        self.view = origin.pan((event.x - x) / width, (event.y - y) / height)

    def end(self, event=None):
        self._drag = None
