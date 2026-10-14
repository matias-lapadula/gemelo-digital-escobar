"""
Módulo 6 — La vista resumen_energia_acumulada en un PostgreSQL de verdad.

Se crea una base PostgreSQL temporal, con la tabla decisiones_control, RLS de
solo lectura y los roles anon y authenticated (como en Supabase), se cargan
las filas simuladas de test_indicadores_livianos y se corre el mismo archivo
sql/resumen_energia_acumulada.sql que se usa en Supabase. Se verifica:

1. La vista da lo mismo que dashboard.estado.energia() (Python) con las filas
   que tienen columna "ronda": sumas, cantidad de filas y fecha "desde".
2. Con la clave publishable (rol anon) se puede leer la vista, pero no escribir
   en la tabla.
3. La vista respeta RLS (security_invoker): sin la política de lectura, anon
   no ve ninguna fila a través de la vista.

Necesita los programas de PostgreSQL (initdb, pg_ctl, psql). Si no están
instalados (por ejemplo, en la PC del autor), la prueba se saltea.
"""

import csv
import glob
import io
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

from dashboard import datos as D
from dashboard import estado as E
from pruebas.test_indicadores_livianos import armar_base

RAIZ = Path(__file__).resolve().parent.parent
ARCHIVO_SQL = RAIZ / "sql" / "resumen_energia_acumulada.sql"


def _programa(nombre: str) -> str | None:
    return shutil.which(nombre) or next(iter(sorted(glob.glob(f"/usr/lib/postgresql/*/bin/{nombre}"))), None)


PROGRAMAS = {n: _programa(n) for n in ("initdb", "pg_ctl", "psql")}
DISPONIBLE = all(PROGRAMAS.values()) and hasattr(os, "geteuid") and os.geteuid() != 0

TABLA = """
create table public.decisiones_control (
    id bigint primary key, ronda timestamptz, calculado_en timestamptz not null,
    zona_id integer not null, lectura_id bigint, luces_encendidas boolean not null,
    modo text, atenuacion_principales_pct numeric(5,2), atenuacion_locales_pct numeric(5,2),
    potencia_nominal_kw numeric, potencia_estimada_kw numeric);
create role anon nologin;
create role authenticated nologin;
grant usage on schema public to anon, authenticated;
grant select, insert, update, delete on public.decisiones_control to anon, authenticated;
alter table public.decisiones_control enable row level security;
create policy "solo lectura" on public.decisiones_control for select to anon, authenticated using (true);
"""
COLUMNAS = ["id", "ronda", "calculado_en", "zona_id", "lectura_id", "luces_encendidas", "modo",
            "atenuacion_principales_pct", "atenuacion_locales_pct", "potencia_nominal_kw",
            "potencia_estimada_kw"]


@unittest.skipUnless(DISPONIBLE, "PostgreSQL no está instalado (o se corre como root): se saltea")
class PruebaVistaEnPostgres(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="pg_gemelo_")
        datos = os.path.join(cls.dir, "datos")
        subprocess.run([PROGRAMAS["initdb"], "-D", datos, "-U", "postgres", "--auth=trust", "-E", "UTF8"],
                       check=True, capture_output=True)
        subprocess.run([PROGRAMAS["pg_ctl"], "-D", datos, "-w", "-l", os.path.join(cls.dir, "log"),
                        "-o", f"-k {cls.dir} -c listen_addresses='' -p 54329", "start"],
                       check=True, capture_output=True)
        cls.base = armar_base()
        cls.psql(TABLA)
        buffer = io.StringIO()
        escritor = csv.writer(buffer)
        for fila in cls.base["decisiones_control"]:
            escritor.writerow(["" if fila[c] is None else fila[c] for c in COLUMNAS])
        cls.psql(f"copy public.decisiones_control ({', '.join(COLUMNAS)}) from stdin with (format csv)",
                 entrada=buffer.getvalue())
        cls.psql(ARCHIVO_SQL.read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        subprocess.run([PROGRAMAS["pg_ctl"], "-D", os.path.join(cls.dir, "datos"), "-m", "fast", "stop"],
                       capture_output=True)
        time.sleep(0.5)
        shutil.rmtree(cls.dir, ignore_errors=True)

    @classmethod
    def psql(cls, sql: str, entrada: str | None = None, rol: str | None = None, error=False) -> str:
        if rol:
            sql = f"set role {rol}; {sql}"
        argumentos = [PROGRAMAS["psql"], "-h", cls.dir, "-p", "54329", "-U", "postgres", "-d", "postgres",
                      "-v", "ON_ERROR_STOP=1", "-At", "-F", "|"]
        argumentos += ["-c", sql]
        r = subprocess.run(argumentos, input=entrada, capture_output=True, text=True)
        if error:
            return r.returncode, r.stderr
        if r.returncode != 0:
            raise RuntimeError(r.stderr)
        # Sin las etiquetas de los comandos (SET, UPDATE 0...): solo las filas
        lineas = [x for x in r.stdout.splitlines() if x and x.split(" ")[0] not in ("SET", "UPDATE", "DELETE")]
        return "\n".join(lineas).strip()

    def test_vista_igual_a_python(self):
        salida = self.psql("select filas, nominal_kw_suma, estimada_kw_suma, desde "
                           "from public.resumen_energia_acumulada", rol="anon")
        filas, nominal, estimada, desde = salida.split("|")
        decisiones = self.base["decisiones_control"]
        con_ronda = [d for d in decisiones if d["luces_encendidas"] and d["ronda"] is not None]
        energia = E.energia(D._filas_acumulado(con_ronda))
        self.assertEqual(int(filas), energia.filas)
        self.assertAlmostEqual(float(nominal) * E.HORAS_POR_RONDA, energia.nominal_kwh, places=9)
        self.assertAlmostEqual(float(estimada) * E.HORAS_POR_RONDA, energia.estimada_kwh, places=9)
        primera = min(datetime.fromisoformat(d["calculado_en"]) for d in decisiones if d["luces_encendidas"])
        self.assertEqual(datetime.fromisoformat(desde.replace(" ", "T").replace("+00", "+00:00")), primera)

    def test_anon_lee_pero_no_escribe(self):
        codigo, mensaje = self.psql("insert into public.decisiones_control (id, calculado_en, zona_id, "
                                    "luces_encendidas) values (999999, now(), 1, true)", rol="anon", error=True)
        self.assertNotEqual(codigo, 0)
        self.assertIn("row-level security", mensaje)
        self.assertEqual(self.psql("update public.decisiones_control set modo = 'x' returning id",
                                   rol="anon"), "")
        self.assertEqual(self.psql("delete from public.decisiones_control returning id", rol="anon"), "")

    def test_la_vista_respeta_rls(self):
        try:
            self.psql('drop policy "solo lectura" on public.decisiones_control')
            self.assertEqual(self.psql("select filas from public.resumen_energia_acumulada", rol="anon"), "0")
        finally:
            self.psql('create policy "solo lectura" on public.decisiones_control '
                      "for select to anon, authenticated using (true)")


if __name__ == "__main__":
    unittest.main()
