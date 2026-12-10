"""
kenforma.gpu.transparent_fraction
=================================
How many pixels pay for the transparent second layer.

Debug mode 4 writes red 255 when the front hit's alpha is below
0.999 and red 0 when that hit is opaque. A miss has already been
written as background, whose red is nowhere near 255. This module
turns that framebuffer into a count. The GL half is a readback in
the viewport; everything that can be wrong about the count lives
here, where it can be tested without a GPU.

The fraction is transparent pixels over the whole frame. That is
the share of pixels that enter the exit walk and, on a back hit,
the second shade. It is the number that decides whether a cheaper
back march (opaque-only) or a cheaper back shade is worth doing.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class TransparentFraction:
    """One frame's transparent-pixel count."""

    pixels: int
    transparent: int

    @property
    def fraction(self) -> float:
        """Transparent pixels over the framebuffer. 0 when it is empty."""
        if self.pixels <= 0:
            return 0.0
        return self.transparent / self.pixels


def transparent_pixel_fraction(rgba) -> TransparentFraction:
    """Count red-255 pixels in a debug mode 4 framebuffer.

    ``rgba`` is HxWx4 uint8, the same shape ``glReadPixels`` yields.
    Red 255 is a transparent front hit. Any other red, including the
    background, is not.
    """
    frame = np.asarray(rgba)
    if frame.ndim != 3 or frame.shape[-1] < 1:
        raise ValueError(
            f'transparent-fraction frame must be HxWx4, got {frame.shape}')
    red = frame[..., 0]
    pixels = int(red.size)
    transparent = int(np.count_nonzero(red == 255))
    return TransparentFraction(pixels=pixels, transparent=transparent)
