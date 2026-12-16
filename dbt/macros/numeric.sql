{#- Sums that do not depend on the order in which parallel threads add (D-034): the
    values are added as exact decimals and returned as DOUBLE. `where` is an optional
    aggregate filter. -#}
{% macro dsum(expr, where=none, scale=9) -%}
cast(sum(cast({{ expr }} as decimal(38, {{ scale }}))){% if where %} filter (where {{ where }}){% endif %} as double)
{%- endmacro %}

{% macro davg(expr, scale=9) -%}
cast(avg(cast({{ expr }} as decimal(38, {{ scale }}))) as double)
{%- endmacro %}
