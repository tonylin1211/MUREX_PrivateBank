from collections import defaultdict
from mse.source.reader import Blocked, digest, key


def sample(pool, c):
    if not pool:
        raise Blocked("ABSENCE_UNRESOLVED")
    groups = defaultdict(list)
    selected = {}
    seen = set()
    for row in pool:
        k = key(row)
        if k in seen:
            raise Blocked("DUPLICATE_POOL")
        seen.add(k)
        groups[tuple(row[f] for f in c["strata"])].append(row)

    def order(row):
        return row["priority"], digest([c["seed"], key(row)])

    def add(row):
        if len(selected) < c["sample_limit"]:
            selected[key(row)] = row

    ordered = sorted(pool, key=order)
    for row in ordered:
        if row["priority"] == 0:
            add(row)
    buckets = sorted((sorted(g, key=order) for g in groups.values()),
                     key=lambda g: (len(g), order(g[0])))
    for i in range(c["min_per_class"]):
        for bucket in buckets:
            if i < len(bucket):
                add(bucket[i])
    for row in ordered:
        add(row)
    gaps = {f: [v for v in values if not any(r[f] == v for r in selected.values())]
            for f, values in c["expected"].items()}
    gaps["underfilled_strata"] = sum(
        sum(key(r) in selected for r in bucket) < c["min_per_class"] for bucket in buckets)
    gaps["priority_missed"] = sum(r["priority"] == 0 and key(r) not in selected for r in pool)
    return selected, gaps
