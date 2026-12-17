"""Small helpers to edit the editors' XML files without disturbing their layout."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from .backup import write_text_with_backup


def load(path) -> ET.ElementTree:
    return ET.parse(Path(path))


def dumps(tree: ET.ElementTree) -> str:
    body = ET.tostring(tree.getroot(), encoding="unicode", short_empty_elements=True)
    return "<?xml version='1.0' encoding='UTF-8'?>\n" + body + "\n"


def save(tree: ET.ElementTree, path, stamp: str | None = None) -> dict:
    text = dumps(tree)
    # Check the result parses before replacing the file.
    ET.fromstring(text.split("\n", 1)[1])
    return write_text_with_backup(path, text, stamp)


def _indent_of(elem: ET.Element) -> str:
    tail = elem.tail or "\n"
    return tail


def insert_child(parent: ET.Element, child: ET.Element, after: ET.Element | None = None, before_tags=()) -> None:
    """Insert `child` into `parent`, copying the whitespace of its siblings.

    Placed after `after` if given, else before the first child whose tag is in
    `before_tags`, else at the end."""
    kids = list(parent)
    if after is not None:
        idx = kids.index(after) + 1
    else:
        idx = len(kids)
        for i, k in enumerate(kids):
            if k.tag in before_tags:
                idx = i
                break
    if kids:
        # Whitespace between siblings, and the whitespace before the closing tag.
        sibling = kids[0].tail if len(kids) > 1 else (parent.text or "\n ")
        if idx >= len(kids):
            child.tail = kids[-1].tail
            kids[-1].tail = sibling
        else:
            child.tail = sibling
    else:
        closing = parent.tail or "\n"
        parent.text = closing + " "
        child.tail = closing
    parent.insert(idx, child)


def remove_child(parent: ET.Element, child: ET.Element) -> None:
    kids = list(parent)
    i = kids.index(child)
    if i == len(kids) - 1 and i > 0:
        kids[i - 1].tail = child.tail
    parent.remove(child)


def props(elem: ET.Element) -> dict:
    """<property name= value=> children (also inside <properties>)."""
    out = {}
    for p in elem.iter("property"):
        if "name" in p.attrib:
            out[p.get("name")] = p.get("value", "")
    return out


def to_int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default
