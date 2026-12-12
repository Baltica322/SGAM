from django.db.backends.mysql.base import DatabaseWrapper as MySQLDatabaseWrapper
from django.db.backends.mysql.schema import (
    DatabaseSchemaEditor as MySQLDatabaseSchemaEditor,
)


class DatabaseSchemaEditor(MySQLDatabaseSchemaEditor):
    # TiDB fails with error 1072 if ADD COLUMN and ADD CONSTRAINT FOREIGN KEY
    # are emitted in the same ALTER TABLE statement.
    sql_create_column_inline_fk = None


class DatabaseWrapper(MySQLDatabaseWrapper):
    SchemaEditorClass = DatabaseSchemaEditor
