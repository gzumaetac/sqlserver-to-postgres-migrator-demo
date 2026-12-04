CREATE PROCEDURE [Inventory].[sp_RestockAlert]
    @IncludeDiscontinued BIT = 0
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @Alerts TABLE (
        ProductID INT,
        SKU VARCHAR(12),
        ProductName NVARCHAR(120),
        UnitsToOrder DECIMAL(18,2)
    );

    INSERT INTO @Alerts (ProductID, SKU, ProductName, UnitsToOrder)
    SELECT ProductID, SKU, ProductName, UnitsToOrder
    FROM [Inventory].[fn_LowStockProducts](@IncludeDiscontinued);

    SELECT * FROM @Alerts ORDER BY UnitsToOrder DESC;
END;
