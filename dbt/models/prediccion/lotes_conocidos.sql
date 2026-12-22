-- Desenlaces útiles para aprender, con la fecha en que se hicieron públicos.
with primera_noticia as (
    select r.expediente_id, r.lote, min(v.actualizado) as conocido
    from {{ ref('plata_resultados') }} as r
    inner join {{ ref('plata_versiones') }} as v using (expediente_id, n_version)
    where r.ofertas is not null
    group by all
)
select
    a.lote_id, a.expediente_id, a.lote, a.organo_id,
    a.cpv_division as cpv2, left(a.cpv, 4) as cpv4,
    a.poca_competencia::integer as poca,
    least(a.ofertas, 20)::double as ofertas_acotadas,
    a.adjudicatario_nif,
    p.conocido,
    date_trunc('month', p.conocido)::date as mes_conocido,
    -- Un expediente con cien lotes no debe pesar cien veces más que uno con uno.
    1.0 / count(*) over (partition by a.expediente_id) as peso
from {{ ref('fct_adjudicacion') }} as a
inner join primera_noticia as p using (expediente_id, lote)
where a.abierto_a_todos and a.poca_competencia is not null and not a.aviso_ofertas_inverosimiles
