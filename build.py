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
from datetime import date, datetime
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
IDEA_STATUSES = ("idea", "dev", "live")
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

def timeline_progress(starts: list[date | None], today: date, open_fraction: float) -> list[dict]:
    """Estado de cada hito respecto de "hoy".

    Es el mismo cálculo que hace static/script.js al cargar la página (ahí con
    la fecha del visitante). Acá se calcula con la fecha del build para que la
    figura también sea correcta sin JavaScript.

    Para cada hito i:
      reached    el hito ya empezó (su nodo va relleno)
      fill       fracción coloreada del tramo que va del nodo i al i+1 (0 a 1)
      has_today  "hoy" cae dentro de ese tramo
    """
    reached = [start is not None and start <= today for start in starts]
    states = []
    for i, start in enumerate(starts):
        fill, has_today = 0.0, False
        if reached[i] and i + 1 < len(starts):
            nxt = starts[i + 1]
            if reached[i + 1]:
                fill = 1.0
            else:
                has_today = True
                if nxt is None:
                    fill = open_fraction  # próximo hito sin fecha: no hay con qué interpolar
                else:
                    fill = (today - start).days / max((nxt - start).days, 1)
        states.append({"reached": reached[i], "fill": round(min(max(fill, 0.0), 1.0), 4), "has_today": has_today})
    return states


def period_label(raw: dict, start: date | None, labels: dict, where: str) -> str:
    """Texto del período: "2016–2022", "2024–hoy", "2026" o "A futuro"."""
    if start is None:
        return labels["future"]
    first = str(raw.get("start_label") or start.year)
    end = raw.get("end")
    if end in (None, ""):
        return first
    last = labels["present"] if end == "present" else str(parse_date(end, where).year)
    return first if last == first else f"{first}–{last}"


def build_timeline(shared: dict, texts: dict, lang: str, today: date) -> dict:
    config = shared["timeline"]
    labels = texts["timeline"]
    item_texts = labels["items"]
    open_fraction = float(config.get("open_fraction", 0.5))
    if not 0 <= open_fraction <= 1:
        raise BuildError("data/site.yaml: timeline.open_fraction tiene que estar entre 0 y 1")

    starts, milestones = [], []
    for position, raw in enumerate(config["items"], start=1):
        mid = raw.get("id")
        where = f"data/site.yaml: timeline.items[{position}] ({mid})"
        if not mid:
            raise BuildError(f"{where}: falta `id`")
        if mid not in item_texts:
            raise BuildError(f"content/{lang}.yaml: faltan los textos de timeline.items.{mid}")
        start = parse_date(raw["start"], where) if raw.get("start") is not None else None
        if start is not None and starts and starts[-1] is None:
            raise BuildError(f"{where}: los hitos sin `start` (a futuro) tienen que ir al final")
        if start is not None and starts and starts[-1] is not None and start < starts[-1]:
            raise BuildError(f"{where}: los hitos tienen que estar ordenados por `start`")
        text = item_texts[mid]
        starts.append(start)
        milestones.append({
            "id": mid,
            "start_iso": start.isoformat() if start else None,
            "stage": raw.get("stage", "future" if start is None else 1),
            "period": text.get("period") or period_label(raw, start, labels, where),
            "title": text["title"],
            "place": text.get("place"),
            "desc": text.get("desc"),
        })

    unused = set(item_texts) - {m["id"] for m in milestones}
    if unused:
        warn(f"content/{lang}.yaml: timeline.items tiene textos sin hito en data/site.yaml: {', '.join(sorted(unused))}")

    for milestone, state in zip(milestones, timeline_progress(starts, today, open_fraction)):
        milestone.update(state)
    return {"items": milestones, "open_fraction": open_fraction}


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
