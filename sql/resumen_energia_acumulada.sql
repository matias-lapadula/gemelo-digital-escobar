-- Vista resumen_energia_acumulada (Módulo 6, 14/10/2026)
--
-- Qué hace: suma en Supabase la energía de todas las rondas con luces
-- encendidas, con una sola fila por zona y ronda (la última guardada, por
-- calculado_en), y devuelve UNA fila. Es lo mismo que hace en Python
-- dashboard.estado.energia() con las filas que tienen columna "ronda", pero
-- sin mandar al dashboard decenas de miles de filas cada 10 minutos.
--
-- Las filas anteriores a la columna "ronda" (ronda vacía) no entran acá: el
-- dashboard las sigue calculando en Python, con la reconstrucción de rondas.
--
-- security_invoker = on: la vista se consulta con los permisos de quien la
-- llama, así que respeta RLS (la clave publishable solo puede leer).
--
-- Se corre una sola vez en el SQL Editor de Supabase.

create or replace view public.resumen_energia_acumulada
with (security_invoker = on) as
select
    count(*)::bigint                          as filas,
    coalesce(sum(u.potencia_nominal_kw), 0)   as nominal_kw_suma,
    coalesce(sum(u.potencia_estimada_kw), 0)  as estimada_kw_suma,
    -- Primera fila con luces encendidas de TODO el historial (con y sin
    -- columna ronda, antes de descartar duplicados): es el "desde dd/mm".
    (select min(d.calculado_en)
       from public.decisiones_control d
      where d.luces_encendidas)              as desde
from (
    select distinct on (zona_id, ronda)
           zona_id, ronda, calculado_en, potencia_nominal_kw, potencia_estimada_kw
      from public.decisiones_control
     where luces_encendidas
       and ronda is not null
     order by zona_id, ronda, calculado_en desc
) as u;

grant select on public.resumen_energia_acumulada to anon, authenticated;
