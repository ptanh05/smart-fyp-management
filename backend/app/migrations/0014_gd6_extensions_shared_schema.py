"""
GĐ6 extensions - idempotent shared schema across Client and Admin backends.

Both backends share one Neon PostgreSQL database while keeping independent
migration histories, so this migration is duplicated verbatim in both apps
(only the dependency differs). It uses SeparateDatabaseAndState with
IF NOT EXISTS guards so whichever backend migrates first creates the schema
and the other one becomes a no-op at the database level.

Adds:
  * GraduationProject: defense timing/order, Council outcome, revision workflow
  * DefenseCouncil: locked_at / locked_by (audit of score locking)
  * ScoreChangeLog, DefenseMinutes, GradeAppeal tables
"""

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def _sqlite_columns(cursor, table_name):
    cursor.execute(f"PRAGMA table_info({table_name});")
    return {row[1] for row in cursor.fetchall()}


PG_SQL = """
    ALTER TABLE app_graduationproject ADD COLUMN IF NOT EXISTS defense_started_at timestamp with time zone NULL;
    ALTER TABLE app_graduationproject ADD COLUMN IF NOT EXISTS defense_ended_at timestamp with time zone NULL;
    ALTER TABLE app_graduationproject ADD COLUMN IF NOT EXISTS defense_order integer NULL CHECK (defense_order >= 0);
    ALTER TABLE app_graduationproject ADD COLUMN IF NOT EXISTS defense_outcome varchar(32) DEFAULT '' NOT NULL;
    ALTER TABLE app_graduationproject ADD COLUMN IF NOT EXISTS revision_requirements text DEFAULT '' NOT NULL;
    ALTER TABLE app_graduationproject ADD COLUMN IF NOT EXISTS revision_deadline date NULL;
    ALTER TABLE app_graduationproject ADD COLUMN IF NOT EXISTS revision_submitted_at timestamp with time zone NULL;
    ALTER TABLE app_graduationproject ADD COLUMN IF NOT EXISTS revision_note text DEFAULT '' NOT NULL;
    ALTER TABLE app_graduationproject ADD COLUMN IF NOT EXISTS revision_approved_at timestamp with time zone NULL;

    ALTER TABLE app_defensecouncil ADD COLUMN IF NOT EXISTS locked_at timestamp with time zone NULL;
    ALTER TABLE app_defensecouncil ADD COLUMN IF NOT EXISTS locked_by_id bigint NULL
        REFERENCES app_customuser(id) ON DELETE SET NULL;
    CREATE INDEX IF NOT EXISTS idx_defensecouncil_locked_by ON app_defensecouncil (locked_by_id);

    CREATE TABLE IF NOT EXISTS app_scorechangelog (
        id bigserial PRIMARY KEY,
        project_id bigint NULL REFERENCES app_graduationproject(id) ON DELETE CASCADE,
        council_id bigint NULL REFERENCES app_defensecouncil(id) ON DELETE SET NULL,
        member_id bigint NULL REFERENCES app_councilmember(id) ON DELETE SET NULL,
        changed_by_id bigint NULL REFERENCES app_customuser(id) ON DELETE SET NULL,
        change_type varchar(32) NOT NULL,
        old_value text NOT NULL DEFAULT '',
        new_value text NOT NULL DEFAULT '',
        reason text NOT NULL DEFAULT '',
        created_at timestamp with time zone NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE INDEX IF NOT EXISTS idx_scorechangelog_project ON app_scorechangelog (project_id);
    CREATE INDEX IF NOT EXISTS idx_scorechangelog_council ON app_scorechangelog (council_id);
    CREATE INDEX IF NOT EXISTS idx_scorechangelog_created ON app_scorechangelog (created_at);

    CREATE TABLE IF NOT EXISTS app_defenseminutes (
        id bigserial PRIMARY KEY,
        project_id bigint NOT NULL UNIQUE REFERENCES app_graduationproject(id) ON DELETE CASCADE,
        council_id bigint NULL REFERENCES app_defensecouncil(id) ON DELETE SET NULL,
        questions text NOT NULL DEFAULT '',
        answers text NOT NULL DEFAULT '',
        conclusion text NOT NULL DEFAULT '',
        updated_by_id bigint NULL REFERENCES app_customuser(id) ON DELETE SET NULL,
        updated_at timestamp with time zone NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS app_gradeappeal (
        id bigserial PRIMARY KEY,
        project_id bigint NOT NULL REFERENCES app_graduationproject(id) ON DELETE CASCADE,
        requested_by_id bigint NULL REFERENCES app_customuser(id) ON DELETE SET NULL,
        appeal_type varchar(20) NOT NULL DEFAULT 'REVIEW',
        reason text NOT NULL,
        status varchar(20) NOT NULL DEFAULT 'PENDING',
        decision_note text NOT NULL DEFAULT '',
        decided_by_id bigint NULL REFERENCES app_customuser(id) ON DELETE SET NULL,
        decided_at timestamp with time zone NULL,
        created_at timestamp with time zone NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE INDEX IF NOT EXISTS idx_gradeappeal_project ON app_gradeappeal (project_id);
    CREATE INDEX IF NOT EXISTS idx_gradeappeal_status ON app_gradeappeal (status);
"""

SQLITE_PROJECT_COLUMNS = [
    ("defense_started_at", "datetime NULL"),
    ("defense_ended_at", "datetime NULL"),
    ("defense_order", "integer unsigned NULL"),
    ("defense_outcome", "varchar(32) NOT NULL DEFAULT ''"),
    ("revision_requirements", "text NOT NULL DEFAULT ''"),
    ("revision_deadline", "date NULL"),
    ("revision_submitted_at", "datetime NULL"),
    ("revision_note", "text NOT NULL DEFAULT ''"),
    ("revision_approved_at", "datetime NULL"),
]

SQLITE_TABLES = """
    CREATE TABLE IF NOT EXISTS app_scorechangelog (
        id integer PRIMARY KEY AUTOINCREMENT,
        project_id integer NULL REFERENCES app_graduationproject(id) ON DELETE CASCADE,
        council_id integer NULL REFERENCES app_defensecouncil(id) ON DELETE SET NULL,
        member_id integer NULL REFERENCES app_councilmember(id) ON DELETE SET NULL,
        changed_by_id integer NULL REFERENCES app_customuser(id) ON DELETE SET NULL,
        change_type varchar(32) NOT NULL,
        old_value text NOT NULL DEFAULT '',
        new_value text NOT NULL DEFAULT '',
        reason text NOT NULL DEFAULT '',
        created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE INDEX IF NOT EXISTS idx_scorechangelog_project ON app_scorechangelog (project_id);
    CREATE INDEX IF NOT EXISTS idx_scorechangelog_created ON app_scorechangelog (created_at);

    CREATE TABLE IF NOT EXISTS app_defenseminutes (
        id integer PRIMARY KEY AUTOINCREMENT,
        project_id integer NOT NULL UNIQUE REFERENCES app_graduationproject(id) ON DELETE CASCADE,
        council_id integer NULL REFERENCES app_defensecouncil(id) ON DELETE SET NULL,
        questions text NOT NULL DEFAULT '',
        answers text NOT NULL DEFAULT '',
        conclusion text NOT NULL DEFAULT '',
        updated_by_id integer NULL REFERENCES app_customuser(id) ON DELETE SET NULL,
        updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS app_gradeappeal (
        id integer PRIMARY KEY AUTOINCREMENT,
        project_id integer NOT NULL REFERENCES app_graduationproject(id) ON DELETE CASCADE,
        requested_by_id integer NULL REFERENCES app_customuser(id) ON DELETE SET NULL,
        appeal_type varchar(20) NOT NULL DEFAULT 'REVIEW',
        reason text NOT NULL,
        status varchar(20) NOT NULL DEFAULT 'PENDING',
        decision_note text NOT NULL DEFAULT '',
        decided_by_id integer NULL REFERENCES app_customuser(id) ON DELETE SET NULL,
        decided_at datetime NULL,
        created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE INDEX IF NOT EXISTS idx_gradeappeal_project ON app_gradeappeal (project_id);
    CREATE INDEX IF NOT EXISTS idx_gradeappeal_status ON app_gradeappeal (status);
"""


def apply_schema_changes(apps, schema_editor):
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        if connection.vendor == "postgresql":
            cursor.execute(PG_SQL)
            return

        proj_cols = _sqlite_columns(cursor, "app_graduationproject")
        for name, ddl in SQLITE_PROJECT_COLUMNS:
            if name not in proj_cols:
                cursor.execute(f"ALTER TABLE app_graduationproject ADD COLUMN {name} {ddl};")

        council_cols = _sqlite_columns(cursor, "app_defensecouncil")
        if "locked_at" not in council_cols:
            cursor.execute("ALTER TABLE app_defensecouncil ADD COLUMN locked_at datetime NULL;")
        if "locked_by_id" not in council_cols:
            cursor.execute(
                "ALTER TABLE app_defensecouncil ADD COLUMN locked_by_id integer NULL "
                "REFERENCES app_customuser(id) ON DELETE SET NULL;"
            )

        for stmt in SQLITE_TABLES.split(";"):
            if stmt.strip():
                cursor.execute(stmt + ";")


def noop_reverse(apps, schema_editor):
    pass


STATE_OPERATIONS = [
    migrations.AddField(
        model_name='defensecouncil',
        name='locked_at',
        field=models.DateTimeField(blank=True, null=True),
    ),
    migrations.AddField(
        model_name='defensecouncil',
        name='locked_by',
        field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='locked_defense_councils', to=settings.AUTH_USER_MODEL),
    ),
    migrations.AddField(
        model_name='graduationproject',
        name='defense_ended_at',
        field=models.DateTimeField(blank=True, null=True),
    ),
    migrations.AddField(
        model_name='graduationproject',
        name='defense_order',
        field=models.PositiveIntegerField(blank=True, null=True),
    ),
    migrations.AddField(
        model_name='graduationproject',
        name='defense_outcome',
        field=models.CharField(blank=True, choices=[('', 'Chưa có kết luận'), ('PASSED', 'Đạt'), ('PASSED_WITH_REVISIONS', 'Đạt - yêu cầu chỉnh sửa'), ('FAILED', 'Không đạt')], default='', max_length=32),
    ),
    migrations.AddField(
        model_name='graduationproject',
        name='defense_started_at',
        field=models.DateTimeField(blank=True, null=True),
    ),
    migrations.AddField(
        model_name='graduationproject',
        name='revision_approved_at',
        field=models.DateTimeField(blank=True, null=True),
    ),
    migrations.AddField(
        model_name='graduationproject',
        name='revision_deadline',
        field=models.DateField(blank=True, null=True),
    ),
    migrations.AddField(
        model_name='graduationproject',
        name='revision_note',
        field=models.TextField(blank=True, default=''),
    ),
    migrations.AddField(
        model_name='graduationproject',
        name='revision_requirements',
        field=models.TextField(blank=True, default=''),
    ),
    migrations.AddField(
        model_name='graduationproject',
        name='revision_submitted_at',
        field=models.DateTimeField(blank=True, null=True),
    ),
    migrations.AlterField(
        model_name='graduationproject',
        name='status',
        field=models.CharField(choices=[('ALLOCATED', 'Đã phân GVHD'), ('OUTLINE_PENDING', 'Chờ duyệt đề cương'), ('OUTLINE_REVISION', 'Yêu cầu sửa đề cương'), ('OUTLINE_APPROVED', 'Đề cương đã duyệt'), ('IN_PROGRESS', 'Đang thực hiện đồ án'), ('DEFENSE_READY', 'Đủ điều kiện bảo vệ'), ('WAITING', 'Chờ bảo vệ'), ('DEFENDING', 'Đang bảo vệ'), ('DEFENDED', 'Đã bảo vệ - chờ tổng hợp điểm'), ('PASSED', 'Bảo vệ thành công - Đạt'), ('FAILED', 'Không đạt'), ('DEFERRED', 'Bảo lưu đồ án'), ('DISQUALIFIED', 'Bị loại khỏi đợt')], default='ALLOCATED', max_length=50),
    ),
    migrations.CreateModel(
        name='ScoreChangeLog',
        fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('change_type', models.CharField(choices=[('COUNCIL_SCORE', 'Điểm thành viên Hội đồng'), ('SUPERVISOR_SCORE', 'Điểm GVHD'), ('REVIEWER_SCORE', 'Điểm GVPB'), ('FINAL_GRADE', 'Điểm tổng kết'), ('COUNCIL_LOCK', 'Khoá điểm Hội đồng'), ('COUNCIL_UNLOCK', 'Mở khoá điểm Hội đồng'), ('COUNCIL_REOPEN', 'Mở lại Hội đồng (Admin)'), ('OUTCOME', 'Kết luận Hội đồng'), ('RE_DEFENSE', 'Bảo vệ lại')], max_length=32)),
            ('old_value', models.TextField(blank=True, default='')),
            ('new_value', models.TextField(blank=True, default='')),
            ('reason', models.TextField(blank=True, default='')),
            ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
            ('changed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='score_change_logs', to=settings.AUTH_USER_MODEL)),
            ('council', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='score_change_logs', to='app.defensecouncil')),
            ('member', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='score_change_logs', to='app.councilmember')),
            ('project', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='score_change_logs', to='app.graduationproject')),
        ],
        options={
            'verbose_name': 'Lịch sử thay đổi điểm',
            'verbose_name_plural': 'Lịch sử thay đổi điểm',
            'db_table': 'app_scorechangelog',
            'ordering': ['-created_at', '-id'],
        },
    ),
    migrations.CreateModel(
        name='GradeAppeal',
        fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('appeal_type', models.CharField(choices=[('REVIEW', 'Phúc khảo điểm'), ('RE_DEFENSE', 'Xin bảo vệ lại')], default='REVIEW', max_length=20)),
            ('reason', models.TextField()),
            ('status', models.CharField(choices=[('PENDING', 'Chờ xử lý'), ('APPROVED', 'Chấp nhận'), ('REJECTED', 'Từ chối')], db_index=True, default='PENDING', max_length=20)),
            ('decision_note', models.TextField(blank=True, default='')),
            ('decided_at', models.DateTimeField(blank=True, null=True)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('decided_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='decided_grade_appeals', to=settings.AUTH_USER_MODEL)),
            ('project', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='grade_appeals', to='app.graduationproject')),
            ('requested_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='grade_appeals', to=settings.AUTH_USER_MODEL)),
        ],
        options={
            'verbose_name': 'Đơn phúc khảo / bảo vệ lại',
            'verbose_name_plural': 'Đơn phúc khảo / bảo vệ lại',
            'db_table': 'app_gradeappeal',
            'ordering': ['-created_at', '-id'],
        },
    ),
    migrations.CreateModel(
        name='DefenseMinutes',
        fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('questions', models.TextField(blank=True, default='')),
            ('answers', models.TextField(blank=True, default='')),
            ('conclusion', models.TextField(blank=True, default='')),
            ('updated_at', models.DateTimeField(auto_now=True)),
            ('council', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='defense_minutes', to='app.defensecouncil')),
            ('project', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='defense_minutes', to='app.graduationproject')),
            ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='edited_defense_minutes', to=settings.AUTH_USER_MODEL)),
        ],
        options={
            'verbose_name': 'Nội dung biên bản bảo vệ',
            'verbose_name_plural': 'Nội dung biên bản bảo vệ',
            'db_table': 'app_defenseminutes',
        },
    ),

]


class Migration(migrations.Migration):

    dependencies = [
        ("app", "0013_enhancements_shared_schema"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=STATE_OPERATIONS,
            database_operations=[
                migrations.RunPython(apply_schema_changes, noop_reverse),
            ],
        ),
    ]
