# Evaluation dashboard ownership and validation

The Core evaluation application loads version 1 of the public provider at
`alphadiana.evaluation_service.api`. Diana implements the provider in
`alphadiana.services.evaluation.api`. `DashboardService` retains the existing result,
configuration, job, resume, credential-reference and deployment decisions.
`AnalysisJobs` retains canonical analysis workers and completed exports.
Importing the public provider starts no workers, creates no directories, changes
no environment variables and imports no HTTP application or other business repo.

AlphaCore GUI owns the React source, HTTP routes, packaged assets and launcher.
The initial extraction supplied forwarding entries. The canonical 0.2 layout
removed those entries. Use `alpha-evaluation-dashboard` with the
`alphacore-gui[evaluation]` package from the approved combination.
AlphaDiana retains the domain models and worker entry points.
[Current dashboard setup](../workspaces/dashboard.md#install) ·
[Original 0.2 cutover](0.2-canonical-layout.md)

On 2026-11-04 (Asia/Hong_Kong), Python 3.13.18 on the task Mac passed 37 combined
service, HTTP, compatibility, worker/export and shutdown cases. The existing
real analysis worker generated PNG/SVG/PDF, canonical report JSON and ZIP exports;
abrupt-parent-exit cases preserved interruption and resubmission behavior. The
records were constructed fixtures, with no solver or paid judge requests.
Twenty-seven Core GUI tests and the original frontend build and ESLint also
passed. Evidence labels are `public-service-http-worker-fixed`,
`combined-app-tests`, `diana-frontend-baseline-build` and
`diana-frontend-baseline-lint` in the task evidence directory.

The first worker run found a Darwin exiting-process-group permission race.
An independent 80-child probe reproduced EPERM during group existence checking
for an already exiting child. Shutdown now treats that error as benign only if
the owned child is reaped within a bounded wait and `killpg(pid, 0)` then proves
the group is missing. Live, inaccessible and residual groups still raise the
original permission error. Adversarial cases pin these distinctions.

The November 4 checks above cover the extraction. For installed-wheel and
later browser results, see [validation records](../validation/README.md).
ROCK deployment and GPU workloads have their own validation profiles.
