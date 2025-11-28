// static/dashboard.js (updated, consolidated)
// - includes credentials for fetch() so browser session cookie is sent
// - robust handling for Excel/PDF downloads (checks resp.ok, does not save HTML login page)
// - extracts filename from Content-Disposition when available

document.addEventListener("DOMContentLoaded", function () {

  const fetchBtn = document.getElementById("fetch");
  const downloadBtn = document.getElementById("download");
  const downloadPdfBtn = document.getElementById("downloadPdf");
  const previewExcelBtn = document.getElementById("previewExcel");

  const customerSel = document.getElementById("customer");
  const startInput = document.getElementById("start");
  const endInput = document.getElementById("end");

  const kpiDailyEl = document.getElementById("kpi-daily");
  const kpiPlfEl   = document.getElementById("kpi-plf");
  const kpiMtdEl   = document.getElementById("kpi-mtd");
  const kpiIrrEl   = document.getElementById("kpi-irr");
  const kpisArea   = document.getElementById("kpisArea");

  const acValueEl = document.getElementById("acValue");
  const dcValueEl = document.getElementById("dcValue");

  const pendingBadge = document.getElementById("pendingBadge");
  const pendingCountEl = document.getElementById("pendingCount");

  // Loading overlay (create if missing)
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
    if (previewExcelBtn) previewExcelBtn.disabled = on;
  }

  // Format helper
  function fmt(n, digits = 2) {
    if (n === null || n === undefined || Number.isNaN(Number(n))) return "—";
    return Number(n).toFixed(digits);
  }

  // Extract filename from Content-Disposition header if present
  function filenameFromContentDisposition(cdHeader, fallback) {
    if (!cdHeader) return fallback;
    // supports filename="..." and filename*=UTF-8''...
    const filenameStar = cdHeader.match(/filename\*\s*=\s*([^;]+)/i);
    if (filenameStar) {
      // may be like UTF-8''encoded%20name.xlsx
      let val = filenameStar[1].trim();
      // remove optional charset/lang prefix
      const parts = val.split("''");
      if (parts.length === 2) {
        try {
          return decodeURIComponent(parts[1].replace(/^['"]|['"]$/g, ""));
        } catch (e) {
          return parts[1].replace(/^['"]|['"]$/g, "");
        }
      }
      return val.replace(/^['"]|['"]$/g, "");
    }
    const filename = cdHeader.match(/filename\s*=\s*["']?([^;"']+)["']?/i);
    if (filename) return filename[1];
    return fallback;
  }

  // ----------------- capacity fallback -----------------
  async function loadCapacity(customer) {
    if (!acValueEl || !dcValueEl) return;
    if (!customer || customer === "__ALL__") {
      acValueEl.textContent = "—";
      dcValueEl.textContent = "—";
      if (previewExcelBtn) previewExcelBtn.style.display = "none";
      return;
    }
    try {
      const resp = await fetch(`/api/get-capacity?customer=${encodeURIComponent(customer)}`, { credentials: 'same-origin' });
      if (!resp.ok) throw new Error(`status ${resp.status}`);
      const data = await resp.json();
      acValueEl.textContent = (data && data.ac !== undefined) ? data.ac : "—";
      dcValueEl.textContent = (data && data.dc !== undefined) ? data.dc : "—";
      if (previewExcelBtn) previewExcelBtn.style.display = "inline-block";
    } catch (e) {
      acValueEl.textContent = "—";
      dcValueEl.textContent = "—";
      if (previewExcelBtn) previewExcelBtn.style.display = "none";
      console.warn("loadCapacity failed", e);
    }
  }

  // ----------------- KPI fetch -----------------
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
    if (kpiIrrEl) kpiIrrEl.textContent = "—";
    if (acValueEl) acValueEl.textContent = "—";
    if (dcValueEl) dcValueEl.textContent = "—";
    if (kpisArea) kpisArea.innerHTML = `<div style="color:var(--muted)">Loading...</div>`;

    showLoading(true);
    try {
      const resp = await fetch("/api/get-kpis", {
        method: "POST",
        credentials: 'same-origin',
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
      if (!data || !Array.isArray(data.rows) || data.rows.length === 0) {
        kpisArea.innerHTML = `<div style="color:var(--muted)">No data for selected range</div>`;
        await loadCapacity(customer);
        return;
      }

      // Use last row as the day's summary
      const last = data.rows[data.rows.length - 1];
      if (kpiDailyEl) kpiDailyEl.textContent = fmt(last.daily, 2);
      if (kpiMtdEl) kpiMtdEl.textContent = fmt(last.mtd, 2);
      if (kpiPlfEl) kpiPlfEl.textContent = (last.plf === null || last.plf === undefined) ? "—" : fmt(last.plf, 2);
      if (kpiIrrEl) kpiIrrEl.textContent = (last.irradiation === null || last.irradiation === undefined) ? "—" : fmt(last.irradiation, 2);

      // table build
      let html = `<div class="table-wrap"><table class="table"><thead><tr>
        <th>Date</th>
        <th style="text-align:right">Daily (kWh)</th>
        <th style="text-align:right">MTD</th>
        <th style="text-align:right">YTD</th>
        <th style="text-align:right">PLF%</th>
        <th style="text-align:right">Irradiation</th>
      </tr></thead><tbody>`;

      for (const r of data.rows) {
        html += `<tr>
          <td>${r.date}</td>
          <td style="text-align:right">${fmt(r.daily)}</td>
          <td style="text-align:right">${fmt(r.mtd)}</td>
          <td style="text-align:right">${fmt(r.ytd)}</td>
          <td style="text-align:right">${(r.plf === null || r.plf === undefined) ? "-" : fmt(r.plf)}</td>
          <td style="text-align:right">${(r.irradiation === null || r.irradiation === undefined) ? "-" : fmt(r.irradiation)}</td>
        </tr>`;
      }
      html += `</tbody></table></div>`;
      kpisArea.innerHTML = html;

      // insert colgroup if not present for consistent widths
      const tbl = kpisArea.querySelector("table");
      if (tbl && !tbl.querySelector("colgroup")) {
        const colgroup = document.createElement("colgroup");
        colgroup.innerHTML = `
          <col style="width:36%">
          <col style="width:12%">
          <col style="width:12%">
          <col style="width:12%">
          <col style="width:14%">
          <col style="width:14%">`;
        tbl.insertBefore(colgroup, tbl.firstChild);
      }

      await loadCapacity(customer);

      // preview button wiring
      if (previewExcelBtn) {
        previewExcelBtn.style.display = "inline-block";
        previewExcelBtn.onclick = () => {
          const sd = end_date || start_date;
          window.open(`/preview-report?customer=${encodeURIComponent(customer)}&date=${encodeURIComponent(sd)}`, "_blank");
        };
      }

    } catch (err) {
      console.error("Fetch KPIs error", err);
      kpisArea.innerHTML = `<div style="color:var(--danger)">Error fetching KPIs: ${err.message}</div>`;
    } finally {
      showLoading(false);
    }
  }

  // ----------------- CRM pending count -----------------
  async function fetchPendingCount() {
    if (!pendingBadge || !pendingCountEl) return;
    try {
      const resp = await fetch("/api/pending-count", { credentials: 'same-origin' });
      if (!resp.ok) { pendingBadge.style.display = "none"; return; }
      const json = await resp.json();
      const total = Number(json.total || 0);
      if (total > 0) {
        pendingCountEl.textContent = total;
        pendingBadge.style.display = "inline-block";
      } else {
        pendingBadge.style.display = "none";
      }
    } catch (e) {
      pendingBadge.style.display = "none";
    }
  }

  if (pendingBadge) {
    pendingBadge.addEventListener("click", () => {
      const cust = (customerSel && customerSel.value && customerSel.value !== "__ALL__") ? `/crm?customer=${encodeURIComponent(customerSel.value)}` : "/crm";
      window.location.href = cust;
    });
    fetchPendingCount();
    setInterval(fetchPendingCount, 45000);
  }

  // On customer change, reset KPIs and reload capacity
  function resetKpis() {
    if (kpiDailyEl) kpiDailyEl.textContent = "—";
    if (kpiPlfEl)   kpiPlfEl.textContent = "—";
    if (kpiMtdEl)   kpiMtdEl.textContent = "—";
    if (kpiIrrEl)   kpiIrrEl.textContent = "—";
    if (acValueEl)  acValueEl.textContent = "—";
    if (dcValueEl)  dcValueEl.textContent = "—";
    if (kpisArea) kpisArea.innerHTML = `<div style="color:var(--muted)">No data yet. Click <strong>Fetch KPIs</strong>.</div>`;
  }

  if (customerSel) {
    customerSel.addEventListener("change", () => {
      resetKpis();
      loadCapacity(customerSel.value);
    });
    // initial load
    loadCapacity(customerSel.value);
  }

  // ----------------- Wiring buttons -----------------
  if (fetchBtn) fetchBtn.addEventListener("click", fetchKPIs);

  if (previewExcelBtn) {
    previewExcelBtn.addEventListener("click", () => {
      const cust = customerSel.value;
      if (!cust || cust === "__ALL__") { alert("Choose a specific plant to preview Excel."); return; }
      const date = endInput.value || startInput.value;
      if (!date) { alert("Choose a date first."); return; }
      window.open(`/preview-report?customer=${encodeURIComponent(cust)}&date=${encodeURIComponent(date)}`, "_blank");
    });
  }

  // ----------------- Robust download helper -----------------
  async function downloadBinary(resp, defaultFilename) {
    // resp must be a Response object
    if (!resp.ok) {
      // try to show useful text (likely login HTML or error page)
      let txt = "(no body)";
      try { txt = await resp.text(); } catch (e) { /* ignore */ }
      console.error("Download failed", resp.status, txt.slice(0, 500));
      alert("Download failed: " + resp.status + ". Check console for details.");
      return false;
    }

    // ensure content type is not HTML (safeguard)
    const ct = resp.headers.get("content-type") || "";
    if (ct.includes("text/html")) {
      const txt = await resp.text().catch(()=>"(no body)");
      console.error("Server returned HTML instead of file:", txt.slice(0, 1000));
      alert("Download failed: server returned HTML (probably redirected to login). Please ensure you're logged in.");
      return false;
    }

    const blob = await resp.blob();
    // obtain filename from headers if provided
    const cd = resp.headers.get("content-disposition");
    const filename = filenameFromContentDisposition(cd, defaultFilename);

    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    return true;
  }

  // ----------------- Excel download (POST) -----------------
  if (downloadBtn) {
    downloadBtn.addEventListener("click", async () => {
      if (!customerSel || customerSel.value === "__ALL__") {
        alert("Please select a specific plant for Excel download.");
        return;
      }
      if (!startInput || !startInput.value) {
        alert("Please select a start date.");
        return;
      }
      showLoading(true);
      try {
        const payload = { customer: customerSel.value, start_date: startInput.value, end_date: endInput.value || startInput.value };
        const resp = await fetch("/download-report", {
          method: "POST",
          credentials: 'same-origin',
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
          redirect: 'manual' // prevent automatic following of redirects (helps detect login redirects)
        });

        const defaultFn = `${customerSel.value}_DGR_${startInput.value}_to_${(endInput.value || startInput.value)}.xlsx`;
        await downloadBinary(resp, defaultFn);
      } catch (e) {
        console.error("Excel download error", e);
        alert("Excel download failed — check console.");
      } finally {
        showLoading(false);
      }
    });
  }

  // ----------------- PDF download (POST) -----------------
  if (downloadPdfBtn) {
    downloadPdfBtn.addEventListener("click", async () => {
      if (!customerSel || customerSel.value === "__ALL__") {
        alert("Please select a specific plant for PDF download.");
        return;
      }
      if (!startInput || !startInput.value) {
        alert("Please select a start date.");
        return;
      }
      showLoading(true);
      try {
        const payload = { customer: customerSel.value, start_date: startInput.value, end_date: endInput.value || startInput.value };
        const resp = await fetch("/download-report-pdf", {
          method: "POST",
          credentials: 'same-origin',
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
          redirect: 'manual'
        });

        const defaultFn = `${customerSel.value}_DGR_${startInput.value}_to_${(endInput.value || startInput.value)}.pdf`;
        await downloadBinary(resp, defaultFn);
      } catch (e) {
        console.error("PDF download error", e);
        alert("PDF download failed — check console.");
      } finally {
        showLoading(false);
      }
    });
  }

}); // DOMContentLoaded
