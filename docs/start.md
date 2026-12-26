# Your first task

**Goal:** mark old disposable torrents for review. You will first see which
torrents would get the tag. You don't need to delete or move anything.

## 1. Install ATM

**Linux x86-64:** download the archive and the matching `.sha256` file
from the [latest release](https://github.com/airium/auto-torrent-manage/releases/latest).
In a directory containing just those downloads:

```sh
sha256sum -c *.tar.gz.sha256
tar -xzf auto-torrent-manage-*-linux-x86_64.tar.gz
cd auto-torrent-manage-*-linux-x86_64
./atm --version
```

You should see `Auto Torrent Manage (atm)` and a version number. This bundle
includes Python. In packages with the offline manual, open `docs/index.html`
to read it without a network connection. Use `./atm` wherever this guide says `atm`, or install the
executable on your PATH:

```sh
sudo install -m 0755 atm /usr/local/bin/atm
```

**From source:** with Python 3.11 or later, run these commands in the repository:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
atm --version
```

## 2. Connect to qBittorrent

Enable the WebUI in qBittorrent and note its address. Use `127.0.0.1` only
if ATM can reach qBittorrent there. Use HTTPS for a remote WebUI.
Set the login variables in the same shell that will run ATM. In Bash:

```bash
read -rp 'WebUI username: ' QBT_USERNAME
read -rsp 'WebUI password: ' QBT_PASSWORD; echo
export QBT_USERNAME QBT_PASSWORD
```

ATM resolves `$(QBT_PASSWORD)` in YAML from the environment. It isn't a
command. On qBittorrent 5.2+ you can instead replace both login lines
with `api_key: $(QBT_API_KEY)` and set that variable.

## 3. Build the rule

Start with a question: **which torrents have seeded for longer than a week?**
The filter is `seeding_time > 7d`. It uses time spent seeding, not the age
of the download. Exactly seven days does not match.

Now decide **what to do**: `add_tag: old`. Limit it to the category
`disposable` and check once an hour. Here is the complete file:

```{literalinclude} ../examples/first-task.yml
:language: yaml
```

{download}`Download first-task.yml <../examples/first-task.yml>` or copy the block
into `config.yml`. Adjust the address and category to match your WebUI.
Keep `mode: observe` while testing. If you don't use categories, remove
`and category("disposable")` to check all torrents.

## 4. Check the result

```sh
atm validate -c config.yml
atm preview -c config.yml
atm explain -c config.yml -t mark_old
```

1. **Validate** should report one client and one task. It doesn't log in.
2. **Preview** connects and shows planned changes. A match looks like
   `home/mark_old: preview add_tag Example`. A torrent already tagged
   `old` needs no change.
3. **Explain** shows the inputs and whether each test matched. For a single
   torrent, add its exact name or hash after `explain`.

No matches? Try [troubleshooting](troubleshooting.md) before broadening the rule.

## 5. Run it on schedule

```sh
atm daemon --view -c config.yml
```

The interval task runs immediately, then hourly. Stop with Ctrl+C.
To actually add tags, change `mode: observe` to `mode: live` and run
`atm run -c config.yml` once or `atm daemon -c config.yml` continuously.

```{warning}
Omitting `mode` means **live**. A task in observe mode stays read-only even
under `run`; `--view` makes **every** task read-only.
```

Next: [See how five torrents become two candidates](walkthrough.md).
