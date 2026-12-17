"use strict";

const state = {
  stays: [],
  summary: null,
  statusFilter: "checked_in",
  propertyFilter: "all",
  searchQuery: "",
  activeCheckoutStay: null,
};

const el = (id) => document.getElementById(id);

// ---------- Exact Integer-Paise Formatting & Parsing (Zero Floats) ----------

function rupeesToPaise(raw) {
  const text = String(raw ?? "").trim();
  if (text === "") return 0;
  if (!/^\d+(?:\.\d{0,2})?$/.test(text)) {
    return null;
  }
  const [wholePart, fracPart = ""] = text.split(".");
  const rupees = Number.parseInt(wholePart, 10);
  const paise = Number.parseInt(fracPart.padEnd(2, "0"), 10);
  return rupees * 100 + paise;
}

function paiseToDecimalInput(paise) {
  const abs = Math.abs(Number(paise) || 0);
  const rupees = Math.trunc(abs / 100);
  const rem = String(abs % 100).padStart(2, "0");
  return `${rupees}.${rem}`;
}

function formatINR(paise, signed = false) {
  const n = Number(paise) || 0;
  const sign = n < 0 ? "-" : signed && n > 0 ? "+" : "";
  const abs = Math.abs(n);
  const rupees = Math.trunc(abs / 100).toLocaleString("en-IN");
  const rem = String(abs % 100).padStart(2, "0");
  return `${sign}\u20B9${rupees}.${rem}`;
}

function escapeHtml(text) {
  return String(text ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function initialsOf(name) {
  const parts = String(name || "").trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

function formatShortDate(isoDate) {
  if (!isoDate) return "-";
  const dt = new Date(`${isoDate}T00:00:00Z`);
  if (Number.isNaN(dt.getTime())) return isoDate;
  return dt.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    timeZone: "UTC",
  });
}

function localISODate(offsetDays = 0) {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function addDaysISO(isoDate, days) {
  const [y, m, d] = isoDate.split("-").map((n) => Number.parseInt(n, 10));
  const dt = new Date(Date.UTC(y, m - 1, d + days));
  return dt.toISOString().slice(0, 10);
}

function calcNightsClient(checkIn, checkOut) {
  if (!checkIn || !checkOut) return 0;
  const start = new Date(`${checkIn}T00:00:00Z`);
  const end = new Date(`${checkOut}T00:00:00Z`);
  const diff = Math.round((end - start) / 86400000);
  return Number.isFinite(diff) ? diff : 0;
}

let toastTimer = null;
function showToast(message) {
  const node = el("toast");
  node.textContent = message;
  node.hidden = false;
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    node.hidden = true;
  }, 3200);
}

// ---------- API Client ----------

async function apiJson(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((d) => d.msg || String(d)).join(", ")
      : data.detail || `Request failed (${res.status})`;
    throw new Error(detail);
  }
  return data;
}

// ---------- Data Loading & Rendering ----------

async function refreshStays(updateSuggestedId = false) {
  const params = new URLSearchParams({
    q: state.searchQuery,
    status: state.statusFilter,
    property: state.propertyFilter,
  });
  const data = await apiJson(`/api/stays?${params.toString()}`);
  state.stays = data.stays;
  state.summary = data.summary;

  if (updateSuggestedId) {
    el("ci-booking-id").value = data.summary.next_booking_id;
    el("ci-id-badge").textContent = data.summary.next_booking_id;
  }

  renderMetrics();
  renderPropertyPills();
  renderStaysTable();
}

function renderMetrics() {
  const s = state.summary;
  if (!s) return;
  el("stat-checked-in").textContent = String(s.checked_in_count);
  el("stat-checked-out").textContent = String(s.checked_out_count);
  el("stat-revenue").textContent = formatINR(s.total_billed_paise);

  el("tab-count-in").textContent = String(s.checked_in_count);
  el("tab-count-out").textContent = String(s.checked_out_count);
  el("tab-count-all").textContent = String(s.checked_in_count + s.checked_out_count);
}

function renderPropertyPills() {
  const container = el("property-filter-pills");
  const props = ["all", ...(state.summary?.properties || [])];
  container.innerHTML = props
    .map((prop) => {
      const active = state.propertyFilter === prop ? "active" : "";
      const label = prop === "all" ? "All Properties" : escapeHtml(prop);
      return `<button type="button" class="pill ${active}" data-prop="${escapeHtml(prop)}">${label}</button>`;
    })
    .join("");
}

function renderStaysTable() {
  const tbody = el("stays-tbody");
  const emptyBox = el("stays-empty");

  if (!state.stays.length) {
    tbody.innerHTML = "";
    emptyBox.hidden = false;
    if (state.searchQuery) {
      el("empty-title").textContent = `No guests matching "${state.searchQuery}"`;
      el("empty-desc").textContent = "Check spelling or switch tabs to search checked-out stays.";
    } else if (state.statusFilter === "checked_in") {
      el("empty-title").textContent = "No guests currently checked in";
      el("empty-desc").textContent = "Use New Guest Check-In on the left to register a stay.";
    } else {
      el("empty-title").textContent = "No stays found";
      el("empty-desc").textContent = "Adjust your property filter or register a new guest.";
    }
    return;
  }

  emptyBox.hidden = true;
  tbody.innerHTML = state.stays
    .map((stay) => {
      const discountNote = stay.discount_pct > 0 ? ` &bull; ${stay.discount_pct}% off` : "";
      const isCheckedIn = stay.status === "checked_in";
      const avatarClass = isCheckedIn ? "avatar-in" : "avatar-out";

      const statusHtml = isCheckedIn
        ? `<span class="status-badge status-in">Checked In</span>`
        : `<span class="status-badge status-out">Checked Out</span>
           <span class="settled-total tabular">${formatINR(stay.bill?.total_paise || 0)}</span>`;

      const actionHtml = isCheckedIn
        ? `<button type="button" class="btn btn-sm btn-checkout" data-action="checkout" data-id="${escapeHtml(stay.booking_id)}">Check Out</button>`
        : `<button type="button" class="btn btn-sm btn-secondary" data-action="print" data-id="${escapeHtml(stay.booking_id)}">Print Bill</button>`;

      const staySubtitle = stay.nights
        ? `${escapeHtml(stay.room_type)} &bull; ${stay.nights}N${discountNote}`
        : `${escapeHtml(stay.room_type)} &bull; Open stay${discountNote}`;

      const dateRangeHtml = stay.check_out
        ? `${escapeHtml(formatShortDate(stay.check_in))} &rarr; ${escapeHtml(formatShortDate(stay.check_out))}`
        : `${escapeHtml(formatShortDate(stay.check_in))} &rarr; <span class="open-stay-tag">At checkout</span>`;

      return `
        <tr>
          <td class="col-booking"><span class="booking-chip">${escapeHtml(stay.booking_id)}</span></td>
          <td class="col-guest">
            <div class="guest-cell">
              <span class="guest-avatar ${avatarClass}" aria-hidden="true">${escapeHtml(initialsOf(stay.guest))}</span>
              <div>
                <span class="guest-name">${escapeHtml(stay.guest)}</span>
                <span class="guest-sub">${staySubtitle}</span>
              </div>
            </div>
          </td>
          <td class="col-prop"><span class="prop-badge">${escapeHtml(stay.property)}</span></td>
          <td class="col-dates"><span class="date-range tabular">${dateRangeHtml}</span></td>
          <td class="col-rate num-col tabular"><span class="rate-val">${formatINR(stay.rate_paise)}</span></td>
          <td class="col-status">${statusHtml}</td>
          <td class="col-action action-col">${actionHtml}</td>
        </tr>
      `;
    })
    .join("");
}

// ---------- Check-In Form & Live Estimate ----------

async function updateCheckInEstimate() {
  const bookingIdVal = el("ci-booking-id").value.trim() || "NEW";
  el("ci-id-badge").textContent = bookingIdVal;

  const rateInput = el("ci-rate-rupees").value;
  const ratePaise = rupeesToPaise(rateInput);
  const hint = el("ci-rate-paise-hint");
  hint.textContent = ratePaise === null ? "Invalid" : `${ratePaise.toLocaleString("en-IN")} p`;

  const checkIn = el("ci-check-in").value;
  const checkOutRaw = el("ci-check-out").value.trim();
  const badge = el("ci-nights-badge");
  const isOpenCheckIn = checkOutRaw === "";

  let previewCheckOut = checkOutRaw;
  let nights = 0;

  if (isOpenCheckIn) {
    badge.textContent = "At checkout";
    badge.className = "nights-badge nights-open tabular";
    if (checkIn) {
      previewCheckOut = addDaysISO(checkIn, 1);
      nights = 1;
    }
  } else {
    nights = calcNightsClient(checkIn, checkOutRaw);
    if (nights > 0) {
      badge.textContent = `${nights} night${nights === 1 ? "" : "s"}`;
      badge.className = "nights-badge tabular";
    } else {
      badge.textContent = "Invalid";
      badge.className = "nights-badge nights-warn tabular";
    }
  }

  el("ci-estimate-title").textContent = isOpenCheckIn
    ? "Per-Night Tariff"
    : `Estimated Stay (${nights > 0 ? nights : 0}N)`;
  el("ci-est-col1-label").textContent = isOpenCheckIn ? "Net / Night" : "Room Charge";
  el("ci-est-col2-label").textContent = isOpenCheckIn ? "GST / Night" : "Total GST";
  el("ci-est-col3-label").textContent = isOpenCheckIn ? "Nightly Total" : "Est. Payable";

  const discountPct = Number.parseInt(el("ci-discount").value || "0", 10);

  if (ratePaise === null || !checkIn || !previewCheckOut || nights < 1 || Number.isNaN(discountPct)) {
    el("ci-est-taxable").textContent = "-";
    el("ci-est-gst").textContent = "-";
    el("ci-est-total").textContent = "-";
    return;
  }

  try {
    const preview = await apiJson("/api/stays/preview", {
      method: "POST",
      body: JSON.stringify({
        booking_id: bookingIdVal,
        property: el("ci-property").value || "BLR1",
        guest: el("ci-guest").value || "Guest",
        check_in: checkIn,
        check_out: previewCheckOut,
        rate_paise: ratePaise,
        discount_pct: discountPct,
        extras_paise: 0,
      }),
    });

    const pill = el("ci-gst-pill");
    pill.textContent = `${preview.room_gst_pct}% Room GST`;
    pill.className = `slab-pill tabular ${preview.room_gst_pct === 18 ? "slab-18" : "slab-5"}`;

    el("ci-est-taxable").textContent = formatINR(preview.room_taxable_paise);
    el("ci-est-gst").textContent = formatINR(preview.room_gst_paise);
    el("ci-est-total").textContent = formatINR(preview.total_paise);
  } catch {
    el("ci-est-total").textContent = "-";
  }
}

async function handleCheckInSubmit(event) {
  event.preventDefault();
  const errorBox = el("checkin-error");
  errorBox.hidden = true;

  const ratePaise = rupeesToPaise(el("ci-rate-rupees").value);
  if (ratePaise === null) {
    errorBox.textContent = "Enter a valid nightly rate in rupees (up to 2 decimals).";
    errorBox.hidden = false;
    return;
  }

  const checkOutVal = el("ci-check-out").value.trim();
  const payload = {
    booking_id: el("ci-booking-id").value.trim(),
    property: el("ci-property").value.trim(),
    guest: el("ci-guest").value.trim(),
    room_type: el("ci-room-type").value,
    check_in: el("ci-check-in").value,
    check_out: checkOutVal === "" ? null : checkOutVal,
    rate_paise: ratePaise,
    discount_pct: el("ci-discount").value === "" ? 0 : el("ci-discount").value.trim(),
    extras_paise: 0,
  };

  try {
    const stay = await apiJson("/api/checkins", {
      method: "POST",
      body: JSON.stringify(payload),
    });

    el("ci-guest").value = "";
    el("ci-check-out").value = "";
    el("ci-discount").value = "0";
    state.statusFilter = "checked_in";
    syncStatusTabs();
    await refreshStays(true);
    await updateCheckInEstimate();
    showToast(`Checked in ${stay.guest} (${stay.booking_id} at ${stay.property})`);
  } catch (err) {
    errorBox.textContent = err.message;
    errorBox.hidden = false;
  }
}

// ---------- Checkout Modal & Live Tax Preview ----------

function resetCheckoutPreviewNumbers() {
  el("co-prev-nights").textContent = "0";
  el("co-prev-room").textContent = formatINR(0);
  el("co-prev-gst-pct").textContent = "5";
  el("co-prev-room-gst").textContent = formatINR(0);
  el("co-prev-extras").textContent = formatINR(0);
  el("co-prev-extras-gst").textContent = formatINR(0);
  el("co-prev-roundoff").textContent = formatINR(0);
  el("co-prev-total").textContent = formatINR(0);
}

function openCheckoutModal(bookingId) {
  const stay = state.stays.find((s) => s.booking_id === bookingId);
  if (!stay) return;

  state.activeCheckoutStay = stay;
  el("checkout-error").hidden = true;
  el("co-booking-meta").textContent = `${stay.booking_id} \u2022 ${stay.property} \u2022 ${stay.room_type}`;
  el("co-guest-name").textContent = stay.guest;
  el("co-check-in").textContent = formatReadableDate(stay.check_in);
  el("co-rate").textContent = `${formatINR(stay.rate_paise)}/night`;

  const today = localISODate(0);
  let defaultCheckOut = stay.check_out || "";
  if (!defaultCheckOut && today > stay.check_in) {
    defaultCheckOut = today;
  }

  el("co-check-out").value = defaultCheckOut;
  el("co-discount").value = String(stay.discount_pct);
  el("co-extras-rupees").value = paiseToDecimalInput(stay.extras_paise);

  el("checkout-modal").hidden = false;
  updateCheckoutPreview();
  if (!defaultCheckOut) {
    el("co-check-out").focus();
  } else {
    el("co-extras-rupees").focus();
  }
}

async function updateCheckoutPreview() {
  const stay = state.activeCheckoutStay;
  if (!stay) return;

  const errorBox = el("checkout-error");
  const datePrompt = el("co-date-prompt");
  const checkOutVal = el("co-check-out").value.trim();

  if (!checkOutVal) {
    errorBox.hidden = true;
    datePrompt.textContent = `Select a check-out date after ${stay.check_in} to calculate the final bill.`;
    datePrompt.hidden = false;
    resetCheckoutPreviewNumbers();
    return;
  }
  datePrompt.hidden = true;

  const extrasPaise = rupeesToPaise(el("co-extras-rupees").value);
  if (extrasPaise === null) {
    errorBox.textContent = "Extras amount must be a valid rupee value (up to 2 decimals).";
    errorBox.hidden = false;
    return;
  }

  try {
    const preview = await apiJson("/api/stays/preview", {
      method: "POST",
      body: JSON.stringify({
        booking_id: stay.booking_id,
        property: stay.property,
        guest: stay.guest,
        check_in: stay.check_in,
        check_out: checkOutVal,
        rate_paise: stay.rate_paise,
        discount_pct: el("co-discount").value === "" ? 0 : el("co-discount").value.trim(),
        extras_paise: extrasPaise,
      }),
    });

    errorBox.hidden = true;
    el("co-prev-nights").textContent = String(preview.nights);
    el("co-prev-room").textContent = formatINR(preview.room_taxable_paise);
    el("co-prev-gst-pct").textContent = String(preview.room_gst_pct);
    el("co-prev-room-gst").textContent = formatINR(preview.room_gst_paise);
    el("co-prev-extras").textContent = formatINR(preview.extras_paise);
    el("co-prev-extras-gst").textContent = formatINR(preview.extras_gst_paise);
    el("co-prev-roundoff").textContent = formatINR(preview.round_off_paise, true);
    el("co-prev-total").textContent = formatINR(preview.total_paise);
  } catch (err) {
    errorBox.textContent = err.message;
    errorBox.hidden = false;
    resetCheckoutPreviewNumbers();
  }
}

async function handleCheckoutSubmit(event) {
  event.preventDefault();
  const stay = state.activeCheckoutStay;
  if (!stay) return;

  const errorBox = el("checkout-error");
  errorBox.hidden = true;

  const checkOutVal = el("co-check-out").value.trim();
  if (!checkOutVal) {
    errorBox.textContent = "Please select the guest's check-out date.";
    errorBox.hidden = false;
    el("co-check-out").focus();
    return;
  }

  const extrasPaise = rupeesToPaise(el("co-extras-rupees").value);
  if (extrasPaise === null) {
    errorBox.textContent = "Extras amount must be a valid rupee value (up to 2 decimals).";
    errorBox.hidden = false;
    return;
  }

  try {
    const settledStay = await apiJson(
      `/api/stays/${encodeURIComponent(stay.booking_id)}/checkout`,
      {
        method: "POST",
        body: JSON.stringify({
          check_out: checkOutVal,
          discount_pct: el("co-discount").value === "" ? 0 : el("co-discount").value.trim(),
          extras_paise: extrasPaise,
        }),
      }
    );

    closeModal("checkout-modal");
    await refreshStays(false);
    openInvoiceModal(settledStay);
    showToast(`Checked out ${settledStay.guest} \u2014 Bill ready to print`);
  } catch (err) {
    errorBox.textContent = err.message;
    errorBox.hidden = false;
  }
}

// ---------- Printable Tax Invoice Modal ----------

const ONES = [
  "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
  "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
  "Seventeen", "Eighteen", "Nineteen",
];
const TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"];

function twoDigitsToWords(n) {
  if (n < 20) return ONES[n];
  const t = Math.trunc(n / 10);
  const o = n % 10;
  return o ? `${TENS[t]}-${ONES[o]}` : TENS[t];
}

function rupeesToWords(totalPaise) {
  let n = Math.trunc((Number(totalPaise) || 0) / 100);
  if (n <= 0) return "Zero Rupees Only";

  const parts = [];
  const crore = Math.trunc(n / 10000000);
  n %= 10000000;
  const lakh = Math.trunc(n / 100000);
  n %= 100000;
  const thousand = Math.trunc(n / 1000);
  n %= 1000;
  const hundred = Math.trunc(n / 100);
  const rem = n % 100;

  if (crore) parts.push(`${twoDigitsToWords(crore)} Crore`);
  if (lakh) parts.push(`${twoDigitsToWords(lakh)} Lakh`);
  if (thousand) parts.push(`${twoDigitsToWords(thousand)} Thousand`);
  if (hundred) parts.push(`${ONES[hundred]} Hundred`);
  if (rem) parts.push(twoDigitsToWords(rem));

  return `Rupees ${parts.join(" ")} Only`;
}

function formatReadableDate(isoDate) {
  if (!isoDate) return "-";
  const dt = new Date(`${isoDate}T00:00:00Z`);
  if (Number.isNaN(dt.getTime())) return isoDate;
  return dt.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

function formatLocalTimestamp(isoStr) {
  if (!isoStr) return formatReadableDate(localISODate(0));
  const dt = new Date(isoStr);
  if (Number.isNaN(dt.getTime())) return isoStr;
  return dt.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  });
}

function openInvoiceModal(stay) {
  const b = stay.bill;
  if (!b) return;

  const taxableSum = b.room_taxable_paise + b.extras_paise;
  const gstSum = b.room_gst_paise + b.extras_gst_paise;
  const subtotal = taxableSum + gstSum;

  el("inv-property-top").textContent = b.property;
  el("inv-booking-id").textContent = b.booking_id;
  el("inv-settled-at").textContent = formatLocalTimestamp(stay.checked_out_at);

  el("inv-guest").textContent = b.guest;
  el("inv-room-info").textContent = `${b.property} \u2022 ${stay.room_type}`;
  el("inv-check-in").textContent = formatReadableDate(stay.check_in);
  el("inv-check-out").textContent = formatReadableDate(stay.check_out);
  el("inv-duration-sub").textContent = `${b.nights} night${b.nights === 1 ? "" : "s"}`;

  const discSuffix = stay.discount_pct > 0 ? ` (${stay.discount_pct}% disc.)` : "";
  el("inv-room-detail").textContent =
    `${b.nights} night${b.nights === 1 ? "" : "s"} \u00D7 ${formatINR(stay.rate_paise)}${discSuffix}`;

  el("inv-room-charge").textContent = formatINR(b.room_taxable_paise);
  el("inv-room-gst-pct").textContent = String(b.room_gst_pct);
  el("inv-room-gst").textContent = formatINR(b.room_gst_paise);
  el("inv-extras").textContent = formatINR(b.extras_paise);
  el("inv-extras-gst").textContent = formatINR(b.extras_gst_paise);

  el("inv-amount-words").textContent = rupeesToWords(b.total_paise);
  el("inv-taxable-sum").textContent = formatINR(taxableSum);
  el("inv-gst-sum").textContent = formatINR(gstSum);
  el("inv-paise-audit").textContent = `${b.total_paise.toLocaleString("en-IN")} paise`;

  el("inv-subtotal").textContent = formatINR(subtotal);
  el("inv-roundoff").textContent = formatINR(b.round_off_paise, true);
  el("inv-total").textContent = formatINR(b.total_paise);

  el("invoice-modal").hidden = false;
}

async function openInvoiceById(bookingId) {
  try {
    const stay = await apiJson(`/api/stays/${encodeURIComponent(bookingId)}/bill`);
    openInvoiceModal(stay);
  } catch (err) {
    showToast(err.message);
  }
}

function closeModal(modalId) {
  el(modalId).hidden = true;
  if (modalId === "checkout-modal") {
    state.activeCheckoutStay = null;
  }
}

function syncStatusTabs() {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    const active = btn.dataset.status === state.statusFilter;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
  });
}

// ---------- Event Wiring ----------

function bindEvents() {
  el("checkin-form").addEventListener("submit", handleCheckInSubmit);

  el("ci-room-picker").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-room]");
    if (!btn) return;
    el("ci-room-type").value = btn.dataset.room;
    el("ci-room-picker").querySelectorAll(".seg-btn").forEach((b) => {
      b.classList.toggle("active", b === btn);
    });
  });

  ["ci-booking-id", "ci-rate-rupees", "ci-check-in", "ci-check-out", "ci-discount"].forEach(
    (id) => el(id).addEventListener("input", updateCheckInEstimate)
  );

  el("checkout-form").addEventListener("submit", handleCheckoutSubmit);
  ["co-check-out", "co-discount", "co-extras-rupees"].forEach((id) =>
    el(id).addEventListener("input", updateCheckoutPreview)
  );

  let searchTimer = null;
  el("search-input").addEventListener("input", (e) => {
    state.searchQuery = e.target.value;
    const hasQuery = state.searchQuery !== "";
    el("search-clear").hidden = !hasQuery;
    el("search-kbd").hidden = hasQuery;
    if (searchTimer) clearTimeout(searchTimer);
    searchTimer = setTimeout(() => refreshStays(false), 120);
  });

  el("search-clear").addEventListener("click", () => {
    el("search-input").value = "";
    state.searchQuery = "";
    el("search-clear").hidden = true;
    el("search-kbd").hidden = false;
    refreshStays(false);
    el("search-input").focus();
  });

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.statusFilter = btn.dataset.status;
      syncStatusTabs();
      refreshStays(false);
    });
  });

  el("property-filter-pills").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-prop]");
    if (!btn) return;
    state.propertyFilter = btn.dataset.prop;
    refreshStays(false);
  });

  el("stays-tbody").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-action]");
    if (!btn) return;
    const { action, id } = btn.dataset;
    if (action === "checkout") {
      openCheckoutModal(id);
    } else if (action === "print") {
      openInvoiceById(id);
    }
  });

  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
  });

  ["checkout-modal", "invoice-modal"].forEach((modalId) => {
    el(modalId).addEventListener("click", (e) => {
      if (e.target.id === modalId) closeModal(modalId);
    });
  });

  el("print-invoice-btn").addEventListener("click", () => {
    window.print();
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && document.activeElement.tagName !== "INPUT" && document.activeElement.tagName !== "SELECT") {
      e.preventDefault();
      el("search-input").focus();
    } else if (e.key === "Escape") {
      closeModal("checkout-modal");
      closeModal("invoice-modal");
    }
  });
}

async function init() {
  el("topbar-today").textContent = formatReadableDate(localISODate(0));
  el("ci-check-in").value = localISODate(0);
  el("ci-check-out").value = "";
  bindEvents();
  await refreshStays(true);
  await updateCheckInEstimate();
}

init().catch((err) => {
  showToast(`Startup error: ${err.message}`);
});
