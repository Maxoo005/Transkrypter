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


def test_absorb_small_speakers_reassigns_crumbs_to_nearest_real_speaker():
    from transkrypter.diarize import absorb_small_speakers

    spans = [SpeakerSpan(0, 30, 0), SpeakerSpan(30, 32, 5), SpeakerSpan(40, 60, 1), SpeakerSpan(61, 62, 7)]
    out = absorb_small_speakers(spans, min_total=10)
    assert [s.speaker for s in out] == [0, 0, 1, 1]


def test_absorb_small_speakers_keeps_everything_when_all_are_short():
    from transkrypter.diarize import absorb_small_speakers

    spans = [SpeakerSpan(0, 3, 0), SpeakerSpan(3, 5, 1)]
    assert absorb_small_speakers(spans, min_total=10) == spans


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


def _voice(seed: int, noise: float, rng):
    import numpy as np

    base = np.random.default_rng(seed).normal(size=64)
    v = base / np.linalg.norm(base) + rng.normal(scale=noise, size=64)
    return v / np.linalg.norm(v)


def test_merge_similar_speakers_rejoins_a_split_voice_and_keeps_different_ones():
    import numpy as np

    from transkrypter.diarize import SpeakerSpan, merge_similar_speakers

    rng = np.random.default_rng(0)
    # osoba A rozbita na etykiety 0 i 2 (po wypowiedzi B wraca jako „C”), B to inny głos
    spans = [SpeakerSpan(0, 10, 0), SpeakerSpan(10, 15, 1), SpeakerSpan(15, 25, 2), SpeakerSpan(25, 30, 1)]
    embs = [_voice(1, 0.05, rng), _voice(2, 0.05, rng), _voice(1, 0.05, rng), _voice(2, 0.05, rng)]
    out = merge_similar_speakers(spans, embs, threshold=0.75)
    assert [s.speaker for s in out] == [0, 1, 0, 1]  # dwie osoby, A (najdłużej mówi) = 0


def test_merge_moves_single_misassigned_span_and_leaves_short_ones():
    import numpy as np

    from transkrypter.diarize import SpeakerSpan, merge_similar_speakers

    rng = np.random.default_rng(1)
    spans = [SpeakerSpan(0, 20, 0), SpeakerSpan(20, 30, 1), SpeakerSpan(30, 34, 1), SpeakerSpan(34, 34.5, 1)]
    # fragment 30–34 dostał etykietę B, ale to głos A; ostatni jest za krótki do oceny (None)
    embs = [_voice(1, 0.05, rng), _voice(2, 0.05, rng), _voice(1, 0.05, rng), None]
    out = merge_similar_speakers(spans, embs, threshold=0.95, margin=0.1)
    assert [s.speaker for s in out] == [0, 1, 0, 1]


def test_merge_without_any_embeddings_changes_nothing_but_numbering():
    from transkrypter.diarize import SpeakerSpan, merge_similar_speakers

    spans = [SpeakerSpan(0, 1, 5), SpeakerSpan(1, 9, 7)]
    out = merge_similar_speakers(spans, [None, None])
    assert [s.speaker for s in out] == [1, 0]
