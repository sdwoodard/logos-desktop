"""Render the static Pages guide from the maintained installation instructions."""

import argparse
import re
from pathlib import Path

import markdown


DOCS = Path(__file__).resolve().parents[1] / "docs"
OUTPUT = DOCS / "install" / "index.html"
SOURCE_DOCS = "https://github.com/sdwoodard/logos-desktop/blob/main/docs/"


def render():
    article = markdown.markdown(
        (DOCS / "INSTALL.md").read_text(),
        extensions=["fenced_code", "tables", "toc"],
    )
    article = re.sub(r'href="(?=[A-Z][A-Z-]*\.md\b)', f'href="{SOURCE_DOCS}', article)
    return (Path(__file__).with_name("install-guide-template.html")).read_text().replace(
        "<!-- article -->", article
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    page = render()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text() != page:
            raise SystemExit("Regenerate the Pages guide with scripts/render-install-guide.py")
    else:
        OUTPUT.parent.mkdir(exist_ok=True)
        OUTPUT.write_text(page)
