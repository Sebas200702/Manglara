"""Calcula el consumo y el costo de una sesión Live a partir del log del servidor.

Uso:
    python scripts/analyze_usage.py <archivo_de_log> [--session-min 12] [--trm 3460]

Lee las líneas `turn complete (tokens: prompt=… response=… | in[…] out[…])` que
escribe gemini_client.py y calcula:
  - intervenciones, ritmo por minuto, contexto medio y máximo,
  - tokens de entrada/salida y su costo en COP (entrada texto y audio por separado
    si el log trae el desglose; si no, un rango mixto–todo audio),
  - proyección a 45 min y a N sesiones con el promedio medido.
"""

import argparse
import re

# Precios oficiales de Gemini Live (USD por millón de tokens)
USD_IN_TEXT, USD_IN_AUDIO, USD_OUT_AUDIO = 0.75, 3.00, 12.00

LINE = re.compile(
    r"^(?P<ts>\d\d:\d\d:\d\d).*turn complete \(tokens: prompt=(?P<p>\d+) response=(?P<r>\d+) "
    r"total=(?P<t>\d+)(?: \| in\[(?P<inb>[^\]]*)\] out\[(?P<outb>[^\]]*)\])?"
)


def parse_modalities(s: str | None) -> dict[str, int]:
    out: dict[str, int] = {}
    for part in (s or "").split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip().upper()] = int(v)
    return out


def secs(ts: str) -> int:
    h, m, s = map(int, ts.split(":"))
    return h * 3600 + m * 60 + s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("--trm", type=float, default=3460, help="COP por USD (default: 3460)")
    ap.add_argument("--sessions", type=int, default=50)
    ap.add_argument("--minutes", type=float, default=45, help="duración de la sesión a proyectar")
    args = ap.parse_args()

    turns = []
    for line in open(args.log, encoding="utf-8", errors="replace"):
        m = LINE.search(line)
        if m:
            turns.append(
                {
                    "ts": secs(m["ts"]),
                    "p": int(m["p"]),
                    "r": int(m["r"]),
                    "in": parse_modalities(m["inb"]),
                }
            )
    if not turns:
        raise SystemExit("No hay líneas 'turn complete (tokens: …)' en el log.")

    n = len(turns)
    span_s = max(turns[-1]["ts"] - turns[0]["ts"], 1)
    minutes = span_s / 60
    cop = lambda usd: usd * args.trm  # noqa: E731
    has_breakdown = all(t["in"] for t in turns)

    sum_p = sum(t["p"] for t in turns)
    sum_r = sum(t["r"] for t in turns)
    cost_out = cop(sum_r * USD_OUT_AUDIO / 1e6)
    cost_in_audio_all = cop(sum_p * USD_IN_AUDIO / 1e6)
    if has_breakdown:
        tx = sum(t["in"].get("TEXT", 0) for t in turns)
        au = sum(t["in"].get("AUDIO", 0) for t in turns)
        other = sum_p - tx - au
        cost_in = cop((tx * USD_IN_TEXT + (au + other) * USD_IN_AUDIO) / 1e6)
    else:
        cost_in = None

    print(f"Intervenciones: {n} en {minutes:.1f} min ({n / minutes:.1f} por minuto)")
    print(f"Contexto por intervención: medio {sum_p / n:,.0f} · mínimo {min(t['p'] for t in turns):,} · máximo {max(t['p'] for t in turns):,}")
    print(f"Salida por intervención: medio {sum_r / n:,.0f} tokens")
    first, last = turns[0]["p"], turns[-1]["p"]
    drops = sum(1 for a, b in zip(turns, turns[1:]) if b["p"] < a["p"])
    print(f"Crecimiento: {first:,} → {last:,} · compresiones detectadas (contexto que baja): {drops}")
    if has_breakdown:
        print(f"Entrada acumulada: texto {tx:,} · audio {au:,} tokens (desglose real de Google)")
    print()
    total_real = (cost_in if cost_in is not None else cost_in_audio_all) + cost_out
    label = "con desglose real" if has_breakdown else "todo como audio (techo; el log no trae desglose)"
    print(f"Costo de esta sesión medida ({minutes:.1f} min), {label}: COP {total_real:,.0f}")
    print(f"Costo medio por intervención: COP {total_real / n:,.1f}")
    first_drop = next((i for i in range(1, n) if turns[i]["p"] < turns[i - 1]["p"]), None)
    if first_drop is not None and n - first_drop >= 3:
        def turn_cost(t):
            if has_breakdown:
                tx_ = t["in"].get("TEXT", 0)
                rest = t["p"] - tx_
                cin = (tx_ * USD_IN_TEXT + rest * USD_IN_AUDIO) / 1e6
            else:
                cin = t["p"] * USD_IN_AUDIO / 1e6
            return cop(cin + t["r"] * USD_OUT_AUDIO / 1e6)
        steady = [turn_cost(t) for t in turns[first_drop:]]
        print(f"  régimen estable (tras la 1ª compresión, {len(steady)} turnos): COP {sum(steady) / len(steady):,.1f} por intervención, contexto medio {sum(t['p'] for t in turns[first_drop:]) / len(steady):,.0f}")
    per_min = total_real / minutes
    print(f"Costo por minuto de sesión: COP {per_min:,.0f}")
    proj = per_min * args.minutes
    print(f"Proyección {args.minutes:.0f} min: COP {proj:,.0f} por sesión · COP {proj * args.sessions:,.0f} por {args.sessions} sesiones")
    print("(la proyección lineal subestima: el contexto sigue creciendo hasta el tope de compresión)")


main()
