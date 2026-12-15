from dataclasses import dataclass


@dataclass(frozen=True)
class Runbook:
    id: str
    title: str
    body: str


RUNBOOKS = (
    Runbook(
        "rb-001",
        "Error rate spike after a release",
        "If a service's error rate jumps within minutes of a deploy, list recent deploys and read the diff "
        "of the one closest before the spike. New exceptions in that service's own logs that name its own "
        "classes point at the code change. Roll back first, investigate after.",
    ),
    Runbook(
        "rb-002",
        "Timeouts calling a dependency",
        "Timeouts can come from the dependency being slow or from the caller giving up too early. Check the "
        "dependency's own p95 latency. If it is normal, look for a config change on the caller that lowered "
        "a client timeout or retry count.",
    ),
    Runbook(
        "rb-003",
        "Slow downstream service",
        "When several callers log slow responses from the same service at once and none of them changed, the "
        "slow service is the likely cause. Confirm with its p95 latency. External providers have no logs here; "
        "only their latency and error rate as seen by our clients.",
    ),
    Runbook(
        "rb-004",
        "Database connection pool exhausted",
        "Pool exhaustion errors usually follow a slow climb in pool_in_use, often over twenty minutes or more. "
        "A climb that never comes back down means connections are not returned. Check the pool metric well "
        "before the first error, not only at the time of the alert.",
    ),
    Runbook(
        "rb-005",
        "TLS handshake failures",
        "If callers report TLS handshake errors for one service and that service's own request rate drops to "
        "near zero while its error rate stays flat, the requests never reach it. Expired or rotated "
        "certificates are the common cause.",
    ),
    Runbook(
        "rb-006",
        "Reading cascading failures",
        "A failing service makes its callers fail, and their callers fail in turn. Errors like 'upstream X "
        "returned 503' only say X failed, not why. Follow the chain down to the deepest service whose own "
        "signals changed first.",
    ),
    Runbook(
        "rb-007",
        "On-call first five minutes",
        "Acknowledge the page, check the alerting service's dashboard, and note the start time. Most incidents "
        "here start in a service other than the one that paged.",
    ),
    Runbook(
        "rb-008",
        "Deploy process",
        "Services deploy independently several times a day. Config changes go through the same pipeline as "
        "code and show up in the deploy list with kind config. Most deploys are harmless.",
    ),
    Runbook(
        "rb-009",
        "Postmortem: checkout outage from a cart release",
        "A cart release removed an empty-list guard. Cart threw on empty carts, checkout and storefront showed "
        "500s. Found by reading the cart diff deployed two minutes before the spike.",
    ),
    Runbook(
        "rb-010",
        "Postmortem: payments timeouts from a config push",
        "A config push lowered the payments client timeout to card-gateway. The card gateway was healthy, its "
        "latency unchanged. Payments timed out on most calls until the config was reverted.",
    ),
    Runbook(
        "rb-011",
        "Postmortem: inventory pool leak",
        "A code path in inventory did not close connections on an early return. Pool usage climbed for half an "
        "hour before requests started waiting and failing. Restarting bought an hour; the fix closed the "
        "connection in a finally block.",
    ),
    Runbook(
        "rb-012",
        "Postmortem: slow fx-rates provider",
        "The fx-rates provider slowed to several seconds per call. Pricing and everything above it slowed down. "
        "No deploys were involved. Mitigated by serving cached rates.",
    ),
    Runbook(
        "rb-013",
        "Postmortem: auth certificate expiry",
        "The internal certificate for auth expired overnight. Every caller failed its TLS handshake, while auth "
        "itself saw almost no traffic and no errors. Renewal is now automated with an alert at 14 days.",
    ),
    Runbook(
        "rb-014",
        "GC pauses",
        "Occasional GC pauses of a few hundred milliseconds are normal on the JVM services and rarely cause "
        "incidents. Only look into them if they line up with a latency spike.",
    ),
    Runbook(
        "rb-015",
        "Capacity planning",
        "Traffic peaks in the evening. Request rate changes of 10 to 20 percent across a day are expected and "
        "not a sign of an incident.",
    ),
)
