UPDATE source_state
SET lease_owner = NULL,
    lease_until = NULL,
    next_run_at = NULL,
    last_status = 'paused_policy',
    last_message = 'منبع حفظ شده است؛ جمع‌آوری خودکار تا دریافت API یا feed مجاز متوقف است',
    updated_at = now()
WHERE source_id = 'digipay_stores';
