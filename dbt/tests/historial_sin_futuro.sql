-- Recalcula a lo bruto el historial del órgano para una muestra y lo compara con el acumulado.
with muestra as (
    select lote_id, organo_id, mes_publicacion, coalesce(n_organo, 0) as n, coalesce(poca_organo, 0) as poca
    from {{ ref('fct_lote_variables') }}
    order by md5(lote_id) limit 500
)
select m.lote_id
from muestra as m
left join {{ ref('lotes_conocidos') }} as c
    on c.organo_id = m.organo_id and c.conocido < m.mes_publicacion::timestamptz
group by m.lote_id, m.n, m.poca
having abs(m.n - coalesce(sum(c.peso), 0)) > 1e-6 or abs(m.poca - coalesce(sum(c.peso * c.poca), 0)) > 1e-6
