from dataclasses import dataclass


@dataclass(frozen=True)
class Service:
    name: str
    calls: tuple[str, ...] = ()
    pooled: bool = False
    external: bool = False


@dataclass(frozen=True)
class Topology:
    services: tuple[Service, ...]

    def __post_init__(self) -> None:
        names = {s.name for s in self.services}
        if len(names) != len(self.services):
            raise ValueError("service names must be unique")
        unknown = {c for s in self.services for c in s.calls} - names
        if unknown:
            raise ValueError(f"calls to unknown services: {sorted(unknown)}")

    def __getitem__(self, name: str) -> Service:
        for service in self.services:
            if service.name == name:
                return service
        raise KeyError(name)

    @property
    def names(self) -> list[str]:
        return [s.name for s in self.services]

    def callers(self, name: str) -> list[str]:
        return [s.name for s in self.services if name in s.calls]

    def owned(self) -> list[Service]:
        return [s for s in self.services if not s.external]

    def depended_on(self) -> list[Service]:
        return [s for s in self.services if self.callers(s.name)]


SHOP = Topology(
    (
        Service("storefront", calls=("catalog", "cart", "auth")),
        Service("cart", calls=("inventory", "pricing"), pooled=True),
        Service("checkout", calls=("cart", "payments", "inventory", "auth"), pooled=True),
        Service("catalog", calls=("search-index",), pooled=True),
        Service("inventory", pooled=True),
        Service("pricing", calls=("fx-rates",)),
        Service("payments", calls=("card-gateway",), pooled=True),
        Service("auth", pooled=True),
        Service("search-index", external=True),
        Service("fx-rates", external=True),
        Service("card-gateway", external=True),
    )
)
