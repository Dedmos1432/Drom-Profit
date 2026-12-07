"""Prepare the dedicated deployment database and run its serialized migrations."""

from pathlib import Path
import sys

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from psycopg import sql

from .analytics_schema_v1 import ANALYTICS_ACL
from .db import database_url, make_engine, read_password_file


ADMIN = "drom"
MIGRATION = "drom_migration"
ROLE_FILES = {
    MIGRATION: "postgres_migration",
    "drom_runtime": "postgres_runtime",
    "drom_backup": "postgres_backup",
    "drom_observer": "postgres_observer",
}
ACCESS = (
    ("TABLES", "SELECT, INSERT, UPDATE, DELETE", "drom_runtime"),
    ("SEQUENCES", "USAGE", "drom_runtime"),
    ("TABLES", "SELECT", "drom_backup"),
    ("SEQUENCES", "SELECT", "drom_backup"),
)
LOCK = "SELECT pg_advisory_xact_lock(1967967353, 812786101)"


def require_database(connection, role):
    database, user = connection.exec_driver_sql("SELECT current_database(), current_user").one()
    if (database, user) != ("drom_profit", role):
        raise ValueError("Unexpected deployment database or role")
    connection.exec_driver_sql("SET LOCAL lock_timeout = '10s'")
    connection.exec_driver_sql(LOCK)


def use_owned_schema(connection):
    # This project has a dedicated database and does not install extensions in public.
    relations = connection.exec_driver_sql(
        """
        SELECT relname, relkind, pg_get_userbyid(relowner)
        FROM pg_class WHERE relnamespace = 'public'::regnamespace
          AND relkind IN ('r', 'p', 'S', 'v', 'm', 'f')
        ORDER BY relkind <> 'r', relname
        """
    ).all()
    if relations:
        if not any(row[0] == "alembic_version" for row in relations):
            raise ValueError("Unversioned public schema")
        versions = connection.exec_driver_sql("SELECT version_num FROM public.alembic_version").scalars().all()
        if len(versions) != 1 or ScriptDirectory.from_config(Config("alembic.ini")).get_revision(versions[0]) is None:
            raise ValueError("Unexpected Alembic version")
    connection.exec_driver_sql("ALTER SCHEMA public OWNER TO drom_migration")
    quote = connection.dialect.identifier_preparer.quote
    for name, kind, owner in relations:
        object_type = {"r": "TABLE", "p": "TABLE", "S": "SEQUENCE"}.get(kind)
        if object_type is None or owner not in {ADMIN, MIGRATION}:
            raise ValueError("Unexpected object or owner in dedicated public schema")
        if owner == ADMIN:
            connection.exec_driver_sql(f"ALTER {object_type} public.{quote(name)} OWNER TO {MIGRATION}")
    return {row[0] for row in relations}


def restrict_metadata(connection, relations):
    if "alembic_version" in relations:
        connection.exec_driver_sql("REVOKE INSERT, UPDATE, DELETE ON public.alembic_version FROM drom_runtime")
    if "sessions" in relations:
        connection.exec_driver_sql("REVOKE UPDATE, DELETE ON public.sessions FROM drom_runtime")
    connection.exec_driver_sql(ANALYTICS_ACL)


def provision(connection):
    require_database(connection, ADMIN)
    connection.exec_driver_sql("SET LOCAL log_statement = 'none'")
    connection.exec_driver_sql("SET LOCAL log_min_error_statement = 'panic'")

    credentials = {
        role: read_password_file(Path("/run/secrets") / filename)
        for role, filename in ROLE_FILES.items()
    }
    admin_password = database_url().password
    if not admin_password or len(set(credentials.values()) | {admin_password}) != len(ROLE_FILES) + 1:
        raise ValueError("Deployment role secrets must be distinct")

    names = list(ROLE_FILES)
    membership = connection.exec_driver_sql(
        """
        SELECT 1 FROM pg_auth_members
        WHERE roleid IN (SELECT oid FROM pg_roles WHERE rolname = ANY(%s))
           OR (member IN (SELECT oid FROM pg_roles WHERE rolname = ANY(%s))
               AND NOT (member = COALESCE(to_regrole('drom_observer')::oid, 0) AND roleid = 'pg_read_all_stats'::regrole
                        AND NOT admin_option AND inherit_option AND NOT set_option))
        LIMIT 1
        """,
        (names, names),
    ).first()
    if membership:
        raise ValueError("Unexpected deployment role membership")

    driver = connection.connection.driver_connection
    current_roles = set(connection.exec_driver_sql(
        "SELECT rolname FROM pg_roles WHERE rolname = ANY(%s)", (names,)
    ).scalars())
    for role, password in credentials.items():
        quoted = sql.Identifier(role).as_string(driver)
        if role not in current_roles:
            connection.exec_driver_sql(f"CREATE ROLE {quoted} NOLOGIN")
        # Send a verifier instead of the clear-text role secret to PostgreSQL.
        verifier = driver.pgconn.encrypt_password(password.encode(), role.encode(), b"scram-sha-256").decode()
        literal = sql.Literal(verifier).as_string(driver)
        connection.exec_driver_sql(
            f"ALTER ROLE {quoted} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT "
            f"NOREPLICATION NOBYPASSRLS PASSWORD {literal}"
        )

    for role in ("drom_analytics_reader", "drom_analytics_curator"):
        if not connection.exec_driver_sql("SELECT to_regrole(%s)", (role,)).scalar():
            connection.exec_driver_sql(f"CREATE ROLE {role} NOLOGIN")
        connection.exec_driver_sql(
            f"ALTER ROLE {role} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS"
        )
        if connection.exec_driver_sql(
            "SELECT 1 FROM pg_auth_members WHERE member = to_regrole(%s) OR roleid = to_regrole(%s) LIMIT 1",
            (role, role),
        ).first():
            raise ValueError("Unexpected analytics role membership")
        connection.exec_driver_sql(f"REVOKE ALL ON DATABASE drom_profit FROM {role}")
        connection.exec_driver_sql(f"REVOKE ALL ON SCHEMA public FROM {role}")
        connection.exec_driver_sql(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {role}")
        connection.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {role}")

    relations = use_owned_schema(connection)
    login_roles = ", ".join(ROLE_FILES)
    connection.exec_driver_sql(f"REVOKE ALL ON DATABASE drom_profit FROM PUBLIC, {login_roles}")
    connection.exec_driver_sql(f"GRANT CONNECT ON DATABASE drom_profit TO {login_roles}")
    connection.exec_driver_sql("GRANT pg_read_all_stats TO drom_observer WITH INHERIT TRUE, SET FALSE")
    connection.exec_driver_sql("GRANT EXECUTE ON FUNCTION pg_catalog.pg_ls_waldir() TO drom_observer")
    connection.exec_driver_sql("REVOKE ALL ON SCHEMA public FROM PUBLIC, drom_runtime, drom_backup, drom_observer")
    connection.exec_driver_sql("GRANT USAGE ON SCHEMA public TO drom_runtime, drom_backup")
    for objects in ("TABLES", "SEQUENCES"):
        connection.exec_driver_sql(f"REVOKE ALL ON ALL {objects} IN SCHEMA public FROM PUBLIC, drom_runtime, drom_backup, drom_observer")
    for objects, privileges, role in ACCESS:
        connection.exec_driver_sql(f"GRANT {privileges} ON ALL {objects} IN SCHEMA public TO {role}")
        connection.exec_driver_sql(
            f"ALTER DEFAULT PRIVILEGES FOR ROLE {MIGRATION} IN SCHEMA public GRANT {privileges} ON {objects} TO {role}"
        )
    restrict_metadata(connection, relations)


def migrate(connection):
    require_database(connection, MIGRATION)
    config = Config("alembic.ini")
    config.attributes["connection"] = connection
    command.upgrade(config, "head")
    restrict_metadata(connection, {"alembic_version", "sessions"})


def main():
    actions = {"provision": provision, "migrate": migrate}
    if len(sys.argv) != 2 or sys.argv[1] not in actions:
        print("Usage: python -m app.infra_postgres {provision|migrate}", file=sys.stderr)
        return 2
    action = sys.argv[1]
    engine = None
    try:
        engine = make_engine()
        with engine.begin() as connection:
            actions[action](connection)
    except Exception as error:
        print(f"postgres {action}: failed ({type(error).__name__})", file=sys.stderr)
        return 1
    finally:
        if engine is not None:
            engine.dispose()
    print(f"postgres {action}: complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
