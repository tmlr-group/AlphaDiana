# Service implementations

Evaluation owns Diana's job lifecycle, analysis workers and GUI provider.
Research owns workspace operations and uses the shared [review store](../results/review/README.md).
Core GUI calls the evaluation provider through the published `alphadiana.evaluation_service.api` path.
Compatibility modules forward published imports to their implementation.

- [`_compat`](_compat/)
- [`evaluation`](evaluation/)
- [`research`](research/)
