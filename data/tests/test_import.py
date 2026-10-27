import importlib


def test_package_imports():
    module = importlib.import_module("watt_data")
    assert module.__doc__
