# Run as a service

Use a foreground daemon for regular checks. No cron job is needed. In a
terminal you can already run the complete schedule without mutations:

```sh
atm daemon --view -c config.yml -l ./logs
```

## Install with systemd

The release includes `packaging/atm.service`. You can also
{download}`download the unit <../packaging/atm.service>`. It expects:

| File | Contents |
|---|---|
| `/usr/local/bin/atm` | Executable with mode 0755 |
| `/etc/atm/config.yml` | Your tested policy |
| `/etc/atm/environment` | Private file with one `KEY=value` per line, no `export` |
| `/etc/systemd/system/atm.service` | Unit file |

Set the unit's `User=` to an account that can see qBittorrent's data
(default: `qbittorrent`). Keep the environment file readable only by
administrators. Set the same variables named in the policy, e.g.
`QBT_USERNAME` and `QBT_PASSWORD`. The service creates `/var/log/atm`.
The PyInstaller executable needs executable temporary storage.

```{warning}
The supplied unit runs **live**. Add `--view` after `daemon` on its
`ExecStart` line for an initial read-only trial. Stop other automation
enforcing the same policies before you enable live execution.
```

From the extracted package, after preparing the two configuration files:

```sh
sudo install -m 0755 atm /usr/local/bin/atm
sudo install -m 0644 packaging/atm.service /etc/systemd/system/atm.service
sudo systemctl daemon-reload
sudo systemctl enable --now atm
journalctl -fu atm
```

## Change the configuration

- **YAML:** `sudo systemctl reload atm` sends SIGHUP. Check the journal for
  acceptance. An invalid replacement leaves the previous rules active.
  A successful reload starts fresh histories and interval tasks.
- **Credentials or executable:** restart the service. For changes to the unit
  itself, run `sudo systemctl daemon-reload` first.
- **Shutdown:** SIGINT and SIGTERM let active passes finish, subject to the
  unit's 90-second stop timeout.

The overlap lock is per client endpoint, OS user and temporary directory on
POSIX. It prevents simultaneous passes, not alternate ticks by two processes.

## Read the logs

Operational logs (`atm.YYYY-MM-DD.log`) rotate at local midnight. Decisions
(`atm.decisions.YYYY-MM-DD.jsonl`) use UTC days. A record includes the task,
torrent, rule, measurements, action, result and `preview` flag. A planned
action isn't a completed action. Check for `client_removed` and `files_gone`
when verifying local deletion. Keep logs private.
