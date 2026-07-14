from __future__ import annotations

import ast
import tokenize
from collections.abc import Iterator
from functools import singledispatch
from itertools import chain
from typing import Callable

from refactor import common
from refactor.ast import Lines, split_lines
from refactor.context import Context


def _line_wrapper(lines: Lines) -> Callable[[], str]:
    pass


_SPACE_TOKENS = frozenset(
    (
        tokenize.NL,
        tokenize.NEWLINE,
        tokenize.COMMENT,
        tokenize.INDENT,
        tokenize.DEDENT,
    )
)


def _ignore_space(
    token_iterator: Iterator[tokenize.TokenInfo],
) -> Iterator[tokenize.TokenInfo]:
    pass


@singledispatch
def infer_identifier_position(
    node: ast.AST,
    identifier_value: str,
    context: Context,
) -> common.PositionType | None:
    ...


EXPECTED_KEYWORDS = {
    ast.FunctionDef: ["def"],
    ast.AsyncFunctionDef: ["async", "def"],
    ast.ClassDef: ["class"],
}


@infer_identifier_position.register(ast.ClassDef)
@infer_identifier_position.register(ast.FunctionDef)
@infer_identifier_position.register(ast.AsyncFunctionDef)
def infer_definition_name(
    node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
    identifier_value: str,
    context: Context,
) -> common.PositionType | None:
    pass
