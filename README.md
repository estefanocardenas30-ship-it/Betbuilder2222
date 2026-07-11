# Betbuilder2222

Sistema personal de estadisticas de futbol y comparacion de **cuotas
justas** (calculadas con un modelo Dixon-Coles) contra **cuotas de
mercado** (que ingresas manualmente, ej. Betano), para:

1. Liga de Primera de Chile
2. Premier League (Fase 2)
3. CONMEBOL Copa Libertadores (Fase 2)
4. Copa Mundial de la FIFA 2026

Uso personal, un solo usuario, costo $0 (Vercel + Neon/Supabase + GitHub
Actions, todos en su plan gratuito).

Ninguna cuota calculada garantiza resultados: es una estimacion
probabilistica basada en datos historicos, no una certeza. Las apuestas
deportivas implican riesgo financiero real.

## Arquitectura

Ver [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) para el diagrama
completo y [`docs/ERD.md`](docs/ERD.md) para el modelo de datos. Resumen:

- **`data-sync/`** — script Python, corre como cron en GitHub Actions.
  Conecta a la API publica de Sofascore, resuelve entidades (equipos con
  nombres distintos entre fuentes), escribe en Postgres, y recalibra el
  modelo Dixon-Coles (`engine/`) tras cada corrida exitosa.
- **`engine/`** — el modelo Dixon-Coles (1997) en Python: ataque/defensa
  por equipo, ventaja de local, correccion de correlacion para
  marcadores bajos, decaimiento temporal. Con tests unitarios.
- **`db/schema.sql`** — DDL para Postgres (Neon o Supabase, free tier).
- **`web/`** — dashboard Next.js + TypeScript + Tailwind, desplegado en
  Vercel. Sus API routes solo leen de la DB y calculan EV bajo demanda;
  nunca llaman a Sofascore ni corren la calibracion del modelo.

No hay backend 24/7 ni Redis: Postgres es la unica pieza de estado
compartido, suficiente para el volumen de un solo usuario.

## Fases de desarrollo

- **Fase 1 (implementada en este repo)** — Chile Primera Division +
  Mundial 2026. Esquema de DB completo. Dixon-Coles basico (1X2,
  Over/Under, BTTS). Dashboard con navegacion liga -> equipo -> partido,
  input manual de cuota y EV como porcentaje crudo.
- **Fase 2** — Premier League + Libertadores (basta con activar
  `active_phase1=True` en `data-sync/config.py` o correr el sync con
  `--all-phases`). Vista de jugador, hándicap asiatico, calculadora de
  Kelly, exportacion a Excel, panel de calibracion (Brier score).
- **Fase 3** — ventaja de local por equipo, ajuste por bajas clave,
  modelo ensemble (Elo), combinadas correlacionadas (ya implementado el
  calculo base en `engine.dixon_coles.DixonColesModel.combo_probability`,
  falta la UI), backtesting, modo pre-partido rapido, H2H.

## Guia de despliegue

### 1. Base de datos (Neon o Supabase, plan gratuito)

1. Crea un proyecto nuevo en [neon.tech](https://neon.tech) o
   [supabase.com](https://supabase.com) y copia el `DATABASE_URL`
   (formato `postgresql://user:pass@host/db?sslmode=require`).
2. Ejecuta el schema:
   ```bash
   psql "$DATABASE_URL" -f db/schema.sql
   ```

### 2. Job de datos (GitHub Actions)

1. En el repo de GitHub, ve a Settings -> Secrets and variables ->
   Actions, y agrega el secret `DATABASE_URL`.
2. El workflow `.github/workflows/data-sync.yml` ya esta configurado
   para correr cada 6 horas (`cron: "0 */6 * * *"`) y tambien puede
   dispararse manualmente desde la pestaña Actions (`workflow_dispatch`),
   incluyendo un checkbox para incluir las ligas de Fase 2.
3. Antes del primer run automatico, corre localmente para validar:
   ```bash
   cd data-sync
   pip install -r requirements.txt
   pip install -r ../engine/requirements.txt
   DATABASE_URL="postgresql://..." python sync.py --leagues chile-primera
   ```

### 3. Dashboard (Vercel)

1. Importa el repo en [vercel.com](https://vercel.com), con **Root
   Directory = `web`**.
2. Agrega la variable de entorno `DATABASE_URL` en Project Settings ->
   Environment Variables (mismo valor que en GitHub Actions).
3. Deploy. Vercel detecta Next.js automaticamente
   (`npm install && npm run build`).

### Desarrollo local del dashboard

```bash
cd web
cp .env.local.example .env.local   # y completa DATABASE_URL
npm install
npm run dev
```

## Tests

```bash
# Motor Dixon-Coles
pip install -r engine/requirements.txt
pytest engine/tests/ -v

# Dashboard
cd web && npm install && npx tsc --noEmit && npm run build
```

## Notas y limitaciones conocidas de la Fase 1

- Los IDs de torneo/temporada de Sofascore en `data-sync/config.py` deben
  confirmarse/actualizarse por temporada; Sofascore no garantiza
  estabilidad de su esquema. `sync.py` valida la forma de la respuesta
  (`validation.py`) y registra fallos en `sync_runs` en vez de operar
  silenciosamente con datos corruptos.
- Un equipo solo aparece en el selector de una liga una vez que tiene al
  menos un partido sincronizado en `matches` (no hay una tabla separada
  `league_teams`); esto es normal una vez que `fetch_matches` trae el
  calendario completo de la temporada.
- La recalibracion del modelo requiere un minimo de 20 partidos
  finalizados por competencia (`MIN_MATCHES_TO_CALIBRATE` en
  `data-sync/sync.py`); por debajo de eso se omite esa corrida y se
  mantienen los ultimos parametros calibrados.
- `next@14.2.35` en `web/package.json` resuelve la vulnerabilidad critica
  conocida de versiones anteriores; quedan advisories menores en Next.js
  (SSRF por upgrade de WebSocket, bypass de middleware con i18n) que solo
  se resuelven en la rama mayor 16.x — no se aplico ese salto de version
  mayor sin poder probarlo a fondo, y ninguna de esas superficies
  (middleware, i18n, websockets) se usa en esta app.
- Verifica siempre el `robots.txt` y los Terminos de Servicio vigentes de
  Sofascore antes de operar el cron en tu propia cuenta (ver
  `docs/ARCHITECTURE.md`, seccion "Rate limiting y buenas practicas").
