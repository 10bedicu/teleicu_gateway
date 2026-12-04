from unittest import TestCase as UnitTest
from unittest.mock import MagicMock, patch

from sentry_sdk.crons.consts import MonitorStatus

from middleware.observation.test.util_factory import ObservationFactory
from middleware.observation.types import DataDumpRequest, MonitorOptions
from middleware.observation.utils import make_data_dump_to_s3
from middleware.tasks.observations_s3_dump import observations_s3_dump


class TestUtils(UnitTest):
    @patch("middleware.observation.utils.boto3.client")
    @patch("middleware.observation.utils.capture_checkin")
    @patch("middleware.observation.utils.settings")
    def test_make_data_dump_to_s3(
        self, mock_settings, mock_capture_checkin, mock_boto3_client
    ):
        mock_settings.S3_BUCKET_NAME = "test-bucket"
        mock_settings.S3_ACCESS_KEY_ID = "test-key"
        mock_settings.S3_SECRET_ACCESS_KEY = "test-secret"
        mock_settings.S3_ENDPOINT_URL = None
        mock_s3 = MagicMock()
        mock_boto3_client.return_value = mock_s3

        mock_capture_checkin.return_value = "test-check-in-id"
        observation_1 = ObservationFactory()
        observation_2 = ObservationFactory()
        request = DataDumpRequest(
            data=[observation_1, observation_2],
            key="test-key",
            monitor_options=MonitorOptions(slug="test-slug", options={}),
        )

        # Execute
        uploaded = make_data_dump_to_s3(request)

        # Assert
        self.assertTrue(uploaded)
        mock_boto3_client.assert_called_once()
        mock_s3.put_object.assert_called_once()
        self.assertEqual(mock_capture_checkin.call_count, 2)
        mock_capture_checkin.assert_any_call(
            monitor_slug="test-slug",
            status=MonitorStatus.IN_PROGRESS,
            monitor_config={},
        )
        mock_capture_checkin.assert_any_call(
            check_in_id="test-check-in-id",
            monitor_slug="test-slug",
            status=MonitorStatus.OK,
        )


@patch("middleware.tasks.observations_s3_dump.cache")
@patch("middleware.tasks.observations_s3_dump.make_data_dump_to_s3")
@patch("middleware.tasks.observations_s3_dump.get_data_for_s3_dump")
class TestObservationsS3Dump(UnitTest):
    keys = ("observations_2026-12-01 13:01:00.000000",)

    def test_deletes_dumped_keys_after_upload(
        self, mock_get_data, mock_upload, mock_cache
    ):
        mock_get_data.return_value = (self.keys, [ObservationFactory()])
        mock_upload.return_value = True

        observations_s3_dump()

        mock_cache.delete_many.assert_called_once_with(self.keys)

    def test_keeps_keys_when_upload_fails(self, mock_get_data, mock_upload, mock_cache):
        mock_get_data.return_value = (self.keys, [ObservationFactory()])
        mock_upload.return_value = False

        observations_s3_dump()

        mock_cache.delete_many.assert_not_called()
