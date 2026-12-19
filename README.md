# Sitio personal de Elias Rubil

Página personal bilingüe (español en `/`, inglés en `/en/`), hecha con HTML, CSS y
JavaScript puros. El contenido vive en archivos YAML y un script de Python arma las
dos páginas a partir de una única plantilla.

> **Regla de oro:** nunca edites `dist/`. Se borra y se regenera en cada build.
> Los textos se cambian en `content/`, los datos en `data/` y el diseño en `static/`.

## Estructura

```
.
├── build.py                    # genera dist/ (única pieza "con lógica")
├── requirements.txt            # Jinja2 + PyYAML
├── content/
│   ├── es.yaml                 # todos los textos en español
│   └── en.yaml                 # todos los textos en inglés (mismas claves)
├── data/
│   └── site.yaml               # lo que no depende del idioma: nombre, links,
│                               #   flags, años/colores del timeline, ideas
├── templates/
│   └── index.html.j2           # plantilla única de la página
├── static/                     # se copia tal cual a dist/
│   ├── style.css
│   ├── script.js
│   └── assets/
│       ├── img/                # foto.jpg y favicon.svg
│       └── cv/                 # los dos PDFs del CV
├── ci/                         # configuración de los chequeos automáticos
│   ├── htmlvalidate.json       #   validación de HTML
│   ├── lychee.toml             #   links rotos (acá está la lista de exclusiones)
│   └── lighthouserc.json       #   Lighthouse CI
└── .github/workflows/deploy.yml   # build + chequeos + deploy a GitHub Pages
```

Resultado del build:

```
dist/
├── index.html        # español
├── en/index.html     # inglés
├── style.css
├── script.js
└── assets/...
```

## Correr el build y previsualizar

Hace falta Python 3.10 o superior.

```bash
python -m venv .venv
```

```bash
source .venv/bin/activate
```

(En Windows: `.venv\Scripts\activate`.)

```bash
pip install -r requirements.txt
```

```bash
python build.py
```

```bash
python -m http.server 8000 --directory dist
```

Abrí <http://localhost:8000/> (español) o <http://localhost:8000/en/> (inglés).
Abrir `dist/index.html` con doble clic no sirve: los links entre idiomas necesitan
un servidor.

Después de cada cambio, volvé a correr `python build.py` y recargá el navegador.

El build termina listando los marcadores `[[TODO: ...]]` que quedan por completar
(en la página se ven resaltados en amarillo). Opciones útiles:

| Comando | Para qué |
| --- | --- |
| `python build.py --today 2027-02-01` | Ver cómo queda el timeline en otra fecha |
| `python build.py --strict` | Falla si queda algún `[[TODO]]` (útil antes de publicar) |

## Editar el contenido

### Textos

Todos los textos están en `content/es.yaml` y `content/en.yaml`. Los dos archivos
tienen **las mismas claves**: si agregás algo en uno, agregalo en el otro. Si falta
una clave, el build se detiene y dice cuál.

- Subtítulo y bio: `hero.subtitle` y `hero.bio` (un párrafo por ítem de la lista).
- "Ahora mismo": `now.items` (un ítem por línea; pensado para 3 o 4).
- Otros intereses: `interests.body` (un párrafo por ítem).
- Título de la pestaña y descripción para buscadores/redes: `meta.title` y `meta.description`.

Tu nombre, los links de contacto y la URL del sitio no dependen del idioma y están
en `data/site.yaml` (`site` y `contact`).

### Email

En `data/site.yaml` el email se carga partido en dos (`contact.email_user` y
`contact.email_domain`). Así la dirección completa no aparece escrita en el HTML:
`script.js` la arma en el navegador. Sin JavaScript se muestra el texto de
`contact.email_nojs`.

### Timeline (bloques y módulos)

El timeline se arma en **bloques** apilados de arriba hacia abajo, en orden
cronológico (hoy: Escuela técnica → Universidad → Próximos pasos). Cada bloque es
una fila con tres columnas (`left`, `center`, `right`) y cada tarjeta es un
**módulo**. Los conectores entre bloques se dibujan solos.

Un módulo tiene dos partes unidas por un `id`:

1. **Datos** en `data/site.yaml`, dentro de `timeline.blocks[].items`:

   ```yaml
   - id: maestria
     column: right        # left | center | right
     start: 2029          # año, o fecha "2029-03" / "2029-03-15"; sin start = "a futuro"
     end: present         # opcional: año de fin, o `present` → "2029–hoy"
     stage: 3             # color: usa --stage-3 de style.css
   ```

2. **Textos** en los dos YAML de `content/`, dentro de `timeline.items`:

   ```yaml
   maestria:
     title: "Maestría en Ingeniería Matemática"
     period: "Desde 2029"              # opcional: reemplaza el año calculado
     place: "UBA"                      # opcional
     desc: "Una línea de descripción." # opcional
   ```

Para agregar un **bloque** nuevo, sumá un elemento a `timeline.blocks` en
`data/site.yaml` (con su `id` y sus `items`) y su título en `timeline.blocks` de
cada YAML de `content/`. No hay que tocar HTML ni CSS. Detalles:

- **Conectores.** Cada módulo se une al módulo de su misma columna en el bloque de
  arriba; si esa columna está vacía, se une al de la columna central. Para elegir
  otro, agregá `from: <id>` con el id de un módulo del bloque de arriba.
- **Una tarjeta por columna** en cada bloque; el build avisa si repetís columna.
- **Lo que todavía no empezó** (sin `start`, o con `start` en el futuro) se dibuja
  gris y punteado, con el nodo hueco. Cuando llega la fecha, la tarjeta y su
  conector pasan a sólidos solos: `build.py` lo calcula con la fecha del build y
  `script.js` lo recalcula con la fecha de quien visita.
- **En celulares y tablets** (hasta 60rem) los bloques se apilan en una sola
  columna, sin conectores, y las tarjetas siguen el orden en que están escritas en
  `data/site.yaml`; por eso conviene escribirlas en orden cronológico.
- `start_label` (en `data/site.yaml`) reemplaza el año de inicio por un texto igual
  en los dos idiomas; `period` (en `content/`) reemplaza el período entero y se
  traduce (así está la ayudantía: "Verano 2027" / "Jan–Feb 2027").

### Ideas

Igual que el timeline, cada idea tiene datos y textos unidos por un `id`:

1. En `data/site.yaml`, lista `ideas`:

   ```yaml
   - id: vuelos
     status: dev                              # idea | dev | live | paused
     url: "https://github.com/usuario/repo"   # opcional
   ```

2. En `content/es.yaml` y `content/en.yaml`, dentro de `ideas.items`:

   ```yaml
   vuelos:
     title: "Monitor de vuelos baratos"
     desc: "Qué hace, en una o dos oraciones."
   ```

Los tres archivos traen dos ideas de ejemplo comentadas: descomentalas para ver la
grilla con varias tarjetas. Los nombres visibles de los estados se traducen en
`ideas.status` y sus colores están en la paleta (`--status-*`).

## Cambiar la paleta

Todos los colores del sitio están en **un solo bloque** `:root`, la sección
"2. PALETA" al principio de `static/style.css`. El resto del CSS solo usa
`var(--...)`, así que cambiar un valor ahí lo cambia en todos lados.

- `--color-*`: fondos, texto, bordes, acento, foco.
- `--stage-1` … `--stage-5` y `--stage-future`: colores de las etapas del timeline.
  El `stage: 3` de un módulo usa `--stage-3`. Para sumar una etapa, agregá
  `--stage-6: #...;` y usá `stage: 6`.
- `--timeline-line` y `--timeline-track`: conectores del timeline ya recorridos y
  todavía no recorridos.
- `--status-*`: texto y fondo de las etiquetas de estado de las ideas.

Si cambiás colores de texto, revisá que el contraste contra su fondo siga siendo de
al menos 4,5:1 (por ejemplo con <https://webaim.org/resources/contrastchecker/>).

Única excepción: `static/assets/img/favicon.svg` es una imagen aparte y tiene sus
dos colores escritos adentro. Si cambiás el color de acento, actualizalo ahí también.

## Cambiar las fuentes

Sección "1. FUENTES" al principio de `static/style.css`. Hay tres combinaciones
(títulos + texto + monoespaciada); cada una es un bloque con su `@import` y sus
tres variables:

| Opción | Títulos | Texto | Monoespaciada |
| --- | --- | --- | --- |
| A (activa) | Source Serif 4 | Source Sans 3 | Source Code Pro |
| B | Newsreader | Public Sans | JetBrains Mono |
| C | Archivo | Libre Franklin | Chivo Mono |

Para cambiar: comentá el bloque activo (envolvelo en `/* ... */`) y quitale el
`/* ... */` al que quieras usar. No hay que tocar nada más. Todas son de licencia
libre (SIL Open Font License) y se cargan desde Google Fonts; si la hoja de fuentes
no carga, el sitio usa las fuentes de respaldo del sistema.

## Foto y CVs

| Archivo | Dónde va | Notas |
| --- | --- | --- |
| Foto | `static/assets/img/foto.jpg` | Vertical, proporción 3:4 (ideal 600 × 800 px o más, menos de ~200 KB). Si no es exactamente 3:4 se recorta sola, priorizando la parte de arriba. |
| CV en español | `static/assets/cv/CV_Elias_Rubil_ES.pdf` | Lo abre el botón "Descargar CV" de la página en español. |
| CV en inglés | `static/assets/cv/CV_Elias_Rubil_EN.pdf` | Lo abre el botón "Download CV" de la página en inglés. |

Los nombres tienen que ser exactamente esos (GitHub Pages distingue mayúsculas).
Mientras no exista `foto.jpg`, el build muestra una silueta neutra y avisa en la
terminal; lo mismo si falta algún PDF.

Cuando subas los dos PDFs, borrá la línea `CV_Elias_Rubil_...` de las exclusiones en
`ci/lychee.toml` para que el chequeo de links también los cubra.

## Activar el widget a futuro

La sección para el visualizador interactivo de álgebra lineal (autovectores/SVD)
ya está reservada pero no se genera. Para activarla:

1. En `data/site.yaml`, poné `flags.show_widget: true`. Aparecen la sección y su
   link en la navegación.
2. Completá `widget.heading` y `widget.intro` en los dos YAML de `content/`.
3. El contenedor vacío es `<div class="widget" id="widget-root">` (en
   `templates/index.html.j2`, sección 5). El widget todavía **no está
   implementado**: cuando lo escribas, montalo en `#widget-root` desde un archivo
   propio (por ejemplo `static/widget.js`) y agregá su `<script ... defer>` dentro
   del `{% if flags.show_widget %}` de la plantilla. Sus colores también deberían
   salir de las variables de la paleta.

## Idiomas

- El switch `ES | EN` lleva a la página equivalente y conserva la sección que
  estabas viendo (`/en/#ideas`).
- La elección se guarda en `localStorage`. La única redirección automática es en la
  raíz: si alguien eligió inglés antes y entra a `/` desde afuera del sitio, pasa a
  `/en/`. La página en inglés nunca redirige y los clics dentro del sitio tampoco,
  así que no puede haber un bucle.
- Para probar la redirección desde cero: en la consola del navegador,
  `localStorage.removeItem('lang')`.

## Publicar en GitHub Pages con Actions

1. Creá en GitHub un repositorio público llamado **`<tu-usuario>.github.io`**.
2. Completá `site.base_url` en `data/site.yaml` con `https://<tu-usuario>.github.io`
   (sin barra final). Mientras tenga un `[[TODO]]`, el sitio funciona igual pero sin
   URLs absolutas en `canonical`, `hreflang` y Open Graph.
3. Subí el contenido de esta carpeta a la rama `main`:

   ```bash
   git init -b main
   ```

   ```bash
   git add .
   ```

   ```bash
   git commit -m "Primera versión del sitio"
   ```

   ```bash
   git remote add origin https://github.com/<tu-usuario>/<tu-usuario>.github.io.git
   ```

   ```bash
   git push -u origin main
   ```

4. En el repo: **Settings → Pages → Build and deployment → Source: "GitHub Actions"**.
   (Si lo configurás después del primer push, relanzá el workflow desde la pestaña
   **Actions → Build y deploy → Run workflow**.)
5. Cada push a `main` corre `.github/workflows/deploy.yml`:

   | Paso | Qué hace | ¿Bloquea el deploy? |
   | --- | --- | --- |
   | Build | Instala Python y corre `build.py` | Sí |
   | HTML | Valida `dist/**/*.html` con html-validate | Sí |
   | Links | Busca links rotos con lychee | Sí |
   | Lighthouse | Audita las dos páginas | No (solo informa) |
   | Deploy | Publica `dist/` en GitHub Pages | — |

   El avance se ve en la pestaña **Actions**. Los reportes de Lighthouse quedan como
   artefacto `lighthouse` de cada ejecución.

### Exclusiones del chequeo de links

Están en `ci/lychee.toml`, en la lista `exclude` (una expresión regular por línea,
con un comentario que explica cada una). Hoy se excluyen los `[[TODO]]`, los dos PDFs
del CV, la URL del propio sitio y LinkedIn (rechaza robots aunque el perfil exista).

### Correr los chequeos en tu máquina (opcional)

Con Node 24 (o 22.22+) instalado, después de `python build.py`:

```bash
npx --yes html-validate@11 --config ci/htmlvalidate.json "dist/**/*.html"
```

```bash
npx --yes @lhci/cli@0.16 autorun --config=ci/lighthouserc.json
```

Con [lychee](https://lychee.cli.rs/) instalado:

```bash
lychee --config ci/lychee.toml 'dist/**/*.html'
```

## Notas técnicas

- **Sin frameworks ni librerías JS.** `script.js` hace cuatro cosas: arma el link de
  email, maneja el switch de idioma, recalcula qué módulos del timeline ya empezaron y actualiza el
  año del ©. Sin JavaScript la página se lee completa.
- **Accesibilidad.** El timeline es una lista ordenada (`<ol>`) de bloques, cada uno
  con su título y su propia lista de módulos; los nodos y los conectores son
  decoración (CSS y `<span>` con `aria-hidden`). Hay link para
  saltar al contenido y foco visible con teclado.
- **Única dependencia externa:** la hoja de fuentes de Google Fonts.
- **Validación de HTML.** `ci/htmlvalidate.json` usa las reglas recomendadas de
  html-validate con una sola excepción, `no-inline-style`: el timeline pasa sus
  color de cada módulo al CSS con la variable `--stage` en el atributo `style`.
