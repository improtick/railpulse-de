{#- dbt 1.8+ only lets the root project override built-in materializations: this hands
    the test materialization to Elementary, which stores every test result for history,
    trends and alerts (schema "elementary"). -#}
{% materialization test, default %}
    {{ return(elementary.materialization_test_default()) }}
{% endmaterialization %}
