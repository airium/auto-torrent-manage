# Recipes

Pick a goal, download the YAML and adjust the WebUI address and category
names. [Set your credentials](start.md) and run `atm preview -c FILE`.
The first four recipes use **observation mode**. The last three contain
**live deletion rules**.

## Tag old torrents

[Build your first task](start.md) or {download}`download first-task.yml <../examples/first-task.yml>`.
A disposable torrent seeded for eight days gets the `old` tag in live mode;
one seeded for six days doesn't. Change `7d` to adjust the threshold.

## Keep free space on an SSD

Try the [five-torrent walkthrough](walkthrough.md). The
{download}`reclaim.yml recipe <../examples/reclaim.yml>` checks the disk every minute,
then selects only completed disposable torrents. Change **both** source paths
if your SSD is mounted elsewhere. Keep `mode: observe` until the selection
looks right.

## Throttle background downloads

When the client exceeds 80 MiB/s, cap fast downloads in `background` at
2 MiB/s each. Release those caps below 40 MiB/s. Between the thresholds,
neither task changes anything.

```{literalinclude} ../examples/bandwidth.yml
:language: yaml
```

{download}`Download bandwidth.yml <../examples/bandwidth.yml>`.
Use a dedicated category: the restore task sets **unlimited** for the whole
category, including previously set manual limits. It does not restore old values.

## Review low-return downloads

Find fast downloads that uploaded less than one byte for every five received
over the last minute. Tag them for review rather than deleting them.

```{literalinclude} ../examples/efficiency.yml
:language: yaml
```

{download}`Download efficiency.yml <../examples/efficiency.yml>`.
Run `atm daemon --view -c efficiency.yml` for at least a full minute.
A torrent receiving 30 MiB/s and uploading 3 MiB/s has a recent ratio of
0.1. At 12 MiB/s up it has a ratio of 0.4 and does not qualify. Both
assume a full window and the other checks passing. These are local
measurements, not a prediction of tracker credit.

## Expire old seeds and reject oversized torrents

```{warning}
This and the following examples delete data in live mode. Use `preview`
with each file first. Make sure your tracker obligations are met.
```

{download}`Download retention.yml <../examples/retention.yml>`.
Three independent tasks expire torrents after 14 days of seeding, reject
selected sizes above 900 GiB, and aim for 100 GiB free. The first two can
remove torrents **even with plenty of free space**. For pressure-only
cleanup, use the [SSD recipe](walkthrough.md) instead.

## Keep important torrents and move them to another disk

{download}`Download archive.yml <../examples/archive.yml>`.
The client protects the `keep` and `archive` categories from removal. The
move task reuses the same list via the YAML alias `*keep`.

```{literalinclude} ../examples/archive.yml
:language: yaml
```

A protected torrent completed yesterday is eligible to move, not expire.
If the archive drive is unavailable, the move waits and protection still
applies. All **other** categories, including uncategorized torrents, can
expire or be removed under pressure. Adjust the category list, both SSD
paths and destination before deployment. Read [storage safety](safety.md).

## Manage short-lived downloads

{download}`Download racing.yml <../examples/racing.yml>`.
This policy uses lifetime averages and known leechers, **not** the rolling
ratio in the review recipe. After 2 GiB it rejects normal downloads averaging
over 25 MiB/s or with fewer than three known leechers. It also rejects downloads
above 10 GiB at less than 50% progress averaging over 20 MiB/s. Separate
expiry, size and disk rules still apply. Inspect just one rule with
`atm explain -c racing.yml -t early_speed`. [Compare alternatives](replay.md)
before using a new cutoff.

## Use two clients

Give each WebUI its own top-level name and port. Combine existing clients by
placing their complete mappings side by side, not by nesting one under the other.
Keep task names local to each client. For example:

```yaml
home:
  client: qbittorrent
  host: http://127.0.0.1:8080
  api_key: $(HOME_API_KEY)
  tasks:
    review: {mode: observe, filters: "seeding_time > 30d", actions: [{add_tag: old}]}
box:
  client: qbittorrent
  host: http://127.0.0.1:8081
  api_key: $(BOX_API_KEY)
  tasks:
    review: {mode: observe, filters: "seeding_time > 7d", actions: [{add_tag: old}]}
```

Use `atm preview --client box -t review` to check only the second task.
