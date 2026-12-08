"""A read-only health scan of this repository (section 9 of the intelligence brief).

Four plain checks, stdlib only, no network and no model, so it is safe to run anywhere (a laptop,
CI, a cron):

* open markers: TODO, FIXME, XXX and HACK, counted per file;
* stale doc references: a path written in backticks in a Markdown file that no longer exists;
* duplicated code: functions in `apps/api/app` whose bodies are identical after names and
  docstrings are ignored;
* committed secrets: lines that look like a live key or password. The report names the file, the
  line and the kind, never the value.

Usage (from the repo root):  python apps/api/scripts/repo_health.py [--json] [--root PATH]
Exit code 1 only when a possible secret is found outside test files, so a pipeline can fail on
it. Everything else is advice: a person decides what to do about it.
"""

import argparse
import ast
import hashlib
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".next",
    "dist",
    "build",
    ".cache",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}
TEXT_SUFFIXES = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".mjs",
    ".md",
    ".json",
    ".yml",
    ".yaml",
    ".sh",
    ".sql",
}
MARKER = re.compile(r"\b(TODO|FIXME|XXX|HACK)\b")
DOC_PATH = re.compile(r"`([A-Za-z0-9_.\-/]+/[A-Za-z0-9_.\-/]*\.[A-Za-z0-9]{1,5})`")
MIN_DUPLICATE_LINES = 8
MAX_LISTED = 25
SECRET_KINDS = {
    "api key (sk-)": re.compile(r"\bsk-[A-Za-z0-9_\-]{24,}"),
    "tavily key": re.compile(r"\btvly-[A-Za-z0-9]{16,}"),
    "aws access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "private key block": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "database url with password": re.compile(r"postgres(?:ql)?(?:\+\w+)?://[^\s:@/]+:[^\s@/]{6,}@"),
}
PLACEHOLDER = re.compile(r"(example|placeholder|changeme|your[-_ ]|xxxx|\*\*\*|<[a-z_ ]+>)", re.I)


def files(root: Path, suffixes: set[str] = TEXT_SUFFIXES) -> list[Path]:
    found: list[Path] = []
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]  # never walk into them
        found += [Path(folder) / n for n in names if Path(n).suffix in suffixes]
    return sorted(found)


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def open_markers(root: Path) -> dict[str, int]:
    counts: dict[str, int] = {}
    for path in files(root):
        if path.suffix == ".json" or path.name == "repo_health.py":
            continue
        n = len(MARKER.findall(read(path)))
        if n:
            counts[rel(root, path)] = n
    return dict(sorted(counts.items(), key=lambda kv: -kv[1]))


IGNORED_REFS = (".env", ".venv/", "node_modules/", ".cache/", ".next/", "snapshot/")
# Things a doc may name that are not committed on purpose: the spec PDFs, local env files, test
# result files and a "00NN" style placeholder.
NOT_COMMITTED = re.compile(r"\.pdf$|\.env(\.\w+)?$|results\.xml$|00NN")


def stale_doc_refs(root: Path) -> list[dict[str, str]]:
    """Doc paths that match no file anywhere in the repository (a path written relative to a
    sub-folder, like `access/permissions.py`, counts as found when any file ends with it)."""
    every = {
        rel(root, p) for p in files(root, {s for s in TEXT_SUFFIXES} | {".css", ".svg", ".txt"})
    }
    stale: list[dict[str, str]] = []
    for doc in files(root, {".md"}):
        for target in sorted(set(DOC_PATH.findall(read(doc)))):
            if re.search(r"[*<>{}$]|^https?:|\.\.\.", target) or target.startswith("~"):
                continue
            if NOT_COMMITTED.search(target) or target.startswith(IGNORED_REFS):
                continue
            wanted = target.removeprefix("./")
            if (root / wanted).exists() or any(
                f == wanted or f.endswith("/" + wanted) for f in every
            ):
                continue
            stale.append({"doc": rel(root, doc), "missing": target})
    return stale


def _normalised(node: ast.AST) -> str:
    """The function's shape without its name, docstring or location."""
    clone = ast.parse(ast.unparse(node)).body[0]
    assert isinstance(clone, ast.FunctionDef | ast.AsyncFunctionDef)
    clone.name = "f"
    body = clone.body
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(getattr(body[0], "value", None), ast.Constant)
    ):
        clone.body = body[1:] or [ast.Pass()]
    return ast.dump(clone, annotate_fields=False)


def duplicate_functions(root: Path) -> list[list[str]]:
    groups: dict[str, list[str]] = defaultdict(list)
    app = root / "apps" / "api" / "app"
    for path in files(app if app.exists() else root, {".py"}):
        try:
            tree = ast.parse(read(path))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            if (node.end_lineno or node.lineno) - node.lineno + 1 < MIN_DUPLICATE_LINES:
                continue
            digest = hashlib.sha1(_normalised(node).encode()).hexdigest()
            groups[digest].append(f"{rel(root, path)}:{node.lineno} {node.name}")
    return sorted((g for g in groups.values() if len(g) > 1), key=lambda g: -len(g))


LOCAL_DB = re.compile(r"://[^/@]*@(?:localhost|127\.0\.0\.1|db|postgres)[:/]")


def is_test_path(name: str) -> bool:
    return "/tests/" in "/" + name or name.endswith(("conftest.py", ".test.ts", ".test.tsx"))


def possible_secrets(root: Path) -> list[dict[str, Any]]:
    """Lines that look like a live key. A hit in a test file is marked `test`: fake keys live
    there on purpose, so only the others fail the exit code. A local database URL is not a hit."""
    hits: list[dict[str, Any]] = []
    for path in files(root):
        name = rel(root, path)
        for number, line in enumerate(read(path).splitlines(), 1):
            if PLACEHOLDER.search(line) or LOCAL_DB.search(line):
                continue
            for kind, pattern in SECRET_KINDS.items():
                if pattern.search(line):
                    hits.append(
                        {"file": name, "line": number, "kind": kind, "test": is_test_path(name)}
                    )
    return hits


def scan(root: Path) -> dict[str, Any]:
    return {
        "open_markers": open_markers(root),
        "stale_doc_refs": stale_doc_refs(root),
        "duplicate_functions": duplicate_functions(root),
        "possible_secrets": possible_secrets(root),
    }


def render(report: dict[str, Any]) -> str:
    markers = report["open_markers"]
    stale = report["stale_doc_refs"]
    dupes = report["duplicate_functions"]
    secrets = report["possible_secrets"]
    out = ["# Repository health", ""]
    out.append(f"- Open markers: {sum(markers.values())} in {len(markers)} files")
    out.append(f"- Doc references to files that no longer exist: {len(stale)}")
    out.append(f"- Groups of identical functions: {len(dupes)}")
    live = [h for h in secrets if not h["test"]]
    out.append(
        f"- Possible committed secrets: {len(live)} (plus {len(secrets) - len(live)} in test files)"
    )
    if live:
        out += ["", "## Possible secrets (value not shown)"]
        out += [f"- {s['file']}:{s['line']} {s['kind']}" for s in live[:MAX_LISTED]]
    if stale:
        out += ["", "## Stale doc references"]
        out += [f"- {s['doc']}: `{s['missing']}`" for s in stale[:MAX_LISTED]]
    if dupes:
        out += ["", "## Identical functions"]
        out += ["- " + " = ".join(group) for group in dupes[:MAX_LISTED]]
    if markers:
        out += ["", "## Files with the most open markers"]
        out += [f"- {name}: {n}" for name, n in list(markers.items())[:MAX_LISTED]]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = scan(Path(args.root).resolve())
    sys.stdout.write(json.dumps(report, indent=2) + "\n" if args.json else render(report))
    return 1 if any(not h["test"] for h in report["possible_secrets"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
