/**
 * Watch for Family Hub development upgrades while a Home Assistant tab is open.
 *
 * Resource URLs are versioned by SHA on the server. This watcher compares the
 * active browser build against the installed integration manifest and reloads
 * once per newly detected version. It does not clear the user's entire HA
 * browser cache or touch dashboard preferences.
 */
(() => {
  const CLIENT_BUILD = "0.1.0-dev8";
  const RELOAD_KEY = "family_hub_last_frontend_reload";
  const INTERVAL_MS = 45000;
  let hass = null;
  let pollTimer = null;
  let checking = false;

  async function check() {
    if (checking || !hass?.callWS) return;
    if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
    checking = true;
    try {
      const response = await hass.callWS({type:"family_hub/frontend_version"});
      const installed = response?.version;
      if (!installed || installed === CLIENT_BUILD) return;

      // Avoid a reload loop if HA hasn't yet restarted or the browser still
      // has its old module list. A later installed version gets a new token.
      if (window.sessionStorage?.getItem(RELOAD_KEY) === installed) return;
      window.sessionStorage?.setItem(RELOAD_KEY, installed);
      const target = new URL(window.location.href);
      target.searchParams.set("family_hub_build", installed);
      window.location.replace(target.toString());
    } catch (error) {
      // HA may be restarting while HACS applies the update. Try again on
      // the next poll, never crash a card due to a temporary disconnect.
      if (typeof console !== "undefined")
        console.debug("Family Hub refresh check unavailable", error);
    } finally {
      checking = false;
    }
  }

  window.familyHubFrontendWatch = function watch(hassInstance) {
    if (hassInstance?.callWS) hass = hassInstance;
    if (!hass || pollTimer !== null) return;
    pollTimer = window.setInterval(check, INTERVAL_MS);
    window.addEventListener("focus", check);
    document?.addEventListener("visibilitychange", check);
    void check();
  };

  // Global frontend module is loaded even before the Family Hub dashboard is
  // opened. If Home Assistant exposes its normal root element, attach the
  // watcher without requiring a special user action.
  if (typeof document !== "undefined") {
    const rootPoll = window.setInterval(() => {
      const app = document.querySelector("home-assistant");
      if (!app?.hass?.callWS) return;
      window.familyHubFrontendWatch(app.hass);
      window.clearInterval(rootPoll);
    }, 5000);
  }
})();
