// static/dashboard.js (updated)
document.addEventListener("DOMContentLoaded", function () {

  const fetchBtn = document.getElementById("fetch");
  const downloadBtn = document.getElementById("download");
  const downloadPdfBtn = document.getElementById("downloadPdf");
  const customerSel = document.getElementById("customer");
  const startInput = document.getElementById("start");
  const endInput = document.getElementById("end");

  const kpiDailyEl = document.getElementById("kpi-daily");
  const kpiPlfEl   = document.getElementById("kpi-plf");
  const kpiMtdEl   = document.getElementById("kpi-mtd");
  const kpisArea   = document.getElementById("kpisArea");

  const acEl = document.getElementById("acValue");
  const dcEl = document.getElementById("dcValue");
  const previewBtn = document.getElementById("previewExcel");

  const pendingBadge = document.getElementById("pendingBadge");
  const pendingCountEl = document.getElementById("pendingCount");

  // overlay spinner (create if missing)
  let overlay = document.querySelector(".loading-overlay");
  if (!overlay) {
    overlay = document.createElement("div");
    overlay.className = "loading-overlay";
    overlay.innerHTML = `<div class="loading-inner"><div class="spinner"></div><div class="loading-label">Loading...</div></div>`;
    document.body.appendChild(overlay);
  }

  function showLoading(on = true) {
    overlay.classList.toggle("show", on);
    if (fetchBtn) fetchBtn.disabled = on;
    if (downloadBtn) downloadBtn.disabled = on;
    if (downloadPdfBtn) downloadPdfBtn.disabled = on;
    if (previewBtn) previewBtn.disabled = on;
  }

  function fmt(n, digits = 2) {
    if (n === null || n === undefined || Number.isNaN(Number(n))) return "—";
    return Number(n).toFixed(digits);
  }

  // fallback to fetch capacity if not returned by KPI API
  async function fetchCapacityFallback(customer) {
    try {
      const resp = await fetch("/api/get-capacity?customer=" + encodeURIComponent(customer));
      if (!resp.ok) return null;
      const j = await resp.json();
      return { ac: j.ac, dc: j.dc };
    } catch (e) {
      console.warn("capacity fallback failed", e);
      return null;
    }
  }

  // Build preview url and open new tab
  function openPreview(customer, start_date, end_date) {
    if (!customer) return;
    const params = new URLSearchParams();
    params.set("customer", customer);
    if (start_date) params.set("start_date", start_date);
    if (end_date) params.set("end_date", end_date);
    // if start==end you may prefer date param; both fine because preview route accepts either
    const url = "/preview-report?" + params.toString();
    window.open(url, "_blank");
  }

  // Fetch KPIs (POST /api/get-kpis)
  async function fetchKPIs() {
    const customer = customerSel ? customerSel.value : null;
    const start_date = startInput ? startInput.value : null;
    const end_date = (endInput && endInput.value) ? endInput.value : start_date;

    if (!customer || !start_date) {
      alert("Please select customer and start date");
      return;
    }

    // reset UI
    if (kpiDailyEl) kpiDailyEl.textContent = "—";
    if (kpiPlfEl) kpiPlfEl.textContent = "—";
    if (kpiMtdEl) kpiMtdEl.textContent = "—";
    if (acEl) acEl.textContent = "—";
    if (dcEl) dcEl.textContent = "—";
    if (previewBtn) previewBtn.style.display = "none";

    showLoading(true);
    try {
      const resp = await fetch("/api/get-kpis", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ customer, start_date, end_date })
      });

      if (!resp.ok) {
        const txt = await resp.text().catch(()=>"(no body)");
        console.error("API error", resp.status, txt);
        kpisArea.innerHTML = `<div style="color:var(--danger)">Failed to fetch KPIs: ${resp.status}</div>`;
        return;
      }

      const data = await resp.json();
      console.log("KPI API response:", data);

      // get capacities from response or fallback
      const acVal = (data && (data.ac !== undefined)) ? data.ac : null;
      const dcVal = (data && (data.dc !== undefined)) ? data.dc : null;

      if ((acVal === null || acVal === undefined) || (dcVal === null || dcVal === undefined)) {
        const fallback = await fetchCapacityFallback(customer);
        if (fallback) {
          if (acVal === null || acVal === undefined) acEl && (acEl.textContent = (fallback.ac !== undefined ? fallback.ac : "—"));
          if (dcVal === null || dcVal === undefined) dcEl && (dcEl.textContent = (fallback.dc !== undefined ? fallback.dc : "—"));
        }
      } else {
        if (acEl) acEl.textContent = acVal;
        if (dcEl) dcEl.textContent = dcVal;
      }

      // validate rows
      if (!data || !Array.isArray(data.rows)) {
        console.error("Unexpected response shape", data);
        kpisArea.innerHTML = `<div style="color:var(--danger)">Invalid response from server</div>`;
        return;
      }

      if (data.rows.length === 0) {
        kpisArea.innerHTML = `<div style="color:var(--muted)">No data for selected range</div>`;
        return;
      }

      // KPI cards: totals & averages
      let totalDaily = 0, plfSum = 0, plfCount = 0;
      for (const r of data.rows) {
        totalDaily += Number(r.daily || 0);
        const plfVal = (r.plf === null || r.plf === undefined) ? NaN : Number(r.plf);
        if (!Number.isNaN(plfVal)) { plfSum += plfVal; plfCount += 1; }
      }
      const avgPlf = plfCount ? (plfSum / plfCount) : null;
      const lastRow = data.rows[data.rows.length - 1];

      if (kpiDailyEl) kpiDailyEl.textContent = fmt(totalDaily, 2);
      if (kpiMtdEl)  kpiMtdEl.textContent  = (lastRow && lastRow.mtd) ? fmt(lastRow.mtd, 2) : "—";
      if (kpiPlfEl)  kpiPlfEl.textContent  = (avgPlf !== null) ? fmt(avgPlf, 2) : "—";

      // Build table
      let html = `<div class="table-wrap"><table class="table"><thead><tr>
        <th>Date</th>
        <th style="text-align:right">Daily (kWh)</th>
        <th style="text-align:right">MTD</th>
        <th style="text-align:right">YTD</th>
        <th style="text-align:right">PLF%</th>
      </tr></thead><tbody>`;

      for (const r of data.rows) {
        html += `<tr>
          <td>${r.date}</td>
          <td style="text-align:right">${fmt(r.daily)}</td>
          <td style="text-align:right">${fmt(r.mtd)}</td>
          <td style="text-align:right">${fmt(r.ytd)}</td>
          <td style="text-align:right">${(r.plf === null || r.plf === undefined) ? "-" : fmt(r.plf)}</td>
        </tr>`;
      }
      html += `</tbody></table></div>`;
      kpisArea.innerHTML = html;

      // Inject colgroup for consistent widths (optional safety)
      const tbl = kpisArea.querySelector("table");
      if (tbl && !tbl.querySelector("colgroup")) {
        const colgroup = document.createElement("colgroup");
        colgroup.innerHTML = `
          <col style="width:36%">
          <col style="width:16%">
          <col style="width:16%">
          <col style="width:16%">
          <col style="width:16%">`;
        tbl.insertBefore(colgroup, tbl.firstChild);
      }

      // Show preview button when rows exist
      if (previewBtn) {
        previewBtn.style.display = "inline-block";
        previewBtn.onclick = () => openPreview(customer, start_date, end_date);
      }

    } catch (err) {
      console.error("Fetch KPIs error", err);
      kpisArea.innerHTML = `<div style="color:var(--danger)">Error fetching KPIs: ${err.message}</div>`;
      if (kpiDailyEl) kpiDailyEl.textContent = "—";
      if (kpiPlfEl) kpiPlfEl.textContent = "—";
      if (kpiMtdEl) kpiMtdEl.textContent = "—";
    } finally {
      showLoading(false);
    }
  }

  // ================= PENDING COUNT (CRM badge) =================
  async function fetchPendingCount() {
    if (!pendingBadge || !pendingCountEl) return;
    try {
      const resp = await fetch("/api/pending-count", { method: "GET" });
      if (!resp.ok) {
        pendingBadge.style.display = "none";
        return;
      }
      const json = await resp.json();
      const total = Number(json.total || 0);
      if (total > 0) {
        pendingCountEl.textContent = total;
        pendingBadge.style.display = "inline-block";
      } else {
        pendingBadge.style.display = "none";
      }
    } catch (err) {
      console.error("pending count error", err);
      pendingBadge.style.display = "none";
    }
  }

  if (pendingBadge) {
    // clicking the badge navigates to CRM approvals; if a plant is selected pass it
    pendingBadge.style.cursor = "pointer";
    pendingBadge.addEventListener("click", () => {
      const cust = (customerSel && customerSel.value && customerSel.value !== "__ALL__") ? customerSel.value : null;
      const url = cust ? `/crm?customer=${encodeURIComponent(cust)}` : "/crm";
      window.location.href = url;
    });
    // poll every 45s
    fetchPendingCount();
    setInterval(fetchPendingCount, 45000);
  }

  // wire events
  if (fetchBtn) fetchBtn.addEventListener("click", fetchKPIs);

  // download handlers (keep your existing logic if present)
  if (downloadBtn) {
    downloadBtn.addEventListener("click", async () => {
      if (!customerSel || customerSel.value === "__ALL__") {
        alert("Please select a specific plant for Excel download.");
        return;
      }
      showLoading(true);
      try {
        const payload = { customer: customerSel.value, start_date: startInput.value, end_date: endInput.value };
        const resp = await fetch("/download-report", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(payload) });
        if (!resp.ok) { alert("Excel download failed"); return; }
        const blob = await resp.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `${customerSel.value}_DGR_${startInput.value}_to_${endInput.value}.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
      } finally { showLoading(false); }
    });
  }

  if (downloadPdfBtn) {
    downloadPdfBtn.addEventListener("click", async () => {
      if (!customerSel || customerSel.value === "__ALL__") {
        alert("Please select a specific plant for PDF download.");
        return;
      }
      showLoading(true);
      try {
        const payload = { customer: customerSel.value, start_date: startInput.value, end_date: endInput.value };
        const resp = await fetch("/download-report-pdf", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(payload) });
        if (!resp.ok) {
          const err = await resp.json().catch(()=>({error:resp.statusText}));
          alert("PDF download failed: " + (err.error || resp.statusText)); return;
        }
        const blob = await resp.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `${customerSel.value}_DGR_${startInput.value}_to_${endInput.value}.pdf`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
      } finally { showLoading(false); }
    });
  }

});
