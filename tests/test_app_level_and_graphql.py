"""P1: app-level authz outcome (GraphQL 200+errors) + GraphQL ops from JS (bench Saleor)."""
from apidiscovery.httpkit import classify_app_level
from apidiscovery.extract import graphql_ops_from_js
from apidiscovery.models.observation import Outcome


def test_graphql_permission_denied_is_denied():
    body = {"data": None, "errors": [{"message": "To access this path, you need following "
            "permissions: MANAGE_PRODUCTS", "extensions": {"code": "PERMISSION_DENIED"}}]}
    assert classify_app_level(200, body) == Outcome.DENIED


def test_graphql_errors_not_authz_is_precond():
    body = {"data": None, "errors": [{"message": "Variable $id of required type ID! not provided"}]}
    assert classify_app_level(200, body) == Outcome.PRECOND_FAIL


def test_graphql_success_stays_2xx():
    assert classify_app_level(200, {"data": {"products": {"edges": []}}}) == Outcome.OK_2XX


def test_data_all_null_is_precond():
    assert classify_app_level(200, {"data": {"me": None}}) == Outcome.PRECOND_FAIL


def test_non_200_unchanged():
    assert classify_app_level(403, {"errors": [{"message": "x"}]}) == Outcome.DENIED
    assert classify_app_level(404, {}) == Outcome.NOT_FOUND


def test_graphql_ops_from_js():
    js = ('const q = gql`query ProductList { products { id } }`;'
          'mutation CheckoutCreate($input: CheckoutCreateInput!) { ok }'
          'subscription OnOrder { x }  // the word query in prose is ignored')
    ops = graphql_ops_from_js(js)
    assert ("query", "ProductList") in ops
    assert ("mutation", "CheckoutCreate") in ops
    assert ("subscription", "OnOrder") in ops


def test_graphql_ops_ignores_prose():
    # 'query the database' -> không theo sau '(' hay '{' -> bỏ.
    assert graphql_ops_from_js("you can query the database or mutation of state") == set()
