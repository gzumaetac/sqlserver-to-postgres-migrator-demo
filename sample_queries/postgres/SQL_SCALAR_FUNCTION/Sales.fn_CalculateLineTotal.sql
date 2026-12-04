CREATE OR REPLACE FUNCTION "Sales"."fn_CalculateLineTotal"(
    "Quantity" NUMERIC(18,2),
    "UnitPrice" NUMERIC(19,4),
    "DiscountPct" NUMERIC(5,2),
    "IsBonusItem" BOOLEAN
)
RETURNS NUMERIC(19,4)
LANGUAGE plpgsql
AS $$
BEGIN
    IF "IsBonusItem" = TRUE THEN
        RETURN 0;
    END IF;

    RETURN ROUND("Quantity" * "UnitPrice" * (1 - ("DiscountPct" / 100.0)), 4);
END;
$$;
