"""Twilio webhook security utilities."""

import base64
import hmac
import hashlib
import logging
from urllib.parse import urlencode

logger = logging.getLogger(__name__)


def validate_twilio_signature(
    auth_token: str,
    url: str,
    params: dict[str, str],
    signature: str,
) -> bool:
    """
    Validates Twilio signature per Twilio documentation.

    Args:
        auth_token: Twilio auth token
        url: Full URL that Twilio called (including query string if any)
        params: POST form parameters as dict
        signature: Signature from X-Twilio-Signature header

    Returns:
        True if signature is valid, False otherwise
    """
    try:
        # Sort parameters by key and concatenate as key=value
        sorted_params = sorted(params.items())
        param_string = urlencode(sorted_params)

        # Concatenate URL + sorted params
        data = url + param_string

        # Compute HMAC-SHA1
        computed_signature = hmac.new(
            auth_token.encode("utf-8"),
            data.encode("utf-8"),
            hashlib.sha1,
        ).digest()

        # Base64 encode
        computed_signature_b64 = base64.b64encode(computed_signature).decode("utf-8")

        # Compare (use constant-time comparison to avoid timing attacks)
        return hmac.compare_digest(computed_signature_b64, signature)

    except Exception as e:
        logger.error(f"Error validating Twilio signature: {e}")
        return False

