# Optional Apollo adapter

`adapter.py` owns Diana's Apollo integration. It uses Apollo's installed public
execution API, importing the optional provider only during setup/validation.
`from alphadiana.integrations.apollo import ApolloAgent` is the canonical import;
`alphadiana.integrations.apollo.adapter` is an exact module alias for existing clients.

Diana's base installation, other agents, data/scoring and capture readers do not
require Apollo. No sibling checkout, editable provider, submodule or private
Apollo implementation is used. Missing/incompatible providers retain the existing
explicit errors. Provider artifacts must belong to the approved offline
combination; the structural move does not change the execution wire contract.
