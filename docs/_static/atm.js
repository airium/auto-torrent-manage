"use strict";

function setupLookup(panel) {
  const normalize = s => s.toLowerCase().replace(/[\s_-]/g, "");
  const input = panel.querySelector("input");
  const groups = [...panel.closest("section").querySelectorAll("section")].map(section => ({
    section,
    entries: [...section.querySelectorAll("tbody tr")].map(row => ({
      row, names: [...row.cells[0].querySelectorAll("code")].map(c => normalize(c.textContent))
    }))
  })).filter(group => group.entries.length);
  function filter() {
    const query = normalize(input.value);
    let count = 0;
    for (const {section, entries} of groups) {
      let visible = 0;
      for (const {row, names} of entries) {
        row.hidden = !names.some(name => name.includes(query));
        if (!row.hidden) visible++;
      }
      section.hidden = !visible;
      count += visible;
    }
    panel.querySelector('[role="status"]').textContent = count ? count + (count === 1 ? " counter" : " counters") : "No matching counters";
  }
  input.addEventListener("input", filter);
  filter();
  panel.hidden = false;
}

function setupDemo(panel) {
  const el = id => panel.querySelector("#" + id);
  const {rows, plans} = JSON.parse(el("atm-data").textContent);
  const body = panel.querySelector("tbody");
  function update() {
    const free = +el("free").value, target = +el("target").value;
    const gap = Math.max(0, target - free);
    const category = el("category").checked ? "disposable" : "all";
    const plan = plans[[el("order").value, el("limit").value, category].join("/")];
    const picks = plan.picks[gap];
    let gain = 0;
    body.replaceChildren();
    for (const [name, group, days, size] of rows) {
      const row = body.insertRow();
      const index = picks.indexOf(name);
      const eligible = days && (category === "all" || group === category);
      if (index >= 0) {
        gain += size;
        row.className = "atm-picked";
      }
      const result = !gap ? "Skip task" : !eligible ? "Filtered" : index >= 0 ? "Select #" + (index+1) : "Not selected";
      for (const value of [name, group, days ? days + "d" : "DL", size, result]) {
        row.insertCell().textContent = value;
      }
    }
    for (const id of ["free", "target"]) el(id+"-value").value = el(id).value + " GiB";
    el("outcome").textContent = gap ? "Need " + gap + " GiB · " +
      (picks.length ? "Select " + picks.join(" → ") : "No selection") +
      " · Projected free: " + (free + gain) + " GiB" +
      (gain < gap ? " (short by " + (gap-gain) + " GiB)" : "") :
      "Target met. Skip this task.";
    const scale = 100 / Math.max(100, free + gain);
    el("present").style.width = free * scale + "%";
    el("recovered").style.width = gain * scale + "%";
    el("marker").style.left = target * scale + "%";
    el("task-yaml").textContent = plan.task.replace("50GiB", target + "GiB");
  }
  panel.addEventListener("input", update);
  el("reset").addEventListener("click", () => {
    el("free").value = 40;
    el("target").value = 50;
    el("order").value = "desc";
    el("limit").value = "reclaim";
    el("category").checked = true;
    update();
  });
  update();
  panel.hidden = false;
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".atm-lookup").forEach(setupLookup);
  document.querySelectorAll(".atm-demo").forEach(setupDemo);
});
