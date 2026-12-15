"""Assembly of the memory system prompt from section modules and adopter slots."""

from collections.abc import Callable, Mapping
from types import ModuleType
from typing import Final, cast

from wenchang.prompts import (
    applying_memory,
    curated_content,
    filing,
    forgetting,
    overview,
    privacy,
    remembering,
    systems_of_record,
    write_mechanics,
)
from wenchang.prompts.slots import PromptSlots
from wenchang.tool_names import render_tool_names, resolve_tool_names

SECTION_ORDER: Final[tuple[str, ...]] = (
    "overview",
    "scope_guidance",
    "seed_areas",
    "systems_of_record",
    "applying_memory",
    "remembering",
    "privacy",
    "filing",
    "write_mechanics",
    "curated_content",
    "forgetting",
)
SCOPE_GUIDANCE_HEADING: Final[str] = "Scopes"
SEED_AREAS_HEADING: Final[str] = "Seed areas"


def _type_name(t: type) -> str:
    # A metaclass may make __name__ raise or return a str subclass.
    try:
        return str.__str__(t.__name__)
    except Exception:
        return "<unnamed>"


def _overview(slots: PromptSlots, names: Mapping[str, str]) -> tuple[str, str]:
    parts = [slots.purpose, render_tool_names(overview.BODY, names).strip()]
    return overview.HEADING, "\n\n".join(p for p in parts if p)


def _systems_of_record(slots: PromptSlots, names: Mapping[str, str]) -> tuple[str, str]:
    if slots.systems_of_record is None:
        return systems_of_record.HEADING, ""
    principle = render_tool_names(systems_of_record.PRINCIPLE, names).strip()
    return systems_of_record.HEADING, principle + "\n\n" + slots.systems_of_record


def _generic(module: ModuleType) -> Callable[[PromptSlots, Mapping[str, str]], tuple[str, str]]:
    def section(_: PromptSlots, names: Mapping[str, str]) -> tuple[str, str]:
        return str(module.HEADING), render_tool_names(str(module.BODY), names)

    return section


# Generic sections read HEADING and BODY at call time so module edits take effect.
# Library bodies are rendered with the tool names; slot text is inserted as is.
_SECTIONS: Final[Mapping[str, Callable[[PromptSlots, Mapping[str, str]], tuple[str, str]]]] = {
    "overview": _overview,
    "scope_guidance": lambda s, _: (SCOPE_GUIDANCE_HEADING, s.scope_guidance),
    "seed_areas": lambda s, _: (SEED_AREAS_HEADING, s.seed_areas),
    "systems_of_record": _systems_of_record,
    "applying_memory": _generic(applying_memory),
    "remembering": _generic(remembering),
    "privacy": _generic(privacy),
    "filing": _generic(filing),
    "write_mechanics": _generic(write_mechanics),
    "curated_content": _generic(curated_content),
    "forgetting": _generic(forgetting),
}

if tuple(_SECTIONS) != SECTION_ORDER:
    raise RuntimeError("_SECTIONS keys must match SECTION_ORDER")


def build_memory_prompt(
    slots: PromptSlots, /, *, tool_names: Mapping[str, str] | None = None
) -> str:
    """Return the memory system prompt: one `## heading` section per non-empty body.

    tool_names maps default tool names to the names the adopter registered; the
    library's section text names those. Slot text is inserted unchanged.
    """
    slots_type = type(cast(object, slots))
    if not issubclass(slots_type, PromptSlots):
        raise TypeError(f"slots must be PromptSlots, not {_type_name(slots_type)}")
    names = resolve_tool_names(tool_names)
    parts: list[str] = []
    for section_id in SECTION_ORDER:
        heading, body = _SECTIONS[section_id](slots, names)
        body = body.strip()
        if body:
            parts.append(f"## {heading}\n\n{body}")
    return "\n\n".join(parts) + "\n"
