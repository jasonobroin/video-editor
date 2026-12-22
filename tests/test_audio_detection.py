import random

from video_editor.services.audio_detection import detect_regions_from_envelope


def test_detector_suggests_a_sustained_rhythmic_region() -> None:
    intro = [0.002] * 40
    music = [0.35 if index % 5 == 0 else 0.025 for index in range(400)]
    outro = [0.003] * 40

    suggestions = detect_regions_from_envelope(
        intro + music + outro,
        minimum_duration_seconds=20,
    )

    assert len(suggestions) == 1
    assert 4 <= suggestions[0].start_seconds <= 6
    assert 43 <= suggestions[0].end_seconds <= 50
    assert suggestions[0].confidence > 0.5


def test_detector_ignores_nonperiodic_speech_like_energy() -> None:
    generator = random.Random(12)
    speech_like = [generator.uniform(0.02, 0.2) for _ in range(600)]

    suggestions = detect_regions_from_envelope(
        speech_like,
        minimum_duration_seconds=20,
    )

    assert suggestions == []
