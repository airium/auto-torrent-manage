# Clients and tasks

A **client** is one qBittorrent WebUI endpoint. A **task** is a named
instruction for that client. A **policy file** is the YAML file containing
all your clients and tasks.

![One ATM process runs a home client with two tasks and a seedbox client with three tasks. Each task has its own schedule.](_static/clients.svg)

ATM is not another torrent client. qBittorrent still transfers the files.
ATM reads the WebUI, makes a selection and sends commands back. It does
not need a web server or database.

## Read a policy from the outside in

```yaml
home:
  client: qbittorrent
  host: http://127.0.0.1:8080
  api_key: $(QBT_API_KEY)
  tasks:
    organize:
      mode: observe
      interval: 5m
      filters: category("books")
      actions: [{add_tag: reading}]
    review:
      mode: observe
      calendar: "0 9 * * *"
      filters: seeding_time > 30d
      actions: [{add_tag: review}]
```

- **`home`** is a name you choose. Both tasks share this connection. Add
  another client at the same indentation as `home`, not under `tasks`.
- **`organize`** checks the books category every five minutes.
- **`review`** looks for old seeds at 09:00 local time in the daemon.
- **`mode: observe`** means each task reports its matches without adding tags.

Use one client entry per host and port. Tasks due together share the first
torrent list. ATM can read it again before making changes. For two tasks
that select the same torrent, see [which task wins](safety.md).

## Two ways to run

**Once:** `atm preview` shows what would happen now, including calendar tasks.
`atm run` applies live tasks once. Neither has a history of previous samples.

**Continuously:** `atm daemon --view` follows the schedules without making
changes. `atm daemon` applies live tasks. A continuous process also lets you
ask questions like “How much did this torrent upload in the last minute?”

Next: [Connect to qBittorrent and write your first task](start.md).
