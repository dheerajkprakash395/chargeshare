/* ChargeShare front-end helpers: confirms, forms, maps, booking cost estimate. */
(function () {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  function readJson(id) {
    const el = document.getElementById(id);
    if (!el) return null;
    try { return JSON.parse(el.textContent); } catch (err) { return null; }
  }

  function pad2(n) { return String(n).padStart(2, "0"); }

  function formatNumber(value) {
    const num = Number(value);
    return Number.isFinite(num) ? num.toLocaleString("en-IN", { maximumFractionDigits: 2 }) : String(value);
  }

  function inr(value) {
    return "₹" + Number(value || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function toMinutes(value) {
    if (!value || value.indexOf(":") === -1) return null;
    const parts = value.split(":");
    const h = Number(parts[0]);
    const m = Number(parts[1]);
    if (!Number.isFinite(h) || !Number.isFinite(m)) return null;
    return h * 60 + m;
  }

  function minutesLabel(mins) {
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    if (h && m) return `${h}h ${m}m`;
    if (h) return `${h} hour${h === 1 ? "" : "s"}`;
    return `${m} min`;
  }

  /* ---------------------------------------------------------------- Confirm */
  document.addEventListener("submit", function (event) {
    const form = event.target;
    if (form && form.matches && form.matches("form[data-confirm]")) {
      if (!window.confirm(form.getAttribute("data-confirm"))) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    }
  }, true);

  /* ------------------------------------------------------- Login demo fill */
  $$(".js-demo-fill").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const email = $("#loginEmail");
      const password = $("#loginPassword");
      if (email) email.value = btn.dataset.email || "";
      if (password) password.value = btn.dataset.password || "";
      const submit = btn.closest("form") ? btn.closest("form").querySelector("button[type=submit]") : $(".auth-form button[type=submit]");
      if (submit) {
        submit.classList.add("pulse-once");
        submit.focus();
        setTimeout(function () { submit.classList.remove("pulse-once"); }, 700);
      }
    });
  });

  /* -------------------------------------------------------- Password eyes */
  $$(".toggle-password").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const input = document.getElementById(btn.dataset.target);
      if (!input) return;
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      const icon = btn.querySelector("i");
      if (icon) icon.className = show ? "bi bi-eye-slash" : "bi bi-eye";
    });
  });

  /* ---------------------------------------------------------- Leaflet bits */
  function chargerPin(pick) {
    return L.divIcon({
      className: "cs-pin-wrap",
      html: '<div class="cs-pin' + (pick ? " cs-pin-pick" : "") + '"><i class="bi bi-lightning-charge-fill"></i></div>',
      iconSize: [34, 34],
      iconAnchor: [17, 34],
      popupAnchor: [0, -30]
    });
  }

  function addTiles(map) {
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    }).addTo(map);
  }

  function buildPopup(point) {
    const wrap = document.createElement("div");
    const title = document.createElement("div");
    title.className = "popup-title";
    title.textContent = point.title;
    wrap.appendChild(title);

    const meta = document.createElement("div");
    meta.className = "popup-meta";
    let text = "₹" + formatNumber(point.price_per_kwh) + "/kWh · " + formatNumber(point.power_kw) + " kW " + point.connector_type;
    if (point.distance !== null && point.distance !== undefined) {
      text += " · " + Number(point.distance).toFixed(1) + " km away";
    }
    meta.textContent = text;
    wrap.appendChild(meta);

    if (point.rating) {
      const rating = document.createElement("div");
      rating.className = "popup-meta";
      rating.textContent = "★ " + Number(point.rating).toFixed(1) + " (" + point.rating_count + " review" + (point.rating_count === 1 ? "" : "s") + ")";
      wrap.appendChild(rating);
    }

    const link = document.createElement("a");
    link.className = "popup-link";
    link.href = point.url;
    link.innerHTML = 'View &amp; book <i class="bi bi-arrow-right"></i>';
    wrap.appendChild(link);
    return wrap;
  }

  /* ----------------------------------------------------------- Search map */
  function initSearchMap() {
    const el = $("#searchMap");
    if (!el || !window.L) return;
    const data = readJson("search-data");
    if (!data) return;

    const map = L.map(el, { scrollWheelZoom: false }).setView(data.center || [9.998, 76.28], 12);
    addTiles(map);

    const bounds = [];
    (data.points || []).forEach(function (point) {
      const marker = L.marker([point.lat, point.lng], { icon: chargerPin(false) }).addTo(map);
      marker.bindPopup(buildPopup(point));
      bounds.push([point.lat, point.lng]);
    });

    if (data.hasCoords && data.center) {
      L.circleMarker(data.center, {
        radius: 8, color: "#5cc8ff", weight: 2, fillColor: "#5cc8ff", fillOpacity: 0.85
      }).addTo(map).bindPopup("Your approximate location");
    }

    if (bounds.length) {
      map.fitBounds(bounds, { padding: [36, 36], maxZoom: 14 });
    }
  }

  /* ----------------------------------------------------------- Detail map */
  function initDetailMap() {
    const el = $("#detailMap");
    if (!el || !window.L) return;
    const data = readJson("detail-data");
    if (!data || !data.point) return;

    const point = data.point;
    const map = L.map(el, { scrollWheelZoom: false }).setView([point.lat, point.lng], 15);
    addTiles(map);
    L.marker([point.lat, point.lng], { icon: chargerPin(false) }).addTo(map).bindPopup(buildPopup(point)).openPopup();
  }

  /* ------------------------------------------------------------ Picker map */
  function initPickerMap() {
    const el = $("#pickerMap");
    if (!el || !window.L) return;
    const data = readJson("picker-data") || {};
    const latInput = $("#lat");
    const lngInput = $("#lng");
    if (!latInput || !lngInput) return;

    let startLat = parseFloat(latInput.value);
    let startLng = parseFloat(lngInput.value);
    const hasStart = Number.isFinite(startLat) && Number.isFinite(startLng) && latInput.value !== "" && lngInput.value !== "" && !(startLat === 0 && startLng === 0);
    const center = hasStart ? [startLat, startLng] : (data.center || [9.998, 76.28]);

    const map = L.map(el, { scrollWheelZoom: false }).setView(center, hasStart ? 15 : 12);
    addTiles(map);

    let marker = null;
    function setMarker(lat, lng, pan) {
      const la = Number(lat);
      const ln = Number(lng);
      if (!Number.isFinite(la) || !Number.isFinite(ln)) return;
      latInput.value = la.toFixed(6);
      lngInput.value = ln.toFixed(6);
      if (marker) {
        marker.setLatLng([la, ln]);
      } else {
        marker = L.marker([la, ln], { icon: chargerPin(true), draggable: true }).addTo(map);
        marker.on("dragend", function (ev) {
          const ll = ev.target.getLatLng();
          setMarker(ll.lat, ll.lng, false);
        });
      }
      if (pan) map.setView([la, ln], Math.max(map.getZoom(), 15));
    }

    if (hasStart) setMarker(startLat, startLng, false);

    map.on("click", function (ev) {
      setMarker(ev.latlng.lat, ev.latlng.lng, false);
    });

    [latInput, lngInput].forEach(function (input) {
      input.addEventListener("change", function () {
        const la = parseFloat(latInput.value);
        const ln = parseFloat(lngInput.value);
        if (Number.isFinite(la) && Number.isFinite(ln)) setMarker(la, ln, true);
      });
    });

    const locateBtn = $("#pickerLocate");
    if (locateBtn) {
      locateBtn.addEventListener("click", function () {
        if (!navigator.geolocation) {
          window.alert("Geolocation is not supported by this browser. Please click the map instead.");
          return;
        }
        const original = locateBtn.innerHTML;
        locateBtn.disabled = true;
        locateBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Locating…';
        navigator.geolocation.getCurrentPosition(
          function (pos) {
            locateBtn.disabled = false;
            locateBtn.innerHTML = original;
            setMarker(pos.coords.latitude, pos.coords.longitude, true);
            map.setZoom(16);
          },
          function (err) {
            locateBtn.disabled = false;
            locateBtn.innerHTML = original;
            window.alert("Could not access your location (" + (err.message || "permission denied") + "). Please click the map to drop the pin.");
          },
          { enableHighAccuracy: true, timeout: 10000 }
        );
      });
    }

    /* Optional online place search using Nominatim (OpenStreetMap) */
    const searchBtn = $("#geoSearchBtn");
    const searchInput = $("#geoSearch");
    const hintEl = $("#geoSearchHint");

    async function geocode() {
      const query = (searchInput.value || "").trim();
      if (!query) { searchInput.focus(); return; }
      if (hintEl) hintEl.textContent = "Searching OpenStreetMap…";
      try {
        const url = "https://nominatim.openstreetmap.org/search?format=json&limit=1&q=" + encodeURIComponent(query);
        const res = await fetch(url, { headers: { Accept: "application/json" } });
        if (!res.ok) throw new Error("Search failed");
        const list = await res.json();
        if (!list.length) {
          if (hintEl) hintEl.textContent = "No match found. Try a nearby landmark or click the map directly.";
          return;
        }
        const hit = list[0];
        setMarker(parseFloat(hit.lat), parseFloat(hit.lon), true);
        map.setZoom(16);
        if (hintEl) {
          const label = hit.display_name.length > 95 ? hit.display_name.slice(0, 95) + "…" : hit.display_name;
          hintEl.textContent = "Found: " + label;
        }
      } catch (err) {
        if (hintEl) hintEl.textContent = "Could not reach OpenStreetMap search. Check your connection or click the map directly.";
      }
    }

    if (searchBtn && searchInput) {
      searchBtn.addEventListener("click", geocode);
      searchInput.addEventListener("keydown", function (event) {
        if (event.key === "Enter") { event.preventDefault(); geocode(); }
      });
    }
  }

  /* ------------------------------------------------ EV booking form + cost */
  function initBookingForm() {
    const form = $("#bookingForm");
    if (!form) return;

    const price = parseFloat(form.dataset.price) || 0;
    const power = parseFloat(form.dataset.power) || 0;
    const minFrom = form.dataset.minFrom || "00:00";
    const maxTo = form.dataset.maxTo || "23:59";
    const today = form.dataset.today || "";
    const bookedUrl = form.dataset.bookedUrl || "";

    const dateInput = $("#booking_date");
    const startInput = $("#start_time");
    const endInput = $("#end_time");
    const energyInput = $("#energy_kwh");
    const estDuration = $("#estDuration");
    const estMax = $("#estMax");
    const estCost = $("#estCost");
    const estHint = $("#estHint");
    const busyBox = $("#busySlots");

    const fromMin = toMinutes(minFrom);
    const toMin = toMinutes(maxTo);

    function defaultTimes() {
      if (startInput.value && endInput.value) return;
      const now = new Date();
      let start = Math.ceil((now.getHours() * 60 + now.getMinutes()) / 60) * 60;
      if (start < fromMin || start + 60 > toMin) start = fromMin;
      let end = Math.min(start + 60, toMin);
      if (!startInput.value) startInput.value = pad2(Math.floor(start / 60)) + ":" + pad2(start % 60);
      if (!endInput.value) endInput.value = pad2(Math.floor(end / 60)) + ":" + pad2(end % 60);
    }

    function updateEstimate() {
      const start = toMinutes(startInput.value);
      const end = toMinutes(endInput.value);
      const energy = parseFloat(energyInput.value);
      let hint = "Estimated cost = energy required × price per kWh.";
      let isError = false;

      if (start === null || end === null) {
        estDuration.textContent = "—";
        estMax.textContent = "—";
        estCost.textContent = inr(energy > 0 ? energy * price : 0);
      } else if (end <= start) {
        estDuration.textContent = "—";
        estMax.textContent = "—";
        estCost.textContent = inr(0);
        hint = "End time must be after the start time.";
        isError = true;
      } else {
        const duration = end - start;
        const maxEnergy = (duration / 60) * power;
        estDuration.textContent = minutesLabel(duration);
        estMax.textContent = maxEnergy.toFixed(1) + " kWh";
        estCost.textContent = inr(energy > 0 ? energy * price : 0);
        if (energy > 0 && energy > maxEnergy + 1e-6) {
          hint = energy + " kWh is more than this " + formatNumber(power) + " kW charger can deliver in the selected slot (max " + maxEnergy.toFixed(1) + " kWh).";
          isError = true;
        } else if (energy > 0) {
          hint = "Estimated cost = " + formatNumber(energy) + " kWh × ₹" + formatNumber(price) + " per kWh. Final settlement is simulated in test mode.";
        }
      }
      estHint.textContent = hint;
      estHint.classList.toggle("is-error", isError);
    }

    async function loadBusy() {
      if (!busyBox) return;
      if (!dateInput.value || !bookedUrl) {
        busyBox.innerHTML = '<span class="small text-muted-c">Pick a date to check existing bookings.</span>';
        return;
      }
      busyBox.innerHTML = '<span class="small text-muted-c">Checking availability…</span>';
      try {
        const res = await fetch(bookedUrl + "?date=" + encodeURIComponent(dateInput.value), { headers: { Accept: "application/json" } });
        if (!res.ok) throw new Error("Request failed");
        const data = await res.json();
        busyBox.innerHTML = "";
        if (!data.slots || data.slots.length === 0) {
          const free = document.createElement("span");
          free.className = "slot-chip free";
          free.innerHTML = '<i class="bi bi-check2-circle"></i>No bookings yet — this day is wide open';
          busyBox.appendChild(free);
        } else {
          data.slots.forEach(function (slot) {
            const chip = document.createElement("span");
            chip.className = "slot-chip";
            chip.innerHTML = '<i class="bi bi-clock-history"></i>' + slot.label;
            busyBox.appendChild(chip);
          });
        }
      } catch (err) {
        busyBox.innerHTML = '<span class="small text-muted-c">Could not load existing bookings right now — the server will still check for clashes.</span>';
      }
    }

    $$(".js-quick-date").forEach(function (btn) {
      btn.addEventListener("click", function () {
        if (!today) return;
        const d = new Date(today + "T00:00:00");
        d.setDate(d.getDate() + Number(btn.dataset.offset || 0));
        dateInput.value = d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate());
        loadBusy();
      });
    });

    $$(".js-energy-quick").forEach(function (btn) {
      btn.addEventListener("click", function () {
        energyInput.value = btn.dataset.energy || "";
        updateEstimate();
      });
    });

    startInput.addEventListener("change", function () {
      const start = toMinutes(startInput.value);
      const end = toMinutes(endInput.value);
      if (start !== null && (end === null || end <= start)) {
        const newEnd = Math.min(start + 60, toMin);
        endInput.value = pad2(Math.floor(newEnd / 60)) + ":" + pad2(newEnd % 60);
      }
      updateEstimate();
    });
    endInput.addEventListener("change", updateEstimate);
    energyInput.addEventListener("input", updateEstimate);
    dateInput.addEventListener("change", function () {
      if (!startInput.value || !endInput.value) defaultTimes();
      updateEstimate();
      loadBusy();
    });

    defaultTimes();
    updateEstimate();
    if (dateInput.value) loadBusy();
  }

  /* ------------------------------------------------------------ Pay modal */
  function initPayModal() {
    const modal = $("#payModal");
    if (!modal) return;
    const form = $("#payForm");
    modal.addEventListener("show.bs.modal", function (event) {
      const btn = event.relatedTarget;
      if (!btn) return;
      form.action = btn.dataset.action || "";
      $("#payAmount").textContent = btn.dataset.amount || "";
      $("#payBtnAmount").textContent = btn.dataset.amount || "";
      $("#payCharger").textContent = btn.dataset.charger || "";
      $("#payWhen").textContent = btn.dataset.when || "";
      const submit = $("#paySubmit");
      submit.disabled = false;
      submit.innerHTML = '<i class="bi bi-lock-fill me-1"></i>Pay <span id="payBtnAmount">' + (btn.dataset.amount || "") + "</span> (simulated)";
    });
    form.addEventListener("submit", function () {
      const submit = $("#paySubmit");
      setTimeout(function () {
        submit.disabled = true;
        submit.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Processing simulated payment…';
      }, 0);
    });
  }

  /* ----------------------------------------------------------- Rate modal */
  function initRateModal() {
    const picker = $("#starPicker");
    const modal = $("#rateModal");
    if (!picker || !modal) return;

    const starsInput = $("#rateStars");
    const starsText = $("#rateStarsText");
    const comment = $("#rateComment");
    const labels = { 1: "Poor", 2: "Fair", 3: "Good", 4: "Very good", 5: "Excellent" };

    function paint(value) {
      $$(".star-btn", picker).forEach(function (btn) {
        btn.classList.toggle("active", Number(btn.dataset.value) <= value);
      });
      if (starsText) starsText.textContent = labels[value] || "";
    }

    $$(".star-btn", picker).forEach(function (btn) {
      btn.addEventListener("click", function () {
        const value = Number(btn.dataset.value);
        starsInput.value = String(value);
        paint(value);
      });
      btn.addEventListener("mouseenter", function () { paint(Number(btn.dataset.value)); });
    });
    picker.addEventListener("mouseleave", function () { paint(Number(starsInput.value) || 5); });

    modal.addEventListener("show.bs.modal", function (event) {
      const btn = event.relatedTarget;
      if (!btn) return;
      $("#rateForm").action = btn.dataset.action || "";
      $("#rateCharger").textContent = btn.dataset.charger || "this charger";
      comment.value = "";
      starsInput.value = "5";
      paint(5);
    });
  }

  /* --------------------------------------------- Location button on search */
  function initGeoLocate() {
    const btn = $("#geoLocateBtn");
    if (!btn) return;
    btn.addEventListener("click", function () {
      if (!navigator.geolocation) {
        window.alert("Geolocation is not supported by this browser. You can still filter by city and other options.");
        return;
      }
      const original = btn.innerHTML;
      btn.disabled = true;
      btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Locating…';
      navigator.geolocation.getCurrentPosition(
        function (pos) {
          $("#filterLat").value = pos.coords.latitude.toFixed(6);
          $("#filterLng").value = pos.coords.longitude.toFixed(6);
          const radius = $("#fRadius");
          if (radius && !radius.value) radius.value = "25";
          $("#filterForm").submit();
        },
        function (err) {
          btn.disabled = false;
          btn.innerHTML = original;
          window.alert("Could not access your location (" + (err.message || "permission denied") + "). You can still filter by city instead.");
        },
        { enableHighAccuracy: false, timeout: 10000, maximumAge: 300000 }
      );
    });
  }

  /* -------------------------------------------------- Day preset checkboxes */
  function initDayPresets() {
    $$(".js-day-preset").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const days = (btn.dataset.days || "").split(",");
        $$('input[name="available_days"]').forEach(function (box) {
          box.checked = days.indexOf(box.value) !== -1;
        });
      });
    });
  }

  /* ------------------------------------------------------------ All systems */
  initSearchMap();
  initDetailMap();
  initPickerMap();
  initBookingForm();
  initPayModal();
  initRateModal();
  initGeoLocate();
  initDayPresets();
})();
