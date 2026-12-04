CREATE OR REPLACE PROCEDURE "Inventory"."sp_RestockAlert"(
    "IncludeDiscontinued" BOOLEAN DEFAULT FALSE,
    INOUT "resultado" REFCURSOR DEFAULT 'resultados_busqueda'
)
LANGUAGE plpgsql
AS $$
BEGIN
    CREATE TEMPORARY TABLE "TempAlerts" (
        "ProductID" INTEGER,
        "SKU" VARCHAR(12),
        "ProductName" TEXT,
        "UnitsToOrder" NUMERIC(18,2)
    ) ON COMMIT DROP;

    INSERT INTO "TempAlerts" ("ProductID", "SKU", "ProductName", "UnitsToOrder")
    SELECT "ProductID", "SKU", "ProductName", "UnitsToOrder"
    FROM "Inventory"."fn_LowStockProducts"("IncludeDiscontinued");

    OPEN "resultado" FOR
    SELECT * FROM "TempAlerts" ORDER BY "UnitsToOrder" DESC;
END;
$$;
