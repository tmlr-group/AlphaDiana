# Issue 139: prepared catalogs and benchmark views

The existing pinned-source generators and digest sidecars under
`data_preprocess/robotics` own prepared task identities. Native benchmarks own
selection, episode/seed expansion, protocol settings and scorer binding. They
now read the prepared resources through a small standard-library loader rooted
at the installed `alphadiana` package, without importing data preparation,
Pydantic or simulator dependencies.

The audit found two exact duplicate catalogs:

| Resource | Rows | SHA-256 |
| --- | ---: | --- |
| `liberopro_task_catalog.jsonl` | 160 | `c48ea4a57729a530cd75efad7691a37c3d0ca8b6168ed12ea976680f43d96e14` |
| `robocasa365_target50.jsonl` | 50 | `99a1d9e26144edde4a0cfc08d3b0a426d2ba8a4a856c5af9830d7cf93c5eefc4` |

Their historical benchmark resource paths remain generated compatibility
copies, checked against the canonical snapshots. This consolidates authority;
it deliberately does not claim that the two compatibility files disappeared
from source or wheels. No symlinks or packaging hooks were introduced. The
LIBERO-Pro asset digest table, standard LIBERO task catalog and issue-613
RoboCasa snapshot are distinct and remain unchanged. All producer pins,
sidecars, initial conditions, task metadata and scorer choices are preserved.

`robotics-catalog-authority-proof.json` executes the exact benchmark module
from baseline `1e3d1d917f4b78ce2d229e46791e571cbf2bf5c2` against verified
unchanged resource bytes. Complete task dictionaries and public projections
match for all 160 LIBERO-Pro and 50 RoboCasa tasks plus reordered selection,
seed/split and multi-episode cases. Its SHA-256 is
`4f60da6cb837594c83460546d57ab2c1fd2b595aa7e99d9c4decb323c5dc66c5`.

The Python 3.13 source selection passed **144 tests, one explicit CALVIN
checkout/fork skip**, in 0.65 seconds. It includes benchmark selection/error
contracts, all robotics preparation tests and nine new catalog-authority
cases. Receipt: `20261104T131339821870Z-robotics-catalog-authority-app-profile`.
The first minimal-environment attempt is retained: 137 passed, one skipped,
seven failures because the optional Core CLI app was absent. The successful
repeat used the existing read-only app-equipped profile with unchanged source.

The same resource checks are designed to run against the installed wheel;
source success alone does not establish that packaging gate. No simulator,
asset download, policy model or GPU execution is claimed.
