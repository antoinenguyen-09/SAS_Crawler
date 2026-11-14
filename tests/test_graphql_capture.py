"""capture.graphql_op_key — giữ danh tính operation GraphQL (bench Saleor/lsFusion)."""
import json
from apidiscovery.capture import graphql_op_key


def test_keeps_operation_name_from_body():
    body = json.dumps({"operationName": "CheckoutCreate",
                       "query": "mutation CheckoutCreate($x:ID){ ... }"})
    assert graphql_op_key("http://h/graphql/", body) == "http://h/graphql/#mutation.CheckoutCreate"


def test_infers_kind_and_name_from_query_when_no_opname():
    body = json.dumps({"query": "query ProductList { products { id } }"})
    assert graphql_op_key("http://h/graphql", body) == "http://h/graphql#query.ProductList"


def test_batched_takes_first():
    body = json.dumps([{"query": "mutation A { a }"}, {"query": "mutation B { b }"}])
    assert graphql_op_key("http://h/graphql", body).endswith("#mutation.A")


def test_non_graphql_url_unchanged():
    assert graphql_op_key("http://h/api/users", '{"query":"mutation X{}"}') == "http://h/api/users"


def test_no_body_unchanged():
    assert graphql_op_key("http://h/graphql", None) == "http://h/graphql"
