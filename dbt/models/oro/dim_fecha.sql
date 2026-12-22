select
    d::date as fecha, year(d)::integer as anio, month(d)::integer as mes, strftime(d, '%Y-%m') as anio_mes,
    quarter(d)::integer as trimestre, isodow(d)::integer as dia_semana
from generate_series(date '2010-01-01', date '2035-12-31', interval 1 day) as t(d)
