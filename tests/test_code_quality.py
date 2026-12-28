"""Overall repository quality tests (replaces pre-commit hooks)."""

import ast
import json
import os
import shutil
import subprocess
import tomllib
import unittest
from pathlib import Path

from src.config import PROJECT_ROOT

TEXT_EXTENSIONS = {".py", ".md", ".toml", ".json", ".bat", ".csv", ".yml", ".yaml"}
IGNORED_DIRS = {".git", ".venv", "__pycache__", "data", "logs", "temp", ".ruff_cache", ".pytest_cache", ".superpowers", ".worktrees"}


def _iter_project_files(extensions: set[str] | None = None) -> list[Path]:
    files: list[Path] = []
    for root, dirs, filenames in os.walk(PROJECT_ROOT):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
        for name in sorted(filenames):
            path = Path(root) / name
            if extensions is None or path.suffix.lower() in extensions:
                files.append(path)
    return files


class TestCodeQuality(unittest.TestCase):
    """Checks formerly enforced via pre-commit hooks."""

    def test_no_trailing_whitespace(self):
        offenders: list[str] = []
        for path in _iter_project_files(TEXT_EXTENSIONS):
            text = path.read_text(encoding="utf-8")
            for lineno, line in enumerate(text.splitlines(), start=1):
                if line != line.rstrip(" \t"):
                    offenders.append(f"{path.relative_to(PROJECT_ROOT)}:{lineno}")
        self.assertEqual(offenders, [], f"Trailing whitespace found: {offenders}")

    def test_end_of_file_newline(self):
        offenders: list[str] = []
        for path in _iter_project_files(TEXT_EXTENSIONS):
            raw = path.read_bytes()
            if not raw:
                continue
            if not raw.endswith(b"\n") or raw.endswith(b"\n\n") or raw.endswith(b"\r\n\r\n"):
                offenders.append(str(path.relative_to(PROJECT_ROOT)))
        self.assertEqual(offenders, [], f"Missing or extra EOF newline: {offenders}")

    def test_config_files_parse(self):
        for path in _iter_project_files({".toml"}):
            with path.open("rb") as f:
                tomllib.load(f)
        for path in _iter_project_files({".json"}):
            json.loads(path.read_text(encoding="utf-8"))

    def test_python_syntax_and_ast(self):
        for path in _iter_project_files({".py"}):
            source = path.read_text(encoding="utf-8")
            ast.parse(source, filename=str(path))
            compile(source, str(path), "exec")

    def test_no_wildcard_imports_or_bare_except(self):
        offenders: list[str] = []
        for path in _iter_project_files({".py"}):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and any(alias.name == "*" for alias in node.names):
                    offenders.append(f"{path.relative_to(PROJECT_ROOT)}:{node.lineno} wildcard import")
                if isinstance(node, ast.ExceptHandler) and node.type is None:
                    offenders.append(f"{path.relative_to(PROJECT_ROOT)}:{node.lineno} bare except")
        self.assertEqual(offenders, [], f"Disallowed Python constructs: {offenders}")

    def test_ruff_if_installed(self):
        ruff_bin = shutil.which("ruff")
        if not ruff_bin:
            return
        res = subprocess.run([ruff_bin, "check", "."], cwd=PROJECT_ROOT, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"ruff check failed:\n{res.stdout}\n{res.stderr}")


if __name__ == "__main__":
    unittest.main()
