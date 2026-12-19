CREATE TABLE mse.SourceObject (
    object_id bigint IDENTITY PRIMARY KEY,
    source_name nvarchar(128) NOT NULL,
    schema_name nvarchar(128) NOT NULL,
    object_name nvarchar(128) NOT NULL,
    description nvarchar(1024) NULL,
    UNIQUE (source_name, schema_name, object_name)
)
GO
CREATE TABLE mse.SourceColumn (
    column_id bigint IDENTITY PRIMARY KEY,
    object_id bigint NOT NULL REFERENCES mse.SourceObject(object_id),
    column_name nvarchar(128) NOT NULL,
    data_type nvarchar(128) NOT NULL,
    is_nullable bit NOT NULL,
    description nvarchar(1024) NULL,
    UNIQUE (object_id, column_name)
)
GO
CREATE TABLE mse.BusinessTerm (
    term_code varchar(64) NOT NULL PRIMARY KEY,
    display_name nvarchar(128) NOT NULL,
    definition nvarchar(1024) NULL
)
GO
CREATE TABLE mse.FieldMapping (
    profile nvarchar(128) NOT NULL,
    term_code varchar(64) NOT NULL REFERENCES mse.BusinessTerm(term_code),
    column_id bigint NOT NULL REFERENCES mse.SourceColumn(column_id),
    transform_rule nvarchar(1024) NULL,
    is_approved bit NOT NULL DEFAULT 0,
    PRIMARY KEY (profile, term_code, column_id)
)
