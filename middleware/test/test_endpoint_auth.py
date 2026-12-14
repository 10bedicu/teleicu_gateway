import base64
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from authlib.jose import JsonWebKey
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework.test import APIClient
from rest_framework.views import APIView

from common.utils import generate_encoded_jwks
from middleware.utils import generate_jwt

CARE_API = "http://care.test"
CARE_JWKS_URL = f"{CARE_API}/api/gateway_device/jwks.json/"


def _new_jwks():
    return JsonWebKey.import_key_set(
        json.loads(base64.b64decode(generate_encoded_jwks()))
    )


# Stands in for CARE's signing key; the gateway fetches its public half.
CARE_JWKS = _new_jwks()
# Any other key: tokens signed with it must be rejected.
OTHER_JWKS = _new_jwks()

CAMERA = {"hostname": "10.0.0.5", "port": 80, "username": "u", "password": "p"}
MOVE = {**CAMERA, "x": 0.1, "y": 0.2, "zoom": 0.3}

# Every endpoint that must only answer CARE: (method, path, payload).
PROTECTED_ENDPOINTS = [
    ("get", "/status", CAMERA),
    ("get", "/presets", CAMERA),
    ("post", "/set_preset", {**CAMERA, "preset": 1}),
    ("post", "/gotoPreset", {**CAMERA, "preset": 1}),
    ("post", "/absoluteMove", MOVE),
    ("post", "/relativeMove", MOVE),
    ("post", "/snapshotAtLocation", MOVE),
    ("get", "/cameras/status", None),
    ("get", "/devices/status", None),
    ("post", "/getToken/videoFeed", {"stream": "s1", "ip": "10.0.0.5"}),
    ("post", "/getToken/vitals", {"asset_id": "a1", "ip": "10.0.0.6"}),
]

# Routes that are meant to be reachable without a CARE token. Adding a route
# here is a security decision: say who calls it and what it gives away.
PUBLIC_ROUTES = {
    # Liveness and diagnostics.
    "health/ping",
    "health/status",
    "health/care/communication",
    "health/care/communication-asset",
    # The gateway's public signing keys.
    "openid-configuration/",
    # Posted by the vitals collector inside the deployment; nginx blocks it.
    "update_observations",
    # The token in the body is the credential.
    "verifyToken",
    "verify_token/",
    # API schema and docs.
    "api/schema/",
    "api/docs/",
}


def care_token(**kwargs):
    return generate_jwt(jwks=CARE_JWKS, **kwargs)


def _jwks_response():
    response = MagicMock()
    response.json.return_value = CARE_JWKS.as_dict()
    return response


@override_settings(
    CARE_API=CARE_API,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class EndpointAuthenticationTest(TestCase):
    def setUp(self):
        # CARE's keys are cached; start each test without them.
        cache.clear()
        self.client = APIClient(raise_request_exception=False)

        self.requests_get = self._patch(
            "common.authentication.requests.get", return_value=_jwks_response()
        )
        self.camera = self._patch("middleware.camera.views.OnvifZeepCameraController")
        self.camera.return_value.get_status.return_value = {"error": "NO error"}
        self.camera.return_value.get_presets.return_value = {}
        self.camera.return_value.go_to_preset.return_value = "Preset1"
        self.camera.return_value.get_snapshot_uri.return_value = "http://snap"
        self._patch("middleware.camera.views.is_camera_locked", return_value=False)
        self.camera_statuses = self._patch(
            "middleware.camera.views.redis_manager.get_redis_items", return_value=[]
        )
        self.device_statuses = self._patch(
            "middleware.observation.views.redis_manager.get_redis_items",
            return_value=[],
        )
        self.stream_jwt = self._patch(
            "middleware.stream.views.generate_jwt", return_value="stream-token"
        )

    def _patch(self, target, **kwargs):
        patcher = patch(target, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def _call(self, method, path, payload, token=None, scheme="Care_Bearer"):
        headers = {}
        if token is not None:
            headers["HTTP_AUTHORIZATION"] = f"{scheme} {token}"
        if method == "get":
            return self.client.get(path, payload, **headers)
        return self.client.post(path, payload, format="json", **headers)

    def _view_was_reached(self):
        return any(
            mock.called
            for mock in (
                self.camera,
                self.camera_statuses,
                self.device_statuses,
                self.stream_jwt,
            )
        )

    def _assert_rejected(self, token=None, scheme="Care_Bearer"):
        for method, path, payload in PROTECTED_ENDPOINTS:
            with self.subTest(path=path):
                response = self._call(method, path, payload, token, scheme)
                self.assertEqual(response.status_code, 401, response.content)
                self.assertTrue(
                    response.headers["WWW-Authenticate"].startswith("Care_Bearer")
                )
                self.assertFalse(self._view_was_reached())

    def test_rejects_requests_without_a_token(self):
        self._assert_rejected()

    def test_rejects_tokens_not_signed_by_care(self):
        self._assert_rejected(token=generate_jwt(jwks=OTHER_JWKS))

    def test_rejects_expired_care_tokens(self):
        self._assert_rejected(token=care_token(exp=-60))

    def test_rejects_garbage_tokens(self):
        self._assert_rejected(token="not-a-jwt")

    def test_rejects_care_tokens_under_another_scheme(self):
        self._assert_rejected(token=care_token(), scheme="Bearer")

    def test_accepts_tokens_signed_by_care(self):
        for method, path, payload in PROTECTED_ENDPOINTS:
            with self.subTest(path=path):
                self.camera.reset_mock()
                self.camera_statuses.reset_mock()
                self.device_statuses.reset_mock()
                self.stream_jwt.reset_mock()

                response = self._call(method, path, payload, token=care_token())

                self.assertNotIn(response.status_code, (401, 403), response.content)
                self.assertTrue(self._view_was_reached())

    def test_fetches_care_keys_with_a_timeout(self):
        self._call("get", "/cameras/status", None, token=care_token())

        self.requests_get.assert_called_once()
        args, kwargs = self.requests_get.call_args
        self.assertEqual(args, (CARE_JWKS_URL,))
        self.assertIn("timeout", kwargs)

    def test_public_endpoints_stay_open(self):
        self.assertEqual(self.client.get("/health/ping").status_code, 200)

        # Answers (with a validation error) rather than asking for credentials.
        self.assertEqual(self.client.post("/verifyToken", {}).status_code, 400)

        with patch("middleware.observation.views.store_and_send_observations"):
            response = self.client.post("/update_observations", [], format="json")
        self.assertEqual(response.status_code, 200)


def _drf_routes(patterns, prefix=""):
    for pattern in patterns:
        if isinstance(pattern, URLResolver):
            yield from _drf_routes(pattern.url_patterns, prefix + str(pattern.pattern))
        elif isinstance(pattern, URLPattern):
            cls = getattr(pattern.callback, "cls", None)
            if cls is not None and issubclass(cls, APIView):
                route = (prefix + str(pattern.pattern)).replace("^", "")
                yield route.replace("$", ""), pattern.callback


def _allows_anonymous(callback):
    view = callback.cls(**getattr(callback, "initkwargs", {}))
    request = SimpleNamespace(user=AnonymousUser(), method="GET")
    return all(p.has_permission(request, view) for p in view.get_permissions())


class PublicRoutesTest(SimpleTestCase):
    def test_only_listed_routes_allow_anonymous_access(self):
        open_routes = {
            route
            for route, callback in _drf_routes(get_resolver().url_patterns)
            if _allows_anonymous(callback)
        }

        self.assertEqual(open_routes, PUBLIC_ROUTES)
