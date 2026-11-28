# Endfield Guide / Studio

This workspace upgrades the selected **white concise Studio** design into a real
Pillow renderer. It currently exports the Si design review card. Packaging the
renderer as a public Python library, detailed designs, and rotation cards are
the next stages.

Open `index.html` directly to preview the card. The exports are:

- `examples/output/character/si/white-concise-studio.png`: lossless full-resolution card.
- `examples/output/character/si/white-concise-studio.jpg`: smaller JPEG for Telegram.
- `examples/output/character/si/white-concise-studio.webp`: 1280 by 960 preview.
- `examples/output/character/si/render-report.json`: source coverage, actual text bounds, assets, and export checks.

## Selected design

The composition retains weapons and teams on the left, the character in the
middle, sets and slot options on the right, and secondary data along the bottom.
The card is **1920 by 1440 (4:3)**. The art column is 288 pixels wide, down from
390 in the selected HTML prototype. The principal text uses Barlow Semibold and
Bold, with 30-pixel section headings, 23-26-pixel weapon names, and 19-21-pixel
equipment labels. Small references and metadata use 17-18 pixels. No label is
silently ellipsized or dropped to make it fit.

The Si export preserves all 4 weapon rows (including the repeated Long Heritage
comparisons), 2 complete sets, 8 loadout pieces, 4 grouped alternatives with 7
replacement pieces, 12 distinct slot options, 4 teams with 16 members, 7 partners,
5 potentials with both comparisons, 4 damage slices, 4 skill priorities and their
operators, 4 published attributes, and 2 review ratings. Alternative pieces that
belong together stay grouped. `S1` and `S2` refer to whole loadouts; `A1.1` and
similar codes refer to their grouped alternatives. The short family labels
"Yinglung" and "Eternal" refer to the full set headers.

HP and ATK additionally show the level-90 **raw base values** from Enka's
`BaseHpByLevel` and `BaseAtkByLevel` arrays, before attribute, equipment, and
other build effects. The four attribute values are the values published on
Prydwen's kit tab. The card does not imply the displayed guide is a player's
equipped build.

## Render offline

The existing Python environment already has Pillow and `prydwen-py`. From this
directory:

```powershell
python tools/render_studio.py
python tools/verify_studio.py
```

Rendering uses only the saved JSON and local images. It needs neither a browser
nor Playwright. The verifier independently compares option identities, grouped
alternatives, percentages, team members, priority operators, source icons,
dimensions, file sizes, font sizes, and measured text bounds against the snapshots.

Telegram's Bot API `sendPhoto` accepts photos up to 10 MB, with width plus height
at most 10,000 pixels and aspect ratio at most 20. Both exports are checked
against those documented constraints. They have not been uploaded to Telegram.
Telegram may recompress a photo; sending the PNG as a document preserves the
original pixels. See <https://core.telegram.org/bots/api#sendphoto>.

## Refresh source assets

Use `skport-py` to fetch the complete Enka dataset. No account credentials are
needed for this public asset operation. The adjacent checkout is sufficient:

```powershell
python -m pip install -e ../skport-py
python tools/prepare_data.py si
python tools/render_studio.py
python tools/verify_studio.py
```

`prepare_data.py` uses **skport.assets.AssetManager** to update all ten Enka
tables: `avatars`, `weapons`, `weapon_meta`, `skills`, `equips`, `gems`, `locs`,
`pfps`, `namecards`, and `medals`. The original files are stored under
`.sk_assets/snapshots/<revision>/`, with the manager's integrity manifest. The
helper writes a smaller rendering index to `data/enka.json`, and downloads the
four referenced skill images for the chosen operator to `assets/images/`.
Unused game artwork is not bulk-downloaded. Node-talent paths remain in the
metadata for future work; those images are not required by this card.

Operators are matched by localized name with an ambiguity check, then pinned to
their canonical character ID. **Prydwen's Si unit ID 31 is not Enka's avatar ID
54**; the verified Enka ID is `chr_0036_jsspsi`. The renderer checks that identity
again before using the icons. The captured snapshot records the exact Enka
revision and source timestamps.

The helper reuses saved guide snapshots, refreshes profile attributes, and
updates Enka. Add `--refresh` to fetch the Prydwen build again too. Full guide
models and concise models remain saved, including the rotation timelines that
are deferred from this design. The Laevatain reference data also remains saved;
the selected fixed composition is currently verified for Si, with one damage
chart and one priority row. Unsupported content shapes fail explicitly instead
of dropping sections.

## Layout

```text
src/endfield_guide/
    data.py          saved Pydantic guides and local image store
    surface.py       Pillow drawing, typography, and strict text bounds
    studio.py        approved composition and source coverage trace
tools/
    prepare_data.py  Prydwen profile capture and skport-py Enka sync
    render_studio.py offline PNG/JPEG/WebP exports
    verify_studio.py independent export verification
data/
    builds.json     complete guide snapshots, profiles, and image manifest
    enka.json       revision, all-table inventory, and operator icon index
assets/
    fonts/          Barlow family from the existing card library
    icons/          shared game interface assets
    images/         observed Prydwen and Enka images
    licenses/       original font and asset notices
examples/output/character/si/
index.html
```

## Asset provenance

Game artwork, item images, and partner portraits use the observed Prydwen CDN
URLs in `data/builds.json`. Si's Basic Attack, Battle Skill, Combo Skill, and
Ultimate glyphs use the observed `SkillInfoMap` paths from Enka's `avatars.json`,
normalized with `skport.assets.enka_image`. The priority is the source's exact
**Combo Skill > Ultimate = Battle Skill > Basic Attack**.

Potential emblems, class, element, weapon-type, rarity, and stat icons are reused
from the adjacent `cards` library, including the potential rank glyphs. They are
not mislabeled as character-specific potential artwork from Enka. The typography
and dark icon tiles follow `cards/examples/output/character/`. Original notices
remain in `assets/licenses/`; game artwork belongs to its respective owners.

The obsolete vertical layouts, browser rendering tools, comparison manifests,
duplicate JavaScript data, unused browser virtual environment, and unused font
families have been removed. The approved original HTML prototypes remain intact
in the separate `prydwen/prototypes` workspace.
