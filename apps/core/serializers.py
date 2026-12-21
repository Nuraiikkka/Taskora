from rest_framework import serializers


class BeatStatusSerializer(serializers.Serializer):
    alive = serializers.BooleanField()
    age_seconds = serializers.IntegerField(allow_null=True)


class HealthSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["ok", "degraded"])
    database = serializers.BooleanField()
    redis = serializers.BooleanField()
    celery_beat = BeatStatusSerializer()
