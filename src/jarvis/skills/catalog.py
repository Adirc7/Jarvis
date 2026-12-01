"""Load bounded, declarative skill instructions from the repository.

Skills are trusted project files, not plugins: they contain TOML metadata and
Markdown instructions only.  Loading never imports or executes code.
"""

from __future__ import annotations

import re
import stat
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from ..agent.router import INTENT_ROUTE, ROUTES

MAX_SKILL_BYTES = 32_768
BUILTIN_SKILLS_ROOT = Path(__file__).with_name("builtin")
_KEYS = frozenset({"name", "description", "routes", "intents", "tool_names"})
_IDENTIFIER = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")


class SkillCatalogError(ValueError):
    """A skill file is malformed or attempts to escape its trusted boundary."""


@dataclass(frozen=True, slots=True)
class Skill:
    name: str
    description: str
    instructions: str
    routes: frozenset[str]
    intents: frozenset[str]
    tool_names: frozenset[str]


def _is_link_like(path: Path, info) -> bool:
    """Reject symlinks and Windows reparse points such as directory junctions."""
    reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return stat.S_ISLNK(info.st_mode) or bool(
        reparse and getattr(info, "st_file_attributes", 0) & reparse
    )


def _inside(root: Path, candidate: Path) -> bool:
    """True only when ``candidate`` resolves below the trusted root."""
    try:
        resolved_root = root.resolve(strict=True)
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError):
        raise SkillCatalogError("skill path cannot be resolved safely") from None
    return resolved != resolved_root and resolved_root in resolved.parents


def _identifier_list(metadata: dict, key: str) -> tuple[str, ...]:
    value = metadata.get(key)
    if not isinstance(value, list) or not value:
        raise SkillCatalogError(f"{key} must be a non-empty TOML string array")
    if any(not isinstance(item, str) or not _IDENTIFIER.fullmatch(item) for item in value):
        raise SkillCatalogError(f"{key} contains an invalid identifier")
    if len(set(value)) != len(value):
        raise SkillCatalogError(f"{key} contains a duplicate")
    return tuple(value)


def _read_skill(root: Path, path: Path, known_tool_names: frozenset[str], max_bytes: int) -> Skill:
    try:
        info = path.lstat()
    except OSError:
        raise SkillCatalogError("SKILL.md must be a readable regular file") from None
    if _is_link_like(path, info) or not stat.S_ISREG(info.st_mode):
        raise SkillCatalogError("SKILL.md must be a regular, non-symlink file")
    if not _inside(root, path):
        raise SkillCatalogError("skill path escapes the catalog root")
    size = info.st_size
    if size <= 0 or size > max_bytes:
        raise SkillCatalogError(f"skill file must be 1-{max_bytes} bytes")
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        raise SkillCatalogError("skill file must be readable UTF-8") from None
    if len(raw) > max_bytes:
        raise SkillCatalogError(f"skill file must be 1-{max_bytes} bytes")

    lines = text.splitlines()
    if not lines or lines[0] != "+++":
        raise SkillCatalogError("skill file must begin with TOML front matter")
    try:
        end = lines.index("+++", 1)
    except ValueError:
        raise SkillCatalogError("skill front matter is not closed") from None
    try:
        metadata = tomllib.loads("\n".join(lines[1:end]))
    except tomllib.TOMLDecodeError:
        raise SkillCatalogError("skill front matter is invalid TOML") from None
    if set(metadata) != _KEYS:
        missing = sorted(_KEYS - set(metadata))
        extra = sorted(set(metadata) - _KEYS)
        raise SkillCatalogError(f"skill metadata keys differ (missing={missing}, extra={extra})")

    name = metadata["name"]
    description = metadata["description"]
    if not isinstance(name, str) or not _IDENTIFIER.fullmatch(name):
        raise SkillCatalogError("name is not a valid skill identifier")
    if (not isinstance(description, str) or not description.strip() or len(description) > 300
            or any(char in description for char in "\r\n")):
        raise SkillCatalogError("description must be one non-empty line of at most 300 characters")
    routes = _identifier_list(metadata, "routes")
    intents = _identifier_list(metadata, "intents")
    tool_names = _identifier_list(metadata, "tool_names")
    unknown_routes = sorted(set(routes) - set(ROUTES))
    unknown_intents = sorted(set(intents) - set(INTENT_ROUTE))
    unknown_tools = sorted(set(tool_names) - known_tool_names)
    if unknown_routes:
        raise SkillCatalogError(f"unknown routes: {', '.join(unknown_routes)}")
    if unknown_intents:
        raise SkillCatalogError(f"unknown intents: {', '.join(unknown_intents)}")
    if unknown_tools:
        raise SkillCatalogError(f"unknown tools: {', '.join(unknown_tools)}")
    mismatched_intents = sorted(intent for intent in intents if INTENT_ROUTE[intent] not in routes)
    if mismatched_intents:
        raise SkillCatalogError(
            "intent routes are not declared: "
            + ", ".join(f"{intent}->{INTENT_ROUTE[intent]}" for intent in mismatched_intents)
        )
    instructions = "\n".join(lines[end + 1:]).strip()
    if not instructions:
        raise SkillCatalogError("skill instructions are empty")
    return Skill(name, description.strip(), instructions, frozenset(routes), frozenset(intents),
                 frozenset(tool_names))


@dataclass(frozen=True, slots=True)
class SkillCatalog:
    skills: tuple[Skill, ...] = ()

    def __post_init__(self) -> None:
        names = [skill.name for skill in self.skills]
        if len(names) != len(set(names)):
            raise SkillCatalogError("catalog contains duplicate skill names")

    @classmethod
    def load(cls, root: Path, known_tool_names: Iterable[str], *,
             max_bytes: int = MAX_SKILL_BYTES) -> SkillCatalog:
        """Load every ``skills/<folder>/SKILL.md`` and fail closed on any defect."""
        root = Path(root)
        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
            raise ValueError("max_bytes must be positive")
        try:
            root_info = root.lstat()
        except FileNotFoundError:
            return cls()
        except OSError:
            raise SkillCatalogError("skill root cannot be inspected safely") from None
        if _is_link_like(root, root_info):
            raise SkillCatalogError("skill root must not be a symlink or junction")
        if not stat.S_ISDIR(root_info.st_mode):
            raise SkillCatalogError("skill root must be a regular directory")
        try:
            resolved_root = root.resolve(strict=True)
        except (OSError, RuntimeError):
            raise SkillCatalogError("skill root cannot be resolved safely") from None
        try:
            known = frozenset(known_tool_names)
        except TypeError:
            raise SkillCatalogError("known tool names must be hashable strings") from None
        if any(not isinstance(name, str) or not _IDENTIFIER.fullmatch(name) for name in known):
            raise SkillCatalogError("known tool names contain an invalid identifier")

        loaded: list[Skill] = []
        names: set[str] = set()
        try:
            folders = sorted(root.iterdir(), key=lambda item: item.name.casefold())
        except OSError:
            raise SkillCatalogError("skill root cannot be read") from None
        for folder in folders:
            if not _IDENTIFIER.fullmatch(folder.name):
                raise SkillCatalogError(f"invalid skill folder name: {folder.name!r}")
            try:
                folder_info = folder.lstat()
            except OSError:
                raise SkillCatalogError(f"skill folder {folder.name!r} cannot be inspected") from None
            if _is_link_like(folder, folder_info):
                raise SkillCatalogError(f"skill folder {folder.name!r} is a symlink or junction")
            if not stat.S_ISDIR(folder_info.st_mode) or not _inside(resolved_root, folder):
                raise SkillCatalogError(f"unexpected entry in skill root: {folder.name}")
            skill = _read_skill(resolved_root, folder / "SKILL.md", known, max_bytes)
            if skill.name != folder.name:
                raise SkillCatalogError(
                    f"skill name {skill.name!r} does not match folder {folder.name!r}"
                )
            if skill.name in names:
                raise SkillCatalogError(f"skill {skill.name!r} is defined more than once")
            names.add(skill.name)
            loaded.append(skill)
        return cls(tuple(loaded))

    def get(self, name: str) -> Skill | None:
        return next((skill for skill in self.skills if skill.name == name), None)
