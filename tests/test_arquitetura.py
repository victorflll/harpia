"""Regra de dependência da arquitetura hexagonal: as importações apontam para dentro."""
import ast
import sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "src/checagem"


def imports(path: Path) -> set[str]:
    module = ".".join(path.relative_to(PACKAGE.parent).with_suffix("").parts)
    package = module.rsplit(".", 1)[0] if path.name != "__init__.py" else module.removesuffix(".__init__")
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")[: len(package.split(".")) - node.level + 1]
                found.add(".".join(base + ([node.module] if node.module else [])))
            else:
                found.add(node.module)
    return found


def layer(name: str) -> set[str]:
    return {name for path in (PACKAGE / name).rglob("*.py") for name in imports(path)}


def test_core_uses_only_stdlib_and_inner_layers():
    for name, allowed in [("domain", {"checagem.domain"}),
                          ("application", {"checagem.domain", "checagem.application"})]:
        for target in layer(name):
            inner = any(target == item or target.startswith(item + ".") for item in allowed)
            assert inner or target.split(".")[0] in sys.stdlib_module_names, (name, target)


def test_adapters_do_not_cross_sides():
    inbound = layer("adapters/inbound")
    outbound = layer("adapters/outbound")
    assert not any(target.startswith("checagem.adapters.outbound") for target in inbound)
    assert not any(target.startswith(("checagem.adapters.inbound", "checagem.bootstrap")) for target in outbound)
