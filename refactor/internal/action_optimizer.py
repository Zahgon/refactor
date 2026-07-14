from __future__ import annotations

import ast
from collections.abc import Iterator
from contextlib import suppress
from typing import Callable, Optional

from refactor import common
from refactor.actions import BaseAction, Replace, _Rename
from refactor.context import Context
from refactor.internal.ast_delta import (
    ChangeSet,
    ChangeType,
    IncompleteASTError,
    ast_delta,
)
from refactor.internal.position_provider import infer_identifier_position

OptimizerType = Callable[[BaseAction, Context], Optional[BaseAction]]

_OPTIMIZATIONS: list[OptimizerType] = []

is_named_node = common._type_checker(
    ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef
)


def register_optimizer(func: OptimizerType) -> OptimizerType:
    pass


def optimize(action: BaseAction, context: Context) -> BaseAction:
    for func in _OPTIMIZATIONS:
        with suppress(AssertionError):
            if optimized_action := func(action, context):
                action = optimized_action
    return action


def expect_changes(
    baseline: ast.AST, new_node: ast.AST, *, max_changes: int
) -> Iterator[ChangeSet]:
    pass


@register_optimizer
@common._guarded(IncompleteASTError)
def rename_optimizer(action: BaseAction, context: Context) -> BaseAction | None:
    pass
