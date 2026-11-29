function setTheme(theme) {
  const selected = theme === "light" ? "light" : "dark";
  document.documentElement.dataset.theme = selected;
  try {
    localStorage.setItem("endfield-guide-theme", selected);
  } catch {}
  const button = document.querySelector("#theme-toggle");
  button.textContent = selected === "dark" ? "LIGHT MODE" : "DARK MODE";
  for (const element of document.querySelectorAll("[data-image-light], [data-image-dark]")) {
    const source = element.dataset[selected === "light" ? "imageLight" : "imageDark"] || element.dataset.imageDark || element.dataset.imageLight;
    if (element.matches("img")) element.src = source;
    if (element.hasAttribute("data-image-link")) element.href = source;
  }
  document.dispatchEvent(new CustomEvent("endfield:theme"));
}

let savedTheme = "dark";
try {
  savedTheme = localStorage.getItem("endfield-guide-theme") || "dark";
} catch {}
setTheme(savedTheme);
document.querySelector("#theme-toggle").addEventListener("click", () => {
  setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
});
