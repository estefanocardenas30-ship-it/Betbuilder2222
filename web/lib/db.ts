import { Pool, types } from "pg";

// node-postgres devuelve NUMERIC (OID 1700) como string por defecto, para no
// perder precision en valores arbitrarios. Aqui todos los NUMERIC son
// parametros del modelo o cuotas/probabilidades que se usan en aritmetica de
// punto flotante (Math.exp, sumas, EV), asi que se registran como float —
// de lo contrario `-0.37 + '0.55'` hace concatenacion de strings en vez de
// suma y arruina silenciosamente el calculo (produce NaN -> null en JSON).
types.setTypeParser(1700, (value: string) => parseFloat(value));

// Pool singleton: en Next.js dev mode los modulos se recargan, por eso se
// cachea en globalThis para no abrir una conexion nueva por cada hot-reload.
declare global {
  // eslint-disable-next-line no-var
  var __pgPool: Pool | undefined;
}

function createPool(): Pool {
  const connectionString = process.env.DATABASE_URL;
  if (!connectionString) {
    throw new Error("DATABASE_URL no esta configurado (ver web/.env.local.example)");
  }
  return new Pool({
    connectionString,
    ssl: connectionString.includes("localhost") ? false : { rejectUnauthorized: false },
    max: 3, // el dashboard es de un solo usuario, no necesita un pool grande
  });
}

export function getPool(): Pool {
  if (!global.__pgPool) {
    global.__pgPool = createPool();
  }
  return global.__pgPool;
}

export async function query<T = unknown>(text: string, params: unknown[] = []): Promise<T[]> {
  const pool = getPool();
  const result = await pool.query(text, params);
  return result.rows as T[];
}
