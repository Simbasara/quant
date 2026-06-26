from quant_research.factors import FactorFunctionLoader
from quant_research.schemas import Severity


def test_loader_imports_valid_callable():
    result = FactorFunctionLoader().load("tests.fixtures.sample_factors", "close_to_open_return")

    assert result.callable is not None
    assert result.callable.__name__ == "close_to_open_return"
    assert result.issues == ()
    assert result.has_blockers is False


def test_loader_blocks_whitespace_module_name():
    result = FactorFunctionLoader().load(" ", "close_to_open_return")

    assert result.callable is None
    assert result.has_blockers
    assert result.issues[0].severity == Severity.BLOCKER
    assert result.issues[0].field == "factor.module"
    assert "factor.module must be a non-empty string" in result.issues[0].message


def test_loader_blocks_malformed_module_name_before_import():
    result = FactorFunctionLoader().load("tests..fixtures", "close_to_open_return")

    assert result.callable is None
    assert result.has_blockers
    assert result.issues[0].severity == Severity.BLOCKER
    assert result.issues[0].field == "factor.module"
    assert "invalid module name" in result.issues[0].message


def test_loader_blocks_missing_module():
    result = FactorFunctionLoader().load("tests.fixtures.does_not_exist", "close_to_open_return")

    assert result.callable is None
    assert result.has_blockers
    assert result.issues[0].severity == Severity.BLOCKER
    assert result.issues[0].field == "factor.module"
    assert "tests.fixtures.does_not_exist" in result.issues[0].message


def test_loader_blocks_missing_function():
    result = FactorFunctionLoader().load("tests.fixtures.sample_factors", "does_not_exist")

    assert result.callable is None
    assert result.has_blockers
    assert result.issues[0].field == "factor.function"
    assert "does_not_exist" in result.issues[0].message


def test_loader_blocks_malformed_function_name_before_getattr():
    result = FactorFunctionLoader().load("tests.fixtures.sample_factors", "bad-name")

    assert result.callable is None
    assert result.has_blockers
    assert result.issues[0].severity == Severity.BLOCKER
    assert result.issues[0].field == "factor.function"
    assert "invalid function name" in result.issues[0].message


def test_loader_blocks_non_callable_attribute():
    result = FactorFunctionLoader().load("tests.fixtures.sample_factors", "NOT_CALLABLE")

    assert result.callable is None
    assert result.has_blockers
    assert result.issues[0].field == "factor.function"
    assert "not callable" in result.issues[0].message
