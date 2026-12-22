select nuts, nivel::integer as nivel, nombre, nullif(comunidad_nuts, '') as comunidad_nuts,
    nullif(comunidad, '') as comunidad
from {{ ref('territorio') }}
