# Auto Torrent Manage (ATM)

Run qBittorrent policies from YAML, once or on a schedule. ATM shares a client
session and torrent samples across tasks. It needs no web server or database.

- **Manage storage:** expire old seeds, reclaim a disk-space deficit in priority
  order, or move completed torrents to another filesystem.
- **Measure activity:** use rolling transfer rates, upload/download ratios,
  progress and swarm counts alongside tags, categories and other metadata.
- **Check a policy before enabling it:** preview actions, explain a match, or
  compare two configurations against the same recorded samples.

## Quick start

Download the [latest Linux x86-64 release](https://github.com/airium/auto-torrent-manage/releases/latest).
Verify the archive with its accompanying `.sha256` file, extract it and use
`./atm` from the extracted directory. No Python installation is required.

Alternatively, install this checkout with Python 3.11+:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
. .venv/bin/activate
```

Save this as `config.yml`. Adjust the WebUI address and set `QBT_USERNAME` and
`QBT_PASSWORD` in your environment. The example **only observes**; it never writes tags.

```yaml
home:
  client: qbittorrent
  host: http://127.0.0.1:8080
  username: $(QBT_USERNAME)
  password: $(QBT_PASSWORD)
  tasks:
    review:
      interval: 1m
      mode: observe
      filters: seeding_time > 30d and last_activity > 7d
      actions:
        - add_tag: review
```

```sh
atm validate -c config.yml
atm preview -c config.yml
atm explain -c config.yml -t review
atm help seed
```

Change `mode` to `live` to apply this rule with `atm run` (once) or `atm daemon`
(continuous). **Live is the default when mode is omitted.** Use `--view` for a
global preview, including with the daemon.

## More

- [Configuration and CLI guide](docs/guide.md) · [systemd unit](packaging/atm.service)
- [Retention](examples/retention.yml) · [Storage tiers](examples/archive.yml) · [Racing](examples/racing.yml)
- [Development, testing and standalone builds](docs/development.md)

The examples illustrate **destructive** policies. Review paths, protected
categories and thresholds before using them. ATM targets qBittorrent 5.x and
is tested with 5.2.4. Use a local Linux filesystem for allocation checks and moves.

## License

[MIT](LICENSE). ATM incorporates code adapted from
[Auto Remove Torrents](https://github.com/jerrymakesjelly/autoremove-torrents)
and [sheergood's fork](https://github.com/sheergood/autoremove-torrents).
