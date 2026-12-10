from transkrypter.diarize import SpeakerLookup, SpeakerSpan


def test_empty_lookup_returns_none():
    assert SpeakerLookup([]).at(1.0) is None


def test_point_inside_span():
    lookup = SpeakerLookup([SpeakerSpan(0, 2, 0), SpeakerSpan(2, 4, 1)])
    assert lookup.at(1.0) == 0
    assert lookup.at(3.0) == 1


def test_point_in_gap_goes_to_nearest_span():
    lookup = SpeakerLookup([SpeakerSpan(0, 2, 0), SpeakerSpan(5, 7, 1)])
    assert lookup.at(2.5) == 0
    assert lookup.at(4.8) == 1


def test_before_first_and_after_last_span():
    lookup = SpeakerLookup([SpeakerSpan(1, 2, 0), SpeakerSpan(3, 4, 1)])
    assert lookup.at(0.0) == 0
    assert lookup.at(10.0) == 1


def test_unsorted_and_overlapping_spans():
    lookup = SpeakerLookup([SpeakerSpan(5, 9, 1), SpeakerSpan(0, 6, 0)])
    assert lookup.at(1.0) == 0
    assert lookup.at(8.0) == 1


def test_isolated_diarization_runs_in_child_process_and_can_be_cancelled():
    import threading

    import numpy as np
    import pytest

    pytest.importorskip("sherpa_onnx")
    from transkrypter.diarize import DiarizationCancelled, _assets_dir, diarize_isolated

    if not (_assets_dir() / "segmentation.onnx").exists():
        pytest.skip("brak modeli rozpoznawania mówców")
    silence = np.zeros(16000 * 3, dtype=np.float32)
    assert diarize_isolated(silence, None, lambda f: None, threading.Event()) == []  # cisza = nikt nie mówi

    cancel = threading.Event()
    cancel.set()
    with pytest.raises(DiarizationCancelled):
        diarize_isolated(silence, None, lambda f: None, cancel)

