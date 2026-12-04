CREATE OR REPLACE FUNCTION "Inventory"."fn_LowStockProducts"("IncludeDiscontinued" BOOLEAN)
RETURNS TABLE (
    "ProductID" INTEGER,
    "SKU" VARCHAR(12),
    "ProductName" TEXT,
    "CategoryName" VARCHAR(80),
    "StockQuantity" NUMERIC(18,2),
    "ReorderLevel" NUMERIC(18,2),
    "UnitsToOrder" NUMERIC(18,2)
)
LANGUAGE plpgsql
AS $$
BEGIN
    RETURN QUERY
    SELECT
        "p"."ProductID",
        "p"."SKU",
        "dbo"."fn_CleanText"("p"."ProductName") AS "ProductName",
        "c"."Name" AS "CategoryName",
        "p"."StockQuantity",
        "p"."ReorderLevel",
        ("p"."ReorderLevel" - "p"."StockQuantity") AS "UnitsToOrder"
    FROM "Inventory"."Product" AS "p"
    INNER JOIN "Inventory"."Category" AS "c" ON "c"."CategoryID" = "p"."CategoryID"
    WHERE "p"."StockQuantity" < "p"."ReorderLevel"
      AND ("IncludeDiscontinued" = TRUE OR "p"."IsDiscontinued" = FALSE);
END;
$$;
