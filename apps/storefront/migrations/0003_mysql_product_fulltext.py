from django.db import migrations


INDEX_NAME = "catalog_product_fulltext_idx"


def add_mysql_fulltext_index(apps, schema_editor):
    if schema_editor.connection.vendor != "mysql":
        return
    table_name = apps.get_model("catalog", "Product")._meta.db_table
    table = schema_editor.quote_name(table_name)
    index = schema_editor.quote_name(INDEX_NAME)
    columns = ", ".join(
        schema_editor.quote_name(column)
        for column in ("name", "short_description", "description")
    )
    schema_editor.execute(f"CREATE FULLTEXT INDEX {index} ON {table} ({columns})")


def remove_mysql_fulltext_index(apps, schema_editor):
    if schema_editor.connection.vendor != "mysql":
        return
    table_name = apps.get_model("catalog", "Product")._meta.db_table
    table = schema_editor.quote_name(table_name)
    index = schema_editor.quote_name(INDEX_NAME)
    schema_editor.execute(f"DROP INDEX {index} ON {table}")


class Migration(migrations.Migration):
    dependencies = [("storefront", "0002_phase2_search_images_indexes")]
    operations = [migrations.RunPython(add_mysql_fulltext_index, remove_mysql_fulltext_index)]
