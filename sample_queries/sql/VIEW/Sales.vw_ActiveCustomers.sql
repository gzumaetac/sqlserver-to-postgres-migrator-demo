CREATE VIEW [Sales].[vw_ActiveCustomers]
AS
SELECT
    c.[CustomerID],
    c.[TaxID],
    [dbo].[fn_CleanText](c.[CompanyName]) AS [CompanyName],
    ISNULL(c.[Email], N'no-email@demo.example') AS [Email],
    c.[CreditLimit],
    c.[IsPreferred]
FROM [Sales].[Customer] AS c
WHERE c.[IsActive] = 1;
