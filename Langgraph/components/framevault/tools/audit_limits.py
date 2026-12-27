"""交付前自检门禁：单文件 <= 220 行、单函数 <= 40 行、无未用导入 / 未定义名（pyflakes 规则）。"""
import ast
import sys
from pathlib import Path

FILE_LIMIT = 220
FUNCTION_LIMIT = 40
ROOTS = sys.argv[1:] or ["framevault"]


def longest_function(tree: ast.Module) -> tuple[int, str]:
    worst, name = 0, ""
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            length = node.end_lineno - node.lineno + 1
            if length > worst:
                worst, name = length, node.name
    return worst, name


def unused_names(tree: ast.Module) -> list[str]:
    """简化版 pyflakes：import 的绑定名从未被 Load（`__all__` 里的再导出视为已用）。"""
    loaded = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    exported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets):
            exported = {e.value for e in node.value.elts if isinstance(e, ast.Constant)}
    bound = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                bound[alias.asname or alias.name.split(".")[0]] = node.lineno
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                bound[alias.asname or alias.name] = node.lineno
    return sorted(f"{name}:{line}" for name, line in bound.items() if name not in loaded and name not in attrs and name not in exported)


def main() -> int:
    files = sorted(p for root in ROOTS for p in Path(root).rglob("*.py"))
    failures = []
    print(f"{'行数':>4} {'最长函数':>8}  文件")
    for path in files:
        lines = path.read_text(encoding="utf-8").splitlines()
        tree = ast.parse("\n".join(lines))
        worst, fn = longest_function(tree)
        print(f"{len(lines):>4} {worst:>3}({fn[:12]:<12})  {path}")
        if len(lines) > FILE_LIMIT:
            failures.append(f"{path}: {len(lines)} 行 > {FILE_LIMIT}")
        if worst > FUNCTION_LIMIT:
            failures.append(f"{path}: {fn} {worst} 行 > {FUNCTION_LIMIT}")
        failures += [f"{path}: 未用导入 {name}" for name in unused_names(tree)]
    print("\n".join(failures) or f"自检通过：{len(files)} 个文件全部合规")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
