from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .filters import TaskFilter
from .models import Task, TaskExecutionLog
from .permissions import IsTaskOwner
from .serializers import TaskExecutionLogSerializer, TaskSerializer


class TaskViewSet(viewsets.ModelViewSet):
    serializer_class = TaskSerializer
    permission_classes = (IsAuthenticated, IsTaskOwner)
    filterset_class = TaskFilter
    search_fields = ('title', 'description')
    ordering_fields = ('created_at', 'updated_at', 'due_date', 'priority', 'status')
    ordering = ('-created_at',)

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Task.objects.none()
        return (
            Task.objects.filter(owner=self.request.user)
            .select_related('owner')
            .prefetch_related('execution_logs__triggered_by')
        )

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)

    @action(detail=True, methods=['post'])
    def trigger(self, request, pk=None):
        """Atomically dispatch a task run, enforce retry limits, and record an audit log."""
        with transaction.atomic():
            task = (
                Task.objects.select_for_update()
                .filter(pk=pk, owner=request.user)
                .first()
            )
            if not task:
                return Response({'detail': 'Task not found.'}, status=status.HTTP_404_NOT_FOUND)

            if task.status == Task.Status.COMPLETED:
                return Response(
                    {'detail': 'Completed tasks cannot be re-triggered.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if task.retry_count >= task.max_retries:
                task.status = Task.Status.FAILED
                task.save(update_fields=['status', 'updated_at'])
                log = TaskExecutionLog.objects.create(
                    task=task,
                    triggered_by=request.user,
                    status_snapshot=task.status,
                    message=f'Retry budget exhausted ({task.retry_count}/{task.max_retries}).',
                )
                return Response(
                    {
                        'detail': 'Max retry limit reached; task marked FAILED.',
                        'log': TaskExecutionLogSerializer(log).data,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            task.retry_count += 1
            task.status = (
                Task.Status.IN_PROGRESS
                if task.task_type == Task.TaskType.MANUAL
                else Task.Status.QUEUED
            )
            task.save(update_fields=['retry_count', 'status', 'updated_at'])

            log = TaskExecutionLog.objects.create(
                task=task,
                triggered_by=request.user,
                status_snapshot=task.status,
                message=f'Dispatched {task.task_type} run (attempt {task.retry_count}/{task.max_retries}).',
            )

        return Response(
            {
                'detail': 'Task dispatched successfully.',
                'task': TaskSerializer(task, context={'request': request}).data,
                'log': TaskExecutionLogSerializer(log).data,
            },
            status=status.HTTP_202_ACCEPTED,
        )

    @action(detail=False, methods=['get'])
    def metrics(self, request):
        """Return single-query aggregated task metrics for the authenticated user."""
        now = timezone.now()
        summary = Task.objects.filter(owner=request.user).aggregate(
            total=Count('id'),
            pending=Count('id', filter=Q(status=Task.Status.PENDING)),
            queued=Count('id', filter=Q(status=Task.Status.QUEUED)),
            in_progress=Count('id', filter=Q(status=Task.Status.IN_PROGRESS)),
            completed=Count('id', filter=Q(status=Task.Status.COMPLETED)),
            failed=Count('id', filter=Q(status=Task.Status.FAILED)),
            overdue=Count('id', filter=Q(due_date__lt=now) & ~Q(status=Task.Status.COMPLETED)),
        )
        return Response(summary, status=status.HTTP_200_OK)