import importlib


def test_package_imports():
    module = importlib.import_module("watt_ai")
    assert module.__doc__
