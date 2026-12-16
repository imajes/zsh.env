"""Exercise the actual title styles with Zim's prompt expansion settings."""
import os
import pwd

from support import SOURCE, ShellTestCase

STYLES = (SOURCE / ".zshrc").read_text().split("# termtitle\n", 1)[1]
STYLES = STYLES.split("# zim-z data location", 1)[0]


class TabTitles(ShellTestCase):
    def title(self, directory, *, ssh=False, user="james", terminal="rex"):
        (self.home / directory).mkdir(parents=True, exist_ok=True)
        return self.shell(
            "HOST=hackworth.lab.example\n" + STYLES +
            'setopt promptpercent promptsubst\n'
            'zstyle -s :zim:termtitle format fmt\n'
            'cd -- "$HOME/$DIR" && print -rnP -- "$fmt"',
            {"DIR": directory, "TERM_PROGRAM": terminal, "USER": user,
             "LC_ALL": "en_US.UTF-8", "SSH_CONNECTION": "fixture" if ssh else ""})

    def test_project_context(self):
        for path, want in (("", "~"), ("work/roost", "roost"), ("work/roost/src", "roost/src"),
                           ("yardwx/src", "yardwx/src"), ("roost/docs", "roost/docs")):
            with self.subTest(path=path):
                self.assertEqual(self.title(path), want)

    def test_ssh(self):
        self.assertEqual(self.title("", ssh=True, terminal=""), "hackworth:~")
        self.assertEqual(self.title("roost/src", ssh=True), "hackworth:roost/src")
        self.assertEqual(self.title("yardwx/src", ssh=True), "hackworth:yardwx/src")
        self.assertEqual(self.title("var/log", ssh=True, user="root"), "#hackworth:log")
        # %n comes from the login, even with a different USER in the environment.
        login = pwd.getpwuid(os.getuid()).pw_name
        expected = f"{login}@hackworth:x"
        self.assertEqual(self.title("x", ssh=True, user="ops"),
                         expected if len(expected) <= 20 else expected[:19] + "…")

    def test_budget_and_literal_directory_names(self):
        self.assertEqual(self.title("abcdefghijklmnopqrstuvwxyz"), "abcdefghijklmnopqrs…")
        self.assertEqual(self.title("abcdefghijklmnopqrstuvwxyz", ssh=True), "hackworth:abcdefghi…")
        self.assertEqual(self.title("一二三四五六七八九十甲乙"), "一二三四五六七八九十…")
        for leaf in ("a %n", "$(echo BAD)", "a]b", "my project", "work!"):
            self.assertEqual(self.title(leaf), leaf)

    def test_other_terminals_keep_existing_format(self):
        self.assertTrue(self.title("work/roost", terminal="other").endswith("@hackworth: ~/work/roost"))
