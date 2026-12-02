"""Browser-specific setup for the generated Pyxel Web app."""

ALT_DIGIT_GUARD = """<script>
window.addEventListener(
  "keydown",
  (event) => {
    if (event.altKey && /^[0-9]$/.test(event.key)) {
      event.stopImmediatePropagation();
    }
  },
  true,
);
</script>
"""


def guard_browser_tab_shortcuts(html: str) -> str:
    script_start = html.find("<script src=")
    if script_start == -1:
        raise ValueError("Pyxel HTML is missing its runtime script tag")
    return html[:script_start] + ALT_DIGIT_GUARD + html[script_start:]
