{#
  Historial de una clave (órgano, sector…) tal y como se conocía al empezar cada mes.
  Un desenlace cuenta desde el mes siguiente a aquel en que se hizo público: así ninguna variable usa
  información posterior al concurso que describe. Lo comprueba tests/historial_sin_futuro.sql.
#}
{% macro historial(claves) %}
select
    {{ claves | join(', ') }}, mes_conocido,
    sum(sum(peso)) over w as n,
    sum(sum(peso * poca)) over w as poca,
    sum(sum(peso * ofertas_acotadas)) over w as ofertas
from {{ ref('lotes_conocidos') }}
group by {{ claves | join(', ') }}, mes_conocido
window w as (partition by {{ claves | join(', ') }} order by mes_conocido rows unbounded preceding)
{% endmacro %}

{% macro cruce_historial(alias, claves) %}
asof left join {{ alias }}
    on {% for c in claves %}u.{{ c }} = {{ alias }}.{{ c }} and {% endfor %}{{ alias }}.mes_conocido < u.mes_publicacion
{% endmacro %}
