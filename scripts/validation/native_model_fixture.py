"""Compatibility entry for the installed deterministic native model fixture."""

from alphadiana.testing.native_model_fixture import main, model_server

__all__ = ["main", "model_server"]

if __name__ == "__main__":
    main()
