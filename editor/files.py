"""Write YAML files as one all-or-nothing change, checked by the site's own loader."""

import logging
from pathlib import Path

import yaml

import publish

logger = logging.getLogger(__name__)


class ValidationError(Exception):
    """The change was refused; the message says why and is safe to show."""


class _Dumper(yaml.SafeDumper):
    pass


def _text(dumper: yaml.Dumper, value: str) -> yaml.Node:
    # Multi-line text (the Markdown description) is written as a block scalar, as in the hand-written files.
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style="|" if "\n" in value else None)


_Dumper.add_representer(str, _text)


class Clock(str):
    """A time such as 18:30, always written in double quotes (unquoted, YAML reads it as a number)."""


_Dumper.add_representer(Clock, lambda dumper, value: dumper.represent_scalar("tag:yaml.org,2002:str", str(value), style='"'))


def indent(text: str, prefix: str) -> str:
    """Indent every non-blank line, leaving blank lines (such as in a Markdown description) empty."""
    return "".join(f"{prefix}{line}\n" if line.strip() else "\n" for line in text.splitlines())


def dump(data: dict) -> str:
    return yaml.dump(data, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=1000)


def apply(root: Path, docs: Path, changes: dict[Path, str | None]) -> None:
    """Write (text) or delete (None) several files, then load the whole tree; undo everything if it objects."""
    before = {path: path.read_bytes() if path.exists() else None for path in changes}
    for path, text in changes.items():
        if text is None:
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode("utf-8"))
    try:
        publish.load(root, docs)
    except (publish.SchemaError, ValueError, yaml.YAMLError) as exc:
        for path, original in before.items():
            if original is not None:
                path.write_bytes(original)
                continue
            path.unlink(missing_ok=True)
            # A folder the failed change created goes again, but never one that holds anything.
            for parent in path.parents:
                if parent == root or any(parent.iterdir()):
                    break
                parent.rmdir()
        raise ValidationError(str(exc)) from exc
