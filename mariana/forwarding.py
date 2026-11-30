"""Profile-local, deterministic routing for explicitly named media requests."""

from __future__ import annotations

import json
import re
import time
from collections import deque
from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter
from itertools import pairwise

from .database import MarianaDatabase

_KEY = "media_forwarding_v1"
_NAME = re.compile(r"[a-z][a-z0-9_-]{0,47}")
_TARGET = re.compile(r"(?:library:[a-f0-9]{32}|youtube:[a-zA-Z0-9_-]{11})")
_MAX_NODES = 256
_MAX_EDGES = 1024


def route_name(value: str) -> str:
    name = value.removeprefix("@").lower()
    if not value.isascii() or not _NAME.fullmatch(name):
        raise ValueError("Use a route name beginning with a letter, followed by up to 47 letters, digits, hyphens or underscores.")
    return name


@dataclass
class ForwardGraph:
    bindings: dict[str, str] = field(default_factory=dict)
    edges: dict[str, list[str]] = field(default_factory=dict)

    @classmethod
    def load(cls, database: MarianaDatabase) -> ForwardGraph:
        value = database.get_state(_KEY)
        if value is None:
            return cls()
        if not isinstance(value, dict) or not isinstance(value.get("bindings"), dict) or not isinstance(value.get("edges"), dict):
            raise ValueError("Invalid stored forwarding graph.")
        graph = cls(value["bindings"], value["edges"])
        graph.validate()
        return graph

    def validate(self) -> None:
        names = set(self.bindings) | set(self.edges)
        count = 0
        for children in self.edges.values():
            if not isinstance(children, list) or any(not isinstance(child, str) for child in children):
                raise ValueError("Invalid forwarding edges.")
            if len(children) != len(set(children)):
                raise ValueError("Duplicate forwarding edge.")
            names.update(children)
            count += len(children)
        if any(not _NAME.fullmatch(name) for name in names):
            raise ValueError("Invalid stored forwarding name.")
        if any(not isinstance(target, str) or not _TARGET.fullmatch(target) for target in self.bindings.values()):
            raise ValueError("Forwarding requires an indexed recording or a canonical YouTube recording.")
        if len(names) > _MAX_NODES or count > _MAX_EDGES:
            raise ValueError("A forwarding graph supports up to 256 names and 1024 rules.")
        try:
            TopologicalSorter(self.edges).prepare()
        except CycleError:
            raise ValueError("This rule would create a forwarding cycle.") from None

    def resolve(self, start: str) -> tuple[list[str], str]:
        """Find a bound leaf using minimum hops and lexicographic full-path tie breaking."""
        start = route_name(start)
        queue = deque([start])
        parent: dict[str, str | None] = {start: None}
        while queue:
            node = queue.popleft()
            children = self.edges.get(node, [])
            if not children and node in self.bindings:
                path = [node]
                ancestor = parent[node]
                while ancestor is not None:
                    path.append(ancestor)
                    ancestor = parent[ancestor]
                path.reverse()
                return path, self.bindings[node]
            for child in sorted(children):
                if child not in parent:
                    parent[child] = node
                    queue.append(child)
        raise ValueError(f"No bound terminal is reachable from @{start}. Use forward bind on a destination.")

    def view(self, start: str | None = None) -> str:
        lines = []
        selected: set[tuple[str, str]] = set()
        if start is not None:
            path, target = self.resolve(start)
            lines.append(describe_route(path, target))
            selected = set(pairwise(path))
        for name in sorted(set(self.edges) | set(self.bindings) | {c for children in self.edges.values() for c in children}):
            children = self.edges.get(name, [])
            if not children:
                lines.append(f"@{name} = {self.bindings.get(name, '(unbound)')}")
            for child in sorted(children):
                marker = "* " if (name, child) in selected else "  "
                lines.append(f"{marker}@{name} -> @{child}")
        return "\n".join(lines) if lines else "No media forwarding rules or bindings."


def describe_route(path: list[str], target: str) -> str:
    return " -> ".join("@" + name for name in path) + f" [{target}]"


def edit_graph(database: MarianaDatabase, action: str, raw_name: str, value: str | None = None) -> None:
    """Validate and commit the entire edit against the latest profile revision."""
    name = route_name(raw_name)
    with database.transaction() as connection:
        graph = ForwardGraph.load(database)
        if action == "bind" and value is not None:
            graph.bindings[name] = value
        elif action == "unbind" and value is None:
            graph.bindings.pop(name, None)
        elif action in {"add", "remove"} and value is not None:
            child = route_name(value)
            children = set(graph.edges.get(name, []))
            if action == "add":
                children.add(child)
            else:
                children.discard(child)
            if children:
                graph.edges[name] = sorted(children)
            else:
                graph.edges.pop(name, None)
        else:
            raise ValueError("Invalid forwarding edit.")
        graph.validate()
        payload = json.dumps({"bindings": graph.bindings, "edges": graph.edges}, sort_keys=True)
        connection.execute(
            "INSERT INTO app_state(key,value_json,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,updated_at=excluded.updated_at",
            (_KEY, payload, time.time()),
        )
