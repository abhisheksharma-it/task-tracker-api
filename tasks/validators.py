from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import EmailValidator, URLValidator
from rest_framework import serializers

from .models import Task

ALLOWED_HTTP_METHODS = {'GET', 'POST', 'PUT', 'PATCH'}


def validate_task_payload(task_type: str, payload) -> dict:
    if not isinstance(payload, dict):
        raise serializers.ValidationError({'payload': 'Payload must be a valid JSON object.'})

    if task_type == Task.TaskType.WEBHOOK:
        url = payload.get('url')
        if not url:
            raise serializers.ValidationError({'payload': 'WEBHOOK tasks require a "url" field.'})
        try:
            URLValidator(schemes=['http', 'https'])(url)
        except DjangoValidationError:
            raise serializers.ValidationError({'payload': 'Invalid HTTP/HTTPS webhook URL.'})

        method = str(payload.get('method', 'POST')).upper()
        if method not in ALLOWED_HTTP_METHODS:
            raise serializers.ValidationError(
                {'payload': f'Method must be one of {sorted(ALLOWED_HTTP_METHODS)}.'}
            )
        if 'headers' in payload and not isinstance(payload['headers'], dict):
            raise serializers.ValidationError({'payload': '"headers" must be a JSON object.'})

    elif task_type == Task.TaskType.EMAIL_REPORT:
        recipient = payload.get('recipient')
        subject = str(payload.get('subject', '')).strip()
        if not recipient or not subject:
            raise serializers.ValidationError(
                {'payload': 'EMAIL_REPORT tasks require "recipient" and "subject".'}
            )
        try:
            EmailValidator()(recipient)
        except DjangoValidationError:
            raise serializers.ValidationError({'payload': 'Invalid recipient email address.'})

    elif task_type == Task.TaskType.DATA_SYNC:
        source = str(payload.get('source', '')).strip()
        target = str(payload.get('target', '')).strip()
        if not source or not target:
            raise serializers.ValidationError(
                {'payload': 'DATA_SYNC tasks require "source" and "target" identifiers.'}
            )
        batch_size = payload.get('batch_size', 100)
        if not isinstance(batch_size, int) or not (1 <= batch_size <= 1000):
            raise serializers.ValidationError(
                {'payload': '"batch_size" must be an integer between 1 and 1000.'}
            )

    return payload