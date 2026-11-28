"""Hub UI assets, colour tokens, glossary and labels.

Invariants:
- ``ASSETS`` maps a served name to a package-relative path and a content type. Every
  served name resolves to a file inside ``factory/hub_ui/``; unknown names raise KeyError.
- ``asset_version()`` is a pure function of the asset bytes, so an immutable versioned
  URL changes exactly when a served file changes.
- ``THEMES`` mirrors the ``:root`` token blocks of ``hub_ui/kit.css`` for the ten tokens
  that carry contrast. A test parses kit.css and fails on any difference.
- ``GLOSSARY`` and ``LABELS`` are copies of the ones in ``hub_ui/shell.js``; the key sets
  are tested to agree. They become the source of truth in a later step.
- No function here calls a model or reads the network.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from importlib import resources
from typing import Any, Final

from factory.services.hub_mining import GAP_VALUES

_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


@dataclass(frozen=True)
class ThemeSpec:
    """One colour theme. Token values are hex strings as written in kit.css."""

    id: str
    label: str
    bg: str
    surface: str
    raised: str
    fg: str
    mut: str
    dim: str
    acc: str
    acc_ink: str
    inc: str
    exc: str


THEMES: Final[tuple[ThemeSpec, ...]] = (
    ThemeSpec(
        id="dark",
        label="Hub dark",
        bg="#0e0f12",
        surface="#15171c",
        raised="#1c1f26",
        fg="#ecebe6",
        mut="#a6abb4",
        dim="#80858f",
        acc="#5fd4e8",
        acc_ink="#071316",
        inc="#7fd6a8",
        exc="#f0907f",
    ),
    ThemeSpec(
        id="light",
        label="Hub light",
        bg="#f6f4ef",
        surface="#fffdf8",
        raised="#efece4",
        fg="#1b1a17",
        mut="#55524b",
        dim="#6b675f",
        acc="#0b6e7f",
        acc_ink="#ffffff",
        inc="#1f7a4c",
        exc="#b23a2a",
    ),
    ThemeSpec(
        id="tokyo-night",
        label="Tokyo Night",
        bg="#1a1b26",
        surface="#1f2335",
        raised="#292e42",
        fg="#c0caf5",
        mut="#a9b1d6",
        dim="#8b95c4",
        acc="#7aa2f7",
        acc_ink="#1a1b26",
        inc="#9ece6a",
        exc="#f7768e",
    ),
    ThemeSpec(
        id="catppuccin-mocha",
        label="Catppuccin Mocha",
        bg="#1e1e2e",
        surface="#181825",
        raised="#313244",
        fg="#cdd6f4",
        mut="#bac2de",
        dim="#a6adc8",
        acc="#cba6f7",
        acc_ink="#1e1e2e",
        inc="#a6e3a1",
        exc="#f38ba8",
    ),
    ThemeSpec(
        id="gruvbox",
        label="Gruvbox",
        bg="#282828",
        surface="#32302f",
        raised="#3c3836",
        fg="#ebdbb2",
        mut="#d5c4a1",
        dim="#a89984",
        acc="#fe8019",
        acc_ink="#282828",
        inc="#b8bb26",
        exc="#fc6857",
    ),
    ThemeSpec(
        id="nord",
        label="Nord",
        bg="#2e3440",
        surface="#3b4252",
        raised="#434c5e",
        fg="#eceff4",
        mut="#d8dee9",
        dim="#aab4c8",
        acc="#88c0d0",
        acc_ink="#2e3440",
        inc="#a3be8c",
        exc="#dc8a91",
    ),
    ThemeSpec(
        id="rose-pine",
        label="Rosé Pine",
        bg="#191724",
        surface="#1f1d2e",
        raised="#26233a",
        fg="#e0def4",
        mut="#c4c1da",
        dim="#908caa",
        acc="#c4a7e7",
        acc_ink="#191724",
        inc="#9ccfd8",
        exc="#eb6f92",
    ),
    ThemeSpec(
        id="lcars",
        label="LCARS",
        bg="#000000",
        surface="#0b0910",
        raised="#1c1628",
        fg="#ffcc99",
        mut="#ffcc99",
        dim="#cc99cc",
        acc="#ff9900",
        acc_ink="#000000",
        inc="#99cc99",
        exc="#ff7777",
    ),
    ThemeSpec(
        id="ethereal",
        label="Ethereal",
        bg="#060B1E",
        surface="#0b1129",
        raised="#131a3a",
        fg="#ffcead",
        mut="#c9b8a6",
        dim="#7685ba",
        acc="#7d82d9",
        acc_ink="#000000",
        inc="#92a593",
        exc="#ED5B5A",
    ),
    ThemeSpec(
        id="aetheria",
        label="Aetheria",
        bg="#0e091d",
        surface="#150f28",
        raised="#1f1638",
        fg="#14B9B5",
        mut="#2eb8bc",
        dim="#11AEB3",
        acc="#FD3E6A",
        acc_ink="#000000",
        inc="#7cd699",
        exc="#f93d3b",
    ),
    ThemeSpec(
        id="cyberpunk-dreams",
        label="Cyberpunk Dreams",
        bg="#240B39",
        surface="#2d1048",
        raised="#352B82",
        fg="#EBE2FB",
        mut="#d3c4f0",
        dim="#aa9dd0",
        acc="#ec74ee",
        acc_ink="#000000",
        inc="#39D8A0",
        exc="#ff77a5",
    ),
    ThemeSpec(
        id="circuit-horizon",
        label="Circuit Horizon",
        bg="#080F18",
        surface="#0c1621",
        raised="#142330",
        fg="#D7E8EE",
        mut="#BDD2DC",
        dim="#7895A3",
        acc="#43D9E6",
        acc_ink="#000000",
        inc="#91CFAC",
        exc="#F47783",
    ),
    ThemeSpec(
        id="moon-orbit",
        label="Moon Orbit",
        bg="#2d2940",
        surface="#353150",
        raised="#403b5e",
        fg="#bfd5fe",
        mut="#d3d1eb",
        dim="#aba9c5",
        acc="#aba7d8",
        acc_ink="#000000",
        inc="#00ffd2",
        exc="#f09489",
    ),
    ThemeSpec(
        id="solitude",
        label="Solitude",
        bg="#101315",
        surface="#161a1d",
        raised="#232a2d",
        fg="#cacccc",
        mut="#adb5bb",
        dim="#919397",
        acc="#a8adb0",
        acc_ink="#000000",
        inc="#9fb99a",
        exc="#e16f56",
    ),
    ThemeSpec(
        id="vantablack",
        label="Vantablack",
        bg="#000000",
        surface="#090909",
        raised="#1a1a1a",
        fg="#ffffff",
        mut="#ececec",
        dim="#828282",
        acc="#cecece",
        acc_ink="#000000",
        inc="#8fcf9e",
        exc="#ef7b6b",
    ),
    ThemeSpec(
        id="kanagawa",
        label="Kanagawa",
        bg="#1f1f28",
        surface="#272733",
        raised="#363646",
        fg="#dcd7ba",
        mut="#cfc8a0",
        dim="#a1a09a",
        acc="#86a2da",
        acc_ink="#000000",
        inc="#98bb6c",
        exc="#f28080",
    ),
    ThemeSpec(
        id="paper-blue",
        label="Paper Blue",
        bg="#FFFFFF",
        surface="#F4F7FC",
        raised="#E8EEF8",
        fg="#1B2333",
        mut="#2E3850",
        dim="#5B6478",
        acc="#1D4ED8",
        acc_ink="#ffffff",
        inc="#166534",
        exc="#B91C1C",
    ),
    ThemeSpec(
        id="sepia",
        label="Sepia",
        bg="#f4ecd8",
        surface="#fbf5e6",
        raised="#ebe1c8",
        fg="#3b2f22",
        mut="#54443a",
        dim="#6f5f4c",
        acc="#9c4a1a",
        acc_ink="#ffffff",
        inc="#3f6b2a",
        exc="#a8321f",
    ),
    ThemeSpec(
        id="cool-grey",
        label="Cool Grey",
        bg="#f3f5f7",
        surface="#ffffff",
        raised="#e6eaee",
        fg="#1c2127",
        mut="#2f3740",
        dim="#56616d",
        acc="#0f766e",
        acc_ink="#ffffff",
        inc="#1e763b",
        exc="#b42318",
    ),
    ThemeSpec(
        id="catppuccin-latte",
        label="Catppuccin Latte",
        bg="#eff1f5",
        surface="#e6e9ef",
        raised="#ccd0da",
        fg="#3a3c50",
        mut="#383a49",
        dim="#555869",
        acc="#1851c2",
        acc_ink="#ffffff",
        inc="#29661c",
        exc="#b20d30",
    ),
    ThemeSpec(
        id="flexoki-light",
        label="Flexoki Light",
        bg="#FFFCF0",
        surface="#f2efe4",
        raised="#E6E4D9",
        fg="#100F0F",
        mut="#403E3C",
        dim="#656460",
        acc="#205EA6",
        acc_ink="#ffffff",
        inc="#576d09",
        exc="#AF3029",
    ),
    ThemeSpec(
        id="solarized-light",
        label="Solarized Light",
        bg="#fdf6e3",
        surface="#eee8d5",
        raised="#e3dcc3",
        fg="#073642",
        mut="#38464b",
        dim="#506167",
        acc="#a63e12",
        acc_ink="#ffffff",
        inc="#596700",
        exc="#b42927",
    ),
)

# Served name -> (package-relative path under factory/, content type).
ASSETS: Final[dict[str, tuple[str, str]]] = {
    "kit.css": ("hub_ui/kit.css", "text/css; charset=utf-8"),
    "scope.js": ("hub_ui/scope.js", "text/javascript; charset=utf-8"),
    "scope-bar.js": ("hub_ui/scope-bar.js", "text/javascript; charset=utf-8"),
    "chapters.js": ("hub_ui/chapters.js", "text/javascript; charset=utf-8"),
    "shell.js": ("hub_ui/shell.js", "text/javascript; charset=utf-8"),
    "pages/overview.js": ("hub_ui/pages/overview.js", "text/javascript; charset=utf-8"),
    "pages/corpus.js": ("hub_ui/pages/corpus.js", "text/javascript; charset=utf-8"),
    "pages/flow.js": ("hub_ui/pages/flow.js", "text/javascript; charset=utf-8"),
    "pages/lenses.js": ("hub_ui/pages/lenses.js", "text/javascript; charset=utf-8"),
    "pages/explore.js": ("hub_ui/pages/explore.js", "text/javascript; charset=utf-8"),
    "pages/graph.js": ("hub_ui/pages/graph.js", "text/javascript; charset=utf-8"),
    "pages/landscape.js": ("hub_ui/pages/landscape.js", "text/javascript; charset=utf-8"),
    "pages/ideas.js": ("hub_ui/pages/ideas.js", "text/javascript; charset=utf-8"),
    "pages/miners.js": ("hub_ui/pages/miners.js", "text/javascript; charset=utf-8"),
    "pages/data.js": ("hub_ui/pages/data.js", "text/javascript; charset=utf-8"),
    "pages/findings.js": ("hub_ui/pages/findings.js", "text/javascript; charset=utf-8"),
    "pages/contradictions.js": (
        "hub_ui/pages/contradictions.js",
        "text/javascript; charset=utf-8",
    ),
    "pages/chat.js": ("hub_ui/pages/chat.js", "text/javascript; charset=utf-8"),
    "pages/hypotheses.js": ("hub_ui/pages/hypotheses.js", "text/javascript; charset=utf-8"),
    "pages/living.js": ("hub_ui/pages/living.js", "text/javascript; charset=utf-8"),
    "pages/kit.js": ("hub_ui/pages/kit.js", "text/javascript; charset=utf-8"),
    "pages/protocol.js": ("hub_ui/pages/protocol.js", "text/javascript; charset=utf-8"),
    "pages/pipeline.js": ("hub_ui/pages/pipeline.js", "text/javascript; charset=utf-8"),
    "pages/sources.js": ("hub_ui/pages/sources.js", "text/javascript; charset=utf-8"),
    "pages/method.js": ("hub_ui/pages/method.js", "text/javascript; charset=utf-8"),
    "pages/costs.js": ("hub_ui/pages/costs.js", "text/javascript; charset=utf-8"),
    "pages/intuition.js": ("hub_ui/pages/intuition.js", "text/javascript; charset=utf-8"),
    "pages/write.js": ("hub_ui/pages/write.js", "text/javascript; charset=utf-8"),
    "pages/platform.js": ("hub_ui/pages/platform.js", "text/javascript; charset=utf-8"),
    "pages/levels.js": ("hub_ui/pages/levels.js", "text/javascript; charset=utf-8"),
    "pages/learn.js": ("hub_ui/pages/learn.js", "text/javascript; charset=utf-8"),
    "pages/leaderboard.js": ("hub_ui/pages/leaderboard.js", "text/javascript; charset=utf-8"),
    "fonts/inter-latin.woff2": ("hub_ui/fonts/inter-latin.woff2", "font/woff2"),
    "fonts/newsreader-latin-roman.woff2": (
        "hub_ui/fonts/newsreader-latin-roman.woff2",
        "font/woff2",
    ),
    "fonts/newsreader-latin-italic.woff2": (
        "hub_ui/fonts/newsreader-latin-italic.woff2",
        "font/woff2",
    ),
    "fonts/jetbrains-mono-latin.woff2": (
        "hub_ui/fonts/jetbrains-mono-latin.woff2",
        "font/woff2",
    ),
}

_SLOT_TEXT: Final = (
    "One of the fields the project's miners record for each paper (see the Miners page)."
)
_SLOTS: Final = ("technique", "architecture", "span", "human")
"""The four glossary keys the Explore strip and the lenses read, in the order of the strip."""

# Plain definitions behind dotted terms. Key: (short title, definition).
GLOSSARY: Final[dict[str, tuple[str, str]]] = {
    "included": (
        "Included",
        "A paper that passed every screening step: title and abstract, then full text. "
        "These are the papers the review is about.",
    ),
    "mined": (
        "Read in full",
        "A paper whose full text a miner has read and recorded fields for, each with the "
        "sentence it was based on. Usually close to the included set; the Flow page lists "
        "every difference by id.",
    ),
    "miner": (
        "Miner",
        "An extraction agent that reads a paper and records set fields, each with a "
        "quotation from the paper. A miner records; it does not judge inclusion.",
    ),
    "layer": (
        "Layer",
        "How central a paper is to the review question, on the project's own scale of layers: "
        "from the papers at the centre to related work.",
    ),
    "human": ("Field", _SLOT_TEXT),
    "technique": ("Field", _SLOT_TEXT),
    "architecture": ("Field", _SLOT_TEXT),
    "span": ("Field", _SLOT_TEXT),
    "cic": (
        "Cited here",
        "How many other papers in this review cite it. A measure of influence inside the "
        "corpus, not worldwide citations.",
    ),
    "quote": (
        "Evidence",
        "The sentence from the paper that the miner used to set a value. Every value carries one.",
    ),
    "prisma": (
        "PRISMA flow",
        "The standard way to report a systematic review: how many records were found, "
        "removed, screened, excluded (and why) and included.",
    ),
    "screened": (
        "Screened",
        "Records checked against the inclusion criteria, first on title and abstract, then "
        "on the full text.",
    ),
    "duplicates": (
        "Duplicates",
        "The same paper found more than once (in two databases, or as two versions). Kept once.",
    ),
    "cap": (
        "Rapid-review cap",
        "To keep the review feasible, full texts were sought only for the highest-ranked "
        "records; the rest are reported as not sought, not as excluded.",
    ),
    "notretrieved": (
        "Not retrieved",
        "A full text was sought but no copy could be obtained (no open-access PDF, no arXiv "
        "source).",
    ),
    "criteria": (
        "Exclusion criteria",
        "The protocol's reasons to exclude a record, each with an EX-prefixed id. Each "
        "excluded record carries exactly one.",
    ),
    "protocol": (
        "Protocol",
        "The registered plan of the review: question, sources, criteria and stop rules. "
        "Changes are recorded as amendments.",
    ),
    "stoprule": (
        "Stop rule",
        "Screening of a ranked list stops after the run of consecutive exclusions the protocol "
        "sets; the unscreened rest is reported, not hidden.",
    ),
    "dna": (
        "Paper DNA",
        "A strip of colours, one per field the project's miners record, then layer and "
        "half-year. Similar strips mean similar papers.",
    ),
    "similar": (
        "Similar",
        "Papers ranked by how many field values they share with this one, plus how many "
        "cited papers they share. A plain count; no model is involved.",
    ),
    "gap": (
        "Gap",
        "A combination no paper has. Ranked by how many papers we would expect there if the "
        "two fields were unrelated.",
    ),
    "passA": (
        "First reading",
        "Pass A: a miner reads every paper in scope and records its fields with quotes.",
    ),
    "passB": (
        "Check reading",
        "Pass B: a second, independent reading of a sample of papers, usually by a different "
        "model, to test pass A.",
    ),
    "agreement": (
        "Agreement",
        "Share of checked papers where both readings recorded the same value. Exact matching "
        "here; it understates agreement on free-text fields.",
    ),
    "hole": (
        "Hole",
        "A paper the miner read but left a field empty or gave a gap value ("
        + ", ".join(sorted(GAP_VALUES))
        + ") instead of a finding.",
    ),
}


def project_glossary(
    facets: Sequence[Mapping[str, Any]], layers: Sequence[str]
) -> dict[str, tuple[str, str]]:
    """GLOSSARY with the project's own wording where its data has some.

    `facets` are the payload facets (`key`, `label`, `description`, Month last); `layers` the layer
    names its works carry. The four slot terms take the label and description of the facet at their
    place (the facet with their own key, else the first facets in order); the miner, layer and strip
    terms name the project's facets and layers. Anything the project does not have keeps the generic
    text, so no other project's topic appears."""
    own = [f for f in facets if f.get("key") != "year"]
    keys = [str(f["key"]) for f in own]
    by_key = {str(f["key"]): f for f in own}
    aliases = {} if any(k in keys for k in _SLOTS) else dict(zip(_SLOTS, keys, strict=False))
    out = dict(GLOSSARY)
    labels: list[str] = []
    for slot in _SLOTS:
        facet = by_key.get(aliases.get(slot, slot))
        if facet is None:
            continue
        label = str(facet.get("label") or slot)
        labels.append(label)
        desc = str(facet.get("description") or "").strip()
        out[slot] = (label, desc or f"A field the project's miners record for each paper: {label}.")
    if own:
        names = ", ".join(str(f.get("label") or f["key"]).lower() for f in own[:3])
        out["miner"] = (
            "Miner",
            f"An extraction agent that reads a paper and records set fields ({names}, …), each "
            "with a quotation from the paper. A miner records; it does not judge inclusion.",
        )
    if labels:
        out["dna"] = (
            "Paper DNA",
            f"A strip of colours, one per field: {', '.join(x.lower() for x in labels)}, layer "
            "and half-year. Similar strips mean similar papers.",
        )
    named = [x for x in layers if x and x != "unlayered"]
    if named:
        out["layer"] = (
            "Layer",
            "How central a paper is to the review question, on this project's own scale: "
            + ", ".join(named)
            + ".",
        )
    return out


# Human label for a coded value (one term per concept, shared with the pages).
LABELS: Final[dict[str, str]] = {
    "multi-agent": "Multi-agent",
    "retrieval-grounding": "Retrieval / grounding",
    "iterative-loop": "Iterative loop",
    "tree-search": "Tree search",
    "code-execution-tools": "Code execution & tools",
    "evolutionary-search": "Evolutionary search",
    "training-finetuning-rl": "Training / fine-tuning / RL",
    "memory-skills": "Memory & skills",
    "prompting-single-llm": "Prompting a single LLM",
    "symbolic-regression": "Symbolic regression",
    "formal-verification": "Formal verification",
    "staged-pipeline": "Staged pipeline",
    "multi-agent-roles": "Multi-agent roles",
    "hierarchical": "Hierarchical",
    "interactive-copilot": "Interactive copilot",
    "environment-sandbox": "Environment / sandbox",
    "tool-integration": "Tool integration",
    "single-agent": "Single agent",
    "experiment-to-analysis": "Experiment → analysis",
    "ideation-to-experiment": "Ideation → experiment",
    "not-determinable": "Not determinable",
    "single-component": "Single component",
    "full-lifecycle": "Full lifecycle",
    "other": "Other",
}


@dataclass(frozen=True)
class PageSpec:
    """One hub page: its id, human title, page script (a served asset name) and payload names."""

    id: str
    title: str
    script: str
    payloads: tuple[str, ...]


PAGES: Final[dict[str, PageSpec]] = {
    "protocol": PageSpec("protocol", "Protocol", "pages/protocol.js", ("shell", "protocol")),
    "levels": PageSpec("levels", "How this study runs", "pages/levels.js", ("shell", "levels")),
    "overview": PageSpec("overview", "Overview", "pages/overview.js", ("shell", "overview")),
    "pipeline": PageSpec("pipeline", "Pipeline", "pages/pipeline.js", ("shell", "pipeline")),
    "corpus": PageSpec("corpus", "Corpus", "pages/corpus.js", ("shell", "corpus")),
    "flow": PageSpec("flow", "Flow", "pages/flow.js", ("shell", "flow", "screening", "journeys")),
    "lenses": PageSpec("lenses", "Lenses", "pages/lenses.js", ("shell", "lenses")),
    "explore": PageSpec("explore", "Explore", "pages/explore.js", ("shell", "explore")),
    "graph": PageSpec("graph", "Graph", "pages/graph.js", ("shell", "graph")),
    "ideas": PageSpec("ideas", "Ideas", "pages/ideas.js", ("shell", "ideas")),
    "landscape": PageSpec(
        "landscape",
        "Landscape",
        "pages/landscape.js",
        ("shell", "landscape", "landscape_uses"),
    ),
    "sources": PageSpec("sources", "Sources", "pages/sources.js", ("shell", "sources")),
    "method": PageSpec(
        "method",
        "Method",
        "pages/method.js",
        ("shell", "method", "pipeline", "sources", "protocol", "screening", "mining"),
    ),
    "miners": PageSpec("miners", "Miners", "pages/miners.js", ("shell", "mining")),
    "data": PageSpec("data", "Extracted data", "pages/data.js", ("shell", "mining")),
    "leaderboard": PageSpec(
        "leaderboard", "Leaderboard", "pages/leaderboard.js", ("shell", "leaderboard")
    ),
    "findings": PageSpec("findings", "Findings", "pages/findings.js", ("shell", "findings")),
    "contradictions": PageSpec(
        "contradictions",
        "Contradictions",
        "pages/contradictions.js",
        ("shell", "contradictions"),
    ),
    "chat": PageSpec("chat", "Chat", "pages/chat.js", ("shell", "chat")),
    "hypotheses": PageSpec(
        "hypotheses", "Hypotheses", "pages/hypotheses.js", ("shell", "hypotheses")
    ),
    "write": PageSpec("write", "Write & export", "pages/write.js", ("shell", "write")),
    "living": PageSpec("living", "Living review", "pages/living.js", ("shell", "living")),
    "costs": PageSpec("costs", "Costs & runs", "pages/costs.js", ("shell", "costs")),
    "intuition": PageSpec("intuition", "Intuition", "pages/intuition.js", ("shell", "intuition")),
    "platform": PageSpec("platform", "Platform", "pages/platform.js", ("shell", "platform")),
    "learn": PageSpec("learn", "Start here", "pages/learn.js", ("shell", "learn")),
    "kit": PageSpec("kit", "Brand kit", "pages/kit.js", ("shell",)),
}


def page_html(
    page: str,
    title: str,
    scripts: Sequence[str],
    payloads: Sequence[str],
    asset_version: str,
    *,
    static_data: bool = True,
) -> str:
    """The static HTML of a page: kit.css, payload scripts, scope scripts, shell.js, `scripts`.

    Every URL is relative (`assets/<name>?v=<version>`, `data/<name>.js`), so the file works
    from file:// and under the server. With `static_data` the payloads load as `data/<name>.js`
    scripts that set `window.HUB_DATA[name]`; without it nothing is preloaded and
    `HUB.load(names)` fetches `data/<name>.json`. Page scripts call `HUB.load` either way."""
    v = html.escape(asset_version, quote=True)
    data = (
        [f'<script src="data/{html.escape(n, quote=True)}.js"></script>' for n in payloads]
        if static_data
        else []
    )
    assets = [
        f'<script src="assets/scope.js?v={v}"></script>',
        f'<script src="assets/scope-bar.js?v={v}"></script>',
        f'<script src="assets/chapters.js?v={v}"></script>',
        f'<script src="assets/shell.js?v={v}"></script>',
    ] + [f'<script src="assets/{html.escape(s, quote=True)}?v={v}"></script>' for s in scripts]
    page_map = html.escape(
        json.dumps({p.id: [n for n in p.payloads if n != "shell"] for p in PAGES.values()}),
        quote=True,
    )
    return (
        "<!doctype html>\n"
        f'<html lang="en" data-theme="dark" data-hub-pages=\'{page_map}\'>\n'
        '<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(title)}</title>\n"
        f'<link rel="stylesheet" href="assets/kit.css?v={v}">\n</head>\n<body>\n'
        "<noscript>This page needs JavaScript.</noscript>\n"
        + "\n".join(data + assets)
        + "\n</body>\n</html>\n"
    )


def asset_bytes(name: str) -> bytes:
    """Return the bytes of a registered asset. Raises KeyError for an unknown name."""
    if name not in ASSETS:
        raise KeyError(name)
    rel = ASSETS[name][0]
    return resources.files("factory").joinpath(*rel.split("/")).read_bytes()


def asset_version() -> str:
    """Twelve hex digits of sha256 over every asset name and its bytes, in name order.

    Changes exactly when a served file changes; safe to use in an immutable URL.
    """
    digest = hashlib.sha256()
    for name in sorted(ASSETS):
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(asset_bytes(name))
        digest.update(b"\0")
    return digest.hexdigest()[:12]


def _channel(hex_value: str) -> float:
    value = int(hex_value, 16) / 255.0
    if value <= 0.03928:
        return value / 12.92
    return float(((value + 0.055) / 1.055) ** 2.4)


def _luminance(hex_value: str) -> float:
    body = hex_value[1:]
    if len(body) == 3:
        body = "".join(ch * 2 for ch in body)
    red, green, blue = (_channel(body[i : i + 2]) for i in (0, 2, 4))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """WCAG 2 contrast ratio between two colours given as #rgb or #rrggbb.

    Symmetric in its arguments; ranges from 1.0 (identical) to 21.0 (black on white).
    Raises ValueError for any other notation.
    """
    for value in (fg_hex, bg_hex):
        if not _HEX.match(value):
            raise ValueError(f"not a #rgb or #rrggbb colour: {value!r}")
    lum_a = _luminance(fg_hex)
    lum_b = _luminance(bg_hex)
    light, dark = max(lum_a, lum_b), min(lum_a, lum_b)
    return (light + 0.05) / (dark + 0.05)
