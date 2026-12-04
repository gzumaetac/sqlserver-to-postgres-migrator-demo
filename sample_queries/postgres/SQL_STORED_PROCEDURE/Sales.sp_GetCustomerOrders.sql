CREATE OR REPLACE PROCEDURE "Sales"."sp_GetCustomerOrders"(
    "FilterJSON" JSONB,
    INOUT "resultado" REFCURSOR DEFAULT 'resultados_busqueda'
)
LANGUAGE plpgsql
AS $$
DECLARE
    "StatusFilter" TEXT;
BEGIN
    "StatusFilter" := "FilterJSON"->>'Status';

    OPEN "resultado" FOR
    SELECT
        "os"."OrderID",
        "os"."OrderNumber",
        "os"."OrderDate",
        "os"."Status",
        "os"."CompanyName",
        "os"."LineCount",
        "os"."ComputedTotal"
    FROM "Sales"."vw_OrderSummary" AS "os"
    WHERE ("StatusFilter" IS NULL OR "os"."Status" = "StatusFilter")
    ORDER BY "os"."OrderDate" DESC;
END;
$$;
