import importlib


def test_package_imports():
    module = importlib.import_module("watt_contracts")
    assert module.__doc__
