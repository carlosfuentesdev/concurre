with pasos as (
    select
        expediente_id, n_version, valido_desde as momento, estado,
        lag(estado) over w as estado_anterior,
        lag(valido_desde) over w as momento_anterior
    from {{ ref('dim_expediente') }}
    window w as (partition by expediente_id order by n_version)
),
orden(estado, puesto) as (values ('PRE', 1), ('PUB', 2), ('EV', 3), ('ADJ', 4), ('RES', 5), ('ANUL', 6))
select
    p.expediente_id || '-' || p.n_version as cambio_id,
    p.expediente_id, p.momento, p.estado_anterior, p.estado,
    date_diff('second', p.momento_anterior, p.momento) / 86400.0 as dias_en_anterior,
    b.puesto < a.puesto as retrocede
from pasos as p
inner join orden as a on a.estado = p.estado_anterior
inner join orden as b on b.estado = p.estado
where p.estado is distinct from p.estado_anterior
