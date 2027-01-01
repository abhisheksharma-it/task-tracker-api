from datetime import timedelta

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Task, TaskExecutionLog

User = get_user_model()


class TaskTrackerAPITests(APITestCase):
    def setUp(self):
        self.user1 = User.objects.create_user(
            username='dev_one', email='dev1@api.local', password='StrongPass@123'
        )
        self.user2 = User.objects.create_user(
            username='dev_two', email='dev2@api.local', password='StrongPass@123'
        )
        self.task_list_url = reverse('task-list')

    def _authenticate(self, user):
        self.client.force_authenticate(user=user)

    def test_jwt_registration_login_and_auth_protection(self):
        # Unauthenticated request must be rejected
        unauth_resp = self.client.get(self.task_list_url)
        self.assertEqual(unauth_resp.status_code, status.HTTP_401_UNAUTHORIZED)

        # Register new user
        reg_resp = self.client.post(
            reverse('accounts:register'),
            {
                'username': 'new_engineer',
                'email': 'eng@api.local',
                'password': 'StrongPass@123',
            },
            format='json',
        )
        self.assertEqual(reg_resp.status_code, status.HTTP_201_CREATED)

        # Obtain JWT access + refresh tokens
        token_resp = self.client.post(
            reverse('accounts:token_obtain_pair'),
            {'username': 'new_engineer', 'password': 'StrongPass@123'},
            format='json',
        )
        self.assertEqual(token_resp.status_code, status.HTTP_200_OK)
        access_token = token_resp.data['access']
        self.assertIn('refresh', token_resp.data)

        # Verify Bearer token against /api/auth/me/
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {access_token}')
        me_resp = self.client.get(reverse('accounts:me'))
        self.assertEqual(me_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(me_resp.data['username'], 'new_engineer')

    def test_user_isolation_blocks_cross_tenant_access(self):
        private_task = Task.objects.create(
            owner=self.user1, title='Private Sync Job', task_type=Task.TaskType.MANUAL
        )
        detail_url = reverse('task-detail', kwargs={'pk': private_task.pk})
        trigger_url = reverse('task-trigger', kwargs={'pk': private_task.pk})

        self._authenticate(self.user2)
        self.assertEqual(self.client.get(detail_url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.client.patch(detail_url, {'title': 'Hijacked'}, format='json').status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(self.client.delete(detail_url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.post(trigger_url).status_code, status.HTTP_404_NOT_FOUND)

    def test_async_payload_validation_pipeline(self):
        self._authenticate(self.user1)

        # Invalid WEBHOOK URL
        bad_webhook = self.client.post(
            self.task_list_url,
            {
                'title': 'Broken Webhook',
                'task_type': Task.TaskType.WEBHOOK,
                'payload': {'url': 'ftp://invalid-scheme.local', 'method': 'POST'},
            },
            format='json',
        )
        self.assertEqual(bad_webhook.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('payload', bad_webhook.data)

        # Valid WEBHOOK payload
        good_webhook = self.client.post(
            self.task_list_url,
            {
                'title': 'Order Dispatch Hook',
                'task_type': Task.TaskType.WEBHOOK,
                'payload': {
                    'url': 'https://hooks.example.com/orders',
                    'method': 'POST',
                    'headers': {'X-Source': 'task-api'},
                },
            },
            format='json',
        )
        self.assertEqual(good_webhook.status_code, status.HTTP_201_CREATED)

        # Invalid EMAIL_REPORT recipient
        bad_email = self.client.post(
            self.task_list_url,
            {
                'title': 'Weekly Digest',
                'task_type': Task.TaskType.EMAIL_REPORT,
                'payload': {'recipient': 'not-an-email', 'subject': 'Report'},
            },
            format='json',
        )
        self.assertEqual(bad_email.status_code, status.HTTP_400_BAD_REQUEST)

        # Invalid DATA_SYNC batch_size (> 1000)
        bad_sync = self.client.post(
            self.task_list_url,
            {
                'title': 'Warehouse Sync',
                'task_type': Task.TaskType.DATA_SYNC,
                'payload': {'source': 'postgres_prod', 'target': 'analytics_dw', 'batch_size': 5000},
            },
            format='json',
        )
        self.assertEqual(bad_sync.status_code, status.HTTP_400_BAD_REQUEST)

    def test_custom_pagination_and_overdue_filtering(self):
        self._authenticate(self.user1)
        now = timezone.now()

        # 10 standard future tasks
        for i in range(10):
            Task.objects.create(
                owner=self.user1,
                title=f'Routine Task {i}',
                priority=Task.Priority.LOW,
                due_date=now + timedelta(days=2),
            )
        # 1 overdue HIGH priority task
        Task.objects.create(
            owner=self.user1,
            title='Critical Overdue Alert',
            priority=Task.Priority.HIGH,
            status=Task.Status.PENDING,
            due_date=now - timedelta(hours=3),
        )
        # 1 past-due but already COMPLETED task (should NOT be counted overdue)
        Task.objects.create(
            owner=self.user1,
            title='Finished Yesterday',
            priority=Task.Priority.HIGH,
            status=Task.Status.COMPLETED,
            due_date=now - timedelta(days=1),
        )

        # Verify custom pagination metadata
        page_resp = self.client.get(f'{self.task_list_url}?page_size=5')
        self.assertEqual(page_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(page_resp.data['pagination']['total_items'], 12)
        self.assertEqual(page_resp.data['pagination']['total_pages'], 3)
        self.assertEqual(len(page_resp.data['results']), 5)

        # Verify overdue + priority + search filtering
        filter_resp = self.client.get(
            f'{self.task_list_url}?is_overdue=true&priority=HIGH&search=Critical'
        )
        self.assertEqual(filter_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(filter_resp.data['pagination']['total_items'], 1)
        self.assertEqual(filter_resp.data['results'][0]['title'], 'Critical Overdue Alert')

    def test_atomic_trigger_enforces_retry_budget_and_logs(self):
        self._authenticate(self.user1)
        task = Task.objects.create(
            owner=self.user1,
            title='Webhook Retry Test',
            task_type=Task.TaskType.WEBHOOK,
            payload={'url': 'https://hooks.example.com/ping', 'method': 'POST'},
            max_retries=2,
        )
        trigger_url = reverse('task-trigger', kwargs={'pk': task.pk})

        # Attempt 1 -> 202 QUEUED
        r1 = self.client.post(trigger_url)
        self.assertEqual(r1.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(r1.data['task']['retry_count'], 1)
        self.assertEqual(r1.data['task']['status'], Task.Status.QUEUED)

        # Attempt 2 -> 202 QUEUED
        r2 = self.client.post(trigger_url)
        self.assertEqual(r2.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(r2.data['task']['retry_count'], 2)

        # Attempt 3 -> Budget exhausted -> 400 FAILED
        r3 = self.client.post(trigger_url)
        self.assertEqual(r3.status_code, status.HTTP_400_BAD_REQUEST)
        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.FAILED)
        self.assertEqual(TaskExecutionLog.objects.filter(task=task).count(), 3)

    def test_completed_task_cannot_be_triggered(self):
        self._authenticate(self.user1)
        task = Task.objects.create(
            owner=self.user1,
            title='Closed Deployment',
            status=Task.Status.COMPLETED,
        )
        resp = self.client.post(reverse('task-trigger', kwargs={'pk': task.pk}))
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_metrics_aggregation_endpoint(self):
        self._authenticate(self.user1)
        now = timezone.now()
        Task.objects.create(
            owner=self.user1, title='T1', status=Task.Status.PENDING, due_date=now - timedelta(hours=1)
        )
        Task.objects.create(owner=self.user1, title='T2', status=Task.Status.COMPLETED)
        Task.objects.create(owner=self.user1, title='T3', status=Task.Status.FAILED)
        # Other user's task must not leak into user1 metrics
        Task.objects.create(owner=self.user2, title='Other', status=Task.Status.PENDING)

        resp = self.client.get(reverse('task-metrics'))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['total'], 3)
        self.assertEqual(resp.data['pending'], 1)
        self.assertEqual(resp.data['completed'], 1)
        self.assertEqual(resp.data['failed'], 1)
        self.assertEqual(resp.data['overdue'], 1)

    def test_openapi_schema_and_swagger_ui_accessible(self):
        self.assertEqual(self.client.get(reverse('schema')).status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get(reverse('swagger-ui')).status_code, status.HTTP_200_OK)