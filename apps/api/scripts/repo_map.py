"""A searchable map of this repository, built from the source (section 5 of the intelligence brief).

The map is read from the code, never from a README: for every backend module it lists the API
routes (from the router decorators), the database tables (from `__tablename__`), the tests that
import it, the open markers, and how big it is; plus the migrations, the web feature folders and
the CI jobs. Stdlib only, read-only, no network, no model. Nothing here is ever shown to a
customer: it is a staff and engineering aid.

Usage (from the repo root):
  python apps/api/scripts/repo_map.py build [--root PATH] [--out DIR]   writes the map files
  python apps/api/scripts/repo_map.py search TERM [--root PATH]         finds routes, tables, modules
The output is deterministic (no timestamps), so a diff shows what really changed.
"""

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from repo_health import MARKER, files, read, rel  # noqa: E402  (same folder, no package)

HTTP_METHODS = {"get", "post", "put", "patch", "delete"}
MAX_SEARCH = 40


def _router_prefix(tree: ast.Module) -> str:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "APIRouter":
            for keyword in node.keywords:
                if keyword.arg == "prefix" and isinstance(keyword.value, ast.Constant):
                    return str(keyword.value.value)
    return ""


def routes_of(source: str) -> list[dict[str, str]]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    prefix = _router_prefix(tree)
    found: list[dict[str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        for decorator in node.decorator_list:
            if (
                isinstance(decorator, ast.Call)
                and isinstance(decorator.func, ast.Attribute)
                and decorator.func.attr in HTTP_METHODS
                and decorator.args
                and isinstance(decorator.args[0], ast.Constant)
            ):
                path = prefix + str(decorator.args[0].value)
                found.append({"method": decorator.func.attr.upper(), "path": path})
    return sorted(found, key=lambda r: (r["path"], r["method"]))


def tables_of(source: str) -> list[dict[str, str]]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for item in node.body:
            if (
                isinstance(item, ast.Assign)
                and any(getattr(t, "id", "") == "__tablename__" for t in item.targets)
                and isinstance(item.value, ast.Constant)
            ):
                found.append({"table": str(item.value.value), "model": node.name})
    return sorted(found, key=lambda t: t["table"])


def _module(root: Path, folder: Path, test_text: dict[str, str]) -> dict[str, Any]:
    name = folder.name
    py_files = sorted(files(folder, {".py"}))
    routes: list[dict[str, str]] = []
    tables: list[dict[str, str]] = []
    markers = lines = 0
    for path in py_files:
        text = read(path)
        lines += text.count("\n") + 1
        markers += len(MARKER.findall(text))
        if "APIRouter" in text:
            routes += [{**r, "file": rel(root, path)} for r in routes_of(text)]
        if "__tablename__" in text:
            tables += [{**t, "file": rel(root, path)} for t in tables_of(text)]
    needle = f"app.modules.{name}"
    tests = sorted(
        test for test, text in test_text.items() if needle in text or f"test_{name}" in test
    )
    return {
        "name": name,
        "files": len(py_files),
        "lines": lines,
        "open_markers": markers,
        "routes": routes,
        "tables": tables,
        "tests": tests,
    }


def _ci_jobs(root: Path) -> dict[str, list[str]]:
    jobs: dict[str, list[str]] = {}
    folder = root / ".github" / "workflows"
    if not folder.is_dir():
        return jobs
    for path in sorted(folder.glob("*.y*ml")):
        text = read(path)
        block = text.split("\njobs:", 1)
        found = re.findall(r"^  ([A-Za-z0-9_-]+):\s*$", block[1], re.M) if len(block) == 2 else []
        jobs[path.name] = found
    return jobs


def build(root: Path) -> dict[str, Any]:
    api = root / "apps" / "api"
    tests_dir = api / "tests"
    test_text = (
        {rel(root, p): read(p) for p in files(tests_dir, {".py"})} if tests_dir.is_dir() else {}
    )
    modules_dir = api / "app" / "modules"
    modules = (
        [
            _module(root, d, test_text)
            for d in sorted(modules_dir.iterdir())
            if d.is_dir() and d.name != "__pycache__"
        ]
        if modules_dir.is_dir()
        else []
    )
    migrations_dir = api / "migrations" / "versions"
    migrations = (
        sorted(p.stem for p in migrations_dir.glob("*.py")) if migrations_dir.is_dir() else []
    )
    features_dir = root / "apps" / "web" / "src" / "features"
    features = (
        sorted(d.name for d in features_dir.iterdir() if d.is_dir())
        if features_dir.is_dir()
        else []
    )
    return {
        "modules": modules,
        "migrations": {"count": len(migrations), "latest": migrations[-5:]},
        "web_features": features,
        "ci": _ci_jobs(root),
        "totals": {
            "modules": len(modules),
            "routes": sum(len(m["routes"]) for m in modules),
            "tables": sum(len(m["tables"]) for m in modules),
        },
    }


def search(repo_map: dict[str, Any], term: str) -> list[dict[str, str]]:
    needle = term.strip().casefold()
    if not needle:
        return []
    hits: list[dict[str, str]] = []
    for module in repo_map["modules"]:
        if needle in module["name"].casefold():
            hits.append({"kind": "module", "name": module["name"], "where": module["name"]})
        for route in module["routes"]:
            if needle in route["path"].casefold():
                label = f"{route['method']} {route['path']}"
                hits.append({"kind": "route", "name": label, "where": route["file"]})
        for table in module["tables"]:
            if needle in table["table"].casefold() or needle in table["model"].casefold():
                hits.append({"kind": "table", "name": table["table"], "where": table["file"]})
        for test in module["tests"]:
            if needle in test.casefold():
                hits.append({"kind": "test", "name": test, "where": module["name"]})
    for feature in repo_map["web_features"]:
        if needle in feature.casefold():
            hits.append({"kind": "web feature", "name": feature, "where": "apps/web/src/features"})
    for name in repo_map["migrations"]["latest"]:
        if needle in name.casefold():
            hits.append({"kind": "migration", "name": name, "where": "apps/api/migrations"})
    return hits[:MAX_SEARCH]


def render(repo_map: dict[str, Any]) -> str:
    totals = repo_map["totals"]
    out = [
        "# Repository map",
        "",
        "Generated from the source by `apps/api/scripts/repo_map.py`. Do not edit by hand.",
        "",
        f"{totals['modules']} backend modules, {totals['routes']} API routes, "
        f"{totals['tables']} database tables, {repo_map['migrations']['count']} migrations.",
        "",
        "| Module | Files | Lines | Routes | Tables | Tests | Open markers |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for m in repo_map["modules"]:
        out.append(
            f"| {m['name']} | {m['files']} | {m['lines']} | {len(m['routes'])} | "
            f"{len(m['tables'])} | {len(m['tests'])} | {m['open_markers']} |"
        )
    no_tests = [m["name"] for m in repo_map["modules"] if not m["tests"] and m["files"]]
    out += ["", f"Modules with no test file naming them: {', '.join(no_tests) or 'none'}.", ""]
    out.append("Latest migrations: " + ", ".join(repo_map["migrations"]["latest"]) + ".")
    out.append("")
    out.append("CI jobs: " + "; ".join(f"{k}: {', '.join(v)}" for k, v in repo_map["ci"].items()))
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("build", "search"):
        p = sub.add_parser(name)
        p.add_argument("--root", default=".")
        if name == "build":
            p.add_argument("--out", default="docs/pi-saas")
        else:
            p.add_argument("term")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    repo_map = build(root)
    if args.command == "search":
        for hit in search(repo_map, args.term):
            print(f"{hit['kind']:<12} {hit['name']}  ({hit['where']})")
        return 0
    out = root / args.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "repo-map.json").write_text(json.dumps(repo_map, indent=1) + "\n", encoding="utf8")
    (out / "repo-map.md").write_text(render(repo_map), encoding="utf8")
    print(f"wrote {out / 'repo-map.json'} and {out / 'repo-map.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
