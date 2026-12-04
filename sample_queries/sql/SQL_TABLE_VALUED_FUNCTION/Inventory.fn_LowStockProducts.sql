CREATE FUNCTION [Inventory].[fn_LowStockProducts](@IncludeDiscontinued BIT)
RETURNS TABLE
AS
RETURN (
    SELECT
        p.[ProductID],
        p.[SKU],
        [dbo].[fn_CleanText](p.[ProductName]) AS [ProductName],
        c.[Name] AS [CategoryName],
        p.[StockQuantity],
        p.[ReorderLevel],
        (p.[ReorderLevel] - p.[StockQuantity]) AS [UnitsToOrder]
    FROM [Inventory].[Product] AS p
    INNER JOIN [Inventory].[Category] AS c ON c.[CategoryID] = p.[CategoryID]
    WHERE p.[StockQuantity] < p.[ReorderLevel]
      AND (@IncludeDiscontinued = 1 OR p.[IsDiscontinued] = 0)
);
