# arch-nightly-update

Unattended nightly system update for Arch Linux (repositories **and** AUR via `yay`),
with a small KDE Plasma tray app that tells you when something needs your attention.

Inspired by [Arch-Update](https://github.com/Antiz96/arch-update), but with a different
philosophy: instead of *notifying you that updates are available*, it **tries to install
them by itself** every night – and stops immediately as soon as anything goes wrong.

## How it works

```
arch-nightly-update.timer  (nightly 03:00 ± 30 min, catches up after boot)
        │
        ▼
arch-nightly-update.service  (root, non-interactive, blocks shutdown while running)
  1. Fetch Arch News  ──── new news? ──► BLOCKED: stop, ask the user to read them
  2. Wait for the pacman lock (max. 30 min)
  3. pacman -Syu --noconfirm ─ error? ─► ERROR: stop (AUR is not touched)
  4. yay -Sua --noconfirm (as build user "arch-nightly-update") ─ error? ─► ERROR
  5. Collect hints: reboot needed (new kernel), .pacnew files
        │
        ▼
/var/lib/arch-nightly-update/status.json + last-run.log
        │
        ▼
arch-nightly-update-tray  (per user, KDE autostart)
  • tray icon shows the state (ok / hints / error / running)
  • one desktop notification per problematic run, with a "Details" button
  • details window: summary + log of the last run + "Update now"
```

**Nothing is ever answered with "yes" that pacman would not answer with its default.**
`--noconfirm` makes pacman choose the default answer; for dangerous questions (package
conflicts, removals) the default is *no*, so the update aborts and you are notified.
yay runs without any terminal, so every question it cannot answer from the predefined
`--answer*` flags aborts the run, too.

If a problem is not fixed, the next nightly run will run into it again and notify you
again. That is intentional.

Notifications are remembered per user: if nobody is logged in when the run fails,
every user sees the notification after their next login (once per run).

## Installation

```bash
yay -S arch-nightly-update
```

The package creates the build user, installs the systemd units and **enables the
nightly timer**. Then start **"Arch Nightly Update"** once from the KDE application
menu (or run `arch-nightly-update-tray`). From then on it starts automatically at login.

### Requirements

- KDE Plasma (the tray app uses Qt 6 / PyQt6 and `notify-send`)
- `yay` for AUR support
- Your user must be in group `wheel` to trigger "Update now" without a password.

## Configuration

`/etc/arch-nightly-update.conf`:

```ini
AUR=true      # set to false to update repository packages only
```

Change the time of the nightly run:

```bash
sudo systemctl edit arch-nightly-update.timer
```

```ini
[Timer]
OnCalendar=
OnCalendar=*-*-* 04:30
```

## Useful commands

```bash
systemctl list-timers arch-nightly-update.timer         # next run
sudo systemctl start arch-nightly-update.service        # run now
journalctl -u arch-nightly-update.service -e            # all past runs
cat /var/lib/arch-nightly-update/last-run.log           # log of the last run
```

## Security considerations

- The service runs as root. AUR packages are built by the unprivileged system user
  `arch-nightly-update` (yay refuses to run as root). That user may run `pacman` via
  `sudo` without a password (`/etc/sudoers.d/arch-nightly-update`) – which is
  effectively root, as with any AUR helper.
- **AUR PKGBUILD changes are installed without review.** You trust the maintainers of
  all your AUR packages. If you do not want that, set `AUR=false`.
- A polkit rule allows local, active users of group `wheel` to *start* the two
  update units without a password. Nothing else.

## Troubleshooting

**AUR package fails with an unknown PGP key** – import it for the build user:

```bash
sudo -u arch-nightly-update gpg --recv-keys <KEYID>
```

**Arch News block the update** – read them, then click *"News read – update now"* in the
details window. Or from a shell:

```bash
sudo systemctl start arch-nightly-update-news-ack.service
```

## Uninstall

```bash
sudo pacman -Rns arch-nightly-update
rm ~/.config/autostart/arch-nightly-update-tray.desktop
```

## Development

```bash
make test   # unit/end-to-end tests with fake pacman/yay (no root needed)
make pkg    # build the package from the working tree into build/
```

Files:

| Path | Purpose |
|------|---------|
| `src/arch-nightly-update-run` | the update logic (root service) |
| `src/arch-nightly-update-tray` | KDE tray app, notifications, details window, translations (en/de) |
| `data/` | systemd units, sysusers/tmpfiles, sudoers, polkit rule, desktop file, config |
| `pkg/` | PKGBUILD and install script for the AUR |

## License

MIT
