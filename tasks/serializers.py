from django.utils import timezone
from rest_framework import serializers

from .models import Task, TaskExecutionLog
from .validators import validate_task_payload


class TaskExecutionLogSerializer(serializers.ModelSerializer):
    triggered_by = serializers.CharField(source='triggered_by.username', read_only=True)

    class Meta:
        model = TaskExecutionLog
        fields = ('id', 'triggered_by', 'status_snapshot', 'message', 'executed_at')
        read_only_fields = fields


class TaskSerializer(serializers.ModelSerializer):
    owner = serializers.CharField(source='owner.username', read_only=True)
    is_overdue = serializers.SerializerMethodField()
    execution_logs = TaskExecutionLogSerializer(many=True, read_only=True)

    class Meta:
        model = Task
        fields = (
            'id', 'owner', 'title', 'description', 'task_type',
            'status', 'priority', 'payload', 'max_retries',
            'retry_count', 'due_date', 'is_overdue',
            'execution_logs', 'created_at', 'updated_at',
        )
        read_only_fields = ('id', 'owner', 'retry_count', 'execution_logs', 'created_at', 'updated_at')

    def get_is_overdue(self, obj) -> bool:
        return bool(
            obj.due_date
            and obj.due_date < timezone.now()
            and obj.status != Task.Status.COMPLETED
        )

    def validate_max_retries(self, value: int) -> int:
        if not (0 <= value <= 10):
            raise serializers.ValidationError('max_retries must be between 0 and 10.')
        return value

    def validate(self, attrs):
        task_type = attrs.get('task_type', getattr(self.instance, 'task_type', Task.TaskType.MANUAL))
        payload = attrs.get('payload', getattr(self.instance, 'payload', {}))
        validate_task_payload(task_type, payload)
        return attrs