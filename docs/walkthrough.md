# Five torrents, two selections

**Goal:** maintain 50 GiB free on an SSD. Start with 40 GiB free and five
torrents. Which ones would ATM remove?

This example runs entirely in your browser with synthetic data. It uses
selections computed by ATM's planner when the documentation was built.
No connection to qBittorrent is made.

```{raw} html
<section class="atm-demo" hidden aria-label="Disk cleanup simulator">
  <script type="application/json" id="atm-data">DEMO_JSON</script>
  <div class="atm-controls">
    <label>Free now <output id="free-value" for="free"></output>
      <input id="free" type="range" min="0" max="100" value="40"></label>
    <label>Target <output id="target-value" for="target"></output>
      <input id="target" type="range" min="0" max="100" value="50"></label>
    <label>Seeding time
      <select id="order"><option value="desc">Longest first</option><option value="asc">Shortest first</option></select></label>
    <label>Stop rule
      <select id="limit"><option value="reclaim">Reclaim at least</option><option value="size">Select at most</option></select></label>
  </div>
  <div class="atm-options">
    <label><input type="checkbox" id="category" checked> Only disposable torrents</label>
    <button type="button" id="reset">Reset</button>
  </div>
  <div class="atm-track" aria-hidden="true"><div id="present"></div><div id="recovered"></div><i id="marker"></i></div>
  <small>Blue: free now · Green: projected recovery · Line: target</small>
  <p id="outcome" role="status"></p>
  <table><thead><tr><th>ID</th><th>Category</th><th>Seeded</th><th>GiB</th><th>Decision</th></tr></thead><tbody></tbody></table>
  <details><summary>Show the current task in YAML</summary><pre id="task-yaml"></pre></details>
</section>
```

**Try it:** switch to **Select at most**. A 10 GiB cap admits D (6 GiB)
but neither E nor A fits in the remaining 4 GiB. Switch back, then try
shortest first. A alone now covers the deficit. Raise free space to the
target and the whole task skips.

## Follow the default selection

1. **Schedule:** check every minute.
2. **Conditions:** 40 GiB is below 50 GiB. The named disk check produces
   `ssd.deficit = 10GiB`.
3. **Filters:** B has the wrong category. C is still downloading. A, D and E qualify.
4. **Sorting:** longest seeded first gives D → E → A.
5. **Limits:** D takes the projection to 46 GiB. E takes it to 53 GiB. Stop.
6. **Actions:** ATM would request removal of D and E with their data. The
   example uses **observe** mode, so it only reports the selection.

| Torrent | Category | Seeded | Size | Default decision |
|---|---|---:|---:|---|
| A | disposable | 3d | 12 GiB | Target already reached |
| B | keep | 30d | 40 GiB | Filtered out |
| C | disposable | Downloading | 5 GiB | Filtered out |
| D | disposable | 12d | 6 GiB | Select first |
| E | disposable | 8d | 7 GiB | Select second |

For simplicity, selected size equals recoverable allocation here. On a
real disk, [file ownership and allocation checks](safety.md) matter.
The name `keep` has no special meaning: removing the category filter in
this demo makes B eligible. Use a client-level `protect` rule for a veto.

## Try it in preview

{download}`Download reclaim.yml <../examples/reclaim.yml>`. Change both `/ssd`
paths to existing directories on the source filesystem. Set the WebUI
address and [login variables](start.md), then run `atm preview -c reclaim.yml`.

```{literalinclude} ../examples/reclaim.yml
:language: yaml
```

Next: [Build a task stage by stage](writing/schedule.md) or [browse recipes](recipes.md).
