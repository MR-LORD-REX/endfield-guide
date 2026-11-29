const gallery = document.querySelector("#gallery");
const search = document.querySelector("#search");
const empty = document.querySelector("#empty");
const resultCount = document.querySelector("#result-count");
const characterCount = document.querySelector("#character-count");
const updatedAt = document.querySelector("#updated-at");
let characters = [];
let guides = {};
let selectedType = "builds";
const archives = {};
const typeButtons = [...document.querySelectorAll("[data-card-type]")];

function imageUrl(image) {
  if (image.raw_git_url.startsWith("https://")) return image.raw_git_url;
  return "../" + image.path;
}

function createCard(character) {
  const variants = Object.entries(character.images).filter(([, image]) => image);
  const theme = character.images[document.documentElement.dataset.theme] ? document.documentElement.dataset.theme : character.images.light ? "light" : "dark";
  const preferred = character.images[theme];
  const guidePath = character.card_type === "builds" ? "characters/" + character.slug + "/" : character.card_type === "tierlist" ? "tier-list/" : "team-tier-list/";
  const card = document.createElement("article");
  card.className = "operator-card" + (character.card_type === "builds" ? "" : " tier-card");

  const artLink = document.createElement("a");
  artLink.className = "card-art";
  artLink.href = guidePath;
  const image = document.createElement("img");
  image.src = "previews/" + (character.card_type === "builds" ? "builds/" : "") + character.slug + "_" + theme + ".webp";
  image.onerror = () => {
    image.onerror = null;
    image.src = imageUrl(preferred);
  };
  image.alt = character.name + (character.card_type === "builds" ? " build card: weapons, gear, skill priority and teams" : " rankings card");
  image.width = preferred.width || 640;
  image.height = preferred.height || 480;
  image.loading = "lazy";
  image.decoding = "async";
  artLink.append(image);
  const label = document.createElement("span");
  label.className = "art-label";
  label.textContent = character.card_type === "builds" ? "BUILD DATA / PRYDWEN" : "DATED RANKINGS / PRYDWEN";
  artLink.append(label);

  const info = document.createElement("div");
  info.className = "card-info";
  const name = document.createElement("div");
  name.className = "card-name";
  const heading = document.createElement("h2");
  const guideLink = document.createElement("a");
  guideLink.href = guidePath;
  guideLink.textContent = character.name + (character.card_type === "builds" ? " build" : "");
  heading.append(guideLink);
  const subtitle = document.createElement("p");
  subtitle.textContent = character.card_type === "builds" ? "Weapons · Gear · Teams" : character.identifier;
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
  const guide = guides[character.identifier];
  if (guide) {
    const summary = document.createElement("p");
    summary.className = "card-summary";
    summary.append(guide.weapons?.[0]?.name || "View recommendations", document.createElement("br"), guide.gear_sets?.[0]?.name || "View gear options");
    card.append(summary);
  }
  return card;
}

function render() {
  if (!archives[selectedType] && selectedType === "builds") return;
  const query = search.value.trim().toLocaleLowerCase();
  const visible = characters.filter((character) =>
    character.card_type === selectedType &&
    (character.name + " " + character.identifier).toLocaleLowerCase().includes(query),
  );
  gallery.dataset.cardType = selectedType;
  document.querySelector("#character-builds").textContent = selectedType === "builds" ? "Arknights: Endfield character builds" : selectedType === "tierlist" ? "Arknights: Endfield character tier list" : "Arknights: Endfield team tier list";
  search.placeholder = selectedType === "builds" ? "Search operators" : "Search tier lists";
  const metadata = archives[selectedType];
  const count = selectedType === "builds" ? metadata?.characters?.length : selectedType === "tierlist" ? metadata?.placements?.length : metadata?.teams?.length;
  const unit = selectedType === "builds" ? "OPERATORS" : selectedType === "tierlist" ? "PLACEMENTS" : "TEAMS";
  characterCount.textContent = String(count || 0).padStart(2, "0") + " " + unit;
  updatedAt.textContent = metadata?.updated_at
    ? new Date(metadata.updated_at).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" })
    : "NO SYNC DATA";
  gallery.replaceChildren(...visible.map(createCard));
  empty.hidden = visible.length > 0;
  empty.querySelector("span").textContent = selectedType === "builds" ? "NO MATCHING OPERATORS" : "NO MATCHING TIER LISTS";
  empty.querySelector("p").textContent = archives[selectedType]
    ? "Try another name or clear the search."
    : "Metadata for this card type is unavailable.";
  resultCount.textContent = String(visible.length).padStart(2, "0") + " RECORDS";
}

document.addEventListener("endfield:theme", render);
for (const button of typeButtons) {
  button.addEventListener("click", () => {
    selectedType = button.dataset.cardType;
    search.value = "";
    for (const option of typeButtons) option.setAttribute("aria-pressed", String(option === button));
    render();
  });
}
search.addEventListener("input", render);
document.addEventListener("keydown", (event) => {
  if (event.key === "/" && !["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)) {
    event.preventDefault();
    search.focus();
  }
});

Promise.allSettled(["builds", "tierlist", "team_tierlist", "build-guides"].map(async (kind) => {
    const response = await fetch(kind + ".json", { cache: "no-store" });
    if (!response.ok) throw new Error(kind + " metadata request returned " + response.status);
    const metadata = await response.json();
    if (kind === "build-guides") {
      guides = metadata;
      return;
    }
    archives[kind] = metadata;
    if (kind === "builds") {
      characters.push(...(metadata.characters || []).map((character) => ({ ...character, card_type: kind })));
    } else if (Object.keys(metadata.images || {}).length) {
      const rendered = new Date(metadata.updated_at).toLocaleDateString();
      characters.push({
        name: kind === "tierlist" ? "Character tier list" : "Team tier list",
        identifier: "Rendered " + rendered + (metadata.source_updated_on ? " / Prydwen " + metadata.source_updated_on : ""),
        slug: kind, card_type: kind, images: metadata.images,
      });
    }
  }))
  .then((results) => {
    const failures = results.filter((result) => result.status === "rejected");
    if (!characters.length) throw failures[0]?.reason || new Error("No gallery metadata available");
    characters.sort((first, second) => first.name.localeCompare(second.name));
    render();
  })
  .catch((error) => {
    resultCount.textContent = "SAVED GUIDE INDEX";
    console.warn("Showing the published static guides:", error);
  });
