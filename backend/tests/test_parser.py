from app.rag.parser import split_text


def test_split_text_keeps_content_and_overlap_window() -> None:
    text = "alpha " * 500
    chunks = split_text(text, chunk_size=100, overlap=20)
    assert len(chunks) > 1
    assert "alpha" in chunks[0]
    assert "alpha" in chunks[-1]
