CREATE OR REPLACE FUNCTION "dbo"."fn_CleanText"("InputText" TEXT)
RETURNS TEXT
LANGUAGE plpgsql
AS $$
DECLARE
    "ResultText" TEXT;
BEGIN
    "ResultText" := RTRIM(LTRIM(COALESCE("InputText", '')));
    "ResultText" := REPLACE(REPLACE("ResultText", CHR(13), ''), CHR(10), '');
    "ResultText" := REPLACE("ResultText", CHR(160), ' ');
    RETURN "ResultText";
END;
$$;
