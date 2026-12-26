"""
The setup page (docs/setup/index.html) shows .env.example and describes the
variables with the words of docs/settings.md. Both are copied into the page, which
has to work from a file and without any request.

    python scripts/setup_page.py            write them into the page
    python scripts/setup_page.py --check    exit code 1 when the page is out of date
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "setup" / "index.html"
PAGES = {"eng": "docs/settings.md", "ru": "docs/settings.ru.md"}
DATA = re.compile(r'(<script type="application/json" id="data">)(.*?)(</script>)', re.DOTALL)
# | **Category** | `NAME` | description | default | note |
ROW = re.compile(r"^\|([^|]*)\| `([A-Z_]+)` \|([^|]*)\|[^|]*\|([^|]*)\|", re.MULTILINE)


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def plain(text: str) -> str:
    """Links to other pages of the documentation lead nowhere from the page."""
    return re.sub(r"\[([^]]+)]\((?!https:)[^)]+\)", r"\1", text).strip()


def described(page_name: str) -> dict[str, dict[str, str]]:
    found, group = {}, ""
    for category, name, text, note in ROW.findall(read(page_name)):
        group = category.strip().strip("*") or group
        found[name] = {"group": group, "text": plain(text), "note": plain(note)}
    return found


def data() -> str:
    texts = {lang: described(name) for lang, name in PAGES.items()}
    variables = {name: {lang: texts[lang][name] for lang in PAGES} for name in texts["eng"]}
    code = json.dumps({"env": read(".env.example"), "variables": variables}, ensure_ascii=False, indent=1)
    return code.replace("</", "<\\/")


def page() -> str:
    text, count = DATA.subn(lambda match: match[1] + data() + match[3], PAGE.read_text(encoding="utf-8"))
    if count != 1:
        sys.exit(f"{PAGE.name}: the place of the data is not found")
    return text


def main() -> int:
    text = page()
    if "--check" in sys.argv[1:]:
        if PAGE.read_text(encoding="utf-8") == text:
            return 0
        print("docs/setup/index.html is out of date, run: python scripts/setup_page.py")
        return 1
    PAGE.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
