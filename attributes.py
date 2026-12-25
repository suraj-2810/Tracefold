"""Compile an optional deny overlay into one expected decision per context."""

import json
import re

LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,89}")


def checked_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate attribute document key: {key}")
        result[key] = value
    return result


def validate_labels(values):
    if not all(isinstance(value, str) and LABEL.fullmatch(value) for value in values):
        raise ValueError(
            "Use nonempty identifier labels for attributes and guard values"
        )


def expand(path, policy, key_fields):
    document = json.loads(
        path.read_text(encoding="utf-8-sig"), object_pairs_hook=checked_pairs
    )
    if not isinstance(document, dict) or set(document) != {"contexts", "deny"}:
        raise ValueError("attributes.json requires contexts and deny")
    contexts, guards = document["contexts"], document["deny"]
    if (
        not isinstance(contexts, dict)
        or not contexts
        or len(contexts) * len(policy) > 10000
    ):
        raise ValueError(
            "Require at least one context and at most 10,000 expanded cases"
        )
    validate_labels(contexts)
    names = set()
    for attrs in contexts.values():
        if not isinstance(attrs, dict) or not attrs or len(attrs) > 16:
            raise ValueError("Each context needs 1–16 attributes")
        validate_labels([*attrs, *attrs.values()])
        if set(attrs).intersection(key_fields) or (names and set(attrs) != names):
            raise ValueError(
                "Contexts must use the same attributes, distinct from case fields"
            )
        names = set(attrs)
    if not isinstance(guards, dict) or not 1 <= len(guards) <= 32:
        raise ValueError("Supply 1–32 named deny conditions")
    validate_labels(guards)
    valid_values = {key: {row[key] for row in policy.values()} for key in key_fields}
    valid_values.update(
        {name: {attrs[name] for attrs in contexts.values()} for name in names}
    )
    for condition in guards.values():
        if not isinstance(condition, dict) or not names.intersection(condition):
            raise ValueError("Each deny condition must include a context attribute")
        validate_labels(condition.values())
        if any(
            value not in valid_values.get(field, ())
            for field, value in condition.items()
        ):
            raise ValueError("Unknown guard field or value")
    expanded = {}
    exercised = set()
    for key, row in policy.items():
        for name, attrs in contexts.items():
            facts = {**row, **attrs}
            matches = sorted(
                label
                for label, condition in guards.items()
                if all(facts[field] == value for field, value in condition.items())
            )
            exercised.update(matches)
            expanded[key + (name,)] = dict(
                row,
                context=name,
                attributes=" ".join(f"{k}={v}" for k, v in sorted(attrs.items())),
                baseDecision=row["expected"],
                guards=" ".join(matches) or "none",
                expected="deny" if matches else row["expected"],
            )
    if exercised != guards.keys():
        raise ValueError("No test cases exercise some deny conditions")
    return expanded, document
