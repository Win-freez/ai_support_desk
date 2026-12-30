import ast
from collections.abc import Iterator
from importlib.util import resolve_name
from pathlib import Path

from src.applications.llm.generate_text import ApplicationTextGenerate
from src.domains.chats.exceptions import (
    ExceptionChatConflict,
    ExceptionChatNotFound,
    ExceptionRequestTooLarge,
)
from src.main import create_app
from src.repositories.llm.base.repository import CounterTokensBase, RepositoryLLMBase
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
            owned = {"chats": {"chats", "messages_chat", "memory_chat"}}
            return repo in owned.get(package, {package}) and contract in {
                "repository",
                "dtos",
            }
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
        case [
            "openai"
            | "tiktoken"
            | "fastapi"
            | "asyncpg"
            | "psycopg"
            | "psycopg_pool"
            | "pydantic_settings",
            *_,
        ]:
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
    assert issubclass(ApplicationTextGenerate, Application)
    for contract in (Application, RepositoryLLMBase, CounterTokensBase):
        public = {key for key in vars(contract) if not key.startswith("_")}
        assert public and public == contract.__abstractmethods__
        assert "__init__" not in vars(contract)


def test_fastapi_routers_do_not_define_pydantic_schemas() -> None:
    for path in (SRC / "adapters/fastapi").rglob("*.py"):
        if not any(target == "fastapi.APIRouter" for _, target in imports(path)):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        schemas = [
            node.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ClassDef)
            if any(
                ast.unparse(base).split(".")[-1] == "BaseModel" for base in node.bases
            )
        ]
        assert not schemas, f"{path.relative_to(ROOT)}: {schemas}"


def test_fastapi_registers_chat_handlers_from_separate_module() -> None:
    handlers = create_app().exception_handlers
    for exception in (
        ExceptionChatNotFound,
        ExceptionChatConflict,
        ExceptionRequestTooLarge,
        ValueError,
    ):
        assert handlers[exception].__module__ == "src.utils.fastapi.handlers"


def test_exceptions_live_in_exceptions_modules() -> None:
    misplaced = []
    for path in SRC.rglob("*.py"):
        if path.name == "exceptions.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            if node.name.startswith("Exception") or any(
                ast.unparse(base).endswith(("Error", "Exception"))
                for base in node.bases
            ):
                misplaced.append(f"{path.relative_to(ROOT)}:{node.lineno} {node.name}")
    assert not misplaced, "\n".join(misplaced)


def test_data_only_dataclasses_live_in_dto_modules() -> None:
    misplaced = []
    for layer in ("applications", "domains", "repositories"):
        for path in (SRC / layer).rglob("*.py"):
            if path.name in {"dtos.py", "settings.py"}:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in tree.body:
                if not isinstance(node, ast.ClassDef):
                    continue
                if any(
                    isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                    for item in node.body
                ):
                    continue
                for decorator in node.decorator_list:
                    name = (
                        decorator.func if isinstance(decorator, ast.Call) else decorator
                    )
                    if ast.unparse(name) in {"dataclass", "dataclasses.dataclass"}:
                        misplaced.append(
                            f"{path.relative_to(ROOT)}:{node.lineno} {node.name}"
                        )
    assert not misplaced, "\n".join(misplaced)
