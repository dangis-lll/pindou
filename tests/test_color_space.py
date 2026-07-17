from __future__ import annotations

import numpy as np

from pindou.core.color_space import delta_e_ciede2000, srgb_to_lab, srgb_to_oklab


def test_ciede2000_reference_pair() -> None:
    left = np.array([50.0, 2.6772, -79.7751])
    right = np.array([50.0, 0.0, -82.7485])
    assert abs(float(delta_e_ciede2000(left, right)) - 2.0425) < 0.0001


def test_rgb_conversions_have_expected_shape_and_neutral_axis() -> None:
    rgb = np.array([[0, 0, 0], [128, 128, 128], [255, 255, 255]], dtype=np.uint8)
    lab = srgb_to_lab(rgb); oklab = srgb_to_oklab(rgb)
    assert lab.shape == (3, 3) and oklab.shape == (3, 3)
    assert np.max(np.abs(lab[:, 1:])) < 0.0001
    assert np.all(np.diff(lab[:, 0]) > 0)
