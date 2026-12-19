#!/usr/bin/env python3
"""Genera el sitio estático en dist/.

Fuentes:
    templates/index.html.j2   plantilla única (Jinja2)
    content/<idioma>.yaml     textos de cada idioma
    data/site.yaml            datos compartidos (URLs, flags, timeline, ideas)
    static/                   archivos que se copian tal cual (CSS, JS, assets)

Salida:
    dist/index.html           español (idioma por defecto)
    dist/en/index.html        inglés

Uso:
    python build.py                      build normal
    python build.py --today 2027-03-01   simula otra fecha (para probar el timeline)
    python build.py --strict             falla si quedan marcadores [[TODO]]
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined, UndefinedError
from markupsafe import Markup, escape

ROOT = Path(__file__).resolve().parent
CONTENT_DIR = ROOT / "content"
DATA_FILE = ROOT / "data" / "site.yaml"
TEMPLATE_DIR = ROOT / "templates"
STATIC_DIR = ROOT / "static"
DIST_DIR = ROOT / "dist"

# Idiomas: código -> carpeta de salida dentro de dist/ ("" = raíz del sitio).
LANGS = {"es": "", "en": "en/"}
DEFAULT_LANG = "es"

PHOTO_FILE = "assets/img/foto.jpg"
IDEA_STATUSES = ("idea", "dev", "live", "paused")
TODO_RE = re.compile(r"\[\[TODO[^\]]*\]\]")


class BuildError(Exception):
    """Error de contenido o configuración, con un mensaje pensado para leerse."""


# --------------------------------------------------------------------------- #
# Utilidades
# --------------------------------------------------------------------------- #

def load_yaml(path: Path) -> dict:
    try:
        with path.open(encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
    except FileNotFoundError:
        raise BuildError(f"No existe el archivo {path.relative_to(ROOT)}") from None
    except yaml.YAMLError as exc:
        raise BuildError(f"YAML inválido en {path.relative_to(ROOT)}:\n{exc}") from None
    if not isinstance(data, dict):
        raise BuildError(f"{path.relative_to(ROOT)} tiene que ser un mapa clave: valor")
    return data


def is_todo(value) -> bool:
    """True si el valor todavía contiene un marcador [[TODO: ...]]."""
    return isinstance(value, str) and bool(TODO_RE.search(value))


def mark_todo(value) -> Markup:
    """Filtro Jinja para texto visible: escapa y resalta los [[TODO]] con <mark>."""
    text = str(escape(value))
    return Markup(TODO_RE.sub(lambda m: f'<mark class="todo">{m.group(0)}</mark>', text))


def find_todos(node, path=""):
    """Recorre un YAML ya cargado y devuelve (ruta, marcador) por cada [[TODO]]."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield from find_todos(value, f"{path}.{key}" if path else str(key))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from find_todos(value, f"{path}[{index}]")
    elif isinstance(node, str):
        for marker in TODO_RE.findall(node):
            yield path, marker


def parse_date(value, where: str) -> date:
    """Acepta 2024, "2024-03", "2024-03-15" o una fecha YAML."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return date(value, 1, 1)
    if isinstance(value, str):
        match = re.fullmatch(r"(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?", value.strip())
        if match:
            year, month, day = (int(part) if part else 1 for part in match.groups())
            return date(year, month, day)
    raise BuildError(f"{where}: fecha no reconocida ({value!r}). Usá 2024, \"2024-03\" o \"2024-03-15\".")


def file_hash(path: Path) -> str:
    """Hash corto del contenido, para que el navegador no use CSS/JS viejos."""
    return hashlib.sha1(path.read_bytes()).hexdigest()[:8]


# --------------------------------------------------------------------------- #
# Timeline
# --------------------------------------------------------------------------- #

def parse_end(value, where: str) -> date:
    """Fin incluido de una actividad: 2028 → 1/1/2029, "2028-12" → 1/1/2029, "2028-12-15" → 16/12/2028."""
    if isinstance(value, int) and not isinstance(value, bool):
        return date(value + 1, 1, 1)
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{1,2}", value.strip()):
        first = parse_date(value, where)
        return date(first.year + (first.month == 12), first.month % 12 + 1, 1)
    return parse_date(value, where) + timedelta(days=1)


def axis_scale(first_year: int, last_year: int, weights: dict) -> list[dict]:
    """Escala del eje por tramos: cada año ocupa una fracción proporcional a su peso.

    Devuelve, por año, dónde empieza (`y`) y cuánto ocupa (`h`), en fracciones
    del alto total. script.js recibe esta misma tabla para ubicar "hoy".
    """
    raw = {y: float(weights.get(y, 1)) for y in range(first_year, last_year + 1)}
    if any(w <= 0 for w in raw.values()):
        raise BuildError("data/site.yaml: los pesos de timeline.axis.weights tienen que ser mayores que 0")
    total, position, scale = sum(raw.values()), 0.0, []
    for year, weight in raw.items():
        scale.append({"year": year, "y": round(position / total, 4), "h": round(weight / total, 4), "weight": weight})
        position += weight
    return scale


def axis_fraction(day: date, scale: list[dict]) -> float:
    """Posición de una fecha en el eje: 0 = arriba (inicio), 1 = abajo (fin)."""
    if day.year < scale[0]["year"]:
        return 0.0
    for row in scale:
        if row["year"] == day.year:
            start = date(day.year, 1, 1)
            within = (day - start).days / (date(day.year + 1, 1, 1) - start).days
            return round(row["y"] + within * row["h"], 4)
    return 1.0


def build_timeline(shared: dict, texts: dict, lang: str, today: date) -> dict:
    """Datos del Gantt vertical: eje, leyenda y una columna por actividad.

    Las posiciones van como fracciones del alto del eje (0 a 1):
      s, e   inicio y fin de la barra
      t      "hoy" (lo que queda antes va sólido; lo que queda después, rayado)
    script.js recalcula `t` con la fecha de quien visita.
    """
    config = shared["timeline"]
    labels = texts["timeline"]
    item_texts = labels["items"]
    kind_labels = labels["kinds"]

    axis = config["axis"]
    first_year, last_year = int(axis["from"]), int(axis["to"])
    if last_year < first_year:
        raise BuildError("data/site.yaml: timeline.axis.to tiene que ser mayor o igual que timeline.axis.from")
    axis_start, axis_end = date(first_year, 1, 1), date(last_year + 1, 1, 1)
    scale = axis_scale(first_year, last_year, axis.get("weights") or {})

    kinds = config["kinds"]
    for kind in kinds:
        if kind not in kind_labels:
            raise BuildError(f"content/{lang}.yaml: falta el nombre de timeline.kinds.{kind}")

    items, seen = [], set()
    for position, raw in enumerate(config["items"], start=1):
        iid = raw.get("id")
        where = f"data/site.yaml: timeline.items[{position}] ({iid})"
        if not iid:
            raise BuildError(f"{where}: falta `id`")
        if iid in seen:
            raise BuildError(f"{where}: el id `{iid}` está repetido")
        if iid not in item_texts:
            raise BuildError(f"content/{lang}.yaml: faltan los textos de timeline.items.{iid}")
        kind = raw.get("kind")
        if kind not in kinds:
            raise BuildError(f"{where}: `kind` tiene que ser uno de {', '.join(kinds)} (es {kind!r})")
        seen.add(iid)
        text = item_texts[iid]

        # Una actividad es una barra (start/end) o varias en paralelo (segments).
        raw_segments = raw.get("segments") or [{"id": None, "start": raw.get("start"), "end": raw.get("end")}]
        segment_labels = text.get("segments") or {}
        segments = []
        for s_pos, seg in enumerate(raw_segments, start=1):
            s_where = f"{where}.segments[{s_pos}] ({seg.get('id')})" if raw.get("segments") else where
            if seg.get("start") is None or seg.get("end") is None:
                raise BuildError(f"{s_where}: faltan `start` o `end` (para una actividad sin fin, usá `end: open`)")
            seg_start = parse_date(seg["start"], s_where)
            seg_open = seg["end"] == "open"
            seg_end = axis_end if seg_open else parse_end(seg["end"], s_where)
            if seg_end <= seg_start:
                raise BuildError(f"{s_where}: `end` tiene que ser posterior a `start`")
            if seg_start < axis_start or seg_end > axis_end:
                warn(f"{s_where}: queda fuera del eje {first_year}–{last_year}; se recorta (ajustá timeline.axis)")
            if raw.get("segments") and seg.get("id") not in segment_labels:
                raise BuildError(f"content/{lang}.yaml: falta el rótulo de timeline.items.{iid}.segments.{seg.get('id')}")
            segments.append({
                "label": segment_labels.get(seg.get("id")) if raw.get("segments") else None,
                "s": axis_fraction(seg_start, scale),
                "e": axis_fraction(seg_end, scale),
                "open": seg_open,
                "start": seg_start,
                "end": seg_end,
            })
        start = min(seg["start"] for seg in segments)
        end = max(seg["end"] for seg in segments)
        is_open = any(seg["open"] for seg in segments)
        for seg in segments:
            del seg["start"], seg["end"]

        if is_open:
            period = f"{labels['since']} {start.year}"
        else:
            last = (end - timedelta(days=1)).year
            period = str(start.year) if last == start.year else f"{start.year}–{last}"
        items.append({
            "id": iid,
            "stage": kinds[kind],
            "segments": segments,
            "period": text.get("period") or period,
            "title": text["title"],
            "detail": text.get("detail"),
        })

    unused = set(item_texts) - seen
    if unused:
        warn(f"content/{lang}.yaml: timeline.items tiene textos sin actividad en data/site.yaml: {', '.join(sorted(unused))}")

    return {
        # "2024:0:0.0556;2025:..." → año, inicio y alto de cada año (lo lee script.js)
        "scale": ";".join(f"{row['year']}:{row['y']}:{row['h']}" for row in scale),
        "years": [{**row, "compressed": row["weight"] < 1} for row in scale],
        "length": sum(row["weight"] for row in scale),
        "compressed": any(row["weight"] < 1 for row in scale),
        "today": axis_fraction(today, scale),
        "legend": [{"stage": stage, "label": kind_labels[kind]} for kind, stage in kinds.items()],
        "items": items,
    }


# --------------------------------------------------------------------------- #
# Ideas
# --------------------------------------------------------------------------- #

def build_ideas(shared: dict, texts: dict, lang: str) -> list[dict]:
    item_texts = texts["ideas"]["items"]
    status_labels = texts["ideas"]["status"]
    ideas = []
    for position, raw in enumerate(shared.get("ideas") or [], start=1):
        iid = raw.get("id")
        where = f"data/site.yaml: ideas[{position}] ({iid})"
        if not iid:
            raise BuildError(f"{where}: falta `id`")
        if iid not in item_texts:
            raise BuildError(f"content/{lang}.yaml: faltan los textos de ideas.items.{iid}")
        status = raw.get("status")
        if is_todo(status):
            status_key, status_label = "todo", status
        elif status in IDEA_STATUSES:
            status_key, status_label = status, status_labels[status]
        else:
            raise BuildError(f"{where}: `status` tiene que ser uno de {', '.join(IDEA_STATUSES)} (es {status!r})")
        ideas.append({
            "id": iid,
            "status": status_key,
            "status_label": status_label,
            "url": raw.get("url"),
            "title": item_texts[iid]["title"],
            "desc": item_texts[iid].get("desc"),
        })
    return ideas


# --------------------------------------------------------------------------- #
# Build
# --------------------------------------------------------------------------- #

def warn(message: str) -> None:
    print(f"  aviso: {message}", file=sys.stderr)


def page_context(lang: str, shared: dict, all_texts: dict, today: date) -> dict:
    texts = all_texts[lang]
    depth = LANGS[lang].count("/")
    root = "../" * depth  # ruta relativa desde esta página a la raíz del sitio

    base_url = shared["site"]["base_url"].rstrip("/")
    has_base = not is_todo(base_url)
    has_photo = (STATIC_DIR / PHOTO_FILE).is_file()

    languages = [{
        "code": code,
        "label": all_texts[code]["meta"]["lang_label"],
        "name": all_texts[code]["meta"]["lang_name"],
        "og_locale": all_texts[code]["meta"]["og_locale"],
        "href": "./" if code == lang else (root + folder) or "./",  # link relativo (switch de idioma)
        "url": f"{base_url}/{folder}" if has_base else None,   # URL absoluta (SEO), si ya se conoce
        "current": code == lang,
    } for code, folder in LANGS.items()]

    return {
        "lang": lang,
        "default_lang": DEFAULT_LANG,
        "t": texts,
        "site": shared["site"],
        "flags": shared["flags"],
        "contact": shared["contact"],
        "root": root,
        "languages": languages,
        "page_url": f"{base_url}/{LANGS[lang]}" if has_base else None,
        "default_url": f"{base_url}/{LANGS[DEFAULT_LANG]}" if has_base else None,
        "photo": PHOTO_FILE if has_photo else None,
        "photo_url": f"{base_url}/{PHOTO_FILE}" if has_base and has_photo else None,
        "timeline": build_timeline(shared, texts, lang, today),
        "ideas": build_ideas(shared, texts, lang),
        "year": today.year,
        "version": {name: file_hash(STATIC_DIR / name) for name in ("style.css", "script.js")},
    }


def build(today: date, strict: bool) -> int:
    shared = load_yaml(DATA_FILE)
    all_texts = {lang: load_yaml(CONTENT_DIR / f"{lang}.yaml") for lang in LANGS}

    env = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=True,            # todo lo que viene de los YAML se escapa
        undefined=StrictUndefined,  # una clave faltante corta el build en vez de dejar un hueco
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    env.filters["mark_todo"] = mark_todo
    env.tests["todo"] = is_todo
    template = env.get_template("index.html.j2")

    # dist/ se regenera completo en cada build.
    if DIST_DIR.exists():
        shutil.rmtree(DIST_DIR)
    shutil.copytree(STATIC_DIR, DIST_DIR, ignore=shutil.ignore_patterns(".gitkeep"))

    for lang, folder in LANGS.items():
        try:
            html = template.render(**page_context(lang, shared, all_texts, today))
        except (UndefinedError, KeyError) as exc:
            raise BuildError(f"Falta una clave al generar la página '{lang}' (revisá content/{lang}.yaml): {exc}") from None
        target = DIST_DIR / folder / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html, encoding="utf-8")
        print(f"  ok: {target.relative_to(ROOT)}")

    # Avisos sobre lo que todavía falta.
    if not (STATIC_DIR / PHOTO_FILE).is_file():
        warn(f"falta static/{PHOTO_FILE}: se muestra el placeholder")
    for lang in LANGS:
        cv = all_texts[lang]["hero"]["cv_file"]
        if not (STATIC_DIR / cv).is_file():
            warn(f"falta static/{cv}: el botón de CV ({lang}) da 404 hasta que lo subas")

    todos = [("data/site.yaml", *found) for found in find_todos(shared)]
    for lang in LANGS:
        todos += [(f"content/{lang}.yaml", *found) for found in find_todos(all_texts[lang])]
    if todos:
        print(f"\n  Quedan {len(todos)} marcadores [[TODO]] por completar:")
        for source, path, marker in todos:
            print(f"    {source}: {path}  {marker}")
        if strict:
            print("\n  --strict: el build falla mientras queden [[TODO]].", file=sys.stderr)
            return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Genera el sitio en dist/.")
    parser.add_argument("--today", metavar="AAAA-MM-DD", help="fecha a usar como 'hoy' en el timeline (por defecto, la fecha actual)")
    parser.add_argument("--strict", action="store_true", help="falla si quedan marcadores [[TODO]]")
    args = parser.parse_args()
    try:
        today = parse_date(args.today, "--today") if args.today else date.today()
        print(f"Generando el sitio (hoy = {today.isoformat()})")
        return build(today, args.strict)
    except BuildError as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
