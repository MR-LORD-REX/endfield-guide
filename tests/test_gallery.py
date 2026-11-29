import json
from string import Template

import pytest
from bs4 import BeautifulSoup

from endfield_guide.model import BuildCardImage
from tools.build_gallery import GENERATED, ROOT, GallerySite, site_url


def test_site_url_uses_project_pages_address(monkeypatch, tmp_path):
    monkeypatch.delenv("SITE_URL", raising=False)
    monkeypatch.setenv("GITHUB_REPOSITORY", "Example/guide-site")

    assert site_url(tmp_path) == "https://example.github.io/guide-site/"


def test_site_url_prefers_cname_and_rejects_non_https(monkeypatch, tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "CNAME").write_text("guides.example.test", encoding="utf-8")
    monkeypatch.delenv("SITE_URL", raising=False)
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)

    assert site_url(tmp_path) == "https://guides.example.test/"

    monkeypatch.setenv("SITE_URL", "http://guides.example.test/")
    with pytest.raises(ValueError, match="HTTPS"):
        site_url(tmp_path)


def test_generated_character_page_has_canonical_schema_and_source(tmp_path):
    site = object.__new__(GallerySite)
    site.root = tmp_path
    site.docs = tmp_path / "docs"
    site.address = "https://example.github.io/endfield-guide/"
    site.template = Template((ROOT / "tools" / "templates" / "page.html").read_text(encoding="utf-8"))
    site.characters = {}
    site.pages = {}
    image = BuildCardImage(
        path="outputs/builds/si/si_dark.png",
        raw_git_url="https://raw.example.test/si_dark.png",
        blob_url="https://github.example.test/si_dark.png",
    )

    site.page(
        "characters/si/", "Si Build: Weapons, Gear & Teams | Endfield Guide",
        "Si Arknights: Endfield weapons, gear, and teams.", "Si build guide",
        "Review Si's Endfield character build.", "<h2>Recommended weapons</h2><p>Jade Vessel</p>",
        "2026-11-29T00:00:00Z", image, source="https://www.prydwen.gg/arknights-endfield/characters/si",
    )

    page = site.docs / "characters" / "si" / "index.html"
    document = BeautifulSoup(page.read_text(encoding="utf-8"), "html.parser")
    canonical = document.select_one('link[rel="canonical"]')
    schema = json.loads(document.select_one('script[type="application/ld+json"]').string)
    assert GENERATED in page.read_text(encoding="utf-8")
    assert canonical["href"] == "https://example.github.io/endfield-guide/characters/si/"
    assert document.select_one('meta[name="description"]')["content"].startswith("Si Arknights")
    assert document.h1.get_text() == "Si build guide"
    assert document.select_one('a[href="../../sitemap.xml"]')
    assert "Article" in {node["@type"] for node in schema["@graph"]}
    assert "https://www.prydwen.gg/arknights-endfield/characters/si" in page.read_text(encoding="utf-8")
