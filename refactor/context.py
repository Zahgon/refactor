from __future__ import annotations

import ast
from collections import defaultdict, deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from enum import Enum, auto
from functools import cached_property
from pathlib import Path
from typing import Any, ClassVar, DefaultDict, Protocol, cast

import refactor.common as common
from refactor.ast import UNPARSER_BACKENDS, BaseUnparser


@dataclass
class Configuration:

    unparser: str | type[BaseUnparser] = "precise"
    debug_mode: bool = False


class _Dependable(Protocol):
    context_providers: ClassVar[tuple[type[Representative], ...]]

    def __init__(self, context: Context) -> None:
        ...


def _resolve_dependencies(
    dependables: Iterable[type[_Dependable]],
) -> set[type[Representative]]:
    dependencies: set[type[Representative]] = set()

    pool = deque(dependables)
    while pool:
        dependable = pool.pop()
        pool.extendleft(
            dependency
            for dependency in dependable.context_providers
            if dependency not in dependencies
        )

        if issubclass(dependable, Representative):
            dependencies.add(cast(type[Representative], dependable))

    return dependencies


@dataclass
class Context:

    source: str
    tree: ast.AST

    file_info: common._FileInfo = field(default_factory=common._FileInfo)
    config: Configuration = field(default_factory=Configuration)
    metadata: dict[str, Representative] = field(default_factory=dict)

    ancestry: Ancestry = field(init=False)
    scope: Scope = field(init=False)

    @classmethod
    def _from_dependencies(
        cls, dependencies: Iterable[type[Representative]], **kwargs: Any
    ) -> Context:
        context = cls(**kwargs)
        context._import_dependencies(dependencies)
        return context

    def _import_dependencies(
        self, representatives: Iterable[type[Representative]]
    ) -> None:
        for raw_representative in representatives:
            representative = raw_representative(self)
            self.metadata[representative.name] = representative

    def _update_metadata(self) -> None:
        for key, representative in self.metadata.copy().items():
            self.metadata[key] = type(representative)(self)

    def unparse(self, node: ast.AST) -> str:
        """Re-synthesize the source code for the given ``node``."""

        unparser_backend = self.config.unparser
        if isinstance(unparser_backend, str):
            if unparser_backend not in UNPARSER_BACKENDS:
                raise ValueError(
                    "'unparser_backend' must be one of "
                    f"these: {', '.join(UNPARSER_BACKENDS)}"
                )
            backend_cls = UNPARSER_BACKENDS[unparser_backend]
        elif isinstance(unparser_backend, type):
            if not issubclass(unparser_backend, BaseUnparser):
                raise ValueError("'unparser_backend' must inherit from 'BaseUnparser'")
            backend_cls = unparser_backend
        else:
            raise ValueError("'unparser_backend' must be either a string or a type")

        unparser = backend_cls(source=self.source)
        return unparser.unparse(node)  # type: ignore

    def __getitem__(self, key: str) -> Representative:
        if key in _BUILTIN_REPRESENTATIVES:
            self._import_dependencies(
                _resolve_dependencies([_BUILTIN_REPRESENTATIVES[key]])
            )

        if key not in self.metadata:
            raise ValueError(
                f"{key!r} provider is not available on this context "
                "since none of the rules from this session specified it "
                "in it's 'context_providers' tuple."
            )
        return self.metadata[key]

    def __getattr__(self, attr: str) -> Representative:
        try:
            return self[attr]
        except ValueError:
            raise AttributeError(f"{self!r} has no attribute {attr!r}")

    def replace(self, *args: Any, **kwargs: Any) -> Context:
        """Return a new context object with the given arguments replaced."""
        new_cls = replace(self, *args, **kwargs)
        new_cls._update_metadata()
        return new_cls

    @property
    def file(self) -> Path | None:
        pass


@dataclass
class Representative:

    context_providers: ClassVar[tuple[type[Representative], ...]] = ()

    context: Context

    @cached_property
    def name(self) -> str:
        pass


class Ancestry(Representative):

    def _marked(self, node: ast.AST) -> bool:
        return hasattr(node, "parent")

    def _mark(self, parent: ast.AST, field: str, node: Any) -> None:
        if isinstance(node, ast.AST):
            node.parent = parent
            node.parent_field = field

    def _annotate(self, node: ast.AST) -> None:
        if self._marked(node):
            return None

        node.parent = None
        node.parent_field = None
        for parent in ast.walk(node):
            for field, value in ast.iter_fields(parent):
                if isinstance(value, list):
                    for item in value:
                        self._mark(parent, field, item)
                else:
                    self._mark(parent, field, value)

    def _ensure_annotated(self) -> None:
        self._annotate(self.context.tree)

    def infer(self, node: ast.AST) -> tuple[str | None, ast.AST | None]:
        """Return the given `node`'s parent field (the field
        name in parent which this node is stored in) and the
        parent."""
        self._ensure_annotated()
        return (node.parent_field, node.parent)

    def traverse(self, node: ast.AST) -> Iterable[tuple[str, ast.AST]]:
        """Recursively infer a `node`'s parent field and parent."""
        cursor = node
        while True:
            field, parent = self.infer(cursor)
            if parent is None:
                break

            yield cast(str, field), cast(ast.AST, parent)
            cursor = parent

    def get_parent(self, node: ast.AST) -> ast.AST | None:
        pass

    def get_parents(self, node: ast.AST) -> Iterable[ast.AST]:
        pass


class ScopeType(Enum):
    GLOBAL = auto()
    CLASS = auto()
    FUNCTION = auto()
    COMPREHENSION = auto()


@dataclass(unsafe_hash=True)
class ScopeInfo(common._Singleton):
    node: ast.AST
    scope_type: ScopeType
    parent: ScopeInfo | None = field(default=None, repr=False)

    def _iter_reachable_scopes(self) -> Iterator[ScopeInfo]:
        yield self

        cursor: ScopeInfo = self
        while cursor := cursor.parent:  # type: ignore
            if cursor.scope_type in (ScopeType.FUNCTION, ScopeType.GLOBAL):
                yield cursor

    def can_reach(self, other: ScopeInfo) -> bool:
        """Return whether this scope can access definitions
        from `other` scope."""
        for reachable_scope in self._iter_reachable_scopes():
            if reachable_scope is other:
                return True
        else:
            return False

    def get_definitions(self, name: str) -> list[ast.AST]:
        """Return all the definitions of the given `name` that
        this scope can reach. Returns an empty list if there is None."""
        for reachable_scope in self._iter_reachable_scopes():
            if reachable_scope.defines(name):
                return reachable_scope.definitions[name]
        else:
            return []

    def defines(self, name: str) -> bool:
        """Return whether this scope defines the given `name`."""
        return name in self.definitions

    @cached_property
    def definitions(self) -> dict[str, list[ast.AST]]:
        pass

    @cached_property
    def name(self) -> str:
        pass


class Scope(Representative):

    context_providers = (Ancestry,)

    @cached_property
    def global_scope(self) -> ScopeInfo:
        pass

    def resolve(self, node: ast.AST) -> ScopeInfo:
        """Return the scope record of the given `node`."""
        if isinstance(node, ast.Module):
            raise ValueError("Can't resolve Module")

        parents = [
            parent
            for field, parent in self.context["ancestry"].traverse(node)
            if common.is_contextful(parent)
            if field == "body" or common.is_comprehension(parent)
        ]

        scope = None
        for parent in reversed(parents):
            if isinstance(parent, ast.Module):
                scope_type = ScopeType.GLOBAL
            elif isinstance(parent, ast.ClassDef):
                scope_type = ScopeType.CLASS
            elif isinstance(
                parent, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
            ):
                scope_type = ScopeType.FUNCTION
            elif common.is_comprehension(parent):
                scope_type = ScopeType.COMPREHENSION

            scope = ScopeInfo(parent, scope_type, scope)

        assert scope is not None
        return scope


_BUILTIN_REPRESENTATIVES = {
    "ancestry": Ancestry,
    "scope": Scope,
}
