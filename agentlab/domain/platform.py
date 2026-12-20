"""What a shop's internal platform knows about each service, beyond its signals.

None of it depends on the fault: it is the same in every scenario, so it adds realistic reading
without adding evidence.
"""

from hashlib import blake2b
from random import Random

from agentlab.domain.recorder import POOL_SIZE
from agentlab.domain.topology import Topology

TEAMS = {
    "storefront": "web",
    "cart": "checkout-experience",
    "checkout": "checkout-experience",
    "catalog": "discovery",
    "inventory": "fulfilment",
    "pricing": "commerce-platform",
    "payments": "payments",
    "auth": "identity",
}
VENDORS = {
    "search-index": "hosted search provider",
    "fx-rates": "currency rates provider",
    "card-gateway": "card payments processor",
}
LANGUAGES = ("kotlin", "go", "java", "typescript")
ENGINEERS = (
    "a.okafor",
    "b.lindqvist",
    "c.mensah",
    "d.tanaka",
    "e.novak",
    "f.haddad",
    "g.ruiz",
    "h.chen",
    "i.mwangi",
    "j.kowalski",
    "k.osei",
    "l.moreau",
)
FLAG_WORDS = ("new", "async", "batch", "fast", "v2", "beta", "cached", "regional")
FLAG_NOUNS = ("checkout", "search", "pricing", "retry", "render", "session", "export", "sync")
REPLICAS = 3


def _rng(*parts: str) -> Random:
    return Random(":".join(parts))


def _hex(text: str, size: int) -> str:
    return blake2b(text.encode(), digest_size=size).hexdigest()


def service_card(topology: Topology, name: str) -> dict:
    service = topology[name]
    if service.external:
        return {
            "name": name,
            "external": True,
            "vendor": VENDORS.get(name, "third-party provider"),
            "called_by": topology.callers(name),
            "status_page": f"https://status.{name}.example",
        }
    rng = _rng("card", name)
    return {
        "name": name,
        "external": False,
        "team": TEAMS.get(name, "platform"),
        "tier": 1 if name in ("checkout", "payments", "auth") else 2,
        "language": rng.choice(LANGUAGES),
        "repo": f"github.com/shop/{name}",
        "depends_on": list(service.calls),
        "called_by": topology.callers(name),
        "db_pool_size": POOL_SIZE if service.pooled else None,
    }


def oncall(name: str) -> dict:
    rng = _rng("oncall", name)
    primary, secondary = rng.sample(ENGINEERS, 2)
    return {"service": name, "team": TEAMS.get(name, "platform"), "primary": primary, "secondary": secondary}


def feature_flags(name: str) -> list[dict]:
    rng = _rng("flags", name)
    flags = []
    for _ in range(rng.randint(2, 5)):
        flags.append(
            {
                "key": f"{name}.{rng.choice(FLAG_WORDS)}_{rng.choice(FLAG_NOUNS)}",
                "enabled": rng.random() < 0.6,
                "rollout_percent": rng.choice((0, 5, 25, 50, 100)),
                "last_changed_days_ago": rng.randint(3, 120),
            }
        )
    return flags


def open_pull_requests(name: str) -> list[dict]:
    rng = _rng("prs", name)
    titles = (
        "Bump dependencies",
        "Add metrics for slow requests",
        "Refactor request validation",
        "Fix flaky integration test",
        "Document local setup",
        "Tidy logging",
    )
    return [
        {
            "number": rng.randint(400, 900),
            "title": title,
            "author": rng.choice(ENGINEERS),
            "state": "open",
            "opened_days_ago": rng.randint(1, 30),
        }
        for title in rng.sample(titles, rng.randint(1, 3))
    ]


def merged_title(kind: str, version: str) -> str:
    return f"{'Change client settings' if kind == 'config' else 'Update request handling'} ({version})"


def pod_name(service: str, replica: int) -> str:
    return f"{service}-{_hex(service, 3)}-{replica}"


def log_context(log_id: str, service: str) -> dict:
    """Fields a real log line carries that rarely help: the pod, the host, a trace id."""
    replica = int(_hex(log_id, 1), 16) % REPLICAS
    return {
        "pod": pod_name(service, replica),
        "host": f"10.4.{int(_hex(service, 1), 16) % 32}.{10 + replica}",
        "trace_id": _hex(log_id, 8),
    }
