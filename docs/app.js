const gallery = document.querySelector("#gallery");
const search = document.querySelector("#search");
const empty = document.querySelector("#empty");
const resultCount = document.querySelector("#result-count");
const characterCount = document.querySelector("#character-count");
const updatedAt = document.querySelector("#updated-at");
const themeToggle = document.querySelector("#theme-toggle");
let characters = [];

function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  localStorage.setItem("endfield-guide-theme", theme);
  themeToggle.textContent = theme === "dark" ? "LIGHT MODE" : "DARK MODE";
}

function imageUrl(image) {
  if (image.raw_git_url.startsWith("https://")) return image.raw_git_url;
  return "../" + image.path;
}

function createCard(character) {
  const variants = Object.entries(character.images).filter(([, image]) => image);
  const preferred = character.images.light || character.images.dark;
  const card = document.createElement("article");
  card.className = "operator-card";

  const artLink = document.createElement("a");
  artLink.className = "card-art";
  artLink.href = preferred.blob_url.startsWith("https://") ? preferred.blob_url : imageUrl(preferred);
  artLink.target = "_blank";
  artLink.rel = "noreferrer";
  const image = document.createElement("img");
  image.src = imageUrl(preferred);
  image.alt = character.name + " build card";
  image.loading = "lazy";
  artLink.append(image);
  const label = document.createElement("span");
  label.className = "art-label";
  label.textContent = "BUILD DATA / PRYDWEN";
  artLink.append(label);

  const info = document.createElement("div");
  info.className = "card-info";
  const name = document.createElement("div");
  name.className = "card-name";
  const heading = document.createElement("h2");
  heading.textContent = character.name;
  const subtitle = document.createElement("p");
  subtitle.textContent = character.identifier;
  name.append(heading, subtitle);
  const links = document.createElement("div");
  links.className = "card-links";
  for (const [theme, variant] of variants) {
    const link = document.createElement("a");
    link.href = imageUrl(variant);
    link.download = character.slug + "_" + theme + ".png";
    link.textContent = theme.toUpperCase();
    link.setAttribute("aria-label", "Download " + character.name + " " + theme + " card");
    links.append(link);
  }
  info.append(name, links);
  card.append(artLink, info);
  return card;
}

function render() {
  const query = search.value.trim().toLocaleLowerCase();
  const visible = characters.filter((character) =>
    (character.name + " " + character.identifier).toLocaleLowerCase().includes(query),
  );
  gallery.replaceChildren(...visible.map(createCard));
  empty.hidden = visible.length > 0;
  resultCount.textContent = String(visible.length).padStart(2, "0") + " RECORDS";
}

themeToggle.addEventListener("click", () => {
  setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
});
search.addEventListener("input", render);
document.addEventListener("keydown", (event) => {
  if (event.key === "/" && !["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)) {
    event.preventDefault();
    search.focus();
  }
});

setTheme(localStorage.getItem("endfield-guide-theme") || "dark");
fetch("builds.json", { cache: "no-store" })
  .then((response) => {
    if (!response.ok) throw new Error("Metadata request returned " + response.status);
    return response.json();
  })
  .then((metadata) => {
    characters = metadata.characters || [];
    characters.sort((first, second) => first.name.localeCompare(second.name));
    characterCount.textContent = String(characters.length).padStart(2, "0") + " OPERATORS";
    updatedAt.textContent = metadata.updated_at
      ? new Date(metadata.updated_at).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" })
      : "NO SYNC DATA";
    render();
  })
  .catch((error) => {
    resultCount.textContent = "ARCHIVE UNAVAILABLE";
    empty.hidden = false;
    empty.querySelector("p").textContent = error.message;
  });
