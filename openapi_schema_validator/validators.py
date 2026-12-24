from collections.abc import Iterator
from collections.abc import Mapping
from functools import lru_cache
from typing import Any
from typing import cast

from jsonschema import _keywords
from jsonschema import _legacy_keywords
from jsonschema.exceptions import SchemaError
from jsonschema.exceptions import ValidationError
from jsonschema.protocols import Validator
from jsonschema.validators import Draft4Validator
from jsonschema.validators import Draft7Validator
from jsonschema.validators import Draft202012Validator
from jsonschema.validators import create
from jsonschema.validators import extend
from jsonschema.validators import validator_for

from openapi_schema_validator import _format as oas_format
from openapi_schema_validator import _keywords as oas_keywords
from openapi_schema_validator import _types as oas_types
from openapi_schema_validator._dialects import OAS31_BASE_DIALECT_ID
from openapi_schema_validator._dialects import OAS31_BASE_DIALECT_METASCHEMA
from openapi_schema_validator._dialects import OAS32_BASE_DIALECT_ID
from openapi_schema_validator._dialects import OAS32_BASE_DIALECT_METASCHEMA
from openapi_schema_validator._dialects import register_openapi_dialect
from openapi_schema_validator._references import (
    iter_unchecked_reference_targets,
)
from openapi_schema_validator._specifications import (
    REGISTRY as OPENAPI_SPECIFICATIONS,
)
from openapi_schema_validator._types import oas31_type_checker

_CHECK_SCHEMA_UNSET = object()
_DRAFT4_META_SCHEMA = OPENAPI_SPECIFICATIONS.contents(
    "http://json-schema.org/draft-04/schema#",
)
_OAS30_SCHEMA_CHECKER = extend(
    Draft4Validator, {"if": Draft7Validator.VALIDATORS["if"]}
)
# Keep the metaschema private and anonymous so its recursive references use
# this conditional without switching back to the registered Draft 4 validator.
_OAS30_CHECK_SCHEMA = {
    "definitions": _DRAFT4_META_SCHEMA["definitions"],
    "type": _DRAFT4_META_SCHEMA["type"],
    "if": {"required": ["$ref"]},
    "then": {"properties": {"$ref": {"type": "string"}}},
    "else": {
        "properties": _DRAFT4_META_SCHEMA["properties"],
        "dependencies": _DRAFT4_META_SCHEMA["dependencies"],
    },
}


def check_openapi_schema(
    cls: Any,
    schema: Any,
    format_checker: Any = _CHECK_SCHEMA_UNSET,
) -> None:
    if format_checker is _CHECK_SCHEMA_UNSET:
        format_checker = cls.FORMAT_CHECKER

    validator_class = validator_for(cls.META_SCHEMA, default=cls)

    validator_for_metaschema = validator_class(
        cls.META_SCHEMA,
        format_checker=format_checker,
        registry=OPENAPI_SPECIFICATIONS,
    )

    _raise_first_schema_error(validator_for_metaschema, schema)


def _check_oas30_schema(
    cls: Any,
    schema: Any,
    format_checker: Any = _CHECK_SCHEMA_UNSET,
    *,
    check_references: bool = True,
) -> None:
    if format_checker is _CHECK_SCHEMA_UNSET:
        format_checker = cls.FORMAT_CHECKER

    validator = _OAS30_SCHEMA_CHECKER(
        _OAS30_CHECK_SCHEMA,
        format_checker=format_checker,
        registry=OPENAPI_SPECIFICATIONS,
    )
    _raise_first_schema_error(validator, schema)
    if not check_references or not isinstance(schema, Mapping):
        return
    # Reference siblings are ignored above, so check local reference
    # targets the structural check did not reach.
    for target in iter_unchecked_reference_targets(schema):
        _raise_first_schema_error(validator, target)


def _check_oas30_variant_schema(
    cls: Any,
    schema: Any,
    format_checker: Any = Draft4Validator.FORMAT_CHECKER,
    *,
    check_references: bool = True,
) -> None:
    # These variants previously inherited jsonschema's Draft 4 format checks.
    _check_oas30_schema(
        cls, schema, format_checker, check_references=check_references
    )


def supports_reference_check(cls: Any) -> bool:
    """Whether ``cls.check_schema`` accepts ``check_references``."""
    check = getattr(cls.check_schema, "__func__", None)
    return check in (_check_oas30_schema, _check_oas30_variant_schema)


def _raise_first_schema_error(validator: Validator, schema: Any) -> None:
    for error in validator.iter_errors(schema):
        raise SchemaError.create_from(error)


def _oas30_id_of(schema: Any) -> str:
    if isinstance(schema, dict) and "$ref" not in schema:
        return schema.get("id", "")  # type: ignore[no-any-return]
    return ""


OAS30_VALIDATORS = cast(
    Any,
    {
        "multipleOf": _keywords.multipleOf,
        # exclusiveMaximum supported inside maximum_draft3_draft4
        "maximum": _legacy_keywords.maximum_draft3_draft4,
        # exclusiveMinimum supported inside minimum_draft3_draft4
        "minimum": _legacy_keywords.minimum_draft3_draft4,
        "maxLength": _keywords.maxLength,
        "minLength": _keywords.minLength,
        "pattern": oas_keywords.pattern,
        "maxItems": _keywords.maxItems,
        "minItems": _keywords.minItems,
        "uniqueItems": _keywords.uniqueItems,
        "maxProperties": _keywords.maxProperties,
        "minProperties": _keywords.minProperties,
        "enum": _keywords.enum,
        # adjusted to OAS
        "type": oas_keywords.type,
        "allOf": oas_keywords.allOf,
        "oneOf": oas_keywords.oneOf,
        "anyOf": oas_keywords.anyOf,
        "not": _keywords.not_,
        "items": oas_keywords.items,
        "properties": _keywords.properties,
        "required": oas_keywords.required,
        "additionalProperties": oas_keywords.additionalProperties,
        # TODO: adjust description
        "format": oas_keywords.format,
        # TODO: adjust default
        "$ref": _keywords.ref,
        # fixed OAS fields
        "discriminator": oas_keywords.not_implemented,
        "readOnly": oas_keywords.not_implemented,
        "writeOnly": oas_keywords.not_implemented,
        "xml": oas_keywords.not_implemented,
        "externalDocs": oas_keywords.not_implemented,
        "example": oas_keywords.not_implemented,
        "deprecated": oas_keywords.not_implemented,
    },
)


def _build_oas30_validator() -> Any:
    return create(
        meta_schema=_DRAFT4_META_SCHEMA,
        validators=OAS30_VALIDATORS,
        type_checker=oas_types.oas30_type_checker,
        format_checker=oas_format.oas30_format_checker,
        # NOTE: version causes conflict with global jsonschema validator
        # See https://github.com/python-openapi/openapi-schema-validator/pull/12
        # version="oas30",
        id_of=_oas30_id_of,
        applicable_validators=_legacy_keywords.ignore_ref_siblings,
    )


def _build_oas31_validator() -> Any:
    validator = extend(
        Draft202012Validator,
        {
            # adjusted to OAS
            "pattern": oas_keywords.pattern,
            "description": oas_keywords.not_implemented,
            # fixed OAS fields
            # discriminator is annotation-only in OAS 3.1+
            "discriminator": oas_keywords.not_implemented,
            "xml": oas_keywords.not_implemented,
            "externalDocs": oas_keywords.not_implemented,
            "example": oas_keywords.not_implemented,
        },
        type_checker=oas31_type_checker,
        format_checker=oas_format.oas31_format_checker,
    )
    return register_openapi_dialect(
        validator=validator,
        dialect_id=OAS31_BASE_DIALECT_ID,
        version_name="oas31",
        metaschema=OAS31_BASE_DIALECT_METASCHEMA,
    )


def _build_oas32_validator() -> Any:
    validator = extend(
        OAS31Validator,
        {},
        format_checker=oas_format.oas32_format_checker,
    )
    return register_openapi_dialect(
        validator=validator,
        dialect_id=OAS32_BASE_DIALECT_ID,
        version_name="oas32",
        metaschema=OAS32_BASE_DIALECT_METASCHEMA,
    )


OAS30Validator = _build_oas30_validator()
OAS30StrictValidator = extend(
    OAS30Validator,
    validators={
        "type": oas_keywords.strict_type,
    },
    type_checker=oas_types.oas30_type_checker,
    format_checker=oas_format.oas30_strict_format_checker,
    # NOTE: version causes conflict with global jsonschema validator
    # See https://github.com/python-openapi/openapi-schema-validator/pull/12
    # version="oas30-strict",
)
OAS30ReadValidator = extend(
    OAS30Validator,
    validators={
        "required": oas_keywords.read_required,
        "writeOnly": oas_keywords.read_writeOnly,
    },
)
OAS30WriteValidator = extend(
    OAS30Validator,
    validators={
        "required": oas_keywords.write_required,
        "readOnly": oas_keywords.write_readOnly,
    },
)

_jsonschema_evolve = OAS30Validator.evolve


def _evolve_oas30(validator: Any, **changes: Any) -> Any:
    schema = changes.get("schema", validator.schema)
    # jsonschema selects a validator from $schema before filtering keywords.
    # Runs on every descend: check the common dict case without the ABC.
    if (
        (type(schema) is dict or isinstance(schema, Mapping))
        and "$schema" in schema
        and "$ref" in schema
    ):
        schema = dict(schema)
        del schema["$schema"]
        changes["schema"] = schema
    return _jsonschema_evolve(validator, **changes)


for _oas30_validator in (
    OAS30Validator,
    OAS30StrictValidator,
    OAS30ReadValidator,
    OAS30WriteValidator,
):
    _oas30_validator.evolve = _evolve_oas30

OAS31Validator = _build_oas31_validator()
OAS32Validator = _build_oas32_validator()

# Override the generated methods to use the dialect-specific schema checks
# and keep metaschema resolution local.
OAS30Validator.check_schema = classmethod(_check_oas30_schema)
OAS30StrictValidator.check_schema = classmethod(_check_oas30_variant_schema)
OAS30ReadValidator.check_schema = classmethod(_check_oas30_variant_schema)
OAS30WriteValidator.check_schema = classmethod(_check_oas30_variant_schema)
OAS31Validator.check_schema = classmethod(check_openapi_schema)
OAS32Validator.check_schema = classmethod(check_openapi_schema)


@lru_cache(maxsize=None)
def build_enforce_properties_required_validator(
    validator_class: Any,
) -> type[Validator]:
    properties_validator = validator_class.VALIDATORS.get("properties")
    required_validator = validator_class.VALIDATORS.get("required")

    def enforce_properties(
        validator: Any,
        properties: Any,
        instance: Any,
        schema: Mapping[str, Any],
    ) -> Iterator[Any]:
        if properties_validator is not None:
            yield from properties_validator(
                validator, properties, instance, schema
            )

        if not validator.is_type(instance, "object"):
            return

        if required_validator is not None:
            schema_required = (
                schema.get("required", []) if isinstance(schema, dict) else []
            )
            missing_props = [
                p for p in properties.keys() if p not in schema_required
            ]
            if missing_props:
                yield from required_validator(
                    validator, missing_props, instance, schema
                )

    extended_validator = extend(
        validator_class,
        validators={"properties": enforce_properties},
    )
    if hasattr(validator_class, "check_schema"):
        extended_validator.check_schema = classmethod(
            validator_class.check_schema.__func__
        )
    if validator_class.evolve is _evolve_oas30:
        extended_validator.evolve = _evolve_oas30
    return cast(type[Validator], extended_validator)
