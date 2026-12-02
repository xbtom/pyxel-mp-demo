import pytest

from pyxel_mp_demo.web import guard_browser_tab_shortcuts


def test_alt_digit_shortcuts_are_intercepted_before_pyxel_runtime() -> None:
    html = '<script src="pyxel.js"></script><script>launchPyxel({});</script>'

    guarded_html = guard_browser_tab_shortcuts(html)

    assert guarded_html.index("stopImmediatePropagation") < guarded_html.index(
        'src="pyxel.js"'
    )
    assert guarded_html.index("window.pyxelRtc") < guarded_html.index('src="pyxel.js"')
    assert "RTCPeerConnection" in guarded_html
    assert "event.preventDefault" not in guarded_html


def test_missing_pyxel_runtime_script_fails_explicitly() -> None:
    with pytest.raises(
        ValueError, match="Pyxel HTML is missing its runtime script tag"
    ):
        guard_browser_tab_shortcuts("<html></html>")
