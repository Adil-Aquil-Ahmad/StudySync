"""SymPy-backed maths. Every assertion here is a computed result, not a model output."""
import pytest

from app.services.math_service import SUPPORTED_OPERATIONS, compute, verify_equality


@pytest.mark.parametrize(
    "operation,expression,expected",
    [
        ("simplify", "(x**2 - 1)/(x - 1)", "x + 1"),
        ("expand", "(x + 2)*(x + 3)", "x**2 + 5*x + 6"),
        ("factor", "x**2 + 5*x + 6", "(x + 2)*(x + 3)"),
        ("differentiate", "x**3 + 2*x", "3*x**2 + 2"),
        ("integrate", "2*x", "x**2"),
        ("limit", "sin(x)/x", "1"),
    ],
)
def test_core_operations_compute_exactly(operation, expression, expected):
    result = compute(operation, expression)
    assert result.ok, result.error
    assert result.result == expected


def test_solving_an_equation_returns_its_roots():
    result = compute("solve", "x**2 - 5*x + 6")
    assert result.ok
    assert "2" in result.result and "3" in result.result


def test_student_notation_is_understood():
    """Students write 2x and x^2, not 2*x and x**2."""
    assert compute("expand", "2x(x+1)").result == "2*x**2 + 2*x"
    assert compute("differentiate", "x^3").result == "3*x**2"


def test_arithmetic_is_exact_not_floating_point():
    """The failure mode this exists to prevent: a model saying 1/3 + 1/6 = 0.5."""
    result = compute("evaluate", "1/3 + 1/6")
    assert result.ok
    assert result.result == "1/2"


def test_a_determinant_is_computed():
    result = compute("matrix_determinant", "[[1, 2], [3, 4]]")
    assert result.ok and result.result == "-2"


def test_an_unsupported_operation_is_declined_not_guessed():
    result = compute("prove_riemann_hypothesis", "x")
    assert result.ok is False
    assert "not a supported calculation" in result.error


def test_nonsense_input_fails_cleanly():
    result = compute("simplify", "))) not maths (((")
    assert result.ok is False and result.error


def test_an_empty_expression_is_refused():
    assert compute("simplify", "").ok is False
    assert compute("simplify", "   ").ok is False


def test_an_overlong_expression_is_refused():
    """A guard so pathological input cannot pin a CPU-bound machine."""
    result = compute("simplify", "x+" * 400 + "x")
    assert result.ok is False
    assert "too long" in result.error


def test_equality_verification_catches_a_wrong_answer():
    assert verify_equality("(x+1)**2", "x**2 + 2*x + 1").result == "True"
    assert verify_equality("(x+1)**2", "x**2 + 1").result == "False"


@pytest.mark.parametrize(
    "payload",
    [
        "__import__('os').system('echo pwned')",
        "eval('1+1')",
        "open('/etc/passwd').read()",
        "().__class__.__bases__[0].__subclasses__()",
        "exec('x=1')",
        "globals()",
        "lambda: 1",
        "x.__class__",
        "os.system('ls')",
    ],
)
def test_nothing_is_executed_as_python(payload):
    """SymPy's parse_expr evaluates its input, so an unchecked string is remote code
    execution. Every one of these must be refused before parsing."""
    result = compute("simplify", payload)
    assert result.ok is False, f"{payload!r} must not evaluate"


def test_ordinary_maths_is_not_caught_by_the_guard():
    """The allowlist must not block legitimate notation."""
    for expression in ["sin(x)**2 + cos(x)**2", "sqrt(16)", "log(exp(2))", "pi*r**2", "2x + 3y"]:
        assert compute("simplify", expression).ok, f"{expression} should be allowed"


def test_every_supported_operation_is_reachable():
    """Guards against an operation being listed but not implemented."""
    for operation in SUPPORTED_OPERATIONS:
        expression = "[[1, 2], [3, 4]]" if operation.startswith("matrix") else "x**2 + 1"
        result = compute(operation, expression)
        assert result.ok, f"{operation} failed: {result.error}"


# ---------------- hooking verified maths into an answer ----------------


def test_intent_is_detected_from_ordinary_wording():
    from app.services.math_service import detect_intent

    assert detect_intent("differentiate x^3 + 2x") == "differentiate"
    assert detect_intent("Can you solve x**2 - 4?") == "solve"
    assert detect_intent("please factorise x^2+5x+6") == "factor"
    assert detect_intent("what is a deadlock?") is None


def test_a_computable_question_yields_a_verified_line():
    from app.services.math_service import solve_for_prompt

    line = solve_for_prompt("differentiate x^3 + 2x")
    assert line is not None
    assert "3*x**2 + 2" in line
    assert "VERIFIED" in line


def test_a_non_mathematical_question_injects_nothing():
    from app.services.math_service import solve_for_prompt

    assert solve_for_prompt("why do the four deadlock conditions matter?") is None


def test_an_uncomputable_expression_injects_nothing_rather_than_guessing():
    """Silence is correct here; a wrong 'verified' value would be worse than none."""
    from app.services.math_service import solve_for_prompt

    assert solve_for_prompt("solve the mystery of ))) nonsense (((") is None
