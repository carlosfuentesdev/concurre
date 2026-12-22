{# Nombre comparable: sin tildes, signos ni mayúsculas. #}
{% macro normal(c) %}trim(regexp_replace(lower(strip_accents({{ c }})), '[^a-z0-9]+', ' ', 'g')){% endmacro %}
