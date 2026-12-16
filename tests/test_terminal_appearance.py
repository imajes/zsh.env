"""Disposable controlling-TTY tests; no user startup files or sudo required."""
import os
from pathlib import Path
import pty
import re
import select
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


def shell_path(name):
    return os.environ.get(f"{name.upper()}_TEST_SHELL") or shutil.which(name)


def terminal(argv, env, reply=None, limit=8):
    pid, fd = pty.fork()
    if pid == 0:
        os.execvpe(argv[0], argv, env)
    output = b""
    pending = b""
    deadline = time.monotonic() + limit
    try:
        while time.monotonic() < deadline:
            if not select.select([fd], [], [], 0.1)[0]:
                continue
            try:
                chunk = os.read(fd, 65536)
            except OSError:
                break
            if not chunk:
                break
            output += chunk
            pending += chunk
            if reply:
                # Emulate a terminal in tests only; production consumes replies via ZLE or rod.
                while any(query in pending for query in reply):
                    query = min((q for q in reply if q in pending), key=pending.index)
                    pending = pending[pending.index(query) + len(query):]
                    os.write(fd, reply[query])
        else:
            raise AssertionError(f"PTY command timed out: {output!r}")
    finally:
        os.close(fd)
        ended, status = os.waitpid(pid, os.WNOHANG)
        if not ended:
            os.kill(pid, signal.SIGKILL)
            _, status = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(status), output.decode(errors="replace")


class Appearance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="terminal-appearance-")
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        bindir = self.home / "bin"
        bindir.mkdir()
        self.log = self.home / "calls"
        rod = bindir / "rod"
        rod.write_text(f"#!{sys.executable}\n" + '''import os, time, tty
with open(os.environ['CALLS'], 'a') as f: f.write('query\\n')
mode = os.environ.get('FAKE_MODE', 'dark')
if mode == 'consume':
    import termios
    termios.tcflush(0, termios.TCIFLUSH)
if mode == 'timeout':
    tty.setraw(0)
    time.sleep(10)
if mode == 'error': raise SystemExit(1)
print(mode)
''')
        rod.chmod(0o755)
        # A clean login-like environment deliberately has no inherited mode.
        self.env = {"HOME": str(self.home), "PATH": f"{bindir}:{os.environ['PATH']}",
                    "TERM": "xterm-256color", "CALLS": str(self.log),
                    "LAB_TERMINAL_TIMEOUT": "0.2", "LC_ALL": "C"}

    def shell(self, shell, body, **env):
        path = shell_path(shell)
        adapter = ROOT / ("shell_customizations.d/10-theme.zsh" if shell == "zsh"
                          else "libexec/terminal-appearance.bash")
        args = [path, "-dfi", "-c"] if shell == "zsh" else [path, "--noprofile", "--norc", "-i", "-c"]
        return terminal(args + [f"source {shlex.quote(str(adapter))}; {body}"], dict(self.env, **env))

    def test_modes_features_and_one_query(self):
        for shell in ("zsh", "bash"):
            for mode, feature in (("light", "dayfox"), ("dark", "duskfox")):
                for configured, expected in (("+side-by-side dawnfox", f"+side-by-side {feature}"),
                                              ("line-numbers duskfox", f"line-numbers {feature}"),
                                              ("", f"+{feature}")):
                    with self.subTest(shell=shell, mode=mode, features=configured):
                        self.log.write_text("")
                        query = "lab_theme_refresh" if shell == "zsh" else "_lab_terminal_startup; _lab_terminal_startup"
                        body = (f'test ! -s "$CALLS" || exit 5; {query}; '
                                'printf "RESULT:%s|%s|%s\\n" "$LAB_TERMINAL_THEME" "$LIGHT_MODE" "$DELTA_FEATURES"')
                        rc, out = self.shell(shell, body, FAKE_MODE=mode, LIGHT_MODE="WRONG", DELTA_FEATURES=configured)
                        self.assertEqual(rc, 0, out)
                        self.assertIn(f"RESULT:{mode}|{mode.upper()}|{expected}", out)
                        self.assertEqual(self.log.read_text(), "query\n")

    def test_failure_timeout_restores_tty(self):
        # macOS may set the kernel PENDIN bookkeeping bit when restoring input.
        snapshot = shlex.quote('import termios; a=termios.tcgetattr(0); '
                              'a[3] &= ~getattr(termios,"PENDIN",0); print(a)')
        for mode in ("timeout", "error", "garbage"):
            for shell in ("zsh", "bash"):
                with self.subTest(shell=shell, mode=mode):
                    rc, out = self.shell(shell, f'before=$(python3 -c {snapshot}); lab_theme_refresh; '
                        f'after=$(python3 -c {snapshot}); [[ $before == "$after" ]] || exit 7; '
                        'printf "RESULT:%s\\n" "$LAB_TERMINAL_THEME"', FAKE_MODE=mode)
                    self.assertEqual(rc, 0, out)
                    self.assertIn("RESULT:light", out)

    def test_manual_refresh_and_existing_bash_prompt(self):
        for shell in ("zsh", "bash"):
            rc, out = self.shell(shell, 'lab_theme_refresh dark; lab_theme_refresh light; '
                'printf "RESULT:%s|%s|%s\\n" "$LAB_TERMINAL_THEME" "$DELTA_FEATURES" "$PROMPT_COMMAND"',
                PROMPT_COMMAND="printf kept", DELTA_FEATURES="+side-by-side")
            self.assertEqual(rc, 0, out)
            self.assertIn("RESULT:light|+side-by-side dayfox|printf kept", out)
            self.assertFalse(self.log.exists())

    def test_dumb_terminal_does_not_query(self):
        for shell in ("zsh", "bash"):
            rc, out = self.shell(shell, 'lab_theme_refresh; printf "RESULT:%s\\n" "${LAB_TERMINAL_THEME-unset}"', TERM="dumb")
            self.assertEqual(rc, 0, out)
            self.assertIn("RESULT:unset", out)
            self.assertFalse(self.log.exists())

    def test_noninteractive_and_redirected_shells_are_quiet(self):
        for shell in ("zsh", "bash"):
            adapter = ROOT / ("shell_customizations.d/10-theme.zsh" if shell == "zsh"
                              else "libexec/terminal-appearance.bash")
            for interactive in (False, True):
                argv = [shell_path(shell)]
                argv += ["-df"] if shell == "zsh" else ["--noprofile", "--norc"]
                if interactive:
                    argv += ["-i"]
                argv += ["-c", f'source {shlex.quote(str(adapter))}; '
                         'if type lab_theme_refresh >/dev/null 2>&1; then lab_theme_refresh; fi; '
                         'printf "RESULT:%s\\n" "${LAB_TERMINAL_THEME-unset}"']
                run = subprocess.run(argv, env=self.env, capture_output=True, text=True, timeout=5)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(run.stdout, "RESULT:unset\n")
                self.assertFalse(self.log.exists())

    def test_hook_registration_is_idempotent(self):
        zsh = shlex.quote(str(ROOT / "shell_customizations.d/10-theme.zsh"))
        rc, out = self.shell("zsh", f'other_hook() {{ :; }}; add-zsh-hook precmd other_hook; '
            f'source {zsh}; source {zsh}; print -r -- "RESULT:${{(j: :)precmd_functions}}"; '
            'zstyle -L zle-line-init widgets; zstyle -L zle-line-finish widgets')
        self.assertEqual(rc, 0, out)
        self.assertNotIn("_lab_terminal_startup", out)
        self.assertEqual(out.count("_lab_terminal_line_init"), 1)
        self.assertEqual(out.count("_lab_terminal_line_finish"), 1)
        self.assertIn("other_hook", out)
        bash = shlex.quote(str(ROOT / "libexec/terminal-appearance.bash"))
        rc, out = self.shell("bash", 'unset _lab_terminal_hook_installed; '
            f'PROMPT_COMMAND=("printf kept" ":"); source {bash}; source {bash}; declare -p PROMPT_COMMAND')
        self.assertEqual(rc, 0, out)
        self.assertIn('declare -a PROMPT_COMMAND=', out)
        self.assertIn('printf kept', out)
        self.assertEqual(out.count("_lab_terminal_startup"), 1)

    def test_login_preserves_system_widgets_and_keypad_hooks(self):
        # Run the real .zshrc with only the Zim input module's keypad contract.
        # Ubuntu can already have both named widgets and an active hook chain.
        custom = self.home / "shell_customizations.d"
        custom.mkdir()
        for name in ("00-utils.zsh", "01-path.zsh", "03-terminal.zsh"):
            (custom / name).touch()
        (custom / "10-theme.zsh").symlink_to(ROOT / "shell_customizations.d/10-theme.zsh")
        zim = self.home / ".zim"
        zim.mkdir()
        (zim / "zimfw.zsh").touch()
        (zim / "init.zsh").write_text("""
if (( ! ${+functions[_start_application_mode]} && ! ${+functions[_stop_application_mode]} )); then
  functions[_start_application_mode]=${widgets[zle-line-init]#user:}$'\nechoti smkx'
  functions[_stop_application_mode]=${widgets[zle-line-finish]#user:}$'\nechoti rmkx'
  zle -N zle-line-init _start_application_mode
  zle -N zle-line-finish _stop_application_mode
fi
""")
        (self.home / ".zshrc").write_text("""
FUNCNEST=40
zmodload zsh/zle
autoload -Uz add-zle-hook-widget
zle-line-init() { print init >> "$HOME/events" }
zle-line-finish() { print finish >> "$HOME/events" }
zle -N zle-line-init
zle -N zle-line-finish
early_init() { print early-init >> "$HOME/events" }
early_finish() { print early-finish >> "$HOME/events" }
add-zle-hook-widget line-init early_init
add-zle-hook-widget line-finish early_finish
""" + f"source {shlex.quote(str(ROOT / '.zshrc'))}\n" +
            'precmd() { PS1="fixture-$((++prompt_number))> " }\n')
        rc, out = terminal([shell_path("zsh"), "-dil"], dict(self.env, ZDOTDIR=str(self.home)),
                           {b"fixture-1> ": b"true\n", b"fixture-2> ": b"exit\n"})
        self.assertEqual(rc, 0, out)
        self.assertNotIn("maximum nested function level", out)
        self.assertEqual((self.home / "events").read_text().splitlines(),
                         ["init", "early-init", "finish", "early-finish"] * 2)
        # xterm-256color's smkx and rmkx capabilities, once per edit.
        self.assertEqual(out.count("\x1b[?1h\x1b="), 2)
        self.assertEqual(out.count("\x1b[?1l\x1b>"), 2)

    def test_typeahead_survives_first_prompt_and_theme_reply(self):
        adapter = shlex.quote(str(ROOT / "shell_customizations.d/10-theme.zsh"))
        cases = [
            (b"\x1b[?996n", b"\x1b[?997;1n", "dark", "fg=228"),
            (b"\x1b[?996n", b"\x1b[?997;2n", "light", "fg=90"),
            (b"LAB_TERMINAL_NOTIFY=MQ==\x07", b"\x1b[?997;1n", "dark", "fg=228"),
            (b"\x1b]11;?\x07", b"\x1b]11;rgb:1a/23/37\x07", "dark", "fg=228"),
            (b"\x1b]11;?\x07", b"\x1b]11;rgb:ffff/eeee/dddd\x1b\\", "light", "fg=90"),
            (b"\x1b]11;?\x07", b"", "light", "fg=90"),
        ]
        for redirected in (False, True):
            for query, report, mode, style in cases:
                with self.subTest(redirected=redirected, report=report):
                    redirect = ('exec {saved_in}<&0 {saved_out}>&1 0</dev/null 1>"$HOME/captured"\n'
                                if redirected else "")
                    restore = ('exec 0<&$saved_in 1>&$saved_out {saved_in}<&- {saved_out}>&-; '
                               if redirected else "")
                    # The first byte synchronizes the fixture. The rest is already
                    # queued when Powerlevel10k would hand the terminal to ZLE.
                    (self.home / ".zshrc").write_text(
                        'bindkey -e\nprint -rn -- "INSTANT>"\nread -sk 1 ack\n' +
                        redirect + f"source {adapter}\n" +
                        'restore_prompt() { ' + restore +
                        'add-zsh-hook -d precmd restore_prompt; }\n'
                        'add-zsh-hook precmd restore_prompt\n'
                        'first_line() { print -rn -- "<FIRST:$LAB_TERMINAL_THEME|'
                        '$ZSH_AUTOSUGGEST_HIGHLIGHT_STYLE|$LIGHT_MODE|$DELTA_FEATURES>"; }\n'
                        'add-zle-hook-widget line-init first_line\n'
                        '_inspect() { print -r -- "RESULT:$BUFFER|$CURSOR"; exit 0; }\n'
                        'zle -N _inspect\nbindkey "^X^T" _inspect\nPS1="fixture> "\n')
                    rc, out = terminal([shell_path("zsh"), "-di"],
                                       dict(self.env, ZDOTDIR=str(self.home), FAKE_MODE="consume",
                                            LAB_TERMINAL_THEME="dark", DELTA_FEATURES="+side-by-side duskfox"),
                                       {b"INSTANT>": b"!keepX\x02", query: b"-" + report + b"this\x18\x14"})
                    self.assertEqual(rc, 0, out)
                    feature = "duskfox" if mode == "dark" else "dayfox"
                    self.assertIn(f"<FIRST:{mode}|{style}|{mode.upper()}|+side-by-side {feature}>", out)
                    self.assertIn("RESULT:keep-thisX|9", out)
                    if query != b"\x1b]11;?\x07":
                        self.assertNotIn("\x1b]11;?", out)
                    self.assertFalse(self.log.exists(), "startup must leave terminal input to ZLE")

    def test_first_prompt_replays_complete_paste_and_enter(self):
        adapter = shlex.quote(str(ROOT / "shell_customizations.d/10-theme.zsh"))
        (self.home / ".zshrc").write_text(
            f'source {adapter}\n'
            'check_line() { print -r -- "RESULT:$BUFFER|$LAB_TERMINAL_THEME"; exit 0; }\n'
            'add-zle-hook-widget line-finish check_line\n')
        rc, out = terminal([shell_path("zsh"), "-di"],
            dict(self.env, ZDOTDIR=str(self.home), LC_ALL="en_US.UTF-8"),
            {b"\x1b[?996n": b"\x1b[200~" + "café ☕".encode() + b"\x1b[201~\r\x1b[?997;1n"})
        self.assertEqual(rc, 0, out)
        self.assertIn("RESULT:café ☕|dark", out)

    def test_live_reports_preserve_line_and_update_suggestion(self):
        adapter = shlex.quote(str(ROOT / "shell_customizations.d/10-theme.zsh"))
        for keymap in ("emacs", "viins", "vicmd"):
            with self.subTest(keymap=keymap):
                (self.home / ".zshrc").write_text(f"source {adapter}\n" +
                    'functions[_fixture_notify]=$functions[_lab_terminal_notification]\n'
                    'typeset -gi event_count=0\n'
                    '_lab_terminal_notification() { '
                    '_fixture_notify "$@"; '
                    'print -r -- "EVENT:$LAB_TERMINAL_THEME|$ZSH_AUTOSUGGEST_HIGHLIGHT_STYLE|'
                    '$BUFFER|$CURSOR|$POSTDISPLAY" >> "$HOME/events"; '
                    'if (( ++event_count == 2 )); then BUFFER=exit; POSTDISPLAY=; zle accept-line; fi; return 0; }\n'
                    'fixture_line() { BUFFER="keep typed text"; CURSOR=4; '
                    'POSTDISPLAY=" suggestion"; zle -K ' + keymap + '; }\n'
                    'add-zle-hook-widget line-init fixture_line\nPS1="fixture> "\n')
                events = self.home / "events"
                events.write_text("")
                rc, out = terminal([shell_path("zsh"), "-di"],
                    dict(self.env, ZDOTDIR=str(self.home), FAKE_MODE="light"),
                    {b"\x1b[?996n": b"\x1b[?997;2n",
                     b"\x1b]1337;SetUserVar=LAB_TERMINAL_NOTIFY=MQ==\x07":
                     b"\x1b[?997;1n\x1b[?997;2n"})
                self.assertEqual(rc, 0, out)
                self.assertEqual(events.read_text().splitlines(), [
                    "EVENT:dark|fg=228|keep typed text|4| suggestion",
                    "EVENT:light|fg=90|keep typed text|4| suggestion"])
                self.assertIn("\x1b[?2031h", out)
                self.assertIn("\x1b[?2031l", out)
                self.assertIn("LAB_TERMINAL_NOTIFY=MA==", out)

    def test_bash_live_reports_preserve_readline(self):
        bash = shell_path("bash")
        version = subprocess.check_output([bash, "-c", 'printf "%s" "$BASH_VERSION"'], text=True)
        if tuple(map(int, version.split(".")[:2])) < (4, 4):
            self.skipTest("Bash 4.4+ PS0 required")
        adapter = shlex.quote(str(ROOT / "libexec/terminal-appearance.bash"))
        rcfile = self.home / ".bashrc"
        rcfile.write_text(f"source {adapter}\n" +
            '_fixture_event() { '
            'printf "EVENT:%s|%s|%s\\n" "$LAB_TERMINAL_THEME" "$READLINE_LINE" "$READLINE_POINT" >> "$HOME/events"; }\n'
            '_lab_terminal_notify_dark() { lab_theme_refresh dark; _fixture_event; }\n'
            '_lab_terminal_notify_light() { lab_theme_refresh light; _fixture_event; }\n'
            'PS1="fixture> "\n')
        rc, out = terminal([bash, "--noprofile", "--rcfile", str(rcfile), "-i"],
            dict(self.env, FAKE_MODE="light"),
            {b"\x1b]1337;SetUserVar=LAB_TERMINAL_NOTIFY=MQ==\x07":
             b"echo keep\x1b[?997;1n\x1b[?997;2n\x15exit\n"})
        self.assertEqual(rc, 0, out)
        self.assertEqual((self.home / "events").read_text().splitlines(), [
            "EVENT:dark|echo keep|9", "EVENT:light|echo keep|9"])
        self.assertIn("\x1b[?2031l", out)
        self.assertIn("LAB_TERMINAL_NOTIFY=MA==", out)

    def test_missing_detector_uses_light(self):
        # Exclude the fixture and any installed detector on the developer's PATH.
        self.env["PATH"] = os.pathsep.join(d for d in self.env["PATH"].split(os.pathsep)
                                           if not (Path(d) / "rod").is_file())
        for shell in ("zsh", "bash"):
            rc, out = self.shell(shell, 'lab_theme_refresh; printf "RESULT:%s\\n" "$LAB_TERMINAL_THEME"')
            self.assertEqual(rc, 0, out)
            self.assertIn("RESULT:light", out)

    @unittest.skipUnless(os.environ.get("REAL_ROD"), "set REAL_ROD to test a built upstream detector")
    def test_real_detector(self):
        shutil.copy2(os.environ["REAL_ROD"], self.home / "bin/rod")
        for config in (self.home / ".config/rod", self.home / "Library/Application Support/rod"):
            config.mkdir(parents=True)
            (config / "config.toml").write_text("fallback_to_light = true\n")
        for mode, rgb in (("light", b"ffff/ffff/ffff"), ("dark", b"0000/0000/0000")):
            replies = {b"\x1b]11;?\x1b\\": b"\x1b]11;rgb:" + rgb + b"\x1b\\",
                       b"\x1b]10;?\x1b\\": b"\x1b]10;rgb:8888/8888/8888\x1b\\",
                       b"\x1b]11;?\x07": b"\x1b]11;rgb:" + rgb + b"\x07",
                       b"\x1b]10;?\x07": b"\x1b]10;rgb:8888/8888/8888\x07",
                       b"\x1b[c": b"\x1b[?1;2c", b"\x1b[0c": b"\x1b[?1;2c"}
            rc, out = terminal([sys.executable, str(ROOT / "libexec/terminal-appearance.py")], self.env, replies)
            self.assertEqual(rc, 0, out)
            self.assertTrue(out.rstrip().endswith(mode), repr(out))

    @unittest.skipUnless(os.environ.get("REAL_ROD") and shutil.which("tmux"), "REAL_ROD and tmux required")
    def test_real_detector_through_tmux(self):
        shutil.copy2(os.environ["REAL_ROD"], self.home / "bin/rod")
        for config in (self.home / ".config/rod", self.home / "Library/Application Support/rod"):
            config.mkdir(parents=True)
            (config / "config.toml").write_text("fallback_to_light = true\n")
        socket = str(self.home / "tmux.sock")
        result = self.home / "tmux-mode"
        for mode, rgb in (("light", b"ffff/ffff/ffff"), ("dark", b"0000/0000/0000")):
            replies = {b"\x1b]11;?\x07": b"\x1b]11;rgb:" + rgb + b"\x07",
                       b"\x1b]11;?\x1b\\": b"\x1b]11;rgb:" + rgb + b"\x1b\\",
                       b"\x1b]10;?\x07": b"\x1b]10;rgb:8888/8888/8888\x07",
                       b"\x1b]10;?\x1b\\": b"\x1b]10;rgb:8888/8888/8888\x1b\\",
                       b"\x1b[c": b"\x1b[?1;2c", b"\x1b[0c": b"\x1b[?1;2c",
                       b"\x1b[>c": b"\x1b[>0;136;0c"}
            command = "sleep 0.3; " + shlex.join([sys.executable, str(ROOT / "libexec/terminal-appearance.py")])
            command += " > " + shlex.quote(str(result))
            try:
                rc, out = terminal([shutil.which("tmux"), "-S", socket, "-f", "/dev/null",
                                    "new-session", "-s", "appearance", command], self.env, replies)
                self.assertEqual(rc, 0, out[-1000:])
                self.assertEqual(result.read_text().strip(), mode)
            finally:
                subprocess.run([shutil.which("tmux"), "-S", socket, "kill-server"], env=self.env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    unittest.main()
