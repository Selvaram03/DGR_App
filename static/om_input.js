// static/om_input.js
async function apiSave(payload) {
  const resp = await fetch("/api/save-om-input", {
    method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(payload)
  });
  if (!resp.ok) throw new Error("Save failed");
  return resp.json();
}

async function apiGet(customer, date) {
  const resp = await fetch("/api/get-om-input", {
    method: "POST", headers: {"Content-Type":"application/json"},
    body: JSON.stringify({ customer, date })
  });
  if (!resp.ok) throw new Error("Get failed");
  return resp.json();
}

async function listPending(customer = "") {
  const q = customer ? `?customer=${encodeURIComponent(customer)}` : "";
  const resp = await fetch("/api/list-om-pending" + q);
  if (!resp.ok) throw new Error("fetch pending failed");
  const data = await resp.json();
  return data.rows || [];
}

async function getPendingCount() {
  const resp = await fetch("/api/pending-count");
  if (!resp.ok) return 0;
  const data = await resp.json();
  return data.total || 0;
}

function hhmm_from_input(v) {
  if (!v) return "00:00";
  return v;
}

document.addEventListener("DOMContentLoaded", function(){
  const customer = document.getElementById("customer");
  const dateInput = document.getElementById("date");
  const gf = document.getElementById("gf");
  const fm = document.getElementById("fm");
  const sm = document.getElementById("sm");
  const um = document.getElementById("um");
  const weather = document.getElementById("weather");
  const saveBtn = document.getElementById("saveOm");
  const loadBtn = document.getElementById("loadOm");
  const omStatus = document.getElementById("omStatus");
  const pendingCountEl = document.getElementById("omPendingCount");
  const approvedCountEl = document.getElementById("omApprovedCount");
  const omList = document.getElementById("omList");
  const previewBtn = document.getElementById("previewExcel");

  async function refreshCounts() {
    try {
      const all = await listPending();
      const pending = (all || []).filter(r => r.status === "pending").length;
      const approved = (all || []).filter(r => r.status === "approved").length;
      pendingCountEl.textContent = pending;
      approvedCountEl.textContent = approved;

      // render list of last 8 entries
      if ((all || []).length === 0) {
        omList.innerHTML = `<div style="color:var(--muted)">No entries</div>`;
      } else {
        let html = `<table class="table"><thead><tr><th>Plant</th><th>Date</th><th>Status</th><th>By</th></tr></thead><tbody>`;
        (all.slice(0, 20)).forEach(r => {
          html += `<tr><td style="white-space:nowrap">${r.customer}</td><td>${r.date}</td><td>${r.status}</td><td>${r.modified_by||""}</td></tr>`;
        });
        html += `</tbody></table>`;
        omList.innerHTML = html;
      }
    } catch (e) {
      console.error(e);
      omList.innerHTML = `<div style="color:var(--danger)">Error loading</div>`;
    }
  }

  async function loadRecord() {
    const cust = customer.value;
    const dt = dateInput.value;
    if (!cust || !dt) { alert("Select customer and date"); return; }
    try {
      const rec = await apiGet(cust, dt);
      if (rec && rec.found) {
        const r = rec.record;
        gf.value = r.gf_hhmm || "00:00";
        fm.value = r.fm_hhmm || "00:00";
        sm.value = r.sm_hhmm || "00:00";
        um.value = r.um_hhmm || "00:00";
        weather.value = r.weather || "";
        omStatus.textContent = `Status: ${r.status || "pending"}`;
      } else {
        gf.value = fm.value = sm.value = um.value = "00:00";
        weather.value = "";
        omStatus.textContent = "Status: No saved record";
      }
    } catch (e) {
      console.error(e);
      alert("Load failed");
    }
  }

  saveBtn.addEventListener("click", async () => {
    const cust = customer.value; const dt = dateInput.value;
    if (!cust || !dt) { alert("Select customer & date"); return; }
    const payload = {
      customer: cust,
      date: dt,
      gf: hhmm_from_input(gf.value),
      fm: hhmm_from_input(fm.value),
      sm: hhmm_from_input(sm.value),
      um: hhmm_from_input(um.value),
      weather: weather.value || ""
    };
    saveBtn.disabled = true;
    try {
      await apiSave(payload);
      omStatus.textContent = "Status: pending (saved)";
      await refreshCounts();
      // show preview button if data available
      previewBtn.style.display = "inline-block";
      previewBtn.onclick = () => {
        const q = new URLSearchParams({ customer: cust, start_date: dt, end_date: dt }).toString();
        window.open(`/preview-report?${q}`, "_blank");
      };
    } catch (e) {
      console.error(e);
      alert("Save failed");
    } finally {
      saveBtn.disabled = false;
    }
  });

  loadBtn.addEventListener("click", loadRecord);

  // initial load
  refreshCounts();

  // show preview if exists for today by default after load
  previewBtn.addEventListener("click", () => {
    const cust = customer.value; const dt = dateInput.value;
    if (!cust || !dt) { alert("Select customer & date"); return; }
    const q = new URLSearchParams({ customer: cust, start_date: dt, end_date: dt }).toString();
    window.open(`/preview-report?${q}`, "_blank");
  });
});
