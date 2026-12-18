"""Code QR de l'activation dessiné par le serveur, en SVG (D-169)."""

import re

from apps.accounts import qr

# Adresse d'activation fictive (secret de démonstration de la RFC 4226, jamais réel).
URI = "otpauth://totp/Fildeau:bureau.test?secret=GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ&issuer=Fildeau"


def _drawn(svg: str, side: int) -> list[list[bool]]:
    grid = [[False] * side for _ in range(side)]
    for x, y, width in re.findall(r"M(\d+) (\d+)h(\d+)v1h-\d+z", svg):
        for col in range(int(x), int(x) + int(width)):
            grid[int(y)][col] = True
    return grid


def test_matrix_is_a_qr_code_with_its_three_finder_patterns():
    modules = qr.matrix(URI)
    size = len(modules)
    assert size >= 21 and (size - 17) % 4 == 0
    assert all(len(row) == size for row in modules)
    for top, left in ((0, 0), (0, size - 7), (size - 7, 0)):
        border = [modules[top][left + i] for i in range(7)]
        border += [modules[top + 6][left + i] for i in range(7)]
        border += [modules[top + i][left] for i in range(7)]
        border += [modules[top + i][left + 6] for i in range(7)]
        assert all(border)
        assert not any(modules[top + 1][left + i] for i in range(1, 6))
        assert all(modules[top + 2 + r][left + 2 + c] for r in range(3) for c in range(3))


def test_svg_draws_exactly_the_modules_inside_a_quiet_zone():
    modules = qr.matrix(URI)
    svg = str(qr.svg(URI, "Code QR"))
    side = len(modules) + 2 * qr.QUIET_ZONE
    assert f'viewBox="0 0 {side} {side}"' in svg
    drawn = _drawn(svg, side)
    zone = qr.QUIET_ZONE
    for row in range(side):
        for col in range(side):
            inside = zone <= row < side - zone and zone <= col < side - zone
            expected = modules[row - zone][col - zone] if inside else False
            assert drawn[row][col] is expected, (row, col)


def test_svg_is_accessible_white_backed_and_without_inline_style():
    svg = str(qr.svg(URI, "Code QR à scanner"))
    assert 'role="img"' in svg
    assert 'aria-labelledby="qr-title"' in svg
    assert '<title id="qr-title">Code QR à scanner</title>' in svg
    assert '<rect width="' in svg and 'fill="#fff"' in svg
    assert "style" not in svg
    assert "<script" not in svg


def test_svg_title_is_escaped():
    assert "<b>" not in str(qr.svg(URI, "<b>titre</b>"))
