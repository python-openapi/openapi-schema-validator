import re
import warnings
from base64 import b64encode
from typing import Any
from typing import cast
from unittest.mock import patch

import pytest
from jsonschema import SchemaError
from jsonschema import ValidationError
from jsonschema.exceptions import (
    _WrappedReferencingError as WrappedReferencingError,
)
from jsonschema.validators import Draft202012Validator
from jsonschema.validators import extend
from jsonschema.validators import validator_for
from referencing import Registry
from referencing import Resource
from referencing.exceptions import InvalidAnchor
from referencing.exceptions import NoSuchAnchor
from referencing.exceptions import PointerToNowhere
from referencing.jsonschema import DRAFT202012

from openapi_schema_validator import OAS30ReadValidator
from openapi_schema_validator import OAS30StrictValidator
from openapi_schema_validator import OAS30Validator
from openapi_schema_validator import OAS30WriteValidator
from openapi_schema_validator import OAS31Validator
from openapi_schema_validator import OAS32Validator
from openapi_schema_validator import oas30_format_checker
from openapi_schema_validator import oas30_strict_format_checker
from openapi_schema_validator import oas31_format_checker
from openapi_schema_validator import oas32_format_checker
from openapi_schema_validator import validate
from openapi_schema_validator._dialects import OAS31_BASE_DIALECT_ID
from openapi_schema_validator._dialects import OAS31_BASE_DIALECT_METASCHEMA
from openapi_schema_validator._dialects import OAS32_BASE_DIALECT_ID
from openapi_schema_validator._dialects import OAS32_BASE_DIALECT_METASCHEMA
from openapi_schema_validator._dialects import register_openapi_dialect
from openapi_schema_validator._regex import has_ecma_regex


class TestOAS30ValidatorFormatChecker:
    @pytest.fixture
    def format_checker(self):
        return OAS30Validator.FORMAT_CHECKER

    def test_required_checkers(self, format_checker):
        required_formats_set = {
            "int32",
            "int64",
            "float",
            "double",
            "byte",
            "binary",
            "date",
            "date-time",
            "password",
        }
        assert required_formats_set.issubset(
            set(format_checker.checkers.keys())
        )


class BaseTestOASValidatorValidate:
    @pytest.mark.parametrize(
        "format,value",
        [
            ("int32", "test"),
            ("int32", True),
            ("int32", 3.12),
            ("int32", ["test"]),
            ("int64", "test"),
            ("int64", True),
            ("int64", 3.12),
            ("int64", ["test"]),
            ("float", "test"),
            ("float", 3),
            ("float", True),
            ("float", ["test"]),
            ("double", "test"),
            ("double", 3),
            ("double", True),
            ("double", ["test"]),
            ("password", 3.12),
            ("password", True),
            ("password", 3),
            ("password", ["test"]),
        ],
    )
    def test_formats_ignored(
        self, format, value, validator_class, format_checker
    ):
        schema = {"format": format}
        validator = validator_class(schema, format_checker=format_checker)

        result = validator.validate(value)

        assert result is None

    @pytest.mark.parametrize("format", ["float", "double"])
    @pytest.mark.parametrize("value", [3, 3.14, 1.0])
    def test_number_float_and_double_valid(
        self, format, value, validator_class, format_checker
    ):
        schema = {"type": "number", "format": format}
        validator = validator_class(schema, format_checker=format_checker)

        result = validator.validate(value)

        assert result is None

    @pytest.mark.parametrize("value", ["test"])
    def test_string(self, validator_class, value):
        schema = {"type": "string"}
        validator = validator_class(schema)

        result = validator.validate(value)

        assert result is None

    @pytest.mark.parametrize("value", [True, 3, 3.12, None])
    def test_string_invalid(self, validator_class, value):
        schema = {"type": "string"}
        validator = validator_class(schema)

        with pytest.raises(ValidationError):
            validator.validate(value)

    def test_invalid_pattern_raises_expected_error(self, validator_class):
        schema = {"type": "string", "pattern": "["}
        validator = validator_class(schema)

        if has_ecma_regex():
            with pytest.raises(
                ValidationError,
                match="is not a valid regular expression",
            ):
                validator.validate("foo")
        else:
            with pytest.raises(re.error):
                validator.validate("foo")

    def test_invalid_pattern_rejected_by_validate_helper(
        self, validator_class
    ):
        schema = {"type": "string", "pattern": "["}

        with pytest.raises(SchemaError, match="is not a 'regex'"):
            validate("foo", schema, cls=validator_class)

    @pytest.mark.skipif(
        not has_ecma_regex(), reason="requires optional ecma-regex extra"
    )
    def test_z_escape_behaves_as_ecma_literal_escape(self, validator_class):
        schema = {"type": "string", "pattern": r"^foo\z"}
        validator = validator_class(schema)

        with pytest.raises(ValidationError, match="does not match"):
            validator.validate("foo")

        result = validator.validate("fooz")

        assert result is None

        result = validate("fooz", schema, cls=validator_class)

        assert result is None

    @pytest.mark.skipif(
        not has_ecma_regex(), reason="requires optional ecma-regex extra"
    )
    def test_escaped_z_pattern_is_allowed_with_ecma_regex(
        self, validator_class
    ):
        schema = {"type": "string", "pattern": r"^foo\\z$"}
        validator = validator_class(schema)

        result = validator.validate(r"foo\z")

        assert result is None

    def test_referencing(self, validator_class):
        name_schema = Resource.from_contents(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "string",
            }
        )
        age_schema = DRAFT202012.create_resource(
            {
                "type": "integer",
                "format": "int32",
                "minimum": 0,
                "maximum": 120,
            }
        )
        birth_date_schema = Resource.from_contents(
            {
                "type": "string",
                "format": "date",
            },
            default_specification=DRAFT202012,
        )
        registry = Registry().with_resources(
            [
                ("urn:name-schema", name_schema),
                ("urn:age-schema", age_schema),
                ("urn:birth-date-schema", birth_date_schema),
            ],
        )
        schema = {
            "type": "object",
            "required": ["name"],
            "properties": {
                "name": {"$ref": "urn:name-schema"},
                "age": {"$ref": "urn:age-schema"},
                "birth-date": {"$ref": "urn:birth-date-schema"},
            },
            "additionalProperties": False,
        }

        validator = validator_class(schema, registry=registry)
        result = validator.validate({"name": "John", "age": 23})

        assert result is None


class TestOAS30ValidatorValidate(BaseTestOASValidatorValidate):
    @pytest.fixture
    def validator_class(self):
        return OAS30Validator

    @pytest.fixture
    def format_checker(self):
        return oas30_format_checker

    @pytest.mark.parametrize(
        "format,value",
        [
            ("binary", True),
            ("binary", 3),
            ("binary", 3.12),
            ("binary", ["test"]),
            ("byte", True),
            ("byte", 3),
            ("byte", 3.12),
            ("byte", ["test"]),
        ],
    )
    def test_oas30_formats_ignored(
        self, format, value, validator_class, format_checker
    ):
        schema = {"format": format}
        validator = validator_class(schema, format_checker=format_checker)

        result = validator.validate(value)

        assert result is None

    @pytest.mark.parametrize("value", [b"test"])
    def test_string_disallow_binary(self, validator_class, value):
        schema = {"type": "string"}
        validator = validator_class(schema)

        with pytest.raises(ValidationError):
            validator.validate(value)

    @pytest.mark.parametrize("value", [b"test"])
    def test_string_binary_valid(self, validator_class, format_checker, value):
        schema = {"type": "string", "format": "binary"}
        validator = validator_class(schema, format_checker=format_checker)

        result = validator.validate(value)

        assert result is None

    @pytest.mark.parametrize("value", [True, 3, 3.12, None])
    def test_string_binary_invalid(
        self, validator_class, format_checker, value
    ):
        schema = {"type": "string", "format": "binary"}
        validator = validator_class(schema, format_checker=format_checker)

        with pytest.raises(ValidationError):
            validator.validate(value)

    @pytest.mark.parametrize(
        "schema_type",
        [
            "boolean",
            "array",
            "integer",
            "number",
            "string",
        ],
    )
    def test_null(self, validator_class, schema_type):
        schema = {"type": schema_type}
        validator = validator_class(schema)
        value = None

        with pytest.raises(ValidationError):
            validator.validate(value)

    @pytest.mark.parametrize("is_nullable", [True, False])
    def test_nullable_untyped(self, validator_class, is_nullable):
        schema = {"nullable": is_nullable}
        validator = validator_class(schema)
        value = None

        result = validator.validate(value)

        assert result is None

    @pytest.mark.parametrize(
        "schema_type",
        [
            "boolean",
            "array",
            "integer",
            "number",
            "string",
        ],
    )
    def test_nullable(self, validator_class, schema_type):
        schema = {"type": schema_type, "nullable": True}
        validator = validator_class(schema)
        value = None

        result = validator.validate(value)

        assert result is None

    def test_nullable_enum_without_none(self, validator_class):
        schema = {"type": "integer", "nullable": True, "enum": [1, 2, 3]}
        validator = validator_class(schema)
        value = None

        with pytest.raises(ValidationError):
            validator.validate(value)

    def test_nullable_enum_with_none(self, validator_class):
        schema = {"type": "integer", "nullable": True, "enum": [1, 2, 3, None]}
        validator = validator_class(schema)
        value = None

        result = validator.validate(value)

        assert result is None

    @pytest.mark.parametrize(
        "value",
        [
            b64encode(b"string").decode(),
            b64encode(b"\x00\x01\x02").decode(),
            "",
            "AQ==",
            "SGVsbG8=",
        ],
    )
    def test_string_format_byte_valid(self, validator_class, value):
        schema = {"type": "string", "format": "byte"}
        validator = validator_class(
            schema, format_checker=oas30_format_checker
        )

        result = validator.validate(value)

        assert result is None

    @pytest.mark.parametrize(
        "value",
        [
            "string",
            "SGVsbG8",
            "SGVsbG8===",
            "SGVsbG8$",
            "SGVsbG8 ",
            "SGVsbG8\n",
            "SGVsbG8_",
            "SGVsbG8-",
        ],
    )
    def test_string_format_byte_invalid(self, validator_class, value):
        schema = {"type": "string", "format": "byte"}
        validator = validator_class(
            schema, format_checker=oas30_format_checker
        )

        with pytest.raises(ValidationError, match="is not a 'byte'"):
            validator.validate(value)

    def test_allof_required(self, validator_class):
        schema = {
            "allOf": [
                {
                    "type": "object",
                    "properties": {"some_prop": {"type": "string"}},
                },
                {"type": "object", "required": ["some_prop"]},
            ]
        }
        validator = validator_class(
            schema, format_checker=oas30_format_checker
        )
        with pytest.raises(
            ValidationError, match="'some_prop' is a required property"
        ):
            validator.validate({"another_prop": "bla"})

    def test_required(self, validator_class):
        schema = {
            "type": "object",
            "properties": {"some_prop": {"type": "string"}},
            "required": ["some_prop"],
        }

        validator = validator_class(
            schema, format_checker=oas30_format_checker
        )
        with pytest.raises(
            ValidationError, match="'some_prop' is a required property"
        ):
            validator.validate({"another_prop": "bla"})
        assert validator.validate({"some_prop": "hello"}) is None

    def test_oneof_required(self, validator_class):
        instance = {
            "n3IwfId": "string",
        }
        schema = {
            "type": "object",
            "properties": {
                "n3IwfId": {"type": "string"},
                "wagfId": {"type": "string"},
            },
            "oneOf": [
                {"required": ["n3IwfId"]},
                {"required": ["wagfId"]},
            ],
        }
        validator = validator_class(
            schema, format_checker=oas30_format_checker
        )
        result = validator.validate(instance)
        assert result is None

    @pytest.mark.parametrize(
        "mapping_ref",
        [
            "#/components/schemas/Missing",
            "#missing-anchor",
            "#bad/frag",
        ],
    )
    def test_discriminator_handles_unresolvable_reference_kinds(
        self, mapping_ref
    ):
        schema = {
            "oneOf": [{"$ref": "#/components/schemas/MountainHiking"}],
            "discriminator": {
                "propertyName": "discipline",
                "mapping": {"mountain_hiking": mapping_ref},
            },
            "components": {
                "schemas": {
                    "MountainHiking": {
                        "type": "object",
                        "properties": {
                            "discipline": {"type": "string"},
                            "length": {"type": "integer"},
                        },
                        "required": ["discipline", "length"],
                    },
                },
            },
        }

        validator = OAS30Validator(
            schema,
            format_checker=oas30_format_checker,
        )
        with pytest.raises(
            ValidationError,
            match=f"reference '{mapping_ref}' could not be resolved",
        ):
            validator.validate(
                {
                    "discipline": "mountain_hiking",
                    "length": 10,
                }
            )

    @pytest.mark.parametrize(
        "mapping_ref, expected_cause",
        [
            ("#/components/schemas/Missing", PointerToNowhere),
            ("#missing-anchor", NoSuchAnchor),
            ("#bad/frag", InvalidAnchor),
        ],
    )
    def test_discriminator_unresolvable_reference_causes(
        self, mapping_ref, expected_cause
    ):
        schema = {
            "oneOf": [{"$ref": "#/components/schemas/MountainHiking"}],
            "discriminator": {
                "propertyName": "discipline",
                "mapping": {"mountain_hiking": mapping_ref},
            },
            "components": {
                "schemas": {
                    "MountainHiking": {
                        "type": "object",
                        "properties": {
                            "discipline": {"type": "string"},
                            "length": {"type": "integer"},
                        },
                        "required": ["discipline", "length"],
                    },
                },
            },
        }

        validator = OAS30Validator(
            schema,
            format_checker=oas30_format_checker,
        )

        with pytest.raises(WrappedReferencingError) as exc_info:
            cast(Any, validator)._validate_reference(
                ref=mapping_ref,
                instance={"discipline": "mountain_hiking", "length": 10},
            )

        assert isinstance(exc_info.value.__cause__, expected_cause)

    @pytest.mark.parametrize(
        "discipline, message",
        [
            ([1], "cannot be an array or object"),
            ({"a": 1}, "cannot be an array or object"),
            (5, "reference '#/components/schemas/5' could not be resolved"),
        ],
    )
    def test_discriminator_non_string_value(self, discipline, message):
        schema = {
            "oneOf": [{"$ref": "#/components/schemas/MountainHiking"}],
            "discriminator": {
                "propertyName": "discipline",
                "mapping": {
                    "mountain_hiking": "#/components/schemas/MountainHiking",
                },
            },
            "components": {
                "schemas": {
                    "MountainHiking": {
                        "type": "object",
                        "properties": {
                            "discipline": {"type": "string"},
                            "length": {"type": "integer"},
                        },
                        "required": ["discipline", "length"],
                    },
                },
            },
        }

        validator = OAS30Validator(
            schema,
            format_checker=oas30_format_checker,
        )

        with pytest.raises(ValidationError, match=re.escape(message)):
            validator.validate({"discipline": discipline, "length": 10})

    @pytest.mark.parametrize(
        "schema_type",
        [
            "oneOf",
            "anyOf",
            "allOf",
        ],
    )
    def test_oneof_discriminator(self, validator_class, schema_type):
        # We define a few components schemas
        components = {
            "MountainHiking": {
                "type": "object",
                "properties": {
                    "discipline": {
                        "type": "string",
                        # we allow both the explicitly matched mountain_hiking discipline
                        # and the implicitly matched MoutainHiking discipline
                        "enum": ["mountain_hiking", "MountainHiking"],
                    },
                    "length": {
                        "type": "integer",
                    },
                },
                "required": ["discipline", "length"],
            },
            "AlpineClimbing": {
                "type": "object",
                "properties": {
                    "discipline": {
                        "type": "string",
                        "enum": ["alpine_climbing"],
                    },
                    "height": {
                        "type": "integer",
                    },
                },
                "required": ["discipline", "height"],
            },
            "Route": {
                # defined later
            },
        }
        components["Route"][schema_type] = [
            {"$ref": "#/components/schemas/MountainHiking"},
            {"$ref": "#/components/schemas/AlpineClimbing"},
        ]

        # Add the components in a minimalis schema
        schema = {
            "$ref": "#/components/schemas/Route",
            "components": {"schemas": components},
        }

        if schema_type != "allOf":
            # use jsonschema validator when no discriminator is defined
            validator = validator_class(
                schema, format_checker=oas30_format_checker
            )
            with pytest.raises(
                ValidationError,
                match="is not valid under any of the given schemas",
            ):
                validator.validate(
                    {"something": "matching_none_of_the_schemas"}
                )
                assert False

        if schema_type == "anyOf":
            # use jsonschema validator when no discriminator is defined
            validator = validator_class(
                schema, format_checker=oas30_format_checker
            )
            with pytest.raises(
                ValidationError,
                match="is not valid under any of the given schemas",
            ):
                validator.validate(
                    {"something": "matching_none_of_the_schemas"}
                )
                assert False

        discriminator = {
            "propertyName": "discipline",
            "mapping": {
                "mountain_hiking": "#/components/schemas/MountainHiking",
                "alpine_climbing": "#/components/schemas/AlpineClimbing",
            },
        }
        schema["components"]["schemas"]["Route"][
            "discriminator"
        ] = discriminator

        # Optional: check we return useful result when the schema is wrong
        validator = validator_class(
            schema, format_checker=oas30_format_checker
        )

        with pytest.raises(
            ValidationError,
            match="is not of type 'object'",
        ):
            validator.validate("not-an-object")

        with pytest.raises(
            ValidationError, match="does not contain discriminating property"
        ):
            validator.validate({"something": "missing"})
            assert False

        # Check we get a non-generic, somehow usable, error message when a discriminated schema is failing
        with pytest.raises(
            ValidationError, match="'bad_string' is not of type 'integer'"
        ):
            validator.validate(
                {"discipline": "mountain_hiking", "length": "bad_string"}
            )
            assert False

        # Check explicit MountainHiking resolution
        validator.validate({"discipline": "mountain_hiking", "length": 10})

        # Check implicit MountainHiking resolution
        validator.validate({"discipline": "MountainHiking", "length": 10})

        # Check non resolvable implicit schema
        with pytest.raises(
            ValidationError,
            match="reference '#/components/schemas/other' could not be resolved",
        ):
            result = validator.validate({"discipline": "other"})
            assert False

    @pytest.mark.parametrize("schema_type", ["anyOf", "oneOf", "allOf"])
    def test_discriminator_value_outside_composition(self, schema_type):
        # "Admin" exists as a component but is not a composition branch,
        # so it must not replace the Cat/Dog composition.
        schema = {
            schema_type: [
                {"$ref": "#/components/schemas/Cat"},
                {"$ref": "#/components/schemas/Dog"},
            ],
            "discriminator": {"propertyName": "pet_type"},
            "components": {
                "schemas": {
                    "Cat": {
                        "type": "object",
                        "properties": {
                            "pet_type": {"type": "string"},
                            "meow": {"type": "boolean"},
                        },
                        "required": ["pet_type", "meow"],
                    },
                    "Dog": {
                        "type": "object",
                        "properties": {
                            "pet_type": {"type": "string"},
                            "bark": {"type": "boolean"},
                        },
                        "required": ["pet_type", "bark"],
                    },
                    "Admin": {
                        "type": "object",
                        "properties": {"pet_type": {"type": "string"}},
                        "required": ["pet_type"],
                    },
                },
            },
        }
        validator = OAS30Validator(schema, format_checker=oas30_format_checker)

        with pytest.raises(ValidationError):
            validator.validate({"pet_type": "Admin"})

        # A branch selected by the discriminator still validates.
        validator.validate({"pet_type": "Cat", "meow": True})

    def test_discriminator_allof_inline_branch_still_applies(self):
        schema = {
            "allOf": [
                {"type": "object", "required": ["x"]},
                {"$ref": "#/components/schemas/Cat"},
            ],
            "discriminator": {"propertyName": "pet_type"},
            "components": {
                "schemas": {
                    "Cat": {
                        "type": "object",
                        "properties": {
                            "pet_type": {"type": "string"},
                            "meow": {"type": "boolean"},
                        },
                        "required": ["pet_type", "meow"],
                    },
                },
            },
        }
        validator = OAS30Validator(schema, format_checker=oas30_format_checker)

        with pytest.raises(ValidationError, match="'x' is a required"):
            validator.validate({"pet_type": "Cat", "meow": True})

        validator.validate({"pet_type": "Cat", "meow": True, "x": 1})

    @pytest.mark.parametrize("is_nullable", [True, False])
    def test_nullable_ref(self, validator_class, is_nullable):
        """
        Tests that a field that points to a schema reference is null checked based on the $ref schema rather than
        on this schema
        :param is_nullable:  if the schema is marked as nullable. If not, validate an exception is raised on None
        """
        schema = {
            "$ref": "#/$defs/Pet",
            "$defs": {
                "NullableText": {"type": "string", "nullable": is_nullable},
                "Pet": {
                    "properties": {
                        "testfield": {"$ref": "#/$defs/NullableText"},
                    },
                },
            },
        }
        validator = validator_class(
            schema,
            format_checker=oas30_format_checker,
        )

        result = validator.validate({"testfield": "John"})
        assert result is None

        if is_nullable:
            result = validator.validate({"testfield": None})
            assert result is None
        else:
            with pytest.raises(
                ValidationError,
                match="None for not nullable",
            ):
                validator.validate({"testfield": None})
                assert False

    @pytest.mark.parametrize(
        "schema_type, not_nullable_regex",
        [
            ("oneOf", "None is not valid under any of the given schemas"),
            ("anyOf", "None is not valid under any of the given schemas"),
            ("allOf", "None for not nullable"),
        ],
    )
    @pytest.mark.parametrize("is_nullable", [True, False])
    def test_nullable_schema_combos(
        self, validator_class, is_nullable, schema_type, not_nullable_regex
    ):
        """
        This test ensures that nullablilty semantics are correct for oneOf, anyOf and allOf
        Specifically, nullable should checked on the children schemas
        :param is_nullable:  if the schema is marked as nullable. If not, validate an exception is raised on None
        :param schema_type: the schema type to validate
        :param not_nullable_regex: the expected raised exception if fields are marked as not nullable
        """
        schema = {
            "$ref": "#/$defs/Pet",
            "$defs": {
                "NullableText": {
                    "type": "string",
                    "nullable": (
                        False if schema_type == "oneOf" else is_nullable
                    ),
                },
                "NullableEnum": {
                    "type": "string",
                    "nullable": is_nullable,
                    "enum": ["John", "Alice", None],
                },
                "Pet": {
                    "properties": {
                        "testfield": {
                            schema_type: [
                                {"$ref": "#/$defs/NullableText"},
                                {"$ref": "#/$defs/NullableEnum"},
                            ]
                        }
                    },
                },
            },
        }
        validator = validator_class(
            schema,
            format_checker=oas30_format_checker,
        )

        if is_nullable:
            result = validator.validate({"testfield": None})
            assert result is None
        else:
            with pytest.raises(ValidationError, match=not_nullable_regex):
                validator.validate({"testfield": None})
                assert False

    def test_ref_ignores_sibling_keywords(self, validator_class):
        schema = {
            "$ref": "#/components/schemas/ItemTarget",
            "required": ["name"],
            "components": {
                "schemas": {
                    "PlainId": {
                        "type": "integer",
                    },
                    "NullableName": {
                        "type": "string",
                        "nullable": True,
                        "minLength": 2,
                    },
                    "ItemTarget": {
                        "type": "object",
                        "required": ["id"],
                        "properties": {
                            "id": {
                                "$ref": "#/components/schemas/PlainId",
                                "type": "integer",
                                "nullable": True,
                            },
                            "name": {
                                "$ref": "#/components/schemas/NullableName",
                                "type": "string",
                                "nullable": False,
                                "minLength": 10,
                            },
                            "code": {
                                "$ref": "#/components/schemas/NullableName",
                                "type": "integer",
                            },
                        },
                    },
                },
            },
        }
        validator = validator_class(
            schema,
            format_checker=oas30_format_checker,
        )

        assert validator.validate({"id": 1}) is None
        assert (
            validator.validate({"id": 1, "name": None, "code": "abc"}) is None
        )

        with pytest.raises(
            ValidationError, match="'id' is a required property"
        ):
            validator.validate({"name": "valid_name"})

        with pytest.raises(ValidationError, match="None for not nullable"):
            validator.validate({"id": None})

        with pytest.raises(ValidationError, match="is too short"):
            validator.validate({"id": 1, "name": "a"})


class TestOAS30ReadWriteValidatorValidate:
    def test_read_only(self):
        schema = {
            "type": "object",
            "properties": {"some_prop": {"type": "string", "readOnly": True}},
        }

        validator = OAS30WriteValidator(
            schema,
            format_checker=oas30_format_checker,
        )
        with pytest.raises(
            ValidationError,
            match="Tried to write read-only property with hello",
        ):
            validator.validate({"some_prop": "hello"})
        validator = OAS30ReadValidator(
            schema,
            format_checker=oas30_format_checker,
        )
        assert validator.validate({"some_prop": "hello"}) is None
        validator = OAS30Validator(
            schema,
            format_checker=oas30_format_checker,
        )
        assert validator.validate({"some_prop": "hello"}) is None

    def test_write_only(self):
        schema = {
            "type": "object",
            "properties": {"some_prop": {"type": "string", "writeOnly": True}},
        }

        validator = OAS30ReadValidator(
            schema,
            format_checker=oas30_format_checker,
        )
        with pytest.raises(
            ValidationError,
            match="Tried to read write-only property with hello",
        ):
            validator.validate({"some_prop": "hello"})
        validator = OAS30WriteValidator(
            schema,
            format_checker=oas30_format_checker,
        )
        assert validator.validate({"some_prop": "hello"}) is None
        validator = OAS30Validator(
            schema,
            format_checker=oas30_format_checker,
        )
        assert validator.validate({"some_prop": "hello"}) is None

    def test_required_read_only(self):
        schema = {
            "type": "object",
            "properties": {"some_prop": {"type": "string", "readOnly": True}},
            "required": ["some_prop"],
        }

        validator = OAS30ReadValidator(
            schema,
            format_checker=oas30_format_checker,
        )
        with pytest.raises(
            ValidationError, match="'some_prop' is a required property"
        ):
            validator.validate({"another_prop": "hello"})
        validator = OAS30WriteValidator(
            schema,
            format_checker=oas30_format_checker,
        )
        assert validator.validate({"another_prop": "hello"}) is None

    def test_required_write_only(self):
        schema = {
            "type": "object",
            "properties": {"some_prop": {"type": "string", "writeOnly": True}},
            "required": ["some_prop"],
        }

        validator = OAS30WriteValidator(
            schema,
            format_checker=oas30_format_checker,
        )
        with pytest.raises(
            ValidationError, match="'some_prop' is a required property"
        ):
            validator.validate({"another_prop": "hello"})
        validator = OAS30ReadValidator(
            schema,
            format_checker=oas30_format_checker,
        )
        assert validator.validate({"another_prop": "hello"}) is None

    def test_read_only_false(self):
        schema = {
            "type": "object",
            "properties": {"some_prop": {"type": "string", "readOnly": False}},
        }

        validator = OAS30WriteValidator(
            schema,
            format_checker=oas30_format_checker,
        )
        assert validator.validate({"some_prop": "hello"}) is None

    def test_write_only_false(self):
        schema = {
            "type": "object",
            "properties": {
                "some_prop": {"type": "string", "writeOnly": False}
            },
        }

        validator = OAS30ReadValidator(
            schema,
            format_checker=oas30_format_checker,
        )
        assert validator.validate({"some_prop": "hello"}) is None

    def test_ref_ignores_sibling_read_write_keywords(self):
        schema = {
            "type": "object",
            "required": ["id", "secret", "token"],
            "properties": {
                "id": {
                    "$ref": "#/components/schemas/PlainInt",
                    "readOnly": True,
                },
                "secret": {
                    "$ref": "#/components/schemas/PlainString",
                    "writeOnly": True,
                },
                "token": {
                    "$ref": "#/components/schemas/ReadOnlyString",
                    "readOnly": False,
                },
            },
            "components": {
                "schemas": {
                    "PlainInt": {"type": "integer"},
                    "PlainString": {"type": "string"},
                    "ReadOnlyString": {"type": "string", "readOnly": True},
                },
            },
        }

        write_validator = OAS30WriteValidator(
            schema,
            format_checker=oas30_format_checker,
        )
        read_validator = OAS30ReadValidator(
            schema,
            format_checker=oas30_format_checker,
        )
        default_validator = OAS30Validator(
            schema,
            format_checker=oas30_format_checker,
        )

        # Sibling readOnly: True on `id` and writeOnly: True on `secret`
        # are ignored
        assert (
            read_validator.validate({"id": 1, "secret": "abc", "token": "tok"})
            is None
        )
        assert (
            default_validator.validate(
                {"id": 1, "secret": "abc", "token": "tok"}
            )
            is None
        )

        # Target ReadOnlyString still enforces readOnly: True on write
        with pytest.raises(
            ValidationError,
            match="Tried to write read-only property with tok",
        ):
            write_validator.validate(
                {"id": 1, "secret": "abc", "token": "tok"}
            )

        # Sibling readOnly: True on `id` does not exempt `id` from
        # write_required or default required
        with pytest.raises(
            ValidationError, match="'id' is a required property"
        ):
            write_validator.validate({"secret": "abc"})
        with pytest.raises(
            ValidationError, match="'id' is a required property"
        ):
            default_validator.validate({"secret": "abc", "token": "tok"})

        # Sibling writeOnly: True on `secret` does not exempt `secret` from
        # read_required or default required
        with pytest.raises(
            ValidationError, match="'secret' is a required property"
        ):
            read_validator.validate({"id": 1, "token": "tok"})
        with pytest.raises(
            ValidationError, match="'secret' is a required property"
        ):
            default_validator.validate({"id": 1, "token": "tok"})


class TestOAS31ValidatorFormatChecker:
    @pytest.fixture
    def format_checker(self):
        return OAS31Validator.FORMAT_CHECKER

    def test_required_checkers(self, format_checker):
        required_formats_set = {
            # standard formats
            "int32",
            "int64",
            "float",
            "double",
            "password",
        }
        assert required_formats_set.issubset(
            set(format_checker.checkers.keys())
        )


class TestOAS31ValidatorValidate(BaseTestOASValidatorValidate):
    @pytest.fixture
    def validator_class(self):
        return OAS31Validator

    @pytest.fixture
    def format_checker(self):
        return oas31_format_checker

    @pytest.mark.parametrize("value", [b"test"])
    def test_string_disallow_binary(self, validator_class, value):
        schema = {"type": "string"}
        validator = validator_class(schema)

        with pytest.raises(ValidationError):
            validator.validate(value)

    @pytest.mark.parametrize("value", [b"test"])
    def test_string_binary_rejects_bytes(
        self, validator_class, format_checker, value
    ):
        schema = {"type": "string", "format": "binary"}
        validator = validator_class(schema, format_checker=format_checker)

        with pytest.raises(ValidationError):
            validator.validate(value)

    @pytest.mark.parametrize("value", [True, 3, 3.12, None])
    def test_string_binary_invalid(
        self, validator_class, format_checker, value
    ):
        schema = {"type": "string", "format": "binary"}
        validator = validator_class(schema, format_checker=format_checker)

        with pytest.raises(ValidationError):
            validator.validate(value)

    @pytest.mark.parametrize(
        "schema_type",
        [
            "boolean",
            "array",
            "integer",
            "number",
            "string",
        ],
    )
    def test_null(self, validator_class, schema_type):
        schema = {"type": schema_type}
        validator = validator_class(schema)
        value = None

        with pytest.raises(ValidationError):
            validator.validate(value)

    @pytest.mark.parametrize(
        "schema_type",
        [
            "boolean",
            "array",
            "integer",
            "number",
            "string",
        ],
    )
    def test_nullable(self, validator_class, schema_type):
        schema = {"type": [schema_type, "null"]}
        validator = validator_class(schema)
        value = None

        result = validator.validate(value)

        assert result is None

    def test_schema_validation(self, validator_class, format_checker):
        schema = {
            "type": "object",
            "required": ["name"],
            "properties": {
                "name": {"type": "string"},
                "age": {
                    "type": "integer",
                    "format": "int32",
                    "minimum": 0,
                    "nullable": True,
                },
                "birth-date": {
                    "type": "string",
                    "format": "date",
                },
            },
            "additionalProperties": False,
        }
        validator = validator_class(
            schema,
            format_checker=format_checker,
        )

        result = validator.validate({"name": "John", "age": 23})
        assert result is None

        with pytest.raises(ValidationError) as excinfo:
            validator.validate({"name": "John", "city": "London"})

        error = "Additional properties are not allowed ('city' was unexpected)"
        assert error in str(excinfo.value)

        with pytest.raises(ValidationError) as excinfo:
            validator.validate({"name": "John", "birth-date": "-12"})

        error = "'-12' is not a 'date'"
        assert error in str(excinfo.value)

    def test_schema_ref(self, validator_class, format_checker):
        schema = {
            "$ref": "#/$defs/Pet",
            "$defs": {
                "Pet": {
                    "required": ["id", "name"],
                    "properties": {
                        "id": {"type": "integer", "format": "int64"},
                        "name": {"type": "string"},
                        "tag": {"type": "string"},
                    },
                }
            },
        }
        validator = validator_class(
            schema,
            format_checker=format_checker,
        )

        result = validator.validate({"id": 1, "name": "John"})
        assert result is None

        with pytest.raises(ValidationError) as excinfo:
            validator.validate({"name": "John"})

        error = "'id' is a required property"
        assert error in str(excinfo.value)

    def test_schema_ref_applies_sibling_keywords(
        self, validator_class, format_checker
    ):
        schema = {
            "$ref": "#/$defs/Pet",
            "required": ["name"],
            "$defs": {
                "Pet": {
                    "type": "object",
                    "required": ["id"],
                    "properties": {
                        "id": {"type": "integer", "format": "int64"},
                        "name": {"type": "string"},
                    },
                }
            },
        }
        validator = validator_class(
            schema,
            format_checker=format_checker,
        )

        assert validator.validate({"id": 1, "name": "John"}) is None

        with pytest.raises(
            ValidationError, match="'name' is a required property"
        ):
            validator.validate({"id": 1})

        with pytest.raises(
            ValidationError, match="'id' is a required property"
        ):
            validator.validate({"name": "John"})

    @pytest.mark.parametrize(
        "value",
        [
            [1600, "Pennsylvania", "Avenue", "NW"],
            [1600, "Pennsylvania", "Avenue"],
        ],
    )
    def test_array_prefixitems(self, validator_class, format_checker, value):
        schema = {
            "type": "array",
            "prefixItems": [
                {"type": "number"},
                {"type": "string"},
                {"enum": ["Street", "Avenue", "Boulevard"]},
                {"enum": ["NW", "NE", "SW", "SE"]},
            ],
            "items": False,
        }
        validator = validator_class(
            schema,
            format_checker=format_checker,
        )

        result = validator.validate(value)

        assert result is None

    @pytest.mark.parametrize(
        "value",
        [
            [1600, "Pennsylvania", "Avenue", "NW", "Washington"],
        ],
    )
    def test_array_prefixitems_invalid(self, validator_class, value):
        schema = {
            "type": "array",
            "prefixItems": [
                {"type": "number"},
                {"type": "string"},
                {"enum": ["Street", "Avenue", "Boulevard"]},
                {"enum": ["NW", "NE", "SW", "SE"]},
            ],
            "items": False,
        }
        validator = validator_class(
            schema,
            format_checker=oas31_format_checker,
        )

        with pytest.raises(ValidationError) as excinfo:
            validator.validate(value)

        errors = [
            # jsonschema < 4.20.0
            "Expected at most 4 items, but found 5",
            # jsonschema >= 4.20.0
            "Expected at most 4 items but found 1 extra",
        ]
        assert any(error in str(excinfo.value) for error in errors)

    def test_discriminator_is_annotation_only(self, validator_class):
        schema = {
            "components": {
                "schemas": {
                    "A": {
                        "type": "object",
                        "properties": {"kind": {"type": "string"}},
                        "required": ["kind"],
                    },
                    "B": {
                        "type": "object",
                        "properties": {
                            "kind": {"type": "string"},
                            "other": {"type": "string"},
                        },
                        "required": ["kind"],
                    },
                }
            },
            "oneOf": [
                {"$ref": "#/components/schemas/A"},
                {"$ref": "#/components/schemas/B"},
            ],
            "discriminator": {"propertyName": "kind"},
        }

        validator = validator_class(schema)

        # A payload valid for both schemas A and B
        instance = {"kind": "B"}

        # oneOf fails because it matches BOTH A and B, discriminator does not restrict it
        with pytest.raises(ValidationError):
            validator.validate(instance)

    @pytest.mark.parametrize(
        "mapping_ref",
        [
            "#/components/schemas/Missing",
            "#missing-anchor",
            "#bad/frag",
        ],
    )
    def test_discriminator_unresolvable_reference_ignored(
        self, validator_class, mapping_ref
    ):
        schema = {
            "oneOf": [{"$ref": "#/components/schemas/MountainHiking"}],
            "discriminator": {
                "propertyName": "discipline",
                "mapping": {"mountain_hiking": mapping_ref},
            },
            "components": {
                "schemas": {
                    "MountainHiking": {
                        "type": "object",
                        "properties": {
                            "discipline": {"type": "string"},
                            "length": {"type": "integer"},
                        },
                        "required": ["discipline", "length"],
                    },
                },
            },
        }

        validator = validator_class(schema)

        # It should not raise any referencing errors because discriminator mapping is annotation-only
        validator.validate(
            {"discipline": "mountain_hiking", "length": 10},
        )


class TestOAS32ValidatorValidate(TestOAS31ValidatorValidate):
    """OAS 3.2 uses the OAS 3.2 published dialect resources."""

    @pytest.fixture
    def validator_class(self):
        return OAS32Validator

    @pytest.fixture
    def format_checker(self):
        return oas32_format_checker

    def test_validator_is_distinct_from_oas31(self):
        assert OAS32Validator is not OAS31Validator

    def test_format_checker_is_distinct_from_oas31(self):
        assert oas32_format_checker is not oas31_format_checker

    def test_validator_shares_oas31_behavior(self):
        assert OAS32Validator.VALIDATORS == OAS31Validator.VALIDATORS

    def test_validator_has_oas32_dialect_metaschema(self):
        assert OAS32Validator.META_SCHEMA["$id"] == OAS32_BASE_DIALECT_ID

    def test_format_validation_int32(self, validator_class):
        schema = {"type": "integer", "format": "int32"}
        validator = validator_class(
            schema, format_checker=oas32_format_checker
        )

        result = validator.validate(42)
        assert result is None

        with pytest.raises(ValidationError):
            validator.validate(9999999999)

    def test_format_validation_date(self, validator_class):
        schema = {"type": "string", "format": "date"}
        validator = validator_class(
            schema, format_checker=oas32_format_checker
        )

        result = validator.validate("2024-01-15")
        assert result is None

        with pytest.raises(ValidationError):
            validator.validate("not-a-date")

    def test_schema_with_allof(self, validator_class):
        schema = {
            "allOf": [
                {"type": "object", "properties": {"id": {"type": "integer"}}},
                {"type": "object", "properties": {"name": {"type": "string"}}},
            ]
        }
        validator = validator_class(schema)

        result = validator.validate({"id": 1, "name": "test"})
        assert result is None

        with pytest.raises(ValidationError):
            validator.validate({"id": "not-an-integer"})

    def test_check_schema_accepts_oas32_discriminator_default_mapping(self):
        schema = {
            "type": "object",
            "discriminator": {
                "propertyName": "kind",
                "defaultMapping": "#/components/schemas/Pet",
            },
        }

        OAS32Validator.check_schema(schema)

    def test_oas31_check_schema_rejects_discriminator_default_mapping(self):
        schema = {
            "type": "object",
            "discriminator": {
                "propertyName": "kind",
                "defaultMapping": "#/components/schemas/Pet",
            },
        }

        with pytest.raises(SchemaError):
            OAS31Validator.check_schema(schema)

    def test_oas32_check_schema_does_not_fetch_remote_metaschemas(self):
        schema = {
            "type": "object",
            "discriminator": {
                "propertyName": "kind",
                "defaultMapping": "#/components/schemas/Pet",
            },
        }

        with patch("urllib.request.urlopen") as urlopen:
            OAS32Validator.check_schema(schema)

        urlopen.assert_not_called()


class TestOAS30StrictValidator:
    """
    Tests for OAS30StrictValidator which follows OAS spec strictly:
    - type: string only accepts str (not bytes)
    - format: binary also only accepts str (no special bytes handling)
    """

    def test_strict_string_rejects_bytes(self):
        """Strict validator rejects bytes for plain string type."""
        schema = {"type": "string"}
        validator = OAS30StrictValidator(schema)

        with pytest.raises(ValidationError):
            validator.validate(b"test")

    def test_strict_string_accepts_str(self):
        """Strict validator accepts str for string type."""
        schema = {"type": "string"}
        validator = OAS30StrictValidator(schema)

        result = validator.validate("test")
        assert result is None

    def test_strict_binary_format_rejects_bytes(self):
        """Strict validator rejects bytes even with binary format."""
        schema = {"type": "string", "format": "binary"}
        validator = OAS30StrictValidator(
            schema, format_checker=oas30_format_checker
        )

        with pytest.raises(ValidationError):
            validator.validate(b"test")

    def test_strict_binary_format_rejects_str(self):
        """
        Strict validator with binary format rejects strings.
        Binary format is for bytes in OAS, not plain strings.
        """
        schema = {"type": "string", "format": "binary"}
        validator = OAS30StrictValidator(
            schema, format_checker=oas30_strict_format_checker
        )

        # Binary format expects actual binary data (bytes in Python)
        # Plain strings fail format validation because they are not valid base64
        # Note: "test" is actually valid base64, so use "not base64" which is not
        with pytest.raises(ValidationError, match="is not a 'binary'"):
            validator.validate("not base64")

    def test_strict_validator_ref_ignores_sibling_keywords(self):
        schema = {
            "$ref": "#/components/schemas/NullableText",
            "type": "string",
            "nullable": False,
            "minLength": 10,
            "components": {
                "schemas": {
                    "NullableText": {
                        "type": "string",
                        "nullable": True,
                        "minLength": 2,
                    }
                }
            },
        }
        validator = OAS30StrictValidator(
            schema, format_checker=oas30_strict_format_checker
        )

        assert validator.validate("abc") is None
        assert validator.validate(None) is None

        with pytest.raises(ValidationError, match="is too short"):
            validator.validate("a")


class TestValidatorForDiscovery:
    def test_oas31_base_dialect_resolves_to_oas31_validator(self):
        schema = {"$schema": OAS31_BASE_DIALECT_ID}

        validator_class = validator_for(schema)

        assert validator_class is OAS31Validator

    def test_oas31_base_dialect_discovery_has_no_deprecation_warning(self):
        schema = {"$schema": OAS31_BASE_DIALECT_ID}

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            validator_for(schema)

        assert not any(
            issubclass(warning.category, DeprecationWarning)
            for warning in caught
        )

    def test_oas32_base_dialect_resolves_to_oas32_validator(self):
        schema = {"$schema": OAS32_BASE_DIALECT_ID}

        validator_class = validator_for(schema)

        assert validator_class is OAS32Validator

    def test_oas32_base_dialect_discovery_has_no_deprecation_warning(self):
        schema = {"$schema": OAS32_BASE_DIALECT_ID}

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            validator_for(schema)

        assert not any(
            issubclass(warning.category, DeprecationWarning)
            for warning in caught
        )

    def test_oas31_base_dialect_keeps_oas_keyword_behavior(self):
        schema = {
            "$schema": OAS31_BASE_DIALECT_ID,
            "type": "object",
            "required": ["kind"],
            "properties": {"kind": {"type": "string"}},
            "discriminator": {"propertyName": "kind"},
            "xml": {"name": "Pet"},
            "example": {"kind": "cat"},
        }

        validator_class = validator_for(schema)
        validator = validator_class(
            schema, format_checker=oas31_format_checker
        )

        result = validator.validate({"kind": "cat"})

        assert result is None

    def test_draft_2020_12_discovery_is_unchanged(self):
        schema = {"$schema": "https://json-schema.org/draft/2020-12/schema"}

        validator_class = validator_for(schema)

        assert validator_class is Draft202012Validator

    def test_openapi_dialect_registration_is_idempotent(self):
        register_openapi_dialect(
            validator=OAS31Validator,
            dialect_id=OAS31_BASE_DIALECT_ID,
            version_name="oas31",
            metaschema=OAS31_BASE_DIALECT_METASCHEMA,
        )
        register_openapi_dialect(
            validator=OAS31Validator,
            dialect_id=OAS31_BASE_DIALECT_ID,
            version_name="oas31",
            metaschema=OAS31_BASE_DIALECT_METASCHEMA,
        )

        validator_class = validator_for({"$schema": OAS31_BASE_DIALECT_ID})

        assert validator_class is OAS31Validator

    def test_openapi_dialect_registration_does_not_replace_validator(self):
        another_oas31_validator = extend(OAS31Validator, {})

        registered_validator = register_openapi_dialect(
            validator=another_oas31_validator,
            dialect_id=OAS31_BASE_DIALECT_ID,
            version_name="oas31",
            metaschema=OAS31_BASE_DIALECT_METASCHEMA,
        )

        assert registered_validator is OAS31Validator
        assert (
            validator_for({"$schema": OAS31_BASE_DIALECT_ID}) is OAS31Validator
        )

    def test_openapi_oas32_dialect_registration_is_idempotent(self):
        register_openapi_dialect(
            validator=OAS32Validator,
            dialect_id=OAS32_BASE_DIALECT_ID,
            version_name="oas32",
            metaschema=OAS32_BASE_DIALECT_METASCHEMA,
        )
        register_openapi_dialect(
            validator=OAS32Validator,
            dialect_id=OAS32_BASE_DIALECT_ID,
            version_name="oas32",
            metaschema=OAS32_BASE_DIALECT_METASCHEMA,
        )

        validator_class = validator_for({"$schema": OAS32_BASE_DIALECT_ID})

        assert validator_class is OAS32Validator
