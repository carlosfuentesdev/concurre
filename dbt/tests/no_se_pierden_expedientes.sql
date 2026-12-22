-- Todo expediente de bronce llega a oro, y ninguno aparece de la nada.
(select distinct fuente || '-' || id as e from {{ source('bronce', 'versiones') }}
 except select expediente_id from {{ ref('dim_expediente') }})
union all
(select expediente_id from {{ ref('dim_expediente') }}
 except select distinct fuente || '-' || id from {{ source('bronce', 'versiones') }})
