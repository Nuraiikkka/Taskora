from rest_framework import serializers


class OptionalBooleanField(serializers.BooleanField):
    """Boolean query param that is skipped (not False) when it is absent."""

    default_empty_html = serializers.empty
