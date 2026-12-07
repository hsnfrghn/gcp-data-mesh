{#- dbt's default is "<target schema>_<custom schema>". We want the custom schema used VERBATIM,
    so each domain lands in the dataset Terraform created (orders_products / inventory_products). -#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
