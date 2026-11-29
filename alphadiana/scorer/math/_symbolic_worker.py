"""Evaluate mathematical syntax without evaluating Python source.

This file is also run as a self-contained subprocess program. The caller owns
the time limit; this process does not provide filesystem isolation.
"""

from __future__ import annotations

import ast
import json
import sys

import sympy


class UnsupportedExpression(ValueError):
    """The input is outside the symbolic protocol's mathematical grammar."""


# These constructors and mathematical functions receive only recursively built
# symbolic values, never source strings, Python objects, or keyword arguments.
_FUNCTION_NAMES = (
    "Integer Float Rational sqrt root real_root cbrt "
    "sin cos tan cot sec csc asin acos atan acot asec acsc atan2 "
    "sinh cosh tanh coth sech csch asinh acosh atanh acoth asech acsch "
    "exp log ln Abs sign re im conjugate arg floor ceiling frac "
    "Min Max factorial factorial2 binomial gamma lowergamma uppergamma "
    "loggamma polygamma digamma trigamma beta erf erfc erfi erfinv erfcinv "
    "sinc sincpi zeta dirichlet_eta polylog LambertW "
    "besselj bessely besseli besselk jn yn airyai airybi "
    "fibonacci lucas harmonic bernoulli euler catalan "
    "gcd lcm Mod KroneckerDelta Heaviside"
).split()
_FUNCTIONS = {name: getattr(sympy, name) for name in _FUNCTION_NAMES if hasattr(sympy, name)}
_CONSTANTS = {name: getattr(sympy, name) for name in ("pi", "E", "I", "oo", "EulerGamma", "Catalan")}
_OPERATORS = {
    ast.Add: lambda left, right: left + right,
    ast.Sub: lambda left, right: left - right,
    ast.Mult: lambda left, right: left * right,
    ast.Div: lambda left, right: left / right,
    ast.Pow: lambda left, right: left**right,
    ast.Mod: lambda left, right: sympy.Mod(left, right),
    ast.FloorDiv: lambda left, right: sympy.floor(left / right),
}


def _name(name: str) -> str:
    if name.startswith("_") or "__" in name:
        raise UnsupportedExpression("private names are not mathematical symbols")
    return name


def _convert(node: ast.AST):
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return sympy.Integer(node.value) if type(node.value) is int else sympy.Float(str(node.value))
    if isinstance(node, ast.Name):
        name = _name(node.id)
        return _CONSTANTS[name] if name in _CONSTANTS else sympy.Symbol(name)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _convert(node.operand)
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
        return _OPERATORS[type(node.op)](_convert(node.left), _convert(node.right))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        name = _name(node.func.id)
        arguments = [_convert(argument) for argument in node.args]
        function = _FUNCTIONS.get(name)
        if function is None:
            function = sympy.Function(name)
        return function(*arguments)
    raise UnsupportedExpression("only numeric mathematical expressions are supported")


def parse_expression(source: str):
    """Build an expression from numeric literals, symbols, arithmetic and calls."""
    try:
        tree = ast.parse(source, mode="eval")
    except (SyntaxError, ValueError) as exc:
        raise UnsupportedExpression("invalid mathematical syntax") from exc
    return _convert(tree.body)


def main() -> None:
    try:
        left, right = json.load(sys.stdin)
        equal = bool(sympy.simplify(parse_expression(left) - parse_expression(right)) == 0)
    except UnsupportedExpression:
        equal = None
    except Exception:
        equal = False
    print(json.dumps(equal))


if __name__ == "__main__":
    main()
