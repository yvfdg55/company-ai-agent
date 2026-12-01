from app.data.manager import DataSourceManager


class FakeResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {"data": [{"name": "Remote product", "price": 42}]}


class FakeSession:
    def get(self, url, headers, params, timeout):
        assert url == "https://example.test/products"
        assert timeout == 10
        return FakeResponse()


def test_manager_ingests_image_with_optional_ocr(tmp_path):
    image = tmp_path / "menu.png"
    image.write_bytes(b"not-a-real-image-for-metadata-test")
    manager = DataSourceManager()
    assert manager.ingest_file(str(image), data_type="menu", ocr=lambda path: "قائمة المنتجات") == 1
    record = manager.records[0]
    assert record.data_type == "menu"
    assert record.content == "قائمة المنتجات"
    assert record.metadata["ocr"] is True


def test_manager_ingests_audio_and_video_with_transcriber(tmp_path):
    audio = tmp_path / "call.wav"
    video = tmp_path / "demo.mp4"
    audio.write_bytes(b"audio")
    video.write_bytes(b"video")
    manager = DataSourceManager()
    transcriber = lambda path: f"transcript for {path}"
    assert manager.ingest_file(str(audio), transcriber=transcriber) == 1
    assert manager.ingest_file(str(video), transcriber=transcriber) == 1
    assert {record.data_type for record in manager.records} == {"audio_transcript", "video_transcript"}


def test_manager_ingests_json_api_records_without_network():
    manager = DataSourceManager()
    assert manager.ingest_api("https://example.test/products", timeout=10, session=FakeSession()) == 1
    assert manager.records[0].structured_data["price"] == 42

