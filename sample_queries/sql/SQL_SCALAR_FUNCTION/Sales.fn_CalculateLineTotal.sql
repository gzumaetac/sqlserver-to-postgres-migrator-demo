CREATE FUNCTION [Sales].[fn_CalculateLineTotal](
    @Quantity DECIMAL(18,2),
    @UnitPrice MONEY,
    @DiscountPct DECIMAL(5,2),
    @IsBonusItem BIT
)
RETURNS DECIMAL(19,4)
AS
BEGIN
    IF @IsBonusItem = 1
        RETURN 0;

    RETURN ROUND(@Quantity * @UnitPrice * (1 - (@DiscountPct / 100.0)), 4);
END;
