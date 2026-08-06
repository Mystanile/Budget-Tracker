/* Charts.
 *
 * Every chart is a <div data-chart="…" data-src="…"> that fetches its own
 * data. Nothing else on the page knows a chart exists, which keeps them
 * consistent with the panel-refresh model: a panel swaps, its charts rebuild.
 *
 * Colours come from CSS custom properties rather than being hard-coded here,
 * so light and dark stay in one place — the stylesheet — instead of being
 * defined twice in two languages.
 */

(function () {
  "use strict";

  const charts = new Map();

  function token(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  function money(cents) {
    const sign = cents < 0 ? "-" : "";
    return (
      sign +
      "$" +
      Math.abs(cents / 100).toLocaleString("en-CA", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      })
    );
  }

  const palette = () => ({
    in: token("--chart-in"),
    out: token("--chart-out"),
    over: token("--chart-over"),
    ink: token("--chart-ink"),
    grid: token("--chart-grid"),
    panel: token("--panel"),
    text: token("--text-1"),
    border: token("--border"),
  });

  function tooltipStyle(c) {
    return {
      backgroundColor: c.panel,
      borderColor: c.border,
      borderWidth: 1,
      textStyle: { color: c.text, fontSize: 12 },
      extraCssText: "box-shadow: 0 4px 16px rgba(0,0,0,.18); border-radius: 6px;",
    };
  }

  /* ---------------------------------------------------------------- sankey */

  function flowOption(data, c) {
    const roleColour = { income: c.in, hub: c.out, expense: c.out, over: c.over };

    return {
      tooltip: {
        trigger: "item",
        triggerOn: "mousemove",
        ...tooltipStyle(c),
        formatter: (p) =>
          p.dataType === "edge"
            ? `${p.data.source} → ${p.data.target}<br><b>${money(p.data.value)}</b>`
            : `${p.name}<br><b>${money(p.value)}</b>`,
      },
      series: [
        {
          type: "sankey",
          // Room reserved on both sides for the labels that hang outside the
          // end columns. Too little and they are silently clipped.
          left: 96,
          right: 108,
          top: 10,
          bottom: 10,
          nodeWidth: 10,
          nodeGap: 12,
          data: data.nodes.map((n) => ({
            name: n.name,
            itemStyle: { color: roleColour[n.role] || c.out, borderWidth: 0 },
            // Every node is directly labelled, which is what allows a palette
            // this restrained: identity comes from the text, not the hue. The
            // end columns hang outward so labels never sit on top of a flow.
            label: {
              position: n.side === "right" ? "right" : n.side === "left" ? "left" : "top",
              color: c.text,
              fontSize: 11,
              fontFamily: "inherit",
              overflow: "truncate",
              width: 100,
            },
          })),
          links: data.links,
          lineStyle: { color: "gradient", opacity: 0.4, curveness: 0.5 },
          emphasis: { focus: "adjacency", lineStyle: { opacity: 0.65 } },
        },
      ],
    };
  }

  /* ------------------------------------------------------------- net worth */

  function netWorthOption(data, c) {
    const labels = data.points.map((p) => p.label);
    const values = data.points.map((p) => p.net_worth_cents);

    return {
      grid: { left: 8, right: 12, top: 14, bottom: 4, containLabel: true },
      tooltip: {
        trigger: "axis",
        ...tooltipStyle(c),
        formatter: (ps) => `${ps[0].axisValue}<br><b>${money(ps[0].data)}</b>`,
      },
      xAxis: {
        type: "category",
        data: labels,
        axisLine: { lineStyle: { color: c.grid } },
        axisTick: { show: false },
        axisLabel: { color: c.ink, fontSize: 10, fontFamily: "inherit" },
      },
      yAxis: {
        type: "value",
        splitLine: { lineStyle: { color: c.grid } },
        axisLabel: {
          color: c.ink,
          fontSize: 10,
          fontFamily: "inherit",
          formatter: (v) => "$" + Math.round(v / 100).toLocaleString("en-CA"),
        },
      },
      series: [
        {
          // One series, so no legend — the panel heading names it.
          type: "line",
          data: values,
          smooth: 0.25,
          symbol: "circle",
          symbolSize: 8,
          showSymbol: false,
          lineStyle: { width: 2, color: c.out },
          itemStyle: { color: c.out },
          areaStyle: {
            opacity: 0.12,
            color: c.out,
          },
          emphasis: { focus: "series" },
        },
      ],
    };
  }

  const BUILDERS = { flow: flowOption, "net-worth": netWorthOption };

  /* ------------------------------------------------------------------ init */

  function render(element) {
    const kind = element.dataset.chart;
    const build = BUILDERS[kind];
    if (!build || typeof echarts === "undefined") return;

    fetch(element.dataset.src, { headers: { Accept: "application/json" } })
      .then((response) => (response.ok ? response.json() : Promise.reject(response.status)))
      .then((data) => {
        const empty =
          (data.nodes && data.nodes.length < 2) || (data.points && data.points.length < 2);
        if (empty) {
          element.innerHTML =
            '<p class="chart__empty">Not enough data yet for this chart.</p>';
          return;
        }

        const existing = charts.get(element);
        if (existing) existing.dispose();

        const chart = echarts.init(element, null, { renderer: "svg" });
        chart.setOption(build(data, palette()));
        charts.set(element, chart);
      })
      .catch(() => {
        element.innerHTML = '<p class="chart__empty">Could not load this chart.</p>';
      });
  }

  function renderAll(root) {
    (root || document).querySelectorAll("[data-chart]").forEach(render);
  }

  document.addEventListener("DOMContentLoaded", () => renderAll());

  // A panel that swaps in brings its chart containers with it.
  document.body.addEventListener("htmx:afterSwap", (event) => renderAll(event.target));

  // Disposed charts leave detached instances behind; drop them when their
  // element is no longer in the document.
  document.body.addEventListener("htmx:beforeSwap", () => {
    charts.forEach((chart, element) => {
      if (!document.contains(element)) {
        chart.dispose();
        charts.delete(element);
      }
    });
  });

  window.addEventListener("resize", () => charts.forEach((chart) => chart.resize()));

  // Colours are read from CSS, so a theme change means rebuilding with the
  // other mode's steps rather than tinting the existing ones.
  function rebuildAll() {
    charts.forEach((chart, element) => {
      chart.dispose();
      charts.delete(element);
      render(element);
    });
  }

  document.addEventListener("theme-changed", rebuildAll);

  if (window.matchMedia) {
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", rebuildAll);
  }
})();
