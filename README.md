# Endfield Guide

endfield-guide is a repository-first Python library that fetches Prydwen character builds and tier lists, caches Prydwen and Enka artwork, renders light/dark Pillow cards, and publishes versioned metadata for bots and GitHub Pages.

## Library API

Install the library with python -m pip install . The public client is asynchronous because its data sources are network-backed:

    import asyncio
    from endfield_guide import EF_Guide

    async def main():
        guide = EF_Guide(repository="owner/repository")
        characters = await guide.list_characters()
        card = await guide.render_build_card("si", theme="dark")
        character_tiers = await guide.tierlist(theme="dark")
        team_tiers = await guide.team_tierlist(theme="dark")
        print(len(characters), card, character_tiers, team_tiers)

    asyncio.run(main())

- list_characters() returns Prydwen's current Endfield character index.
- render_build_card(character, theme) fetches the selected guide and image assets, then writes a PNG under outputs/builds/{character}/{character}_{theme}.png.
- render_all_builds(theme) renders every indexed character concurrently and raises BuildRenderError after the pass with all failed character names.
- tierlist(theme="light", refresh=True) fetches fresh Prydwen character rankings and writes outputs/tierlist/tierlist_{theme}.png.
- team_tierlist(theme="light", refresh=True) fetches fresh Prydwen team rankings and writes outputs/team_tierlist/team_tierlist_{theme}.png. Teammate alternatives remain grouped by their original slots.
- Character portraits and team/synergy icons prefer Prydwen artwork, then use cached Enka artwork. The fallback follows Enka's character index automatically for future characters. Placeholders appear only when neither source has usable art; missing skill icons also use placeholders.
- EF_Guide defaults to the current repository root. Set GITHUB_REPOSITORY or pass repository to publish raw and blob links in metadata.

The consumer model is in src/endfield_guide/model/builds.py. Bot projects can copy these Pydantic models to validate and cache outputs/builds/metadata.json; the document includes a model version, character IDs/names, and per-theme raw GitHub and blob URLs. The schema reserves optional team-card variants.

Tier-list consumer models are standalone in src/endfield_guide/model/tierlists.py, with no dependency on prydwen-py or skport-py. TierListMetadata validates outputs/tierlist/metadata.json and TeamTierListMetadata validates outputs/team_tierlist/metadata.json. Both include model_version, updated_at, source URL, source fetch/update dates, source SHA-256, editorial context, source-ordered tiers, and per-theme raw GitHub and blob links. Each image includes its rendered_at timestamp, source SHA-256, width, and height. Character placements preserve role/form duplicates, tags, new/movement/watchlist markers; team records preserve cores and independent slot alternatives.

Tier cards print the actual render date, time, and UTC offset in the header, separately from Prydwen's editorial update date. They preserve empty tiers and role buckets. Character status uses NEW badges, eye icons for watchlists, and arrows for tier movement; form and expertise labels remain beneath the portraits. Team cards separate the core and each teammate slot with visible vertical dividers. Their height grows to accommodate additional rankings and team candidates while icon sizes stay at their defaults. Missing artwork uses the same Enka fallback and placeholders as build cards; an empty upstream dataset raises an error and retains the previous published image.

## Scheduled publishing

.github/workflows/render-builds.yml runs on a three-day schedule and can also be started manually. It refreshes Prydwen and Enka data, renders builds and both tier-list types in both themes, runs the image/layout verifier, refreshes the gallery indexes, and commits changed cards and metadata. Rendering errors are collected in outputs/builds/render-errors.json after all card types have been attempted. Enable GitHub Actions write access for repository contents. To serve the gallery, select the repository's main branch and /docs folder in GitHub Pages settings.

Generated content is organized as:

    outputs/builds/metadata.json
    outputs/builds/{character}/{character}_{light,dark}.png
    outputs/builds/{character}/{character}_{light,dark}.audit.json
    outputs/tierlist/metadata.json
    outputs/tierlist/tierlist_{light,dark}.png
    outputs/tierlist/tierlist_{light,dark}.audit.json
    outputs/team_tierlist/metadata.json
    outputs/team_tierlist/team_tierlist_{light,dark}.png
    outputs/team_tierlist/team_tierlist_{light,dark}.audit.json
    docs/index.html
    docs/styles.css
    docs/app.js
    docs/builds.json
    docs/tierlist.json
    docs/team_tierlist.json

The gallery has Builds, Tier List, and Team Tier List tabs, filtering, and dark/light themes. It reads the three static metadata copies in docs/ generated by the workflow and displays raw image links without proxying image bytes through a bot.

## Searchable GitHub Pages guides

Run python tools/build_gallery.py after rendering to regenerate the complete site. The scheduled workflow does this automatically and commits the generated docs files. Edit tools/templates/page.html for the shared page shell; docs/index.html and the guide HTML files are generated.

The homepage contains ordinary HTML links and build cards before JavaScript runs. Each published character gets a permanent docs/characters/{slug}/index.html page with readable weapon recommendations, gear pieces, skill priorities, team compositions, and links to both full-size cards. The teams/, tier-list/, and team-tier-list/ pages contain readable compositions and rankings. Each page has a distinct title and description, an absolute canonical URL, Open Graph/Twitter metadata, and JSON-LD describing the site, page, and breadcrumbs. The generator creates sitemap.xml, robots.txt, .nojekyll, and small WebP gallery previews. Light/dark modes and the searchable gallery remain available.

Canonical URLs default to the Pages address derived from GITHUB_REPOSITORY or the Git origin. A docs/CNAME custom domain takes precedence over repository detection. Set the SITE_URL environment variable, or the repository Actions variable of the same name, to override this with the exact public HTTPS site address, including any project subpath. Use the same address in Search Console. The site generator keeps compact factual summaries in docs/build-guides.json so a fresh checkout can rebuild the site without downloading Prydwen again; available renderer caches refresh those summaries.

After publishing, verify the site in Google Search Console and submit its sitemap.xml URL. This helps discovery; indexing and search positions are controlled by search engines and are not guaranteed. Crawlers only use robots.txt at a host's root: on a github.io project site, the repository cannot control the host-root robots file, so submit the project sitemap directly. The generated robots.txt also works when the site is served at a custom domain's root. Check canonical URLs and regenerate the site if the domain or Pages path changes.

## Local checks

    python -m pip install -e .
    python tools/render_all_builds.py --no-refresh --allow-errors
    python tools/verify_build_cards.py
    python -m pytest
    ruff check src tools tests

--no-refresh uses available caches and is useful for smoke tests. The scheduled path refreshes both sources. Each PNG has an audit sidecar; verification checks option coverage, dimensions, text bounds and overlap, and icon/portrait placements within their assigned card sections. Audits distinguish failed source requests, successful Enka fallbacks, and unresolved placeholders. Missing artwork does not fail the render. Skill and potential glyphs keep dark green backgrounds in both themes.

## Card design and attribution

Cards are 1920x1440 (4:3). Weapons, teams, loadouts, piece columns, potentials, and skill priorities start at fixed default positions and keep their established icon and type sizes until content overflows. A single gear set spans both columns while keeping the established icon and type sizes. Gear alternatives use the default text size and normal line spacing, with compression only when their measured text cannot fit. Synergies retain their count-based layout. Character and weapon tiles use the Endfield Cards rarity palette: orange for six stars, gold for five, purple for four, and blue for three.

Base attributes prefer the published Prydwen kit data. If that request is unavailable or individual attributes are missing, STR, AGI, INT, and WILL are calculated from Enka's base growth at the displayed level, with the main and secondary attributes marked. HP and ATK also use Enka's level curves. Identity panels display rarity stars without a redundant star-count label.

Artwork credit is printed as @perlicaXbot. Game artwork remains the property of its respective owners; font and asset notices are in assets/licenses/.

## Source data

tools/prepare_data.py and tools/render_studio.py retain the original offline design-review path. Saved sample builds and their local assets are in data/ and assets/; runtime rendering uses prydwen-py for guide data and skport-py's AssetManager for verified Enka asset snapshots.
