# 以抽樣清單為準，比對兩版查詢的欄位結構、交易筆數及欄位值。
from collections import defaultdict
from decimal import Decimal
from mse.source.reader import key


# 只處理值或型別有差異的欄位。先辨識方向與反號，以免容許誤差掩蓋業務差異。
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
    # 只有交易條件與指定的小數位格式皆符合時，才視為預期變更。
    for rule in c["allowed"]:
        if (field == rule["field"] and meta[rule["when"]] == rule["equals"]
                and str(b) == format(x, f'.{rule["places"]}f')):
            return "EXPECTED"
    if x == y:
        return "FORMAT"
    return "TOLERATED" if abs(x-y) <= Decimal(c["tolerance"]) else "VALUE"


# 保留同鍵所有列，直接以單列覆蓋會隱藏關聯造成的重複交易。
def index(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[key(row)].append(row)
    return groups


# 兩版輸入各含有序欄名及資料列，結構比對不涵蓋資料庫宣告精度。
def compare(selected, baseline, candidate, c, aliases):
    left, right = index(baseline[1]), index(candidate[1])
    issues = {}
    # 累計所有異常，但只保留有限筆交易別名。結構差異沒有對應交易。
    def record(kind, field, k):
        issue = issues.setdefault(kind, {}).setdefault(field, {"count":0,"examples":[]})
        issue["count"] += 1
        if k and len(issue["examples"]) < c["max_examples"]:
            issue["examples"].append(aliases[k])

    if baseline[0] != candidate[0]:
        record("SCHEMA", "column_order_or_names", None)
    for field in sorted(set(baseline[0]) ^ set(candidate[0])):
        record("SCHEMA", field, None)
    # 從樣本逐鍵查找，才能發現兩版同時漏掉的交易。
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
        # 只有兩側各一列才有唯一對應，否則無法可靠地逐欄比較。
        elif len(a)==len(b)==1:
            for f in sorted(a[0].keys() & b[0].keys()):
                x, y = a[0][f], b[0][f]
                if x != y or type(x) != type(y):
                    record(classify(f,x,y,meta,c),f,k)
    return issues
