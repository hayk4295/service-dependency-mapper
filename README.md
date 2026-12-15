# Service Dependency Mapper

A standalone, dependency-free Python CLI for checking an explicit inventory and explaining possible impact from known failures. It never contacts systems, discovers assets, scans a network, or changes infrastructure.

Requires Python 3.10+. Run:

    python mapper.py --graph services.json --service cart-api
    python mapper.py --graph services.json --failed orders-db --json

Each entry in the `services` object maps a service to its direct upstream dependencies. For example, if `cart-api` depends on `orders-db`, add orders-db to cart-api's list, not the reverse. All referenced names must be defined as keys. Names are case-sensitive. The focus view identifies direct and transitive upstream and downstream nodes. Incident mode walks the reverse direction from the failures to their downstream consumers. A route in impact output goes **from the failed node toward a consumer**. Each affected node gets a shortest witness route; the tool does not try to list every route. Repeat `--failed` for a concurrent failure.

A cyclic dependency is reported as a strongly connected group; graphs with loops still terminate. An affected service is **potential**, not proven down. Outside declared impact means no path in this inventory, not proof of health. A declaration cannot express failover, optional dependencies, degraded fallback or runtime state, so validate findings with your usual authorized operations tools. Supply only details you are allowed to process or share.

The CLI caps input at 256 KiB, 250 services and 3,000 edges. Exit 0 means the analysis ran; exit 2 means invalid input or inventory.

## Exercise

Map a failure of orders-db, then repeat with `--failed queue` added. Determine why docs and catalog-api remain outside the declared impact. Copy the example and add storefront as a dependency of orders-db; rerun and identify the reported cyclic group. These are simulated declarations, not observations of a live system.

## Tests

    python -m unittest discover -v
