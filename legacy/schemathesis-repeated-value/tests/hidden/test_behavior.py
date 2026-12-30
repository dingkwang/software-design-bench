"""Behavior tests for repeated query values in the `negative_data_rejection` check."""

import pytest

import schemathesis
from schemathesis.checks import CheckContext
from schemathesis.config._checks import ChecksConfig
from schemathesis.core.failures import Failure
from schemathesis.core.parameters import ParameterLocation
from schemathesis.generation import GenerationMode
from schemathesis.specs.openapi.checks import negative_data_rejection
from test.specs.openapi.test_checks import build_metadata

INTEGER = {"type": "integer", "minimum": 1, "maximum": 100}
NUMBER = {"type": "number", "minimum": 0.5, "maximum": 2.5}


def check(ctx, response_factory, schema, value, kind="array", location=ParameterLocation.QUERY):
    path = "/items/{size}" if location == ParameterLocation.PATH else "/items"
    raw = ctx.openapi.build_schema(
        {
            path: {
                "get": {
                    "parameters": [
                        {
                            "name": "size",
                            "in": location.value,
                            "required": location == ParameterLocation.PATH,
                            "schema": schema,
                        }
                    ],
                    "responses": {"200": {"description": "OK"}, "400": {"description": "Bad Request"}},
                }
            }
        }
    )
    operation = schemathesis.openapi.from_dict(raw)[path]["GET"]
    case = operation.Case(
        _meta=build_metadata(
            **{"path_parameters" if location == ParameterLocation.PATH else "query": GenerationMode.NEGATIVE},
            generation_mode=GenerationMode.NEGATIVE,
            description=f"Invalid type {kind} (expected {schema['type']})",
            parameter="size",
            parameter_location=location,
        ),
        **{location.container_name: {"size": value}},
    )
    context = CheckContext(override=None, auth=None, headers=None, config=ChecksConfig(), transport_kwargs=None)
    return negative_data_rejection(context, response_factory.requests(status_code=200), case)


@pytest.mark.parametrize(
    ("schema", "value"),
    [
        (INTEGER, [-1.5e65, {"a": None}, [[-8.0], "x"], [], "44"]),
        (INTEGER, ["44", "x"]),
        (INTEGER, ["x", "1", "y"]),
        (NUMBER, ["x", "1.5"]),
        (NUMBER, ["x", "2"]),
        ({"type": "integer"}, ["abc", "-7"]),
    ],
)
def test_string_element_that_is_a_valid_number(ctx, response_factory, schema, value):
    assert check(ctx, response_factory, schema, value) is None


@pytest.mark.parametrize(
    ("schema", "value"),
    [
        (INTEGER, ["x", "y"]),
        (INTEGER, ["x", "1000"]),
        (INTEGER, ["0", "101"]),
        (INTEGER, ["x", "1.5"]),
        (INTEGER, ["", "x"]),
        (NUMBER, ["x", "3.5"]),
    ],
)
def test_no_element_is_a_valid_number(ctx, response_factory, schema, value):
    with pytest.raises(Failure):
        check(ctx, response_factory, schema, value)


@pytest.mark.parametrize("value", [[True, 1], [1, "x"], ["x"]])
def test_existing_array_behavior(ctx, response_factory, value):
    assert check(ctx, response_factory, INTEGER, value) is None


@pytest.mark.parametrize(
    ("schema", "value", "kind", "location"),
    [
        ({"type": "integer"}, "5", "string", ParameterLocation.QUERY),
        ({"type": "number"}, "5.5", "string", ParameterLocation.QUERY),
        ({"type": "integer"}, "%2B1", "string", ParameterLocation.PATH),
        ({"type": "integer"}, {"5": "x"}, "object", ParameterLocation.QUERY),
        ({"type": "number"}, {"x": 1, "5.5": "x"}, "object", ParameterLocation.QUERY),
    ],
)
def test_existing_scalar_and_object_behavior(ctx, response_factory, schema, value, kind, location):
    assert check(ctx, response_factory, schema, value, kind, location) is None


@pytest.mark.parametrize(
    ("schema", "value", "kind"),
    [
        ({"type": "integer"}, "x", "string"),
        ({"type": "integer"}, "5.5", "string"),
        ({"type": "integer"}, {"x": "5"}, "object"),
    ],
)
def test_existing_scalar_and_object_failures(ctx, response_factory, schema, value, kind):
    with pytest.raises(Failure):
        check(ctx, response_factory, schema, value, kind)
