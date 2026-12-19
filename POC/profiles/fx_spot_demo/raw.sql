SELECT trade_key,version_no,flag,serial,principal,price,delivery FROM #trades WHERE window_name=? AND business_date=? AND ({keys})
