-- Lo que hoy admite ofertas: textos y plazo de la versión vigente, variables de la publicación.
select
    v.lote_id, e.expediente_id, v.lote, e.fuente, e.expediente,
    coalesce(e.titulo, 'Sin título') as titulo, l.nombre as nombre_lote, e.enlace,
    o.nombre as organo, o.jerarquia as organo_jerarquia,
    v.cpv, v.cpv2, v.nuts, coalesce(l.presupuesto, v.presupuesto) as presupuesto,
    e.presupuesto as presupuesto_expediente, e.n_lotes, e.procedimiento, e.tipo,
    e.fin_presentacion, v.publicado
from {{ ref('fct_lote_variables') }} as v
inner join {{ ref('dim_expediente') }} as e on e.expediente_id = v.expediente_id and e.vigente
left join {{ ref('plata_lotes') }} as l
    on l.expediente_id = e.expediente_id and l.n_version = e.n_version and l.lote = v.lote
left join {{ ref('dim_organo') }} as o on o.organo_id = e.organo_id and o.vigente
where e.estado = 'PUB' and e.retirado is null and e.fin_presentacion > now() and v.poca is null
