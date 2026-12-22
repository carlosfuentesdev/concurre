# Concurre

**Qué concursos públicos merece la pena preparar en España, según la competencia que cabe esperar.**

[Abrir la web](https://carlosfuentesdev.github.io/concurre/) · [Memoria técnica (PDF)](docs/memoria/memoria.pdf) · [Decisiones](docs/decisiones/README.md)

Preparar una oferta pública lleva días y una pyme no puede ir a todas. Muchos concursos acaban desiertos o con una sola
oferta. Concurre lee cada día los anuncios de la Plataforma de Contratación del Sector Público y ordena los concursos
abiertos por la probabilidad de que haya poca competencia. También enseña cuánto acierta y dónde falla.

Es un caso propio con datos públicos reales, no el encargo de un cliente. Habla de competencia, no de irregularidades:
que solo se presente una empresa no significa que haya nada raro.

## Resultado

En 35 meses que el modelo no había visto, de los lotes que puso en el 10 % de arriba acabaron con poca competencia:

| Modelo | Línea base | Al azar |
|---:|---:|---:|
| **71,5 %** | 59,8 % | 38,9 % |

La mejora sobre la línea base está entre 10,5 y 12,9 puntos con un 95 % de confianza. Son 499.921 lotes, evaluados mes a
mes el 22 de diciembre de 2026. La [memoria](docs/memoria/memoria.pdf) explica cómo se midió y qué no funciona, y [la web](https://carlosfuentesdev.github.io/concurre/#/acierta)
enseña siempre la evaluación vigente.

## Cómo funciona

```mermaid
flowchart LR
  H[Hacienda<br>ZIP mensual Atom/CODICE] --> L[Lector y filtro<br>de datos personales]
  L -->|cumple| B[(Bronce<br>Delta Lake)]
  L -->|no cumple| Q[(Cuarentena)]
  B --> P[Plata y oro<br>dbt + DuckDB]
  T[TED<br>diario europeo] --> P
  P --> M[LightGBM<br>frente a línea base]
  P --> W[Web estática<br>GitHub Pages]
  M --> W
  M --> C[(Registro<br>a ciegas)]
```

Dagster define el grafo y GitHub Actions lo ejecuta cada mañana. PySpark consolida la [carga histórica](docs/historico.md) y se
compara con DuckDB. No hay ningún servidor encendido.

| Pieza | Dónde |
|---|---|
| Lector de Atom/CODICE, contrato de entrada y cuarentena | [`codice.py`](src/concurre/codice.py) |
| Filtro de datos personales | [`privacidad.py`](src/concurre/privacidad.py) |
| Tablas Delta e inserciones idempotentes | [`tablas.py`](src/concurre/tablas.py) |
| Modelos y pruebas de datos | [`dbt/`](dbt) |
| Línea base, modelo y evaluación por meses | [`modelo.py`](src/concurre/modelo.py) |
| Predicción diaria y registro a ciegas | [`prediccion.py`](src/concurre/prediccion.py) |
| Web | [`web/`](web) |
| Pasada diaria, carga histórica y publicación | [`.github/workflows/`](.github/workflows) |

## Ejecutarlo

Hace falta Python 3.12 o 3.13 y Node 24.

```bash
pip install -e ".[dev,proceso,modelo]"
pytest

python -m concurre cargar --mes 2026-11 --fuente agregadas   # unos 14 MB
python -m concurre transformar
python -m concurre demo --salida web/public/datos

cd web && npm ci && npm run dev
```

Con un solo mes hay pocos desenlaces de los que aprender: la web lo avisa en cada vista.

## Datos

Origen de los datos: Ministerio de Hacienda, [datos abiertos de la Plataforma de Contratación del Sector
Público](https://www.hacienda.gob.es/es-ES/GobiernoAbierto/Datos%20Abiertos/Paginas/licitaciones_plataforma_contratacion.aspx).
El contraste usa los anuncios de [TED](https://ted.europa.eu). Ni Hacienda ni la Unión Europea participan en este
proyecto ni lo respaldan. No se guardan datos de personas físicas.

El código tiene licencia [MIT](LICENSE).

Carlos Fuentes Navarro · [portfolio.thenapply.dev](https://portfolio.thenapply.dev)
