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
      position: "fixed", right: "18px", bottom: "18px", zIndex: "9999",
      border: "0", borderRadius: "999px", padding: "13px 19px",
      background: "#e66d98", color: "#fff", fontWeight: "700",
      fontSize: "14px", boxShadow: "0 8px 24px #49344330", cursor: "pointer"
    });
    button.addEventListener("click", async () => {
      if (!installPrompt) return;
      installPrompt.prompt();
      await installPrompt.userChoice;
      installPrompt = null;
      button.remove();
    });
    document.body.appendChild(button);
  });

  window.addEventListener("appinstalled", () => {
    document.getElementById("moamoaInstallButton")?.remove();
    installPrompt = null;
  });
})();
