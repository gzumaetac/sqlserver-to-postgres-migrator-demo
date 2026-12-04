CREATE OR REPLACE VIEW "Sales"."vw_ActiveCustomers" AS
SELECT
    "c"."CustomerID",
    "c"."TaxID",
    "dbo"."fn_CleanText"("c"."CompanyName") AS "CompanyName",
    COALESCE("c"."Email", 'no-email@demo.example') AS "Email",
    "c"."CreditLimit",
    "c"."IsPreferred"
FROM "Sales"."Customer" AS "c"
WHERE "c"."IsActive" = TRUE;
