# Evaluation dashboard ownership and validation

The public `alphadiana.evaluation_service.api` version 1 is the provider contract for the
Core evaluation application. `DashboardService` retains the existing result,
configuration, job, resume, credential-reference and deployment decisions.
`AnalysisJobs` retains canonical analysis workers and completed exports.
Importing the public provider starts no workers, creates no directories, changes
no environment variables and imports no HTTP application or other business repo.

Core GUI owns the existing React source, HTTP route declarations, packaged assets
and launcher. The legacy Diana ASGI, route and shell entry points forward there;
there is no second HTTP or frontend implementation in Diana. Domain models and
worker entry points remain in Diana. The `dashboard` extra therefore requires the
compatible `alphacore-gui[evaluation]` package from the validated combination.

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

Installed-wheel browser acceptance and final combination registration remain
separate gates. These checks do not establish ROCK deployment or GPU behavior.
