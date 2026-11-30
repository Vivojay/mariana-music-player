"""Write an offline visual snapshot for the native forwarding command."""

from __future__ import annotations

import json
import os
import tempfile
from html import escape
from pathlib import Path

from .forwarding import ForwardGraph


def write_diagram(graph: ForwardGraph, start: str | None, renderer: Path, directory: Path) -> Path:
    selected = graph.resolve(start)[0] if start else []
    data = {
        "bindings": list(graph.bindings.items()),
        "edges": [(source, child) for source, children in graph.edges.items() for child in children],
        "path": selected,
    }
    payload = json.dumps(data, ensure_ascii=True).replace("<", "\\u003c")
    script = renderer.read_text(encoding="utf-8")
    text = escape(graph.view(start))
    document = f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Media forwarding · Mariana</title>
<style>
:root {{color-scheme:dark}} body {{margin:1.25rem;font:1rem system-ui;background:#121a25;color:#e9eef6}}
h1 {{font-size:1.3rem}} #diagram {{overflow:auto;max-height:75vh}} pre {{white-space:pre-wrap;overflow-wrap:anywhere}}
</style><main><h1>Media forwarding</h1><div id="diagram" tabindex="0" aria-label="Scrollable forwarding graph"></div>
<pre>{text}</pre></main>
<script type="application/json" id="graph-data">{payload}</script>
<script>{script}
MarianaForwardGraph.render(document.getElementById('diagram'), JSON.parse(document.getElementById('graph-data').textContent));
</script></html>"""
    directory.mkdir(exist_ok=True, parents=True)
    destination = directory / "media-forwarding.html"
    descriptor, filename = tempfile.mkstemp(dir=directory)
    temporary = Path(filename)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            output.write(document)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination
