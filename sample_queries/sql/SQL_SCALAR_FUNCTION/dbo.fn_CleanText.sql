CREATE FUNCTION [dbo].[fn_CleanText](@InputText NVARCHAR(500))
RETURNS NVARCHAR(500)
AS
BEGIN
    SET @InputText = RTRIM(LTRIM(ISNULL(@InputText, N'')));
    SET @InputText = REPLACE(REPLACE(@InputText, CHAR(13), ''), CHAR(10), '');
    SET @InputText = REPLACE(@InputText, CHAR(160), ' ');
    RETURN @InputText;
END;
