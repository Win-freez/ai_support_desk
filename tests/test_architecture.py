import ast
from collections.abc import Iterator
from importlib.util import resolve_name
from pathlib import Path

from src.applications.llm.generate_text import GenerateText
from src.repositories.llm.base.abc import LLMRepository, TokenCounter
from src.utils.fastapi.application import Application

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
# IoC and the entry point assemble the layers and must not be imported by them.
ALLOWED = {
    "adapters": {"adapters", "applications", "domains", "repositories", "utils"},
    "applications": {"applications", "domains", "repositories", "utils"},
    "domains": {"domains", "repositories"},
    "repositories": {"repositories", "utils"},
    "utils": {"utils"},
}


def imports(path: Path) -> Iterator[tuple[int, str]]:
    package = ".".join(path.parent.relative_to(ROOT).parts)
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            for name in node.names:
                yield node.lineno, name.name
        elif isinstance(node, ast.ImportFrom):
            module = resolve_name("." * node.level + (node.module or ""), package)
            for name in node.names:
                yield node.lineno, f"{module}.{name.name}"


def allowed_import(source: Path, target: str) -> bool:
    layer, package = source.parts[:2]
    match target.split("."):
        case ["src", "repositories", repo, "base", contract, *_] if layer == "domains":
            return repo == package and contract in {"abc", "dto"}
        case ["src", "repositories", *_] if layer == "domains":
            return False
        case ["src", dest, owner, *_] if dest == layer and layer in {
            "domains",
            "repositories",
        }:
            return owner == package
        case ["src", dest, *_]:
            return dest in ALLOWED[layer]
        case ["dishka", *_]:
            return layer == "adapters"
        case ["openai" | "tiktoken" | "fastapi" | "pydantic_settings", *_]:
            return layer not in {"domains", "applications"}
        case _:
            return True


def test_layer_dependencies() -> None:
    violations = []
    for layer in ALLOWED:
        for path in (SRC / layer).rglob("*.py"):
            source = path.relative_to(SRC)
            for line, target in imports(path):
                if not allowed_import(source, target):
                    violations.append(f"{source}:{line} -> {target}")
    assert not violations, "\n".join(violations)


def test_application_and_repository_contracts() -> None:
    assert issubclass(GenerateText, Application)
    for contract in (Application, LLMRepository, TokenCounter):
        public = {key for key in vars(contract) if not key.startswith("_")}
        assert public and public == contract.__abstractmethods__
        assert "__init__" not in vars(contract)
