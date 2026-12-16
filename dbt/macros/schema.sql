{# Use the layer name as the schema (staging, core, marts, quality, vault), not dbt's
   default "<target>_<custom>". #}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ (custom_schema_name or target.schema) | trim }}
{%- endmacro %}
