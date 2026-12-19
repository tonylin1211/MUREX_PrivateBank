# 用已知業務標籤評估候選欄位，分開呈現訓練分數與保留組驗證結果。
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from itertools import combinations
from mse.source.reader import digest, Blocked, key
from .regression import index


# 依方向相同或相反建立配對。不同版本的同一交易不能互為對照。
def pairs(rows, cfg, label, opposite):
    edges = []
    for a, b in combinations(rows, 2):
        if a["trade_key"] == b["trade_key"] or (a[label] != b[label]) != opposite:
            continue
        if any(a[f] != b[f] or a[f] is None for f in cfg["hard"]):
            continue
        # 必要條件須相同且有值，其他條件的差異數用來決定配對優先順序。
        diff = [f for f in cfg["soft"] if a[f] != b[f]]
        edges.append((len(diff), digest([key(a),key(b)]), a,b,diff))
    # 每組各自貪婪選取不重複的交易版本，同分由鍵摘要決定順序。
    used, result = set(), []
    for _, _, a,b,diff in sorted(edges, key=lambda e:e[:2]):
        if key(a) not in used and key(b) not in used:
            used.update([key(a),key(b)])
            result.append((key(a),key(b),diff))
    return result


# 只計算兩端都有值的配對。沒有有效配對時，變動率為未知。
def ratio(pairs, values):
    valid = [(a,b) for a,b,_ in pairs if a in values and b in values]
    hits = sum(values[a] != values[b] for a,b in valid)
    return {"changed":hits, "total":len(valid), "rate":hits/len(valid) if valid else None}


# 原始資料每個交易版本最多一列，否則無法決定該用哪一筆候選值。
def discover(selected, raw, c, target, aliases):
    cfg = c["discovery"]
    spec = cfg["targets"][target]
    label = spec["label"]
    data = index(raw)
    if any(len(v)>1 for v in data.values()):
        raise Blocked("DUPLICATE_RAW")
    known = {k:r[label] for k,r in selected.items() if r.get(label) is not None}
    # 只用交易根鍵切分，讓同交易的所有版本留在同一組，避免驗證資料外洩。
    train = {k for k in known if int(digest([c["seed"], k[0]]),16)%100 >= cfg["holdout_percent"]}
    test = known.keys()-train
    rows = [r for k,r in selected.items() if k in train]
    result = dict(source=spec["source"] if known else "UNLABELED",
                  train=len(train), holdout=len(test), missing_raw=len(selected)-len(data),
                  missing_labels=len(selected)-len(known))
    direction = spec["kind"] == "direction"
    if direction:
        opposite, same = [pairs(rows,cfg,label,flag) for flag in (True, False)]
        result["pairs"] = {name:dict(count=len(group),unpaired=len(rows)-2*len(group),
                                    controls=dict(Counter(f for _,_,d in group for f in d)))
                           for name,group in [("opposite",opposite),("same",same)]}
    ranked = []
    for field in cfg["columns"]:
        values = {k:v[0][field] for k,v in data.items() if v[0][field] is not None}
        counts = Counter(values.values())
        # 只公開頻數分布，不將原始代碼寫入候選摘要。
        base = dict(field=field, valid=len(values), coverage=len(values)/len(selected),
                    distinct=len(counts), frequencies=sorted(counts.values(), reverse=True))
        if not known:
            ranked.append(dict(base, score=None))
            continue
        if direction:
            cross, control = ratio(opposite,values), ratio(same,values)
            score = None
            if cross["total"] and control["total"]:
                # 扣除同向配對的變動率，降低流水號等每筆都不同的欄位得分。
                score = cross["rate"]-control["rate"]
            # 僅從訓練組建立代碼對應。保留組的新代碼與已知代碼判錯分開統計。
            mapping = defaultdict(set)
            for k in train & values.keys():
                mapping[values[k]].add(known[k])
            wrong = [aliases[k] for k in sorted(test & values.keys(),key=str)
                     if values[k] in mapping and mapping[values[k]] != {known[k]}]
            ranked.append(dict(base,score=score,opposite=cross,control=control,
                               conflicts=sum(len(v)>1 for v in mapping.values()),
                               unseen=sum(values[k] not in mapping for k in test & values.keys()),
                               errors=len(wrong), examples=wrong[:c["max_examples"]]))
            continue
        # 數值欄位另評估絕對值、倒數及單位換算，日期以文字相等判斷。
        transforms = {"identity":lambda x:x}
        numeric = spec["kind"] == "number"
        if numeric:
            transforms.update(absolute=abs, reciprocal=lambda x:1/x,
                              unit=lambda x:x*Decimal(cfg["unit"]))
        for name, transform in transforms.items():
            hits, errors = set(), []
            for k in sorted(known.keys() & values.keys(),key=str):
                try:
                    x,y = values[k],known[k]
                    ok = (abs(transform(Decimal(str(x)))-Decimal(str(y))) <= Decimal(c["tolerance"])
                          if numeric else str(x)==str(y))
                # 無法轉換或分母為零視為該筆未命中，繼續評估其餘轉換。
                except (InvalidOperation,ZeroDivisionError):
                    ok = False
                if ok:
                    hits.add(k)
                elif k in test:
                    errors.append(aliases[k])
            ranked.append(dict(base, transform=name,hits=len(train & hits),
                               score=len(train & hits)/len(train) if train else None,
                               holdout_hits=len(test & hits),examples=errors[:c["max_examples"]]))
    # 方向分數最低為負一，未知分數排在所有可計算的分數之後。
    ranked.sort(key=lambda r: r["score"] if r["score"] is not None else -2,reverse=True)
    top = cfg["top"]
    result["candidates"] = ranked[:top]
    # 保留截點以外的同分欄位，避免顯示筆數限制製造唯一候選的假象。
    if len(ranked)>top and ranked[top-1]["score"] is not None:
        result["additional_ties"] = [r["field"] for r in ranked[top:]
                                     if r["score"]==ranked[top-1]["score"]]
    result["unresolved"] = (not train or not test or result["source"]!="INDEPENDENT"
                            or not ranked or ranked[0]["score"] in (None,0)
                            or len(ranked)>1 and ranked[0]["score"]==ranked[1]["score"])
    return result
