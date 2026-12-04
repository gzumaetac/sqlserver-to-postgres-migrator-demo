CREATE OR REPLACE VIEW "Sales"."vw_OrderSummary" AS
SELECT
    "oh"."OrderID",
    "oh"."OrderNumber",
    "oh"."OrderDate",
    "oh"."Status",
    "ac"."CustomerID",
    "ac"."CompanyName",
    COUNT("od"."OrderDetailID") AS "LineCount",
    SUM("Sales"."fn_CalculateLineTotal"("od"."Quantity", "od"."UnitPrice", "od"."DiscountPct", "od"."IsBonusItem")) AS "ComputedTotal"
FROM "Sales"."OrderHeader" AS "oh"
INNER JOIN "Sales"."vw_ActiveCustomers" AS "ac" ON "ac"."CustomerID" = "oh"."CustomerID"
INNER JOIN "Sales"."OrderDetail" AS "od" ON "od"."OrderID" = "oh"."OrderID"
WHERE "oh"."IsCancelled" = FALSE
GROUP BY "oh"."OrderID", "oh"."OrderNumber", "oh"."OrderDate", "oh"."Status", "ac"."CustomerID", "ac"."CompanyName";
