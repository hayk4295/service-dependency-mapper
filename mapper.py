"""Map upstream and downstream relationships in a local operator-supplied graph."""
import argparse
from collections import deque
import json
from pathlib import Path
import re
import sys

MAX_BYTES = 256 * 1024
MAX_NODES = 250
MAX_EDGES = 3000


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("input contains a duplicate JSON key")
        result[key] = value
    return result


def load(path):
    with path.open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("graph exceeds 256 KiB")
    body = json.loads(raw, object_pairs_hook=unique_keys)
    if not isinstance(body, dict) or set(body) != {"services"}:
        raise ValueError("expected one top-level services object")
    data = body["services"]
    if not isinstance(data, dict) or not 1 <= len(data) <= MAX_NODES:
        raise ValueError("expected 1–250 service definitions")
    if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", name) for name in data):
        raise ValueError("invalid service identifier")
    graph = {}
    edges = 0
    for name, deps in data.items():
        if not isinstance(deps, list) or any(not isinstance(value, str) for value in deps):
            raise ValueError(f"{name}: dependencies must be a list of service identifiers")
        edges += len(deps)
        if edges > MAX_EDGES:
            raise ValueError("graph exceeds 3,000 declared edges")
        if len(deps) != len(set(deps)):
            raise ValueError(f"{name}: duplicate dependency")
        if any(dep not in data for dep in deps):
            raise ValueError(f"{name}: dependency is not defined")
        graph[name] = sorted(deps)
    return graph


def reverse(graph):
    result = {name: [] for name in graph}
    for service, dependencies in graph.items():
        for dep in dependencies:
            result[dep].append(service)
    return {name: sorted(nodes) for name, nodes in result.items()}


def parents(graph, roots):
    pointers = dict.fromkeys(sorted(set(roots)))
    queue = deque(pointers)
    while queue:
        node = queue.popleft()
        for child in graph[node]:
            if child not in pointers:
                pointers[child] = node
                queue.append(child)
    return pointers


def witness(pointers, node):
    route = [node]
    while pointers[node] is not None:
        node = pointers[node]
        route.append(node)
    return list(reversed(route))


def cycles(graph, downstream):
    """Find strongly connected groups by reachability in both edge directions."""
    pending = set(graph)
    groups = []
    while pending:
        root = min(pending)
        members = sorted(parents(graph, [root]).keys() & parents(downstream, [root]).keys())
        pending.difference_update(members)
        if len(members) > 1 or root in graph[root]:
            groups.append(members)
    return groups


def focus(graph, downstream, service):
    return {
        "service": service,
        "upstream": {
            "direct": sorted(set(graph[service]) - {service}),
            "reachable": sorted(parents(graph, [service]).keys() - {service}),
        },
        "downstream": {
            "direct": sorted(set(downstream[service]) - {service}),
            "reachable": sorted(parents(downstream, [service]).keys() - {service}),
        },
    }


def impact(downstream, failed):
    reached = parents(downstream, failed)
    affected = reached.keys() - set(failed)
    items = [{"service": item, "route_from_failure": witness(reached, item)} for item in sorted(affected)]
    return {"failed": sorted(failed), "potentially_affected": items,
            "outside_declared_impact": sorted(downstream.keys() - reached.keys())}


def show(data):
    if "service" in data:
        print(f"Focus: {data['service']}")
        for direction in ("upstream", "downstream"):
            values = data[direction]
            for scope in ("direct", "reachable"):
                print(f"{scope.capitalize()} {direction}: " + (", ".join(values[scope]) or "none"))
    else:
        print("Declared failures: " + ", ".join(data["failed"]))
        print(f"Potentially affected ({len(data['potentially_affected'])}):")
        for row in data["potentially_affected"]:
            print("  " + " → ".join(row["route_from_failure"]))
        print("Outside declared impact: " + (", ".join(data["outside_declared_impact"]) or "none"))
    if data["cycles"]:
        print("Cyclic groups: " + "; ".join(", ".join(group) for group in data["cycles"]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--graph", type=Path, required=True)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--service", help="single focus service")
    mode.add_argument("--failed", action="append", help="explicit failed node; repeat for each declared failure")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    try:
        graph = load(a.graph)
        checked = [a.service] if a.service is not None else a.failed
        if not checked or len(checked) > MAX_NODES or any(name not in graph for name in checked):
            raise ValueError("one or more requested services are not declared in the inventory")
        if len(checked) != len(set(checked)):
            raise ValueError("a failed service must not be repeated")
        downstream = reverse(graph)
        report = focus(graph, downstream, a.service) if a.service is not None else impact(downstream, checked)
        report["cycles"] = cycles(graph, downstream)
    except (OSError, ValueError, RecursionError) as exc:
        print(f"Cannot map dependency inventory: {exc}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(report, indent=2))
    else:
        show(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
