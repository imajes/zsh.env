"""Helpers resolve external executables without recursing through themselves."""
from support import ShellTestCase


class CommandDiscoveryTests(ShellTestCase):
    def binary(self, name, output):
        path = self.home / "tools" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text('#!/bin/sh\nprintf "%s\\n" "' + output + '" "$@"\n')
        path.chmod(0o700)
        return path

    def invoke(self, extra):
        # Empty fixture satisfies the existing readability check; no real auth
        # file, restore helper or service is used by these command-resolution tests.
        secret = self.home / ".config/msgvault/client_secret.json"
        secret.parent.mkdir(parents=True)
        secret.write_text("{}\n")
        return self.shell('fpath=("$ZDOTDIR/functions" $fpath); autoload -Uz msgvault; '
                          'msgvault "two words"', extra)

    def test_msgvault_uses_the_external_path_entry(self):
        binary = self.binary("msgvault", "FROM_PATH")
        self.assertEqual(self.invoke({"PATH": str(binary.parent) + ":/usr/bin:/bin"}),
                         "FROM_PATH\ntwo words\n")

    def test_msgvault_preserves_explicit_binary_override(self):
        binary = self.binary("custom-msgvault", "OVERRIDE")
        self.assertEqual(self.invoke({"MSGVAULT_BIN": str(binary)}), "OVERRIDE\ntwo words\n")

    def test_missing_msgvault_fails_without_running_restore(self):
        actual = self.shell('path=(); fpath=("$ZDOTDIR/functions" $fpath); '
                            'autoload -Uz msgvault; msgvault 2> "$HOME/error"; '
                            'print -r -- $?')
        self.assertEqual(actual.strip(), "127")
        self.assertIn("msgvault binary not found", (self.home / "error").read_text())

    def test_eza_skips_git_only_for_home_checkout(self):
        eza = self.binary("eza", "EZA")
        (self.home / ".git").mkdir()
        (self.home / "ordinary").mkdir()
        (self.home / "nested repo/.git").mkdir(parents=True)
        (self.home / "nested repo/src").mkdir()
        (self.home / "linked").mkdir()
        (self.home / "linked/.git").write_text("gitdir: ../elsewhere\n")
        # Zim loads first. Its shortcuts expand through ll at invocation time.
        setup = ('fpath=("$ZDOTDIR/functions" $fpath)\n'
                 'alias ll="ls -l --git" l="ll -a" lt="ll -smodified"\n'
                 'source "$ZDOTDIR/shell_customizations.d/02-core.zsh"\n'
                 'builtin cd -- "$START"\n')
        cases = [
            (".", "ll", False, []),
            ("ordinary", "l", False, ["-a"]),
            ("ordinary", "lt", False, ["-smodified"]),
            ("nested repo/src", "ll", True, []),
            ("nested repo", "la", False, ["-a"]),
            ("nested repo", "ll ../ordinary", False, ["../ordinary"]),
            (".", 'll --sort name "nested repo"', True, ["--sort", "name", "nested repo"]),
            (".", "ll linked", True, ["linked"]),
            (".", "ll --git", False, ["--git"]),
            ("linked", "ll --no-git", False, ["--no-git"]),
            ("linked", "ll -- . ..", False, ["--", ".", ".."]),
        ]
        for start, command, auto_git, args in cases:
            with self.subTest(start=start, command=command):
                result = self.shell(setup + 'eval "$LISTING"', {
                    "PATH": str(eza.parent), "START": start, "LISTING": command})
                flags = ["--git"] if auto_git else []
                self.assertEqual(result.splitlines(), [
                    "EZA", *flags, "--group-directories-first", "--icons", "-g", "-h", "-l", *args])

    def test_eza_preserves_zim_defaults_without_home_git_or_git_support(self):
        eza = self.binary("eza", "EZA")
        for default in ("ls -l --git", "ls -l"):
            if default == "ls -l":
                (self.home / ".git").mkdir()
            result = self.shell('alias ll="$DEFAULT"\n'
                                'source "$ZDOTDIR/shell_customizations.d/02-core.zsh"\n'
                                'print -r -- "$aliases[ll]"', {"PATH": str(eza.parent), "DEFAULT": default})
            self.assertEqual(result.strip(), default)
