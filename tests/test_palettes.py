from __future__ import annotations

from pindou.palettes import BRANDS, get_palette


def test_mard_221_is_a_separate_palette_including_m_but_not_later_series() -> None:
    full = get_palette("MARD")
    basic = get_palette("MARD-221")

    assert "MARD" in BRANDS
    assert "MARD-221" in BRANDS
    assert len(full.colors) == 291
    assert len(basic.colors) == 221
    assert {color.code for color in basic.colors} == {
        color.code for color in full.colors if color.code[0].upper() <= "M"
    }
    assert any(color.code == "M01" for color in basic.colors)
    assert all(color.brand == "MARD-221" for color in basic.colors)
