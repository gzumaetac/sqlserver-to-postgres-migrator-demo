-- ============================================================================
-- Synthetic Mini-ERP Database for SQL Server -> PostgreSQL Migration Demo
-- Creates multi-schema tables with rich SQL Server types, constraints,
-- identities, defaults, foreign keys, views, functions, and stored procedures.
-- ============================================================================

IF DB_ID('DemoERP') IS NULL
BEGIN
    CREATE DATABASE [DemoERP];
END
GO

USE [DemoERP];
GO

-- 1. Business Schemas
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'Sales')
    EXEC('CREATE SCHEMA [Sales]');
GO
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'Inventory')
    EXEC('CREATE SCHEMA [Inventory]');
GO

-- 2. Tables with Mixed-Case Identifiers & Diverse SQL Server Data Types
IF OBJECT_ID('[dbo].[AppSetting]', 'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[AppSetting] (
        [SettingKey]   VARCHAR(64)    NOT NULL,
        [SettingValue] NVARCHAR(MAX)  NULL,
        [IsActive]     BIT            NOT NULL CONSTRAINT [DF_AppSetting_IsActive] DEFAULT (1),
        [UpdatedAt]    DATETIME2      NOT NULL CONSTRAINT [DF_AppSetting_UpdatedAt] DEFAULT (GETDATE()),
        CONSTRAINT [PK_AppSetting] PRIMARY KEY ([SettingKey])
    );
END
GO

IF OBJECT_ID('[Inventory].[Category]', 'U') IS NULL
BEGIN
    CREATE TABLE [Inventory].[Category] (
        [CategoryID] INT          IDENTITY(1,1) NOT NULL,
        [Code]       CHAR(10)     NOT NULL,
        [Name]       NVARCHAR(80) NOT NULL,
        [IsActive]   BIT          NOT NULL CONSTRAINT [DF_Category_IsActive] DEFAULT (1),
        CONSTRAINT [PK_Inventory_Category] PRIMARY KEY ([CategoryID]),
        CONSTRAINT [UQ_Inventory_Category_Code] UNIQUE ([Code])
    );
END
GO

IF OBJECT_ID('[Inventory].[Product]', 'U') IS NULL
BEGIN
    CREATE TABLE [Inventory].[Product] (
        [ProductID]     INT              IDENTITY(1,1) NOT NULL,
        [ProductGuid]   UNIQUEIDENTIFIER NOT NULL CONSTRAINT [DF_Product_Guid] DEFAULT (NEWID()),
        [CategoryID]    INT              NOT NULL,
        [SKU]           CHAR(12)         NOT NULL,
        [ProductName]   NVARCHAR(120)    NOT NULL,
        [UnitPrice]     MONEY            NOT NULL CONSTRAINT [DF_Product_UnitPrice] DEFAULT (0),
        [StockQuantity] DECIMAL(18,2)    NOT NULL CONSTRAINT [DF_Product_Stock] DEFAULT (0),
        [ReorderLevel]  DECIMAL(18,2)    NOT NULL CONSTRAINT [DF_Product_Reorder] DEFAULT (10),
        [IsDiscontinued] BIT             NOT NULL CONSTRAINT [DF_Product_Discontinued] DEFAULT (0),
        [Notes]         NVARCHAR(MAX)    NULL,
        [CreatedAt]     DATETIME         NOT NULL CONSTRAINT [DF_Product_CreatedAt] DEFAULT (GETDATE()),
        CONSTRAINT [PK_Inventory_Product] PRIMARY KEY ([ProductID]),
        CONSTRAINT [UQ_Inventory_Product_SKU] UNIQUE ([SKU]),
        CONSTRAINT [FK_Inventory_Product_Category_With_Very_Long_Identifier_Name_Exceeding_63_Chars]
            FOREIGN KEY ([CategoryID]) REFERENCES [Inventory].[Category]([CategoryID])
    );
END
GO

IF OBJECT_ID('[Sales].[Customer]', 'U') IS NULL
BEGIN
    CREATE TABLE [Sales].[Customer] (
        [CustomerID]   INT              IDENTITY(1,1) NOT NULL,
        [ExternalUUID] UNIQUEIDENTIFIER NOT NULL CONSTRAINT [DF_Customer_UUID] DEFAULT (NEWID()),
        [TaxID]        VARCHAR(20)      NOT NULL,
        [CompanyName]  NVARCHAR(150)    NOT NULL,
        [Email]        NVARCHAR(120)    NULL,
        [CreditLimit]  MONEY            NOT NULL CONSTRAINT [DF_Customer_CreditLimit] DEFAULT (5000),
        [IsActive]     BIT              NOT NULL CONSTRAINT [DF_Customer_IsActive] DEFAULT (1),
        [IsPreferred]  BIT              NOT NULL CONSTRAINT [DF_Customer_IsPreferred] DEFAULT (0),
        [CreatedAt]    DATETIME         NOT NULL CONSTRAINT [DF_Customer_CreatedAt] DEFAULT (GETDATE()),
        CONSTRAINT [PK_Sales_Customer] PRIMARY KEY ([CustomerID]),
        CONSTRAINT [UQ_Sales_Customer_TaxID] UNIQUE ([TaxID])
    );
END
GO

IF OBJECT_ID('[Sales].[OrderHeader]', 'U') IS NULL
BEGIN
    CREATE TABLE [Sales].[OrderHeader] (
        [OrderID]     INT           IDENTITY(1,1) NOT NULL,
        [OrderNumber] VARCHAR(20)   NOT NULL,
        [CustomerID]  INT           NOT NULL,
        [OrderDate]   DATE          NOT NULL CONSTRAINT [DF_OrderHeader_Date] DEFAULT (GETDATE()),
        [Status]      VARCHAR(20)   NOT NULL CONSTRAINT [DF_OrderHeader_Status] DEFAULT ('PENDING'),
        [TotalAmount] MONEY         NOT NULL CONSTRAINT [DF_OrderHeader_Total] DEFAULT (0),
        [IsCancelled] BIT           NOT NULL CONSTRAINT [DF_OrderHeader_Cancelled] DEFAULT (0),
        CONSTRAINT [PK_Sales_OrderHeader] PRIMARY KEY ([OrderID]),
        CONSTRAINT [UQ_Sales_OrderHeader_OrderNumber] UNIQUE ([OrderNumber]),
        CONSTRAINT [FK_Sales_OrderHeader_Customer]
            FOREIGN KEY ([CustomerID]) REFERENCES [Sales].[Customer]([CustomerID])
    );
END
GO

IF OBJECT_ID('[Sales].[OrderDetail]', 'U') IS NULL
BEGIN
    CREATE TABLE [Sales].[OrderDetail] (
        [OrderDetailID] INT           IDENTITY(1,1) NOT NULL,
        [OrderID]       INT           NOT NULL,
        [ProductID]     INT           NOT NULL,
        [Quantity]      DECIMAL(18,2) NOT NULL,
        [UnitPrice]     MONEY         NOT NULL,
        [DiscountPct]   DECIMAL(5,2)  NOT NULL CONSTRAINT [DF_OrderDetail_Discount] DEFAULT (0),
        [IsBonusItem]   BIT           NOT NULL CONSTRAINT [DF_OrderDetail_Bonus] DEFAULT (0),
        CONSTRAINT [PK_Sales_OrderDetail] PRIMARY KEY ([OrderDetailID]),
        CONSTRAINT [FK_Sales_OrderDetail_OrderHeader]
            FOREIGN KEY ([OrderID]) REFERENCES [Sales].[OrderHeader]([OrderID]) ON DELETE CASCADE,
        CONSTRAINT [FK_Sales_OrderDetail_Product]
            FOREIGN KEY ([ProductID]) REFERENCES [Inventory].[Product]([ProductID])
    );
END
GO

-- 3. Synthetic Seed Data (with trailing spaces in CHAR columns to test RTRIM!)
IF NOT EXISTS (SELECT 1 FROM [dbo].[AppSetting])
BEGIN
    INSERT INTO [dbo].[AppSetting] ([SettingKey], [SettingValue], [IsActive])
    VALUES
        ('ERP_CURRENCY', N'USD', 1),
        ('TAX_RATE_PCT', N'18.0', 1),
        ('LEGACY_MODE', NULL, 0);
END
GO

IF NOT EXISTS (SELECT 1 FROM [Inventory].[Category])
BEGIN
    INSERT INTO [Inventory].[Category] ([Code], [Name], [IsActive])
    VALUES
        ('ELEC      ', N'Electronics', 1),
        ('OFFICE    ', N'Office Supplies', 1),
        ('LOGIST    ', N'Warehouse & Logistics', 1);
END
GO

IF NOT EXISTS (SELECT 1 FROM [Inventory].[Product])
BEGIN
    INSERT INTO [Inventory].[Product] ([CategoryID], [SKU], [ProductName], [UnitPrice], [StockQuantity], [ReorderLevel], [IsDiscontinued], [Notes])
    VALUES
        (1, 'SKU-1001    ', N'Industrial Barcode Scanner', 185.50, 42.00, 10.00, 0, N'Bluetooth 5.0 handheld scanner'),
        (1, 'SKU-1002    ', N'Thermal Label Printer',      249.00,  6.00, 12.00, 0, N'Direct thermal 4x6 printer'),
        (2, 'SKU-2001    ', N'Thermal Label Rolls (10pk)',  28.75, 85.00, 20.00, 0, NULL),
        (3, 'SKU-3001    ', N'Heavy-Duty Pallet Jack',     420.00,  3.00,  5.00, 0, N'2500kg load capacity');
END
GO

IF NOT EXISTS (SELECT 1 FROM [Sales].[Customer])
BEGIN
    INSERT INTO [Sales].[Customer] ([TaxID], [CompanyName], [Email], [CreditLimit], [IsActive], [IsPreferred])
    VALUES
        ('20100010001', N'Northwind Logistics Corp.',   N'ops@northwind-demo.example',  25000.00, 1, 1),
        ('20200020002', N'Andes Retail Group S.A.',     N'buying@andes-demo.example',   15000.00, 1, 0),
        ('20300030003', N'Inactive Legacy Partner LLC', NULL,                            2000.00, 0, 0);
END
GO

IF NOT EXISTS (SELECT 1 FROM [Sales].[OrderHeader])
BEGIN
    INSERT INTO [Sales].[OrderHeader] ([OrderNumber], [CustomerID], [OrderDate], [Status], [TotalAmount], [IsCancelled])
    VALUES
        ('ORD-2026-0001', 1, '2026-08-10', 'APPROVED', 1205.50, 0),
        ('ORD-2026-0002', 2, '2026-08-15', 'PENDING',   526.75, 0);

    INSERT INTO [Sales].[OrderDetail] ([OrderID], [ProductID], [Quantity], [UnitPrice], [DiscountPct], [IsBonusItem])
    VALUES
        (1, 1, 5, 185.50, 5.00, 0),
        (1, 3, 12, 28.75, 0.00, 0),
        (2, 2, 2, 249.00, 0.00, 0),
        (2, 3, 1,  28.75, 0.00, 1);
END
GO
