document.addEventListener("DOMContentLoaded", async () => {
  const endpoint = document.getElementById("chartsEndpoint")?.dataset.url;
  if (!endpoint || typeof Chart === "undefined") return;

  try {
    const resp = await fetch(endpoint);
    if (!resp.ok) return;
    const data = await resp.json();

    const prodCanvas = document.getElementById("yieldChart");
    if (prodCanvas && data.production_yield.labels.length) {
      new Chart(prodCanvas, {
        type: "bar",
        data: {
          labels: data.production_yield.labels,
          datasets: [
            {
              label: "Expected Packets",
              data: data.production_yield.expected,
              backgroundColor: "rgba(30, 58, 95, 0.75)",
            },
            {
              label: "Actual Good Packets",
              data: data.production_yield.actual,
              backgroundColor: "rgba(217, 119, 6, 0.85)",
            },
          ],
        },
        options: {
          responsive: true,
          plugins: { legend: { position: "bottom" } },
          scales: { y: { beginAtZero: true } },
        },
      });
    }

    const rmCanvas = document.getElementById("stockChart");
    if (rmCanvas) {
      new Chart(rmCanvas, {
        type: "bar",
        data: {
          labels: data.rm_stock.labels,
          datasets: [
            {
              label: "Closing Stock",
              data: data.rm_stock.values,
              backgroundColor: "#0f766e",
            },
          ],
        },
        options: {
          indexAxis: "y",
          responsive: true,
          plugins: { legend: { display: false } },
          scales: { x: { beginAtZero: true } },
        },
      });
    }

    const recvCanvas = document.getElementById("receivablesChart");
    if (recvCanvas) {
      new Chart(recvCanvas, {
        type: "doughnut",
        data: {
          labels: data.receivables.labels,
          datasets: [
            {
              data: data.receivables.values,
              backgroundColor: ["#15803d", "#dc2626"],
            },
          ],
        },
        options: {
          responsive: true,
          plugins: { legend: { position: "bottom" } },
        },
      });
    }
  } catch (err) {
    console.warn("Dashboard chart load error:", err);
  }
});
