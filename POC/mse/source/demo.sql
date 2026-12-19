-- 每個時窗、業務日與來源各一列，日終完成時間跨日以測試延遲計算。
SET NOCOUNT ON;
CREATE TABLE #feeds (
    window_name varchar(10) NOT NULL, business_date date NOT NULL, feed varchar(32) NOT NULL, batch varchar(16),
    revision varchar(16), cutoff datetime2, completed_at datetime2, status varchar(16),
    filter_version varchar(16) NULL, static_version varchar(16) NULL, scheduled_at datetime2,
    PRIMARY KEY(window_name,business_date,feed)
);
INSERT INTO #feeds VALUES
('intraday','20261218','demo_day','B1','1','2026-12-18T11:00:00','2026-12-18T11:02:00',
 'SUCCESS','F1','S1','2026-12-18T11:00:00'),
('eod','20261218','demo_close','B1','1','2026-12-18T23:59:00','2026-12-19T00:05:00',
 'SUCCESS','F1','S1','2026-12-18T23:59:00');

CREATE TABLE #trades (
    window_name varchar(10) NOT NULL, business_date date NOT NULL, trade_key varchar(12) NOT NULL, version_no int NOT NULL,
    pair varchar(8), direction varchar(4) NULL, priority int, product varchar(8),
    auth varchar(8), perspective varchar(8), settle date, band varchar(8),
    amount_ref decimal(18,2), rate_ref decimal(18,2), flag varchar(4), serial varchar(12),
    principal decimal(18,2), price decimal(18,2), delivery date,
    PRIMARY KEY(window_name,business_date,trade_key,version_no)
);
-- 每個時窗產生 80 筆交易版本。前六筆優先抽樣，涵蓋兩版查詢刻意設計的差異。
WITH numbers AS (
    SELECT 1 AS i UNION ALL SELECT i+1 FROM numbers WHERE i<80
)
INSERT INTO #trades
SELECT window_name,business_date,RIGHT('0000'+CAST(i AS varchar(4)),4),1,
       IIF(i%2=1,'EURUSD','USDJPY'),IIF(i%5=0,'SELL','BUY'),IIF(i<=6,0,1),
       'SPOT','OK','BASE','20261221','A',1000+i,1+(10+i)/100.0,
       IIF(i%5=0,'Y','X'),CAST(i AS varchar(12)),1000+i,1+(10+i)/100.0,'20261221'
FROM #feeds CROSS JOIN numbers;
