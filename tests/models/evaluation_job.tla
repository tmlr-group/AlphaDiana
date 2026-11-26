---- MODULE evaluation_job ----
EXTENDS FiniteSets, Naturals

CONSTANT AllowEarlyRelease
VARIABLES leases, closing, workers, requested

Services == {"cli", "gui"}
Jobs == {"first", "retry", "other"}
Run(job) == IF job = "other" THEN "b" ELSE "a"

vars == <<leases, closing, workers, requested>>

Init ==
    /\ leases = {}
    /\ closing = {}
    /\ workers = {}
    /\ requested = {}

Acquire(service) ==
    /\ leases = {}
    /\ leases' = {service}
    /\ UNCHANGED <<closing, workers, requested>>

Start(service, job) ==
    /\ service \in leases \ closing
    /\ \A active \in workers : Run(active[2]) # Run(job)
    /\ workers' = workers \cup {<<service, job>>}
    /\ UNCHANGED <<leases, closing, requested>>

Cancel(worker) ==
    /\ worker \in workers \ requested
    /\ requested' = requested \cup {worker}
    /\ UNCHANGED <<leases, closing, workers>>

Drain(worker) ==
    /\ worker \in workers
    /\ workers' = workers \ {worker}
    /\ requested' = requested \ {worker}
    /\ UNCHANGED <<leases, closing>>

Close(service) ==
    /\ service \in leases \ closing
    /\ closing' = closing \cup {service}
    /\ requested' = requested \cup {w \in workers : w[1] = service}
    /\ UNCHANGED <<leases, workers>>

Release(service) ==
    /\ service \in closing
    /\ AllowEarlyRelease \/ ~\E w \in workers : w[1] = service
    /\ leases' = leases \ {service}
    /\ closing' = closing \ {service}
    /\ UNCHANGED <<workers, requested>>

Next ==
    \/ \E service \in Services :
        \/ Acquire(service)
        \/ Close(service)
        \/ Release(service)
        \/ \E job \in Jobs : Start(service, job)
    \/ \E worker \in workers : Cancel(worker) \/ Drain(worker)

TypeOK ==
    /\ leases \subseteq Services
    /\ closing \subseteq leases
    /\ workers \subseteq Services \X Jobs
    /\ requested \subseteq workers

DirectoryExclusive == Cardinality(leases) <= 1

RunExclusive ==
    \A first, second \in workers : Run(first[2]) = Run(second[2]) => first = second

WorkersRetainLease == \A worker \in workers : worker[1] \in leases

====
