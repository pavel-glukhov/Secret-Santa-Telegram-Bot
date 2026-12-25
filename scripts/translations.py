"""
The schema of the translations (app/bot/languages/schemes.py) is generated
from the English dictionary, so that a new text is added to the dictionaries
only and the editor still knows every name.

    python scripts/translations.py            write the schema
    python scripts/translations.py --check    exit code 1 when it is out of date
"""
import json
import keyword
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DICTIONARY = ROOT / "app" / "bot" / "languages" / "dicts" / "eng.json"
SCHEMA = ROOT / "app" / "bot" / "languages" / "schemes.py"
ROOT_CLASS = "TranslationMainSchema"
HEADER = '''"""
The names of the texts. Generated from dicts/eng.json: do not edit, run
python scripts/translations.py after a change of the dictionary.
"""
from pydantic import BaseModel
'''


def class_name(path: tuple[str, ...]) -> str:
    return "".join(word.capitalize() for part in path for word in part.split("_")) if path else ROOT_CLASS


def classes(node: dict, path: tuple[str, ...] = ()) -> list[str]:
    """The code of the class of node, after the classes it uses."""
    code, fields = [], []
    for name, value in node.items():
        if not name.isidentifier() or keyword.iskeyword(name):
            sys.exit(f"{'.'.join((*path, name))}: not a name Python can use")
        if isinstance(value, dict):
            code += classes(value, (*path, name))
            fields.append(f"    {name}: {class_name((*path, name))}")
        else:
            fields.append(f"    {name}: {'list[str]' if isinstance(value, list) else 'str'}")
    return [*code, "\n".join([f"class {class_name(path)}(BaseModel):", *fields])]


def schema() -> str:
    (_, dictionary), = json.loads(DICTIONARY.read_text(encoding="utf-8")).items()
    return "\n\n".join([HEADER, *(f"{code}\n" for code in classes(dictionary))])


def main() -> int:
    code = schema()
    if "--check" in sys.argv[1:]:
        if SCHEMA.read_text(encoding="utf-8") == code:
            return 0
        print("schemes.py is out of date, run: python scripts/translations.py")
        return 1
    SCHEMA.write_text(code, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
