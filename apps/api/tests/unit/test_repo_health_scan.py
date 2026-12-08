"""The repository health scan (scripts/repo_health.py): each check on a small fixture repo."""

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "repo_health.py"
spec = importlib.util.spec_from_file_location("repo_health", SCRIPT)
assert spec and spec.loader
health = importlib.util.module_from_spec(spec)
spec.loader.exec_module(health)

BODY = "    total = 0\n" + "".join(f"    total += {i}\n" for i in range(10)) + "    return total\n"


def write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_markers_are_counted_per_file(tmp_path):
    write(tmp_path, "a.py", "# TODO one\n# FIXME two\nx = 1\n")
    write(tmp_path, "b.md", "nothing here\n")
    write(tmp_path, "node_modules/c.js", "// TODO ignored\n")
    assert health.open_markers(tmp_path) == {"a.py": 2}


def test_a_doc_path_that_no_longer_exists_is_reported(tmp_path):
    write(tmp_path, "src/real.py", "x = 1\n")
    write(
        tmp_path,
        "docs/guide.md",
        "See `src/real.py` and `src/gone.py` and `https://x.dev/a/b.html` and `src/*.py`.\n",
    )
    assert health.stale_doc_refs(tmp_path) == [{"doc": "docs/guide.md", "missing": "src/gone.py"}]


def test_identical_functions_are_grouped_whatever_their_name(tmp_path):
    app = "apps/api/app"
    write(tmp_path, f"{app}/one.py", f"def alpha(a):\n    '''doc'''\n{BODY}")
    write(tmp_path, f"{app}/two.py", f"def beta(a):\n{BODY}")
    write(
        tmp_path, f"{app}/three.py", "def tiny(a):\n    return a\n\ndef tiny2(a):\n    return a\n"
    )
    groups = health.duplicate_functions(tmp_path)
    assert len(groups) == 1 and len(groups[0]) == 2
    assert any("one.py" in g and "alpha" in g for g in groups[0])


def test_a_secret_is_reported_without_its_value_and_placeholders_are_not(tmp_path):
    fake = "sk-" + "a1b2c3d4" * 4
    write(tmp_path, "cfg.py", f'KEY = "{fake}"\nOTHER = "sk-your-key-here-xxxxxxxxxxxxxxxxxxxx"\n')
    hits = health.possible_secrets(tmp_path)
    assert hits == [{"file": "cfg.py", "line": 1, "kind": "api key (sk-)", "test": False}]
    assert fake not in health.render(health.scan(tmp_path))


def test_exit_code_fails_only_on_a_secret(tmp_path, capsys):
    write(tmp_path, "a.py", "# TODO later\n")
    assert health.main(["--root", str(tmp_path)]) == 0
    write(tmp_path, "b.py", 'k = "' + "AKIA" + "ABCDEFGHIJKLMNOP" + '"\n')
    assert health.main(["--root", str(tmp_path), "--json"]) == 1
    assert '"possible_secrets"' in capsys.readouterr().out


NL = chr(10)


def test_a_fake_key_in_a_test_file_does_not_fail_and_a_local_database_url_is_not_a_hit(tmp_path):
    write(tmp_path, "tests/t.py", 'k = "sk-' + "z9y8x7w6" * 4 + '"' + NL)
    write(tmp_path, "ci.yml", "url: postgresql://platform:s3cretpw@localhost:5432/db" + NL)
    hits = health.possible_secrets(tmp_path)
    assert len(hits) == 1 and hits[0]["test"] is True
    assert health.main(["--root", str(tmp_path)]) == 0


def test_a_doc_path_written_relative_to_a_subfolder_is_found(tmp_path):
    write(tmp_path, "apps/api/app/modules/access/permissions.py", "x = 1" + NL)
    text = "Uses `access/permissions.py` and `.venv/Scripts/python.exe`." + NL
    write(tmp_path, "docs/map.md", text)
    assert health.stale_doc_refs(tmp_path) == []


def test_a_dot_folder_path_is_found(tmp_path):
    write(tmp_path, ".github/workflows/checks.yml", "name: x" + NL)
    write(tmp_path, "docs/d.md", "See `.github/workflows/checks.yml`." + NL)
    assert health.stale_doc_refs(tmp_path) == []


def test_files_a_repo_does_not_commit_on_purpose_are_not_reported(tmp_path):
    text = "`docs/spec.pdf` `apps/web/.env.local` `out/browser-results.xml` `m-00NN.sql`" + NL
    write(tmp_path, "docs/d.md", text)
    assert health.stale_doc_refs(tmp_path) == []
