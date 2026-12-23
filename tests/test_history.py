"""Keep Atuin command recording independent of inline suggestions."""
import subprocess

from support import SHELL, ShellTestCase


class HistoryPolicy(ShellTestCase):
    def test_suggestions_after_atuin_init(self):
        atuin = self.home / "atuin"
        atuin.write_text("""#!/bin/sh
[ "$*" = "init zsh --disable-up-arrow" ] || exit 1
cat <<'ZSH'
ZSH_AUTOSUGGEST_STRATEGY=(atuin history)
_atuin_preexec() { : }
_atuin_precmd() { : }
preexec_functions+=(_atuin_preexec)
precmd_functions+=(_atuin_precmd)
bindkey '^R' atuin-search
ZSH
""")
        atuin.chmod(0o700)
        result = subprocess.run(
            [SHELL, "-dfic", """
ZSH_AUTOSUGGEST_USE_ASYNC=''
source "$ZDOTDIR/shell_customizations.d/05-history.zsh"
print -r -- "$ZSH_AUTOSUGGEST_STRATEGY|$+ZSH_AUTOSUGGEST_USE_ASYNC"
print -r -- "$preexec_functions|$precmd_functions"
print -r -- "$HISTFILE|$options[sharehistory]"
bindkey '^R'
"""],
            cwd=self.home, env=self.env | {"PATH": f"{self.home}:/usr/bin:/bin"},
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            "history|0", "_atuin_preexec|_atuin_precmd",
            f"{self.home}/.zsh_history|on", '"^R" atuin-search',
        ])
