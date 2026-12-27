(() => {
  const tower = document.querySelector(".control-tower");
  const rows = Array.from(tower.querySelectorAll(".tower-row"));
  const refreshStatus = tower.querySelector(".tower-refresh-status");
  const seconds = Number(tower.dataset.refreshSeconds);
  const interval = seconds * 1000;
  const refreshLabel = `Refreshes every ${seconds} s`;
  refreshStatus.textContent = refreshLabel;
  let refreshing = false;

  function updateContents(current, incoming) {
    if (!current.isEqualNode(incoming)) {
      current.replaceChildren(...incoming.childNodes);
    }
  }

  async function refresh() {
    if (refreshing) return;

    refreshing = true;
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), interval);

    try {
      const response = await fetch(window.location.href, {
        cache: "no-store",
        redirect: "manual",
        signal: controller.signal,
      });
      if (response.type === "opaqueredirect" || response.status === 401 || response.status === 403) {
        window.location.reload();
        return;
      }
      if (!response.ok) throw new Error("Control Tower refresh failed");

      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      const updates = rows.map(row => {
        const fresh = page.getElementById(row.id);
        return {
          summary: row.querySelector(".tower-summary"),
          evidence: row.querySelector(".tower-evidence"),
          nextSummary: fresh?.querySelector(".tower-summary"),
          nextEvidence: fresh?.querySelector(".tower-evidence"),
        };
      });
      if (updates.some(({ nextSummary, nextEvidence }) => !nextSummary || !nextEvidence)) {
        throw new Error("Control Tower rows are missing");
      }
      // Keep the disclosure and summary elements mounted. Their open state,
      // focus and browser scroll anchoring belong to the current page.
      for (const { summary, evidence, nextSummary, nextEvidence } of updates) {
        updateContents(summary, nextSummary);
        updateContents(evidence, nextEvidence);
      }
      if (refreshStatus.textContent !== refreshLabel) {
        refreshStatus.textContent = refreshLabel;
      }
    } catch {
      const retryLabel = "Refresh delayed · retrying";
      if (refreshStatus.textContent !== retryLabel) {
        refreshStatus.textContent = retryLabel;
      }
    } finally {
      window.clearTimeout(timeout);
      refreshing = false;
    }
  }

  window.setInterval(refresh, interval);
})();
