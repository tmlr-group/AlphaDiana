# Service implementations

Evaluation owns Diana's job lifecycle, analysis workers and GUI provider.
Research routes workspace operations to their owners.
Observations owns stream collection, index queries and recovery through the shared
[workspace store](../results/review/README.md).
Core GUI calls the evaluation provider through the published `alphadiana.evaluation_service.api` path.
Compatibility modules forward published imports to their implementation.

- [`_compat`](_compat/)
- [`evaluation`](evaluation/)
- [`observations`](observations/)
- [`research`](research/)
