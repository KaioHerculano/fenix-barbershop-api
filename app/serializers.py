from rest_framework import serializers


class HealthCheckComponentSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["ok", "error"])


class HealthCheckChecksSerializer(serializers.Serializer):
    app = HealthCheckComponentSerializer()
    database = HealthCheckComponentSerializer()
    redis = HealthCheckComponentSerializer()


class HealthCheckSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["ok", "unhealthy"])
    checks = HealthCheckChecksSerializer()
