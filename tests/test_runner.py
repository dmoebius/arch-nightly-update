"""End-to-end tests for arch-nightly-update-run with fake pacman/yay and a local news feed."""

import json
import os
import platform
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNNER = ROOT / "src" / "arch-nightly-update-run"

FAKE_PACMAN = """\
#!/bin/bash
echo "pacman $*" >> "$FAKE_DIR/calls"
case "$1" in
  -Q) cat "$FAKE_DIR/db" ;;
  -Syu) echo "upgrading foo..."; [ "${FAKE_PACMAN_RC:-0}" = 0 ] && echo "foo 2-1" > "$FAKE_DIR/db"
        exit "${FAKE_PACMAN_RC:-0}" ;;
esac
"""

FAKE_YAY = """\
#!/bin/bash
echo "yay $*" >> "$FAKE_DIR/calls"
echo "building bar..."
exit "${FAKE_YAY_RC:-0}"
"""


def rss(*links):
    items = "".join(
        f"<item><title>News {link}</title><link>{link}</link>"
        f"<pubDate>Mon, 01 Dec 2026 00:00:00 +0000</pubDate></item>"
        for link in links)
    return f'<?xml version="1.0"?><rss><channel>{items}</channel></rss>'


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.dir = Path(self.tmp.name)
        for name, content in (("pacman", FAKE_PACMAN), ("yay", FAKE_YAY)):
            (t / name).write_text(content)
            (t / name).chmod(0o755)
        (t / "db").write_text("foo 1-1\n")
        (t / "calls").write_text("")
        (t / "etc").mkdir()
        (t / "modules" / platform.release()).mkdir(parents=True)
        self.news = t / "news.xml"
        self.news.write_text(rss("https://n/1"))
        self.env = dict(
            os.environ,
            FAKE_DIR=str(t),
            ARCH_NIGHTLY_UPDATE_STATE_DIR=str(t / "state"),
            ARCH_NIGHTLY_UPDATE_CONFIG=str(t / "conf"),
            ARCH_NIGHTLY_UPDATE_NEWS_URL=self.news.as_uri(),
            ARCH_NIGHTLY_UPDATE_PACMAN=str(t / "pacman"),
            ARCH_NIGHTLY_UPDATE_AUR_CMD=str(t / "yay"),
            ARCH_NIGHTLY_UPDATE_PACMAN_LOCK=str(t / "db.lck"),
            ARCH_NIGHTLY_UPDATE_LOCK_WAIT="0",
            ARCH_NIGHTLY_UPDATE_ETC=str(t / "etc"),
            ARCH_NIGHTLY_UPDATE_MODULES=str(t / "modules"),
        )

    def tearDown(self):
        self.tmp.cleanup()

    def run_updater(self, *args, **env):
        proc = subprocess.run([sys.executable, str(RUNNER), *args],
                              env={**self.env, **env}, capture_output=True, text=True)
        status = json.loads((self.dir / "state" / "status.json").read_text())
        return proc.returncode, status

    def calls(self):
        return (self.dir / "calls").read_text()

    def test_first_run_updates_and_ignores_old_news(self):
        rc, s = self.run_updater()
        self.assertEqual(rc, 0)
        self.assertEqual((s["state"], s["code"], s["params"]), ("ok", "updated", {"count": 1}))
        self.assertEqual(s["hints"], [])
        self.assertIn("pacman -Syu --noconfirm", self.calls())
        self.assertIn("yay -Sua --noconfirm", self.calls())
        log = (self.dir / "state" / "last-run.log").read_text()
        self.assertIn("upgrading foo...", log)
        self.assertIn("building bar...", log)

    def test_up_to_date(self):
        self.run_updater()
        rc, s = self.run_updater()
        self.assertEqual((s["state"], s["code"]), ("ok", "up_to_date"))

    def test_new_news_block_update_until_acknowledged(self):
        self.run_updater()
        (self.dir / "calls").write_text("")
        self.news.write_text(rss("https://n/2", "https://n/1"))

        rc, s = self.run_updater()
        self.assertEqual(rc, 0)
        self.assertEqual((s["state"], s["code"]), ("blocked", "news"))
        self.assertEqual([i["link"] for i in s["params"]["items"]], ["https://n/2"])
        self.assertNotIn("-Syu", self.calls())

        rc, s = self.run_updater()  # still blocked without acknowledgement
        self.assertEqual(s["state"], "blocked")

        rc, s = self.run_updater("--ack-news")
        self.assertEqual(s["state"], "ok")
        self.assertIn("-Syu", self.calls())

    def test_ack_only_covers_shown_news(self):
        self.run_updater()
        self.news.write_text(rss("https://n/2", "https://n/1"))
        self.run_updater()
        self.news.write_text(rss("https://n/3", "https://n/2", "https://n/1"))
        rc, s = self.run_updater("--ack-news")
        self.assertEqual(s["state"], "blocked")
        self.assertEqual([i["link"] for i in s["params"]["items"]], ["https://n/3"])

    def test_news_fetch_failure_stops(self):
        self.news.unlink()
        rc, s = self.run_updater()
        self.assertEqual(rc, 1)
        self.assertEqual((s["state"], s["code"]), ("error", "news_fetch_failed"))
        self.assertNotIn("-Syu", self.calls())

    def test_pacman_failure_stops_before_aur(self):
        rc, s = self.run_updater(FAKE_PACMAN_RC="1")
        self.assertEqual(rc, 1)
        self.assertEqual((s["state"], s["code"]), ("error", "pacman_failed"))
        self.assertNotIn("yay", self.calls())

    def test_aur_failure(self):
        rc, s = self.run_updater(FAKE_YAY_RC="1")
        self.assertEqual((s["state"], s["code"]), ("error", "aur_failed"))

    def test_aur_disabled(self):
        (self.dir / "conf").write_text("AUR=false  # comment\n")
        rc, s = self.run_updater()
        self.assertEqual(s["state"], "ok")
        self.assertNotIn("yay", self.calls())

    def test_pacman_lock_held(self):
        (self.dir / "db.lck").touch()
        rc, s = self.run_updater()
        self.assertEqual((s["state"], s["code"]), ("error", "pacman_locked"))
        self.assertNotIn("-Syu", self.calls())

    def test_hints_reboot_and_pacnew(self):
        (self.dir / "modules" / platform.release()).rmdir()
        (self.dir / "modules" / "9.9.9-new").mkdir()
        (self.dir / "etc" / "pacman.conf.pacnew").touch()
        rc, s = self.run_updater()
        self.assertEqual(s["state"], "ok")
        codes = {h["code"]: h["params"] for h in s["hints"]}
        self.assertIn("reboot", codes)
        self.assertEqual(codes["pacnew"]["files"], [str(self.dir / "etc" / "pacman.conf.pacnew")])

    def test_yay_missing_hint(self):
        rc, s = self.run_updater(ARCH_NIGHTLY_UPDATE_AUR_CMD="/nonexistent/yay")
        self.assertEqual(s["state"], "ok")
        self.assertEqual([h["code"] for h in s["hints"]], ["yay_missing"])


class TrayLogicTest(unittest.TestCase):
    """Pure (non-GUI) helpers of the tray app."""

    @classmethod
    def setUpClass(cls):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        os.environ["LANG"] = "de_DE.UTF-8"
        import importlib.util
        from importlib.machinery import SourceFileLoader
        loader = SourceFileLoader("tray", str(ROOT / "src" / "arch-nightly-update-tray"))
        cls.tray = importlib.util.module_from_spec(importlib.util.spec_from_loader("tray", loader))
        loader.exec_module(cls.tray)

    def test_summary_in_german(self):
        status = {"state": "blocked", "code": "news", "params": {"items": [{}, {}]},
                  "hints": [{"code": "pacnew", "params": {"files": ["a"]}}], "run_id": "x"}
        lines = self.tray.summary_lines(status)
        self.assertEqual(lines[0], "2 neue Arch News – bitte lesen; bis dahin pausiert das Update")
        self.assertEqual(lines[1], "1 .pacnew-Dateien müssen zusammengeführt werden")
        self.assertTrue(self.tray.needs_attention(status))

    def test_ok_needs_no_attention(self):
        status = {"state": "ok", "code": "updated", "params": {"count": 3}, "hints": []}
        self.assertFalse(self.tray.needs_attention(status))
        self.assertEqual(self.tray.summary_lines(status), ["3 Pakete aktualisiert"])

    def test_all_codes_translated(self):
        for msg in self.tray.MESSAGES.values():
            self.assertIn(msg, self.tray.GERMAN)


if __name__ == "__main__":
    unittest.main()
