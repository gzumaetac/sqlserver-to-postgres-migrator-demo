CREATE PROCEDURE [Sales].[sp_GetCustomerOrders]
    @FilterJSON NVARCHAR(MAX)
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @StatusFilter VARCHAR(20) = JSON_VALUE(@FilterJSON, '$.Status');

    SELECT
        os.[OrderID],
        os.[OrderNumber],
        os.[OrderDate],
        os.[Status],
        os.[CompanyName],
        os.[LineCount],
        os.[ComputedTotal]
    FROM [Sales].[vw_OrderSummary] AS os
    WHERE (@StatusFilter IS NULL OR os.[Status] = @StatusFilter)
    ORDER BY os.[OrderDate] DESC;
END;
