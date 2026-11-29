"""Subject configuration primitives, independent of workflow composition."""

import os


def resolve_agent_setting(
    config: dict,
    key: str,
    env_var: str,
    *,
    default: str = "",
) -> str:
    value = config.get(key, default)
    if value is None:
        value = default
    if isinstance(value, str):
        stripped = value.strip()
        if stripped and stripped.upper() != "EMPTY":
            return stripped
    env_value = os.environ.get(env_var, "").strip()
    if env_value:
        return env_value
    return value if isinstance(value, str) else default

def coerce_config_bool(value: object, *, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "on"}:
            return True
        if normalized in {"0", "false", "no", "off"}:
            return False
    return default
