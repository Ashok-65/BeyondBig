(() => {
  let theme = "";
  try {
    theme = localStorage.getItem("beyondbig-theme") || "";
  } catch (_) {
    theme = "";
  }
  if (theme !== "light" && theme !== "dark") {
    theme = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  }
  document.documentElement.dataset.theme = theme;
  const themeColor = document.querySelector('meta[name="theme-color"]');
  if (themeColor) themeColor.content = theme === "dark" ? "#101b1a" : "#f4f8f6";
})();
