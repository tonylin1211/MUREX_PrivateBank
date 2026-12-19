SELECT trade_key, version_no,
       CASE WHEN trade_key='0004' THEN 'SELL' ELSE direction END AS side,
       CASE WHEN trade_key='0005' THEN -principal ELSE principal END AS amount,
       CONCAT(CONVERT(varchar(32),price),'00') AS rate
FROM #trades
JOIN (VALUES(1),(2)) AS copies(n) ON n=1 OR trade_key='0003'
WHERE window_name=? AND business_date=? AND ({keys})
  AND trade_key NOT IN ('0001','0006')
