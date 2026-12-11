from rest_framework import status
from rest_framework.exceptions import APIException


class InvalidCameraCredentialsException(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Invalid Credentials"
    default_code = "camera_error"


class CameraUnreachableException(APIException):
    status_code = status.HTTP_504_GATEWAY_TIMEOUT
    default_detail = "Camera did not answer"
    default_code = "camera_error"


class CameraMovementTimeoutException(APIException):
    status_code = status.HTTP_504_GATEWAY_TIMEOUT
    default_detail = "Camera did not finish moving in time"
    default_code = "camera_error"


class CameraLockedException(APIException):
    status_code = status.HTTP_423_LOCKED
    default_detail = "Camera is Locked"
    default_code = "camera_error"
