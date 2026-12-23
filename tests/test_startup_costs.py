"""Warm startup should not run generators or rediscover standard Homebrew paths."""
import subprocess

from support import ShellTestCase, SHELL, SOURCE


class StartupCosts(ShellTestCase):
    def test_completion_identity_and_last_good_cache(self):
        tool = self.home / "tool naïve [1]"
        tool.write_text("""#!/bin/sh
echo run >> "$HOME/runs"
echo '#compdef demo'
echo '# generated'
""")
        tool.chmod(0o700)
        script = r'''
fpath=("$ZDOTDIR/functions" $fpath)
autoload -Uz completion:cache
ZSH_COMPLETION_CACHE=$HOME
completion:cache _demo "$TOOL" "$@" || exit 1
# No executable lookup may be required on this hit.
path=()
completion:cache _demo "$TOOL" "$@" || exit 2
'''
        self.shell(script, {"TOOL": str(tool)})
        self.assertEqual((self.home / "runs").read_text(), "run\n")
        self.shell('set -- "a b" c\n' + script, {"TOOL": str(tool)})
        self.shell('set -- a "b c"\n' + script, {"TOOL": str(tool)})
        self.assertEqual((self.home / "runs").read_text(), "run\n" * 3)
        target = self.home / "_demo"
        self.assertTrue(target.read_text().startswith("#compdef demo\n"))
        target.write_text("old\n")
        self.shell(script, {"TOOL": str(tool)})
        self.assertEqual((self.home / "runs").read_text(), "run\n" * 4)
        before = target.read_bytes()
        tool.write_text("#!/bin/sh\necho broken\n")
        self.shell(script.replace(' || exit 1', ' 2>"$HOME/error" && exit 9\nexit 0'), {"TOOL": str(tool)})
        self.assertEqual(target.read_bytes(), before)
        self.assertIn("keeping the previous cache", (self.home / "error").read_text())

    def test_brew_direct_symlink_wrapper_and_absent_handler(self):
        repo = self.home / "brew tree"
        tool = repo / "bin/brew"
        tool.parent.mkdir(parents=True)
        tool.write_text('#!/bin/sh\necho called >> "$HOME/runs"\necho "$REPO"\n')
        tool.chmod(0o700)
        discovery = repo / "Library/Homebrew/brew.sh"
        discovery.parent.mkdir(parents=True)
        discovery.touch()
        alias = self.home / "bin/brew"
        alias.parent.mkdir()
        alias.symlink_to(tool)
        handler = repo / "Library/Taps/homebrew/homebrew-command-not-found/handler.sh"
        run = 'source "$ZDOTDIR/shell_customizations.d/15-brew-cnf.zsh"\nprint -r -- "$HB_CNF_HANDLER"'
        env = {"PATH": str(alias.parent), "REPO": str(repo)}
        self.assertEqual(self.shell(run, env), str(handler) + "\n")
        handler.parent.mkdir(parents=True)
        handler.write_text("print loaded\n")
        for binary in (alias, tool):
            self.assertEqual(self.shell(run, env | {"PATH": str(binary.parent)}), f"loaded\n{handler}\n")
        self.assertFalse((self.home / "runs").exists())
        discovery.unlink()
        self.assertEqual(self.shell(run, env), f"loaded\n{handler}\n")
        self.assertEqual((self.home / "runs").read_text(), "called\n")

    def test_login_path_setup_runs_once(self):
        custom = self.home / "shell_customizations.d"
        custom.mkdir()
        (custom / "01-path.zsh").write_text("print path-setup\n")
        for flags, expected in (("-dfc", "path-setup\n"), ("-dfic", "")):
            result = subprocess.run([SHELL, flags, 'source "$PROFILE"'], cwd=self.home,
                                    env=self.env | {"ZDOTDIR": str(self.home), "PROFILE": str(SOURCE / ".zprofile")},
                                    text=True, capture_output=True, timeout=5, check=True)
            self.assertEqual(result.stdout, expected)
