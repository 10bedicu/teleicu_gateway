import logging

import jwt
import requests
from channels.auth import AuthMiddlewareStack
from channels.exceptions import DenyConnection
from channels.middleware import BaseMiddleware
from django.conf import settings
from django.core.cache import cache
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from jwt.exceptions import ExpiredSignatureError, InvalidTokenError
from rest_framework import HTTP_HEADER_ENCODING
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed, InvalidToken
from rest_framework_simplejwt.tokens import Token

logger = logging.getLogger(__name__)


def jwk_response_cache_key(url: str) -> str:
    return f"jwk_response:{url}"


class MiddlewareUser:
    """
    Read-only user class for middleware authentication
    """

    id = None
    pk = None
    username = ""
    is_staff = False
    is_active = False
    is_superuser = False
    is_alternative_login = True
    is_authenticated = True
    is_anonymous = True

    user_permissions = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.username = "middleware_123"


class CareAuthentication(JWTAuthentication):
    """
    An authentication plugin that authenticates requests through a JSON web
    token provided in a request header.
    """

    auth_header_type = "Care_Bearer"
    auth_header_type_bytes = auth_header_type.encode(HTTP_HEADER_ENCODING)

    def get_public_key(self, url):
        public_key_json = cache.get(jwk_response_cache_key(url))
        if not public_key_json:
            res = requests.get(url, timeout=settings.CARE_API_TIMEOUT)
            res.raise_for_status()
            public_key_json = res.json()
            cache.set(jwk_response_cache_key(url), public_key_json, timeout=60 * 5)
        return public_key_json["keys"][0]

    def open_id_authenticate(self, url, token):
        public_key_response = self.get_public_key(url)
        public_key = jwt.algorithms.RSAAlgorithm.from_jwk(public_key_response)
        return jwt.decode(token, key=public_key, algorithms=["RS256"])

    def authenticate_header(self, request):
        return f'{self.auth_header_type} realm="{self.www_authenticate_realm}"'

    def get_user(self, _: Token):
        return MiddlewareUser()

    def authenticate(self, request):
        header = self.get_header(request)
        if header is None:
            return None

        raw_token = self.get_raw_token(header)

        if raw_token is None:
            return None

        open_id_url = f"{settings.CARE_API}/api/gateway_device/jwks.json/"
        validated_token = self.get_validated_token(open_id_url, raw_token)

        return self.get_user(validated_token), validated_token

    def get_raw_token(self, header):
        """
        Extracts an un-validated JSON web token from the given "Authorization"
        header value.
        """
        parts = header.split()

        if len(parts) == 0:
            # Empty AUTHORIZATION header sent
            return None

        if parts[0] != self.auth_header_type_bytes:
            # Assume the header does not contain a JSON web token

            return None

        if len(parts) != 2:
            raise AuthenticationFailed(
                ("Authorization header must contain two space-delimited values"),
                code="bad_authorization_header",
            )
        return parts[1]

    def get_validated_token(self, url, raw_token):
        """
        Validates an encoded JSON web token and returns a validated token
        wrapper object.
        """

        try:
            return self.open_id_authenticate(url, raw_token)
        except Exception as e:
            logger.info("CARE token rejected: %s", e)

        raise InvalidToken({"detail": "Given token not valid for any token type"})


class CareAuthenticationScheme(OpenApiAuthenticationExtension):
    """Describes CareAuthentication in the API docs."""

    target_class = CareAuthentication
    name = "careAuth"

    def get_security_definition(self, auto_schema):
        return {
            "type": "apiKey",
            "in": "header",
            "name": "Authorization",
            "description": "`Care_Bearer <token>`, a JWT signed by CARE.",
        }


class TokenAuthMiddleware(BaseMiddleware):
    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        headers = dict(scope["headers"])
        try:
            if b"sec-websocket-protocol" in headers:
                protocols = headers[b"sec-websocket-protocol"].decode().split(", ")
                for idx, protocol in enumerate(protocols):
                    if protocol.startswith("Token"):
                        token = protocols[idx + 1]

                        self.is_token_verified(token=token)
                        return await self.inner(dict(scope), receive, send)
            raise DenyConnection()
        except DenyConnection:
            logger.info("Denying Connection due to token not valid or provided")
            await self.close_connection(send)

    async def close_connection(self, send):
        # Send close frame

        await send(
            {
                "type": "websocket.close",
                "code": 4000,  # Custom close code
                "reason": "Authentication failed",
            }
        )

    def is_token_verified(self, token: str) -> bool:
        try:
            # Decode the token
            key = settings.JWKS.as_dict()["keys"][0]
            public_key = jwt.algorithms.RSAAlgorithm.from_jwk(key)
            value = jwt.decode(token, key=public_key, algorithms=["RS256"])
            return value

        except ExpiredSignatureError as exc:
            logger.info("Token Expired with error: %s", exc)
            raise DenyConnection()
        except InvalidTokenError as exc:
            logger.info("Invalid Token with error: %s", exc)
            raise DenyConnection()


def TokenAuthMiddlewareStack(inner):
    """
    middleware to support websocket ssh connection
    from both session or by queries
    """
    # return TokenAuthMiddleware(AuthMiddlewareStack(inner))
    return AuthMiddlewareStack(inner)
