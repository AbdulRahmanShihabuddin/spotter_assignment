from rest_framework.views import exception_handler
from rest_framework.response import Response
from rest_framework import status
import logging

logger = logging.getLogger(__name__)


def custom_exception_handler(exc, context):
    # Call REST framework's default exception handler first,
    # to get the standard error response.
    response = exception_handler(exc, context)

    # If an unexpected error occurs (not handled by DRF)
    if response is None:
        logger.exception("Unhandled system exception occurred", exc_info=exc)
        return Response(
            {
                "error": "Internal Server Error",
                "message": (
                    str(exc)
                    if hasattr(exc, "message")
                    else "An unexpected error occurred on the server."
                ),
            },
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    # Format the DRF standard exception response
    error_data = {
        "error": exc.__class__.__name__,
        "message": (
            "Validation failed"
            if response.status_code == 400
            else getattr(exc, "detail", str(exc))
        ),
    }

    # If it's a validation error, include the raw field details
    if response.status_code == 400 and isinstance(response.data, dict):
        error_data["details"] = response.data

    response.data = error_data
    return response
