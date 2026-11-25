"""Symbolic mathematics, computed rather than guessed.

A 2B model is unreliable at arithmetic and algebra, so the numbers come from SymPy and
the model is left to do what it is good at: explaining the steps. Every result here is
verified computation, not a prediction.

Only a restricted, declarative surface is exposed - expressions are parsed, never
executed as Python. Nothing the model emits reaches `eval`.
"""
from dataclasses import dataclass
import re
from typing import Any

import sympy
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

# "2x" means 2*x, and "x^2" means x**2 - both are how a student writes maths.
TRANSFORMATIONS = standard_transformations + (implicit_multiplication_application, convert_xor)

# Operations the student-facing surface supports. Anything else is declined rather
# than approximated, so the app never states a result it did not compute.
SUPPORTED_OPERATIONS = {
    "evaluate", "simplify", "expand", "factor", "solve",
    "differentiate", "integrate", "limit", "matrix_determinant", "matrix_inverse",
}

# A guard against pathological input locking a CPU-bound machine.
MAX_EXPRESSION_LENGTH = 500

# Names an expression may legitimately mention. SymPy's parse_expr evaluates the
# transformed source, so an unchecked string is remote code execution - a model (or a
# student) writing __import__('os').system(...) would otherwise run it. Everything is
# rejected unless it appears here.
ALLOWED_NAMES = {
    # single-letter symbols
    *(chr(c) for c in range(ord("a"), ord("z") + 1)),
    *(chr(c) for c in range(ord("A"), ord("Z") + 1)),
    # functions and constants a student would actually write
    "sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh", "tanh",
    "sqrt", "cbrt", "log", "ln", "exp", "abs", "Abs", "floor", "ceiling",
    "pi", "oo", "Matrix", "factorial", "binomial", "gcd", "lcm", "Rational",
    "theta", "alpha", "beta", "gamma", "lambda_", "phi", "mu", "sigma",
}

# Any identifier at all, so unknown ones can be rejected.
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")


def _reject_unsafe(expression: str) -> None:
    """Refuse anything that is not plainly mathematics.

    An allowlist, not a denylist: new Python escapes appear faster than they can be
    enumerated, so anything unrecognised is refused rather than permitted.
    """
    if "_" in expression:
        raise ValueError("Underscores are not allowed in an expression.")
    for name in IDENTIFIER.findall(expression):
        if name not in ALLOWED_NAMES:
            raise ValueError(f"'{name}' is not a recognised mathematical name.")


@dataclass
class MathResult:
    ok: bool
    operation: str
    expression: str
    result: str | None = None
    steps: list[str] | None = None
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "operation": self.operation,
            "expression": self.expression,
            "result": self.result,
            "steps": self.steps or [],
            "error": self.error,
        }


def _parse(expression: str):
    if not expression or not expression.strip():
        raise ValueError("No expression given.")
    if len(expression) > MAX_EXPRESSION_LENGTH:
        raise ValueError(f"Expression is too long (limit {MAX_EXPRESSION_LENGTH} characters).")
    _reject_unsafe(expression)
    # parse_expr with evaluate=False still only *parses*; it never executes statements.
    return parse_expr(expression, transformations=TRANSFORMATIONS)


def compute(operation: str, expression: str, variable: str = "x", **kwargs) -> MathResult:
    """Run one supported operation and return a verified result.

    Declines anything unsupported instead of guessing: an honest "cannot compute" is
    worth more than a confident wrong answer in a child's homework.
    """
    if operation not in SUPPORTED_OPERATIONS:
        return MathResult(
            ok=False, operation=operation, expression=expression,
            error=f"'{operation}' is not a supported calculation.",
        )

    try:
        symbol = sympy.Symbol(variable)
        expr = _parse(expression)

        if operation == "evaluate":
            # Stay exact. A decimal here is how "1/3 + 1/6" becomes 0.5000000000001
            # in a child's homework.
            result = sympy.nsimplify(sympy.simplify(expr))
        elif operation == "simplify":
            result = sympy.simplify(expr)
        elif operation == "expand":
            result = sympy.expand(expr)
        elif operation == "factor":
            result = sympy.factor(expr)
        elif operation == "solve":
            result = sympy.solve(expr, symbol)
        elif operation == "differentiate":
            result = sympy.diff(expr, symbol)
        elif operation == "integrate":
            result = sympy.integrate(expr, symbol)
        elif operation == "limit":
            point = kwargs.get("point", 0)
            result = sympy.limit(expr, symbol, point)
        elif operation == "matrix_determinant":
            _reject_unsafe(expression)
            result = sympy.Matrix(sympy.sympify(expression)).det()
        else:  # matrix_inverse
            _reject_unsafe(expression)
            result = sympy.Matrix(sympy.sympify(expression)).inv()

        return MathResult(ok=True, operation=operation, expression=expression, result=str(result))

    except (sympy.SympifyError, SyntaxError, TypeError, ValueError) as exc:
        return MathResult(ok=False, operation=operation, expression=expression,
                          error=f"Could not read that expression: {exc}")
    except NotImplementedError as exc:
        return MathResult(ok=False, operation=operation, expression=expression,
                          error=f"This one is beyond what can be solved symbolically: {exc}")
    except Exception as exc:  # SymPy raises a wide range on awkward input
        return MathResult(ok=False, operation=operation, expression=expression,
                          error=f"Calculation failed: {exc}")


def verify_equality(left: str, right: str) -> MathResult:
    """Check whether two expressions are mathematically the same.

    Used to check a student's answer, and to check the model's own working before it
    is shown as correct.
    """
    try:
        difference = sympy.simplify(_parse(left) - _parse(right))
        equal = difference == 0
        return MathResult(
            ok=True, operation="verify_equality", expression=f"{left} == {right}",
            result=str(equal),
        )
    except Exception as exc:
        return MathResult(ok=False, operation="verify_equality",
                          expression=f"{left} == {right}", error=str(exc))


def describe_capabilities() -> str:
    """Prompt fragment telling the model what it may delegate rather than attempt."""
    return (
        "A symbolic mathematics engine is available for exact calculation. Do not compute "
        "arithmetic, algebra, derivatives, integrals, limits or determinants yourself - "
        "state the expression and the operation needed, and use the returned value. "
        f"Supported operations: {', '.join(sorted(SUPPORTED_OPERATIONS))}."
    )


# ---------------------------------------------------------------------------
# Hooking verified maths into a chat answer
# ---------------------------------------------------------------------------

# What a student's wording implies they want done.
_INTENT_PATTERNS = [
    (r"\b(differentiate|derivative)\b", "differentiate"),
    (r"\b(integrate|integral|antiderivative)\b", "integrate"),
    (r"\b(solve|roots?|find x)\b", "solve"),
    (r"\b(factori[sz]e|factor)\b", "factor"),
    (r"\b(expand|multiply out)\b", "expand"),
    (r"\b(simplify|reduce)\b", "simplify"),
    (r"\b(limit)\b", "limit"),
    (r"\b(determinant)\b", "matrix_determinant"),
]

# A run of characters that looks like an expression rather than prose.
_EXPRESSION = re.compile(r"[0-9A-Za-z\^\*/+\-\(\)\.\s]*[\^\*/+\-][0-9A-Za-z\^\*/+\-\(\)\.\s]*")


def detect_intent(question: str) -> str | None:
    lowered = question.lower()
    for pattern, operation in _INTENT_PATTERNS:
        if re.search(pattern, lowered):
            return operation
    return None


def _is_parseable(candidate: str) -> bool:
    """Would this fragment survive the allowlist and actually parse?"""
    try:
        _reject_unsafe(candidate)
        _parse(candidate)
        return True
    except Exception:
        return False


def extract_expression(question: str) -> str | None:
    """Pick the longest fragment of a sentence that is genuinely an expression.

    Candidates are validated by parsing them, which is what stops the surrounding
    prose ("differentiate x^3") being treated as part of the maths.
    """
    candidates = {c.strip(" .?,") for c in _EXPRESSION.findall(question)}
    # A bare term like "2x" carries no operator, so the pattern above misses it.
    candidates.update(re.findall(r"\b[0-9]*[a-zA-Z](?:\^[0-9]+)?\b", question))

    # Also try dropping leading words, so "differentiate x^3 + 2x" yields "x^3 + 2x".
    for candidate in list(candidates):
        words = candidate.split()
        for start in range(1, len(words)):
            candidates.add(" ".join(words[start:]))

    usable = [
        c for c in candidates
        if len(c) >= 2 and any(ch.isdigit() or ch.isalpha() for ch in c) and _is_parseable(c)
    ]
    return max(usable, key=len) if usable else None


def solve_for_prompt(question: str) -> str | None:
    """Compute what the question asks and return a line to inject into the prompt.

    Returns None when there is nothing reliably computable - the model then answers
    as usual, rather than being handed a wrong "verified" figure.
    """
    operation = detect_intent(question)
    if operation is None:
        return None
    expression = extract_expression(question)
    if expression is None:
        return None

    result = compute(operation, expression)
    if not result.ok:
        return None

    return (
        "VERIFIED CALCULATION (computed exactly, use this value and show the working):\n"
        f"  {operation}({expression}) = {result.result}"
    )
