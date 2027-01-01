from django.contrib import admin
from .models import Task, TaskExecutionLog


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ('title', 'owner', 'task_type', 'status', 'priority', 'retry_count', 'due_date')
    list_filter = ('status', 'priority', 'task_type')
    search_fields = ('title', 'description', 'owner__username')


@admin.register(TaskExecutionLog)
class TaskExecutionLogAdmin(admin.ModelAdmin):
    list_display = ('task', 'triggered_by', 'status_snapshot', 'executed_at')
    list_filter = ('status_snapshot', 'executed_at')