"""AST syntax guard and process-terminating call neutraliser.

* ``parse``     - static syntax guard (``ast.parse``) that rejects half-typed
                  edits *before* anything is executed.
* ``sanitize``  - ``ast.NodeTransformer`` that neutralises ``sys.exit()``,
                  ``exit()``, ``quit()``, ``os._exit()`` and ``raise SystemExit``
                  so previewed code cannot kill the persistent preview host.
"""
from __future__ import annotations

import ast
from typing import Tuple

from .errors import ErrorInfo, PreviewError, from_syntax_error

NOEXIT_NAME = "__lp_noexit__"


def noexit(*_args, **_kwargs):
    """Replacement target for neutralised exit calls."""
    return None


def parse(source: str, path: str) -> ast.Module:
    try:
        return ast.parse(source, filename=path, mode="exec")
    except SyntaxError as exc:
        raise PreviewError(from_syntax_error(exc, path)) from None
    except (ValueError, RecursionError) as exc:  # null bytes, absurd nesting
        raise PreviewError(ErrorInfo("syntax", str(exc), None, None, str(exc), path)) from None


class ExitNeutralizer(ast.NodeTransformer):
    def __init__(self) -> None:
        self.count = 0
        self.sys_names = {"sys"}
        self.os_names = {"os"}
        self.exit_names = {"exit", "quit"}

    # -- alias discovery ---------------------------------------------------
    def prepare(self, tree: ast.AST) -> None:
        user_defined = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name == "sys":
                        self.sys_names.add(a.asname or a.name)
                    elif a.name == "os":
                        self.os_names.add(a.asname or a.name)
            elif isinstance(node, ast.ImportFrom):
                for a in node.names:
                    if node.module == "sys" and a.name == "exit":
                        self.exit_names.add(a.asname or a.name)
                    elif node.module == "os" and a.name == "_exit":
                        self.exit_names.add(a.asname or a.name)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                user_defined.add(node.name)
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                user_defined.add(node.id)
        # never touch a user's own function that happens to be called quit/exit
        self.exit_names -= (user_defined & {"exit", "quit"})

    # -- matching ----------------------------------------------------------
    def _is_exit(self, func: ast.expr) -> bool:
        if isinstance(func, ast.Name):
            return func.id in self.exit_names
        if (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)):
            if func.value.id in self.sys_names and func.attr == "exit":
                return True
            if func.value.id in self.os_names and func.attr == "_exit":
                return True
        return False

    # -- transforms --------------------------------------------------------
    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)
        if self._is_exit(node.func):
            self.count += 1
            node.func = ast.copy_location(ast.Name(id=NOEXIT_NAME, ctx=ast.Load()), node.func)
        return node

    def visit_Raise(self, node: ast.Raise) -> ast.AST:
        self.generic_visit(node)
        exc = node.exc
        target = exc.func if isinstance(exc, ast.Call) else exc
        if isinstance(target, ast.Name) and target.id == "SystemExit":
            self.count += 1
            return ast.copy_location(ast.Pass(), node)
        return node


def sanitize(tree: ast.Module) -> Tuple[ast.Module, int]:
    t = ExitNeutralizer()
    t.prepare(tree)
    new_tree = t.visit(tree)
    ast.fix_missing_locations(new_tree)
    return new_tree, t.count
