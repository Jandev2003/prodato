"""Script de verificación de migraciones Alembic sobre PostgreSQL efímero usando Testcontainers."""

import sys
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.util.exc import CommandError
from docker.errors import DockerException
from sqlalchemy.exc import SQLAlchemyError
from testcontainers.community.postgres import PostgresContainer

from alembic import command

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def verify_migrations() -> None:
    alembic_ini_path = PROJECT_ROOT / "alembic.ini"

    if not alembic_ini_path.is_file():
        print(f"❌ No se encontró alembic.ini en {alembic_ini_path}", file=sys.stderr)
        sys.exit(1)

    print("🚀 Levantando PostgreSQL 18 efímero con Testcontainers...")
    try:
        with PostgresContainer("postgres:18", driver="asyncpg") as postgres:
            raw_url = postgres.get_connection_url()

            # Configuramos Alembic programáticamente escapando los porcentajes
            alembic_cfg = Config(str(alembic_ini_path))
            alembic_cfg.set_main_option("sqlalchemy.url", raw_url.replace("%", "%%"))

            script = ScriptDirectory.from_config(alembic_cfg)
            heads = script.get_heads()

            print(f"📦 Contenedor activo. Heads detectados: {heads or 'ninguno'}")

            # 1. Aplicar migraciones hacia adelante
            print("🔄 1/3 Aplicando migraciones (upgrade head)...")
            command.upgrade(alembic_cfg, "head")
            print("   ↳ Upgrade head completado sin errores.")

            # 2. Verificar sincronización entre modelos SQLAlchemy y BD
            print("🔍 2/3 Comprobando sincronización de modelos con la BD (check)...")
            command.check(alembic_cfg)
            print("   ↳ Modelos y esquema de base de datos sincronizados.")

            # 3. Validar reversibilidad si existen revisiones
            if heads:
                print(
                    "↩️ 3/3 Validando reversibilidad (downgrade -1 -> upgrade head)..."
                )
                command.downgrade(alembic_cfg, "-1")
                command.upgrade(alembic_cfg, "head")
                print("   ↳ Reversibilidad validada con éxito.")
            else:
                print(
                    "ℹ️ 3/3 Sin revisiones para probar reversibilidad (directorio vacío)."
                )

            print("\n✅ ¡Todas las verificaciones de migración pasaron exitosamente!")
            sys.exit(0)

    except (DockerException, CommandError, SQLAlchemyError, OSError) as e:
        print(f"\n❌ Error al verificar migraciones:\n{e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    verify_migrations()
