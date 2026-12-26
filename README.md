# Auto Torrent Manage (ATM)

[![CI](https://github.com/airium/auto-torrent-manage/actions/workflows/ci.yml/badge.svg)](https://github.com/airium/auto-torrent-manage/actions/workflows/ci.yml)
[Documentation](https://auto-torrent-manage.readthedocs.io/en/latest/) ·
[Download](https://github.com/airium/auto-torrent-manage/releases/latest) ·
[Examples](examples/)

Automate qBittorrent with YAML. Tag old seeds, throttle downloads or move
completed torrents off an SSD. Run a single executable, once or continuously,
without a database or a second WebUI.

## How it works

One ATM process can manage several clients. Each client has its own connection
and shares torrent measurements across its tasks.

```mermaid
flowchart LR
    A["Schedule<br/>When?"] --> B{"Conditions<br/>Proceed?"}
    B -->|Yes| C["Filters<br/>Which torrents?"]
    B -->|No| X[Skip]
    C --> D["Sort<br/>Which first?"] --> E["Limits<br/>How many?"] --> F["Actions<br/>Do what?"]
```

For example, check every minute, proceed only when the SSD has less than
50 GiB free, and select completed disposable torrents, longest seeded first.
Stop when the projected recovery covers the deficit.
[Try the interactive walkthrough](https://auto-torrent-manage.readthedocs.io/en/latest/walkthrough.html).

## Try a task without changing anything

Most tasks need just a filter and an action. This one previews an `old` tag
for torrents seeded longer than a week:

```yaml
home:
  client: qbittorrent
  host: http://127.0.0.1:8080
  username: $(QBT_USERNAME)
  password: $(QBT_PASSWORD)
  tasks:
    review:
      mode: observe
      filters: seeding_time > 7d
      actions: [{add_tag: old}]
```

1. Extract the [Linux x86-64 archive](https://github.com/airium/auto-torrent-manage/releases/latest).
   No Python installation is needed.
2. Save the YAML as `config.yml`, adjust the WebUI address and export
   `QBT_USERNAME` and `QBT_PASSWORD` in your shell.
3. From the extracted directory, run:

```sh
./atm validate -c config.yml
./atm preview -c config.yml
./atm explain -c config.yml -t review
```

**Live is the default if you omit `mode`.** Preview any new policy before
using `run` or `daemon`. Some [examples](examples/) delete data.

## Learn more

- [Your first task](https://auto-torrent-manage.readthedocs.io/en/latest/start.html) · [Recipes](https://auto-torrent-manage.readthedocs.io/en/latest/recipes.html)
- [Counter and alias lookup](https://auto-torrent-manage.readthedocs.io/en/latest/counters.html) · [CLI](https://auto-torrent-manage.readthedocs.io/en/latest/cli.html)
- [Development and builds](docs/development.md) · [systemd unit](packaging/atm.service)

ATM targets qBittorrent 5.x and is tested with 5.2.4. Local storage checks
and cross-filesystem moves require access to the same files as qBittorrent.

## License

[MIT](LICENSE). ATM incorporates code adapted from
[Auto Remove Torrents](https://github.com/jerrymakesjelly/autoremove-torrents)
and [sheergood's fork](https://github.com/sheergood/autoremove-torrents).
