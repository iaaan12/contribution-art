#!/usr/bin/env python3
"""Dibuja un texto en el gráfico de contribuciones de GitHub con commits vacíos fechados.

Ejemplo (ejecutar dentro de un repo dedicado, no en un proyecto real):
    python contrib_art.py "HOLA" --dry-run
    python contrib_art.py "HOLA" --intensity 5 --branch contrib-art
"""
import argparse
import os
import random
import subprocess
import sys
from datetime import date, datetime, time, timedelta

ROWS, COLS = 7, 53          # filas = domingo..sábado, columnas = semanas
CHAR_W, GAP = 5, 1          # ancho de carácter + separación
WINDOW_DAYS = 365           # ventana visible de 12 meses

# Fuente 5x7: 5 bytes por carácter, uno por columna; bit 0 = fila superior (domingo).
FONT = {
    " ": "0000000000",
    "0": "3E5149453E", "1": "00427F4000", "2": "4261514946", "3": "2141454B31",
    "4": "1814127F10", "5": "2745454539", "6": "3C4A494930", "7": "0171090503",
    "8": "3649494936", "9": "064949291E",
    "A": "7E1111117E", "B": "7F49494936", "C": "3E41414122", "D": "7F4141221C",
    "E": "7F49494941", "F": "7F09090901", "G": "3E4149497A", "H": "7F0808087F",
    "I": "00417F4100", "J": "2040413F01", "K": "7F08142241", "L": "7F40404040",
    "M": "7F020C027F", "N": "7F0408107F", "O": "3E4141413E", "P": "7F09090906",
    "Q": "3E4151215E", "R": "7F09192946", "S": "4649494931", "T": "01017F0101",
    "U": "3F4040403F", "V": "1F2040201F", "W": "3F4038403F", "X": "6314081463",
    "Y": "0708700807", "Z": "6151494543",
}


class ArtError(Exception):
    """Error esperado: se muestra sin traza."""


def git(*args, env=None, check=True):
    """Ejecuta git y convierte sus fallos en ArtError."""
    try:
        res = subprocess.run(["git", *args], env=env, text=True, capture_output=True,
                             encoding="utf-8", errors="replace")
    except FileNotFoundError:
        raise ArtError("git no está instalado o no está en el PATH.")
    if check and res.returncode != 0:
        raise ArtError(f"git {args[0]} falló: {res.stderr.strip() or res.stdout.strip()}")
    return res


def render(text):
    """Devuelve la lista de columnas del texto (cada una, un entero de 7 bits)."""
    text = text.upper()
    bad = sorted({c for c in text if c not in FONT})
    if bad:
        raise ArtError(f"Caracteres no soportados: {' '.join(bad)} (usa A-Z, 0-9 y espacio)")
    if not text.strip():
        raise ArtError("El texto está vacío.")
    cols = []
    for ch in text:
        cols += list(bytes.fromhex(FONT[ch])) + [0] * GAP
    return cols[:-GAP]      # sin separación tras el último carácter


def place(cols, start_col, today):
    """Convierte píxeles en fechas. Devuelve (fechas válidas, número de descartadas)."""
    # La columna 52 es la semana actual; la 0 empieza el domingo de hace 52 semanas.
    this_sunday = today - timedelta(days=(today.weekday() + 1) % 7)
    origin = this_sunday - timedelta(weeks=COLS - 1)
    oldest = today - timedelta(days=WINDOW_DAYS)
    dates, dropped = [], 0
    for i, bits in enumerate(cols):
        for row in range(ROWS):
            if bits >> row & 1:
                d = origin + timedelta(weeks=start_col + i, days=row)
                # Hoy se excluye: una hora al azar podría quedar en el futuro.
                if oldest <= d < today:
                    dates.append(d)
                else:
                    dropped += 1
    return sorted(dates), dropped


def preview(cols, start_col):
    for row, name in enumerate(["Dom", "Lun", "Mar", "Mie", "Jue", "Vie", "Sab"]):
        line = "".join(
            "#" if 0 <= c - start_col < len(cols) and cols[c - start_col] >> row & 1 else "."
            for c in range(COLS))
        print(f"{name} {line}")


def check_repo(branch):
    """Validaciones previas a escribir nada."""
    if git("rev-parse", "--is-inside-work-tree", check=False).stdout.strip() != "true":
        raise ArtError("Este directorio no es un repositorio git (usa 'git init').")
    if git("check-ref-format", "--branch", branch, check=False).returncode != 0:
        raise ArtError(f"Nombre de rama no válido: {branch}")
    # Con cambios en el índice, --allow-empty los metería en el primer commit.
    if git("diff", "--cached", "--quiet", check=False).returncode != 0:
        raise ArtError("Hay cambios en el índice; haz commit o 'git restore --staged .' antes.")
    exists = git("show-ref", "--verify", "--quiet", f"refs/heads/{branch}", check=False)
    current = git("symbolic-ref", "--short", "-q", "HEAD", check=False).stdout.strip()
    if exists.returncode == 0 or current == branch:
        raise ArtError(f"La rama '{branch}' ya existe; bórrala o usa --branch para no duplicar commits.")
    email = git("config", "user.email", check=False).stdout.strip()
    if not email or not git("config", "user.name", check=False).stdout.strip():
        raise ArtError("Configura user.name y user.email en git.")
    return email


def commit_day(day, n, rng):
    """Crea n commits vacíos en 'day', a horas distintas entre las 10:00 y las 17:59."""
    for i, sec in enumerate(sorted(rng.sample(range(10 * 3600, 18 * 3600), n)), 1):
        # astimezone() añade el huso local; las horas centrales evitan saltos de día.
        moment = datetime.combine(day, time()) + timedelta(seconds=sec)
        stamp = moment.astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")
        env = {**os.environ, "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}
        git("commit", "--allow-empty", "--quiet", "-m", f"contribution art {day} ({i}/{n})", env=env)


def parse_args():
    p = argparse.ArgumentParser(description="Dibuja texto en el gráfico de contribuciones.")
    p.add_argument("text", help="texto (A-Z, 0-9, espacio; máx. 8 caracteres)")
    p.add_argument("--intensity", type=int, default=3, help="commits por celda, 1-50 (defecto: 3)")
    p.add_argument("--branch", default="contrib-art", help="rama de trabajo nueva")
    p.add_argument("--start-col", type=int,
                   help="columna inicial 0-52 (defecto: el texto termina en la columna 50)")
    p.add_argument("--seed", type=int, help="semilla para repetir las mismas horas")
    p.add_argument("--dry-run", action="store_true", help="muestra el resultado sin tocar git")
    return p.parse_args()


def main():
    a = parse_args()
    if not 1 <= a.intensity <= 50:
        raise ArtError("--intensity debe estar entre 1 y 50.")
    cols = render(a.text)
    # Por defecto se deja libre la columna 51 (margen) y la 52 (semana actual, rutina real).
    start = a.start_col if a.start_col is not None else COLS - 2 - len(cols)
    if start < 0 or start + len(cols) > COLS:
        raise ArtError(f"No cabe: ocupa {len(cols)} columnas desde la {start} (hay {COLS}).")
    dates, dropped = place(cols, start, date.today())
    if not dates:
        raise ArtError("Ninguna celda cae dentro de la ventana de 12 meses.")

    preview(cols, start)
    print(f"\nColumnas {start}-{start + len(cols) - 1} | {dates[0]} a {dates[-1]} | "
          f"{len(dates)} celdas x {a.intensity} = {len(dates) * a.intensity} commits")
    if dropped:
        print(f"AVISO: {dropped} celdas fuera de la ventana, descartadas.")
    if a.dry_run:
        print("Dry-run: no se ha creado nada.")
        return

    email = check_repo(a.branch)
    print(f"Autor: {email} (debe estar verificado en tu cuenta de GitHub)")
    git("switch", "-c", a.branch)
    rng = random.Random(a.seed)
    try:
        for n, day in enumerate(dates, 1):
            commit_day(day, a.intensity, rng)
            print(f"\r{n}/{len(dates)} celdas", end="", flush=True)
    except (ArtError, KeyboardInterrupt) as e:
        print()
        raise ArtError(f"Interrumpido ({e or 'Ctrl+C'}). La rama '{a.branch}' está incompleta: "
                       f"vuelve a tu rama, ejecuta 'git branch -D {a.branch}' y repite.")
    # Solo cuentan los commits de la rama por defecto (o gh-pages): de ahí el destino main.
    print("\n\nListo; no se ha subido nada. En un repo remoto dedicado y vacío, sube con:\n"
          f"    git push origin {a.branch}:main")


if __name__ == "__main__":
    try:
        main()
    except ArtError as e:
        sys.exit(f"ERROR: {e}")
