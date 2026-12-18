{#-
    By default dbt prefixes custom schemas with the target schema
    (e.g. "main_staging"). This override uses the custom name as-is, so the
    warehouse has clean schemas: raw, staging, intermediate, marts, audit.
-#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
