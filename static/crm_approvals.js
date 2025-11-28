// static/crm_approvals.js
// - shows customer summary chips with counts
// - table wraps long comments (weather) and sets tooltip
// - approve/reject actions refresh data and pending-count ping

// fetch pending rows (optionally filtered by customer)
async function fetchPending(customer = "") {
  const q = customer ? `?customer=${encodeURIComponent(customer)}` : "";
  const resp = await fetch("/api/list-om-pending" + q);
  if (!resp.ok) throw new Error("Failed to fetch pending");
  const data = await resp.json();
  return data.rows || [];
}

// fetch all pending (for summary counts)
async function fetchAllPending() {
  const resp = await fetch("/api/list-om-pending");
  if (!resp.ok) throw new Error("Failed to fetch pending");
  const data = await resp.json();
  return data.rows || [];
}

function hhmm(mins) {
  if (typeof mins === "string" && mins) return mins;
  if (typeof mins !== "number") return "00:00";
  const hh = Math.floor(mins / 60).toString().padStart(2, "0");
  const mm = (mins % 60).toString().padStart(2, "0");
  return `${hh}:${mm}`;
}

function renderRow(rec) {
  const gf = (rec.gf_mins || rec.gf_mins === 0) ? hhmm(rec.gf_mins) : (rec.gf_hhmm || "00:00");
  const fm = (rec.fm_mins || rec.fm_mins === 0) ? hhmm(rec.fm_mins) : (rec.fm_hhmm || "00:00");
  const sm = (rec.sm_mins || rec.sm_mins === 0) ? hhmm(rec.sm_mins) : (rec.sm_hhmm || "00:00");
  const um = (rec.um_mins || rec.um_mins === 0) ? hhmm(rec.um_mins) : (rec.um_hhmm || "00:00");

  // weather cell will wrap; we add title for tooltip
  const weather = rec.weather ? rec.weather.replace(/</g, "&lt;") : "";

  return `
    <tr data-customer="${rec.customer}" data-date="${rec.date}">
      <td style="white-space:nowrap;padding-left:12px">${rec.customer || ""}</td>
      <td style="white-space:nowrap">${rec.date || ""}</td>
      <td style="text-align:center">${gf}</td>
      <td style="text-align:center">${fm}</td>
      <td style="text-align:center">${sm}</td>
      <td style="text-align:center">${um}</td>
      <td class="wrap" title="${weather}">${weather}</td>
      <td style="white-space:nowrap">${rec.modified_by || ""}</td>
      <td style="white-space:nowrap">${rec.status || ""}</td>
      <td style="text-align:center;padding-right:12px">
        <button class="approve">Approve</button>
        <button class="reject secondary">Reject</button>
      </td>
    </tr>
  `;
}

// build customer summary chips and attach clicks
function renderCustomerSummary(rows, currentFilter) {
  const container = document.getElementById("customerSummary");
  if (!container) return;
  const counts = {};
  (rows || []).forEach(r => {
    const c = r.customer || "Unknown";
    counts[c] = (counts[c] || 0) + 1;
  });

  // Build HTML: All chip + per-customer chips sorted by count desc
  const items = Object.keys(counts).sort((a,b) => counts[b] - counts[a]);
  let html = `<div class="chips"><button class="chip ${!currentFilter ? "active": ""}" data-cust="">All (${rows.length})</button>`;
  items.forEach(c => {
    const activeCls = (currentFilter === c) ? "active" : "";
    html += `<button class="chip ${activeCls}" data-cust="${c}">${c} (${counts[c]})</button>`;
  });
  html += `</div>`;
  container.innerHTML = html;

  // attach handlers
  container.querySelectorAll(".chip").forEach(btn => {
    btn.addEventListener("click", (e) => {
      const cust = btn.dataset.cust || "";
      document.getElementById("custFilter").value = cust;
      refresh(); // refresh will use selected filter
      // highlight active chip
      container.querySelectorAll(".chip").forEach(b=>b.classList.remove("active"));
      btn.classList.add("active");
    });
  });
}

async function refresh() {
  const cust = document.getElementById("custFilter").value;
  const pendingArea = document.getElementById("pendingArea");
  pendingArea.innerHTML = `<div style="color:var(--muted); padding:12px">Loading pending entries...</div>`;

  try {
    // get full list to build summary chips
    const allRows = await fetchAllPending();
    renderCustomerSummary(allRows, cust);

    // then fetch filtered table
    const rows = cust ? allRows.filter(r => r.customer === cust) : allRows;

    if (!rows.length) {
      pendingArea.innerHTML = `<div style="color:var(--muted); padding:12px">No pending entries.</div>`;
      return;
    }

    // Build table with colgroup; weather column large and allowed to wrap
    let html = `
      <div class="table-wrap table-wrap-fixed">
        <table class="table" id="pendingTable">
          <colgroup>
            <col style="width:14%"><col style="width:12%"><col style="width:6%"><col style="width:6%"><col style="width:6%"><col style="width:6%"><col style="width:36%"><col style="width:6%"><col style="width:6%"><col style="width:8%">
          </colgroup>
          <thead>
            <tr>
              <th>Plant</th><th>Date</th><th>GF</th><th>FM</th><th>SM</th><th>UM</th><th>Weather / Comments</th><th>By</th><th>Status</th><th>Actions</th>
            </tr>
          </thead>
          <tbody>
    `;

    rows.forEach(r => { html += renderRow(r); });
    html += `</tbody></table></div>`;

    pendingArea.innerHTML = html;

    const tbl = pendingArea.querySelector("#pendingTable");

    // Wire approve handlers
    tbl.querySelectorAll("button.approve").forEach(btn => {
      btn.addEventListener("click", async (ev) => {
        const tr = ev.target.closest("tr");
        const customer = tr.dataset.customer;
        const date = tr.dataset.date;
        if (!confirm(`Approve OM input for ${customer} on ${date}?`)) return;
        ev.target.disabled = true;
        try {
          const resp = await fetch("/api/approve-om-input", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({ customer, date })
          });
          if (!resp.ok) {
            const txt = await resp.text().catch(()=>resp.statusText);
            alert("Approve failed: " + txt);
            ev.target.disabled = false;
            return;
          }
          await refresh();
          try { await fetch("/api/pending-count"); } catch(e){/*ignore*/ }
        } catch (err) {
          console.error(err);
          alert("Approve failed");
          ev.target.disabled = false;
        }
      });
    });

    // Wire reject handlers
    tbl.querySelectorAll("button.reject").forEach(btn => {
      btn.addEventListener("click", async (ev) => {
        const tr = ev.target.closest("tr");
        const customer = tr.dataset.customer;
        const date = tr.dataset.date;
        if (!confirm(`Reject OM input for ${customer} on ${date}?`)) return;
        ev.target.disabled = true;
        try {
          const resp = await fetch("/api/reject-om-input", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({ customer, date })
          });
          if (!resp.ok) {
            const txt = await resp.text().catch(()=>resp.statusText);
            alert("Reject failed: " + txt);
            ev.target.disabled = false;
            return;
          }
          await refresh();
          try { await fetch("/api/pending-count"); } catch(e){/*ignore*/ }
        } catch (err) {
          console.error(err);
          alert("Reject failed");
          ev.target.disabled = false;
        }
      });
    });

    // set title tooltip for weather cells already done via title attribute when rendering
    // but ensure any wrapped cells show full text on hover (browser tooltip)

  } catch (e) {
    pendingArea.innerHTML = `<div style="color:var(--danger); padding:12px">Error loading pending list</div>`;
    console.error(e);
  }
}

// initial wiring
document.addEventListener("DOMContentLoaded", function(){
  const refreshBtn = document.getElementById("refreshPending");
  const custFilter = document.getElementById("custFilter");

  // If URL has ?customer=XYZ set filter
  const params = new URLSearchParams(window.location.search);
  const urlCust = params.get("customer");
  if (urlCust && custFilter) custFilter.value = urlCust;

  refreshBtn?.addEventListener("click", refresh);
  custFilter?.addEventListener("change", refresh);

  refresh();
});
