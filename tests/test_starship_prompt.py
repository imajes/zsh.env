"""Interactive prompt policy, with no dependency on a Starship installation."""
from support import ShellTestCase


class StarshipPrompt(ShellTestCase):
    def setUp(self):
        super().setUp()
        self.env["LANG"] = "en_US.UTF-8"
        # Use a fixed renderer to check our zsh hooks without executing any plugins.
        renderer = self.home / "starship"
        renderer.write_text("""#!/bin/sh
echo 'branch '
""")
        renderer.chmod(0o700)
        self.env["PATH"] = str(self.home) + ":" + self.env["PATH"]
        self.setup = """
# Hook registration requires an interactive line editor. Invoke the hooks below.
add-zle-hook-widget() { : }
typeset -a region_highlight
source "$ZDOTDIR/prompt/context.zsh" || exit 1
zle() { print -r -- "$PROMPT|$RPROMPT" }
"""

    def test_identity(self):
        result = self.shell(self.setup + """
_zctx_identity 501 james; print -r -- "me=$REPLY"
_zctx_identity 502 deploy; print -r -- "$REPLY"
_zctx_identity 0 root; print -r -- "$REPLY"
SSH_CONNECTION=fixture
_zctx_identity 501 james; print -r -- "$REPLY"
""")
        self.assertEqual(result.splitlines(), ["me=", "%B%F{yellow}%n%f%b ",
                         "%B%F{red}root%f%b ", "%B%F{yellow}%m%f%b "])

    def test_directory_change_and_full_path_below_input(self):
        result = self.shell(self.setup + """
COLUMNS=60
CONTEXT=start
BUFFER=''
_zctx_precmd
print -r -- "PROMPT=$PROMPT|$RPROMPT"
_zctx_start
print -r -- "row=$POSTDISPLAY"
_zctx_finish
command mkdir nested
builtin cd nested
_zctx_precmd
_zctx_precmd
_zctx_start
print -r -- "new=$POSTDISPLAY"
_zctx_finish
print -r -- "after=$POSTDISPLAY"
""").splitlines()
        self.assertIn("❯%f |", result[0])
        self.assertNotIn("%~", result[0])
        self.assertEqual(result[1:3], ["row=", ""])
        self.assertRegex(result[3], r"^~  branch +\d\d:\d\d$")
        self.assertEqual(sum("~/nested" in s for s in result), 2)
        self.assertEqual(result[-4:-2], ["new=", ""])
        self.assertRegex(result[-2], r"^~/nested  branch +\d\d:\d\d$")
        self.assertEqual(result[-1], "after=")

    def test_wrap_at_a_field_boundary_and_preserve_suggestion(self):
        result = self.shell(self.setup + r"""
COLUMNS=40
CONTEXT=start
BUFFER='git'
POSTDISPLAY=' status'
_zctx_git=' codex/concourse-morning-brief ±?'
_zctx_start
_zctx_draw
print -r -- "$POSTDISPLAY"
COLUMNS=120
_zctx_draw
print -r -- "$POSTDISPLAY"
_zctx_finish
print -r -- "command=$BUFFER|$POSTDISPLAY"
""").splitlines()
        self.assertEqual(result[:2], [" status", ""])
        self.assertIn("codex/concourse-morning-brief ±?", result[2])
        self.assertRegex(result[3], r"^ +\d\d:\d\d$")
        self.assertEqual(result[4:6], [" status", ""])
        self.assertRegex(result[6], r"^~   codex/concourse-morning-brief ±\? +\d\d:\d\d$")
        self.assertEqual(result[7:], ["command=git| status"])

    def test_spacer_stays_out_of_highlights_and_cancelled_input(self):
        result = self.shell(self.setup + """
COLUMNS=120
CONTEXT=start
BUFFER='git'
POSTDISPLAY=' status'
_zctx_start
print -r -- "$_zctx_ranges[1] ${region_highlight[1]%% *}"
_zctx_cancel
print -r -- "$_zctx_editing|$BUFFER|$POSTDISPLAY"
""").splitlines()
        # Three typed characters, seven suggested characters and two newlines.
        self.assertEqual(result[0], "2 12")
        self.assertEqual(result[-1], "0|git| status")

    def test_dim_palette_is_a_fifteen_percent_blend(self):
        result = self.shell(self.setup + """
for theme in dark light; do
  _zctx_palette "$theme"
  print -r -- "$_zctx_colors[1] $_zctx_colors[19] $#_zctx_colors"
done
""").splitlines()
        for line, bg, fg in zip(result, [(35, 33, 54), (246, 242, 238)],
                                [(153, 209, 219), (21, 121, 140)]):
            dim = tuple((85 * a + 15 * b + 50) // 100 for a, b in zip(bg, fg))
            self.assertEqual(line, f"#{bytes(dim).hex()} #{bytes(fg).hex()} 21")

    def test_plugin_never_accepts_context_as_input(self):
        plugin = """
_zsh_autosuggest_accept() { BUFFER+=$POSTDISPLAY; POSTDISPLAY='' }
_zsh_autosuggest_highlight_reset() { : }
_zsh_autosuggest_highlight_apply() { : }
_zsh_autosuggest_widget_accept() { _zsh_autosuggest_highlight_reset; _zsh_autosuggest_accept }
_zsh_autosuggest_widget_partial_accept() { _zsh_autosuggest_highlight_reset; _zsh_autosuggest_partial_accept }
_zsh_autosuggest_widget_execute() { _zsh_autosuggest_highlight_reset; _zsh_autosuggest_execute }
"""
        result = self.shell(plugin + self.setup + """
CONTEXT=start
COLUMNS=60
BUFFER='git'
POSTDISPLAY=' status'
_zctx_start
_zsh_autosuggest_widget_accept
print -r -- "$BUFFER|$POSTDISPLAY"
""")
        self.assertEqual(result, "git status|\n")

    def test_missing_binary_and_dumb_terminal_keep_native_prompt(self):
        code = 'source "$ZDOTDIR/prompt/context.zsh"; print -r -- "${+functions[_zctx_start]} $PROMPT"'
        for env in ({"PATH": "/usr/bin:/bin"}, {"TERM": "dumb"}):
            with self.subTest(env=env):
                text = self.shell(code, env)
                self.assertTrue(text.startswith("0 "))
                self.assertIn("%~", text)
