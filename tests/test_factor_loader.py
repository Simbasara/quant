from quant_research.factors import FactorFunctionLoader
from quant_research.schemas import Severity


def test_loader_imports_valid_callable():
    result = FactorFunctionLoader().load("tests.fixtures.sample_factors", "close_to_open_return")

    assert result.callable is not None
    assert result.issues == ()
    assert result.has_blockers is False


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


def test_loader_blocks_non_callable_attribute():
    result = FactorFunctionLoader().load("tests.fixtures.sample_factors", "NOT_CALLABLE")

    assert result.callable is None
    assert result.has_blockers
    assert result.issues[0].field == "factor.function"
    assert "not callable" in result.issues[0].message
