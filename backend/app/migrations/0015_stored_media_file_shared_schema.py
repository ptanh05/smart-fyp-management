"""
Idempotent shared table `app_storedmediafile` across Client and Admin backends.

Stores uploaded academic documents (outlines, deferral evidence, deliverables)
in the shared Neon PostgreSQL database when S3/R2 is disabled so both Render
services can serve files reliably across restarts and container boundaries.
"""
from django.db import migrations, models


PG_SQL = """
    CREATE TABLE IF NOT EXISTS app_storedmediafile (
        id bigserial PRIMARY KEY,
        path varchar(500) NOT NULL UNIQUE,
        content bytea NOT NULL,
        content_type varchar(120) NOT NULL DEFAULT 'application/octet-stream',
        size integer NOT NULL DEFAULT 0 CHECK (size >= 0),
        updated_at timestamp with time zone NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE INDEX IF NOT EXISTS idx_storedmediafile_path ON app_storedmediafile (path);
"""

SQLITE_SQL = """
    CREATE TABLE IF NOT EXISTS app_storedmediafile (
        id integer PRIMARY KEY AUTOINCREMENT,
        path varchar(500) NOT NULL UNIQUE,
        content blob NOT NULL,
        content_type varchar(120) NOT NULL DEFAULT 'application/octet-stream',
        size integer unsigned NOT NULL DEFAULT 0,
        updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE INDEX IF NOT EXISTS idx_storedmediafile_path ON app_storedmediafile (path);
"""


def apply_schema(apps, schema_editor):
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        if connection.vendor == "postgresql":
            cursor.execute(PG_SQL)
        else:
            for stmt in SQLITE_SQL.split(";"):
                if stmt.strip():
                    cursor.execute(stmt + ";")


def noop_reverse(apps, schema_editor):
    pass


STATE_OPERATIONS = [
    migrations.CreateModel(
        name="StoredMediaFile",
        fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("path", models.CharField(db_index=True, max_length=500, unique=True)),
            ("content", models.BinaryField()),
            ("content_type", models.CharField(blank=True, default="application/octet-stream", max_length=120)),
            ("size", models.PositiveIntegerField(default=0)),
            ("updated_at", models.DateTimeField(auto_now=True)),
        ],
        options={
            "verbose_name": "Tệp lưu trữ dự phòng",
            "verbose_name_plural": "Danh sách Tệp lưu trữ dự phòng",
            "db_table": "app_storedmediafile",
        },
    ),
]


class Migration(migrations.Migration):

    dependencies = [
        ("app", "0014_gd6_extensions_shared_schema"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=STATE_OPERATIONS,
            database_operations=[
                migrations.RunPython(apply_schema, noop_reverse),
            ],
        ),
    ]
