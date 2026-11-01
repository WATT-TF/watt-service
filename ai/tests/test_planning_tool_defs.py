"""도구 정의가 data 시그니처(registry 선언·실제 인자 검사)와 일치하는지.

정의 자체의 확정 스키마 대조는 data 쪽 `test_tool_declarations.py`가 한다. 여기서는 ai가 LLM에 넘기는 정의가
registry와 같은 한 벌인지, 그리고 정의 스키마로 맞거나 틀린 인자를 registry도 똑같이 받거나 거부하는지 본다.
"""

import pytest
from jsonschema import Draft202012Validator

from watt_ai.core.planning.tool_defs import implemented_tool_names, tool_definitions
from watt_data.query import registry
from watt_data.query.common import ToolError


def _spec(name):
    return next(tool.spec for tool in registry.TOOLS if tool.spec.name == name)


def test_definitions_equal_registry_declarations():
    assert tool_definitions() == registry.declarations()
    assert implemented_tool_names() == tuple(registry.tool_names())


def test_definitions_are_detached_copies():
    definitions = tool_definitions()
    definitions[0]["function"]["parameters"]["properties"].clear()
    assert registry.declarations()[0]["function"]["parameters"]["properties"]


def test_subset_keeps_registry_order_and_rejects_unknown():
    names = list(reversed(implemented_tool_names()[:3]))
    assert [d["function"]["name"] for d in tool_definitions(names)] == list(implemented_tool_names()[:3])
    with pytest.raises(KeyError):
        tool_definitions(["no_such_tool"])


@pytest.mark.parametrize("name", registry.tool_names())
def test_definition_matches_spec_signature(name):
    (definition,) = tool_definitions([name])
    assert definition["type"] == "function"
    function = definition["function"]
    spec = _spec(name)
    assert function["name"] == spec.name and function["description"] == spec.description
    params = function["parameters"]
    Draft202012Validator.check_schema(params)
    assert params["type"] == "object" and params["additionalProperties"] is False
    assert set(params["properties"]) == set(spec.properties)
    assert params["required"] == list(spec.required)


@pytest.mark.parametrize("name", registry.tool_names())
def test_registry_rejects_what_definition_rejects(name):
    # 정의에 없는 인자, 빠진 필수 인자는 registry도 인자 오류로 거부한다(인자 검사가 frames 전에 끝난다)
    params = tool_definitions([name])[0]["function"]["parameters"]
    validator = Draft202012Validator(params)
    extra = {"not_a_declared_argument": 1}
    assert not validator.is_valid(extra)
    error = registry.call(name, extra, frames=None)
    assert isinstance(error, ToolError) and error.code == "bad_arguments"
    if params["required"]:
        assert not validator.is_valid({})
        missing = registry.call(name, {}, frames=None)
        assert isinstance(missing, ToolError) and missing.code == "bad_arguments"


@pytest.mark.parametrize("name", registry.tool_names())
def test_enum_values_match_registry(name):
    # 정의에 적힌 enum 밖 값을 registry가 거부하고, 그 오류가 허용값으로 정의의 enum을 그대로 알려 준다
    params = tool_definitions([name])[0]["function"]["parameters"]
    for arg, schema in params["properties"].items():
        if "enum" not in schema:
            continue
        error = registry.call(name, {arg: "__not_in_enum__"}, frames=None)
        assert isinstance(error, ToolError) and error.code == "bad_arguments"
        if error.field == arg:
            assert set(error.valid) == {str(v) for v in schema["enum"]}
