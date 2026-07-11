# Arquitectura — Betbuilder2222

Sistema de estadísticas de fútbol y comparación de cuotas justas (Dixon-Coles)
vs cuotas de mercado (input manual), para uso personal, con costo $0.

## Diagrama de componentes

```
                      ┌─────────────────────────────┐
                      │   Sofascore (api.sofascore)  │
                      │   endpoints públicos v1       │
                      └───────────────┬──────────────┘
                                      │ HTTPS (rate-limited, retries)
                                      ▼
        ┌───────────────────────────────────────────────────┐
        │  GitHub Actions cron ("data-sync" job)             │
        │  runs: python -m data_sync.sync                    │
        │                                                     │
        │  data-sync/                                        │
        │   ├─ sources/sofascore_client.py  (fuente concreta)│
        │   ├─ data_access_layer.py         (interfaz DAL)   │
        │   ├─ entity_resolution.py         (alias+fuzzy)    │
        │   ├─ db.py                        (repositorio PG) │
        │   └─ sync.py                      (orquestador)    │
        │                                                     │
        │  engine/                                            │
        │   └─ dixon_coles.py  (se recalibra tras cada sync) │
        └───────────────────────┬─────────────────────────────┘
                                │ INSERT/UPDATE (psycopg2, batched)
                                ▼
        ┌───────────────────────────────────────────────────┐
        │   Postgres (Neon / Supabase, free tier)            │
        │   leagues, teams, team_aliases, players,           │
        │   player_aliases, matches, match_stats,            │
        │   player_season_stats, model_params_history,       │
        │   manual_odds_log, sync_runs                       │
        └───────────────────────┬─────────────────────────────┘
                                │ read-only SQL (pooled connection)
                                ▼
        ┌───────────────────────────────────────────────────┐
        │   Next.js app (Vercel, free tier)                  │
        │   web/                                             │
        │    ├─ app/(dashboard)/...   páginas (RSC)          │
        │    ├─ app/api/...           API routes (solo GET  │
        │    │                        + POST /odds que solo  │
        │    │                        escribe manual_odds_log)│
        │    └─ lib/ev.ts             cálculo EV en el edge   │
        └─────────────────────────────────────────────────────┘
```

## Por qué esta separación

- **Vercel es serverless**: no hay proceso persistente para un scheduler
  (APScheduler/Celery). Cualquier función que corre ahí tiene timeout corto
  (10s en el plan free) y no debe hacer scraping ni optimización numérica
  pesada (Dixon-Coles vía `scipy.optimize.minimize` puede tardar segundos).
- **GitHub Actions cron** sí soporta procesos de minutos de duración,
  corre en un runner Linux con Python disponible, y en repos públicos
  el cron es gratuito e ilimitado (en privados, 2000 min/mes gratis).
- **Postgres como única pieza de estado compartido**: no se necesita Redis
  porque el volumen (3-4 competiciones, cientos de partidos) es minúsculo
  y de un solo usuario — no hay necesidad de cache distribuido ni colas.
  El propio Postgres actúa como caché: el dashboard nunca llama a
  Sofascore directamente.

## Flujo de una corrida de `data-sync`

1. Se registra un `sync_runs` con `status=running`.
2. Para cada competencia activa (Chile Primera División, Mundial 2026,
   luego Premier League y Libertadores en fases 2):
   a. Se listan partidos próximos/recientes vía `SofascoreClient`.
   b. Se resuelven entidades (equipo/jugador) contra `team_aliases` /
      `player_aliases`; si no hay match >90% fuzzy, se crea un registro
      pendiente de revisión manual (`team_aliases.confirmed=false`) en vez
      de insertar un equipo duplicado silenciosamente.
   c. Se upsertan `matches` y `match_stats`.
   d. Se corren validaciones de integridad (`data_sync/validation.py`)
      antes de aceptar los datos como fuente para recalibrar el modelo.
3. Si las validaciones pasan, se invoca `engine.dixon_coles.fit(...)` por
   liga/competencia, con time-decay `xi`, y se guarda un snapshot en
   `model_params_history`.
4. Se cierra el `sync_runs` con métricas (registros nuevos/actualizados,
   duración, errores). Si falla, se deja el run anterior de
   `model_params_history` intacto (nunca se sirve un modelo a medio
   calibrar).

## Rate limiting y buenas prácticas con Sofascore

- No hay una API pública oficial ni documentación de ToS que autorice
  explícitamente el consumo automatizado de `api.sofascore.com`; el sitio
  expone estos endpoints para su propio frontend. Antes de operar este
  proyecto en tu cuenta:
  - Revisa `https://www.sofascore.com/robots.txt` y los Términos de
    Servicio vigentes; si prohíben scraping/automatización, este conector
    debe reemplazarse por una fuente con licencia (API-Football, etc.).
  - El cliente implementado (`sources/sofascore_client.py`) es
    deliberadamente conservador: 1 request/seg máximo (configurable),
    backoff exponencial en 429/5xx, User-Agent identificable, y nunca usa
    credenciales ni intenta eludir protecciones (Cloudflare, captchas).
  - Todo el tráfico es de **lectura** de endpoints públicos (sin login).
- Este proyecto es de uso personal y no comercial; aun así, el riesgo de
  bloqueo de IP existe y el `DataAccessLayer` está diseñado para que
  cambiar de fuente (FBref, Understat, API-Football) no requiera tocar
  `engine/` ni `web/`.

## Fases

Ver `README.md` sección "Roadmap" — Fase 1 (MVP: Chile + Mundial 2026),
Fase 2 (+ Premier League + Libertadores, BTTS, Kelly, alias), Fase 3
(ensemble Elo, ventaja de local por equipo, combinadas correlacionadas,
backtesting).
