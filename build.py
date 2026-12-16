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

COLUMNS = {"left": 1, "center": 2, "right": 3}


def is_reached(start: date | None, today: date) -> bool:
    """Un módulo (o un conector) está "alcanzado" si su fecha ya llegó.

    Es la misma regla que aplica static/script.js al cargar la página (ahí con
    la fecha del visitante). Acá se usa la fecha del build para que la figura
    también sea correcta sin JavaScript.
    """
    return start is not None and start <= today


def build_links(parents: list[dict], children: list[dict], where: str, today: date) -> list[dict]:
    """Conectores entre un bloque y el de arriba.

    Cada hijo se une a `from` si lo tiene; si no, al módulo de su misma columna
    en el bloque de arriba y, si esa columna está vacía, al de la columna
    central (o al primero que haya). Por cada unión se dibujan, dentro de la
    franja que separa los bloques:
      up    tramo vertical que baja desde el padre hasta la mitad de la franja
      h     tramo horizontal entre la columna del padre y la del hijo
      down  tramo vertical que baja hasta el hijo
    Cada tramo lleva la fecha a partir de la cual se dibuja "alcanzado".
    """
    by_id = {p["id"]: p for p in parents}
    by_col = {p["col"]: p for p in parents}
    groups: dict[str, list[dict]] = {}
    for child in children:
        source = child.pop("from")
        if source is not None:
            if source not in by_id:
                raise BuildError(f"{where} ({child['id']}): `from: {source}` no es un módulo del bloque de arriba")
            parent = by_id[source]
        else:
            parent = by_col.get(child["col"]) or by_col.get(COLUMNS["center"]) or parents[0]
        groups.setdefault(parent["id"], []).append(child)

    links = []
    for pid, kids in groups.items():
        parent = by_id[pid]
        dated = [k["start"] for k in kids if k["start"] is not None]
        links.append({"kind": "up", "col": parent["col"], "span": None, "start": min(dated) if dated else None})
        for kid in kids:
            if kid["col"] != parent["col"]:
                low, high = sorted((parent["col"], kid["col"]))
                links.append({"kind": "h", "col": low, "span": high - low + 1, "start": kid["start"]})
            links.append({"kind": "down", "col": kid["col"], "span": None, "start": kid["start"]})

    for link in links:
        link["reached"] = is_reached(link["start"], today)
        link["start_iso"] = link.pop("start").isoformat() if link["start"] else None
    # Primero los tramos futuros: así los alcanzados quedan dibujados encima.
    links.sort(key=lambda link: link["reached"])
    return links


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


def build_timeline(shared: dict, texts: dict, lang: str, today: date) -> list[dict]:
    labels = texts["timeline"]
    item_texts = labels["items"]
    block_titles = labels["blocks"]
    raw_blocks = shared["timeline"].get("blocks") or []
    if not raw_blocks:
        raise BuildError("data/site.yaml: timeline.blocks está vacío")

    blocks, seen = [], set()
    previous: list[dict] = []
    for b_pos, raw_block in enumerate(raw_blocks, start=1):
        bid = raw_block.get("id")
        b_where = f"data/site.yaml: timeline.blocks[{b_pos}] ({bid})"
        if not bid:
            raise BuildError(f"{b_where}: falta `id`")
        if bid not in block_titles:
            raise BuildError(f"content/{lang}.yaml: falta el título de timeline.blocks.{bid}")
        if not raw_block.get("items"):
            raise BuildError(f"{b_where}: el bloque no tiene módulos (`items`)")

        modules, used_cols = [], set()
        for i_pos, raw in enumerate(raw_block["items"], start=1):
            mid = raw.get("id")
            where = f"{b_where}.items[{i_pos}] ({mid})"
            if not mid:
                raise BuildError(f"{where}: falta `id`")
            if mid in seen:
                raise BuildError(f"{where}: el id `{mid}` está repetido")
            if mid not in item_texts:
                raise BuildError(f"content/{lang}.yaml: faltan los textos de timeline.items.{mid}")
            col = COLUMNS.get(raw.get("column"))
            if col is None:
                raise BuildError(f"{where}: `column` tiene que ser left, center o right (es {raw.get('column')!r})")
            if col in used_cols:
                raise BuildError(f"{where}: ya hay otro módulo en la columna {raw['column']} de este bloque")
            seen.add(mid)
            used_cols.add(col)
            start = parse_date(raw["start"], where) if raw.get("start") is not None else None
            text = item_texts[mid]
            modules.append({
                "id": mid,
                "col": col,
                "from": raw.get("from"),
                "start": start,
                "start_iso": start.isoformat() if start else None,
                "reached": is_reached(start, today),
                "stage": raw.get("stage", "future" if start is None else 1),
                "period": text.get("period") or period_label(raw, start, labels, where),
                "title": text["title"],
                "place": text.get("place"),
                "desc": text.get("desc"),
            })

        if previous:
            links = build_links(previous, [dict(m) for m in modules], b_where, today)
        else:
            if any(m["from"] for m in modules):
                raise BuildError(f"{b_where}: el primer bloque no puede usar `from`")
            links = []
        for module in modules:
            module.pop("from")
        blocks.append({"id": bid, "title": block_titles[bid], "items": modules, "links": links})
        previous = modules

    unused = set(item_texts) - seen
    if unused:
        warn(f"content/{lang}.yaml: timeline.items tiene textos sin módulo en data/site.yaml: {', '.join(sorted(unused))}")
    unused_blocks = set(block_titles) - {b["id"] for b in blocks}
    if unused_blocks:
        warn(f"content/{lang}.yaml: timeline.blocks tiene títulos sin bloque en data/site.yaml: {', '.join(sorted(unused_blocks))}")
    return blocks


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
