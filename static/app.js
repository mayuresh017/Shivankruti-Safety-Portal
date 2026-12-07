document.addEventListener("DOMContentLoaded", () => {
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ---- Theme toggle (light / dark) ----
  const themeBtn = document.getElementById("themeBtn");
  if (themeBtn) {
    const icon = themeBtn.querySelector("i");
    const sync = () => {
      const dark = document.documentElement.getAttribute("data-theme") === "dark";
      icon.className = dark ? "bi bi-sun-fill" : "bi bi-moon-stars-fill";
    };
    sync();
    themeBtn.addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try { localStorage.setItem("theme", next); } catch (e) {}
      sync();
    });
  }

  // ---- Live clock + greeting ----
  const clock = document.getElementById("clock");
  const greeting = document.getElementById("greeting");
  if (greeting) {
    const h = new Date().getHours();
    greeting.textContent = h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  }
  if (clock) {
    const tick = () => {
      const d = new Date();
      clock.textContent = d.toLocaleDateString("en-IN", { weekday: "short", day: "2-digit", month: "short" }) +
        " · " + d.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    };
    tick(); setInterval(tick, 1000);
  }

  // ---- Count-up numbers ----
  document.querySelectorAll("[data-count]").forEach(el => {
    const target = parseInt(el.dataset.count, 10);
    if (isNaN(target) || reduce) return;
    const dur = 1200, start = performance.now();
    const step = now => {
      const p = Math.min((now - start) / dur, 1);
      el.textContent = Math.round(target * (1 - Math.pow(1 - p, 3))).toLocaleString("en-IN");
      if (p < 1) requestAnimationFrame(step);
    };
    el.textContent = "0";
    requestAnimationFrame(step);
  });

  // ---- Animated stock bars ----
  const bars = document.querySelectorAll(".stock-bar span[data-qty]");
  if (bars.length) {
    const max = Math.max(1, ...Array.from(bars).map(b => +b.dataset.qty));
    setTimeout(() => bars.forEach(b => {
      const q = +b.dataset.qty;
      b.style.width = (q === 0 ? 4 : Math.max(6, (q / max) * 100)) + "%";
      if (q === 0) b.classList.add("zero"); else if (q <= 5) b.classList.add("low");
    }), 150);
  }

  // ---- Donut chart on dashboard ----
  const dw = document.getElementById("donutWrap");
  if (dw) {
    const names = JSON.parse(dw.dataset.items), qty = JSON.parse(dw.dataset.qty);
    const total = qty.reduce((a, b) => a + b, 0);
    const colors = ["#ff8a1f", "#14b8a6", "#3b82f6", "#a855f7", "#ef4444", "#eab308", "#22c55e", "#ec4899"];
    const svg = document.getElementById("donutSvg"), legend = document.getElementById("donutLegend");
    const r = 46, C = 2 * Math.PI * r;
    const track = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    track.setAttribute("cx", 60); track.setAttribute("cy", 60); track.setAttribute("r", r);
    track.setAttribute("stroke", "currentColor"); track.setAttribute("opacity", ".1");
    svg.appendChild(track);
    let offset = 0;
    names.forEach((n, i) => {
      const color = colors[i % colors.length];
      const frac = total ? qty[i] / total : 0;
      if (frac > 0) {
        const c = document.createElementNS("http://www.w3.org/2000/svg", "circle");
        c.setAttribute("cx", 60); c.setAttribute("cy", 60); c.setAttribute("r", r);
        c.setAttribute("stroke", color);
        c.setAttribute("stroke-dasharray", "0 " + C);
        c.setAttribute("stroke-dashoffset", -offset * C);
        svg.appendChild(c);
        setTimeout(() => c.setAttribute("stroke-dasharray", Math.max(frac * C - 2, 0) + " " + C), 200 + i * 120);
        offset += frac;
      }
      const pct = total ? Math.round(frac * 100) : 0;
      const row = document.createElement("div");
      row.innerHTML = '<i style="background:' + color + '"></i><span></span>';
      row.querySelector("span").textContent = n + " — " + qty[i] + " (" + pct + "%)";
      legend.appendChild(row);
    });
  }

  // ---- Login: show / hide password ----
  const pwT = document.getElementById("pwToggle"), pwI = document.getElementById("pwInput");
  if (pwT && pwI) pwT.addEventListener("click", () => {
    const show = pwI.type === "password";
    pwI.type = show ? "text" : "password";
    pwT.querySelector("i").className = show ? "bi bi-eye-slash" : "bi bi-eye";
  });

  // ---- Live table filtering as you type ----
  document.querySelectorAll("[data-live-search]").forEach(input => {
    const panel = input.closest(".panel-card");
    const rows = panel ? panel.querySelectorAll("tbody tr") : [];
    input.addEventListener("input", () => {
      const q = input.value.toLowerCase().trim();
      rows.forEach(tr => {
        if (tr.querySelector(".empty-state")) return;
        tr.style.display = tr.textContent.toLowerCase().includes(q) ? "" : "none";
      });
    });
  });

  // ---- Button ripple ----
  document.addEventListener("click", e => {
    const btn = e.target.closest(".btn");
    if (!btn || reduce) return;
    const rect = btn.getBoundingClientRect(), size = Math.max(rect.width, rect.height);
    const s = document.createElement("span");
    s.className = "ripple";
    s.style.cssText = "width:" + size + "px;height:" + size + "px;left:" + (e.clientX - rect.left - size / 2) +
      "px;top:" + (e.clientY - rect.top - size / 2) + "px";
    btn.appendChild(s);
    setTimeout(() => s.remove(), 600);
  });

  // ---- Auto-dismiss flash messages ----
  document.querySelectorAll(".flash-wrap .alert").forEach(a => {
    setTimeout(() => { try { bootstrap.Alert.getOrCreateInstance(a).close(); } catch (e) {} }, 6000);
  });

  // ---- Stagger table rows on load ----
  document.querySelectorAll(".panel-card tbody tr:not(.row-in)").forEach((tr, i) => {
    if (i > 30 || tr.querySelector(".empty-state")) return;
    tr.classList.add("row-in");
    tr.style.animationDelay = (i * 0.04) + "s";
  });

  // ---- Issue Safety Kit: pick several items at once ----
  const picker = document.getElementById("itemPicker");
  if (picker) {
    const counter = document.getElementById("selectedCount");
    const issueBtn = document.getElementById("issueBtn");
    const hasEmployees = issueBtn && !issueBtn.hasAttribute("disabled");
    const refresh = () => {
      let n = 0;
      picker.querySelectorAll(".item-row").forEach(row => {
        const box = row.querySelector('input[type="checkbox"]');
        const on = box.checked;
        row.classList.toggle("selected", on);
        row.querySelectorAll(".item-fields input").forEach(inp => { inp.disabled = !on; });
        if (on) n++;
      });
      if (counter.textContent !== String(n)) {
        counter.textContent = n;
        counter.classList.add("bump"); setTimeout(() => counter.classList.remove("bump"), 200);
      }
      if (issueBtn && hasEmployees) issueBtn.disabled = n === 0;
    };
    picker.addEventListener("change", refresh);
    picker.querySelectorAll(".item-row").forEach(row => {
      row.addEventListener("click", e => {
        if (e.target.closest(".item-fields") || e.target.closest("label")) return;
        const box = row.querySelector('input[type="checkbox"]');
        if (!box.disabled) { box.checked = !box.checked; refresh(); }
      });
    });
    refresh();
  }

  // ---- Stock Management: item dropdown with "add new item" ----
  const choice = document.getElementById("itemChoice");
  if (choice) {
    const wrap = document.getElementById("newItemWrap");
    const newName = document.getElementById("newItemName");
    const unit = document.getElementById("unitSelect");
    choice.addEventListener("change", () => {
      const isNew = choice.value === "__new__";
      wrap.classList.toggle("d-none", !isNew);
      newName.required = isNew;
      if (isNew) { newName.focus(); return; }
      const opt = choice.options[choice.selectedIndex];
      if (opt && opt.dataset.unit) unit.value = opt.dataset.unit;
    });
  }
});
