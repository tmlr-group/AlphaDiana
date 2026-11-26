# Evaluation composition

`components.py` explicitly loads built-in capabilities when requested. Each
registry lives with its capability (`benchmarks`, `harness`, `scorer`,
`measurement`, or `engine.sandbox`); capabilities do not import this composition
module to register themselves. Importing setup does not load optional runtimes.

`workflows.components` and `engine.components` are exact module aliases for
existing callers. Their class objects, registry state, registration keys remain shared. Historical pickle globals remain readable through these exports;
new registry reflection identifies the existing capability owner. Measurement contracts live in
`measurement.observations`; both older observations modules remain aliases.
