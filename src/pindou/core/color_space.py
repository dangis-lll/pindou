from __future__ import annotations

import numpy as np


def srgb_to_oklab(rgb: np.ndarray) -> np.ndarray:
    """Convert uint8 or normalized sRGB (..., 3) values to OKLab."""
    values = np.asarray(rgb, dtype=np.float64)
    if values.size and values.max() > 1.0:
        values = values / 255.0
    linear = np.where(
        values <= 0.04045,
        values / 12.92,
        ((values + 0.055) / 1.055) ** 2.4,
    )
    matrix_1 = np.array([
        [0.4122214708, 0.5363325363, 0.0514459929],
        [0.2119034982, 0.6806995451, 0.1073969566],
        [0.0883024619, 0.2817188376, 0.6299787005],
    ])
    lms = linear @ matrix_1.T
    lms_root = np.cbrt(lms)
    matrix_2 = np.array([
        [0.2104542553, 0.7936177850, -0.0040720468],
        [1.9779984951, -2.4285922050, 0.4505937099],
        [0.0259040371, 0.7827717662, -0.8086757660],
    ])
    return lms_root @ matrix_2.T


def srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    values = np.asarray(rgb, dtype=np.float64)
    if values.size and values.max() > 1.0: values = values / 255.0
    linear = np.where(values <= 0.04045, values / 12.92, ((values + 0.055) / 1.055) ** 2.4)
    xyz = linear @ np.array([
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ]).T
    xyz = xyz / np.array([0.95047, 1.0, 1.08883])
    delta = 6 / 29
    f = np.where(xyz > delta**3, np.cbrt(xyz), xyz / (3 * delta**2) + 4 / 29)
    return np.stack((116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])), axis=-1)


def delta_e_ciede2000(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    """Vectorized CIEDE2000 color difference for broadcastable Lab arrays."""
    left, right = np.asarray(lab1, dtype=np.float64), np.asarray(lab2, dtype=np.float64)
    l1, a1, b1 = np.moveaxis(left, -1, 0); l2, a2, b2 = np.moveaxis(right, -1, 0)
    c1 = np.hypot(a1, b1); c2 = np.hypot(a2, b2); c_bar = (c1 + c2) / 2
    g = 0.5 * (1 - np.sqrt(c_bar**7 / (c_bar**7 + 25**7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.mod(np.degrees(np.arctan2(b1, a1p)), 360); h2p = np.mod(np.degrees(np.arctan2(b2, a2p)), 360)
    dlp, dcp = l2 - l1, c2p - c1p
    dh = h2p - h1p
    dhp = np.where(c1p * c2p == 0, 0, np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh)))
    dh_big = 2 * np.sqrt(c1p * c2p) * np.sin(np.radians(dhp / 2))
    l_bar = (l1 + l2) / 2; c_bar_p = (c1p + c2p) / 2
    h_sum = h1p + h2p; h_diff = np.abs(h1p - h2p)
    h_bar = np.where(
        c1p * c2p == 0, h_sum,
        np.where(h_diff <= 180, h_sum / 2, np.where(h_sum < 360, (h_sum + 360) / 2, (h_sum - 360) / 2)),
    )
    t = (1 - 0.17 * np.cos(np.radians(h_bar - 30)) + 0.24 * np.cos(np.radians(2 * h_bar))
         + 0.32 * np.cos(np.radians(3 * h_bar + 6)) - 0.20 * np.cos(np.radians(4 * h_bar - 63)))
    sl = 1 + 0.015 * (l_bar - 50) ** 2 / np.sqrt(20 + (l_bar - 50) ** 2)
    sc = 1 + 0.045 * c_bar_p; sh = 1 + 0.015 * c_bar_p * t
    delta_theta = 30 * np.exp(-((h_bar - 275) / 25) ** 2)
    rc = 2 * np.sqrt(c_bar_p**7 / (c_bar_p**7 + 25**7)); rt = -rc * np.sin(np.radians(2 * delta_theta))
    l_term, c_term, h_term = dlp / sl, dcp / sc, dh_big / sh
    return np.sqrt(l_term**2 + c_term**2 + h_term**2 + rt * c_term * h_term)
