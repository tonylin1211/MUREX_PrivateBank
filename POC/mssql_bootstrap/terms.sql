-- 每個業務代碼只補一筆。鎖定存在性檢查至交易結束，保留已維護的顯示名稱。
INSERT INTO mse.BusinessTerm (term_code, display_name)
SELECT code, label FROM (VALUES
    ('BUY_SELL', N'買賣方向'), ('AMOUNT', N'金額'),
    ('RATE', N'匯率'), ('DATE', N'日期')
) AS terms(code, label)
WHERE NOT EXISTS (
    SELECT 1 FROM mse.BusinessTerm WITH (UPDLOCK, HOLDLOCK) WHERE term_code = terms.code
)
