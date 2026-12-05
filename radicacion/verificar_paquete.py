#!/usr/bin/env python3
"""Verifica MANGLARA_v1.0_codigo_fuente.zip antes de radicarlo ante la DNDA.

Uso (desde la raíz del repositorio):
    python3 radicacion/verificar_paquete.py /ruta/a/MANGLARA_v1.0_codigo_fuente.zip

Comprueba:
  1. Que el SHA-256 del ZIP es el vigente (Otrosí No. 1) o el original de los Documentos 01, 04 y 07.
  2. Que cada archivo coincide con su línea de MANIFIESTO_SHA256.txt.
  3. Que cada archivo es idéntico al del commit congelado c340dc517cb9.
  4. Que no hay rutas excluidas por el Documento 04 (activos, cartillas, etc.).
  5. Los totales: 141 archivos, 108 de código y 15.503 líneas.
"""
import hashlib
import re
import subprocess
import sys
import zipfile

# Hash vigente: paquete regenerado con reconstruir_paquete.sh (Otrosí No. 1 al Documento 07).
# El hash original de los Documentos 01, 04 y 07 se mantiene como referencia histórica.
SHA256_VIGENTE = "2245fd1153b11b28d440fb72c45512ebf5fc249e88b47a107703accc031f1db1"
SHA256_ORIGINAL = "31f50b415ba4ae3abb1251e15aca1625cbad0e2fd24e91c398bc2de44a2f1c3b"
COMMIT = "c340dc517cb924685e90eee74e85447a20e2fa7d"
PREFIJO = "MANGLARA_v1.0/"
EXCLUIDAS = re.compile(
    r"^(web/public/|scripts/avatar-rig-transfer/|cartillas/|fuentes/|\.agents/|\.vscode/"
    r"|pdf_render/|docs/system-prompt\.generated\.txt$|(.*/)?\.env)"
)
CODIGO = re.compile(r"\.(ts|tsx|py|sql|js|mjs)$")

fallos = []


def ok(cond, msg):
    print(("  ok    " if cond else "  FALLA ") + msg)
    if not cond:
        fallos.append(msg)


def blob_git(ruta):
    try:
        return subprocess.run(["git", "show", f"{COMMIT}:{ruta}"], capture_output=True, check=True).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def main(ruta_zip):
    datos = open(ruta_zip, "rb").read()
    h = hashlib.sha256(datos).hexdigest()
    print(f"Archivo: {ruta_zip} ({len(datos) / 1024:.0f} KB)\nSHA-256: {h}\n")
    if h == SHA256_ORIGINAL:
        print("  nota  es el ZIP original de los Documentos 01, 04 y 07 (antes del Otrosí No. 1)")
    ok(h in (SHA256_VIGENTE, SHA256_ORIGINAL), "SHA-256 del ZIP es el vigente (Otrosí No. 1) o el original")

    z = zipfile.ZipFile(ruta_zip)
    archivos = {i.filename: z.read(i) for i in z.infolist() if not i.is_dir()}
    ok(all(n.startswith(PREFIJO) for n in archivos), f"todo está dentro de {PREFIJO}")
    ok(len(archivos) == 141, f"141 archivos en total (hay {len(archivos)})")

    manifiesto = archivos.get(PREFIJO + "MANIFIESTO_SHA256.txt")
    ok(manifiesto is not None, "incluye MANIFIESTO_SHA256.txt")
    if manifiesto:
        malos = 0
        for linea in manifiesto.decode().splitlines():
            if not linea.strip():
                continue
            hh, ruta = linea.split(None, 1)
            ruta = ruta.lstrip("*").removeprefix("./")
            ruta = ruta if ruta.startswith(PREFIJO) else PREFIJO + ruta
            if ruta not in archivos or hashlib.sha256(archivos[ruta]).hexdigest() != hh:
                malos += 1
                print(f"        no coincide: {ruta}")
        ok(malos == 0, "cada archivo coincide con MANIFIESTO_SHA256.txt")

    propios = {n[len(PREFIJO):]: d for n, d in archivos.items() if not n.endswith("MANIFIESTO_SHA256.txt")}
    ok(not [r for r in propios if EXCLUIDAS.match(r)], "no contiene rutas excluidas por el Documento 04")

    distintos = [r for r, d in propios.items() if blob_git(r) != d]
    for r in distintos[:20]:
        print(f"        distinto del commit {COMMIT[:12]}: {r}")
    ok(not distintos, f"todos los archivos son idénticos al commit {COMMIT[:12]}")

    codigo = {r: d for r, d in propios.items() if CODIGO.search(r)}
    lineas = sum(d.count(b"\n") for d in codigo.values())
    ok(len(codigo) == 108, f"108 archivos de código (hay {len(codigo)})")
    ok(lineas == 15503, f"15.503 líneas de código (hay {lineas:,})".replace(",", "."))

    print("\nRESULTADO:", "LISTO PARA RADICAR" if not fallos else f"{len(fallos)} comprobación(es) fallida(s)")
    return 0 if not fallos else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
