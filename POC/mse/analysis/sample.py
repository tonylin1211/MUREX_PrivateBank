# 以交易版本為單位抽樣，回傳樣本與未涵蓋的分組。
from collections import defaultdict
from mse.source.reader import Blocked, digest, key


# 母體已由呼叫端限制筆數。空母體或重複鍵會使缺漏判定失去依據。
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

    # 同優先級使用固定種子與複合鍵排序，避免查詢回傳順序影響樣本。
    def order(row):
        return row["priority"], digest([c["seed"], key(row)])

    # 固定鍵可能再次被分層抽中，使用同一個字典去重並共用總額度。
    def add(row):
        if len(selected) < c["sample_limit"]:
            selected[key(row)] = row

    ordered = sorted(pool, key=order)
    for row in ordered:
        if row["priority"] == 0:
            add(row)
    # 先保留優先交易，再從小組開始逐輪取樣，最後用全體排序補足剩餘名額。
    buckets = sorted((sorted(g, key=order) for g in groups.values()),
                     key=lambda g: (len(g), order(g[0])))
    for i in range(c["min_per_class"]):
        for bucket in buckets:
            if i < len(bucket):
                add(bucket[i])
    for row in ordered:
        add(row)
    # 預期值缺漏按單一欄位計算；分層不足則按實際出現的欄位組合計算。
    gaps = {f: [v for v in values if not any(r[f] == v for r in selected.values())]
            for f, values in c["expected"].items()}
    gaps["underfilled_strata"] = sum(
        sum(key(r) in selected for r in bucket) < c["min_per_class"] for bucket in buckets)
    gaps["priority_missed"] = sum(r["priority"] == 0 and key(r) not in selected for r in pool)
    return selected, gaps
