-- Cada versión acaba justo cuando empieza la siguiente, y solo una por expediente está vigente.
select expediente_id
from (
    select
        expediente_id, valido_hasta, vigente,
        lead(valido_desde) over (partition by expediente_id order by n_version) as siguiente
    from {{ ref('dim_expediente') }}
)
where valido_hasta is distinct from siguiente or vigente <> (siguiente is null)
