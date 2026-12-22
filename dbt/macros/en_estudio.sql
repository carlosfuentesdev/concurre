{#
  Los concursos que estudia el proyecto: suministros, servicios y obras a los que puede presentarse
  cualquiera. Fuera los negociados sin publicidad, los menores, los derivados de un acuerdo previo y lo que
  no es una compra (ventas y alquileres de bienes públicos, concesiones): casi siempre tienen poca
  competencia y darían aciertos fáciles que no sirven a quien busca contratos.
#}
{% macro en_estudio(v) %}(
    {{ v }}.tipo in ('1', '2', '3')
    and {{ v }}.procedimiento in ('1', '2', '4', '5', '8', '9', '10', '13', '14', '100', '999')
    and coalesce({{ v }}.sistema, '0') not in ('3', '4')
){% endmacro %}
