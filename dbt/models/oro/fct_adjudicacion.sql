-- Un lote terminado, con el resultado de la última versión que lo informa.
with ultima as (
    select expediente_id, lote, max(n_version) as n_version
    from {{ ref('plata_resultados') }}
    group by all
),
lote as (
    select
        r.expediente_id, r.lote, r.n_version,
        -- 4 y 5: la Administración desiste o renuncia; no dice nada de la competencia.
        case
            when bool_or(r.resultado in ('1', '2', '8', '9', '10', '11')) then 'adjudicado'
            when bool_or(r.resultado in ('3', '6', '7')) then 'desierto'
            when bool_or(r.resultado in ('4', '5')) then 'desistido'
            else 'otro'
        end as desenlace,
        max(r.ofertas) as ofertas,
        max(r.ofertas_pyme) as ofertas_pyme,
        min(r.fecha_adjudicacion) as fecha_adjudicacion,
        count(distinct r.orden) filter (r.importe is not null)::integer as adjudicatarios,
        max(r.importe) as importe,
        any_value(r.adjudicatario_nif order by r.importe desc nulls last, r.orden) as adjudicatario_nif
    from {{ ref('plata_resultados') }} as r
    inner join ultima as u using (expediente_id, lote, n_version)
    group by all
)
select
    l.expediente_id || '|' || l.lote as lote_id,
    l.expediente_id, l.lote, v.fuente, v.organo_id, l.desenlace,
    v.actualizado as informado,
    v.procedimiento, v.sistema, v.tipo,
    coalesce(pl.cpv, v.cpv) as cpv,
    left(coalesce(pl.cpv, v.cpv), 2) as cpv_division,
    coalesce(pl.nuts, v.nuts) as nuts,
    -- Un expediente con lotes y sin presupuesto por lote no permite calcular la rebaja.
    case when v.n_lotes = 0 then v.presupuesto else pl.presupuesto end as presupuesto,
    l.ofertas::bigint as ofertas, l.ofertas_pyme::bigint as ofertas_pyme,
    l.adjudicatarios, l.adjudicatario_nif, l.importe,
    v.primera_publicacion as publicado,
    coalesce(l.fecha_adjudicacion, v.anuncio_adjudicacion) as adjudicado,
    -- Abierto a cualquiera: fuera los negociados sin publicidad y los derivados de un acuerdo previo.
    v.procedimiento in ('1', '2', '4', '5', '8', '9', '10', '13', '14', '100', '999')
        and coalesce(v.sistema, '0') not in ('3', '4') as abierto_a_todos,
    case
        when l.desenlace = 'desierto' then true
        when l.desenlace = 'adjudicado' and l.ofertas >= 1 then l.ofertas = 1
    end as poca_competencia,
    l.desenlace = 'adjudicado' and coalesce(l.ofertas, 0) = 0 as aviso_sin_ofertas,
    coalesce(l.ofertas > 500, false) as aviso_ofertas_inverosimiles,
    coalesce(l.importe <= 1, false) as aviso_importe_simbolico,
    coalesce(
        l.importe > 1.0 * case when v.n_lotes = 0 then v.presupuesto else pl.presupuesto end * 1.001
        and case when v.n_lotes = 0 then v.presupuesto else pl.presupuesto end > 1, false
    ) as aviso_sobre_presupuesto,
    coalesce(coalesce(l.fecha_adjudicacion, v.anuncio_adjudicacion) < v.primera_publicacion, false)
        as aviso_fechas_imposibles
from lote as l
inner join {{ ref('plata_versiones') }} as v using (expediente_id, n_version)
left join {{ ref('plata_lotes') }} as pl using (expediente_id, n_version, lote)
