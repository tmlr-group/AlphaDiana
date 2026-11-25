"""Public, no-execution configuration validation for the OpenCode harness."""

OPENCODE_CONFIG_API_VERSION = 1
__all__ = ["OPENCODE_CONFIG_API_VERSION", "validate_config"]


def validate_config(config: dict) -> None:
    """Check supported options and runtime applicability without starting work."""
    from alphadiana.harness.opencode.configuration import validate_config as validate

    validate(config)
