"""The repository map (scripts/repo_map.py): built from source on a small fixture repo."""

import importlib.util
import json
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "repo_map.py"
spec = importlib.util.spec_from_file_location("repo_map", SCRIPT)
assert spec and spec.loader
repo_map = importlib.util.module_from_spec(spec)
spec.loader.exec_module(repo_map)

ROUTES = """from fastapi import APIRouter
router = APIRouter(prefix="/orders")

@router.get("/{order_id}")
async def one(order_id): ...

@router.post("")
async def make(): ...
"""
MODELS = 'class Order:\n    __tablename__ = "orders"\n'


def write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def fixture(root: Path) -> None:
    write(root, "apps/api/app/modules/orders/routes.py", ROUTES + "# TODO later\n")
    write(root, "apps/api/app/modules/orders/models.py", MODELS)
    write(root, "apps/api/app/modules/billing/service.py", "x = 1\n")
    write(
        root, "apps/api/tests/unit/test_orders_flow.py", "from app.modules.orders import routes\n"
    )
    write(root, "apps/api/migrations/versions/0001_first.py", "")
    write(root, "apps/web/src/features/orders/page.tsx", "")
    write(
        root,
        ".github/workflows/checks.yml",
        "name: c\njobs:\n  unit:\n    x: 1\n  lint:\n    x: 1\n",
    )


def test_routes_and_tables_are_read_from_the_code(tmp_path):
    fixture(tmp_path)
    built = repo_map.build(tmp_path)
    orders = next(m for m in built["modules"] if m["name"] == "orders")
    assert [(r["method"], r["path"]) for r in orders["routes"]] == [
        ("POST", "/orders"),
        ("GET", "/orders/{order_id}"),
    ]
    assert orders["tables"][0]["table"] == "orders" and orders["open_markers"] == 1
    assert orders["tests"] == ["apps/api/tests/unit/test_orders_flow.py"]
    assert built["web_features"] == ["orders"] and built["ci"] == {"checks.yml": ["unit", "lint"]}
    assert built["totals"] == {"modules": 2, "routes": 2, "tables": 1}


def test_search_finds_routes_tables_and_modules_and_is_case_blind(tmp_path):
    fixture(tmp_path)
    built = repo_map.build(tmp_path)
    kinds = {(h["kind"], h["name"]) for h in repo_map.search(built, "ORDER")}
    assert ("module", "orders") in kinds and ("table", "orders") in kinds
    assert ("route", "POST /orders") in kinds and ("web feature", "orders") in kinds
    assert repo_map.search(built, "  ") == [] and repo_map.search(built, "zzz-none") == []


def test_output_is_deterministic_and_a_syntax_error_does_not_stop_the_build(tmp_path):
    fixture(tmp_path)
    write(tmp_path, "apps/api/app/modules/orders/broken.py", "APIRouter(\n")
    first = json.dumps(repo_map.build(tmp_path))
    assert first == json.dumps(repo_map.build(tmp_path))
    text = repo_map.render(repo_map.build(tmp_path))
    assert "| orders |" in text and "Modules with no test file naming them: billing." in text


def test_build_command_writes_both_files(tmp_path):
    fixture(tmp_path)
    assert repo_map.main(["build", "--root", str(tmp_path), "--out", "out"]) == 0
    assert (tmp_path / "out" / "repo-map.json").is_file()
    assert (
        (tmp_path / "out" / "repo-map.md").read_text(encoding="utf8").startswith("# Repository map")
    )
