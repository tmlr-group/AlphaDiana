# Retrospective four-cell Bio startup

Use [the tested setup and commands](https://github.com/tmlr-group/AlphaApollo/blob/main/docs/domains/bio/release-startup.md)
for Apollo 0.3.0, Core 0.1.5 and Diana/Bio 0.2.4.

1. Prepare an Apollo deployment using the retained zero-shot archives and
   immutable model-image bindings.
2. Run `prepare_db_on.py --deployment ... --archive-root ... --out ...`
   to bind the original labels, common scoring axes and metric source.
3. Run `run_db_on.py --manifest ... --manifest-sha256 ... --startup-only --out ...`
   through Diana's normal registered benchmark/subject/scorer runner.

Startup-only completes one real Hallmark per selected cell/split, verifies
its raw STATE evidence and records an incomplete, unscored unit. Every output
directory must be new. Omit startup-only only for a separately authorized
full evaluation; scoring requires all 50 Hallmarks per unit.

This provider is explicitly retrospective. Existing protected PerturbHD
preparation and admission are separate.
