"""The neutral vocabulary of the monitoring core: what the core understands, with no tool name.

The core reads telemetry from any AI assistant. Each assistant names its tools, its surfaces and the fields of its
tool inputs in its own way; the assistant profile (`platform/people/profiles/`, section `telemetry`) maps those names
to the concepts below. The core only knows the concepts; the names come from the profile, which every operation
receives (`interface.fetch_conversation`, `usage.usage`, `usage.skill_calls`). There is no default profile.

The record contract (what an adapter delivers, `interface.check_record`) uses the core events below and the
attribute keys of `telemetry.ATTRIBUTES`. A tool whose telemetry names them differently declares the renames in the
profile (`events`, `attributes`); the core applies them before reading.
"""

from __future__ import annotations

import re

# The core events, the ones an adapter delivers (after the profile renames).
EVENTS = {
    "user_prompt": "the person's words to the assistant (or the conductor's request to a subagent)",
    "assistant_response": "the assistant's answer",
    "tool_result": "a tool call and its result",
    "tool_decision": "the permission decision on a tool call",
    "subagent_completed": "a subagent finished",
    "api_request": "one request to the model, with the tokens and the cost (usage only)",
}

# The tool concepts. Each one changes how the core reads the call; a tool outside them is an ordinary call.
CONCEPTS = {
    "skill_use": "the assistant loads a skill; the input carries the skill name",
    "subagent": "the assistant hands a task to a subagent; the input carries its type, description and request",
    "question_to_person": "the assistant asks the person a question with options (a widget); the input carries the "
                          "questions and, once answered, the answers",
    "external_tool": "a tool from an external server, whose real name comes from the server and the tool name",
    "file_access": "reads or writes one file; the input carries the file",
    "file_search": "searches files by a pattern; the input carries the pattern and the path",
    "shell": "runs a command; the input carries the command",
}

# The input fields each concept reads (the profile gives, for each one, the tool's names, in order of preference).
INPUT_FIELDS = {
    "skill_use": ("name",),
    "subagent": ("type", "description", "request"),
    "question_to_person": ("questions", "question", "header", "options", "label", "description", "multiple",
                           "answers"),
    "external_tool": ("server", "tool"),
    "file_access": ("file",),
    "file_search": ("pattern", "path"),
    "shell": ("command",),
}

SECTION = "telemetry"
KEYS = ("description", "surfaces", "tools", "generic_names", "external_tool_name", "inputs", "events", "attributes")
SURFACE_RULES = ("service_names", "service_contains")
_SHORT = re.compile(r"[a-z][a-z0-9_-]{0,31}")


class VocabularyRejected(ValueError):
    """The profile's telemetry section cannot be used as it is. The message names the field."""


def _texts(v, where: str) -> tuple:
    if not isinstance(v, list) or not v or not all(isinstance(x, str) and x.strip() for x in v):
        raise VocabularyRejected(f"{where}: a non-empty list of texts")
    return tuple(v)


class Vocabulary:
    """The checked telemetry section of an assistant profile: the tool's names for each core concept."""

    def __init__(self, profile):
        section = profile.get(SECTION) if isinstance(profile, dict) else None
        if not isinstance(section, dict):
            raise VocabularyRejected(f"the assistant profile has no '{SECTION}' section: without it, the core does not "
                                     "know the tool's names")
        unknown = sorted(set(section) - set(KEYS))
        if unknown:
            raise VocabularyRejected(f"{SECTION}: key out of format: {', '.join(unknown)}")
        surfaces = section.get("surfaces")
        if not isinstance(surfaces, dict) or not surfaces:
            raise VocabularyRejected(f"{SECTION}.surfaces: {{surface: {{service_names, service_contains}}}}")
        self.rules = {}
        for s, rule in surfaces.items():
            if not _SHORT.fullmatch(s) or not isinstance(rule, dict) or not rule or set(rule) - set(SURFACE_RULES):
                raise VocabularyRejected(f"{SECTION}.surfaces.{s}: a short name, with service_names or "
                                         "service_contains")
            self.rules[s] = {k: _texts(rule[k], f"{SECTION}.surfaces.{s}.{k}") for k in SURFACE_RULES if k in rule}
        self.surfaces = tuple(self.rules)
        tools = section.get("tools")
        if not isinstance(tools, dict) or set(tools) - set(CONCEPTS):
            raise VocabularyRejected(f"{SECTION}.tools: {{concept: [tool names]}}, concepts from {', '.join(CONCEPTS)}")
        self.concept_of = {}
        for concept, names in tools.items():
            for name in _texts(names, f"{SECTION}.tools.{concept}"):
                if name in self.concept_of:
                    raise VocabularyRejected(f"{SECTION}.tools: the tool {name} in two concepts")
                self.concept_of[name] = concept
        generic = section.get("generic_names")
        self.generic_names = () if generic is None else _texts(generic, f"{SECTION}.generic_names")
        template = section.get("external_tool_name")
        if template is not None and (not isinstance(template, str) or "{server}" not in template
                                     or "{tool}" not in template):
            raise VocabularyRejected(f"{SECTION}.external_tool_name: a text with {{server}} and {{tool}}")
        self.external_template = template
        inputs = section.get("inputs") or {}
        if not isinstance(inputs, dict) or set(inputs) - set(INPUT_FIELDS):
            raise VocabularyRejected(f"{SECTION}.inputs: {{concept: {{field: [names]}}}}")
        self.inputs = {}
        for concept, fields in inputs.items():
            if not isinstance(fields, dict) or set(fields) - set(INPUT_FIELDS[concept]):
                raise VocabularyRejected(f"{SECTION}.inputs.{concept}: fields from "
                                         f"{', '.join(INPUT_FIELDS[concept])}")
            self.inputs[concept] = {f: _texts(n, f"{SECTION}.inputs.{concept}.{f}") for f, n in fields.items()}
        for concept in self.concept_of.values():
            missing = [f for f in INPUT_FIELDS[concept] if f not in self.inputs.get(concept, {})]
            if missing:
                raise VocabularyRejected(f"{SECTION}.inputs.{concept}: missing {', '.join(missing)}")
        if "external_tool" in tools and template is None:
            raise VocabularyRejected(f"{SECTION}.external_tool_name: required with the external_tool concept")
        self.event_renames = self._renames(section.get("events"), "events", EVENTS)
        self.attribute_renames = self._renames(section.get("attributes"), "attributes", None)

    @staticmethod
    def _renames(v, key: str, allowed) -> dict:
        if v is None:
            return {}
        if not isinstance(v, dict) or not all(isinstance(a, str) and a and isinstance(b, str) and b
                                              for a, b in v.items()):
            raise VocabularyRejected(f"{SECTION}.{key}: {{the tool's name: the core's name}}")
        if allowed is not None and any(b not in allowed for b in v.values()):
            raise VocabularyRejected(f"{SECTION}.{key}: each value one of {', '.join(allowed)}")
        return dict(v)

    # ------------------------------------------------------------------------------------------ reading

    def concept(self, tool_name) -> str | None:
        """The concept of the tool, or None for an ordinary call."""
        return self.concept_of.get(tool_name) if isinstance(tool_name, str) else None

    def field(self, tool_input, concept: str, field: str, default=None):
        """The input field, by the tool's names: with one name, the value under it (or `default`); with more, the
        first that has a value (the last one's, if none has)."""
        names = self.inputs[concept][field]
        if not isinstance(tool_input, dict):
            return default
        if len(names) == 1:
            return tool_input.get(names[0], default)
        value = tool_input.get(names[0])
        for n in names[1:]:
            value = value or tool_input.get(n)
        return value

    def has_field(self, tool_input, concept: str, field: str) -> bool:
        return isinstance(tool_input, dict) and any(n in tool_input for n in self.inputs[concept][field])

    def external_name(self, server, tool) -> str:
        return self.external_template.format(server=server, tool=tool)

    def surface_of_service(self, service) -> str | None:
        """The surface that the service name shows, by the profile rules (in the profile's order), or None."""
        if not isinstance(service, str):
            return None
        for surface, rule in self.rules.items():
            if service in rule.get("service_names", ()):
                return surface
            if any(c in service.lower() for c in rule.get("service_contains", ())):
                return surface
        return None

    def listing_surface(self, value) -> str | None:
        """The surface of a session listing.
        - A text is a surface the adapter states (its mapping): it must be one of the profile's, or it stops.
        - A list is the service names the session's records carry, as they came: each one known by its exact name
          (`service_names`) gives its surface, an unknown one gives none; the surface is the single one given, or None.
        """
        if value is None:
            return None
        if isinstance(value, str):
            if value not in self.surfaces:
                raise ValueError(f"the listing states a surface outside the assistant profile's {self.surfaces}")
            return value
        if not isinstance(value, (list, tuple)):
            raise ValueError("listed surface out of format")
        seen = {s for v in value for s, rule in self.rules.items() if v in rule.get("service_names", ())}
        return next(iter(seen)) if len(seen) == 1 else None

    def translate(self, records: list) -> list:
        """The records with the profile renames applied (event and attribute names). Without renames, the same list."""
        if not self.event_renames and not self.attribute_renames:
            return records
        output = []
        for r in records:
            r = dict(r)
            name = r["event"].rsplit(".", 1)[-1]
            if name in self.event_renames:
                r["event"] = self.event_renames[name]
            r["attributes"] = {self.attribute_renames.get(k, k): v for k, v in r["attributes"].items()}
            output.append(r)
        return output


def vocabulary(profile) -> Vocabulary:
    """The vocabulary of an assistant profile (a dict, as `contract.profile("assistant")` gives it, or an already
    built `Vocabulary`)."""
    return profile if isinstance(profile, Vocabulary) else Vocabulary(profile)
