"""將結構化結果輸出為可離線檢視的 HTML，所有來源文字均跳脫。"""
from html import escape


# 遞迴排版巢狀統計，將未知值與空集合分開顯示。
def render(value):
    if isinstance(value, dict) and value:
        rows = "".join(
            f"<tr><th>{escape(str(k))}</th><td>{render(v)}</td></tr>"
            for k, v in value.items()
        )
        return f"<table>{rows}</table>"
    if isinstance(value, list) and value:
        if all(isinstance(r, dict) for r in value):
            # 候選項可能有不同評分欄位，依首次出現順序彙整所有欄名。
            fields = list(dict.fromkeys(k for row in value for k in row))
            head = "".join(f"<th>{escape(k)}</th>" for k in fields)
            body = "".join(
                "<tr>" + "".join(f"<td>{render(r.get(k))}</td>" for k in fields) + "</tr>"
                for r in value
            )
            return f"<table><tr>{head}</tr>{body}</table>"
        return "、".join(render(item) for item in value)
    if value is None:
        return "未知"
    if value in ([], {}):
        return "—"
    return escape(str(value))


# 從已序列化的報告產生離線頁面，保留抽樣範圍及識別碼以便對照 JSON。
def page_for(report):
    summary = report["summary"]
    heading = escape(f'{summary["profile"]} · {summary["business_date"]} · {summary["window"]}')
    result = escape(report["result"])
    action = escape(report["next_action"])
    sections = "".join(
        f"<h2>{title}</h2><section>{render(report[field])}</section>"
        for title, field in [("分析結果","details"),("涵蓋範圍與缺口","coverage"),("執行摘要","summary")]
    )
    return f"""<!doctype html><html lang="zh-Hant"><meta charset="utf-8">
    <title>MSE | {heading}</title>
    <style>
    body{{max-width:1200px;margin:3% auto;padding:1rem;color:#17374a;background:#f4f7fa;font:15px system-ui}}
    section,header{{background:white;overflow:auto;padding:1rem;border-radius:10px}}
    header{{border-left:6px solid #00796b}} strong{{color:#00695c}}
    table{{width:100%;border-collapse:collapse}} th,td{{border:1px solid #d7e2ec;text-align:left;
    padding:.45rem;overflow-wrap:anywhere;min-width:5rem}}th{{background:#edf4fa}}
    </style><header>Murex Schema Explorer · SAMPLE_ONLY<h1>{heading}</h1>
    <strong>{result}</strong> ｜ 抽樣 {summary['sample']} / 候選 {summary['pool']}
    <p>{action}</p></header>{sections}<p>{escape(report['id'])}</p></html>"""
