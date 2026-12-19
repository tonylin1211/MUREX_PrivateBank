from collections import defaultdict
from decimal import Decimal
from mse.source.reader import key


def classify(field, a, b, meta, c):
    if a is None or b is None:
        return "NULL"
    if field == c["direction_field"]:
        return "DIRECTION"
    if field not in c["numeric"]:
        return "STRING" if type(a) == type(b) else "TYPE"
    x, y = Decimal(str(a)), Decimal(str(b))
    if x*y < 0:
        return "SIGN"
    for rule in c["allowed"]:
        if (field == rule["field"] and meta[rule["when"]] == rule["equals"]
                and str(b) == format(x, f'.{rule["places"]}f')):
            return "EXPECTED"
    if x == y:
        return "FORMAT"
    return "TOLERATED" if abs(x-y) <= Decimal(c["tolerance"]) else "VALUE"


def index(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[key(row)].append(row)
    return groups


def compare(selected, baseline, candidate, c, aliases):
    left, right = index(baseline[1]), index(candidate[1])
    issues = {}
    def record(kind, field, k):
        issue = issues.setdefault(kind, {}).setdefault(field, {"count":0,"examples":[]})
        issue["count"] += 1
        if k and len(issue["examples"]) < c["max_examples"]:
            issue["examples"].append(aliases[k])

    if baseline[0] != candidate[0]:
        record("SCHEMA", "column_order_or_names", None)
    for field in sorted(set(baseline[0]) ^ set(candidate[0])):
        record("SCHEMA", field, None)
    for k, meta in selected.items():
        a, b = left[k], right[k]
        if len(a)>1:
            record("DUPLICATE_BASELINE","row",k)
        if len(b)>1:
            record("DUPLICATE_CANDIDATE","row",k)
        if not a or not b:
            kind = "ADDED" if b else "MISSING" if a else "ABSENCE_UNRESOLVED"
            record(kind,"row",k)
            if not b and meta.get("absence_reason") == "JOIN_EXCLUDED":
                record("JOIN_EXCLUDED","row",k)
        elif len(a)==len(b)==1:
            for f in sorted(a[0].keys() & b[0].keys()):
                x, y = a[0][f], b[0][f]
                if x != y or type(x) != type(y):
                    record(classify(f,x,y,meta,c),f,k)
    return issues
