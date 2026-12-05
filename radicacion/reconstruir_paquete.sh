#!/usr/bin/env bash
# Reconstruye el contenido de MANGLARA_v1.0_codigo_fuente.zip desde el commit
# congelado, aplicando las exclusiones del Documento 04.
#
# Genera el paquete vigente: SHA-256
#   2245fd1153b11b28d440fb72c45512ebf5fc249e88b47a107703accc031f1db1
# (141 archivos; 108 de código; 15.503 líneas), adoptado por el Otrosí No. 1 al
# contrato de cesión (Documento 07). El resultado es reproducible con Info-ZIP
# Zip 3.0: la misma entrada produce siempre el mismo archivo.
#
# Uso: radicacion/reconstruir_paquete.sh <carpeta_de_salida>
set -euo pipefail
COMMIT=c340dc517cb924685e90eee74e85447a20e2fa7d
OUT=$(realpath -m "${1:?Indique la carpeta de salida}")
REPO=$(git rev-parse --show-toplevel)
mkdir -p "$OUT"; rm -rf "$OUT/MANGLARA_v1.0" "$OUT/MANGLARA_v1.0_codigo_fuente.zip"
cd "$REPO"
# Exclusiones del Documento 04 (activos, terceros, conocimiento, texto de
# personalidad, configuración de agentes/editor y plantillas de entorno).
git -c core.quotepath=off ls-tree -r --name-only "$COMMIT" \
  | grep -v -E '^(web/public/|scripts/avatar-rig-transfer/|cartillas/|fuentes/|\.agents/|\.vscode/|pdf_render/|docs/system-prompt\.generated\.txt$|skills-lock\.json$|(.*/)?\.env)' \
  > "$OUT/.incluidos.txt"
git archive --format=tar --prefix=MANGLARA_v1.0/ "$COMMIT" | tar -x -C "$OUT"
cd "$OUT/MANGLARA_v1.0"
find . -type f | sed 's|^\./||' | LC_ALL=C sort | comm -23 - <(LC_ALL=C sort "$OUT/.incluidos.txt") | xargs -r -d '\n' rm -f
find . -type d -empty -delete
cd "$OUT"
find MANGLARA_v1.0 -type f | LC_ALL=C sort | xargs -d '\n' sha256sum > /tmp/manifiesto.$$
mv /tmp/manifiesto.$$ MANGLARA_v1.0/MANIFIESTO_SHA256.txt
find MANGLARA_v1.0 -exec touch -d '2026-11-04 16:21:17 -0500' {} +
find MANGLARA_v1.0 -type f | LC_ALL=C sort | zip -X -q MANGLARA_v1.0_codigo_fuente.zip -@
rm -f .incluidos.txt
echo "Archivos: $(find MANGLARA_v1.0 -type f | wc -l)"
sha256sum MANGLARA_v1.0_codigo_fuente.zip
