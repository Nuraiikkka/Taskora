from typing import Any

from rest_framework.serializers import Serializer


class FilterSerializerMixin:
    """Validate GET query params with a serializer and expose them as `filters`."""

    filter_serializer_class: type[Serializer] | None = None

    def get_filters(self) -> dict[str, Any]:
        if self.filter_serializer_class is None:
            return {}
        serializer = self.filter_serializer_class(data=self.request.query_params)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data
