(function () {
  "use strict";

  const DATA = window.REGION_DATA || { regions: {} };
  const RED = "#923826";
  const INK = "#232c32";
  const BLUE = "#49707d";
  const OBJECT_COLORS = {
    shop: "#49707d",
    service: "#7a9a57",
    industry: "#923826",
    bank: "#b07a2d",
    atm: "#9a6aa8"
  };
  const STATUS_TEXT = {
    ready: "готово",
    partial: "частично",
    unavailable: "недоступно",
    failed: "ошибка",
    missing: "нет данных"
  };

  let map = null;
  let renderer = null;
  let layerGroups = {};
  let currentSlug = null;
  const charts = {};
  const THEME_KEY = "region-site-theme";

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function fmt(value, digits) {
    if (value == null || value === "") return "—";
    const numeric = Number(value);
    if (!Number.isFinite(numeric)) return "—";
    return new Intl.NumberFormat("ru-RU", {
      minimumFractionDigits: 0,
      maximumFractionDigits: digits == null ? 0 : digits
    }).format(numeric);
  }

  function destroyChart(id) {
    if (charts[id]) {
      charts[id].destroy();
      delete charts[id];
    }
  }

  function baseOptions() {
    const style = getComputedStyle(document.body);
    const tick = style.getPropertyValue("--muted").trim() || "#5a666e";
    const grid = style.getPropertyValue("--line").trim() || "#eceff1";
    return {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { display: false }, ticks: { color: tick, maxTicksLimit: 7, font: { size: 10 } } },
        y: { grid: { color: grid }, ticks: { color: tick, font: { size: 10 } } }
      }
    };
  }

  function lineChart(id, noteId, series, color) {
    destroyChart(id);
    const canvas = document.getElementById(id);
    const note = document.getElementById(noteId);
    if (!series || !series.values || !series.values.length) {
      canvas.style.display = "none";
      note.textContent = "Нет сохранённых наблюдений для этого региона.";
      return;
    }
    canvas.style.display = "";
    const last = series.values[series.values.length - 1];
    note.textContent = `Последнее значение: ${fmt(last, 2)} ${series.unit || ""}`.trim();
    const options = baseOptions();
    charts[id] = new Chart(canvas, {
      type: "line",
      data: {
        labels: series.labels,
        datasets: [{
          data: series.values,
          borderColor: color,
          backgroundColor: color + "18",
          borderWidth: 2,
          pointRadius: 0,
          pointHoverRadius: 4,
          tension: 0.25,
          fill: true
        }]
      },
      options: options
    });
  }

  function barChart(id, noteId, items, color, noteText) {
    destroyChart(id);
    const canvas = document.getElementById(id);
    const note = document.getElementById(noteId);
    if (!items || !items.length || !items.some(function (item) { return Number(item.value) > 0; })) {
      canvas.style.display = "none";
      note.textContent = "Нет данных для этого разреза.";
      return;
    }
    canvas.style.display = "";
    note.textContent = noteText || "";
    const options = baseOptions();
    options.indexAxis = "y";
    options.scales.x.ticks.callback = function (value) { return fmt(value, 0); };
    charts[id] = new Chart(canvas, {
      type: "bar",
      data: {
        labels: items.map(function (item) {
          const name = String(item.name || "");
          return name.length > 30 ? name.slice(0, 29) + "…" : name;
        }),
        datasets: [{
          data: items.map(function (item) { return item.value; }),
          backgroundColor: items.map(function (_, i) { return i < 3 ? color : color + "99"; })
        }]
      },
      options: options
    });
  }

  function sectorsChart(region) {
    destroyChart("chart-sectors");
    const note = document.getElementById("note-sectors");
    const canvas = document.getElementById("chart-sectors");
    const grp = region.sectors && region.sectors.grp_pct;
    const employment = region.sectors && region.sectors.employment_pct;
    if (!grp || !employment) {
      canvas.style.display = "none";
      note.textContent = "Нет данных по структуре экономики.";
      return;
    }
    canvas.style.display = "";
    note.textContent = "Секторы посчитаны по видам деятельности из сборника Росстата.";
    const options = baseOptions();
    options.indexAxis = "y";
    options.scales.x.stacked = true;
    options.scales.x.max = 100;
    options.scales.y.stacked = true;
    options.scales.x.ticks.callback = function (value) { return value + "%"; };
    charts["chart-sectors"] = new Chart(canvas, {
      type: "bar",
      data: {
        labels: ["ВРП", "Занятость"],
        datasets: [
          { label: "Первичный", data: [grp.primary, employment.primary], backgroundColor: BLUE },
          { label: "Вторичный", data: [grp.secondary, employment.secondary], backgroundColor: "#8d979d" },
          { label: "Третичный", data: [grp.tertiary, employment.tertiary], backgroundColor: RED }
        ]
      },
      options: options
    });
  }

  function spheresChart(region) {
    destroyChart("chart-spheres");
    const note = document.getElementById("note-spheres");
    const canvas = document.getElementById("chart-spheres");
    if (!region.spheres || !region.spheres.length) {
      canvas.style.display = "none";
      note.textContent = "Нет сводки по сферам деятельности.";
      return;
    }
    canvas.style.display = "";
    note.textContent = "Медиана зарплаты указана только по объявлениям с положительной зарплатой «от».";
    const options = baseOptions();
    options.indexAxis = "y";
    options.scales.x.ticks.callback = function (value) { return fmt(value, 0); };
    charts["chart-spheres"] = new Chart(canvas, {
      type: "bar",
      data: {
        labels: region.spheres.map(function (item) {
          const name = item.name || "";
          return name.length > 34 ? name.slice(0, 33) + "…" : name;
        }),
        datasets: [{
          data: region.spheres.map(function (item) { return item.vacancies; }),
          backgroundColor: region.spheres.map(function (_, i) { return i < 3 ? RED : BLUE; })
        }]
      },
      options: options
    });
  }

  function renderKpis(region) {
    const grid = document.getElementById("kpi-grid");
    grid.innerHTML = region.kpis.map(function (item) {
      const digits = item.digits != null ? item.digits : (Number(item.value) % 1 ? 1 : 0);
      return `<article class="kpi"><span class="kpi-value">${esc(fmt(item.value, digits))}` +
        (item.unit ? ` <small class="kpi-unit">${esc(item.unit)}</small>` : "") +
        `</span><span class="kpi-label">${esc(item.label)}</span></article>`;
    }).join("");
    document.getElementById("kpi-note").textContent = region.built
      ? "Карточка региона собрана " + region.built
      : "Показатели по подготовленным таблицам региона";
  }

  function renderSources(region) {
    const body = document.querySelector("#sources-table tbody");
    body.innerHTML = region.sources.map(function (source) {
      const pill = STATUS_TEXT[source.status] || source.status || "—";
      const status = esc(source.status || "missing");
      const date = source.date ? esc(source.date) : "—";
      const rows = source.rows != null ? fmt(source.rows, 0) : "—";
      const title = source.reason ? esc(source.reason) : "";
      return `<tr><td>${esc(source.label)}</td>` +
        `<td><span class="pill ${status}" title="${title}">${esc(pill)}</span></td>` +
        `<td>${date}</td><td>${rows}</td></tr>`;
    }).join("");
  }

  function salaryLabel(vacancy) {
    const from = vacancy.salary_from;
    const to = vacancy.salary_to;
    if (from != null && to != null) return `от ${fmt(from)} до ${fmt(to)} ₽`;
    if (from != null) return `от ${fmt(from)} ₽`;
    if (to != null) return `до ${fmt(to)} ₽`;
    return "зарплата не указана";
  }

  function objectPopup(item) {
    const name = item.name || item.category_label;
    const parts = [`<b>${esc(name)}</b>`, esc(item.category_label)];
    if (item.brand && item.brand !== name) parts.push("сеть: " + esc(item.brand));
    if (item.settlement) parts.push("населённый пункт: " + esc(item.settlement));
    return parts.join("<br>");
  }

  function vacancyPopup(item) {
    const parts = [`<b>${esc(item.job || "Вакансия")}</b>`];
    if (item.company) parts.push(esc(item.company));
    parts.push(esc(salaryLabel(item)));
    if (item.category) parts.push(esc(item.category));
    if (item.date) parts.push("от " + esc(item.date));
    return parts.join("<br>");
  }

  function addCircleGroup(group, points, options, popup) {
    points.forEach(function (item) {
      const marker = L.circleMarker([item.lat, item.lon], Object.assign({ renderer: renderer }, options));
      marker.bindPopup(popup(item), { maxWidth: 320 });
      group.addLayer(marker);
    });
    group.addTo(map);
  }

  function buildFilters(definitions) {
    const container = document.getElementById("layer-filters");
    container.innerHTML = definitions.map(function (item) {
      const swatch = item.color
        ? `<span class="swatch" style="background:${esc(item.color)}"></span>`
        : '<span class="swatch" style="background:#d9dce0"></span>';
      const count = item.count == null ? "" : `<span class="count">${fmt(item.count)}</span>`;
      return `<button type="button" class="layer-toggle active" data-layer="${esc(item.id)}" aria-pressed="true">` +
        swatch + `<span>${esc(item.label)}</span>${count}</button>`;
    }).join("");
    container.querySelectorAll("button").forEach(function (button) {
      button.addEventListener("click", function () {
        const active = button.classList.toggle("active");
        button.setAttribute("aria-pressed", String(active));
        const group = layerGroups[button.dataset.layer];
        if (!group) return;
        if (active) map.addLayer(group);
        else map.removeLayer(group);
      });
    });

    document.getElementById("show-all").onclick = function () {
      container.querySelectorAll("button").forEach(function (button) {
        button.classList.add("active");
        button.setAttribute("aria-pressed", "true");
        if (layerGroups[button.dataset.layer]) map.addLayer(layerGroups[button.dataset.layer]);
      });
    };
    document.getElementById("hide-all").onclick = function () {
      container.querySelectorAll("button").forEach(function (button) {
        button.classList.remove("active");
        button.setAttribute("aria-pressed", "false");
        if (layerGroups[button.dataset.layer]) map.removeLayer(layerGroups[button.dataset.layer]);
      });
    };
    document.getElementById("legend-list").innerHTML = definitions
      .filter(function (item) { return item.color; })
      .map(function (item) {
        return `<li><span class="swatch" style="display:inline-block;background:${esc(item.color)};margin-right:6px"></span>` +
          esc(item.label) + "</li>";
      }).join("");
  }

  function renderMap(region, allMode) {
    if (map) {
      map.remove();
      map = null;
    }
    layerGroups = {};
    renderer = L.canvas();
    map = L.map("map", { preferCanvas: true, zoomControl: true, attributionControl: false }).setView([55, 45], 5);
    // Зеркало тайлов OpenStreetMap. Видимая атрибуция — только автор данных OpenStreetMap.
    L.tileLayer("https://tile.openstreetmap.de/{z}/{x}/{y}.png", { maxZoom: 19 }).addTo(map);
    L.control.attribution({ prefix: false, position: "bottomright" })
      .addAttribution('© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors')
      .addTo(map);

    const definitions = [];
    layerGroups.boundary = L.layerGroup();
    if (region.boundary) {
      const boundary = L.geoJSON(region.boundary, {
        style: { color: RED, weight: 2, fillColor: RED, fillOpacity: 0.04 }
      });
      boundary.addTo(layerGroups.boundary);
    }
    layerGroups.boundary.addTo(map);
    definitions.push({ id: "boundary", label: "Граница региона", color: region.boundary ? RED : null,
      count: region.boundary ? 1 : 0 });

    layerGroups.cities = L.layerGroup();
    addCircleGroup(layerGroups.cities, region.cities, {
      radius: 5, color: "#fff", weight: 1.2, fillColor: INK, fillOpacity: 1
    }, function (item) {
      let text = `<b>${esc(item.name)}</b><br>${esc(item.kind === "city" ? "город" : "посёлок городского типа")}`;
      if (item.region) text += `<br>регион: ${esc(item.region)}`;
      return text;
    });
    definitions.push({ id: "cities", label: "Города", color: INK, count: region.cities.length });

    const byCategory = {};
    region.objects.forEach(function (item) {
      const key = item.category || "other";
      (byCategory[key] = byCategory[key] || []).push(item);
    });
    Object.keys(OBJECT_COLORS).concat(Object.keys(byCategory).filter(function (key) {
      return !(key in OBJECT_COLORS);
    })).forEach(function (key) {
      const items = byCategory[key] || [];
      const label = items.length && items[0].category_label
        ? items[0].category_label
        : (key === "other" ? "Прочие объекты" : key);
      const color = OBJECT_COLORS[key] || "#8d979d";
      const id = "obj_" + key;
      layerGroups[id] = L.layerGroup();
      if (items.length) {
        addCircleGroup(layerGroups[id], items, {
          radius: 3.4, color: "#fff", weight: 0.5, fillColor: color, fillOpacity: 0.85
        }, objectPopup);
      }
      definitions.push({ id: id, label: label, color: color, count: items.length });
    });

    layerGroups.vacancies = L.layerGroup();
    addCircleGroup(layerGroups.vacancies, region.vacancies, {
      radius: 2.7, color: "#fff", weight: 0.4, fillColor: RED, fillOpacity: 0.7
    }, vacancyPopup);
    definitions.push({ id: "vacancies", label: "Вакансии", color: RED, count: region.vacancies.length });

    const visibleDefinitions = definitions.filter(function (item) {
      return ["boundary", "cities"].indexOf(item.id) >= 0 || item.count > 0;
    });
    buildFilters(visibleDefinitions);

    try {
      if (region.boundary) {
        map.fitBounds(L.geoJSON(region.boundary).getBounds().pad(0.04));
      } else {
        const points = region.cities.concat(region.objects.slice(0, 500));
        if (points.length) {
          map.fitBounds(L.latLngBounds(points.map(function (item) { return [item.lat, item.lon]; })).pad(0.08));
        }
      }
    } catch (error) {
      map.setView([55, 45], 5);
    }

    document.getElementById("map-status").textContent =
      `${allMode ? "Все регионы" : "Регион"}: объектов OSM ${fmt(region.objects.length)} · ` +
      `вакансий с координатами ${fmt(region.vacancies.length)} · населённых пунктов ${fmt(region.cities.length)} · ` +
      `контур: ${region.boundary ? "есть" : "нет"}.`;
  }

  function renderCharts(region) {
    lineChart("chart-hh", "note-hh", region.charts[0], RED);
    lineChart("chart-bank", "note-bank", region.charts[1], "#b7791f");
    lineChart("chart-retail", "note-retail", region.charts[2], BLUE);
    lineChart("chart-services", "note-services", region.charts[3], "#7a9a57");
    sectorsChart(region);
    spheresChart(region);
  }

  function setVisible(id, visible) {
    document.getElementById(id).classList.toggle("hidden", !visible);
  }

  function initTheme() {
    let saved = null;
    try { saved = localStorage.getItem(THEME_KEY); } catch (error) { saved = null; }
    document.body.classList.toggle("theme-dark", saved === "dark");
    updateThemeButton();
  }

  function updateThemeButton() {
    const dark = document.body.classList.contains("theme-dark");
    document.getElementById("theme-toggle").textContent = dark ? "☀ Светлая тема" : "☾ Тёмная тема";
  }

  function toggleTheme() {
    const dark = document.body.classList.toggle("theme-dark");
    try { localStorage.setItem(THEME_KEY, dark ? "dark" : "light"); } catch (error) { /* без сохранения */ }
    updateThemeButton();
    if (currentSlug) render(currentSlug);
  }

  function kpiCards(gridId, items) {
    document.getElementById(gridId).innerHTML = items.map(function (item) {
      const digits = item.digits != null ? item.digits : (Number(item.value) % 1 ? 1 : 0);
      return `<article class="kpi"><span class="kpi-value">${esc(fmt(item.value, digits))}` +
        (item.unit ? ` <small class="kpi-unit">${esc(item.unit)}</small>` : "") +
        `</span><span class="kpi-label">${esc(item.label)}</span></article>`;
    }).join("");
  }

  function renderVacancyStats(region) {
    const stats = region.vacancy_stats || {};
    const top = (stats.top_professions || [])[0] || {};
    kpiCards("vacancy-kpi-grid", [
      { label: "Объявлений", value: stats.total, unit: "", digits: 0 },
      { label: "Медиана зарплаты «от»", value: stats.median, unit: "₽", digits: 0 },
      { label: "С зарплатой «от»", value: stats.total ? Math.round(1000 * stats.with_salary / stats.total) / 10 : null,
        unit: "%", digits: 1 },
      { label: top.name || "Самая частая профессия", value: top.value, unit: "объявлений", digits: 0 },
    ]);
    barChart("chart-vac-prof", "note-vac-prof", stats.top_professions, RED,
      "По названию профессии из объявлений.");
    barChart("chart-vac-salary", "note-vac-salary", stats.salary_bins, BLUE,
      "В расчёт идут только положительные значения salary_min.");
    barChart("chart-vac-exp", "note-vac-exp", stats.experience, "#7a9a57",
      "Требования к опыту указаны в объявлениях.");
    barChart("chart-vac-employers", "note-vac-employers", stats.top_employers, "#b07a2d",
      "Первые восемь работодателей по числу объявлений.");

    const statusClass = {
      "готово": "ready", "partial": "partial", "частично": "partial",
      "unavailable": "unavailable", "недоступно": "unavailable", "failed": "failed"
    };
    document.querySelector("#vacancy-sources-table tbody").innerHTML = (stats.sources || []).map(function (row) {
      const status = row["статус получения"] || "—";
      const className = statusClass[status] || "missing";
      return `<tr><td>${esc(row["источник"] || "—")}</td>` +
        `<td><span class="pill ${className}">${esc(status)}</span></td>` +
        `<td>${esc(fmt(row["объявлений"], 0))}</td>` +
        `<td>${esc(fmt(row["с зарплатой «от» в ₽"], 0))}</td>` +
        `<td>${esc(fmt(row["медиана зарплаты «от», ₽"], 0))}</td></tr>`;
    }).join("");
  }

  function renderAll() {
    const regions = Object.values(DATA.regions);
    const total = function (key) {
      return regions.reduce(function (sum, region) { return sum + region[key].length; }, 0);
    };
    kpiCards("all-kpi-grid", [
      { label: "Регионов в сводке", value: regions.length, unit: "", digits: 0 },
      { label: "Объектов OpenStreetMap", value: total("objects"), unit: "", digits: 0 },
      { label: "Вакансий с координатами", value: total("vacancies"), unit: "", digits: 0 },
      { label: "Населённых пунктов", value: total("cities"), unit: "", digits: 0 },
      { label: "Карточек показателей", value: regions.reduce(function (sum, r) { return sum + r.kpis.length; }, 0),
        unit: "", digits: 0 },
    ]);
    document.querySelector("#all-regions-table tbody").innerHTML = regions.map(function (region) {
      return `<tr><td>${esc(region.name)}</td><td>${esc(region.district)}</td>` +
        `<td>${esc(region.built || "—")}</td><td>${fmt(region.objects.length)}</td>` +
        `<td>${fmt(region.vacancies.length)}</td><td>${fmt(region.cities.length)}</td></tr>`;
    }).join("");

    const features = [];
    regions.forEach(function (region) {
      if (!region.boundary) return;
      if (region.boundary.type === "FeatureCollection") {
        region.boundary.features.forEach(function (feature) { features.push(feature); });
      } else {
        features.push({ type: "Feature", geometry: region.boundary, properties: { name: region.name } });
      }
    });
    const cities = [];
    regions.forEach(function (region) {
      region.cities.forEach(function (city) {
        cities.push({ name: city.name, kind: city.kind, lat: city.lat, lon: city.lon, region: region.name });
      });
    });
    renderMap({
      boundary: features.length ? { type: "FeatureCollection", features: features } : null,
      cities: cities, objects: [], vacancies: []
    }, true);
  }

  function render(slug) {
    currentSlug = slug;
    const all = slug === "all";
    setVisible("all-summary-section", all);
    setVisible("kpi-section", !all);
    setVisible("vacancy-section", !all);
    setVisible("charts-section", !all);
    setVisible("sources-section", !all);

    if (all) {
      document.getElementById("meta-region").textContent = "Все регионы проекта";
      document.getElementById("meta-date").textContent = "Сводка по папкам regions/";
      document.getElementById("meta-counts").textContent = `${Object.keys(DATA.regions).length} регионов`;
      renderAll();
      return;
    }

    const region = DATA.regions[slug];
    if (!region) return;
    document.getElementById("meta-region").textContent = region.name + " · " + region.district;
    document.getElementById("meta-date").textContent = region.built ? "Срез: " + region.built : "Срез не собран";
    document.getElementById("meta-counts").textContent =
      `${fmt(region.objects.length)} точек OSM · ${fmt(region.vacancies.length)} вакансий`;
    renderKpis(region);
    renderVacancyStats(region);
    renderCharts(region);
    renderSources(region);
    renderMap(region, false);
  }

  function init() {
    initTheme();
    const slugs = Object.keys(DATA.regions);
    if (!slugs.length) {
      document.body.insertAdjacentHTML("afterbegin", "<p style='padding:20px'>Нет данных. Запустите <code>python site/build_data.py</code>.</p>");
      return;
    }
    slugs.sort(function (a, b) {
      if (a === "saratovskaya") return -1;
      if (b === "saratovskaya") return 1;
      return DATA.regions[a].name.localeCompare(DATA.regions[b].name, "ru");
    });
    const select = document.getElementById("region-select");
    select.innerHTML = '<option value="all">Все регионы</option>' + slugs.map(function (slug) {
      return `<option value="${esc(slug)}">${esc(DATA.regions[slug].name)}</option>`;
    }).join("");
    select.addEventListener("change", function () { render(select.value); });
    document.getElementById("theme-toggle").addEventListener("click", toggleTheme);
    const initial = "saratovskaya" in DATA.regions ? "saratovskaya" : slugs[0];
    select.value = initial;
    render(initial);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
