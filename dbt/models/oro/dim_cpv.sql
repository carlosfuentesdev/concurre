select
    c.codigo,
    c.nivel::integer as nivel,
    c.nombre,
    left(c.codigo, 2) as division,
    d.nombre as division_nombre
from {{ ref('cpv') }} as c
inner join {{ ref('cpv') }} as d on d.codigo = left(c.codigo, 2)
