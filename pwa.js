(() => {
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("./sw.js", { scope: "./" })
        .catch(error => console.warn("MOAMOA offline support unavailable:", error));
    });
  }

  let installPrompt = null;
  window.addEventListener("beforeinstallprompt", event => {
    event.preventDefault();
    installPrompt = event;
    if (document.getElementById("moamoaInstallButton")) return;
    const button = document.createElement("button");
    button.id = "moamoaInstallButton";
    button.type = "button";
    button.textContent = "앱으로 설치";
    button.setAttribute("aria-label", "모아모아 앱 설치");
    Object.assign(button.style, {
      position: "fixed", right: "max(18px, env(safe-area-inset-right))", bottom: "max(18px, env(safe-area-inset-bottom))", zIndex: "9999",
      border: "0", borderRadius: "999px", padding: "13px 19px",
      background: "#e66d98", color: "#fff", fontWeight: "700",
      fontSize: "14px", boxShadow: "0 8px 24px #49344330", cursor: "pointer", touchAction: "manipulation"
    });
    button.addEventListener("click", async () => {
      if (!installPrompt || button.disabled) return;
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
      try {
        installPrompt.prompt();
        const choice = await installPrompt.userChoice;
        if (choice?.outcome === "accepted") button.remove();
      } catch (error) {
        console.warn("MOAMOA app installation was not completed:", error);
      } finally {
        installPrompt = null;
        button.disabled = false;
        button.removeAttribute("aria-busy");
        button.remove();
      }
    });
    document.body.appendChild(button);
  });

  window.addEventListener("appinstalled", () => {
    document.getElementById("moamoaInstallButton")?.remove();
    installPrompt = null;
  });
})();
