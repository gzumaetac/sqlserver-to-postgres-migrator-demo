-- ============================================================================
-- Example Post-Migration Dynamic Filter Adjustment (PostgreSQL Syntax)
-- Updates metadata filter expressions to use double-quoted case-sensitive columns.
-- ============================================================================

UPDATE "dbo"."AppSetting"
SET "SettingValue" = $$"Status" = 'PENDING' OR "Status" = 'APPROVED'$$
WHERE "SettingKey" = 'DEFAULT_ORDER_FILTER';
